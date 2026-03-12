from __future__ import annotations

import json
import os
import random
import sys
import threading
import time
import traceback
from dataclasses import dataclass, field
from itertools import count
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field


ROOT = Path(__file__).resolve().parent.parent
ENGINE_DIR = Path(__file__).resolve().parent
if str(ENGINE_DIR) not in sys.path:
    sys.path.insert(0, str(ENGINE_DIR))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import au_gold_rush_sim as gr
import au_capital_markets_sim as cm

from asset_loader import CLIENT_PUBLIC, CONFIG_DIR, prepare_assets


class ActionPayload(BaseModel):
    kind: str
    qty: int = 1
    mode: str = ""


class CreateGamePayload(BaseModel):
    game_type: str
    seed: int = 12345
    human_seat: Optional[int] = 0
    human_player_count: int = 1
    human_seats: list[int] = Field(default_factory=list)
    bot_ids_by_seat: list[str] = Field(default_factory=list)
    vol_mode: str = "per_round"


class SecondarySellOrePayload(BaseModel):
    card_name: str
    qty: int = 1


class SecondaryBuyUpgradePayload(BaseModel):
    upgrade: str


class SecondaryRepayPayload(BaseModel):
    debt_type: str
    pay_with: str
    qty: int = 1


class SecondaryEmergencyBorrowPayload(BaseModel):
    debt_type: str
    qty: int = 1


class AutoplayPayload(BaseModel):
    max_steps: int = 5000


class CreateSimulationPayload(BaseModel):
    game_type: str
    seed: int = 12345
    n_games: int = Field(default=100, ge=1, le=5000)
    bot_ids_by_seat: list[str] = Field(default_factory=list)
    vol_mode: str = "per_round"


def _fallback_bot_id(game_type: str) -> str:
    if game_type == "gold_rush":
        if "UpgradeROI_v4" in gr.BOT_REGISTRY:
            return "UpgradeROI_v4"
        return sorted(str(k) for k in gr.BOT_REGISTRY.keys())[0]
    if "CapitalMarketsMaster" in cm.BOT_REGISTRY:
        return "CapitalMarketsMaster"
    return sorted(str(k) for k in cm.BOT_REGISTRY.keys())[0]


def _resource_text(key: str, qty: int) -> str:
    if key == "cash":
        return f"${qty}"
    if key == "gold":
        return f"{qty} Gold Bar{'s' if qty != 1 else ''}"
    if key == "diamond":
        return f"{qty} Diamond{'s' if qty != 1 else ''}"
    if key == "ore_any":
        return f"{qty} Ore Card{'s' if qty != 1 else ''}"
    return f"{qty} {key}"


def _gold_contract_text(contract: Any) -> str:
    deliver = ", ".join(_resource_text(k, q) for k, q in contract.inputs)
    receive = ", ".join(_resource_text(k, q) for k, q in contract.outputs)
    title = str(contract.name).split(":", 1)[0].strip()
    return f"{title}. Deliver {deliver}. Receive {receive}."


def _capital_card_text(card: Any) -> str:
    if str(card.card_type) == "SYSTEM":
        return str(card.name)
    deliver = ", ".join(_resource_text(k, q) for k, q in card.inputs)
    receive = ", ".join(_resource_text(k, q) for k, q in card.outputs)
    title = str(card.name).split(":", 1)[0].strip()
    return f"{title}. Deliver {deliver}. Receive {receive}."


def _normalize_action_dict(game_type: str, sim: Any, action: Any) -> dict[str, Any]:
    return {
        "kind": str(action.kind),
        "qty": int(getattr(action, "qty", 1)),
        "mode": str(getattr(action, "mode", "")),
        "category": str(sim.action_category(str(action.kind))) if hasattr(sim, "action_category") else "",
    }


def _decode_action(game_type: str, payload: ActionPayload | dict[str, Any]) -> Any:
    if isinstance(payload, ActionPayload):
        kind = payload.kind
        qty = payload.qty
        mode = payload.mode
    else:
        kind = str(payload.get("kind", ""))
        qty = int(payload.get("qty", 1))
        mode = str(payload.get("mode", ""))
    if game_type == "gold_rush":
        return gr.Action(kind=kind, qty=qty, mode=mode)
    return cm.Action(kind=kind, qty=qty, mode=mode)


def _num_players_for(game_type: str) -> int:
    return gr.NUM_PLAYERS if game_type == "gold_rush" else cm.NUM_PLAYERS


def _round_total_for(game_type: str) -> int:
    return gr.ROUND_TOTAL if game_type == "gold_rush" else cm.ROUND_TOTAL


def _registry_for(game_type: str) -> dict[str, type]:
    return gr.BOT_REGISTRY if game_type == "gold_rush" else cm.BOT_REGISTRY


def _default_bot_cls_for(game_type: str) -> type:
    return gr.BOT_REGISTRY.get(_fallback_bot_id("gold_rush"), gr.UpgradeROI_v4) if game_type == "gold_rush" else cm.BOT_REGISTRY.get(_fallback_bot_id("capital_markets"), cm.CapitalMarketsMaster)


def _mean(values: list[float]) -> float:
    return float(sum(values)) / float(len(values)) if values else 0.0


def _resolve_bot_classes(game_type: str, requested_ids: list[str]) -> list[type]:
    registry = _registry_for(game_type)
    fallback_id = _fallback_bot_id(game_type)
    fallback_cls = registry.get(fallback_id, _default_bot_cls_for(game_type))
    classes: list[type] = []
    for seat in range(_num_players_for(game_type)):
        bot_id = requested_ids[seat] if seat < len(requested_ids) else fallback_id
        classes.append(registry.get(str(bot_id), fallback_cls))
    return classes


def _rotate_classes(classes: list[type], offset: int) -> list[type]:
    if not classes:
        return []
    k = offset % len(classes)
    return classes[k:] + classes[:k]


def _avg_rankings_desc(values: list[float]) -> list[float]:
    indexed = sorted(enumerate(values), key=lambda item: item[1], reverse=True)
    ranks = [0.0 for _ in values]
    pos = 1
    i = 0
    while i < len(indexed):
        j = i
        score = indexed[i][1]
        while j < len(indexed) and indexed[j][1] == score:
            j += 1
        avg_rank = float(pos + (j - i - 1) / 2.0)
        for k in range(i, j):
            ranks[indexed[k][0]] = avg_rank
        pos += j - i
        i = j
    return ranks


