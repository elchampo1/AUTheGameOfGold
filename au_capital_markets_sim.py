#!/usr/bin/env python3
"""
AU: Capital Markets (flip-side board) simulator.

This file is intentionally separate from Gold Rush. It keeps a similar architecture:
- round loop with phase decks (EARLY/LATE/BEAR)
- market die (per_round/per_turn)
- 4 players, bots or human-compatible action API
- sample log + aggregate simulation modes

Board focus for this variant:
- Main actions: EXCHANGE, COMMERCE, FUTURES, BANK, RAISE_CAPITAL
- No MINE / SMELT domains on this side.
- Finite exchange + external gold pools drive liquidity and scarcity.
"""

from __future__ import annotations

import argparse
import copy
import csv
import itertools
import json
import random
import statistics
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple, Type

# ============================================================================
# Tunables
# ============================================================================

NUM_PLAYERS = 4
ROUND_PHASE_SIZE = 8
ROUND_TOTAL = ROUND_PHASE_SIZE * 3  # 24 total rounds
EVENT_DRAWS_PER_PHASE = {"EARLY": 1, "LATE": 2, "BEAR": 1}
COMMERCE_EVENT_DECK_TOTAL = (
    ROUND_PHASE_SIZE * EVENT_DRAWS_PER_PHASE["EARLY"]
    + ROUND_PHASE_SIZE * EVENT_DRAWS_PER_PHASE["LATE"]
    + ROUND_PHASE_SIZE * EVENT_DRAWS_PER_PHASE["BEAR"]
)

START_CASH = 800
START_GOLD_HAND = 0

# Legacy (current/default) track kept for quick rollback.
TRACK_LEVELS_LEGACY = [50, 100, 100, 100, 150, 200, 250, 300, 350, 400, 500, 600, 750, 1000]
# Temporary test track requested.
TRACK_LEVELS_TEMP = [50, 100, 150, 200, 250, 300, 350, 400, 450, 500, 600, 700, 800, 1000]
USE_TEMP_PRICE_TRACK = True
TRACK_LEVELS = TRACK_LEVELS_TEMP if USE_TEMP_PRICE_TRACK else TRACK_LEVELS_LEGACY
INITIAL_SPOT_INDEX = 1
INITIAL_FUTURES_INDEX = TRACK_LEVELS.index(100)

MARKET_DIE_STEPS = (+2, +1, +1, -1, -1, -2)
DEFAULT_VOL_MODE = "per_round"  # per_round | per_turn

GOLD_SUPPLY_TOTAL = 32
PUBLIC_GOLD_POOL_START = 28
EXTERNAL_GOLD_POOL_START = 4

FUTURES_CARDS_TOTAL = 16
FUTURES_ACTION_LIMIT = 1

BANK_BORROW_CASH = 400
BANK_REPAY_CASH = 400
BANK_ACTION_TOKEN_LIMIT = 1
INTEREST_DUE_PER_TOKEN = 50
EMERGENCY_BORROW_YELLOW_CASH = BANK_BORROW_CASH - 100
EMERGENCY_BORROW_RED_CASH = BANK_BORROW_CASH + 100

# Endgame yellow-debt valuation anchor.
YELLOW_DEBT_NW_SPOT_REFERENCE = BANK_BORROW_CASH + 100

RAISE_CAPITAL_CASH = 100
COMMERCE_HOLD_ENDGAME_BONUS = 0
DEBT_ENDGAME_PENALTY = 400

UPGRADE_MERCHANT = "MERCHANT"
UPGRADE_FINANCIER = "FINANCIER"
ALL_UPGRADES = (UPGRADE_MERCHANT, UPGRADE_FINANCIER)
UPGRADE_SUPPLY_PER_TYPE = 8
UPGRADE_COSTS = {
    UPGRADE_MERCHANT: 500,
    UPGRADE_FINANCIER: 500,
}

ALLOW_PASS_MAIN = False

DEFAULT_SIM_N = 1000
DEFAULT_BASE_SEED = 12345
DEFAULT_SAMPLE_SEED = 20260304

# ============================================================================
# Bot tunables
# ============================================================================

BOT_LIQUIDITY_BUFFER = 250
BOT_LOW_SPOT = 250
BOT_HIGH_SPOT = 500
BOT_BUBBLE_SPOT = 600
BOT_TIGHT_POOL = 3
BOT_LARGE_POOL = 10
BOT_SHORT_RISK_PENALTY_MULT = 0.35
BOT_SETTLEMENT_SOON_ROUNDS = 2
BOT_FUTURES_ARBITRAGE_WEIGHT = 0.30
BOT_FUTURES_CLOSE_ARBITRAGE_WEIGHT = 0.35
BOT_FUTURES_BASIS_THRESHOLD = 75
BOT_FUTURES_HORIZON_DECAY = 0.18
BOT_FUTURES_DRIFT_TO_SETTLEMENT_WEIGHT = 0.35
BOT_EXCHANGE_VS_FUTURES_WEIGHT = 0.10

# Lookahead bot (search) tunables.
LOOKAHEAD_DEPTH = 2
LOOKAHEAD_TOP_K = 5
LOOKAHEAD_IMMEDIATE_WEIGHT = 0.15
LOOKAHEAD_FOLLOWUP_WEIGHT = 0.22

# Two-step arbitrage awareness (V2 bot only).
BOT_ARB_TWO_STEP_EDGE_WEIGHT = 0.30
BOT_ARB_TWO_STEP_DISCOUNT = 0.55
BOT_ARB_PRICE_UNCERTAINTY_MULT = 0.70
BOT_ARB_AVAILABILITY_UNCERTAINTY_MULT = 0.65
BOT_ARB_MIN_EDGE = 20.0
BOT_ARB_MAX_EDGE = 450.0

# ============================================================================
# Data model
# ============================================================================


class IllegalActionError(Exception):
    pass


@dataclass(frozen=True)
class Action:
    kind: str
    qty: int = 1
    mode: str = ""


@dataclass(frozen=True)
class CommerceEventCard:
    cid: int
    name: str
    phase: str
    card_type: str  # CONTRACT or SYSTEM
    system_kind: str = ""  # SETTLEMENT_DAY or INTEREST_DUE
    inputs: tuple[tuple[str, int], ...] = field(default_factory=tuple)
    outputs: tuple[tuple[str, int], ...] = field(default_factory=tuple)


@dataclass
class PlayerState:
    pid: int
    bot_name: str
    cash: int = START_CASH
    gold_hand: int = START_GOLD_HAND
    debt_tokens: int = 0
    yellow_debt_tokens: int = 0
    red_debt_tokens: int = 0
    gold_collateral: int = 0
    cash_collateral: int = 0
    futures_long: int = 0
    futures_short: int = 0
    upgrades: dict[str, int] = field(default_factory=dict)
    bought_upgrade_types_turn: set[str] = field(default_factory=set)
    commerce_held: list[CommerceEventCard] = field(default_factory=list)
    commerce_fulfilled_total: int = 0
    upgrades_bought_total: int = 0
    illegal_blocked_total: int = 0
    eliminated: bool = False
    elimination_cause: str = ""
    bot_debug: dict[str, int] = field(default_factory=dict)

    def total_upgrade_count(self) -> int:
        return sum(int(self.upgrades.get(u, 0)) for u in ALL_UPGRADES)

    def total_futures(self) -> int:
        return int(self.futures_long + self.futures_short)

    def sync_debt_totals(self) -> None:
        self.debt_tokens = int(self.yellow_debt_tokens + self.red_debt_tokens)


@dataclass
class GameState:
    rng: random.Random
    players: list[PlayerState]
    phase_decks: dict[str, list[CommerceEventCard]]
    commerce_pile: list[CommerceEventCard]
    commerce_discard: list[CommerceEventCard]
    spot_idx: int
    futures_idx: int
    public_gold_pool: int
    external_gold_pool: int
    futures_cards_remaining: int
    round_index: int = 0
    current_event: str = ""
    logs: list[str] = field(default_factory=list)
    upgrade_supply: dict[str, int] = field(default_factory=dict)
    counters: dict[str, int] = field(default_factory=dict)
    telemetry_history: list[dict] = field(default_factory=list)

    def log(self, msg: str) -> None:
        self.logs.append(msg)


# ============================================================================
# Helpers
# ============================================================================


def phase_for_round(round_index: int) -> str:
    if round_index < ROUND_PHASE_SIZE:
        return "EARLY"
    if round_index < ROUND_PHASE_SIZE * 2:
        return "LATE"
    return "BEAR"


def init_upgrade_supply() -> dict[str, int]:
    return {u: UPGRADE_SUPPLY_PER_TYPE for u in ALL_UPGRADES}


def _contract(name: str, phase: str, inputs: tuple[tuple[str, int], ...], outputs: tuple[tuple[str, int], ...], cid: int) -> CommerceEventCard:
    return CommerceEventCard(
        cid=cid,
        name=name,
        phase=phase,
        card_type="CONTRACT",
        system_kind="",
        inputs=inputs,
        outputs=outputs,
    )


def _system(name: str, phase: str, system_kind: str, cid: int) -> CommerceEventCard:
    return CommerceEventCard(
        cid=cid,
        name=name,
        phase=phase,
        card_type="SYSTEM",
        system_kind=system_kind,
        inputs=(),
        outputs=(),
    )


def build_phase_cards(rng: random.Random) -> dict[str, list[CommerceEventCard]]:
    """
    32 cards total = EARLY 8 / LATE 16 / BEAR 8.
    Uses cash/gold only contracts. Settlement/interest are phase-transition triggers.
    """
    cid = 1
    cards: dict[str, list[CommerceEventCard]] = {"EARLY": [], "LATE": [], "BEAR": []}

    # EARLY (8)
    early_specs = [
        ("CROWN HOLDINGS: 2 Gold -> $800", (("gold", 2),), (("cash", 800),)),
        ("CROWN HOLDINGS: 2 Gold -> $800", (("gold", 2),), (("cash", 800),)),
        ("BULLION DEALER: 2 Gold -> $600", (("gold", 2),), (("cash", 600),)),
        ("BULLION DEALER: 2 Gold -> $600", (("gold", 2),), (("cash", 600),)),
        ("SMELTER'S CONTRACT: $600 -> 2 Gold", (("cash", 600),), (("gold", 2),)),
        ("SMELTER'S CONTRACT: $600 -> 2 Gold", (("cash", 600),), (("gold", 2),)),
        ("BANKING HOUSE: $400 -> 2 Gold", (("cash", 400),), (("gold", 2),)),
        ("BANKING HOUSE: $400 -> 2 Gold", (("cash", 400),), (("gold", 2),)),
    ]
    for name, ins, outs in early_specs:
        cards["EARLY"].append(_contract(name, "EARLY", ins, outs, cid))
        cid += 1

    # LATE (16)
    late_specs = [
        ("BANKING HOUSE: $1000 -> 3 Gold", (("cash", 1000),), (("gold", 3),)),
        ("BANKING HOUSE: $1000 -> 3 Gold", (("cash", 1000),), (("gold", 3),)),
        ("BULLION DEALER: $800 -> 3 Gold", (("cash", 800),), (("gold", 3),)),
        ("BULLION DEALER: $800 -> 3 Gold", (("cash", 800),), (("gold", 3),)),
        ("SOVEREIGN RESERVE: 3 Gold -> $1000", (("gold", 3),), (("cash", 1000),)),
        ("SOVEREIGN RESERVE: 3 Gold -> $1000", (("gold", 3),), (("cash", 1000),)),
        ("GOLDSMITH: 3 Gold -> $1200", (("gold", 3),), (("cash", 1200),)),
        ("GOLDSMITH: 3 Gold -> $1200", (("gold", 3),), (("cash", 1200),)),
        ("JEWELLER'S GUILD: 3 Gold -> $1400", (("gold", 3),), (("cash", 1400),)),
        ("JEWELLER'S GUILD: 3 Gold -> $1400", (("gold", 3),), (("cash", 1400),)),
        ("FEDERAL MINT: 3 Gold -> $1600", (("gold", 3),), (("cash", 1600),)),
        ("FEDERAL MINT: 3 Gold -> $1600", (("gold", 3),), (("cash", 1600),)),
        ("CROWN HOLDINGS: 3 Gold -> $1800", (("gold", 3),), (("cash", 1800),)),
        ("CROWN HOLDINGS: 3 Gold -> $1800", (("gold", 3),), (("cash", 1800),)),
        ("CENTRAL BANK: 3 Gold -> $2000", (("gold", 3),), (("cash", 2000),)),
        ("CENTRAL BANK: 3 Gold -> $2000", (("gold", 3),), (("cash", 2000),)),
    ]
    for name, ins, outs in late_specs:
        cards["LATE"].append(_contract(name, "LATE", ins, outs, cid))
        cid += 1

    # BEAR (8)
    bear_specs = [
        ("BANKING HOUSE: $600 -> 2 Gold", (("cash", 600),), (("gold", 2),)),
        ("BANKING HOUSE: $600 -> 2 Gold", (("cash", 600),), (("gold", 2),)),
        ("BULLION DEALER: $500 -> 2 Gold", (("cash", 500),), (("gold", 2),)),
        ("BULLION DEALER: $500 -> 2 Gold", (("cash", 500),), (("gold", 2),)),
        ("LIQUIDATION SALE: $400 -> 2 Gold", (("cash", 400),), (("gold", 2),)),
        ("LIQUIDATION SALE: $400 -> 2 Gold", (("cash", 400),), (("gold", 2),)),
        ("FEDERAL MINT: 2 Gold -> $400", (("gold", 2),), (("cash", 400),)),
        ("FEDERAL MINT: 2 Gold -> $400", (("gold", 2),), (("cash", 400),)),
    ]
    for name, ins, outs in bear_specs:
        cards["BEAR"].append(_contract(name, "BEAR", ins, outs, cid))
        cid += 1

    assert len(cards["EARLY"]) == 8
    assert len(cards["LATE"]) == 16
    assert len(cards["BEAR"]) == 8
    assert cid - 1 == COMMERCE_EVENT_DECK_TOTAL
    for ph in ("EARLY", "LATE", "BEAR"):
        rng.shuffle(cards[ph])
    return cards

# ============================================================================
# Bots
# ============================================================================


class BaseBot:
    name = "BaseBot"

    def _ensure_debug(self, p: PlayerState) -> None:
        for k in (
            "exchange_buys",
            "exchange_sells",
            "commerce_fulfilled",
            "commerce_actions_taken",
            "futures_open_long",
            "futures_open_short",
            "futures_close_long",
            "futures_close_short",
            "bank_borrow",
            "bank_borrow_cash",
            "bank_borrow_gold",
            "bank_repay",
            "raise_capital",
            "upgrades_bought",
            "settlements_resolved",
            "interest_events_resolved",
        ):
            p.bot_debug.setdefault(k, 0)

    def pre_main_secondary(self, sim: "Simulator", pid: int) -> None:
        self.maybe_repay_debts(sim, pid)
        self.maybe_buy_upgrades(sim, pid)

    def post_main_secondary(self, sim: "Simulator", pid: int) -> None:
        return

    def maybe_buy_upgrades(self, sim: "Simulator", pid: int) -> None:
        p = sim.s.players[pid]
        # Keep a reserve; simple deterministic purchase order.
        reserve = 300
        for u in (UPGRADE_MERCHANT, UPGRADE_FINANCIER):
            if u in p.bought_upgrade_types_turn:
                continue
            if sim.upgrade_supply_remaining(u) <= 0:
                continue
            cost = UPGRADE_COSTS[u]
            if p.cash >= cost + reserve:
                try:
                    sim.buy_upgrade(pid, u)
                except IllegalActionError:
                    pass

    def maybe_repay_debts(self, sim: "Simulator", pid: int) -> None:
        p = sim.s.players[pid]

        # Red repay with cash: net cash-neutral but removes endgame debt penalty.
        while p.red_debt_tokens > 0 and p.cash >= BANK_REPAY_CASH:
            try:
                sim.repay_debt_secondary(pid, "RED", "CASH", 1)
            except IllegalActionError:
                break

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        return legal[0]

    def choose_followup_action(
        self,
        sim: "Simulator",
        pid: int,
        category: str,
        legal: list[Action],
        step_index: int,
    ) -> Optional[Action]:
        return legal[0] if legal else None


