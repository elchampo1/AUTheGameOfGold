#!/usr/bin/env python3
"""
AU Standard backend API.

Endpoints:
- GET /bots
- POST /create
- GET /state?game_id=<id>
- POST /step
- POST /autoplay

All game rules are delegated to au_standard_sim.Simulator.
"""

from __future__ import annotations

import argparse
import json
import random
import threading
import uuid
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, List, Optional, Tuple, Type, Union
from urllib.parse import parse_qs, urlparse

import au_standard_sim as simmod


class HumanSeatBot(simmod.BaseBot):
    """Placeholder bot for the human seat. The API pauses on human turns."""

    name = "HumanSeat"

    def pre_main_secondary(self, sim: simmod.Simulator, pid: int) -> None:
        return

    def post_main_secondary(self, sim: simmod.Simulator, pid: int) -> None:
        return

    def choose_main_action(self, sim: simmod.Simulator, pid: int, legal: List[simmod.Action]) -> simmod.Action:
        return legal[0]


def _bot_registry() -> Dict[str, Type[simmod.BaseBot]]:
    reg = dict(simmod.BOT_REGISTRY)
    reg[HumanSeatBot.name] = HumanSeatBot
    if "ScarcityRegime" not in reg and hasattr(simmod, "ScarcityRegimeBot"):
        reg["ScarcityRegime"] = simmod.ScarcityRegimeBot
    if "UpgradeROI_v4" not in reg and hasattr(simmod, "UpgradeROI_v4"):
        reg["UpgradeROI_v4"] = simmod.UpgradeROI_v4
    return reg


BOT_REGISTRY = _bot_registry()


PRESET_IDS = {
    "all_upgraderoi": "All UpgradeROI",
    "all_balanced": "All Balanced",
    "3x_upgraderoi_plus_scarcity": "3x UpgradeROI + ScarcityRegime",
    "3x_upgraderoi_plus_v4": "3x UpgradeROI + UpgradeROI_v4",
}


@dataclass
class GameSession:
    game_id: str
    sim: simmod.Simulator
    human_seat: int
    round_in_progress: bool = False
    round_first_pid: int = 0
    turn_offset: int = 0
    game_over: bool = False
    final_results: dict = field(default_factory=dict)
    log_cursor: int = 0

    def current_pid(self) -> Optional[int]:
        if self.game_over or not self.round_in_progress:
            return None
        if self.turn_offset >= simmod.NUM_PLAYERS:
            return None
        return (self.round_first_pid + self.turn_offset) % simmod.NUM_PLAYERS

    def _consume_logs(self) -> List[str]:
        logs = self.sim.s.logs[self.log_cursor :]
        self.log_cursor = len(self.sim.s.logs)
        return logs

    def _ensure_round_started(self) -> None:
        if self.round_in_progress or self.game_over:
            return
        if self.sim.s.round_index >= simmod.ROUND_TOTAL:
            self._finalize()
            return
        self.sim.maybe_apply_mania_bear_trigger()
        if self.sim.s.round_index >= simmod.ROUND_TOTAL:
            self._finalize()
            return
        self.sim.resolve_round_events()
        self.sim.maybe_roll_market_die_round()
        self.round_first_pid = self.sim.s.round_index % simmod.NUM_PLAYERS
        self.turn_offset = 0
        self.round_in_progress = True

    def _end_round(self) -> None:
        endgame_now = self.sim.resolve_end_of_round()
        if endgame_now:
            self.sim.s.round_index = simmod.ROUND_TOTAL
        else:
            self.sim.s.round_index += 1
        self.round_in_progress = False
        self.turn_offset = 0
        if self.sim.s.round_index >= simmod.ROUND_TOTAL:
            self._finalize()

    def _finalize(self) -> None:
        if self.game_over:
            return
        self.sim.maybe_force_final_futures_settlement()
        nws = [self.sim.net_worth(i) for i in range(simmod.NUM_PLAYERS)]
        best_nw = max(nws)
        top = [i for i, v in enumerate(nws) if v == best_nw]
        winner = self.sim.rng.choice(top)
        self.final_results = {"winner": winner, "net_worths": nws}
        self.game_over = True
        self.round_in_progress = False

    def _serialize_player(self, pid: int) -> dict:
        p = self.sim.s.players[pid]
        return {
            "pid": pid,
            "bot": p.bot_name,
            "cash": p.cash,
            "net_worth": self.sim.net_worth(pid),
            "gold": p.gold_hand,
            "ore_count": len(p.ore_hand),
            "ore_hand": list(p.ore_hand),
            "held_commerce": len(p.commerce_held),
            "upgrades": {
                "industrialist": self.sim.upgrade_count(p, simmod.UPGRADE_INDUSTRIALIST),
                "merchant": self.sim.upgrade_count(p, simmod.UPGRADE_MERCHANT),
            },
            "debt_tokens": 0,
            "illegal_blocked": p.illegal_blocked_total,
        }

    def serialize_state(self) -> dict:
        self._ensure_round_started()
        pid = self.current_pid()
        legal = []
        if not self.game_over and pid is not None:
            legal = [a.kind for a in self.sim.legal_main_actions(pid)]
        return {
            "game_id": self.game_id,
            "game_over": self.game_over,
            "human_seat": self.human_seat,
            "round_index": self.sim.s.round_index,
            "round_number": min(self.sim.s.round_index + 1, simmod.ROUND_TOTAL),
            "phase": self.sim.phase() if self.sim.s.round_index < simmod.ROUND_TOTAL else "END",
            "current_event": self.sim.s.current_event,
            "spot_idx": self.sim.s.spot_idx,
            "spot_price": self.sim.spot_price(),
            "current_pid": pid,
            "awaiting_human": (pid == self.human_seat and not self.game_over),
            "legal_actions": legal,
            "gold_supply_remaining": self.sim.s.gold_supply_remaining,
            "ore_deck_remaining": len(self.sim.s.ore_deck),
            "commerce_pile_size": len(self.sim.s.commerce_pile),
            "players": [self._serialize_player(i) for i in range(simmod.NUM_PLAYERS)],
            "final_results": self.final_results if self.game_over else None,
            "counters": dict(self.sim.s.counters),
        }

    def step(self, action: Optional[simmod.Action] = None) -> dict:
        self._ensure_round_started()
        if self.game_over:
            return {"state": self.serialize_state(), "logs": self._consume_logs(), "stop_reason": "game_over"}

        pid = self.current_pid()
        if pid is None:
            self._end_round()
            return {"state": self.serialize_state(), "logs": self._consume_logs(), "stop_reason": "round_end"}

        self.sim.maybe_roll_market_die_turn(pid)
        if pid == self.human_seat:
            if action is None:
                return {
                    "state": self.serialize_state(),
                    "logs": self._consume_logs(),
                    "stop_reason": "human_turn",
                }
            legal = self.sim.legal_main_actions(pid)
            if action not in legal:
                raise simmod.IllegalActionError(f"Illegal human action: {action}")
            self.sim.execute_main_action(pid, action)
        else:
            self.sim.run_turn(pid)

        self.turn_offset += 1
        if self.turn_offset >= simmod.NUM_PLAYERS:
            self._end_round()
            reason = "round_end"
        else:
            reason = "stepped"
        return {"state": self.serialize_state(), "logs": self._consume_logs(), "stop_reason": reason}

    def autoplay(self, max_steps: int = 10_000) -> dict:
        steps = 0
        stop_reason = "max_steps"
        while steps < max_steps and not self.game_over:
            self._ensure_round_started()
            pid = self.current_pid()
            if pid is None:
                self._end_round()
                stop_reason = "round_end"
                break
            if pid == self.human_seat:
                stop_reason = "human_turn"
                break
            self.sim.maybe_roll_market_die_turn(pid)
            self.sim.run_turn(pid)
            self.turn_offset += 1
            steps += 1
            if self.turn_offset >= simmod.NUM_PLAYERS:
                self._end_round()
                stop_reason = "round_end"
                break
        if self.game_over:
            stop_reason = "game_over"
        return {
            "state": self.serialize_state(),
            "logs": self._consume_logs(),
            "steps": steps,
            "stop_reason": stop_reason,
        }