def _rows_from_telemetry(telemetry: list[dict[str, Any]], game_type: str) -> list[dict[str, Any]]:
    end_round: dict[int, dict[str, Any]] = {}
    round_limit = _round_total_for(game_type)
    for snap in telemetry:
        round_number = int(snap.get("round_number", 0) or 0)
        if round_number <= 0 or round_number > round_limit:
            continue
        trigger = str(snap.get("trigger", ""))
        if trigger == "end_of_round" or round_number not in end_round:
            end_round[round_number] = snap
        else:
            end_round[round_number] = snap

    rows: list[dict[str, Any]] = []
    for round_number in sorted(end_round.keys()):
        snap = end_round[round_number]
        players = list(snap.get("players", []) or [])
        row = {
            "round_number": round_number,
            "avg_spot_price": float(snap.get("spot_price", 0.0)),
            "avg_exchange_pool_gold": float(snap.get("exchange_pool_gold", 0.0)),
            "avg_external_pool_gold": float(snap.get("external_pool_gold", 0.0)),
            "avg_total_player_gold": float(snap.get("total_player_gold", 0.0)),
            "avg_total_player_cash": float(snap.get("total_player_cash", 0.0)),
            "avg_player_net_worth": _mean([float(p.get("net_worth_estimate", 0.0)) for p in players]),
        }
        if game_type == "gold_rush":
            row["avg_total_player_ore"] = float(snap.get("total_player_ore", 0.0))
        if game_type == "capital_markets":
            row["avg_futures_price"] = float(snap.get("futures_price", 0.0))
        rows.append(row)
    return rows


def _merge_round_rows(round_accum: dict[int, dict[str, float]], round_counts: dict[int, int], rows: list[dict[str, Any]]) -> None:
    for row in rows:
        round_number = int(row["round_number"])
        acc = round_accum.setdefault(round_number, {})
        for key, value in row.items():
            if key == "round_number":
                continue
            acc[key] = float(acc.get(key, 0.0)) + float(value)
        round_counts[round_number] = int(round_counts.get(round_number, 0)) + 1