class CapitalMarketsROIBase(BaseBot):
    """
    Shared EV-style core for advanced Capital Markets bots.
    Deterministic scoring, with subclass strategy biases layered on top.
    """

    name = "CapitalMarketsROIBase"
    liquidity_buffer = BOT_LIQUIDITY_BUFFER
    max_debt_tokens = 2

    ACTION_PRIORITY = {
        "COMMERCE": 0,
        "EXCHANGE_BUY": 1,
        "EXCHANGE_SELL": 2,
        "FUTURES": 3,
        "BANK": 4,
        "RAISE_CAPITAL": 5,
        "PASS": 6,
    }
    FUTURES_MODE_PRIORITY = {
        "OPEN_LONG": 0,
        "OPEN_SHORT": 1,
        "CLOSE_LONG": 2,
        "CLOSE_SHORT": 3,
        "": 4,
    }
    BANK_MODE_PRIORITY = {"REPAY": 0, "BORROW": 1, "": 2}

    def _action_sort_key(self, action: Action) -> tuple[int, int, int]:
        base = self.ACTION_PRIORITY.get(action.kind, 99)
        if action.kind == "FUTURES":
            return (base, self.FUTURES_MODE_PRIORITY.get(action.mode, 99), -int(action.qty))
        if action.kind == "BANK":
            return (base, self.BANK_MODE_PRIORITY.get(action.mode, 99), -int(action.qty))
        return (base, 0, -int(action.qty))

    def _trend(self, sim: "Simulator") -> int:
        if len(sim.spot_history) < 3:
            return 0
        return sim.spot_history[-1] - sim.spot_history[-3]

    def _expected_drift(self, sim: "Simulator", pid: int) -> float:
        phase = sim.phase()
        trend = self._trend(sim)
        base = 25.0 if phase == "EARLY" else 10.0 if phase == "LATE" else -30.0
        drift = base + 0.45 * float(trend)

        opp_gold = sum(
            pp.gold_hand
            for pp in sim.s.players
            if pp.pid != pid and not pp.eliminated
        )
        opp_cash = sum(
            pp.cash
            for pp in sim.s.players
            if pp.pid != pid and not pp.eliminated
        )
        spot = sim.spot_price()
        if spot >= BOT_HIGH_SPOT and opp_gold >= 6:
            drift -= 25.0
        if spot <= BOT_LOW_SPOT and opp_cash >= 1200 and sim.s.public_gold_pool > 0:
            drift += 20.0
        if sim.s.public_gold_pool <= BOT_TIGHT_POOL:
            drift += 10.0
        return max(-150.0, min(150.0, drift))

    def _contract_terms(self, card: CommerceEventCard) -> tuple[int, int, int, int]:
        in_cash = sum(q for k, q in card.inputs if k == "cash")
        out_cash = sum(q for k, q in card.outputs if k == "cash")
        in_gold = sum(q for k, q in card.inputs if k == "gold")
        out_gold = sum(q for k, q in card.outputs if k == "gold")
        return in_cash, out_cash, in_gold, out_gold

    def _contract_nw_delta(self, sim: "Simulator", card: CommerceEventCard) -> float:
        in_cash, out_cash, in_gold, out_gold = self._contract_terms(card)
        return float((out_cash - in_cash) + sim.spot_price() * (out_gold - in_gold) + COMMERCE_HOLD_ENDGAME_BONUS)

    def _estimate_upgrade_roi(self, sim: "Simulator", pid: int, upgrade: str) -> float:
        p = sim.s.players[pid]
        rounds_left = max(0, ROUND_TOTAL - sim.s.round_index)
        if rounds_left <= 0:
            return -1e9
        spot = sim.spot_price()
        drift = self._expected_drift(sim, pid)
        trade_pressure = len(sim.s.commerce_pile) + (1 if sim.s.public_gold_pool > 0 else 0)
        finance_pressure = p.futures_long + p.futures_short + (1 if p.debt_tokens > 0 else 0)

        if upgrade == UPGRADE_MERCHANT:
            value = rounds_left * (18.0 + 4.5 * trade_pressure)
            if spot >= BOT_HIGH_SPOT:
                value += 50.0
        elif upgrade == UPGRADE_FINANCIER:
            value = rounds_left * (14.0 + 5.0 * finance_pressure)
            if abs(drift) >= 30.0:
                value += 60.0
        else:
            return -1e9
        return float(value - UPGRADE_COSTS.get(upgrade, 0))

    def maybe_buy_upgrades(self, sim: "Simulator", pid: int) -> None:
        p = sim.s.players[pid]
        candidates: list[tuple[float, str]] = []
        for u in ALL_UPGRADES:
            if u in p.bought_upgrade_types_turn:
                continue
            if sim.upgrade_supply_remaining(u) <= 0:
                continue
            roi = self._estimate_upgrade_roi(sim, pid, u)
            candidates.append((roi, u))
        candidates.sort(key=lambda x: (-x[0], ALL_UPGRADES.index(x[1])))
        reserve = self.liquidity_buffer
        for roi, u in candidates:
            if roi <= 0:
                continue
            cost = UPGRADE_COSTS[u]
            if p.cash >= cost + reserve:
                try:
                    sim.buy_upgrade(pid, u)
                except IllegalActionError:
                    continue

    def _strategy_bias(
        self,
        sim: "Simulator",
        pid: int,
        action: Action,
        base_score: float,
        ctx: dict[str, float | int | str],
    ) -> float:
        return 0.0

    def _score_action(self, sim: "Simulator", pid: int, action: Action) -> float:
        p = sim.s.players[pid]
        spot = sim.spot_price()
        fut_px = sim.futures_price()
        phase = sim.phase()
        drift = self._expected_drift(sim, pid)
        rounds_to_settle = sim.rounds_until_next_system("SETTLEMENT_DAY")
        rounds_to_interest = sim.rounds_until_next_system("INTEREST_DUE")
        next_up = TRACK_LEVELS[min(len(TRACK_LEVELS) - 1, sim.s.spot_idx + 1)]
        next_dn = TRACK_LEVELS[max(0, sim.s.spot_idx - 1)]
        if rounds_to_settle is None:
            rounds_to_settle_eff = max(1, ROUND_TOTAL - sim.s.round_index)
        else:
            rounds_to_settle_eff = max(1, int(rounds_to_settle))
        settle_horizon_mult = 1.0 / (
            1.0 + BOT_FUTURES_HORIZON_DECAY * float(max(0, rounds_to_settle_eff - 1))
        )
        expected_settle_spot = float(
            max(
                TRACK_LEVELS[0],
                min(
                    TRACK_LEVELS[-1],
                    float(spot) + float(drift) * BOT_FUTURES_DRIFT_TO_SETTLEMENT_WEIGHT,
                ),
            )
        )
        basis_now = float(spot - fut_px)  # +ve => futures cheaper than spot
        long_edge = float(expected_settle_spot - fut_px)
        short_edge = float(fut_px - expected_settle_spot)

        score = 0.0
        cash_delta = 0.0

        if action.kind == "RAISE_CAPITAL":
            score += float(RAISE_CAPITAL_CASH)
            cash_delta += float(RAISE_CAPITAL_CASH)

        elif action.kind == "EXCHANGE_BUY":
            cash_delta -= float(spot)
            score += drift
            score += 35.0 if phase in ("EARLY", "LATE") else -25.0
            score += 0.20 * float(next_up - spot) * float(p.gold_hand + 1)
            # If futures are materially cheaper than spot, physical buys lose relative EV.
            score -= BOT_EXCHANGE_VS_FUTURES_WEIGHT * max(0.0, basis_now) * settle_horizon_mult
            if spot <= BOT_LOW_SPOT:
                score += 25.0
            if phase == "BEAR" and spot >= BOT_HIGH_SPOT:
                score -= 30.0

        elif action.kind == "EXCHANGE_SELL":
            cash_delta += float(spot)
            score += -drift
            score += 45.0 if phase == "BEAR" else -20.0
            score += 0.20 * float(next_dn - spot) * float(max(0, p.gold_hand - 1))
            # If futures are materially richer than spot, physical sells lose relative EV.
            score -= BOT_EXCHANGE_VS_FUTURES_WEIGHT * max(0.0, -basis_now) * settle_horizon_mult
            if spot >= BOT_HIGH_SPOT:
                score += 25.0
            if phase in ("EARLY", "LATE") and spot <= 300:
                score -= 30.0

        elif action.kind == "COMMERCE":
            if not sim.s.commerce_pile:
                return -1e9
            card = sim.s.commerce_pile[0]
            contract_delta = self._contract_nw_delta(sim, card)
            score += contract_delta
            in_cash, out_cash, in_gold, out_gold = self._contract_terms(card)
            cash_delta += float(out_cash - in_cash)
            if out_gold > 0:
                score += 20.0 if phase in ("EARLY", "LATE") else -10.0
            if in_gold > 0 and phase == "BEAR":
                score += 20.0

        elif action.kind == "FUTURES":
            q = int(action.qty)
            mode = action.mode
            if mode == "OPEN_LONG":
                cash_delta -= float(fut_px * q)
                score += float(q) * (drift + 15.0)
                score += (
                    float(q)
                    * BOT_FUTURES_ARBITRAGE_WEIGHT
                    * long_edge
                    * settle_horizon_mult
                )
                if basis_now >= BOT_FUTURES_BASIS_THRESHOLD:
                    score += 20.0 * float(q)
                elif basis_now <= -BOT_FUTURES_BASIS_THRESHOLD:
                    score -= 25.0 * float(q)
                if phase == "BEAR":
                    score -= 20.0 * q
                if rounds_to_settle is not None and rounds_to_settle <= BOT_SETTLEMENT_SOON_ROUNDS:
                    score += 20.0 * q
            elif mode == "OPEN_SHORT":
                cash_delta += float(fut_px * q)
                uncovered_after = max(0, p.futures_short + q - p.gold_hand)
                score += float(q) * (-drift + 10.0)
                score += (
                    float(q)
                    * BOT_FUTURES_ARBITRAGE_WEIGHT
                    * short_edge
                    * settle_horizon_mult
                )
                if basis_now <= -BOT_FUTURES_BASIS_THRESHOLD:
                    score += 20.0 * float(q)
                elif basis_now >= BOT_FUTURES_BASIS_THRESHOLD:
                    score -= 25.0 * float(q)
                risk_mult = 2.0 if (rounds_to_settle is not None and rounds_to_settle <= BOT_SETTLEMENT_SOON_ROUNDS) else 1.0
                score -= float(uncovered_after) * float(spot) * BOT_SHORT_RISK_PENALTY_MULT * risk_mult
            elif mode == "CLOSE_LONG":
                cash_delta += float(fut_px * q)
                score += float(q) * (-drift + 5.0)
                score += (
                    float(q)
                    * BOT_FUTURES_CLOSE_ARBITRAGE_WEIGHT
                    * (-long_edge)
                    * settle_horizon_mult
                )
                if rounds_to_settle_eff <= 1 and long_edge < 0:
                    score += 15.0 * float(q)
                if phase == "BEAR":
                    score += 15.0 * q
            elif mode == "CLOSE_SHORT":
                cash_delta -= float(fut_px * q)
                uncovered_before = max(0, p.futures_short - p.gold_hand)
                score += float(q) * (drift + 5.0)
                score += (
                    float(q)
                    * BOT_FUTURES_CLOSE_ARBITRAGE_WEIGHT
                    * (-short_edge)
                    * settle_horizon_mult
                )
                if rounds_to_settle_eff <= 1 and short_edge < 0:
                    score += 15.0 * float(q)
                if uncovered_before > 0:
                    score += 25.0 * float(min(q, uncovered_before))
            else:
                return -1e9

        elif action.kind == "BANK":
            q = int(action.qty)
            if action.mode == "BORROW_YELLOW":
                cash_delta += float(BANK_BORROW_CASH * q)
                score += 8.0 * q
                if p.debt_tokens >= self.max_debt_tokens:
                    score -= 220.0
                if p.cash < self.liquidity_buffer:
                    score += 35.0
                if rounds_to_interest is not None and rounds_to_interest <= 1:
                    score -= 35.0
                # Yellow borrowing locks gold collateral.
                score -= 0.45 * float(spot) * q
            elif action.mode == "BORROW_RED":
                cash_delta -= float(BANK_BORROW_CASH * q)
                score += 10.0 * q
                # Fixed-price gold acquisition through bank.
                score += float(spot - BANK_BORROW_CASH) * 0.9 * q
                if p.debt_tokens >= self.max_debt_tokens:
                    score -= 220.0
                if rounds_to_interest is not None and rounds_to_interest <= 1:
                    score -= 35.0
            else:
                return -1e9

        else:
            return -1e9

        post_cash = p.cash + cash_delta
        if post_cash < self.liquidity_buffer:
            score -= (self.liquidity_buffer - post_cash) * 0.45
        if p.debt_tokens > self.max_debt_tokens and action.kind != "BANK":
            score -= 40.0

        ctx: dict[str, float | int | str] = {
            "phase": phase,
            "spot": spot,
            "futures_price": fut_px,
            "basis": basis_now,
            "long_edge": long_edge,
            "short_edge": short_edge,
            "expected_settle_spot": expected_settle_spot,
            "drift": drift,
            "rounds_to_settle": -1 if rounds_to_settle is None else int(rounds_to_settle),
            "rounds_to_interest": -1 if rounds_to_interest is None else int(rounds_to_interest),
            "post_cash": post_cash,
        }
        score += self._strategy_bias(sim, pid, action, score, ctx)
        return score

    def _select_best(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        best: Optional[Action] = None
        best_score = -1e18
        best_key = (999, 999, 999)
        for a in legal:
            score = self._score_action(sim, pid, a)
            key = self._action_sort_key(a)
            if score > best_score or (score == best_score and key < best_key):
                best = a
                best_score = score
                best_key = key
        return best if best is not None else legal[0]

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        return self._select_best(sim, pid, legal)

    def choose_followup_action(
        self,
        sim: "Simulator",
        pid: int,
        category: str,
        legal: list[Action],
        step_index: int,
    ) -> Optional[Action]:
        if not legal:
            return None
        return self._select_best(sim, pid, legal)


class CapitalMarketsMaster(CapitalMarketsROIBase):
    name = "CapitalMarketsMaster"
    liquidity_buffer = 280
    max_debt_tokens = 2

    def _regime(self, sim: "Simulator", pid: int) -> str:
        spot = sim.spot_price()
        drift = self._expected_drift(sim, pid)
        ph = sim.phase()
        if ph == "BEAR" or drift <= -20.0:
            return "bear"
        if spot < 250 and drift > 0:
            return "bull"
        if spot > 400:
            return "bubble"
        return "neutral"

    def _strategy_bias(
        self,
        sim: "Simulator",
        pid: int,
        action: Action,
        base_score: float,
        ctx: dict[str, float | int | str],
    ) -> float:
        p = sim.s.players[pid]
        regime = self._regime(sim, pid)
        drift = float(ctx["drift"])
        rts = int(ctx["rounds_to_settle"])
        spot = int(ctx["spot"])
        basis = float(ctx.get("basis", 0.0))
        bias = 0.0

        # Opponent-aware pressure inference.
        opp_gold = sum(pp.gold_hand for pp in sim.s.players if pp.pid != pid and not pp.eliminated)
        opp_cash = sum(pp.cash for pp in sim.s.players if pp.pid != pid and not pp.eliminated)
        expect_sell_pressure = opp_gold >= 6 and spot >= BOT_HIGH_SPOT
        expect_buy_pressure = opp_cash >= 1200 and spot <= BOT_LOW_SPOT and sim.s.public_gold_pool > 0

        if regime == "bull":
            if action.kind in ("EXCHANGE_BUY", "COMMERCE"):
                bias += 55.0
            if action.kind == "FUTURES" and action.mode == "OPEN_LONG":
                bias += 65.0 * float(action.qty)
            if action.kind == "EXCHANGE_SELL":
                bias -= 55.0
            if action.kind == "FUTURES" and action.mode == "OPEN_SHORT":
                bias -= 50.0
        elif regime == "neutral":
            if action.kind == "COMMERCE":
                bias += 35.0
            if action.kind == "FUTURES":
                bias += 20.0
        elif regime == "bubble":
            if action.kind == "EXCHANGE_SELL":
                bias += 70.0
            if action.kind == "FUTURES" and action.mode == "OPEN_SHORT":
                bias += 80.0 * float(action.qty)
            if action.kind == "EXCHANGE_BUY":
                bias -= 60.0
            if action.kind == "FUTURES" and action.mode == "OPEN_LONG":
                bias -= 60.0
        else:  # bear
            if action.kind == "FUTURES" and action.mode == "OPEN_SHORT":
                bias += 75.0 * float(action.qty)
            if action.kind == "EXCHANGE_SELL":
                bias += 60.0
            if action.kind == "RAISE_CAPITAL" and p.cash < self.liquidity_buffer:
                bias += 25.0
            if action.kind in ("EXCHANGE_BUY",) or (action.kind == "FUTURES" and action.mode == "OPEN_LONG"):
                bias -= 55.0

        if expect_sell_pressure:
            if action.kind in ("EXCHANGE_SELL",) or (action.kind == "FUTURES" and action.mode == "OPEN_SHORT"):
                bias += 35.0
            if action.kind == "EXCHANGE_BUY":
                bias -= 25.0
        if expect_buy_pressure:
            if action.kind == "EXCHANGE_BUY" or (action.kind == "FUTURES" and action.mode == "OPEN_LONG"):
                bias += 30.0

        # Bankruptcy avoidance and short-cover discipline.
        uncovered_after = p.futures_short + (action.qty if action.kind == "FUTURES" and action.mode == "OPEN_SHORT" else 0) - p.gold_hand
        if uncovered_after > 0 and 0 <= rts <= BOT_SETTLEMENT_SOON_ROUNDS:
            if action.kind == "FUTURES" and action.mode == "OPEN_SHORT":
                bias -= float(uncovered_after) * 120.0
            if action.kind == "FUTURES" and action.mode == "CLOSE_SHORT":
                bias += 90.0
            if action.kind == "EXCHANGE_BUY":
                bias += 70.0

        if action.kind == "BANK" and action.mode.startswith("BORROW"):
            if p.cash < self.liquidity_buffer and abs(drift) >= 35.0:
                bias += 20.0
            else:
                bias -= 40.0
        if action.kind == "FUTURES" and int(action.qty) > 1:
            bias += 20.0 * float(action.qty)

        # Basis-aware tilt (spot vs futures marker).
        if action.kind == "FUTURES":
            qf = float(max(1, int(action.qty)))
            if action.mode == "OPEN_LONG":
                bias += 0.18 * max(0.0, basis) * qf
            elif action.mode == "OPEN_SHORT":
                bias += 0.18 * max(0.0, -basis) * qf
            elif action.mode == "CLOSE_LONG":
                bias += 0.12 * max(0.0, -basis) * qf
            elif action.mode == "CLOSE_SHORT":
                bias += 0.12 * max(0.0, basis) * qf
        return bias


class CapitalMarketsMasterCompetitor(CapitalMarketsMaster):
    """
    Counter-master policy tuned for current Capital Markets rules:
    - More decisive liquidation in high-price late/bear windows
    - Stronger short bias in bearish regimes
    - Avoids over-accumulating gold in expensive zones
    """

    name = "CapitalMarketsMasterCompetitor"
    liquidity_buffer = 220
    max_debt_tokens = 3

    def _strategy_bias(
        self,
        sim: "Simulator",
        pid: int,
        action: Action,
        base_score: float,
        ctx: dict[str, float | int | str],
    ) -> float:
        bias = super()._strategy_bias(sim, pid, action, base_score, ctx)
        phase = str(ctx["phase"])
        spot = int(ctx["spot"])
        drift = float(ctx["drift"])
        p = sim.s.players[pid]

        top = sim.s.commerce_pile[0] if sim.s.commerce_pile else None
        if top is not None and top.card_type == "CONTRACT":
            in_cash, out_cash, in_gold, out_gold = self._contract_terms(top)
            # Favor cash-positive gold liquidation contracts when spot is elevated.
            if action.kind == "COMMERCE" and in_gold > 0 and out_cash > 0 and spot >= 400:
                bias += 120.0
            # Avoid expensive gold acquisition contracts in late/bear.
            if action.kind == "COMMERCE" and out_gold > 0 and in_cash > 0 and (phase == "BEAR" or spot >= 600):
                bias -= 120.0

        if action.kind == "EXCHANGE_SELL" and spot >= 450:
            bias += 110.0
        if action.kind == "EXCHANGE_BUY" and phase == "BEAR":
            bias -= 120.0

        if action.kind == "FUTURES" and action.mode == "OPEN_SHORT" and (phase == "BEAR" or drift < 0):
            bias += 75.0 * float(action.qty)
        if action.kind == "FUTURES" and action.mode == "OPEN_LONG" and phase == "BEAR":
            bias -= 80.0 * float(action.qty)

        # Use red borrow as discounted gold entry mainly in low-mid price regimes.
        if action.kind == "BANK" and action.mode == "BORROW_RED" and p.debt_tokens < self.max_debt_tokens and spot <= BANK_BORROW_CASH:
            bias += 65.0
        return bias


class CapitalMarketsMasterV2(CapitalMarketsMaster):
    """
    CapitalMarketsMaster with explicit discounted 2-step arbitrage awareness.
    Pairs considered:
    - futures + bank
    - exchange + commerce
    - bank + exchange
    - bank + commerce
    - futures + exchange
    - futures + commerce
    """

    name = "CapitalMarketsMasterV2"
    liquidity_buffer = 260
    max_debt_tokens = 3

    def _top_contract_prices(self, sim: "Simulator") -> tuple[Optional[float], Optional[float]]:
        """
        Returns:
        - implied_buy_price_per_gold for CASH->GOLD contracts, else None
        - implied_sell_price_per_gold for GOLD->CASH contracts, else None
        """
        if not sim.s.commerce_pile:
            return None, None
        top = sim.s.commerce_pile[0]
        if top.card_type != "CONTRACT":
            return None, None
        in_cash, out_cash, in_gold, out_gold = self._contract_terms(top)
        implied_buy = (float(in_cash) / float(out_gold)) if (in_cash > 0 and out_gold > 0) else None
        implied_sell = (float(out_cash) / float(in_gold)) if (in_gold > 0 and out_cash > 0) else None
        return implied_buy, implied_sell

    def _arb_edge_bonus(
        self,
        raw_edge: float,
        *,
        qty: int = 1,
        price_sensitive: bool = False,
        availability_sensitive: bool = False,
    ) -> float:
        edge = float(raw_edge)
        if edge < BOT_ARB_MIN_EDGE:
            return 0.0
        edge = min(edge, BOT_ARB_MAX_EDGE)
        mult = BOT_ARB_TWO_STEP_DISCOUNT
        if price_sensitive:
            mult *= BOT_ARB_PRICE_UNCERTAINTY_MULT
        if availability_sensitive:
            mult *= BOT_ARB_AVAILABILITY_UNCERTAINTY_MULT
        return edge * mult * BOT_ARB_TWO_STEP_EDGE_WEIGHT * float(max(1, int(qty)))

    def _two_step_arb_bonus(
        self,
        sim: "Simulator",
        pid: int,
        action: Action,
        ctx: dict[str, float | int | str],
    ) -> float:
        # NOTE: These are intentionally discounted because they usually require
        # a second round and can be disrupted by spot/futures moves and card availability.
        _p = sim.s.players[pid]
        spot = float(ctx["spot"])
        fut_px = float(ctx["futures_price"])
        implied_buy, implied_sell = self._top_contract_prices(sim)
        q = int(max(1, action.qty))
        bonus = 0.0

        if action.kind == "FUTURES":
            if action.mode == "OPEN_SHORT":
                # futures + exchange: short futures now, buy spot later to cover.
                bonus += self._arb_edge_bonus(
                    fut_px - spot,
                    qty=q,
                    price_sensitive=True,
                )
                # futures + bank: short futures now, source gold later via red borrow at 300.
                bonus += self._arb_edge_bonus(
                    fut_px - float(BANK_BORROW_CASH),
                    qty=q,
                    price_sensitive=True,
                )
                # futures + commerce: short futures now, source gold later from cash->gold commerce.
                if implied_buy is not None:
                    bonus += self._arb_edge_bonus(
                        fut_px - implied_buy,
                        qty=q,
                        price_sensitive=True,
                        availability_sensitive=True,
                    )
            elif action.mode == "OPEN_LONG":
                # futures + exchange: long futures when futures marker is cheap vs spot.
                bonus += self._arb_edge_bonus(
                    spot - fut_px,
                    qty=q,
                    price_sensitive=True,
                )

        elif action.kind == "EXCHANGE_BUY":
            # exchange + commerce: buy gold then fulfill gold->cash commerce.
            if implied_sell is not None:
                bonus += self._arb_edge_bonus(
                    implied_sell - spot,
                    qty=q,
                    price_sensitive=True,
                    availability_sensitive=True,
                )
            # futures + exchange (reverse order): buy spot then open short futures.
            bonus += self._arb_edge_bonus(
                fut_px - spot,
                qty=q,
                price_sensitive=True,
            )

        elif action.kind == "BANK":
            if action.mode == "BORROW_RED":
                # bank + exchange: borrow gold at 300 equivalent, sell via exchange later.
                bonus += self._arb_edge_bonus(
                    spot - float(BANK_BORROW_CASH),
                    qty=q,
                    price_sensitive=True,
                )
                # bank + commerce: borrow gold, fulfill gold->cash commerce.
                if implied_sell is not None:
                    bonus += self._arb_edge_bonus(
                        implied_sell - float(BANK_BORROW_CASH),
                        qty=q,
                        price_sensitive=True,
                        availability_sensitive=True,
                    )
                # futures + bank (reverse order): borrow gold now, open short futures later.
                bonus += self._arb_edge_bonus(
                    fut_px - float(BANK_BORROW_CASH),
                    qty=q,
                    price_sensitive=True,
                )

        elif action.kind == "COMMERCE":
            # exchange + commerce (reverse order): cash->gold commerce then exchange sell.
            if implied_buy is not None:
                bonus += self._arb_edge_bonus(
                    spot - implied_buy,
                    qty=1,
                    price_sensitive=True,
                    availability_sensitive=True,
                )
                # futures + commerce (reverse order): cash->gold commerce then open short futures.
                bonus += self._arb_edge_bonus(
                    fut_px - implied_buy,
                    qty=1,
                    price_sensitive=True,
                    availability_sensitive=True,
                )

        return bonus

    def _strategy_bias(
        self,
        sim: "Simulator",
        pid: int,
        action: Action,
        base_score: float,
        ctx: dict[str, float | int | str],
    ) -> float:
        bias = super()._strategy_bias(sim, pid, action, base_score, ctx)
        bias += self._two_step_arb_bonus(sim, pid, action, ctx)
        return bias


class _PhaseLockedCapitalMarketsMaster(CapitalMarketsMaster):
    """
    Phase-locked wrapper for bias testing:
    - Active phases: behaves exactly like CapitalMarketsMaster.
    - Inactive phases: takes only RAISE_CAPITAL (no secondary actions).
    """

    ACTIVE_PHASES: frozenset[str] = frozenset()

    def _is_active_phase(self, sim: "Simulator") -> bool:
        return sim.phase() in self.ACTIVE_PHASES

    def pre_main_secondary(self, sim: "Simulator", pid: int) -> None:
        if self._is_active_phase(sim):
            super().pre_main_secondary(sim, pid)
        return

    def post_main_secondary(self, sim: "Simulator", pid: int) -> None:
        if self._is_active_phase(sim):
            super().post_main_secondary(sim, pid)
        return

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        if self._is_active_phase(sim):
            return super().choose_main_action(sim, pid, legal)
        for a in legal:
            if a.kind == "RAISE_CAPITAL":
                return a
        return legal[0]

    def choose_followup_action(
        self,
        sim: "Simulator",
        pid: int,
        category: str,
        legal: list[Action],
        step_index: int,
    ) -> Optional[Action]:
        if self._is_active_phase(sim):
            return super().choose_followup_action(sim, pid, category, legal, step_index)
        return None


class CapitalMarketsEarly(_PhaseLockedCapitalMarketsMaster):
    name = "CapitalMarketsEarly"
    ACTIVE_PHASES = frozenset({"EARLY"})


class CapitalMarketsLate(_PhaseLockedCapitalMarketsMaster):
    name = "CapitalMarketsLate"
    ACTIVE_PHASES = frozenset({"LATE"})


class CapitalMarketsBear(_PhaseLockedCapitalMarketsMaster):
    name = "CapitalMarketsBear"
    ACTIVE_PHASES = frozenset({"BEAR"})


class CapitalMarketsEarlyLate(_PhaseLockedCapitalMarketsMaster):
    name = "CapitalMarketsEarlyLate"
    ACTIVE_PHASES = frozenset({"EARLY", "LATE"})


class CapitalMarketsEarlyBear(_PhaseLockedCapitalMarketsMaster):
    name = "CapitalMarketsEarlyBear"
    ACTIVE_PHASES = frozenset({"EARLY", "BEAR"})


class CapitalMarketsLateBear(_PhaseLockedCapitalMarketsMaster):
    name = "CapitalMarketsLateBear"
    ACTIVE_PHASES = frozenset({"LATE", "BEAR"})


class CapitalMarketsLookaheadBot(CapitalMarketsMasterV2):
    """
    Shallow search bot:
    - Top-K candidate pruning from immediate score.
    - 2-ply lookahead via one-turn rollout to next own decision point.
    - Deterministic tie breaks.
    """

    name = "CapitalMarketsLookaheadBot"
    liquidity_buffer = 240
    max_debt_tokens = 3

    def _clone_for_rollout(self, sim: "Simulator") -> "Simulator":
        # Telemetry/log history are large and not needed for action search.
        orig_logs = sim.s.logs
        orig_telemetry = sim.s.telemetry_history
        sim.s.logs = []
        sim.s.telemetry_history = []
        try:
            child: Simulator = copy.deepcopy(sim)
        finally:
            sim.s.logs = orig_logs
            sim.s.telemetry_history = orig_telemetry
        child.s.logs = []
        child.s.telemetry_history = []
        child.log_enabled = False
        setattr(child, "_in_rollout", True)
        setattr(child, "_disable_rollout_telemetry", True)
        if hasattr(child, "_collect_bot_explain"):
            setattr(child, "_collect_bot_explain", None)
        return child

    def _evaluate_state(self, sim: "Simulator", pid: int) -> tuple[float, list[str]]:
        p = sim.s.players[pid]
        if p.eliminated:
            return -1e12, ["eliminated state"]

        phase = sim.phase()
        spot = float(sim.spot_price())
        fut_px = float(sim.futures_price())
        pool = int(sim.s.public_gold_pool)
        ext = int(sim.s.external_gold_pool)
        score = float(sim.net_worth(pid))
        reasons: list[str] = []

        # Liquidity preservation.
        if p.cash < self.liquidity_buffer:
            penalty = float(self.liquidity_buffer - p.cash) * 0.55
            score -= penalty
            reasons.append(f"cash buffer penalty {-penalty:.1f}")
        else:
            bonus = min(140.0, float(p.cash - self.liquidity_buffer) * 0.08)
            score += bonus
            reasons.append(f"cash reserve bonus +{bonus:.1f}")

        # Exchange-pool scarcity premium for physical gold.
        scarcity = max(0, 8 - pool)
        phase_mult = 1.25 if phase == "LATE" else 0.65 if phase == "BEAR" else 0.95
        scarcity_bonus = float(p.gold_hand) * float(scarcity) * 12.0 * phase_mult
        if scarcity_bonus != 0:
            score += scarcity_bonus
            reasons.append(f"scarcity premium +{scarcity_bonus:.1f}")

        # Visible commerce pressure (pending auto-resolution).
        demand_cards = 0
        supply_cards = 0
        for c in sim.s.commerce_pile:
            ok, mode = sim.can_auto_resolve_commerce_from_market(c)
            if not ok:
                continue
            if mode == "DEMAND_GOLD_FOR_CASH":
                demand_cards += 1
            elif mode == "SUPPLY_GOLD_FOR_CASH":
                supply_cards += 1
        pressure = demand_cards - supply_cards
        if pressure != 0 and p.gold_hand > 0:
            press_mult = 20.0 if phase == "LATE" else 14.0
            commerce_pressure = float(pressure) * float(p.gold_hand) * press_mult
            score += commerce_pressure
            reasons.append(f"commerce pressure +{commerce_pressure:.1f}")

        # Bear transition / phase danger.
        rounds_to_bear = max(0, ROUND_PHASE_SIZE * 2 - sim.s.round_index)
        if phase == "LATE" and rounds_to_bear <= 2 and p.gold_hand > 4 and pressure <= 0:
            penalty = float(p.gold_hand - 4) * 55.0
            score -= penalty
            reasons.append(f"pre-bear inventory penalty {-penalty:.1f}")
        if phase == "BEAR" and pressure < 0 and p.gold_hand > 2:
            penalty = float(p.gold_hand - 2) * 45.0
            score -= penalty
            reasons.append(f"bear oversupply penalty {-penalty:.1f}")

        # Spot-futures divergence and settlement risk.
        basis = spot - fut_px
        if p.futures_long > 0 and basis > 0:
            b = float(p.futures_long) * basis * 0.28
            score += b
            reasons.append(f"long basis edge +{b:.1f}")
        if p.futures_short > 0 and basis < 0:
            b = float(p.futures_short) * (-basis) * 0.28
            score += b
            reasons.append(f"short basis edge +{b:.1f}")
        rts = sim.rounds_until_next_system("SETTLEMENT_DAY")
        if rts is not None and rts <= 2:
            uncovered = max(0, p.futures_short - p.gold_hand)
            if uncovered > 0:
                penalty = float(uncovered) * spot * 0.42
                score -= penalty
                reasons.append(f"uncovered short risk {-penalty:.1f}")

        # Bank optionality recognition.
        if spot > BANK_BORROW_CASH and p.cash >= BANK_BORROW_CASH and ext > 0:
            b = min(140.0, (spot - float(BANK_BORROW_CASH)) * 0.30)
            score += b
            reasons.append(f"bank->gold optionality +{b:.1f}")
        if p.yellow_debt_tokens > 0 and spot > float(YELLOW_DEBT_NW_SPOT_REFERENCE):
            yb = float(p.yellow_debt_tokens) * (spot - float(YELLOW_DEBT_NW_SPOT_REFERENCE)) * 0.20
            score += yb
            reasons.append(f"yellow token carry +{yb:.1f}")

        return score, reasons

    def _candidate_trace_row(
        self,
        sim: "Simulator",
        pid: int,
        action: Action,
        immediate: float,
        lookahead_state: float,
        followup: float,
        total: float,
        reasons: list[str],
    ) -> dict:
        return {
            "action": f"{action.kind}{(':'+action.mode) if action.mode else ''} x{action.qty}",
            "immediate": float(immediate),
            "lookahead_state": float(lookahead_state),
            "followup": float(followup),
            "total": float(total),
            "reason": "; ".join(reasons[:3]) if reasons else "",
            "round": int(sim.s.round_index + 1),
            "phase": str(sim.phase()),
            "spot": int(sim.spot_price()),
            "futures_price": int(sim.futures_price()),
            "exchange_pool": int(sim.s.public_gold_pool),
            "external_pool": int(sim.s.external_gold_pool),
        }

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        if not legal:
            raise IllegalActionError("No legal actions for lookahead bot")

        # Prevent recursive deep-search during rollout.
        if getattr(sim, "_in_rollout", False):
            return super().choose_main_action(sim, pid, legal)

        immediate_scores = [(a, self._score_action(sim, pid, a)) for a in legal]
        immediate_scores.sort(key=lambda t: (-t[1], self._action_sort_key(t[0])))
        candidates = immediate_scores[: max(1, min(LOOKAHEAD_TOP_K, len(immediate_scores)))]

        best_action = candidates[0][0]
        best_total = -1e18
        best_key = (999, 999, 999)
        trace_rows: list[dict] = []

        for action, imm in candidates:
            child = self._clone_for_rollout(sim)
            try:
                child._execute_main_action_single(pid, action)
                child.execute_bonus_actions(pid, child.action_category(action.kind))
            except IllegalActionError:
                continue

            # Fast 2-ply fallback:
            # evaluate child state + best immediate follow-up in that child.
            # This preserves tactical 2-step setup awareness while remaining batch-usable.
            lookahead_state, reasons = self._evaluate_state(child, pid)

            followup = 0.0
            if child.s.round_index < ROUND_TOTAL and not child.s.players[pid].eliminated:
                next_legal = child.legal_main_actions(pid)
                if next_legal:
                    followup = max(self._score_action(child, pid, a) for a in next_legal)

            total = (
                lookahead_state
                + LOOKAHEAD_IMMEDIATE_WEIGHT * float(imm)
                + LOOKAHEAD_FOLLOWUP_WEIGHT * float(followup)
            )
            key = self._action_sort_key(action)
            if total > best_total or (total == best_total and key < best_key):
                best_action = action
                best_total = total
                best_key = key
            trace_rows.append(
                self._candidate_trace_row(
                    sim,
                    pid,
                    action,
                    float(imm),
                    float(lookahead_state),
                    float(followup),
                    float(total),
                    reasons,
                )
            )

        capture = getattr(sim, "_collect_bot_explain", None)
        if isinstance(capture, dict) and int(capture.get("pid", -1)) == pid and not bool(capture.get("captured", False)):
            trace_rows.sort(key=lambda r: (-float(r["total"]), str(r["action"])))
            capture["captured"] = True
            capture["chosen"] = f"{best_action.kind}{(':'+best_action.mode) if best_action.mode else ''} x{best_action.qty}"
            capture["rows"] = trace_rows
            capture["context"] = {
                "round": int(sim.s.round_index + 1),
                "phase": str(sim.phase()),
                "spot": int(sim.spot_price()),
                "futures_price": int(sim.futures_price()),
                "exchange_pool": int(sim.s.public_gold_pool),
                "external_pool": int(sim.s.external_gold_pool),
                "player_cash": int(sim.s.players[pid].cash),
                "player_gold": int(sim.s.players[pid].gold_hand),
                "player_long": int(sim.s.players[pid].futures_long),
                "player_short": int(sim.s.players[pid].futures_short),
            }
            top_reason = trace_rows[0]["reason"] if trace_rows else ""
            if top_reason:
                capture["explanation"] = (
                    f"Selected {capture['chosen']} because projected state value is highest: {top_reason}"
                )
            else:
                capture["explanation"] = f"Selected {capture['chosen']} by highest projected lookahead score."

        return best_action

    def choose_followup_action(
        self,
        sim: "Simulator",
        pid: int,
        category: str,
        legal: list[Action],
        step_index: int,
    ) -> Optional[Action]:
        if not legal:
            return None
        # Keep follow-up cheap: immediate score only.
        return self._select_best(sim, pid, legal)


# ============================================================================
# Simulator
# ============================================================================


class Simulator:
    def __init__(
        self,
        rng: Optional[random.Random] = None,
        bots: Optional[list[BaseBot]] = None,
        log_enabled: bool = True,
        vol_mode: str = DEFAULT_VOL_MODE,
    ):
        self.rng = rng or random.Random()
        self.log_enabled = bool(log_enabled)
        self.vol_mode = str(vol_mode)
        if self.vol_mode not in ("per_round", "per_turn"):
            raise ValueError("vol_mode must be 'per_round' or 'per_turn'")
        self.current_round_market_die_results: list[int] = []
        self.telemetry_seq = 0

        self.bots = bots[:] if bots is not None else make_bots()
        if len(self.bots) != NUM_PLAYERS:
            raise ValueError(f"Expected {NUM_PLAYERS} bots, got {len(self.bots)}")

        players: list[PlayerState] = []
        for i, b in enumerate(self.bots):
            p = PlayerState(pid=i, bot_name=b.name)
            for u in ALL_UPGRADES:
                p.upgrades[u] = 0
            b._ensure_debug(p)
            players.append(p)

        phase_decks = build_phase_cards(self.rng)

        self.s = GameState(
            rng=self.rng,
            players=players,
            phase_decks=phase_decks,
            commerce_pile=[],
            commerce_discard=[],
            spot_idx=INITIAL_SPOT_INDEX,
            futures_idx=INITIAL_FUTURES_INDEX,
            public_gold_pool=PUBLIC_GOLD_POOL_START,
            external_gold_pool=EXTERNAL_GOLD_POOL_START,
            futures_cards_remaining=FUTURES_CARDS_TOTAL,
            round_index=0,
            upgrade_supply=init_upgrade_supply(),
            counters={
                "times_market_die_rolls": 0,
                "times_public_gold_pool_hit_zero": 0,
                "times_external_pool_hit_zero": 0,
                "times_futures_cards_exhausted": 0,
                "times_cash_settlement_due_to_no_gold": 0,
                "times_exchange_buy_blocked_pool_shortage": 0,
                "times_commerce_blocked_pool_shortage": 0,
                "debt_forgiven_by_forfeit_count": 0,
                "eliminations_count": 0,
                "eliminations_insufficient_cash_after_forfeit": 0,
                "eliminations_short_settlement": 0,
                "eliminations_interest_due": 0,
                "commerce_cards_seen": 0,
                "commerce_actions_taken": 0,
                "settlement_day_resolutions": 0,
                "interest_due_resolutions": 0,
                "integrity_warnings": 0,
                "times_commerce_player_gold_to_external": 0,
                "times_commerce_player_gold_from_external": 0,
                "times_commerce_market_removed_gold_from_exchange": 0,
                "times_commerce_market_added_gold_to_exchange": 0,
                "times_commerce_auto_resolution_failed_insufficient_pool": 0,
            },
        )

        self.spot_history = [self.spot_price()]
        self.futures_price_history = [self.futures_price()]
        self.round_spot_history: list[int] = []
        self.max_public_gold_pool = self.s.public_gold_pool
        self.min_public_gold_pool = self.s.public_gold_pool
        self.max_external_gold_pool = self.s.external_gold_pool
        self.min_external_gold_pool = self.s.external_gold_pool
        self.log(
            f"Game setup: Exchange Pool seeded with {self.s.public_gold_pool} gold, "
            f"External Pool seeded with {self.s.external_gold_pool} gold."
        )
        self.validate_state("init")
        self.record_telemetry_snapshot(trigger="setup", active_player=None)

    # ---- basics

    def log(self, msg: str) -> None:
        if self.log_enabled:
            self.s.log(msg)

    def spot_price(self) -> int:
        return TRACK_LEVELS[self.s.spot_idx]

    def futures_price(self) -> int:
        return TRACK_LEVELS[self.s.futures_idx]

    def move_spot(self, step: int) -> None:
        if step == 0:
            return
        old = self.spot_price()
        self.s.spot_idx = max(0, min(len(TRACK_LEVELS) - 1, self.s.spot_idx + int(step)))
        new = self.spot_price()
        if new != old:
            self.log(f"    Spot move {step:+d}: {old} -> {new}")
        self.spot_history.append(self.spot_price())

    def move_futures(self, step: int) -> None:
        if step == 0:
            return
        old = self.futures_price()
        self.s.futures_idx = max(0, min(len(TRACK_LEVELS) - 1, self.s.futures_idx + int(step)))
        new = self.futures_price()
        if new != old:
            self.log(f"    Futures move {step:+d}: {old} -> {new}")
        self.futures_price_history.append(self.futures_price())

    def phase(self) -> str:
        return phase_for_round(self.s.round_index)

    def debit_cash(self, pid: int, amount: int) -> None:
        if amount < 0:
            raise IllegalActionError("Negative cash debit")
        p = self.s.players[pid]
        if p.cash < amount:
            raise IllegalActionError("Insufficient cash")
        p.cash -= int(amount)

    def credit_cash(self, pid: int, amount: int, _reason: str = "") -> int:
        if amount < 0:
            raise IllegalActionError("Negative cash credit")
        p = self.s.players[pid]
        p.cash += int(amount)
        return int(amount)

    def add_public_gold(self, qty: int) -> None:
        if qty < 0:
            raise IllegalActionError("Negative public pool add")
        before = self.s.public_gold_pool
        self.s.public_gold_pool += int(qty)
        if self.s.public_gold_pool > GOLD_SUPPLY_TOTAL:
            raise RuntimeError("Public gold pool exceeds physical total")
        self.max_public_gold_pool = max(self.max_public_gold_pool, self.s.public_gold_pool)
        self.min_public_gold_pool = min(self.min_public_gold_pool, self.s.public_gold_pool)
        if before > 0 and self.s.public_gold_pool == 0:
            self.s.counters["times_public_gold_pool_hit_zero"] += 1

    def consume_public_gold(self, qty: int) -> int:
        if qty <= 0:
            return 0
        before = self.s.public_gold_pool
        got = min(before, int(qty))
        self.s.public_gold_pool -= got
        self.max_public_gold_pool = max(self.max_public_gold_pool, self.s.public_gold_pool)
        self.min_public_gold_pool = min(self.min_public_gold_pool, self.s.public_gold_pool)
        if before > 0 and self.s.public_gold_pool == 0:
            self.s.counters["times_public_gold_pool_hit_zero"] += 1
        return got

    def add_external_gold(self, qty: int) -> None:
        if qty < 0:
            raise IllegalActionError("Negative external pool add")
        self.s.external_gold_pool += int(qty)
        if self.s.external_gold_pool > GOLD_SUPPLY_TOTAL:
            raise RuntimeError("External gold pool exceeds physical total")
        self.max_external_gold_pool = max(self.max_external_gold_pool, self.s.external_gold_pool)
        self.min_external_gold_pool = min(self.min_external_gold_pool, self.s.external_gold_pool)

    def consume_external_gold(self, qty: int) -> int:
        if qty <= 0:
            return 0
        before = self.s.external_gold_pool
        got = min(before, int(qty))
        self.s.external_gold_pool -= got
        self.max_external_gold_pool = max(self.max_external_gold_pool, self.s.external_gold_pool)
        self.min_external_gold_pool = min(self.min_external_gold_pool, self.s.external_gold_pool)
        if before > 0 and self.s.external_gold_pool == 0:
            self.s.counters["times_external_pool_hit_zero"] += 1
        return got

    def upgrade_count(self, p: PlayerState, upgrade: str) -> int:
        return int(p.upgrades.get(upgrade, 0))

    def upgrade_supply_remaining(self, upgrade: str) -> int:
        return int(self.s.upgrade_supply.get(upgrade, 0))

    def total_debt_tokens(self, p: PlayerState) -> int:
        return int(p.yellow_debt_tokens + p.red_debt_tokens)

    def _remaining_commerce_deck_count(self) -> int:
        return int(sum(len(self.s.phase_decks[ph]) for ph in ("EARLY", "LATE", "BEAR")))

    def _market_die_result_this_round(self) -> Optional[str]:
        if not self.current_round_market_die_results:
            return None
        if len(self.current_round_market_die_results) == 1:
            return f"{self.current_round_market_die_results[0]:+d}"
        return ",".join(f"{v:+d}" for v in self.current_round_market_die_results)

    def record_telemetry_snapshot(self, trigger: str, active_player: Optional[int]) -> None:
        if getattr(self, "_disable_rollout_telemetry", False):
            return
        self.telemetry_seq += 1
        total_player_gold = int(sum(p.gold_hand + p.gold_collateral for p in self.s.players))
        total_player_cash = int(sum(p.cash + p.cash_collateral for p in self.s.players))
        total_open_longs = int(sum(p.futures_long for p in self.s.players))
        total_open_shorts = int(sum(p.futures_short for p in self.s.players))
        total_debt = int(sum(self.total_debt_tokens(p) for p in self.s.players))
        per_players: list[dict] = []
        for p in self.s.players:
            per_players.append(
                {
                    "pid": p.pid,
                    "cash": int(p.cash),
                    "gold": int(p.gold_hand),
                    "ore_count": 0,
                    "completed_commerce_count": int(len(p.commerce_held)),
                    "upgrades_owned": {
                        UPGRADE_MERCHANT: int(self.upgrade_count(p, UPGRADE_MERCHANT)),
                        UPGRADE_FINANCIER: int(self.upgrade_count(p, UPGRADE_FINANCIER)),
                    },
                    "upgrades_owned_total": int(p.total_upgrade_count()),
                    "debt_tokens": int(self.total_debt_tokens(p)),
                    "long_positions": int(p.futures_long),
                    "short_positions": int(p.futures_short),
                    "net_worth_estimate": int(self.net_worth(p.pid)),
                }
            )
        rec = {
            "snapshot_index": int(self.telemetry_seq),
            "trigger": str(trigger),
            "round_number": int(self.s.round_index + 1),
            "phase": str(self.phase()),
            "active_player": active_player if active_player is None else int(active_player),
            "spot_price": int(self.spot_price()),
            "spot_index": int(self.s.spot_idx),
            "futures_price": int(self.futures_price()),
            "futures_index": int(self.s.futures_idx),
            "market_die_result_this_round": self._market_die_result_this_round(),
            "exchange_pool_gold": int(self.s.public_gold_pool),
            "external_pool_gold": int(self.s.external_gold_pool),
            "total_player_gold": total_player_gold,
            "total_player_cash": total_player_cash,
            "total_player_ore": 0,
            "ore_deck_size": 0,
            "ore_discard_size": 0,
            "commerce_pile_size": int(len(self.s.commerce_pile)),
            "commerce_deck_remaining": int(self._remaining_commerce_deck_count()),
            "futures_deck_remaining": int(self.s.futures_cards_remaining),
            "total_open_longs": total_open_longs,
            "total_open_shorts": total_open_shorts,
            "total_debt_tokens": total_debt,
            "total_unminted_gold": int(self.s.external_gold_pool),
            "counter_exchange_buys": int(sum(int(pp.bot_debug.get("exchange_buys", 0)) for pp in self.s.players)),
            "counter_exchange_sells": int(sum(int(pp.bot_debug.get("exchange_sells", 0)) for pp in self.s.players)),
            "counter_commerce_fulfilled": int(sum(int(pp.bot_debug.get("commerce_fulfilled", 0)) for pp in self.s.players)),
            "counter_futures_open_long": int(sum(int(pp.bot_debug.get("futures_open_long", 0)) for pp in self.s.players)),
            "counter_futures_open_short": int(sum(int(pp.bot_debug.get("futures_open_short", 0)) for pp in self.s.players)),
            "counter_futures_close_long": int(sum(int(pp.bot_debug.get("futures_close_long", 0)) for pp in self.s.players)),
            "counter_futures_close_short": int(sum(int(pp.bot_debug.get("futures_close_short", 0)) for pp in self.s.players)),
            "counter_bank_borrow_cash": int(sum(int(pp.bot_debug.get("bank_borrow_cash", 0)) for pp in self.s.players)),
            "counter_bank_borrow_gold": int(sum(int(pp.bot_debug.get("bank_borrow_gold", 0)) for pp in self.s.players)),
            "counter_bank_repay": int(sum(int(pp.bot_debug.get("bank_repay", 0)) for pp in self.s.players)),
            "counter_raise_capital": int(sum(int(pp.bot_debug.get("raise_capital", 0)) for pp in self.s.players)),
            "counter_settlement_events": int(self.s.counters.get("settlement_day_resolutions", 0)),
            "counter_interest_due_events": int(self.s.counters.get("interest_due_resolutions", 0)),
            "counter_exchange_pool_hit_zero": int(self.s.counters.get("times_public_gold_pool_hit_zero", 0)),
            "counter_external_pool_hit_zero": int(self.s.counters.get("times_external_pool_hit_zero", 0)),
            "counter_cash_settlement_due_to_no_gold": int(self.s.counters.get("times_cash_settlement_due_to_no_gold", 0)),
            "counter_commerce_market_removed_gold_from_exchange": int(
                self.s.counters.get("times_commerce_market_removed_gold_from_exchange", 0)
            ),
            "counter_commerce_market_added_gold_to_exchange": int(
                self.s.counters.get("times_commerce_market_added_gold_to_exchange", 0)
            ),
            "players": per_players,
        }
        self.s.telemetry_history.append(rec)

    # ---- event flow

    def resolve_round_events(self) -> None:
        self.current_round_market_die_results = []
        ph = self.phase()
        deck = self.s.phase_decks[ph]
        n = EVENT_DRAWS_PER_PHASE.get(ph, 1)
        late_start_round = ROUND_PHASE_SIZE
        bear_start_round = ROUND_PHASE_SIZE * 2
        is_late_phase_start = self.s.round_index == late_start_round
        is_bear_phase_start = self.s.round_index == bear_start_round
        drawn_names: list[str] = []
        self.log(f"Round {self.s.round_index + 1:02d} [{ph}] draw {n} Commerce-Event card(s)")
        for draw_idx in range(n):
            if not deck:
                self.log(f"  {ph} deck empty")
                break
            card = deck.pop()
            drawn_names.append(card.name)
            self.s.counters["commerce_cards_seen"] += 1
            if card.card_type == "CONTRACT":
                self.s.commerce_pile.insert(0, card)
                self.log(f"  COMMERCE-EVENT: {card.name}")
                self.log(f"    Contract added to TOP of pile (pile={len(self.s.commerce_pile)})")
            else:
                self.log(f"  SYSTEM-EVENT: {card.name}")
                if card.system_kind == "SETTLEMENT_DAY":
                    self.resolve_settlement_day()
                    self.s.counters["settlement_day_resolutions"] += 1
                elif card.system_kind == "INTEREST_DUE":
                    interest_per_token = 100 if card.phase == "BEAR" else 50
                    self.resolve_interest_due(per_token=interest_per_token)
                    self.s.counters["interest_due_resolutions"] += 1
                self.s.commerce_discard.append(card)

            # New ruleset timing:
            # - Settlement resolves automatically at start of LATE and BEAR,
            #   immediately after the first new-phase commerce card is drawn.
            # - Interest resolves only at start of BEAR (after first bear card draw).
            if draw_idx == 0 and (is_late_phase_start or is_bear_phase_start):
                self.log("  PHASE-START: SETTLEMENT DAY auto-trigger")
                self.resolve_settlement_day()
                self.s.counters["settlement_day_resolutions"] += 1
                if is_bear_phase_start:
                    self.log(f"  PHASE-START: INTEREST DUE auto-trigger (${INTEREST_DUE_PER_TOKEN} per debt token)")
                    self.resolve_interest_due(per_token=INTEREST_DUE_PER_TOKEN)
                    self.s.counters["interest_due_resolutions"] += 1
        self.s.current_event = " | ".join(drawn_names) if drawn_names else "(none)"
        self.record_telemetry_snapshot(trigger="round_event", active_player=None)

    def maybe_roll_market_die_round(self) -> None:
        if self.vol_mode != "per_round":
            return
        if self.phase() not in ("EARLY", "LATE", "BEAR"):
            return
        step = self.rng.choice(MARKET_DIE_STEPS)
        self.current_round_market_die_results.append(int(step))
        self.s.counters["times_market_die_rolls"] += 1
        self.log(f"  Market die ({self.phase()}, per_round): {step:+d}")
        self.move_spot(step)

    def maybe_roll_market_die_turn(self, pid: int) -> None:
        if self.vol_mode != "per_turn":
            return
        if self.phase() not in ("EARLY", "LATE", "BEAR"):
            return
        step = self.rng.choice(MARKET_DIE_STEPS)
        self.current_round_market_die_results.append(int(step))
        self.s.counters["times_market_die_rolls"] += 1
        self.log(f"  Market die ({self.phase()}, per_turn) before P{pid}: {step:+d}")
        self.move_spot(step)

    def rounds_until_next_system(self, system_kind: str) -> Optional[int]:
        """Rounds to next phase-triggered system resolution under current rules."""
        target = str(system_kind).upper().strip()
        cur = int(self.s.round_index)
        late_start_round = ROUND_PHASE_SIZE
        bear_start_round = ROUND_PHASE_SIZE * 2
        if target == "SETTLEMENT_DAY":
            if cur < late_start_round:
                return late_start_round - cur
            if cur < bear_start_round:
                return bear_start_round - cur
            return None
        if target == "INTEREST_DUE":
            if cur < bear_start_round:
                return bear_start_round - cur
            return None
        return None

    # ---- contract mechanics

    def _can_pay(self, p: PlayerState, key: str, qty: int) -> bool:
        if qty < 0:
            return False
        if key == "cash":
            return p.cash >= qty
        if key == "gold":
            return p.gold_hand >= qty
        return False

    def _can_receive(self, key: str, qty: int) -> bool:
        if qty < 0:
            return False
        if key == "gold":
            return self.s.external_gold_pool >= qty
        return True

    def can_fulfill_contract(self, pid: int, card: CommerceEventCard) -> bool:
        if card.card_type != "CONTRACT":
            return False
        p = self.s.players[pid]
        if p.eliminated:
            return False
        for k, q in card.inputs:
            if not self._can_pay(p, k, q):
                return False
        for k, q in card.outputs:
            if not self._can_receive(k, q):
                return False
        return True

    def _consume_input(self, p: PlayerState, key: str, qty: int) -> None:
        if key == "cash":
            self.debit_cash(p.pid, qty)
            return
        if key == "gold":
            if p.gold_hand < qty:
                raise IllegalActionError("insufficient gold for commerce")
            p.gold_hand -= qty
            self.add_external_gold(qty)
            self.s.counters["times_commerce_player_gold_to_external"] = (
                self.s.counters.get("times_commerce_player_gold_to_external", 0) + int(qty)
            )
            return
        raise IllegalActionError(f"Unknown contract input key: {key}")

    def _apply_output(self, p: PlayerState, key: str, qty: int) -> None:
        if key == "cash":
            self.credit_cash(p.pid, qty, "COMMERCE payout")
            return
        if key == "gold":
            got = self.consume_external_gold(qty)
            if got != qty:
                self.s.counters["times_commerce_blocked_pool_shortage"] += 1
                raise IllegalActionError("external pool shortage for commerce gold output")
            p.gold_hand += got
            self.s.counters["times_commerce_player_gold_from_external"] = (
                self.s.counters.get("times_commerce_player_gold_from_external", 0) + int(got)
            )
            return
        raise IllegalActionError(f"Unknown contract output key: {key}")

    def resolve_player_fulfilled_commerce(self, pid: int, card: CommerceEventCard) -> None:
        if not self.can_fulfill_contract(pid, card):
            raise IllegalActionError("Contract not fulfillable")
        p = self.s.players[pid]
        gold_in = sum(q for k, q in card.inputs if k == "gold")
        gold_out = sum(q for k, q in card.outputs if k == "gold")
        for k, q in card.inputs:
            self._consume_input(p, k, q)
        for k, q in card.outputs:
            self._apply_output(p, k, q)
        p.commerce_held.append(card)
        p.commerce_fulfilled_total += 1
        p.bot_debug["commerce_fulfilled"] += 1
        if gold_in > 0:
            self.log(f"      P{pid} COMMERCE fulfilled: {gold_in} Gold moved from player to external pool")
        if gold_out > 0:
            self.log(f"      P{pid} COMMERCE fulfilled: {gold_out} Gold moved from external pool to player")

    def fulfill_contract(self, pid: int, card: CommerceEventCard) -> None:
        self.resolve_player_fulfilled_commerce(pid, card)

    def _contract_gold_cash_signature(self, card: CommerceEventCard) -> tuple[int, int, int, int, bool]:
        cash_in = 0
        cash_out = 0
        gold_in = 0
        gold_out = 0
        has_other = False
        for k, q in card.inputs:
            if k == "cash":
                cash_in += int(q)
            elif k == "gold":
                gold_in += int(q)
            else:
                has_other = True
        for k, q in card.outputs:
            if k == "cash":
                cash_out += int(q)
            elif k == "gold":
                gold_out += int(q)
            else:
                has_other = True
        return cash_in, cash_out, gold_in, gold_out, has_other

    def can_auto_resolve_commerce_from_market(self, card: CommerceEventCard) -> tuple[bool, str]:
        if card.card_type != "CONTRACT":
            return False, "not-contract"
        cash_in, cash_out, gold_in, gold_out, has_other = self._contract_gold_cash_signature(card)
        if has_other:
            return False, "player-only resources"
        if gold_in > 0 and cash_out > 0 and cash_in == 0 and gold_out == 0:
            if self.s.public_gold_pool >= gold_in:
                return True, "DEMAND_GOLD_FOR_CASH"
            return False, "insufficient exchange pool"
        if cash_in > 0 and gold_out > 0 and cash_out == 0 and gold_in == 0:
            if self.s.external_gold_pool >= gold_out:
                return True, "SUPPLY_GOLD_FOR_CASH"
            return False, "insufficient external pool"
        return False, "unsupported contract shape"

    def resolve_market_auto_commerce(self) -> None:
        if not self.s.commerce_pile:
            return
        remaining: list[CommerceEventCard] = []
        for card in self.s.commerce_pile:
            ok, mode = self.can_auto_resolve_commerce_from_market(card)
            if not ok:
                if mode in ("insufficient exchange pool", "insufficient external pool"):
                    self.s.counters["times_commerce_auto_resolution_failed_insufficient_pool"] = (
                        self.s.counters.get("times_commerce_auto_resolution_failed_insufficient_pool", 0) + 1
                    )
                    self.log(f"  END ROUND auto-commerce skipped ({mode}): {card.name}")
                remaining.append(card)
                continue

            _cash_in, _cash_out, gold_in, gold_out, _has_other = self._contract_gold_cash_signature(card)
            if mode == "DEMAND_GOLD_FOR_CASH":
                if self.s.public_gold_pool < gold_in:
                    self.s.counters["times_commerce_auto_resolution_failed_insufficient_pool"] = (
                        self.s.counters.get("times_commerce_auto_resolution_failed_insufficient_pool", 0) + 1
                    )
                    self.log(f"  END ROUND auto-commerce failed (exchange pool): {card.name}")
                    remaining.append(card)
                    continue
                removed = self.consume_public_gold(gold_in)
                if removed != gold_in:
                    self.s.counters["times_commerce_auto_resolution_failed_insufficient_pool"] = (
                        self.s.counters.get("times_commerce_auto_resolution_failed_insufficient_pool", 0) + 1
                    )
                    self.log(f"  END ROUND auto-commerce failed (exchange pool partial): {card.name}")
                    remaining.append(card)
                    continue
                self.add_external_gold(removed)
                self.s.counters["times_commerce_market_removed_gold_from_exchange"] = (
                    self.s.counters.get("times_commerce_market_removed_gold_from_exchange", 0) + int(removed)
                )
                old_spot = self.spot_price()
                step = int(removed)
                self.move_spot(step)
                self.log(
                    f"  END ROUND auto-commerce: removed {removed} Gold from exchange pool to external pool; "
                    f"spot +{step} ({old_spot} -> {self.spot_price()}) ({card.name})"
                )
                self.s.commerce_discard.append(card)
                continue

            if mode == "SUPPLY_GOLD_FOR_CASH":
                if self.s.external_gold_pool < gold_out:
                    self.s.counters["times_commerce_auto_resolution_failed_insufficient_pool"] = (
                        self.s.counters.get("times_commerce_auto_resolution_failed_insufficient_pool", 0) + 1
                    )
                    self.log(f"  END ROUND auto-commerce failed (external pool): {card.name}")
                    remaining.append(card)
                    continue
                added = self.consume_external_gold(gold_out)
                if added != gold_out:
                    self.s.counters["times_commerce_auto_resolution_failed_insufficient_pool"] = (
                        self.s.counters.get("times_commerce_auto_resolution_failed_insufficient_pool", 0) + 1
                    )
                    self.log(f"  END ROUND auto-commerce failed (external pool partial): {card.name}")
                    remaining.append(card)
                    continue
                self.add_public_gold(added)
                self.s.counters["times_commerce_market_added_gold_to_exchange"] = (
                    self.s.counters.get("times_commerce_market_added_gold_to_exchange", 0) + int(added)
                )
                old_spot = self.spot_price()
                step = int(added)
                self.move_spot(-step)
                self.log(
                    f"  END ROUND auto-commerce: added {added} Gold from external pool to exchange pool; "
                    f"spot -{step} ({old_spot} -> {self.spot_price()}) ({card.name})"
                )
                self.s.commerce_discard.append(card)
                continue

            remaining.append(card)
        self.s.commerce_pile = remaining

    def resolve_end_of_round(self) -> None:
        self.resolve_market_auto_commerce()
        self.validate_state(f"end round {self.s.round_index + 1}")
        self.record_telemetry_snapshot(trigger="end_of_round", active_player=None)

    # ---- futures / bank system events

    def _forfeit_upgrades(self, p: PlayerState) -> int:
        forfeited = 0
        for u in ALL_UPGRADES:
            n = int(p.upgrades.get(u, 0))
            if n > 0:
                self.s.upgrade_supply[u] = self.s.upgrade_supply.get(u, 0) + n
                p.upgrades[u] = 0
                forfeited += n
        return forfeited

    def _resolve_cash_obligation(self, pid: int, amount: int, cause: str) -> bool:
        """Return True if obligation resolved and player survives."""
        p = self.s.players[pid]
        if p.eliminated:
            return False
        if amount <= 0:
            return True
        if p.cash >= amount:
            self.debit_cash(pid, amount)
            return True

        forfeited = p.total_upgrade_count()
        if forfeited > 0:
            dropped = self._forfeit_upgrades(p)
            self.s.counters["debt_forgiven_by_forfeit_count"] += 1
            self.log(
                f"    P{pid} could not pay ${amount}; forfeited {dropped} upgrades and obligation was canceled"
            )
            return True

        p.eliminated = True
        p.elimination_cause = cause
        self.s.counters["eliminations_count"] += 1
        self.s.counters["eliminations_insufficient_cash_after_forfeit"] += 1
        if cause == "short_settlement":
            self.s.counters["eliminations_short_settlement"] += 1
        elif cause == "interest_due":
            self.s.counters["eliminations_interest_due"] += 1
        self.log(f"    P{pid} eliminated: unable to pay ${amount} ({cause})")
        return False

    def resolve_settlement_day(self) -> None:
        spot = self.spot_price()
        self.log("    SETTLEMENT DAY resolving all open futures")
        # Net longs/shorts per player first: equal opposing contracts cancel.
        net_positions: dict[int, tuple[int, int, int]] = {}
        for p in self.s.players:
            if p.eliminated:
                continue
            long_qty = int(p.futures_long)
            short_qty = int(p.futures_short)
            matched = min(long_qty, short_qty)
            net_long = long_qty - matched
            net_short = short_qty - matched
            net_positions[p.pid] = (net_long, net_short, matched)
            if matched > 0:
                self.log(
                    f"      P{p.pid} settlement netting: {matched} LONG/SHORT contracts canceled internally "
                    f"(net LONG={net_long}, net SHORT={net_short})"
                )

        # Pass 1: settle net SHORT obligations (deliver gold, else cash fallback).
        for p in self.s.players:
            if p.eliminated:
                continue
            short_qty = int(net_positions.get(p.pid, (0, 0, 0))[1])
            if short_qty <= 0:
                continue
            delivered = min(int(p.gold_hand), short_qty)
            if delivered > 0:
                p.gold_hand -= delivered
                self.add_public_gold(delivered)
            missing = short_qty - delivered
            if missing > 0:
                owed = spot * missing
                ok = self._resolve_cash_obligation(p.pid, owed, "short_settlement")
                self.s.counters["times_cash_settlement_due_to_no_gold"] += 1
                self.log(
                    f"      P{p.pid} SHORT settlement: delivered {delivered}/{short_qty} gold, "
                    f"cash fallback -${owed} ({missing} missing @ {spot}), survived={ok}"
                )
            else:
                self.log(f"      P{p.pid} SHORT settlement: delivered {delivered}/{short_qty} gold")

        # Pass 2: settle net LONG claims (receive gold from public pool, else cash fallback).
        for p in self.s.players:
            if p.eliminated:
                continue
            long_qty = int(net_positions.get(p.pid, (0, 0, 0))[0])
            if long_qty <= 0:
                continue
            got = self.consume_public_gold(long_qty)
            if got > 0:
                p.gold_hand += got
            missing = long_qty - got
            if missing > 0:
                payout = spot * missing
                self.credit_cash(p.pid, payout, "LONG settlement cash fallback")
                self.s.counters["times_cash_settlement_due_to_no_gold"] += 1
                self.log(
                    f"      P{p.pid} LONG settlement: received {got}/{long_qty} gold, "
                    f"cash fallback +${payout} ({missing} missing @ {spot})"
                )
            else:
                self.log(f"      P{p.pid} LONG settlement: received {got}/{long_qty} gold")

        # Return futures cards and clear positions.
        for p in self.s.players:
            long_qty = int(p.futures_long)
            short_qty = int(p.futures_short)
            self.s.futures_cards_remaining += long_qty + short_qty
            p.futures_long = 0
            p.futures_short = 0
            p.bot_debug["settlements_resolved"] += 1

        if self.s.futures_cards_remaining > FUTURES_CARDS_TOTAL:
            raise RuntimeError("Futures cards exceed total after settlement")

    def resolve_interest_due(self, per_token: int = INTEREST_DUE_PER_TOKEN) -> None:
        self.log(f"    INTEREST DUE resolving debt interest (${int(per_token)} per debt token)")
        for p in self.s.players:
            if p.eliminated:
                continue
            p.sync_debt_totals()
            owed = int(self.total_debt_tokens(p)) * int(per_token)
            if owed <= 0:
                continue
            ok = self._resolve_cash_obligation(p.pid, owed, "interest_due")
            self.log(f"      P{p.pid} interest owed=${owed}, survived={ok}")
            p.bot_debug["interest_events_resolved"] += 1

    # ---- legal actions

    def action_category(self, kind: str) -> str:
        if kind in ("EXCHANGE_BUY", "EXCHANGE_SELL", "COMMERCE"):
            return "TRADE"
        if kind in ("FUTURES", "BANK"):
            return "FINANCE"
        return "OTHER"

    def legal_main_actions(self, pid: int) -> list[Action]:
        p = self.s.players[pid]
        if p.eliminated:
            return []
        actions: list[Action] = []

        # EXCHANGE
        buy_cost = self.spot_price()
        if self.s.public_gold_pool >= 1 and p.cash >= buy_cost:
            actions.append(Action("EXCHANGE_BUY", 1))
        elif p.cash >= buy_cost and self.s.public_gold_pool <= 0:
            self.s.counters["times_exchange_buy_blocked_pool_shortage"] += 1

        if p.gold_hand >= 1:
            actions.append(Action("EXCHANGE_SELL", 1))

        # COMMERCE (top card only)
        if self.s.commerce_pile:
            top = self.s.commerce_pile[0]
            if self.can_fulfill_contract(pid, top):
                actions.append(Action("COMMERCE", 1))
            else:
                gold_out = sum(q for k, q in top.outputs if k == "gold")
                if gold_out > 0 and self.s.external_gold_pool < gold_out:
                    self.s.counters["times_commerce_blocked_pool_shortage"] += 1

        # FUTURES
        for qty in range(FUTURES_ACTION_LIMIT, 0, -1):
            if qty <= self.s.futures_cards_remaining and p.cash >= self.futures_price() * qty:
                actions.append(Action("FUTURES", qty, "OPEN_LONG"))
            if qty <= self.s.futures_cards_remaining:
                actions.append(Action("FUTURES", qty, "OPEN_SHORT"))
            if qty <= p.futures_long:
                actions.append(Action("FUTURES", qty, "CLOSE_LONG"))
            if qty <= p.futures_short and p.cash >= self.futures_price() * qty:
                actions.append(Action("FUTURES", qty, "CLOSE_SHORT"))

        # BANK (borrow only; repayments are secondary actions).
        for qty in range(1, BANK_ACTION_TOKEN_LIMIT + 1):
            if p.gold_hand >= qty:
                actions.append(Action("BANK", qty, "BORROW_YELLOW"))
            if p.cash >= BANK_BORROW_CASH * qty and self.s.external_gold_pool >= qty:
                actions.append(Action("BANK", qty, "BORROW_RED"))

        # Safety valve
        actions.append(Action("RAISE_CAPITAL", 1))

        if ALLOW_PASS_MAIN:
            actions.append(Action("PASS", 1))

        return actions

    # ---- secondary compatibility helpers

    def sell_ore_cards(self, _pid: int, _cards: list[str]) -> int:
        # Capital Markets side has no ore.
        return 0

    def repay_debt_secondary(self, pid: int, debt_type: str, pay_with: str, qty: int = 1) -> None:
        """
        Secondary action: repay Yellow/Red debt tokens any time on player's turn.
        debt_type in {"YELLOW","RED"}
        pay_with in {"CASH","GOLD"}
        """
        p = self.s.players[pid]
        d = str(debt_type).strip().upper()
        m = str(pay_with).strip().upper()
        q = int(qty)
        if q <= 0:
            raise IllegalActionError("Repay qty must be >= 1")
        if p.eliminated:
            raise IllegalActionError("Eliminated player cannot repay debt")

        if d == "YELLOW":
            if p.yellow_debt_tokens < q or p.gold_collateral < q:
                raise IllegalActionError("Not enough yellow debt tokens to repay")
            if m == "CASH":
                self.debit_cash(pid, BANK_REPAY_CASH * q)
                p.gold_collateral -= q
                p.gold_hand += q
                p.yellow_debt_tokens -= q
                p.bot_debug["bank_repay"] += q
                self.log(
                    f"    P{pid} secondary REPAY YELLOW x{q} with CASH: "
                    f"-${BANK_REPAY_CASH*q}, +{q} gold (released collateral)"
                )
            elif m == "GOLD":
                if p.gold_hand < q:
                    raise IllegalActionError("Not enough gold to repay yellow with gold")
                # Delivering gold and releasing equal gold collateral is net zero gold in hand.
                p.gold_collateral -= q
                p.yellow_debt_tokens -= q
                p.bot_debug["bank_repay"] += q
                self.log(
                    f"    P{pid} secondary REPAY YELLOW x{q} with GOLD: "
                    f"delivered {q} gold and released {q} collateral gold"
                )
            else:
                raise IllegalActionError("pay_with must be CASH or GOLD")

        elif d == "RED":
            if p.red_debt_tokens < q or p.cash_collateral < BANK_REPAY_CASH * q:
                raise IllegalActionError("Not enough red debt tokens to repay")
            if m == "CASH":
                # Pay 300 and immediately receive the posted 300 collateral.
                self.debit_cash(pid, BANK_REPAY_CASH * q)
                p.cash_collateral -= BANK_REPAY_CASH * q
                self.credit_cash(pid, BANK_REPAY_CASH * q, "RED collateral release")
                p.red_debt_tokens -= q
                p.bot_debug["bank_repay"] += q
                self.log(f"    P{pid} secondary REPAY RED x{q} with CASH: collateral cash returned")
            elif m == "GOLD":
                if p.gold_hand < q:
                    raise IllegalActionError("Not enough gold to repay red with gold")
                p.gold_hand -= q
                self.add_public_gold(q)
                p.cash_collateral -= BANK_REPAY_CASH * q
                self.credit_cash(pid, BANK_REPAY_CASH * q, "RED collateral release")
                p.red_debt_tokens -= q
                p.bot_debug["bank_repay"] += q
                self.log(
                    f"    P{pid} secondary REPAY RED x{q} with GOLD: -{q} gold, +${BANK_REPAY_CASH*q}, gold returned to pool"
                )
            else:
                raise IllegalActionError("pay_with must be CASH or GOLD")
        else:
            raise IllegalActionError("debt_type must be YELLOW or RED")

        p.sync_debt_totals()
        self.record_telemetry_snapshot(trigger="secondary_repay_debt", active_player=pid)

    def emergency_borrow_secondary(self, pid: int, debt_type: str, qty: int = 1) -> None:
        """
        Secondary action emergency borrowing:
        - YELLOW: deposit 1 gold -> +$EMERGENCY_BORROW_YELLOW_CASH and +1 yellow token.
        - RED: deposit $EMERGENCY_BORROW_RED_CASH -> +1 gold (from external pool) and +1 red token.
        """
        p = self.s.players[pid]
        d = str(debt_type).strip().upper()
        q = int(qty)
        if q <= 0:
            raise IllegalActionError("Emergency borrow qty must be >= 1")
        if p.eliminated:
            raise IllegalActionError("Eliminated player cannot emergency borrow")

        if d == "YELLOW":
            if p.gold_hand < q:
                raise IllegalActionError("Not enough gold for emergency yellow borrow")
            p.gold_hand -= q
            p.gold_collateral += q
            p.yellow_debt_tokens += q
            p.sync_debt_totals()
            self.credit_cash(pid, EMERGENCY_BORROW_YELLOW_CASH * q, "EMERGENCY BORROW YELLOW")
            p.bot_debug["bank_borrow"] += q
            p.bot_debug["bank_borrow_cash"] += q
            self.log(
                f"    P{pid} secondary EMERGENCY BORROW YELLOW x{q}: "
                f"-{q} gold(collateral), +${EMERGENCY_BORROW_YELLOW_CASH*q}, yellow_debt+{q}"
            )
        elif d == "RED":
            if p.cash < EMERGENCY_BORROW_RED_CASH * q:
                raise IllegalActionError("Not enough cash for emergency red borrow")
            if self.s.external_gold_pool < q:
                raise IllegalActionError("Not enough external gold for emergency red borrow")
            self.debit_cash(pid, EMERGENCY_BORROW_RED_CASH * q)
            p.cash_collateral += BANK_BORROW_CASH * q
            got = self.consume_external_gold(q)
            if got != q:
                raise IllegalActionError("External gold shortage for emergency red borrow")
            p.gold_hand += got
            p.red_debt_tokens += q
            p.sync_debt_totals()
            p.bot_debug["bank_borrow"] += q
            p.bot_debug["bank_borrow_gold"] += q
            self.log(
                f"    P{pid} secondary EMERGENCY BORROW RED x{q}: "
                f"-${EMERGENCY_BORROW_RED_CASH*q}, +{q} gold(from external), red_debt+{q}, "
                f"external_pool={self.s.external_gold_pool}"
            )
        else:
            raise IllegalActionError("debt_type must be YELLOW or RED")

        self.record_telemetry_snapshot(trigger="secondary_emergency_borrow", active_player=pid)

    def buy_upgrade(self, pid: int, upgrade: str, free: bool = False) -> None:
        p = self.s.players[pid]
        arch = str(upgrade).strip().upper()
        if arch not in ALL_UPGRADES:
            raise IllegalActionError(f"Unknown upgrade: {upgrade}")
        if arch in p.bought_upgrade_types_turn:
            raise IllegalActionError(f"Already bought {arch} this turn")
        if self.upgrade_supply_remaining(arch) <= 0:
            raise IllegalActionError(f"No supply remaining for {arch}")
        cost = int(UPGRADE_COSTS[arch])
        if not free:
            self.debit_cash(pid, cost)
        self.s.upgrade_supply[arch] -= 1
        p.upgrades[arch] = p.upgrades.get(arch, 0) + 1
        p.bought_upgrade_types_turn.add(arch)
        p.upgrades_bought_total += 1
        p.bot_debug["upgrades_bought"] += 1
        self.log(f"    P{pid} secondary BUY UPGRADE {arch}: -${0 if free else cost}")
        self.record_telemetry_snapshot(trigger="secondary_buy_upgrade", active_player=pid)

    def sell_upgrade_for_infrastructure(self, _pid: int, _upgrade: str) -> None:
        raise IllegalActionError("Infrastructure sale not active in Capital Markets")

    def claim_free_long_future(self, pid: int, qty: int) -> None:
        p = self.s.players[pid]
        q = max(0, min(int(qty), self.s.futures_cards_remaining))
        if q <= 0:
            return
        p.futures_long += q
        self.s.futures_cards_remaining -= q
        self.record_telemetry_snapshot(trigger="secondary_claim_free_long", active_player=pid)

    # ---- execution

    def _state_fingerprint(self) -> tuple:
        players_fp = tuple(
            (
                p.cash,
                p.gold_hand,
                p.debt_tokens,
                p.yellow_debt_tokens,
                p.red_debt_tokens,
                p.gold_collateral,
                p.cash_collateral,
                p.futures_long,
                p.futures_short,
                p.total_upgrade_count(),
                len(p.commerce_held),
                p.eliminated,
            )
            for p in self.s.players
        )
        return (
            self.s.spot_idx,
            self.s.futures_idx,
            self.s.public_gold_pool,
            self.s.external_gold_pool,
            self.s.futures_cards_remaining,
            len(self.s.commerce_pile),
            len(self.s.commerce_discard),
            tuple(len(self.s.phase_decks[ph]) for ph in ("EARLY", "LATE", "BEAR")),
            tuple(self.s.upgrade_supply[u] for u in ALL_UPGRADES),
            players_fp,
        )

    def _require_state_change(self, before_fp: tuple, pid: int, kind: str) -> None:
        if self._state_fingerprint() == before_fp:
            raise IllegalActionError(f"No-op action blocked for P{pid}: {kind}")

    def record_illegal_block(self, pid: int, reason: str) -> None:
        p = self.s.players[pid]
        p.illegal_blocked_total += 1
        self.log(f"    P{pid} blocked illegal: {reason}")

    def _execute_main_action_single(self, pid: int, action: Action) -> None:
        p = self.s.players[pid]
        before = self._state_fingerprint()

        if action.kind == "EXCHANGE_BUY":
            if self.s.public_gold_pool <= 0:
                self.s.counters["times_exchange_buy_blocked_pool_shortage"] += 1
                raise IllegalActionError("No public gold available")
            cost = self.spot_price()
            self.debit_cash(pid, cost)
            got = self.consume_public_gold(1)
            if got != 1:
                raise IllegalActionError("No public gold available")
            p.gold_hand += 1
            p.bot_debug["exchange_buys"] += 1
            self.log(
                f"    P{pid} MAIN EXCHANGE BUY: spot={cost}, +1 gold, pool={self.s.public_gold_pool}"
            )
            self.move_spot(+1)
            self._require_state_change(before, pid, action.kind)
            return

        if action.kind == "EXCHANGE_SELL":
            if p.gold_hand < 1:
                raise IllegalActionError("Not enough gold to sell")
            spot = self.spot_price()
            p.gold_hand -= 1
            self.add_public_gold(1)
            self.credit_cash(pid, spot, "EXCHANGE SELL")
            p.bot_debug["exchange_sells"] += 1
            self.log(
                f"    P{pid} MAIN EXCHANGE SELL: spot={spot}, -1 gold, +${spot}, pool={self.s.public_gold_pool}"
            )
            self.move_spot(-1)
            self._require_state_change(before, pid, action.kind)
            return

        if action.kind == "COMMERCE":
            if not self.s.commerce_pile:
                raise IllegalActionError("No commerce contracts available")
            top = self.s.commerce_pile[0]
            if not self.can_fulfill_contract(pid, top):
                raise IllegalActionError("Top commerce not fulfillable")
            self.s.counters["commerce_actions_taken"] += 1
            p.bot_debug["commerce_actions_taken"] += 1
            self.s.commerce_pile.pop(0)
            self.fulfill_contract(pid, top)
            self.s.commerce_discard.append(top)
            self.log(f"    P{pid} MAIN COMMERCE fulfilled: {top.name}")
            self._require_state_change(before, pid, action.kind)
            return

        if action.kind == "FUTURES":
            q = max(1, int(action.qty))
            mode = str(action.mode)
            fut_px = self.futures_price()

            if mode == "OPEN_LONG":
                if q > self.s.futures_cards_remaining:
                    self.s.counters["times_futures_cards_exhausted"] += 1
                    raise IllegalActionError("No futures cards remaining")
                self.debit_cash(pid, fut_px * q)
                p.futures_long += q
                before_cards = self.s.futures_cards_remaining
                self.s.futures_cards_remaining -= q
                p.bot_debug["futures_open_long"] += q
                self.log(f"    P{pid} MAIN FUTURES OPEN_LONG x{q} @ {fut_px}: -${fut_px*q}")
                self.move_futures(+1)
                if before_cards > 0 and self.s.futures_cards_remaining == 0:
                    self.s.counters["times_futures_cards_exhausted"] += 1

            elif mode == "OPEN_SHORT":
                if q > self.s.futures_cards_remaining:
                    self.s.counters["times_futures_cards_exhausted"] += 1
                    raise IllegalActionError("No futures cards remaining")
                self.credit_cash(pid, fut_px * q, "FUTURES OPEN_SHORT")
                p.futures_short += q
                before_cards = self.s.futures_cards_remaining
                self.s.futures_cards_remaining -= q
                p.bot_debug["futures_open_short"] += q
                self.log(f"    P{pid} MAIN FUTURES OPEN_SHORT x{q} @ {fut_px}: +${fut_px*q}")
                self.move_futures(-1)
                if before_cards > 0 and self.s.futures_cards_remaining == 0:
                    self.s.counters["times_futures_cards_exhausted"] += 1

            elif mode == "CLOSE_LONG":
                if q > p.futures_long:
                    raise IllegalActionError("Not enough long futures to close")
                p.futures_long -= q
                self.s.futures_cards_remaining += q
                self.credit_cash(pid, fut_px * q, "FUTURES CLOSE_LONG")
                p.bot_debug["futures_close_long"] += q
                self.log(f"    P{pid} MAIN FUTURES CLOSE_LONG x{q} @ {fut_px}: +${fut_px*q}")
                self.move_futures(-1)

            elif mode == "CLOSE_SHORT":
                if q > p.futures_short:
                    raise IllegalActionError("Not enough short futures to close")
                self.debit_cash(pid, fut_px * q)
                p.futures_short -= q
                self.s.futures_cards_remaining += q
                p.bot_debug["futures_close_short"] += q
                self.log(f"    P{pid} MAIN FUTURES CLOSE_SHORT x{q} @ {fut_px}: -${fut_px*q}")
                self.move_futures(+1)

            else:
                raise IllegalActionError(f"Unknown futures mode: {mode}")

            if self.s.futures_cards_remaining < 0 or self.s.futures_cards_remaining > FUTURES_CARDS_TOTAL:
                raise RuntimeError("Futures cards out of bounds")
            self._require_state_change(before, pid, action.kind)
            return

        if action.kind == "BANK":
            mode = str(action.mode)
            q = max(1, int(action.qty))
            if q > BANK_ACTION_TOKEN_LIMIT:
                raise IllegalActionError(f"Bank action qty exceeds limit {BANK_ACTION_TOKEN_LIMIT}")

            if mode == "BORROW_YELLOW":
                if p.gold_hand < q:
                    raise IllegalActionError("Not enough gold to post yellow collateral")
                p.gold_hand -= q
                p.gold_collateral += q
                p.yellow_debt_tokens += q
                p.sync_debt_totals()
                self.credit_cash(pid, BANK_BORROW_CASH * q, "BANK BORROW YELLOW")
                p.bot_debug["bank_borrow"] += q
                p.bot_debug["bank_borrow_cash"] += q
                self.log(
                    f"    P{pid} MAIN BANK BORROW_YELLOW x{q}: -{q} gold(collateral), +${BANK_BORROW_CASH*q}, "
                    f"yellow_debt+{q}"
                )
            elif mode == "BORROW_RED":
                if p.cash < BANK_BORROW_CASH * q:
                    raise IllegalActionError("Not enough cash to post red collateral")
                if self.s.external_gold_pool < q:
                    raise IllegalActionError("Not enough external gold for red borrow")
                self.debit_cash(pid, BANK_BORROW_CASH * q)
                p.cash_collateral += BANK_BORROW_CASH * q
                got = self.consume_external_gold(q)
                if got != q:
                    raise IllegalActionError("External gold shortage for red borrow")
                p.gold_hand += got
                p.red_debt_tokens += q
                p.sync_debt_totals()
                p.bot_debug["bank_borrow"] += q
                p.bot_debug["bank_borrow_gold"] += q
                self.log(
                    f"    P{pid} MAIN BANK BORROW_RED x{q}: -${BANK_BORROW_CASH*q}(collateral), "
                    f"+{q} gold(from external), red_debt+{q}, external_pool={self.s.external_gold_pool}"
                )
            else:
                raise IllegalActionError(f"Unknown bank mode: {mode}")
            self._require_state_change(before, pid, action.kind)
            return

        if action.kind == "RAISE_CAPITAL":
            self.credit_cash(pid, RAISE_CAPITAL_CASH, "RAISE CAPITAL")
            p.bot_debug["raise_capital"] += 1
            self.log(f"    P{pid} MAIN RAISE CAPITAL: +${RAISE_CAPITAL_CASH}")
            self._require_state_change(before, pid, action.kind)
            return

        if action.kind == "PASS" and ALLOW_PASS_MAIN:
            self.log(f"    P{pid} MAIN PASS")
            return

        raise IllegalActionError(f"Unknown action kind: {action.kind}")

    def execute_main_action(self, pid: int, action: Action) -> None:
        legal = self.legal_main_actions(pid)
        if action not in legal:
            raise IllegalActionError(f"Illegal main action: {action}")
        self._execute_main_action_single(pid, action)
        self.record_telemetry_snapshot(trigger=f"main_{action.kind.lower()}", active_player=pid)

    def _allowed_bonus_categories(self, p: PlayerState, main_category: str) -> tuple[int, set[str]]:
        merchant = self.upgrade_count(p, UPGRADE_MERCHANT)
        financier = self.upgrade_count(p, UPGRADE_FINANCIER)

        if main_category == "TRADE":
            return merchant, {"TRADE"}
        if main_category == "FINANCE":
            return financier, {"FINANCE"}
        return 0, set()

    def execute_bonus_actions(self, pid: int, main_category: str) -> None:
        p = self.s.players[pid]
        bot = self.bots[pid]
        slots, allowed = self._allowed_bonus_categories(p, main_category)
        if slots <= 0:
            return

        for step in range(1, slots + 1):
            legal = [a for a in self.legal_main_actions(pid) if self.action_category(a.kind) in allowed]
            if not legal:
                break
            chosen = bot.choose_followup_action(self, pid, main_category, legal, step)
            if chosen is None:
                break
            if chosen not in legal:
                self.record_illegal_block(pid, "illegal follow-up selection")
                chosen = legal[0]
            try:
                self._execute_main_action_single(pid, chosen)
                self.record_telemetry_snapshot(
                    trigger=f"followup_{str(chosen.kind).lower()}_{step}",
                    active_player=pid,
                )
            except IllegalActionError as e:
                self.record_illegal_block(pid, f"follow-up blocked: {e}")

    # ---- scoring / validation

    def net_worth(self, pid: int) -> int:
        p = self.s.players[pid]
        spot = self.spot_price()
        nw = p.cash
        nw += spot * p.gold_hand
        nw -= 100 * int(p.red_debt_tokens)
        nw += (spot - YELLOW_DEBT_NW_SPOT_REFERENCE) * int(p.yellow_debt_tokens)
        return int(nw)

    def validate_state(self, where: str) -> None:
        if not (0 <= self.s.spot_idx < len(TRACK_LEVELS)):
            raise RuntimeError(f"Spot index out of bounds at {where}")
        if not (0 <= self.s.futures_idx < len(TRACK_LEVELS)):
            raise RuntimeError(f"Futures index out of bounds at {where}")
        if self.s.public_gold_pool < 0:
            raise RuntimeError(f"Negative public gold pool at {where}")
        if self.s.external_gold_pool < 0:
            raise RuntimeError(f"Negative external gold pool at {where}")
        if self.s.futures_cards_remaining < 0:
            raise RuntimeError(f"Negative futures cards at {where}")

        for p in self.s.players:
            if (
                p.cash < 0
                or p.gold_hand < 0
                or p.yellow_debt_tokens < 0
                or p.red_debt_tokens < 0
                or p.debt_tokens < 0
                or p.gold_collateral < 0
                or p.cash_collateral < 0
                or p.futures_long < 0
                or p.futures_short < 0
            ):
                raise RuntimeError(f"Negative player state at {where} P{p.pid}")
            if p.gold_collateral != p.yellow_debt_tokens:
                raise RuntimeError(
                    f"Gold collateral mismatch at {where} P{p.pid}: collateral={p.gold_collateral}, yellow={p.yellow_debt_tokens}"
                )
            if p.cash_collateral != p.red_debt_tokens * BANK_BORROW_CASH:
                raise RuntimeError(
                    f"Cash collateral mismatch at {where} P{p.pid}: collateral={p.cash_collateral}, red={p.red_debt_tokens}"
                )
            if p.debt_tokens != self.total_debt_tokens(p):
                raise RuntimeError(
                    f"Debt total mismatch at {where} P{p.pid}: debt_tokens={p.debt_tokens}, "
                    f"yellow={p.yellow_debt_tokens}, red={p.red_debt_tokens}"
                )

        # Gold conservation.
        player_gold = sum(p.gold_hand + p.gold_collateral for p in self.s.players)
        if player_gold + self.s.public_gold_pool + self.s.external_gold_pool != GOLD_SUPPLY_TOTAL:
            raise RuntimeError(
                f"Gold invariant failed at {where}: players={player_gold}, exchange_pool={self.s.public_gold_pool}, "
                f"external_pool={self.s.external_gold_pool}, total={GOLD_SUPPLY_TOTAL}"
            )

        # Futures card conservation.
        open_contracts = sum(p.futures_long + p.futures_short for p in self.s.players)
        if open_contracts + self.s.futures_cards_remaining != FUTURES_CARDS_TOTAL:
            raise RuntimeError(
                f"Futures invariant failed at {where}: open={open_contracts}, remaining={self.s.futures_cards_remaining}, total={FUTURES_CARDS_TOTAL}"
            )

        # Upgrade conservation.
        for u in ALL_UPGRADES:
            owned = sum(self.upgrade_count(p, u) for p in self.s.players)
            rem = self.upgrade_supply_remaining(u)
            if owned + rem != UPGRADE_SUPPLY_PER_TYPE:
                raise RuntimeError(
                    f"Upgrade invariant failed {u} at {where}: owned={owned}, rem={rem}, total={UPGRADE_SUPPLY_PER_TYPE}"
                )

    # ---- turn / game

    def run_turn(self, pid: int) -> None:
        p = self.s.players[pid]
        p.sync_debt_totals()
        if p.eliminated:
            self.log(f"  P{pid} {p.bot_name} eliminated; turn skipped")
            self.record_telemetry_snapshot(trigger="turn_skipped_eliminated", active_player=pid)
            return

        p.bought_upgrade_types_turn.clear()
        bot = self.bots[pid]

        self.log(
            f"  P{pid} {bot.name} turn start | cash={p.cash} gold={p.gold_hand} "
            f"debt(Y={p.yellow_debt_tokens},R={p.red_debt_tokens},T={p.debt_tokens}) "
            f"collat(gold={p.gold_collateral},cash={p.cash_collateral}) "
            f"fut(L={p.futures_long},S={p.futures_short}) held={len(p.commerce_held)} "
            f"upg(M={self.upgrade_count(p, UPGRADE_MERCHANT)},F={self.upgrade_count(p, UPGRADE_FINANCIER)}) "
            f"spot={self.spot_price()} futures_px={self.futures_price()} "
            f"exchange_pool={self.s.public_gold_pool} external_pool={self.s.external_gold_pool}"
        )

        bot.pre_main_secondary(self, pid)

        legal = self.legal_main_actions(pid)
        if not legal:
            self.log(f"    P{pid} no legal main action")
            self.record_telemetry_snapshot(trigger="turn_end", active_player=pid)
            return

        chosen = bot.choose_main_action(self, pid, legal)
        if chosen.kind == "PASS" and not ALLOW_PASS_MAIN:
            self.record_illegal_block(pid, "PASS not allowed")
            chosen = legal[0]
        if chosen not in legal:
            self.record_illegal_block(pid, f"illegal main selection {chosen}")
            chosen = legal[0]

        try:
            self._execute_main_action_single(pid, chosen)
        except IllegalActionError as e:
            self.record_illegal_block(pid, f"main blocked: {e}")
            executed = False
            for alt in legal:
                if alt == chosen:
                    continue
                try:
                    self._execute_main_action_single(pid, alt)
                    chosen = alt
                    executed = True
                    break
                except IllegalActionError:
                    continue
            if not executed:
                self.log(f"    P{pid} all legal main actions failed")
                self.record_telemetry_snapshot(trigger="turn_end", active_player=pid)
                return

        self.execute_bonus_actions(pid, self.action_category(chosen.kind))
        bot.post_main_secondary(self, pid)
        self.validate_state(f"end turn P{pid}")
        self.record_telemetry_snapshot(trigger="turn_end", active_player=pid)

    def run_game(self) -> tuple[int, dict, list[str]]:
        self.s.round_index = 0
        while self.s.round_index < ROUND_TOTAL:
            self.resolve_round_events()
            self.maybe_roll_market_die_round()

            self.log(
                f"  Round state: spot={self.spot_price()} exchange_pool={self.s.public_gold_pool} "
                f"external_pool={self.s.external_gold_pool} futures_px={self.futures_price()} "
                f"futures_remaining={self.s.futures_cards_remaining} commerce_pile={len(self.s.commerce_pile)}"
            )

            first = self.s.round_index % NUM_PLAYERS
            for off in range(NUM_PLAYERS):
                pid = (first + off) % NUM_PLAYERS
                self.maybe_roll_market_die_turn(pid)
                self.run_turn(pid)

            self.resolve_end_of_round()
            self.round_spot_history.append(self.spot_price())
            self.s.round_index += 1

        # Final futures settlement after the last commerce draw / round actions,
        # before endgame scoring.
        self.log("=== FINAL SETTLEMENT (before endgame tally) ===")
        self.resolve_settlement_day()
        self.s.counters["settlement_day_resolutions"] += 1
        self.validate_state("after final settlement before scoring")
        self.record_telemetry_snapshot(trigger="final_settlement", active_player=None)

        final_nw = [self.net_worth(i) for i in range(NUM_PLAYERS)]
        best_nw = max(final_nw)
        top = [i for i, v in enumerate(final_nw) if v == best_nw]
        winner = self.rng.choice(top)

        self.log("=== FINAL SCORES ===")
        for i in range(NUM_PLAYERS):
            p = self.s.players[i]
            self.log(
                f"P{i} {p.bot_name}: NW={final_nw[i]} cash={p.cash} gold={p.gold_hand} "
                f"debt(Y={p.yellow_debt_tokens},R={p.red_debt_tokens},T={p.debt_tokens}) "
                f"fut(L={p.futures_long},S={p.futures_short}) held_commerce={len(p.commerce_held)}"
            )
        self.log(f"WINNER: P{winner}")
        self.record_telemetry_snapshot(trigger="game_end", active_player=None)

        final_state = {
            "spot_price": self.spot_price(),
            "futures_price": self.futures_price(),
            "max_spot_price": max(self.spot_history) if self.spot_history else self.spot_price(),
            "rounds_played": self.s.round_index,
            "players": [
                {
                    "pid": p.pid,
                    "bot": p.bot_name,
                    "cash": p.cash,
                    "gold_hand": p.gold_hand,
                    "debt_tokens": self.total_debt_tokens(p),
                    "yellow_debt_tokens": p.yellow_debt_tokens,
                    "red_debt_tokens": p.red_debt_tokens,
                    "gold_collateral": p.gold_collateral,
                    "cash_collateral": p.cash_collateral,
                    "futures_long": p.futures_long,
                    "futures_short": p.futures_short,
                    "commerce_held": len(p.commerce_held),
                    "upgrades_merchant": self.upgrade_count(p, UPGRADE_MERCHANT),
                    "upgrades_financier": self.upgrade_count(p, UPGRADE_FINANCIER),
                    "illegal_blocked": p.illegal_blocked_total,
                    "eliminated": p.eliminated,
                    "elimination_cause": p.elimination_cause,
                    "net_worth": final_nw[p.pid],
                    "debug": dict(p.bot_debug),
                }
                for p in self.s.players
            ],
            "counters": dict(self.s.counters),
            "public_gold_pool": self.s.public_gold_pool,
            "external_gold_pool": self.s.external_gold_pool,
            "futures_cards_remaining": self.s.futures_cards_remaining,
            "commerce_pile_remaining": len(self.s.commerce_pile),
            "phase_deck_remaining_by_phase": {ph: len(self.s.phase_decks[ph]) for ph in ("EARLY", "LATE", "BEAR")},
            "spot_by_round": list(self.round_spot_history),
            "spot_history": list(self.spot_history),
            "telemetry_history": list(self.s.telemetry_history),
            "telemetry_snapshots": len(self.s.telemetry_history),
            "public_pool_peak": self.max_public_gold_pool,
            "public_pool_min": self.min_public_gold_pool,
        }
        return winner, final_state, list(self.s.logs)


# ============================================================================
# Simulation API + reports
# ============================================================================


BotFactory = Callable[[], BaseBot]


def make_bots() -> list[BaseBot]:
    return [
        CapitalMarketsMasterV2(),
        CapitalMarketsMasterCompetitor(),
        CapitalMarketsMasterV2(),
        CapitalMarketsMasterCompetitor(),
    ]


BOT_REGISTRY: dict[str, Type[BaseBot]] = {
    CapitalMarketsMaster.name: CapitalMarketsMaster,
    CapitalMarketsMasterV2.name: CapitalMarketsMasterV2,
    CapitalMarketsEarly.name: CapitalMarketsEarly,
    CapitalMarketsLate.name: CapitalMarketsLate,
    CapitalMarketsBear.name: CapitalMarketsBear,
    CapitalMarketsEarlyLate.name: CapitalMarketsEarlyLate,
    CapitalMarketsEarlyBear.name: CapitalMarketsEarlyBear,
    CapitalMarketsLateBear.name: CapitalMarketsLateBear,
    CapitalMarketsLookaheadBot.name: CapitalMarketsLookaheadBot,
    CapitalMarketsMasterCompetitor.name: CapitalMarketsMasterCompetitor,
}


DEFAULT_BOT_LINEUP: list[Type[BaseBot]] = [
    CapitalMarketsMasterV2,
    CapitalMarketsMasterCompetitor,
    CapitalMarketsMasterV2,
    CapitalMarketsMasterCompetitor,
]
ADVANCED_BOT_LINEUP: list[Type[BaseBot]] = [
    CapitalMarketsMaster,
    CapitalMarketsMasterV2,
    CapitalMarketsLookaheadBot,
    CapitalMarketsMasterCompetitor,
]
NEW_TOURNAMENT_PARTICIPANTS: list[Type[BaseBot]] = [
    CapitalMarketsMaster,
    CapitalMarketsMasterV2,
    CapitalMarketsLookaheadBot,
    CapitalMarketsMasterCompetitor,
]


TRACKED_ACTION_KEYS = (
    "exchange_buys",
    "exchange_sells",
    "commerce_fulfilled",
    "futures_open_long",
    "futures_open_short",
    "futures_close_long",
    "futures_close_short",
    "bank_borrow",
    "bank_repay",
    "raise_capital",
)


def _instantiate_bot(factory: BotFactory) -> BaseBot:
    b = factory()
    if not isinstance(b, BaseBot):
        raise TypeError("factory must return BaseBot")
    return b


def _run_game_with_factories(seed: int, factories: list[BotFactory], log_enabled: bool, vol_mode: str):
    bots = [_instantiate_bot(f) for f in factories]
    sim = Simulator(rng=random.Random(seed), bots=bots, log_enabled=log_enabled, vol_mode=vol_mode)
    return sim.run_game()


def simulate_game(seed: int, bots: Optional[list[BaseBot]] = None, vol_mode: str = DEFAULT_VOL_MODE):
    sim = Simulator(rng=random.Random(seed), bots=bots, log_enabled=True, vol_mode=vol_mode)
    return sim.run_game()


def _mean(xs: list[float]) -> float:
    return statistics.mean(xs) if xs else 0.0


def _std(xs: list[float]) -> float:
    return statistics.pstdev(xs) if len(xs) > 1 else 0.0


def _avg_actions_for_count_map(action_map: dict[str, int], games: int) -> dict[str, float]:
    denom = float(max(1, games))
    return {k: action_map.get(k, 0) / denom for k in TRACKED_ACTION_KEYS}


def _format_action_usage(avg_actions: dict[str, float]) -> str:
    return (
        f"XB:{avg_actions.get('exchange_buys', 0.0):.2f} "
        f"XS:{avg_actions.get('exchange_sells', 0.0):.2f} "
        f"C:{avg_actions.get('commerce_fulfilled', 0.0):.2f} "
        f"FL:{avg_actions.get('futures_open_long', 0.0):.2f} "
        f"FS:{avg_actions.get('futures_open_short', 0.0):.2f} "
        f"FB:{avg_actions.get('bank_borrow', 0.0):.2f} "
        f"FR:{avg_actions.get('bank_repay', 0.0):.2f} "
        f"RC:{avg_actions.get('raise_capital', 0.0):.2f}"
    )


def simulate_many(N: int, base_seed: int, lineup: Optional[list[Type[BaseBot]]] = None, vol_mode: str = DEFAULT_VOL_MODE) -> dict:
    classes = lineup or DEFAULT_BOT_LINEUP
    if len(classes) != NUM_PLAYERS:
        raise ValueError(f"lineup must have {NUM_PLAYERS} bot classes")

    wins = [0] * NUM_PLAYERS
    nw_vals = [[] for _ in range(NUM_PLAYERS)]
    cash_vals = [[] for _ in range(NUM_PLAYERS)]
    gold_vals = [[] for _ in range(NUM_PLAYERS)]
    debt_vals = [[] for _ in range(NUM_PLAYERS)]
    held_vals = [[] for _ in range(NUM_PLAYERS)]
    illegal_vals = [[] for _ in range(NUM_PLAYERS)]
    action_counts = [{k: 0 for k in TRACKED_ACTION_KEYS} for _ in range(NUM_PLAYERS)]

    agg_counters: dict[str, int] = {}
    pool_peaks: list[float] = []

    for g in range(N):
        seed = base_seed + g
        bots = [cls() for cls in classes]
        winner, st, _ = simulate_game(seed, bots=bots, vol_mode=vol_mode)
        wins[winner] += 1

        for p in st["players"]:
            i = int(p["pid"])
            nw_vals[i].append(float(p["net_worth"]))
            cash_vals[i].append(float(p["cash"]))
            gold_vals[i].append(float(p["gold_hand"]))
            debt_vals[i].append(float(p["debt_tokens"]))
            held_vals[i].append(float(p["commerce_held"]))
            illegal_vals[i].append(float(p["illegal_blocked"]))
            dbg = p.get("debug", {})
            for k in TRACKED_ACTION_KEYS:
                action_counts[i][k] += int(dbg.get(k, 0))

        pool_peaks.append(float(st.get("public_pool_peak", 0)))
        for k, v in st.get("counters", {}).items():
            agg_counters[k] = agg_counters.get(k, 0) + int(v)

    per_player = []
    for i in range(NUM_PLAYERS):
        per_player.append(
            {
                "pid": i,
                "bot": classes[i].name,
                "win_rate": wins[i] / float(max(1, N)),
                "avg_nw": _mean(nw_vals[i]),
                "std_nw": _std(nw_vals[i]),
                "avg_cash": _mean(cash_vals[i]),
                "avg_gold": _mean(gold_vals[i]),
                "avg_debt": _mean(debt_vals[i]),
                "avg_commerce_held": _mean(held_vals[i]),
                "avg_illegal_blocked": _mean(illegal_vals[i]),
                "avg_actions": {
                    k: action_counts[i][k] / float(max(1, N)) for k in TRACKED_ACTION_KEYS
                },
            }
        )

    out = {
        "N": N,
        "base_seed": base_seed,
        "vol_mode": vol_mode,
        "wins": wins,
        "per_player": per_player,
        "counters": agg_counters,
        "avg_public_pool_peak": _mean(pool_peaks),
    }

    print("\n=== CAPITAL MARKETS AGGREGATE ===")
    print(f"N={N} seed={base_seed} vol_mode={vol_mode}")
    print("PID | Bot            | Win%   | AvgNW   | StdNW  | AvgCash | AvgGold | AvgDebt | AvgCommerce | AvgIllegal")
    print("-" * 108)
    for r in per_player:
        print(
            f"{r['pid']:>3d} | {r['bot']:<14s} | {100.0*r['win_rate']:6.2f} | {r['avg_nw']:7.1f} | {r['std_nw']:6.1f} | "
            f"{r['avg_cash']:7.1f} | {r['avg_gold']:7.2f} | {r['avg_debt']:7.2f} | {r['avg_commerce_held']:10.2f} | {r['avg_illegal_blocked']:.4f}"
        )
        print(f"      actions/game: {_format_action_usage(r['avg_actions'])}")
    print(f"avg_public_pool_peak={out['avg_public_pool_peak']:.2f}")
    print("\nPhysical/Critical Counters:")
    for k in (
        "times_public_gold_pool_hit_zero",
        "times_futures_cards_exhausted",
        "times_cash_settlement_due_to_no_gold",
        "times_exchange_buy_blocked_pool_shortage",
        "times_commerce_blocked_pool_shortage",
        "times_commerce_player_gold_to_external",
        "times_commerce_player_gold_from_external",
        "times_commerce_market_removed_gold_from_exchange",
        "times_commerce_market_added_gold_to_exchange",
        "times_commerce_auto_resolution_failed_insufficient_pool",
        "integrity_warnings",
        "eliminations_count",
        "eliminations_insufficient_cash_after_forfeit",
        "eliminations_short_settlement",
        "eliminations_interest_due",
        "debt_forgiven_by_forfeit_count",
    ):
        v = int(agg_counters.get(k, 0))
        print(f"  {k:45s} total={v:8d} avg/game={v/float(max(1,N)):8.4f}")

    return out


def simulate_mirror(bot_cls: Type[BaseBot], N: int, base_seed: int, vol_mode: str = DEFAULT_VOL_MODE) -> dict:
    wins = [0] * NUM_PLAYERS
    nw = [[] for _ in range(NUM_PLAYERS)]
    illegal = [[] for _ in range(NUM_PLAYERS)]
    action_counts = [{k: 0 for k in TRACKED_ACTION_KEYS} for _ in range(NUM_PLAYERS)]
    counters: dict[str, int] = {}

    for g in range(N):
        seed = base_seed + g
        factories = [bot_cls, bot_cls, bot_cls, bot_cls]
        winner, st, _ = _run_game_with_factories(seed, factories, log_enabled=False, vol_mode=vol_mode)
        wins[winner] += 1
        for p in st["players"]:
            i = int(p["pid"])
            nw[i].append(float(p["net_worth"]))
            illegal[i].append(float(p.get("illegal_blocked", 0)))
            dbg = p.get("debug", {})
            for k in TRACKED_ACTION_KEYS:
                action_counts[i][k] += int(dbg.get(k, 0))
        for k, v in st.get("counters", {}).items():
            counters[k] = counters.get(k, 0) + int(v)

    rows = []
    for i in range(NUM_PLAYERS):
        rows.append(
            {
                "seat": i,
                "win_rate": wins[i] / float(max(1, N)),
                "avg_nw": _mean(nw[i]),
                "std_nw": _std(nw[i]),
                "avg_illegal_blocked": _mean(illegal[i]),
                "avg_actions": _avg_actions_for_count_map(action_counts[i], N),
            }
        )

    print("\n=== MIRROR SELF-PLAY ===")
    print(f"bot={bot_cls.name} N={N} seed={base_seed} vol_mode={vol_mode}")
    print("Seat | Win%   | AvgNW  | StdNW  | AvgIllegal")
    print("-" * 64)
    for r in rows:
        print(
            f"{r['seat']:>4d} | {100.0*r['win_rate']:6.2f} | {r['avg_nw']:6.1f} | {r['std_nw']:6.1f} | {r['avg_illegal_blocked']:.4f}"
        )
        print(f"      actions/game: {_format_action_usage(r['avg_actions'])}")

    print("\nMirror counters:")
    for k in (
        "integrity_warnings",
        "times_commerce_player_gold_to_external",
        "times_commerce_player_gold_from_external",
        "times_commerce_market_removed_gold_from_exchange",
        "times_commerce_market_added_gold_to_exchange",
        "times_commerce_auto_resolution_failed_insufficient_pool",
    ):
        v = int(counters.get(k, 0))
        print(f"  {k:52s} total={v:8d} avg/game={v/float(max(1,N)):8.4f}")

    return {"rows": rows, "counters": counters}


def run_mixed_pool(N: int, base_seed: int, vol_mode: str = DEFAULT_VOL_MODE) -> None:
    """
    Mixed rational pool with seat rotation.
    """
    participants = [
        CapitalMarketsLookaheadBot,
        CapitalMarketsMasterV2,
        CapitalMarketsMasterCompetitor,
        CapitalMarketsMaster,
    ]
    print("\n=== MIXED POOL ===")
    print(f"participants={[p.name for p in participants]} N={N} seed={base_seed} vol_mode={vol_mode}")

    records = {
        p.name: {
            "wins": 0,
            "games": 0,
            "nw": [],
            "actions": {k: 0 for k in TRACKED_ACTION_KEYS},
            "illegal": [],
        }
        for p in participants
    }
    for g in range(N):
        seed = base_seed + g
        offset = g % len(participants)
        lineup = participants[offset:] + participants[:offset]
        lineup = lineup[:NUM_PLAYERS]
        winner, st, _ = _run_game_with_factories(seed, lineup, log_enabled=False, vol_mode=vol_mode)
        records[st["players"][winner]["bot"]]["wins"] += 1
        for p in st["players"]:
            rec = records[p["bot"]]
            rec["games"] += 1
            rec["nw"].append(float(p["net_worth"]))
            rec["illegal"].append(float(p.get("illegal_blocked", 0)))
            dbg = p.get("debug", {})
            for k in TRACKED_ACTION_KEYS:
                rec["actions"][k] += int(dbg.get(k, 0))

    print("Bot                   | Win%   | AvgNW   | StdNW  | AvgIllegal")
    print("-" * 74)
    for cls in participants:
        rec = records[cls.name]
        win_rate = rec["wins"] / float(max(1, N))
        avg_actions = _avg_actions_for_count_map(rec["actions"], int(rec["games"]))
        print(
            f"{cls.name:<21s} | {100.0*win_rate:6.2f} | {_mean(rec['nw']):7.1f} | {_std(rec['nw']):6.1f} | {_mean(rec['illegal']):.4f}"
        )
        print(f"      actions/game: {_format_action_usage(avg_actions)}")


def run_tournament(N: int, base_seed: int, vol_mode: str = DEFAULT_VOL_MODE) -> None:
    participants = NEW_TOURNAMENT_PARTICIPANTS
    print("\n=== TOURNAMENT ===")
    print(f"participants={[p.name for p in participants]} N={N} seed={base_seed} vol_mode={vol_mode}")
    tables = list(itertools.combinations(participants, NUM_PLAYERS))
    if not tables:
        tables = [(CapitalMarketsMaster, CapitalMarketsMasterCompetitor, CapitalMarketsMaster, CapitalMarketsMasterCompetitor)]

    base_games = N // len(tables)
    extra_games = N % len(tables)
    if base_games == 0:
        base_games = 1
        extra_games = 0

    records = {
        p.name: {
            "wins": 0,
            "games": 0,
            "nw": [],
            "actions": {k: 0 for k in TRACKED_ACTION_KEYS},
            "illegal": [],
        }
        for p in participants
    }
    total_games = 0
    table_idx = 0
    for table in tables:
        games_this = base_games + (1 if table_idx < extra_games else 0)
        for g in range(games_this):
            seed = base_seed + total_games
            order = list(table)
            rot = g % NUM_PLAYERS
            lineup = order[rot:] + order[:rot]
            winner, st, _ = _run_game_with_factories(seed, lineup, log_enabled=False, vol_mode=vol_mode)
            records[st["players"][winner]["bot"]]["wins"] += 1
            for p in st["players"]:
                rec = records[p["bot"]]
                rec["games"] += 1
                rec["nw"].append(float(p["net_worth"]))
                rec["illegal"].append(float(p.get("illegal_blocked", 0)))
                dbg = p.get("debug", {})
                for k in TRACKED_ACTION_KEYS:
                    rec["actions"][k] += int(dbg.get(k, 0))
            total_games += 1
        table_idx += 1

    print("Bot                   | Win%   | AvgNW   | StdNW  | AvgIllegal")
    print("-" * 74)
    for cls in participants:
        rec = records[cls.name]
        win_rate = rec["wins"] / float(max(1, total_games))
        avg_actions = _avg_actions_for_count_map(rec["actions"], int(rec["games"]))
        print(
            f"{cls.name:<21s} | {100.0*win_rate:6.2f} | {_mean(rec['nw']):7.1f} | {_std(rec['nw']):6.1f} | {_mean(rec['illegal']):.4f}"
        )
        print(f"      actions/game: {_format_action_usage(avg_actions)}")


def run_counter_h2h(N: int, base_seed: int, vol_mode: str = DEFAULT_VOL_MODE) -> None:
    """
    Competitor in seat0 vs 3x CapitalMarketsMaster.
    """
    candidates = [CapitalMarketsMasterCompetitor, CapitalMarketsLookaheadBot]
    baseline = CapitalMarketsMaster

    print("\n=== COUNTER H2H ===")
    for cand in candidates:
        wins = 0
        nw_vals: list[float] = []
        action_totals = {k: 0 for k in TRACKED_ACTION_KEYS}
        for g in range(N):
            seed = base_seed + g
            factories = [cand, baseline, baseline, baseline]
            winner, st, _ = _run_game_with_factories(seed, factories, log_enabled=False, vol_mode=vol_mode)
            if st["players"][winner]["bot"] == cand.name:
                wins += 1
            nw_vals.append(float(st["players"][0]["net_worth"]))
            dbg = st["players"][0].get("debug", {})
            for k in TRACKED_ACTION_KEYS:
                action_totals[k] += int(dbg.get(k, 0))
        avg_actions = _avg_actions_for_count_map(action_totals, N)
        print(
            f"{cand.name:<21s} vs 3x {baseline.name:<21s} | Win%={100.0 * wins / float(max(1,N)):6.2f} | "
            f"AvgNW={_mean(nw_vals):7.1f} | StdNW={_std(nw_vals):6.1f}"
        )
        print(f"      actions/game: {_format_action_usage(avg_actions)}")


# ============================================================================
# CLI
# ============================================================================


def resolve_bot_class(name: str) -> Type[BaseBot]:
    if name in BOT_REGISTRY:
        return BOT_REGISTRY[name]
    lower = {k.lower(): v for k, v in BOT_REGISTRY.items()}
    key = name.strip().lower()
    if key in lower:
        return lower[key]
    raise ValueError(f"Unknown bot '{name}'. Available: {', '.join(sorted(BOT_REGISTRY.keys()))}")


def _flatten_telemetry_rows(telemetry: list[dict]) -> list[dict]:
    rows: list[dict] = []
    for snap in telemetry:
        row = {k: v for k, v in snap.items() if k != "players"}
        players = snap.get("players", []) or []
        for p in players:
            pid = int(p.get("pid", -1))
            if pid < 0:
                continue
            pref = f"p{pid}_"
            row[f"{pref}cash"] = int(p.get("cash", 0))
            row[f"{pref}gold"] = int(p.get("gold", 0))
            row[f"{pref}completed_commerce_count"] = int(p.get("completed_commerce_count", 0))
            row[f"{pref}upgrades_owned_total"] = int(p.get("upgrades_owned_total", 0))
            row[f"{pref}debt_tokens"] = int(p.get("debt_tokens", 0))
            row[f"{pref}long_positions"] = int(p.get("long_positions", 0))
            row[f"{pref}short_positions"] = int(p.get("short_positions", 0))
            row[f"{pref}net_worth_estimate"] = int(p.get("net_worth_estimate", 0))
        rows.append(row)
    return rows


def _export_telemetry_files(telemetry: list[dict], csv_path: str = "", json_path: str = "") -> None:
    if not csv_path and not json_path:
        return
    if json_path:
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(telemetry, f, indent=2)
        print(f"telemetry_json_exported={json_path} snapshots={len(telemetry)}")
    if csv_path:
        rows = _flatten_telemetry_rows(telemetry)
        fieldnames: list[str] = []
        for r in rows:
            for k in r.keys():
                if k not in fieldnames:
                    fieldnames.append(k)
        with open(csv_path, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames)
            w.writeheader()
            for r in rows:
                w.writerow(r)
        print(f"telemetry_csv_exported={csv_path} rows={len(rows)}")


def _export_representative_telemetry(seed: int, factories: list[BotFactory], vol_mode: str, csv_path: str = "", json_path: str = "") -> None:
    if not csv_path and not json_path:
        return
    _winner, st, _logs = _run_game_with_factories(seed, factories, log_enabled=False, vol_mode=vol_mode)
    telemetry = st.get("telemetry_history", [])
    _export_telemetry_files(telemetry=telemetry, csv_path=csv_path, json_path=json_path)


def _factory_name(factory: BotFactory) -> str:
    if isinstance(factory, type) and issubclass(factory, BaseBot):
        return str(factory.name)
    nm = getattr(factory, "__name__", "")
    return str(nm) if nm else str(factory)


def _parse_market_die_value(value: object) -> float:
    if value is None:
        return 0.0
    txt = str(value).strip()
    if not txt:
        return 0.0
    parts = [p.strip() for p in txt.split(",") if p.strip()]
    vals: list[float] = []
    for p in parts:
        try:
            vals.append(float(p))
        except ValueError:
            continue
    if not vals:
        return 0.0
    return sum(vals) / float(len(vals))


def collect_aggregate_telemetry(
    factories: list[BotFactory],
    requested_games: int,
    base_seed: int,
    vol_mode: str = DEFAULT_VOL_MODE,
) -> dict:
    if requested_games <= 0:
        raise ValueError("requested_games must be positive")
    if len(factories) != NUM_PLAYERS:
        raise ValueError(f"Expected {NUM_PLAYERS} factories, got {len(factories)}")
    if vol_mode not in ("per_round", "per_turn"):
        raise ValueError("vol_mode must be 'per_round' or 'per_turn'")

    round_sums: dict[int, dict[str, float]] = {}
    round_samples: dict[int, int] = {}
    agg_counters: dict[str, int] = {}

    final_spot_sum = 0.0
    final_exchange_pool_sum = 0.0
    final_external_pool_sum = 0.0
    final_total_player_gold_sum = 0.0
    final_total_player_cash_sum = 0.0
    final_avg_player_nw_sum = 0.0
    longs_peak_sum = 0.0
    shorts_peak_sum = 0.0
    debt_peak_sum = 0.0

    games_exchange_pool_hit_zero = 0
    games_spot_500_plus = 0
    games_spot_1000 = 0
    seat_wins = [0 for _ in range(NUM_PLAYERS)]

    for g in range(requested_games):
        seed = int(base_seed) + g
        rot = g % NUM_PLAYERS
        lineup = factories[rot:] + factories[:rot]
        winner, final_state, _logs = _run_game_with_factories(seed, lineup, log_enabled=False, vol_mode=vol_mode)
        if 0 <= int(winner) < NUM_PLAYERS:
            seat_wins[int(winner)] += 1
        telemetry = list(final_state.get("telemetry_history", []) or [])
        if not telemetry:
            continue

        counters = dict(final_state.get("counters", {}) or {})
        for k, v in counters.items():
            agg_counters[k] = agg_counters.get(k, 0) + int(v)

        if any(int(s.get("exchange_pool_gold", 0)) <= 0 for s in telemetry):
            games_exchange_pool_hit_zero += 1
        if any(int(s.get("spot_price", 0)) >= 500 for s in telemetry):
            games_spot_500_plus += 1
        if any(int(s.get("spot_price", 0)) >= 1000 for s in telemetry):
            games_spot_1000 += 1

        longs_peak_sum += float(max(int(s.get("total_open_longs", 0)) for s in telemetry))
        shorts_peak_sum += float(max(int(s.get("total_open_shorts", 0)) for s in telemetry))
        debt_peak_sum += float(max(int(s.get("total_debt_tokens", 0)) for s in telemetry))

        end_round_snaps: dict[int, dict] = {}
        for s in telemetry:
            if str(s.get("trigger", "")) == "end_of_round":
                r = int(s.get("round_number", 0))
                if r > 0:
                    end_round_snaps[r] = s

        prev = {
            "exchange_buys": 0,
            "exchange_sells": 0,
            "commerce_fulfilled": 0,
            "futures_open_long": 0,
            "futures_open_short": 0,
            "futures_close_long": 0,
            "futures_close_short": 0,
            "bank_borrow_cash": 0,
            "bank_borrow_gold": 0,
            "bank_repay": 0,
            "raise_capital": 0,
            "auto_removed": 0,
            "auto_added": 0,
            "settlement_events": 0,
            "interest_due_events": 0,
            "exchange_pool_hit_zero": 0,
            "external_pool_hit_zero": 0,
            "cash_settlement_no_gold": 0,
        }

        for r in range(1, ROUND_TOTAL + 1):
            snap = end_round_snaps.get(r)
            if not snap:
                continue
            players = list(snap.get("players", []) or [])
            pc = len(players)
            avg_player_cash = 0.0
            avg_player_gold = 0.0
            avg_player_nw = 0.0
            avg_player_debt = 0.0
            avg_player_longs = 0.0
            avg_player_shorts = 0.0
            avg_upgrades_total = 0.0
            avg_merchant = 0.0
            avg_financier = 0.0
            if pc > 0:
                avg_player_cash = sum(float(p.get("cash", 0.0)) for p in players) / float(pc)
                avg_player_gold = sum(float(p.get("gold", 0.0)) for p in players) / float(pc)
                avg_player_nw = sum(float(p.get("net_worth_estimate", 0.0)) for p in players) / float(pc)
                avg_player_debt = sum(float(p.get("debt_tokens", 0.0)) for p in players) / float(pc)
                avg_player_longs = sum(float(p.get("long_positions", 0.0)) for p in players) / float(pc)
                avg_player_shorts = sum(float(p.get("short_positions", 0.0)) for p in players) / float(pc)
                avg_upgrades_total = sum(float(p.get("upgrades_owned_total", 0.0)) for p in players) / float(pc)
                avg_merchant = (
                    sum(float((p.get("upgrades_owned", {}) or {}).get(UPGRADE_MERCHANT, 0.0)) for p in players)
                    / float(pc)
                )
                avg_financier = (
                    sum(float((p.get("upgrades_owned", {}) or {}).get(UPGRADE_FINANCIER, 0.0)) for p in players)
                    / float(pc)
                )

            cur = {
                "exchange_buys": int(snap.get("counter_exchange_buys", prev["exchange_buys"])),
                "exchange_sells": int(snap.get("counter_exchange_sells", prev["exchange_sells"])),
                "commerce_fulfilled": int(snap.get("counter_commerce_fulfilled", prev["commerce_fulfilled"])),
                "futures_open_long": int(snap.get("counter_futures_open_long", prev["futures_open_long"])),
                "futures_open_short": int(snap.get("counter_futures_open_short", prev["futures_open_short"])),
                "futures_close_long": int(snap.get("counter_futures_close_long", prev["futures_close_long"])),
                "futures_close_short": int(snap.get("counter_futures_close_short", prev["futures_close_short"])),
                "bank_borrow_cash": int(snap.get("counter_bank_borrow_cash", prev["bank_borrow_cash"])),
                "bank_borrow_gold": int(snap.get("counter_bank_borrow_gold", prev["bank_borrow_gold"])),
                "bank_repay": int(snap.get("counter_bank_repay", prev["bank_repay"])),
                "raise_capital": int(snap.get("counter_raise_capital", prev["raise_capital"])),
                "auto_removed": int(
                    snap.get("counter_commerce_market_removed_gold_from_exchange", prev["auto_removed"])
                ),
                "auto_added": int(snap.get("counter_commerce_market_added_gold_to_exchange", prev["auto_added"])),
                "settlement_events": int(snap.get("counter_settlement_events", prev["settlement_events"])),
                "interest_due_events": int(snap.get("counter_interest_due_events", prev["interest_due_events"])),
                "exchange_pool_hit_zero": int(
                    snap.get("counter_exchange_pool_hit_zero", prev["exchange_pool_hit_zero"])
                ),
                "external_pool_hit_zero": int(
                    snap.get("counter_external_pool_hit_zero", prev["external_pool_hit_zero"])
                ),
                "cash_settlement_no_gold": int(
                    snap.get("counter_cash_settlement_due_to_no_gold", prev["cash_settlement_no_gold"])
                ),
            }
            delta = {k: max(0, int(cur[k] - prev[k])) for k in cur.keys()}
            prev = cur

            if r not in round_sums:
                round_sums[r] = {}
            ssum = round_sums[r]

            def add(name: str, value: float) -> None:
                ssum[name] = float(ssum.get(name, 0.0)) + float(value)

            add("spot_price", float(snap.get("spot_price", 0.0)))
            add("spot_index", float(snap.get("spot_index", 0.0)))
            add("exchange_pool_gold", float(snap.get("exchange_pool_gold", 0.0)))
            add("external_pool_gold", float(snap.get("external_pool_gold", 0.0)))
            add("total_player_gold", float(snap.get("total_player_gold", 0.0)))
            add("total_player_cash", float(snap.get("total_player_cash", 0.0)))
            add("commerce_pile_size", float(snap.get("commerce_pile_size", 0.0)))
            add("commerce_deck_remaining", float(snap.get("commerce_deck_remaining", 0.0)))
            add("total_open_longs", float(snap.get("total_open_longs", 0.0)))
            add("total_open_shorts", float(snap.get("total_open_shorts", 0.0)))
            add("total_debt_tokens", float(snap.get("total_debt_tokens", 0.0)))
            add("futures_deck_remaining", float(snap.get("futures_deck_remaining", 0.0) or 0.0))
            add("market_die_result_this_round", _parse_market_die_value(snap.get("market_die_result_this_round")))

            add("exchange_buys_this_round", float(delta["exchange_buys"]))
            add("exchange_sells_this_round", float(delta["exchange_sells"]))
            add("commerce_fulfilled_this_round", float(delta["commerce_fulfilled"]))
            add("auto_commerce_market_gold_removed_this_round", float(delta["auto_removed"]))
            add("auto_commerce_market_gold_added_this_round", float(delta["auto_added"]))
            add("futures_long_opened_this_round", float(delta["futures_open_long"]))
            add("futures_short_opened_this_round", float(delta["futures_open_short"]))
            add("futures_long_closed_this_round", float(delta["futures_close_long"]))
            add("futures_short_closed_this_round", float(delta["futures_close_short"]))
            add("bank_borrow_cash_this_round", float(delta["bank_borrow_cash"]))
            add("bank_borrow_gold_this_round", float(delta["bank_borrow_gold"]))
            add("bank_repay_this_round", float(delta["bank_repay"]))
            add("raise_capital_actions_this_round", float(delta["raise_capital"]))
            add("settlement_events_triggered", float(delta["settlement_events"]))
            add("interest_due_events_triggered", float(delta["interest_due_events"]))
            add("times_exchange_pool_hit_zero", float(delta["exchange_pool_hit_zero"]))
            add("times_external_pool_hit_zero", float(delta["external_pool_hit_zero"]))
            add("times_cash_settlement_due_to_no_gold", float(delta["cash_settlement_no_gold"]))

            add("player_cash", avg_player_cash)
            add("player_gold", avg_player_gold)
            add("player_net_worth", avg_player_nw)
            add("player_debt_tokens", avg_player_debt)
            add("player_open_longs", avg_player_longs)
            add("player_open_shorts", avg_player_shorts)
            add("upgrades_owned_total", avg_upgrades_total)
            add("merchant_owned", avg_merchant)
            add("financier_owned", avg_financier)

            for seat in range(NUM_PLAYERS):
                seat_nw = 0.0
                for p in players:
                    if int(p.get("pid", -1)) == seat:
                        seat_nw = float(p.get("net_worth_estimate", 0.0))
                        break
                add(f"net_worth_p{seat}", seat_nw)

            round_samples[r] = int(round_samples.get(r, 0)) + 1

        final_snap = end_round_snaps.get(ROUND_TOTAL, telemetry[-1])
        final_spot_sum += float(final_snap.get("spot_price", 0.0))
        final_exchange_pool_sum += float(final_snap.get("exchange_pool_gold", 0.0))
        final_external_pool_sum += float(final_snap.get("external_pool_gold", 0.0))
        final_total_player_gold_sum += float(final_snap.get("total_player_gold", 0.0))
        final_total_player_cash_sum += float(final_snap.get("total_player_cash", 0.0))
        fplayers = list(final_snap.get("players", []) or [])
        if fplayers:
            final_avg_player_nw_sum += sum(float(p.get("net_worth_estimate", 0.0)) for p in fplayers) / float(len(fplayers))

    by_round: list[dict] = []
    for r in range(1, ROUND_TOTAL + 1):
        n = int(round_samples.get(r, 0))
        if n <= 0:
            continue
        ssum = round_sums.get(r, {})
        row = {
            "round_number": r,
            "games_sampled": n,
            "avg_spot_price": float(ssum.get("spot_price", 0.0)) / float(n),
            "avg_spot_index": float(ssum.get("spot_index", 0.0)) / float(n),
            "avg_exchange_pool_gold": float(ssum.get("exchange_pool_gold", 0.0)) / float(n),
            "avg_external_pool_gold": float(ssum.get("external_pool_gold", 0.0)) / float(n),
            "avg_total_player_gold": float(ssum.get("total_player_gold", 0.0)) / float(n),
            "avg_total_player_cash": float(ssum.get("total_player_cash", 0.0)) / float(n),
            "avg_commerce_pile_size": float(ssum.get("commerce_pile_size", 0.0)) / float(n),
            "avg_commerce_deck_remaining": float(ssum.get("commerce_deck_remaining", 0.0)) / float(n),
            "avg_total_open_longs": float(ssum.get("total_open_longs", 0.0)) / float(n),
            "avg_total_open_shorts": float(ssum.get("total_open_shorts", 0.0)) / float(n),
            "avg_total_debt_tokens": float(ssum.get("total_debt_tokens", 0.0)) / float(n),
            "avg_futures_deck_remaining": float(ssum.get("futures_deck_remaining", 0.0)) / float(n),
            "avg_market_die_result_this_round": float(ssum.get("market_die_result_this_round", 0.0)) / float(n),
            "avg_exchange_buys_this_round": float(ssum.get("exchange_buys_this_round", 0.0)) / float(n),
            "avg_exchange_sells_this_round": float(ssum.get("exchange_sells_this_round", 0.0)) / float(n),
            "avg_commerce_fulfilled_this_round": float(ssum.get("commerce_fulfilled_this_round", 0.0)) / float(n),
            "avg_auto_commerce_market_gold_removed_this_round": float(
                ssum.get("auto_commerce_market_gold_removed_this_round", 0.0)
            )
            / float(n),
            "avg_auto_commerce_market_gold_added_this_round": float(
                ssum.get("auto_commerce_market_gold_added_this_round", 0.0)
            )
            / float(n),
            "avg_futures_long_opened_this_round": float(ssum.get("futures_long_opened_this_round", 0.0))
            / float(n),
            "avg_futures_short_opened_this_round": float(ssum.get("futures_short_opened_this_round", 0.0))
            / float(n),
            "avg_futures_long_closed_this_round": float(ssum.get("futures_long_closed_this_round", 0.0))
            / float(n),
            "avg_futures_short_closed_this_round": float(ssum.get("futures_short_closed_this_round", 0.0))
            / float(n),
            "avg_bank_borrow_cash_this_round": float(ssum.get("bank_borrow_cash_this_round", 0.0)) / float(n),
            "avg_bank_borrow_gold_this_round": float(ssum.get("bank_borrow_gold_this_round", 0.0)) / float(n),
            "avg_bank_repay_this_round": float(ssum.get("bank_repay_this_round", 0.0)) / float(n),
            "avg_raise_capital_actions_this_round": float(ssum.get("raise_capital_actions_this_round", 0.0))
            / float(n),
            "avg_settlement_events_triggered": float(ssum.get("settlement_events_triggered", 0.0)) / float(n),
            "avg_interest_due_events_triggered": float(ssum.get("interest_due_events_triggered", 0.0)) / float(n),
            "avg_times_exchange_pool_hit_zero": float(ssum.get("times_exchange_pool_hit_zero", 0.0)) / float(n),
            "avg_times_external_pool_hit_zero": float(ssum.get("times_external_pool_hit_zero", 0.0)) / float(n),
            "avg_times_cash_settlement_due_to_no_gold": float(
                ssum.get("times_cash_settlement_due_to_no_gold", 0.0)
            )
            / float(n),
            "avg_player_cash": float(ssum.get("player_cash", 0.0)) / float(n),
            "avg_player_gold": float(ssum.get("player_gold", 0.0)) / float(n),
            "avg_player_net_worth": float(ssum.get("player_net_worth", 0.0)) / float(n),
            "avg_player_debt_tokens": float(ssum.get("player_debt_tokens", 0.0)) / float(n),
            "avg_player_open_longs": float(ssum.get("player_open_longs", 0.0)) / float(n),
            "avg_player_open_shorts": float(ssum.get("player_open_shorts", 0.0)) / float(n),
            "avg_upgrades_owned_total": float(ssum.get("upgrades_owned_total", 0.0)) / float(n),
            "avg_merchant_owned": float(ssum.get("merchant_owned", 0.0)) / float(n),
            "avg_financier_owned": float(ssum.get("financier_owned", 0.0)) / float(n),
        }
        for seat in range(NUM_PLAYERS):
            row[f"avg_net_worth_p{seat}"] = float(ssum.get(f"net_worth_p{seat}", 0.0)) / float(n)
        by_round.append(row)

    den = float(max(1, requested_games))
    summary = {
        "n_games": int(requested_games),
        "avg_final_spot_price": final_spot_sum / den,
        "avg_final_exchange_pool_gold": final_exchange_pool_sum / den,
        "avg_final_external_pool_gold": final_external_pool_sum / den,
        "avg_final_total_player_gold": final_total_player_gold_sum / den,
        "avg_final_total_player_cash": final_total_player_cash_sum / den,
        "avg_final_net_worth": final_avg_player_nw_sum / den,
        "pct_games_exchange_pool_hit_zero": 100.0 * float(games_exchange_pool_hit_zero) / den,
        "pct_games_spot_reached_500_plus": 100.0 * float(games_spot_500_plus) / den,
        "pct_games_spot_reached_1000": 100.0 * float(games_spot_1000) / den,
        "avg_total_open_longs_peak": longs_peak_sum / den,
        "avg_total_open_shorts_peak": shorts_peak_sum / den,
        "avg_total_debt_peak": debt_peak_sum / den,
    }
    for seat in range(NUM_PLAYERS):
        summary[f"avg_win_pct_p{seat}"] = 100.0 * float(seat_wins[seat]) / den
    return {
        "n_games": int(requested_games),
        "base_seed": int(base_seed),
        "vol_mode": str(vol_mode),
        "lineup": [_factory_name(f) for f in factories],
        "by_round": by_round,
        "summary": summary,
        "aggregate_counters": agg_counters,
        "seat_wins": list(seat_wins),
        "seat_win_rates": [float(seat_wins[i]) / den for i in range(NUM_PLAYERS)],
        "seat_win_pcts": [100.0 * float(seat_wins[i]) / den for i in range(NUM_PLAYERS)],
    }


def _export_aggregate_telemetry_files(aggregate: dict, csv_path: str = "", json_path: str = "") -> None:
    if not csv_path and not json_path:
        return
    by_round = list(aggregate.get("by_round", []) or [])
    if json_path:
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(aggregate, f, indent=2)
        print(f"aggregate_telemetry_json_exported={json_path} rounds={len(by_round)}")
    if csv_path:
        if by_round:
            fieldnames: list[str] = []
            for row in by_round:
                for k in row.keys():
                    if k not in fieldnames:
                        fieldnames.append(k)
            with open(csv_path, "w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=fieldnames)
                w.writeheader()
                for row in by_round:
                    w.writerow(row)
            print(f"aggregate_telemetry_csv_exported={csv_path} rows={len(by_round)}")
        else:
            with open(csv_path, "w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(["round_number"])
            print(f"aggregate_telemetry_csv_exported={csv_path} rows=0")


def print_aggregate_telemetry_summary(aggregate: dict) -> None:
    summary = dict(aggregate.get("summary", {}) or {})
    print("\n=== CAPITAL MARKETS AGGREGATE TELEMETRY ===")
    print(
        f"N={aggregate.get('n_games', 0)} base_seed={aggregate.get('base_seed', 0)} "
        f"vol_mode={aggregate.get('vol_mode', DEFAULT_VOL_MODE)} lineup={aggregate.get('lineup', [])}"
    )
    print(
        "Final averages: "
        f"spot={summary.get('avg_final_spot_price', 0.0):.2f} "
        f"exchange_pool={summary.get('avg_final_exchange_pool_gold', 0.0):.2f} "
        f"external_pool={summary.get('avg_final_external_pool_gold', 0.0):.2f} "
        f"player_gold={summary.get('avg_final_total_player_gold', 0.0):.2f} "
        f"player_cash={summary.get('avg_final_total_player_cash', 0.0):.2f} "
        f"avg_nw={summary.get('avg_final_net_worth', 0.0):.2f}"
    )
    print(
        "Stress flags: "
        f"exchange_pool_zero={summary.get('pct_games_exchange_pool_hit_zero', 0.0):.2f}% "
        f"spot>=500={summary.get('pct_games_spot_reached_500_plus', 0.0):.2f}% "
        f"spot=1000={summary.get('pct_games_spot_reached_1000', 0.0):.2f}%"
    )
    print(
        "Peaks: "
        f"open_longs={summary.get('avg_total_open_longs_peak', 0.0):.2f} "
        f"open_shorts={summary.get('avg_total_open_shorts_peak', 0.0):.2f} "
        f"debt={summary.get('avg_total_debt_peak', 0.0):.2f}"
    )


def print_sample_game(seed: int, vol_mode: str) -> None:
    bots = [cls() for cls in DEFAULT_BOT_LINEUP]
    winner, st, logs = simulate_game(seed=seed, bots=bots, vol_mode=vol_mode)
    print("\n=== SAMPLE GAME LOG ===")
    print(f"seed={seed} vol_mode={vol_mode} winner=P{winner} ({st['players'][winner]['bot']})")
    for line in logs[:260]:
        print(line)
    if len(logs) > 260:
        print(f"... ({len(logs) - 260} lines truncated)")


def run_explain_bot(bot_cls: Type[BaseBot], seed: int, vol_mode: str, max_rounds: int = 8) -> None:
    """
    Run until first explainable decision for seat-0 bot and print candidate scoring.
    """
    fillers: list[Type[BaseBot]] = [CapitalMarketsMasterV2, CapitalMarketsMaster, CapitalMarketsMasterCompetitor]
    lineup: list[BaseBot] = [bot_cls(), fillers[0](), fillers[1](), fillers[2]()]
    sim = Simulator(rng=random.Random(seed), bots=lineup, log_enabled=False, vol_mode=vol_mode)
    setattr(sim, "_collect_bot_explain", {"pid": 0, "captured": False, "rows": []})

    limit = max(1, min(ROUND_TOTAL, int(max_rounds)))
    while sim.s.round_index < limit:
        sim.resolve_round_events()
        sim.maybe_roll_market_die_round()
        first = sim.s.round_index % NUM_PLAYERS
        stop = False
        for off in range(NUM_PLAYERS):
            pid = (first + off) % NUM_PLAYERS
            sim.maybe_roll_market_die_turn(pid)
            sim.run_turn(pid)
            cap = getattr(sim, "_collect_bot_explain", {})
            if bool(cap.get("captured", False)):
                stop = True
                break
        if stop:
            break
        sim.resolve_end_of_round()
        sim.round_spot_history.append(sim.spot_price())
        sim.s.round_index += 1

    cap = getattr(sim, "_collect_bot_explain", {})
    print("\n=== EXPLAIN BOT TURN ===")
    print(f"bot={bot_cls.name} seed={seed} vol_mode={vol_mode}")
    if not bool(cap.get("captured", False)):
        print("No turn decision captured in search window.")
        return

    ctx = dict(cap.get("context", {}) or {})
    print(
        f"context: round={ctx.get('round')} phase={ctx.get('phase')} spot={ctx.get('spot')} futures_px={ctx.get('futures_price')} "
        f"exchange_pool={ctx.get('exchange_pool')} external_pool={ctx.get('external_pool')} "
        f"cash={ctx.get('player_cash')} gold={ctx.get('player_gold')} long={ctx.get('player_long')} short={ctx.get('player_short')}"
    )
    print(f"chosen: {cap.get('chosen', '(none)')}")
    print(f"why: {cap.get('explanation', '(no explanation)')}")
    print("candidates:")
    print("  action                           immediate  lookahead  followup  total")
    rows = list(cap.get("rows", []) or [])
    for r in rows[: max(5, LOOKAHEAD_TOP_K)]:
        print(
            f"  {str(r.get('action','')):<31s} "
            f"{float(r.get('immediate', 0.0)):9.2f} "
            f"{float(r.get('lookahead_state', 0.0)):9.2f} "
            f"{float(r.get('followup', 0.0)):8.2f} "
            f"{float(r.get('total', 0.0)):9.2f}"
        )
        reason = str(r.get("reason", "")).strip()
        if reason:
            print(f"    reason: {reason}")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="AU: Capital Markets simulator")
    p.add_argument(
        "--mode",
        choices=["default", "mirror", "mixed-pool", "tournament", "counter-h2h", "aggregate-telemetry", "explain-bot"],
        default="default",
    )
    p.add_argument("--N", "--n", dest="n", type=int, default=DEFAULT_SIM_N)
    p.add_argument("--seed", type=int, default=DEFAULT_BASE_SEED)
    p.add_argument("--sample-seed", type=int, default=DEFAULT_SAMPLE_SEED)
    p.add_argument("--bot", type=str, default=CapitalMarketsMaster.name)
    p.add_argument(
        "--lineup",
        type=str,
        default="",
        help="Comma-separated 4-bot lineup for aggregate-telemetry mode",
    )
    p.add_argument("--vol-mode", choices=["per_round", "per_turn"], default=DEFAULT_VOL_MODE)
    p.add_argument("--no-sample", action="store_true", help="default mode: skip sample log")
    p.add_argument(
        "--export-telemetry-csv",
        type=str,
        default="",
        help="Optional path to export representative game telemetry as CSV",
    )
    p.add_argument(
        "--export-telemetry-json",
        type=str,
        default="",
        help="Optional path to export representative game telemetry as JSON",
    )
    p.add_argument(
        "--export-aggregate-csv",
        type=str,
        default="",
        help="Optional path to export aggregate telemetry as CSV",
    )
    p.add_argument(
        "--export-aggregate-json",
        type=str,
        default="",
        help="Optional path to export aggregate telemetry as JSON",
    )
    p.add_argument("--max-rounds", type=int, default=8, help="explain-bot: round limit for capture window")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    export_csv = str(args.export_telemetry_csv or "").strip()
    export_json = str(args.export_telemetry_json or "").strip()
    agg_export_csv = str(args.export_aggregate_csv or "").strip()
    agg_export_json = str(args.export_aggregate_json or "").strip()

    if args.mode == "explain-bot":
        bot_cls = resolve_bot_class(args.bot)
        run_explain_bot(bot_cls=bot_cls, seed=args.seed, vol_mode=args.vol_mode, max_rounds=args.max_rounds)
        return

    if args.mode == "mirror":
        bot_cls = resolve_bot_class(args.bot)
        simulate_mirror(bot_cls=bot_cls, N=args.n, base_seed=args.seed, vol_mode=args.vol_mode)
        _export_representative_telemetry(
            seed=args.seed,
            factories=[bot_cls for _ in range(NUM_PLAYERS)],
            vol_mode=args.vol_mode,
            csv_path=export_csv,
            json_path=export_json,
        )
        return

    if args.mode == "mixed-pool":
        run_mixed_pool(N=args.n, base_seed=args.seed, vol_mode=args.vol_mode)
        _export_representative_telemetry(
            seed=args.seed,
            factories=[CapitalMarketsMaster, CapitalMarketsMasterCompetitor, CapitalMarketsMaster, CapitalMarketsMasterCompetitor],
            vol_mode=args.vol_mode,
            csv_path=export_csv,
            json_path=export_json,
        )
        return

    if args.mode == "tournament":
        run_tournament(N=args.n, base_seed=args.seed, vol_mode=args.vol_mode)
        _export_representative_telemetry(
            seed=args.seed,
            factories=[CapitalMarketsMaster, CapitalMarketsMasterCompetitor, CapitalMarketsMaster, CapitalMarketsMasterCompetitor],
            vol_mode=args.vol_mode,
            csv_path=export_csv,
            json_path=export_json,
        )
        return

    if args.mode == "counter-h2h":
        run_counter_h2h(N=args.n, base_seed=args.seed, vol_mode=args.vol_mode)
        _export_representative_telemetry(
            seed=args.seed,
            factories=[CapitalMarketsMasterCompetitor, CapitalMarketsMaster, CapitalMarketsMaster, CapitalMarketsMaster],
            vol_mode=args.vol_mode,
            csv_path=export_csv,
            json_path=export_json,
        )
        return

    if args.mode == "aggregate-telemetry":
        if str(args.lineup or "").strip():
            names = [x.strip() for x in str(args.lineup).split(",") if x.strip()]
            if len(names) != NUM_PLAYERS:
                raise ValueError(f"--lineup must include exactly {NUM_PLAYERS} bot names")
            factories: list[BotFactory] = [resolve_bot_class(name) for name in names]
        else:
            factories = [cls for cls in DEFAULT_BOT_LINEUP]
        aggregate = collect_aggregate_telemetry(
            factories=factories,
            requested_games=args.n,
            base_seed=args.seed,
            vol_mode=args.vol_mode,
        )
        print_aggregate_telemetry_summary(aggregate)
        _export_aggregate_telemetry_files(aggregate, csv_path=agg_export_csv, json_path=agg_export_json)
        return

    # default
    if not args.no_sample:
        print_sample_game(seed=args.sample_seed, vol_mode=args.vol_mode)
    simulate_many(N=args.n, base_seed=args.seed, lineup=DEFAULT_BOT_LINEUP, vol_mode=args.vol_mode)
    _export_representative_telemetry(
        seed=args.sample_seed if not args.no_sample else args.seed,
        factories=[cls for cls in DEFAULT_BOT_LINEUP],
        vol_mode=args.vol_mode,
        csv_path=export_csv,
        json_path=export_json,
    )


if __name__ == "__main__":
    main()