class GameManager:
    def __init__(self):
        self._sessions: Dict[str, GameSession] = {}
        self._lock = threading.Lock()

    def bot_ids(self) -> List[str]:
        return sorted(k for k in BOT_REGISTRY.keys() if k != HumanSeatBot.name)

    def presets(self) -> Dict[str, str]:
        return dict(PRESET_IDS)

    def create_game(self, seed: int, human_seat: int, bot_ids_by_seat: Union[List[str], Dict[str, str], Dict[int, str]]) -> GameSession:
        if human_seat < 0 or human_seat >= simmod.NUM_PLAYERS:
            raise ValueError(f"human_seat must be in [0,{simmod.NUM_PLAYERS - 1}]")
        seat_bots: List[str] = []
        if isinstance(bot_ids_by_seat, dict):
            for seat in range(simmod.NUM_PLAYERS):
                key_int = seat
                key_str = str(seat)
                if key_int in bot_ids_by_seat:
                    seat_bots.append(str(bot_ids_by_seat[key_int]))
                elif key_str in bot_ids_by_seat:
                    seat_bots.append(str(bot_ids_by_seat[key_str]))
                else:
                    seat_bots.append("Balanced")
        else:
            seat_bots = [str(x) for x in bot_ids_by_seat]
        if len(seat_bots) != simmod.NUM_PLAYERS:
            raise ValueError(f"bot_ids_by_seat must map/provide {simmod.NUM_PLAYERS} seats")

        bots: List[simmod.BaseBot] = []
        for seat in range(simmod.NUM_PLAYERS):
            if seat == human_seat:
                bots.append(HumanSeatBot())
                continue
            bot_id = str(seat_bots[seat])
            cls = BOT_REGISTRY.get(bot_id)
            if cls is None or not isinstance(cls, type) or not issubclass(cls, simmod.BaseBot):
                raise ValueError(f"Unknown bot id for seat {seat}: {bot_id}")
            bots.append(cls())

        sim = simmod.Simulator(rng=random.Random(int(seed)), bots=bots, log_enabled=True)
        game_id = str(uuid.uuid4())
        session = GameSession(game_id=game_id, sim=sim, human_seat=human_seat)
        with self._lock:
            self._sessions[game_id] = session
        return session

    def get_session(self, game_id: str) -> GameSession:
        with self._lock:
            session = self._sessions.get(game_id)
        if session is None:
            raise KeyError(f"Unknown game_id: {game_id}")
        return session