def _finalize_round_rows(round_accum: dict[int, dict[str, float]], round_counts: dict[int, int]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for round_number in sorted(round_accum.keys()):
        count = max(1, int(round_counts.get(round_number, 0)))
        row = {"round_number": round_number}
        for key, value in round_accum[round_number].items():
            row[key] = float(value) / float(count)
        out.append(row)
    return out


def _build_sample_game_payload(winner: int, final_state: dict[str, Any], logs: list[str]) -> dict[str, Any]:
    players = [
        {
            "pid": int(player.get("pid", 0)),
            "bot": str(player.get("bot", "")),
            "cash": int(player.get("cash", 0)),
            "gold_hand": int(player.get("gold_hand", 0)),
            "net_worth": int(player.get("net_worth", 0)),
            "ore_count": int(player.get("ore_count", 0)),
            "debt_tokens": int(player.get("debt_tokens", 0)),
            "yellow_debt_tokens": int(player.get("yellow_debt_tokens", 0)),
            "red_debt_tokens": int(player.get("red_debt_tokens", 0)),
            "futures_long": int(player.get("futures_long", 0)),
            "futures_short": int(player.get("futures_short", 0)),
        }
        for player in final_state.get("players", [])
    ]
    winner_bot = players[winner]["bot"] if 0 <= winner < len(players) else ""
    return {
        "winnerSeat": int(winner),
        "winnerBot": winner_bot,
        "players": players,
        "logs": list(logs),
        "telemetry": list(final_state.get("telemetry_history", []) or []),
        "finalSpotPrice": int(final_state.get("spot_price", 0)),
    }


def _run_single_simulation(game_type: str, seed: int, classes: list[type], vol_mode: str) -> dict[str, Any]:
    bots = [cls() for cls in classes]
    if game_type == "gold_rush":
        winner, final_state, logs = gr.simulate_game(seed, bots=bots)
    else:
        winner, final_state, logs = cm.simulate_game(seed, bots=bots, vol_mode=vol_mode)
    telemetry = list(final_state.get("telemetry_history", []) or [])
    by_round = _rows_from_telemetry(telemetry, game_type)
    final_nws = [float(p.get("net_worth", 0.0)) for p in final_state.get("players", [])]
    final_spot = by_round[-1]["avg_spot_price"] if by_round else 0.0
    summary = {
        "gamesRun": 1,
        "avgWinnerNW": float(final_state.get("players", [])[winner].get("net_worth", 0.0)) if final_state.get("players") else 0.0,
        "avgFinalNW": _mean(final_nws),
        "highestNWObserved": max(final_nws) if final_nws else 0.0,
        "lowestNWObserved": min(final_nws) if final_nws else 0.0,
        "pctGamesSpotHit500Plus": 100.0 if any(int(s.get("spot_price", 0)) >= 500 for s in telemetry) else 0.0,
        "pctGamesSpotHit1000": 100.0 if any(int(s.get("spot_price", 0)) >= 1000 for s in telemetry) else 0.0,
        "avgFinalSpotPrice": float(final_spot),
    }
    ranks = _avg_rankings_desc(final_nws)
    bot_stats = []
    for idx, player in enumerate(final_state.get("players", [])):
        bot_stats.append(
            {
                "bot": str(player.get("bot", "")),
                "appearances": 1,
                "wins": 1 if idx == winner else 0,
                "winRate": 1.0 if idx == winner else 0.0,
                "avgNW": float(player.get("net_worth", 0.0)),
                "avgFinish": float(ranks[idx]) if idx < len(ranks) else 0.0,
                "avgCash": float(player.get("cash", 0.0)),
                "avgGold": float(player.get("gold_hand", 0.0)),
            }
        )
    return {
        "mode": "single",
        "gameType": game_type,
        "seed": int(seed),
        "nGames": 1,
        "lineup": [cls.name for cls in classes],
        "summary": summary,
        "botStats": bot_stats,
        "byRound": by_round,
        "sampleGame": _build_sample_game_payload(winner, final_state, logs),
    }


def _run_batch_simulation(
    game_type: str,
    seed: int,
    n_games: int,
    classes: list[type],
    vol_mode: str,
    progress_cb: Optional[Callable[[int, int], None]] = None,
) -> dict[str, Any]:
    bot_stats: dict[str, dict[str, float]] = {}
    round_accum: dict[int, dict[str, float]] = {}
    round_counts: dict[int, int] = {}
    winner_nws: list[float] = []
    final_avg_nws: list[float] = []
    final_spots: list[float] = []
    observed_nws: list[float] = []
    spot_500_games = 0
    spot_1000_games = 0

    for game_index in range(n_games):
        sim_seed = int(seed) + game_index
        rotated = _rotate_classes(classes, game_index % len(classes))
        bots = [cls() for cls in rotated]
        if game_type == "gold_rush":
            winner, final_state, _logs = gr.simulate_game(sim_seed, bots=bots)
        else:
            winner, final_state, _logs = cm.simulate_game(sim_seed, bots=bots, vol_mode=vol_mode)

        telemetry = list(final_state.get("telemetry_history", []) or [])
        by_round_rows = _rows_from_telemetry(telemetry, game_type)
        _merge_round_rows(round_accum, round_counts, by_round_rows)

        players = list(final_state.get("players", []) or [])
        final_nws = [float(p.get("net_worth", 0.0)) for p in players]
        ranks = _avg_rankings_desc(final_nws)
        if players and 0 <= int(winner) < len(players):
            winner_nws.append(float(players[int(winner)].get("net_worth", 0.0)))
        final_avg_nws.append(_mean(final_nws))
        observed_nws.extend(final_nws)
        if by_round_rows:
            final_spots.append(float(by_round_rows[-1].get("avg_spot_price", 0.0)))
        if any(int(s.get("spot_price", 0)) >= 500 for s in telemetry):
            spot_500_games += 1
        if any(int(s.get("spot_price", 0)) >= 1000 for s in telemetry):
            spot_1000_games += 1

        for seat, player in enumerate(players):
            name = str(player.get("bot", ""))
            stat = bot_stats.setdefault(
                name,
                {
                    "bot": name,
                    "appearances": 0.0,
                    "wins": 0.0,
                    "nw_sum": 0.0,
                    "finish_sum": 0.0,
                    "cash_sum": 0.0,
                    "gold_sum": 0.0,
                },
            )
            stat["appearances"] += 1.0
            stat["wins"] += 1.0 if seat == int(winner) else 0.0
            stat["nw_sum"] += float(player.get("net_worth", 0.0))
            stat["finish_sum"] += float(ranks[seat]) if seat < len(ranks) else 0.0
            stat["cash_sum"] += float(player.get("cash", 0.0))
            stat["gold_sum"] += float(player.get("gold_hand", 0.0))

        if progress_cb is not None:
            progress_cb(game_index + 1, n_games)

    bot_rows = []
    for stat in bot_stats.values():
        appearances = max(1.0, stat["appearances"])
        bot_rows.append(
            {
                "bot": stat["bot"],
                "appearances": int(stat["appearances"]),
                "wins": int(stat["wins"]),
                "winRate": float(stat["wins"]) / appearances,
                "avgNW": float(stat["nw_sum"]) / appearances,
                "avgFinish": float(stat["finish_sum"]) / appearances,
                "avgCash": float(stat["cash_sum"]) / appearances,
                "avgGold": float(stat["gold_sum"]) / appearances,
            }
        )
    bot_rows.sort(key=lambda row: (row["winRate"], row["avgNW"]), reverse=True)

    den = float(max(1, n_games))
    return {
        "mode": "batch",
        "gameType": game_type,
        "seed": int(seed),
        "nGames": int(n_games),
        "lineup": [cls.name for cls in classes],
        "summary": {
            "gamesRun": int(n_games),
            "avgWinnerNW": _mean(winner_nws),
            "avgFinalNW": _mean(final_avg_nws),
            "highestNWObserved": max(observed_nws) if observed_nws else 0.0,
            "lowestNWObserved": min(observed_nws) if observed_nws else 0.0,
            "pctGamesSpotHit500Plus": 100.0 * float(spot_500_games) / den,
            "pctGamesSpotHit1000": 100.0 * float(spot_1000_games) / den,
            "avgFinalSpotPrice": _mean(final_spots),
        },
        "botStats": bot_rows,
        "byRound": _finalize_round_rows(round_accum, round_counts),
    }


class HumanBotGR(gr.BaseBot):
    name = "Human"

    def __init__(self) -> None:
        super().__init__()
        self.pending_action: Optional[Any] = None
        self.pending_followup_actions: list[Any] = []

    def pre_main_secondary(self, sim: Any, pid: int) -> None:
        return

    def post_main_secondary(self, sim: Any, pid: int) -> None:
        return

    def choose_main_action(self, sim: Any, pid: int, legal: list[Any]) -> Any:
        if self.pending_action in legal:
            return self.pending_action
        return legal[0]

    def choose_followup_action(self, sim: Any, pid: int, category: str, legal: list[Any], step_index: int) -> Any:
        if self.pending_followup_actions:
            act = self.pending_followup_actions.pop(0)
            if act in legal:
                return act
        return None


class HumanBotCM(cm.BaseBot):
    name = "Human"

    def pre_main_secondary(self, sim: Any, pid: int) -> None:
        return

    def post_main_secondary(self, sim: Any, pid: int) -> None:
        return


@dataclass
class SimulationJob:
    job_id: int
    game_type: str
    seed: int
    n_games: int
    lineup: list[str]
    vol_mode: str
    status: str = "queued"
    progress: float = 0.0
    completed_games: int = 0
    total_games: int = 0
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    error: str = ""
    result: Optional[dict[str, Any]] = None

    def payload(self) -> dict[str, Any]:
        return {
            "jobId": self.job_id,
            "gameType": self.game_type,
            "seed": self.seed,
            "nGames": self.n_games,
            "lineup": list(self.lineup),
            "volMode": self.vol_mode,
            "status": self.status,
            "progress": self.progress,
            "completedGames": self.completed_games,
            "totalGames": self.total_games,
            "createdAt": self.created_at,
            "startedAt": self.started_at,
            "finishedAt": self.finished_at,
            "error": self.error,
            "result": self.result,
        }


@dataclass
class GameSession:
    game_id: int
    game_type: str
    sim: Any
    human_pids: list[int]
    human_bots: dict[int, Any]
    vol_mode: str
    round_in_progress: bool = False
    round_first_pid: int = 0
    turn_offset: int = 0
    awaiting_human: bool = False
    human_turn_initialized: bool = False
    human_main_taken: bool = False
    human_main_category: str = ""
    bonus_category: Optional[str] = None
    bonus_remaining: int = 0
    bonus_used: int = 0
    bonus_allowed_categories: list[str] = field(default_factory=list)
    game_over: bool = False
    final_results: Optional[dict[str, Any]] = None
    last_bot_action: str = ""
    error: str = ""

    def num_players(self) -> int:
        return gr.NUM_PLAYERS if self.game_type == "gold_rush" else cm.NUM_PLAYERS

    def round_total(self) -> int:
        return gr.ROUND_TOTAL if self.game_type == "gold_rush" else cm.ROUND_TOTAL

    def _reset_human_flags(self) -> None:
        self.human_turn_initialized = False
        self.human_main_taken = False
        self.human_main_category = ""
        self.bonus_category = None
        self.bonus_remaining = 0
        self.bonus_used = 0
        self.bonus_allowed_categories = []

    def current_turn_pid(self) -> Optional[int]:
        if not self.round_in_progress:
            return None
        if self.turn_offset >= self.num_players():
            return None
        return (self.round_first_pid + self.turn_offset) % self.num_players()

    def is_human_turn(self) -> bool:
        pid = self.current_turn_pid()
        return pid is not None and self.awaiting_human and pid in self.human_pids

    def active_human_pid(self) -> Optional[int]:
        pid = self.current_turn_pid()
        if pid is None or pid not in self.human_pids:
            return None
        return int(pid)

    def _set_error(self, message: str) -> None:
        self.error = str(message)

    def _clear_error(self) -> None:
        self.error = ""

    def _player_snapshot_gold(self, p: Any) -> dict[str, Any]:
        return {
            "pid": int(p.pid),
            "bot_name": str(p.bot_name),
            "cash": int(p.cash),
            "gold_hand": int(p.gold_hand),
            "ore_count": int(len(p.ore_hand)),
            "ore_cards": [str(x) for x in p.ore_hand],
            "commerce_held": int(len(p.commerce_held)),
            "commerce_held_cards": [str(c.name) for c in p.commerce_held],
            "upgrades_industrialist": int(self.sim.upgrade_count(p, gr.UPGRADE_INDUSTRIALIST)),
            "upgrades_merchant": int(self.sim.upgrade_count(p, gr.UPGRADE_MERCHANT)),
            "illegal_blocked": int(p.illegal_blocked_total),
            "net_worth": int(self.sim.net_worth(p.pid)),
            "eliminated": bool(getattr(p, "eliminated", False)),
        }

    def _player_snapshot_capital(self, p: Any) -> dict[str, Any]:
        return {
            "pid": int(p.pid),
            "bot_name": str(p.bot_name),
            "cash": int(p.cash),
            "gold_hand": int(p.gold_hand),
            "debt_tokens": int(p.debt_tokens),
            "yellow_debt_tokens": int(p.yellow_debt_tokens),
            "red_debt_tokens": int(p.red_debt_tokens),
            "gold_collateral": int(p.gold_collateral),
            "cash_collateral": int(p.cash_collateral),
            "futures_long": int(p.futures_long),
            "futures_short": int(p.futures_short),
            "commerce_held": int(len(p.commerce_held)),
            "commerce_held_cards": [str(c.name) for c in p.commerce_held],
            "upgrades_merchant": int(self.sim.upgrade_count(p, cm.UPGRADE_MERCHANT)),
            "upgrades_financier": int(self.sim.upgrade_count(p, cm.UPGRADE_FINANCIER)),
            "illegal_blocked": int(p.illegal_blocked_total),
            "eliminated": bool(p.eliminated),
            "elimination_cause": str(p.elimination_cause),
            "net_worth": int(self.sim.net_worth(p.pid)),
        }

    def snapshot(self) -> dict[str, Any]:
        if self.game_type == "gold_rush":
            top_text = "No commerce contracts available."
            if self.sim.s.commerce_pile:
                top_text = _gold_contract_text(self.sim.s.commerce_pile[0])
            data = {
                "game_type": self.game_type,
                "title": "AU: Gold Rush",
                "board_key": "goldRush",
                "round_index": int(self.sim.s.round_index),
                "round_total": int(gr.ROUND_TOTAL),
                "num_players": int(gr.NUM_PLAYERS),
                "phase": str(self.sim.phase()),
                "spot_price": int(self.sim.spot_price()),
                "spot_idx": int(self.sim.s.spot_idx),
                "track_levels": [int(x) for x in gr.TRACK_LEVELS],
                "current_event": str(self.sim.s.current_event or "(not revealed yet)"),
                "top_commerce_text": top_text,
                "commerce_pile": [
                    {
                        "name": str(card.name),
                        "text": _gold_contract_text(card),
                    }
                    for card in self.sim.s.commerce_pile[:6]
                ],
                "public_gold_pool": int(self.sim.s.public_gold_pool),
                "external_gold_pool": int(self.sim.s.gold_supply_remaining),
                "gold_supply_remaining": int(self.sim.s.gold_supply_remaining),
                "ore_deck_remaining": int(len(self.sim.s.ore_deck)),
                "ore_discard_remaining": int(len(self.sim.s.ore_discard)),
                "commerce_pile_size": int(len(self.sim.s.commerce_pile)),
                "players": [self._player_snapshot_gold(p) for p in self.sim.s.players],
                "telemetry_snapshots": int(len(self.sim.s.telemetry_history)),
            }
        else:
            top_text = "No commerce contracts available."
            if self.sim.s.commerce_pile:
                top_text = _capital_card_text(self.sim.s.commerce_pile[0])
            data = {
                "game_type": self.game_type,
                "title": "AU: The Golden Trade",
                "board_key": "goldenTrade",
                "round_index": int(self.sim.s.round_index),
                "round_total": int(cm.ROUND_TOTAL),
                "num_players": int(cm.NUM_PLAYERS),
                "phase": str(self.sim.phase()),
                "spot_price": int(self.sim.spot_price()),
                "spot_idx": int(self.sim.s.spot_idx),
                "futures_price": int(self.sim.futures_price()),
                "futures_idx": int(self.sim.s.futures_idx),
                "track_levels": [int(x) for x in cm.TRACK_LEVELS],
                "current_event": str(self.sim.s.current_event or "(not revealed yet)"),
                "top_commerce_text": top_text,
                "commerce_pile": [
                    {
                        "name": str(card.name),
                        "text": _capital_card_text(card),
                        "type": str(getattr(card, "card_type", "CONTRACT")),
                    }
                    for card in self.sim.s.commerce_pile[:6]
                ],
                "public_gold_pool": int(self.sim.s.public_gold_pool),
                "external_gold_pool": int(self.sim.s.external_gold_pool),
                "futures_cards_remaining": int(self.sim.s.futures_cards_remaining),
                "commerce_pile_size": int(len(self.sim.s.commerce_pile)),
                "players": [self._player_snapshot_capital(p) for p in self.sim.s.players],
                "telemetry_snapshots": int(len(self.sim.s.telemetry_history)),
            }
        return data

    def state_payload(self) -> dict[str, Any]:
        return {
            "gameId": self.game_id,
            "gameType": self.game_type,
            "humanPid": self.active_human_pid(),
            "humanPids": list(self.human_pids),
            "volMode": self.vol_mode,
            "roundInProgress": self.round_in_progress,
            "roundFirstPid": self.round_first_pid,
            "turnOffset": self.turn_offset,
            "awaitingHuman": self.awaiting_human,
            "humanTurnInitialized": self.human_turn_initialized,
            "humanMainTaken": self.human_main_taken,
            "humanMainCategory": self.human_main_category,
            "bonusCategory": self.bonus_category,
            "bonusRemaining": self.bonus_remaining,
            "bonusUsed": self.bonus_used,
            "bonusAllowedCategories": self.bonus_allowed_categories,
            "gameOver": self.game_over,
            "finalResults": self.final_results,
            "lastBotAction": self.last_bot_action,
            "error": self.error,
            "snapshot": self.snapshot(),
        }

    def logs(self, start: int = 0) -> dict[str, Any]:
        safe_start = max(0, int(start))
        lines = [str(x) for x in self.sim.s.logs[safe_start:]]
        return {"lines": lines, "next_index": safe_start + len(lines)}

    def telemetry(self) -> dict[str, Any]:
        return {
            "count": len(self.sim.s.telemetry_history),
            "history": list(self.sim.s.telemetry_history),
        }

    def _capture_last_bot_action(self, pid: int, start_idx: int) -> None:
        tail = self.sim.s.logs[start_idx:]
        marker = f"P{pid} MAIN "
        mains = [line for line in tail if marker in str(line)]
        self.last_bot_action = f"P{pid}: {mains[-1].strip()}" if mains else f"P{pid}: (no main action logged)"

    def _maybe_finalize(self) -> None:
        if self.game_over:
            return
        if self.sim.s.round_index < self.round_total():
            return
        if self.game_type == "gold_rush":
            self.sim.maybe_force_final_futures_settlement()
        net_worths = [int(self.sim.net_worth(i)) for i in range(self.num_players())]
        best = max(net_worths)
        top = [i for i, value in enumerate(net_worths) if value == best]
        winner = int(self.sim.rng.choice(top))
        self.final_results = {"winner": winner, "net_worths": net_worths}
        self.game_over = True
        self.awaiting_human = False
        self.round_in_progress = False
        self._reset_human_flags()

    def _start_round_if_needed(self) -> None:
        if self.game_over or self.round_in_progress:
            return
        if hasattr(self.sim, "maybe_apply_mania_bear_trigger"):
            self.sim.maybe_apply_mania_bear_trigger()
        if self.sim.s.round_index >= self.round_total():
            self._maybe_finalize()
            return
        self.sim.resolve_round_events()
        self.sim.maybe_roll_market_die_round()
        self.round_first_pid = self.sim.s.round_index % self.num_players()
        self.turn_offset = 0
        self.round_in_progress = True
        self.awaiting_human = False
        self._reset_human_flags()

    def _end_round_cleanup(self) -> None:
        if self.game_type == "gold_rush":
            endgame_now = bool(self.sim.resolve_end_of_round())
            if endgame_now:
                self.sim.s.round_index = gr.ROUND_TOTAL
            else:
                self.sim.s.round_index += 1
        else:
            self.sim.resolve_end_of_round()
            self.sim.round_spot_history.append(self.sim.spot_price())
            self.sim.s.round_index += 1
        self.round_in_progress = False
        self.awaiting_human = False
        self._reset_human_flags()
        self._maybe_finalize()

    def _begin_human_turn(self) -> None:
        pid = self.active_human_pid()
        if pid is None:
            return
        p = self.sim.s.players[pid]
        p.bought_upgrade_types_turn.clear()
        if self.game_type == "gold_rush":
            human_bot = self.human_bots.get(pid)
            if human_bot is not None:
                human_bot.pending_followup_actions = []
            self.sim.log(
                f"  P{pid} {p.bot_name} turn start | cash={p.cash} gold={p.gold_hand} "
                f"ore={len(p.ore_hand)} held={len(p.commerce_held)} "
                f"upg(I={self.sim.upgrade_count(p, gr.UPGRADE_INDUSTRIALIST)},"
                f"M={self.sim.upgrade_count(p, gr.UPGRADE_MERCHANT)}) spot={self.sim.spot_price()}"
            )
        else:
            p.sync_debt_totals()
            self.sim.log(
                f"  P{pid} {p.bot_name} turn start | cash={p.cash} gold={p.gold_hand} "
                f"debt(Y={p.yellow_debt_tokens},R={p.red_debt_tokens},T={p.debt_tokens}) "
                f"collat(gold={p.gold_collateral},cash={p.cash_collateral}) "
                f"fut(L={p.futures_long},S={p.futures_short}) held={len(p.commerce_held)} "
                f"upg(M={self.sim.upgrade_count(p, cm.UPGRADE_MERCHANT)},"
                f"F={self.sim.upgrade_count(p, cm.UPGRADE_FINANCIER)}) "
                f"spot={self.sim.spot_price()} futures_px={self.sim.futures_price()} "
                f"exchange_pool={self.sim.s.public_gold_pool} external_pool={self.sim.s.external_gold_pool}"
            )
        self.human_turn_initialized = True

    def _refresh_human_bonus_state(self) -> None:
        pid = self.active_human_pid()
        if pid is None or not self.human_main_taken:
            self.human_main_category = self.human_main_category if self.human_main_taken else ""
            self.bonus_category = None
            self.bonus_remaining = 0
            self.bonus_allowed_categories = []
            return
        category = str(self.human_main_category or "").strip()
        if not category:
            self.bonus_category = None
            self.bonus_remaining = 0
            self.bonus_allowed_categories = []
            return
        if self.game_type == "gold_rush":
            p = self.sim.s.players[pid]
            total = int(self.sim.category_bonus_actions(p, category))
            remaining = max(0, total - int(self.bonus_used))
            self.bonus_remaining = remaining
            self.bonus_category = category if remaining > 0 else None
            self.bonus_allowed_categories = [category] if remaining > 0 else []
            return
        p = self.sim.s.players[pid]
        slots, allowed = self.sim._allowed_bonus_categories(p, category)
        remaining = max(0, int(slots) - int(self.bonus_used))
        self.bonus_remaining = remaining
        self.bonus_allowed_categories = sorted(str(x) for x in allowed) if remaining > 0 else []
        self.bonus_category = None

    def legal_actions_for_human(self) -> list[dict[str, Any]]:
        pid = self.active_human_pid()
        if pid is None or not self.is_human_turn():
            return []
        self._refresh_human_bonus_state()
        all_actions = [_normalize_action_dict(self.game_type, self.sim, a) for a in self.sim.legal_main_actions(pid)]
        if not self.human_main_taken:
            return all_actions
        if self.bonus_remaining <= 0:
            return []
        if self.game_type == "gold_rush" and self.bonus_category:
            return [a for a in all_actions if str(a["category"]) == str(self.bonus_category)]
        if self.game_type == "capital_markets" and self.bonus_allowed_categories:
            allowed = set(self.bonus_allowed_categories)
            return [a for a in all_actions if str(a["category"]) in allowed]
        return []

    def step_one(self) -> dict[str, Any]:
        if self.game_over:
            return self.state_payload()
        self._clear_error()
        self._maybe_finalize()
        if self.game_over:
            return self.state_payload()
        self._start_round_if_needed()
        if self.game_over:
            return self.state_payload()
        if self.turn_offset >= self.num_players():
            self._end_round_cleanup()
            return self.state_payload()
        pid = self.current_turn_pid()
        assert pid is not None
        self.sim.maybe_roll_market_die_turn(pid)
        if pid in self.human_pids:
            self.awaiting_human = True
            if not self.human_turn_initialized:
                self._begin_human_turn()
            return self.state_payload()
        start_idx = len(self.sim.s.logs)
        self.sim.run_turn(pid)
        self._capture_last_bot_action(pid, start_idx)
        self.turn_offset += 1
        if self.turn_offset >= self.num_players():
            self._end_round_cleanup()
            return self.state_payload()
        next_pid = self.current_turn_pid()
        if next_pid is not None and next_pid in self.human_pids:
            self.awaiting_human = True
            if not self.human_turn_initialized:
                self._begin_human_turn()
        return self.state_payload()

    def autoplay(self, max_steps: int = 5000) -> dict[str, Any]:
        steps = 0
        while steps < max_steps and not self.game_over:
            state = self.step_one()
            steps += 1
            if self.awaiting_human:
                break
        if steps >= max_steps and not self.awaiting_human and not self.game_over:
            self._set_error("Autoplay hit safety limit.")
        return self.state_payload()

    def _ensure_human_turn(self) -> None:
        if not self.human_pids:
            raise HTTPException(status_code=400, detail="This session has no human seat.")
        if not self.is_human_turn():
            raise HTTPException(status_code=400, detail="Not currently awaiting a human turn.")

    def execute_human_main(self, payload: ActionPayload) -> dict[str, Any]:
        self._ensure_human_turn()
        self._refresh_human_bonus_state()
        legal = self.legal_actions_for_human()
        action = _decode_action(self.game_type, payload)
        match = any(
            str(a["kind"]) == str(action.kind)
            and int(a["qty"]) == int(getattr(action, "qty", 1))
            and str(a["mode"]) == str(getattr(action, "mode", ""))
            for a in legal
        )
        if not match:
            raise HTTPException(status_code=400, detail="Selected action is not legal right now.")
        pid = self.active_human_pid()
        if pid is None:
            raise HTTPException(status_code=400, detail="No active human turn.")
        if self.game_type == "gold_rush" and self.human_main_taken and self.bonus_remaining > 0 and self.bonus_category:
            human_bot = self.human_bots.get(pid)
            if human_bot is None:
                raise HTTPException(status_code=400, detail="Missing human controller for Gold Rush.")
            human_bot.pending_followup_actions = [action]
            self.sim.execute_followup_actions(pid, self.bonus_category, 1)
            self.bonus_used += 1
        else:
            self.sim.execute_main_action(pid, action)
            if not self.human_main_taken:
                self.human_main_taken = True
                self.human_main_category = str(self.sim.action_category(str(action.kind)))
                self.bonus_used = 0
            else:
                self.bonus_used += 1
        self.sim.validate_state("after human main action")
        self._refresh_human_bonus_state()
        self._clear_error()
        return self.state_payload()

    def execute_secondary_buy_upgrade(self, payload: SecondaryBuyUpgradePayload) -> dict[str, Any]:
        self._ensure_human_turn()
        pid = self.active_human_pid()
        if pid is None:
            raise HTTPException(status_code=400, detail="No active human turn.")
        self.sim.buy_upgrade(pid, payload.upgrade, free=False)
        self.sim.validate_state("after secondary buy upgrade")
        return self.state_payload()

    def execute_secondary_sell_ore(self, payload: SecondarySellOrePayload) -> dict[str, Any]:
        self._ensure_human_turn()
        if self.game_type != "gold_rush":
            raise HTTPException(status_code=400, detail="Ore sale is only available in Gold Rush.")
        pid = self.active_human_pid()
        if pid is None:
            raise HTTPException(status_code=400, detail="No active human turn.")
        sold = self.sim.sell_ore_cards(pid, [payload.card_name] * max(1, payload.qty))
        self.sim.validate_state("after secondary sell ore")
        state = self.state_payload()
        state["secondaryResult"] = {"sold": sold}
        return state

    def execute_secondary_repay(self, payload: SecondaryRepayPayload) -> dict[str, Any]:
        self._ensure_human_turn()
        if self.game_type != "capital_markets":
            raise HTTPException(status_code=400, detail="Debt repay is only available in The Golden Trade.")
        pid = self.active_human_pid()
        if pid is None:
            raise HTTPException(status_code=400, detail="No active human turn.")
        self.sim.repay_debt_secondary(pid, payload.debt_type, payload.pay_with, payload.qty)
        self.sim.validate_state("after secondary repay debt")
        return self.state_payload()

    def execute_secondary_emergency_borrow(self, payload: SecondaryEmergencyBorrowPayload) -> dict[str, Any]:
        self._ensure_human_turn()
        if self.game_type != "capital_markets":
            raise HTTPException(status_code=400, detail="Emergency borrow is only available in The Golden Trade.")
        pid = self.active_human_pid()
        if pid is None:
            raise HTTPException(status_code=400, detail="No active human turn.")
        self.sim.emergency_borrow_secondary(pid, payload.debt_type, payload.qty)
        self.sim.validate_state("after secondary emergency borrow")
        return self.state_payload()

    def end_human_turn(self) -> dict[str, Any]:
        self._ensure_human_turn()
        pid = self.active_human_pid()
        if pid is None:
            raise HTTPException(status_code=400, detail="No active human turn.")
        if not self.human_main_taken and self.sim.legal_main_actions(pid):
            raise HTTPException(status_code=400, detail="Execute one legal main action before ending your turn.")
        self.turn_offset += 1
        self.awaiting_human = False
        self._reset_human_flags()
        self.sim.validate_state("end_human_turn")
        return self.autoplay()


def _build_gold_rush_session(game_id: int, payload: CreateGamePayload) -> GameSession:
    bots: list[Any] = []
    human_bots: dict[int, HumanBotGR] = {}
    explicit_human_seats = {
        int(seat) % gr.NUM_PLAYERS
        for seat in payload.human_seats
        if isinstance(seat, int) or str(seat).lstrip("-").isdigit()
    }
    if explicit_human_seats:
        human_seats: set[int] = explicit_human_seats
    else:
        count = max(0, min(gr.NUM_PLAYERS, int(payload.human_player_count)))
        start_seat = 0 if payload.human_seat is None else int(payload.human_seat) % gr.NUM_PLAYERS
        if count <= 0:
            human_seats = set()
        else:
            human_seats = {(start_seat + offset) % gr.NUM_PLAYERS for offset in range(count)}
    fallback = _fallback_bot_id("gold_rush")
    for seat in range(gr.NUM_PLAYERS):
        if seat in human_seats:
            human_bot = HumanBotGR()
            human_bots[seat] = human_bot
            bots.append(human_bot)
            continue
        preferred = payload.bot_ids_by_seat[seat] if seat < len(payload.bot_ids_by_seat) else fallback
        cls = gr.BOT_REGISTRY.get(str(preferred), gr.UpgradeROI_v4)
        bots.append(cls())
    sim = gr.Simulator(rng=random.Random(payload.seed), bots=bots, log_enabled=True)
    return GameSession(
        game_id=game_id,
        game_type="gold_rush",
        sim=sim,
        human_pids=sorted(human_seats),
        human_bots=human_bots,
        vol_mode="per_round",
    )


def _build_capital_session(game_id: int, payload: CreateGamePayload) -> GameSession:
    bots: list[Any] = []
    human_bots: dict[int, HumanBotCM] = {}
    explicit_human_seats = {
        int(seat) % cm.NUM_PLAYERS
        for seat in payload.human_seats
        if isinstance(seat, int) or str(seat).lstrip("-").isdigit()
    }
    if explicit_human_seats:
        human_seats: set[int] = explicit_human_seats
    else:
        count = max(0, min(cm.NUM_PLAYERS, int(payload.human_player_count)))
        start_seat = 0 if payload.human_seat is None else int(payload.human_seat) % cm.NUM_PLAYERS
        if count <= 0:
            human_seats = set()
        else:
            human_seats = {(start_seat + offset) % cm.NUM_PLAYERS for offset in range(count)}
    fallback = _fallback_bot_id("capital_markets")
    vol_mode = payload.vol_mode if payload.vol_mode in ("per_round", "per_turn") else cm.DEFAULT_VOL_MODE
    for seat in range(cm.NUM_PLAYERS):
        if seat in human_seats:
            human_bot = HumanBotCM()
            human_bots[seat] = human_bot
            bots.append(human_bot)
            continue
        preferred = payload.bot_ids_by_seat[seat] if seat < len(payload.bot_ids_by_seat) else fallback
        cls = cm.BOT_REGISTRY.get(str(preferred), cm.CapitalMarketsMaster)
        bots.append(cls())
    sim = cm.Simulator(rng=random.Random(payload.seed), bots=bots, log_enabled=True, vol_mode=vol_mode)
    return GameSession(
        game_id=game_id,
        game_type="capital_markets",
        sim=sim,
        human_pids=sorted(human_seats),
        human_bots=human_bots,
        vol_mode=vol_mode,
    )


def _make_game_info(game_type: str) -> dict[str, Any]:
    if game_type == "gold_rush":
        return {
            "game_type": "gold_rush",
            "title": "AU: Gold Rush",
            "constants": {
                "num_players": int(gr.NUM_PLAYERS),
                "round_total": int(gr.ROUND_TOTAL),
                "track_levels": [int(x) for x in gr.TRACK_LEVELS],
            },
            "bot_ids": sorted(str(k) for k in gr.BOT_REGISTRY.keys()),
            "default_bot": _fallback_bot_id("gold_rush"),
            "vol_modes": ["per_round"],
        }
    return {
        "game_type": "capital_markets",
        "title": "AU: The Golden Trade",
        "constants": {
            "num_players": int(cm.NUM_PLAYERS),
            "round_total": int(cm.ROUND_TOTAL),
            "track_levels": [int(x) for x in cm.TRACK_LEVELS],
        },
        "bot_ids": sorted(str(k) for k in cm.BOT_REGISTRY.keys()),
        "default_bot": _fallback_bot_id("capital_markets"),
        "vol_modes": ["per_round", "per_turn"],
    }


ALLOWED_ORIGINS = [origin.strip() for origin in os.getenv("AU_CORS_ALLOW_ORIGINS", "*").split(",") if origin.strip()]

app = FastAPI(title="AU Engine API", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS or ["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

CLIENT_PUBLIC.mkdir(parents=True, exist_ok=True)
ASSET_MANIFEST = prepare_assets()
CLIENT_DIST = ROOT / "au-client" / "dist"

if (CLIENT_PUBLIC / "assets").exists():
    app.mount("/assets", StaticFiles(directory=CLIENT_PUBLIC / "assets"), name="assets")
if CONFIG_DIR.exists():
    app.mount("/config", StaticFiles(directory=CONFIG_DIR), name="config")

_sessions: dict[int, GameSession] = {}
_id_source = count(1)
_simulation_jobs: dict[int, SimulationJob] = {}
_simulation_id_source = count(1)


def _get_session(game_id: int) -> GameSession:
    if game_id not in _sessions:
        raise HTTPException(status_code=404, detail=f"Unknown game id {game_id}")
    return _sessions[game_id]


def _get_simulation_job(job_id: int) -> SimulationJob:
    if job_id not in _simulation_jobs:
        raise HTTPException(status_code=404, detail=f"Unknown simulation job id {job_id}")
    return _simulation_jobs[job_id]


def _run_simulation_job(job: SimulationJob, payload: CreateSimulationPayload) -> None:
    job.status = "running"
    job.started_at = time.time()
    job.total_games = int(payload.n_games)
    try:
        classes = _resolve_bot_classes(payload.game_type, payload.bot_ids_by_seat)

        def progress(done: int, total: int) -> None:
            job.completed_games = int(done)
            job.total_games = int(total)
            job.progress = float(done) / float(max(1, total))

        if int(payload.n_games) <= 1:
            job.result = _run_single_simulation(
                game_type=payload.game_type,
                seed=int(payload.seed),
                classes=classes,
                vol_mode=payload.vol_mode,
            )
            job.completed_games = 1
            job.total_games = 1
            job.progress = 1.0
        else:
            job.result = _run_batch_simulation(
                game_type=payload.game_type,
                seed=int(payload.seed),
                n_games=int(payload.n_games),
                classes=classes,
                vol_mode=payload.vol_mode,
                progress_cb=progress,
            )
            job.completed_games = int(payload.n_games)
            job.total_games = int(payload.n_games)
            job.progress = 1.0
        job.status = "completed"
    except Exception as exc:  # pragma: no cover - defensive surface for demo runtime
        job.status = "failed"
        job.error = f"{type(exc).__name__}: {exc}"
        job.result = {
            "traceback": traceback.format_exc(limit=12),
        }
    finally:
        job.finished_at = time.time()


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True, "service": "au-engine-api", "origins": ALLOWED_ORIGINS or ["*"]}


@app.get("/api/game-info/{game_type}")
def game_info(game_type: str) -> dict[str, Any]:
    if game_type not in {"gold_rush", "capital_markets"}:
        raise HTTPException(status_code=400, detail="game_type must be gold_rush or capital_markets")
    return _make_game_info(game_type)


@app.get("/api/assets/manifest")
def asset_manifest(request: Request) -> dict[str, Any]:
    origin = str(request.base_url).rstrip("/")

    def absolutize(value: Any) -> Any:
        if isinstance(value, str) and value.startswith("/"):
            return f"{origin}{value}"
        if isinstance(value, dict):
            return {key: absolutize(item) for key, item in value.items()}
        if isinstance(value, list):
            return [absolutize(item) for item in value]
        return value

    return absolutize(ASSET_MANIFEST)


@app.get("/api/config/board")
def board_config() -> Any:
    config_path = CONFIG_DIR / "board_config.json"
    if not config_path.exists():
        raise HTTPException(status_code=404, detail="board_config.json not found")
    return json.loads(config_path.read_text(encoding="utf-8"))


@app.post("/api/games")
def create_game(payload: CreateGamePayload) -> dict[str, Any]:
    game_id = next(_id_source)
    if payload.game_type == "gold_rush":
        session = _build_gold_rush_session(game_id, payload)
    elif payload.game_type == "capital_markets":
        session = _build_capital_session(game_id, payload)
    else:
        raise HTTPException(status_code=400, detail="Unsupported game_type")
    _sessions[game_id] = session
    return {
        "gameId": game_id,
        "state": session.state_payload(),
        "gameInfo": _make_game_info(payload.game_type),
    }


@app.post("/api/simulations")
def create_simulation(payload: CreateSimulationPayload) -> dict[str, Any]:
    if payload.game_type not in {"gold_rush", "capital_markets"}:
        raise HTTPException(status_code=400, detail="Unsupported game_type")
    if payload.game_type == "gold_rush":
        vol_mode = "per_round"
    else:
        vol_mode = payload.vol_mode if payload.vol_mode in {"per_round", "per_turn"} else cm.DEFAULT_VOL_MODE
        payload = payload.model_copy(update={"vol_mode": vol_mode})

    job_id = next(_simulation_id_source)
    lineup = [cls.name for cls in _resolve_bot_classes(payload.game_type, payload.bot_ids_by_seat)]
    job = SimulationJob(
        job_id=job_id,
        game_type=payload.game_type,
        seed=int(payload.seed),
        n_games=int(payload.n_games),
        lineup=lineup,
        vol_mode=payload.vol_mode,
        total_games=int(payload.n_games),
    )
    _simulation_jobs[job_id] = job
    thread = threading.Thread(target=_run_simulation_job, args=(job, payload), daemon=True)
    thread.start()
    return job.payload()


@app.get("/api/simulations/{job_id}")
def get_simulation(job_id: int) -> dict[str, Any]:
    return _get_simulation_job(job_id).payload()


@app.get("/api/games/{game_id}/state")
def get_state(game_id: int) -> dict[str, Any]:
    return _get_session(game_id).state_payload()


@app.get("/api/games/{game_id}/logs")
def get_logs(game_id: int, start: int = Query(default=0, ge=0)) -> dict[str, Any]:
    return _get_session(game_id).logs(start)


@app.get("/api/games/{game_id}/telemetry")
def get_telemetry(game_id: int) -> dict[str, Any]:
    return _get_session(game_id).telemetry()


@app.get("/api/games/{game_id}/legal-actions")
def get_legal_actions(game_id: int) -> dict[str, Any]:
    session = _get_session(game_id)
    return {"actions": session.legal_actions_for_human()}


@app.post("/api/games/{game_id}/step")
def step_game(game_id: int) -> dict[str, Any]:
    return _get_session(game_id).step_one()


@app.post("/api/games/{game_id}/autoplay")
def autoplay_game(game_id: int, payload: AutoplayPayload) -> dict[str, Any]:
    return _get_session(game_id).autoplay(max_steps=payload.max_steps)


@app.post("/api/games/{game_id}/human/main")
def execute_human_main(game_id: int, payload: ActionPayload) -> dict[str, Any]:
    return _get_session(game_id).execute_human_main(payload)


@app.post("/api/games/{game_id}/human/end")
def end_human_turn(game_id: int) -> dict[str, Any]:
    return _get_session(game_id).end_human_turn()


@app.post("/api/games/{game_id}/secondary/buy-upgrade")
def secondary_buy_upgrade(game_id: int, payload: SecondaryBuyUpgradePayload) -> dict[str, Any]:
    return _get_session(game_id).execute_secondary_buy_upgrade(payload)


@app.post("/api/games/{game_id}/secondary/sell-ore")
def secondary_sell_ore(game_id: int, payload: SecondarySellOrePayload) -> dict[str, Any]:
    return _get_session(game_id).execute_secondary_sell_ore(payload)


@app.post("/api/games/{game_id}/secondary/repay-debt")
def secondary_repay_debt(game_id: int, payload: SecondaryRepayPayload) -> dict[str, Any]:
    return _get_session(game_id).execute_secondary_repay(payload)


@app.post("/api/games/{game_id}/secondary/emergency-borrow")
def secondary_emergency_borrow(game_id: int, payload: SecondaryEmergencyBorrowPayload) -> dict[str, Any]:
    return _get_session(game_id).execute_secondary_emergency_borrow(payload)


@app.post("/api/games/{game_id}/finalize")
def finalize(game_id: int) -> dict[str, Any]:
    session = _get_session(game_id)
    session._maybe_finalize()
    return session.state_payload()


if CLIENT_DIST.exists():
    app.mount("/", StaticFiles(directory=CLIENT_DIST, html=True), name="client")