MANAGER = GameManager()


def action_from_payload(payload: Optional[dict]) -> Optional[simmod.Action]:
    if not payload:
        return None
    kind = str(payload.get("kind", "")).strip().upper()
    if not kind:
        return None
    qty = int(payload.get("qty", 1))
    mode = str(payload.get("mode", ""))
    return simmod.Action(kind=kind, qty=qty, mode=mode)


def _json_response(handler: BaseHTTPRequestHandler, status: int, body: dict) -> None:
    raw = json.dumps(body).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(raw)))
    handler.send_header("Access-Control-Allow-Origin", "*")
    handler.send_header("Access-Control-Allow-Headers", "Content-Type")
    handler.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
    handler.end_headers()
    handler.wfile.write(raw)


def _read_json(handler: BaseHTTPRequestHandler) -> dict:
    length = int(handler.headers.get("Content-Length", "0"))
    if length <= 0:
        return {}
    raw = handler.rfile.read(length)
    if not raw:
        return {}
    return json.loads(raw.decode("utf-8"))


class APIHandler(BaseHTTPRequestHandler):
    server_version = "AUStandardBackend/1.0"

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        return

    def do_OPTIONS(self) -> None:  # noqa: N802
        _json_response(self, 200, {"ok": True})

    def do_GET(self) -> None:  # noqa: N802
        try:
            parsed = urlparse(self.path)
            if parsed.path == "/bots":
                _json_response(
                    self,
                    200,
                    {
                        "bots": MANAGER.bot_ids(),
                        "presets": MANAGER.presets(),
                        "num_players": simmod.NUM_PLAYERS,
                    },
                )
                return
            if parsed.path == "/state":
                qs = parse_qs(parsed.query)
                game_id = str((qs.get("game_id") or [""])[0])
                if not game_id:
                    _json_response(self, 400, {"error": "Missing game_id"})
                    return
                session = MANAGER.get_session(game_id)
                _json_response(self, 200, {"state": session.serialize_state(), "logs": session._consume_logs()})
                return
            _json_response(self, 404, {"error": "Not found"})
        except KeyError as e:
            _json_response(self, 404, {"error": str(e)})
        except Exception as e:  # noqa: BLE001
            _json_response(self, 500, {"error": f"Internal error: {e}"})

    def do_POST(self) -> None:  # noqa: N802
        try:
            parsed = urlparse(self.path)
            payload = _read_json(self)

            if parsed.path == "/create":
                seed = int(payload.get("seed", simmod.DEFAULT_BASE_SEED))
                human_seat = int(payload.get("human_seat", 0))
                bot_ids_by_seat = payload.get("bot_ids_by_seat") or ["Balanced"] * simmod.NUM_PLAYERS
                session = MANAGER.create_game(seed=seed, human_seat=human_seat, bot_ids_by_seat=bot_ids_by_seat)
                _json_response(
                    self,
                    200,
                    {
                        "game_id": session.game_id,
                        "state": session.serialize_state(),
                        "logs": session._consume_logs(),
                    },
                )
                return

            if parsed.path == "/step":
                game_id = str(payload.get("game_id", ""))
                if not game_id:
                    _json_response(self, 400, {"error": "Missing game_id"})
                    return
                session = MANAGER.get_session(game_id)
                action = action_from_payload(payload.get("action"))
                result = session.step(action=action)
                _json_response(self, 200, result)
                return

            if parsed.path == "/autoplay":
                game_id = str(payload.get("game_id", ""))
                if not game_id:
                    _json_response(self, 400, {"error": "Missing game_id"})
                    return
                max_steps = int(payload.get("max_steps", 10_000))
                session = MANAGER.get_session(game_id)
                result = session.autoplay(max_steps=max_steps)
                _json_response(self, 200, result)
                return

            _json_response(self, 404, {"error": "Not found"})

        except simmod.IllegalActionError as e:
            _json_response(self, 400, {"error": str(e)})
        except KeyError as e:
            _json_response(self, 404, {"error": str(e)})
        except ValueError as e:
            _json_response(self, 400, {"error": str(e)})
        except Exception as e:  # noqa: BLE001
            _json_response(self, 500, {"error": f"Internal error: {e}"})


def serve(host: str = "127.0.0.1", port: int = 8787) -> None:
    server = ThreadingHTTPServer((host, port), APIHandler)
    print(f"AU Standard backend listening on http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="AU Standard backend server")
    p.add_argument("--host", type=str, default="127.0.0.1")
    p.add_argument("--port", type=int, default=8787)
    return p.parse_args()


if __name__ == "__main__":
    args = parse_args()
    serve(host=args.host, port=args.port)
