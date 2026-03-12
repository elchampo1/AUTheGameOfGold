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
import itertools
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

START_CASH = 300
START_GOLD_HAND = 0

# Legacy (current/default) track kept for quick rollback.
TRACK_LEVELS_LEGACY = [50, 100, 100, 100, 150, 200, 250, 300, 350, 400, 500, 600, 750, 1000]
# Temporary test track requested.
TRACK_LEVELS_TEMP = [50, 100, 150, 200, 250, 300, 350, 400, 450, 500, 600, 700, 800, 1000]
USE_TEMP_PRICE_TRACK = True
TRACK_LEVELS = TRACK_LEVELS_TEMP if USE_TEMP_PRICE_TRACK else TRACK_LEVELS_LEGACY
INITIAL_SPOT_INDEX = 1

MARKET_DIE_STEPS = (+2, +1, +1, -1, -1, -2)
DEFAULT_VOL_MODE = "per_round"  # per_round | per_turn

GOLD_SUPPLY_TOTAL = 24
PUBLIC_GOLD_POOL_START = GOLD_SUPPLY_TOTAL
EXTERNAL_GOLD_POOL_START = 0

FUTURES_CARDS_TOTAL = 16
FUTURES_ACTION_LIMIT = 3

BANK_BORROW_CASH = 300
BANK_REPAY_CASH = 300
BANK_ACTION_TOKEN_LIMIT = 3
INTEREST_DUE_PER_TOKEN = 50

RAISE_CAPITAL_CASH = 100
COMMERCE_HOLD_ENDGAME_BONUS = 100
DEBT_ENDGAME_PENALTY = 300

UPGRADE_MERCHANT = "MERCHANT"
UPGRADE_FINANCIER = "FINANCIER"
UPGRADE_MAGNATE = "MAGNATE"
ALL_UPGRADES = (UPGRADE_MERCHANT, UPGRADE_FINANCIER, UPGRADE_MAGNATE)
UPGRADE_SUPPLY_PER_TYPE = 4
UPGRADE_COSTS = {
    UPGRADE_MERCHANT: 600,
    UPGRADE_FINANCIER: 600,
    UPGRADE_MAGNATE: 700,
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
    public_gold_pool: int
    external_gold_pool: int
    futures_cards_remaining: int
    round_index: int = 0
    current_event: str = ""
    logs: list[str] = field(default_factory=list)
    upgrade_supply: dict[str, int] = field(default_factory=dict)
    counters: dict[str, int] = field(default_factory=dict)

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
    24 cards total = 8 per phase.
    Uses cash/gold only; includes embedded SETTLEMENT_DAY and INTEREST_DUE system cards.
    """
    cid = 1
    cards: dict[str, list[CommerceEventCard]] = {"EARLY": [], "LATE": [], "BEAR": []}

    # EARLY (8)
    early_specs = [
        ("FEDERAL MINT: 2 Gold -> $800", (("gold", 2),), (("cash", 800),)),
        ("FEDERAL MINT: 2 Gold -> $800", (("gold", 2),), (("cash", 800),)),
        ("PRIVATE INVESTOR: 2 Gold -> $600", (("gold", 2),), (("cash", 600),)),
        ("PRIVATE INVESTOR: 2 Gold -> $600", (("gold", 2),), (("cash", 600),)),
        ("BULLION DEALER: 2 Gold -> $400", (("gold", 2),), (("cash", 400),)),
        ("BULLION DEALER: 2 Gold -> $400", (("gold", 2),), (("cash", 400),)),
    ]
    for name, ins, outs in early_specs:
        cards["EARLY"].append(_contract(name, "EARLY", ins, outs, cid))
        cid += 1
    cards["EARLY"].append(_system("SETTLEMENT DAY!", "EARLY", "SETTLEMENT_DAY", cid))
    cid += 1
    cards["EARLY"].append(_system("INTEREST DUE!", "EARLY", "INTEREST_DUE", cid))
    cid += 1

    # LATE (8)
    late_specs = [
        ("PRIVATE INVESTOR: 2 Gold -> $800", (("gold", 2),), (("cash", 800),)),
        ("PRIVATE INVESTOR: 2 Gold -> $800", (("gold", 2),), (("cash", 800),)),
        ("GOLDSMITH: 2 Gold -> $1000", (("gold", 2),), (("cash", 1000),)),
        ("GOLDSMITH: 2 Gold -> $1000", (("gold", 2),), (("cash", 1000),)),
        ("FEDERAL MINT: 3 Gold -> $1200", (("gold", 3),), (("cash", 1200),)),
        ("CENTRAL BANK: 3 Gold -> $1400", (("gold", 3),), (("cash", 1400),)),
    ]
    for name, ins, outs in late_specs:
        cards["LATE"].append(_contract(name, "LATE", ins, outs, cid))
        cid += 1
    cards["LATE"].append(_system("SETTLEMENT DAY!", "LATE", "SETTLEMENT_DAY", cid))
    cid += 1
    cards["LATE"].append(_system("INTEREST DUE!", "LATE", "INTEREST_DUE", cid))
    cid += 1

    # BEAR (8)
    bear_specs = [
        ("PRIVATE INVESTOR: 2 Gold -> $500", (("gold", 2),), (("cash", 500),)),
        ("FEDERAL RESERVE: 2 Gold -> $400", (("gold", 2),), (("cash", 400),)),
        ("FEDERAL RESERVE: 2 Gold -> $400", (("gold", 2),), (("cash", 400),)),
        ("BULLION DEALER: $300 -> 2 Gold", (("cash", 300),), (("gold", 2),)),
        ("BANKING HOUSE: $300 -> 2 Gold", (("cash", 300),), (("gold", 2),)),
        ("LIQUIDATION SALE: $200 -> 2 Gold", (("cash", 200),), (("gold", 2),)),
    ]
    for name, ins, outs in bear_specs:
        cards["BEAR"].append(_contract(name, "BEAR", ins, outs, cid))
        cid += 1
    cards["BEAR"].append(_system("SETTLEMENT DAY!", "BEAR", "SETTLEMENT_DAY", cid))
    cid += 1
    cards["BEAR"].append(_system("INTEREST DUE!", "BEAR", "INTEREST_DUE", cid))
    cid += 1

    assert cid - 1 == 24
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
        for u in (UPGRADE_MERCHANT, UPGRADE_FINANCIER, UPGRADE_MAGNATE):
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
        reserve = 250

        # Red repay with cash: net cash-neutral but removes endgame debt penalty.
        while p.red_debt_tokens > 0 and p.cash >= BANK_REPAY_CASH:
            try:
                sim.repay_debt_secondary(pid, "RED", "CASH", 1)
            except IllegalActionError:
                break

        # Yellow repay with gold: clears debt while preserving net gold.
        while p.yellow_debt_tokens > 0 and p.gold_hand >= 1:
            try:
                sim.repay_debt_secondary(pid, "YELLOW", "GOLD", 1)
            except IllegalActionError:
                break

        # Yellow repay with cash when sufficiently liquid.
        while p.yellow_debt_tokens > 0 and p.cash >= BANK_REPAY_CASH + reserve:
            try:
                sim.repay_debt_secondary(pid, "YELLOW", "CASH", 1)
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


class RandomLegalBot(BaseBot):
    name = "RandomLegal"

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        return sim.rng.choice(legal)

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
        return sim.rng.choice(legal)


class TrendFollowerBot(BaseBot):
    name = "TrendFollower"

    def _trend(self, sim: "Simulator") -> int:
        if len(sim.spot_history) < 3:
            return 0
        a, b, c = sim.spot_history[-3], sim.spot_history[-2], sim.spot_history[-1]
        return (c - b) + (b - a)

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        p = sim.s.players[pid]
        spot = sim.spot_price()
        trend = self._trend(sim)

        def pick(kind: str, mode: str = "", qty: Optional[int] = None) -> Optional[Action]:
            cand = [a for a in legal if a.kind == kind and (mode == "" or a.mode == mode)]
            if qty is not None:
                cand = [a for a in cand if a.qty == qty]
            return cand[0] if cand else None

        # Bull trend -> build exposure.
        if trend > 0:
            a = pick("FUTURES", "OPEN_LONG", FUTURES_ACTION_LIMIT) or pick("FUTURES", "OPEN_LONG", 1)
            if a:
                return a
            a = pick("EXCHANGE_BUY")
            if a and spot <= 500:
                return a

        # Bear trend -> reduce/short.
        if trend < 0:
            a = pick("FUTURES", "OPEN_SHORT", FUTURES_ACTION_LIMIT) or pick("FUTURES", "OPEN_SHORT", 1)
            if a and p.gold_hand >= p.futures_short:
                return a
            a = pick("EXCHANGE_SELL")
            if a:
                return a

        # Regime fallback.
        if phase_for_round(sim.s.round_index) == "BEAR":
            a = pick("EXCHANGE_SELL")
            if a:
                return a
            a = pick("COMMERCE")
            if a:
                return a

        a = pick("COMMERCE")
        if a:
            return a
        a = pick("EXCHANGE_BUY")
        if a and spot <= 250:
            return a
        a = pick("BANK")
        if a and p.cash < 200:
            return a
        return pick("RAISE_CAPITAL") or legal[0]


class BasisArbBot(BaseBot):
    name = "BasisArb"

    def _top_contract_implied(self, sim: "Simulator") -> tuple[Optional[float], Optional[float]]:
        if not sim.s.commerce_pile:
            return (None, None)
        c = sim.s.commerce_pile[0]
        cash_in = sum(q for k, q in c.inputs if k == "cash")
        cash_out = sum(q for k, q in c.outputs if k == "cash")
        gold_in = sum(q for k, q in c.inputs if k == "gold")
        gold_out = sum(q for k, q in c.outputs if k == "gold")
        implied_buy = (cash_in / gold_out) if gold_out > 0 else None
        implied_sell = (cash_out / gold_in) if gold_in > 0 else None
        return implied_buy, implied_sell

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        spot = sim.spot_price()
        p = sim.s.players[pid]
        implied_buy, implied_sell = self._top_contract_implied(sim)

        def first(kind: str, mode: str = "") -> Optional[Action]:
            for a in legal:
                if a.kind == kind and (not mode or a.mode == mode):
                    return a
            return None

        if implied_sell is not None and implied_sell > spot:
            a = first("COMMERCE")
            if a:
                return a
        if implied_buy is not None and implied_buy < spot:
            a = first("COMMERCE")
            if a:
                return a

        if sim.s.public_gold_pool <= 2:
            a = first("FUTURES", "OPEN_LONG")
            if a and p.cash >= spot:
                return a

        if spot >= 600:
            a = first("EXCHANGE_SELL")
            if a:
                return a
            a = first("FUTURES", "OPEN_SHORT")
            if a:
                return a

        if spot <= 250:
            a = first("EXCHANGE_BUY")
            if a:
                return a
            a = first("FUTURES", "OPEN_LONG")
            if a:
                return a

        a = first("COMMERCE")
        if a:
            return a
        a = first("BANK")
        if a and p.cash < 200:
            return a
        return first("RAISE_CAPITAL") or legal[0]


class RiskManagerBot(BaseBot):
    name = "RiskManager"

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        p = sim.s.players[pid]
        spot = sim.spot_price()
        phase = phase_for_round(sim.s.round_index)

        def first(kind: str, mode: str = "") -> Optional[Action]:
            for a in legal:
                if a.kind == kind and (not mode or a.mode == mode):
                    return a
            return None

        # De-risk ahead of likely settlement.
        rounds_to_settle = sim.rounds_until_next_system("SETTLEMENT_DAY")
        uncovered = max(0, p.futures_short - p.gold_hand)
        if uncovered > 0 and rounds_to_settle is not None and rounds_to_settle <= 2:
            a = first("FUTURES", "CLOSE_SHORT")
            if a:
                return a
            a = first("EXCHANGE_BUY")
            if a:
                return a

        # Bear/high spot -> convert gold to cash.
        if phase == "BEAR" or spot >= 600:
            a = first("EXCHANGE_SELL")
            if a:
                return a
            a = first("COMMERCE")
            if a:
                return a

        # Otherwise opportunistic but conservative.
        a = first("COMMERCE")
        if a:
            return a
        if p.cash < 250:
            a = first("RAISE_CAPITAL")
            if a:
                return a
        a = first("EXCHANGE_BUY")
        if a and spot <= 300:
            return a
        a = first("FUTURES", "OPEN_LONG")
        if a and p.cash >= 2 * spot:
            return a
        a = first("BANK")
        if a and p.cash < 150:
            return a
        return first("RAISE_CAPITAL") or legal[0]


class CapitalBalancedBot(BaseBot):
    name = "CapitalBalanced"

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        p = sim.s.players[pid]
        spot = sim.spot_price()

        def first(kind: str, mode: str = "") -> Optional[Action]:
            for a in legal:
                if a.kind == kind and (not mode or a.mode == mode):
                    return a
            return None

        if spot >= 500:
            a = first("EXCHANGE_SELL")
            if a:
                return a
            a = first("COMMERCE")
            if a:
                return a
        if spot <= 250:
            a = first("EXCHANGE_BUY")
            if a:
                return a
            a = first("FUTURES", "OPEN_LONG")
            if a:
                return a
        a = first("COMMERCE")
        if a:
            return a
        a = first("FUTURES", "OPEN_SHORT")
        if a and p.gold_hand >= p.futures_short:
            return a
        if p.cash < 200:
            a = first("RAISE_CAPITAL")
            if a:
                return a
        return legal[0]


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
        elif upgrade == UPGRADE_MAGNATE:
            value = rounds_left * 12.0
            value += 80.0 * int(self._trend(sim) != 0)
            value += 40.0 * (p.upgrades.get(UPGRADE_MERCHANT, 0) + p.upgrades.get(UPGRADE_FINANCIER, 0))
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
        phase = sim.phase()
        drift = self._expected_drift(sim, pid)
        rounds_to_settle = sim.rounds_until_next_system("SETTLEMENT_DAY")
        rounds_to_interest = sim.rounds_until_next_system("INTEREST_DUE")
        next_up = TRACK_LEVELS[min(len(TRACK_LEVELS) - 1, sim.s.spot_idx + 1)]
        next_dn = TRACK_LEVELS[max(0, sim.s.spot_idx - 1)]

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
            if spot <= BOT_LOW_SPOT:
                score += 25.0
            if phase == "BEAR" and spot >= BOT_HIGH_SPOT:
                score -= 30.0

        elif action.kind == "EXCHANGE_SELL":
            cash_delta += float(spot)
            score += -drift
            score += 45.0 if phase == "BEAR" else -20.0
            score += 0.20 * float(next_dn - spot) * float(max(0, p.gold_hand - 1))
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
                cash_delta -= float(spot * q)
                score += float(q) * (drift + 15.0)
                if phase == "BEAR":
                    score -= 20.0 * q
                if rounds_to_settle is not None and rounds_to_settle <= BOT_SETTLEMENT_SOON_ROUNDS:
                    score += 20.0 * q
            elif mode == "OPEN_SHORT":
                cash_delta += float(spot * q)
                uncovered_after = max(0, p.futures_short + q - p.gold_hand)
                score += float(q) * (-drift + 10.0)
                risk_mult = 2.0 if (rounds_to_settle is not None and rounds_to_settle <= BOT_SETTLEMENT_SOON_ROUNDS) else 1.0
                score -= float(uncovered_after) * float(spot) * BOT_SHORT_RISK_PENALTY_MULT * risk_mult
            elif mode == "CLOSE_LONG":
                cash_delta += float(spot * q)
                score += float(q) * (-drift + 5.0)
                if phase == "BEAR":
                    score += 15.0 * q
            elif mode == "CLOSE_SHORT":
                cash_delta -= float(spot * q)
                uncovered_before = max(0, p.futures_short - p.gold_hand)
                score += float(q) * (drift + 5.0)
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


class CapitalMarketsROI_v1(CapitalMarketsROIBase):
    name = "CapitalMarketsROI_v1"
    liquidity_buffer = 250
    max_debt_tokens = 2

    def _strategy_bias(
        self,
        sim: "Simulator",
        pid: int,
        action: Action,
        base_score: float,
        ctx: dict[str, float | int | str],
    ) -> float:
        phase = str(ctx["phase"])
        spot = int(ctx["spot"])
        drift = float(ctx["drift"])
        p = sim.s.players[pid]
        bias = 0.0

        if phase in ("EARLY", "LATE"):
            if action.kind == "EXCHANGE_BUY":
                bias += 30.0
            if action.kind == "EXCHANGE_SELL":
                bias -= 35.0
        if phase == "BEAR":
            if action.kind in ("EXCHANGE_SELL", "COMMERCE"):
                bias += 35.0
            if action.kind == "EXCHANGE_BUY":
                bias -= 30.0

        if action.kind == "FUTURES" and abs(drift) >= 25.0:
            bias += 10.0 * float(action.qty)
        if action.kind == "BANK" and action.mode.startswith("BORROW") and p.debt_tokens >= self.max_debt_tokens:
            bias -= 150.0
        if action.kind == "RAISE_CAPITAL" and p.cash >= self.liquidity_buffer + 100:
            bias -= 20.0
        if spot <= BOT_LOW_SPOT and action.kind == "FUTURES" and action.mode == "OPEN_LONG":
            bias += 30.0
        if spot >= BOT_HIGH_SPOT and action.kind == "FUTURES" and action.mode == "OPEN_SHORT":
            bias += 25.0
        return bias


class LiquidityArbitrageBot(CapitalMarketsROIBase):
    name = "LiquidityArbitrageBot"
    liquidity_buffer = 260
    max_debt_tokens = 2

    def _strategy_bias(
        self,
        sim: "Simulator",
        pid: int,
        action: Action,
        base_score: float,
        ctx: dict[str, float | int | str],
    ) -> float:
        spot = int(ctx["spot"])
        drift = float(ctx["drift"])
        rounds_to_settle = int(ctx["rounds_to_settle"])
        rounds_to_phase_end = ROUND_PHASE_SIZE - 1 - (sim.s.round_index % ROUND_PHASE_SIZE)
        p = sim.s.players[pid]
        bias = 0.0

        if sim.s.public_gold_pool <= BOT_TIGHT_POOL and action.kind == "FUTURES" and action.mode == "OPEN_LONG" and drift > 0:
            bias += 70.0 * float(action.qty)
        if sim.s.public_gold_pool >= BOT_LARGE_POOL and action.kind == "EXCHANGE_BUY":
            bias += 65.0
        if (rounds_to_phase_end <= 1 or (0 <= rounds_to_settle <= BOT_SETTLEMENT_SOON_ROUNDS)) and action.kind == "FUTURES":
            if action.mode in ("CLOSE_LONG", "CLOSE_SHORT"):
                bias += 80.0
            if action.mode in ("OPEN_LONG", "OPEN_SHORT"):
                bias -= 40.0
        if spot >= BOT_BUBBLE_SPOT and action.kind == "EXCHANGE_SELL":
            bias += 85.0
        if action.kind == "BANK" and action.mode.startswith("BORROW") and p.debt_tokens >= self.max_debt_tokens:
            bias -= 180.0
        return bias


class VolatilityTraderBot(CapitalMarketsROIBase):
    name = "VolatilityTraderBot"
    liquidity_buffer = 220
    max_debt_tokens = 2

    def maybe_buy_upgrades(self, sim: "Simulator", pid: int) -> None:
        p = sim.s.players[pid]
        # Futures throughput first.
        for u in (UPGRADE_FINANCIER, UPGRADE_MERCHANT, UPGRADE_MAGNATE):
            if u in p.bought_upgrade_types_turn:
                continue
            if sim.upgrade_supply_remaining(u) <= 0:
                continue
            cost = UPGRADE_COSTS[u]
            reserve = self.liquidity_buffer
            if p.cash >= cost + reserve:
                try:
                    sim.buy_upgrade(pid, u)
                except IllegalActionError:
                    pass

    def _strategy_bias(
        self,
        sim: "Simulator",
        pid: int,
        action: Action,
        base_score: float,
        ctx: dict[str, float | int | str],
    ) -> float:
        spot = int(ctx["spot"])
        rounds_to_settle = int(ctx["rounds_to_settle"])
        p = sim.s.players[pid]
        bias = 0.0

        if action.kind == "FUTURES":
            bias += 70.0
            if action.mode == "OPEN_LONG" and spot <= 300:
                bias += 60.0 * float(action.qty)
            if action.mode == "OPEN_SHORT" and spot >= 500:
                bias += 60.0 * float(action.qty)
            if action.mode in ("CLOSE_LONG", "CLOSE_SHORT") and 0 <= rounds_to_settle <= BOT_SETTLEMENT_SOON_ROUNDS:
                bias += 55.0
            if action.mode in ("OPEN_LONG", "OPEN_SHORT") and 0 <= rounds_to_settle <= 1:
                bias -= 35.0
        else:
            bias -= 15.0 if action.kind in ("EXCHANGE_BUY", "EXCHANGE_SELL", "COMMERCE") else 0.0

        if action.kind == "BANK" and action.mode.startswith("BORROW") and p.debt_tokens >= self.max_debt_tokens:
            bias -= 150.0
        return bias


class BankLeverageBot(CapitalMarketsROIBase):
    name = "BankLeverageBot"
    liquidity_buffer = 200
    max_debt_tokens = 3

    def _strategy_bias(
        self,
        sim: "Simulator",
        pid: int,
        action: Action,
        base_score: float,
        ctx: dict[str, float | int | str],
    ) -> float:
        p = sim.s.players[pid]
        phase = str(ctx["phase"])
        spot = int(ctx["spot"])
        drift = float(ctx["drift"])
        rounds_to_interest = int(ctx["rounds_to_interest"])
        bias = 0.0

        early_game = sim.s.round_index < ROUND_PHASE_SIZE
        if action.kind == "BANK" and action.mode.startswith("BORROW"):
            if early_game and p.debt_tokens < self.max_debt_tokens:
                bias += 55.0
            if p.debt_tokens >= self.max_debt_tokens:
                bias -= 220.0
            if 0 <= rounds_to_interest <= 1:
                bias -= 45.0
        if action.kind == "EXCHANGE_BUY" and p.debt_tokens > 0 and drift > 0:
            bias += 35.0
        if action.kind == "FUTURES" and action.mode == "OPEN_SHORT" and drift < 0:
            bias += 40.0
        return bias


class SettlementSniperBot(CapitalMarketsROIBase):
    name = "SettlementSniperBot"
    liquidity_buffer = 240
    max_debt_tokens = 2

    def _strategy_bias(
        self,
        sim: "Simulator",
        pid: int,
        action: Action,
        base_score: float,
        ctx: dict[str, float | int | str],
    ) -> float:
        spot = int(ctx["spot"])
        drift = float(ctx["drift"])
        rts = int(ctx["rounds_to_settle"])
        p = sim.s.players[pid]
        bias = 0.0

        if 0 <= rts <= 1:
            if action.kind == "FUTURES":
                if action.mode == "OPEN_LONG" and drift >= 0:
                    bias += 65.0 * float(action.qty)
                elif action.mode == "OPEN_SHORT" and drift < 0:
                    bias += 65.0 * float(action.qty)
                elif action.mode in ("CLOSE_LONG", "CLOSE_SHORT"):
                    bias += 20.0
        elif rts >= 4:
            # After settlement window passes, de-risk exposures.
            if action.kind == "FUTURES" and action.mode in ("CLOSE_LONG", "CLOSE_SHORT"):
                bias += 35.0

        uncovered = max(0, p.futures_short - p.gold_hand)
        if uncovered > 0 and action.kind == "FUTURES" and action.mode == "CLOSE_SHORT":
            bias += 60.0
        if spot >= BOT_BUBBLE_SPOT and action.kind == "EXCHANGE_SELL":
            bias += 35.0
        return bias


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
        return bias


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
            public_gold_pool=PUBLIC_GOLD_POOL_START,
            external_gold_pool=EXTERNAL_GOLD_POOL_START,
            futures_cards_remaining=FUTURES_CARDS_TOTAL,
            round_index=0,
            upgrade_supply=init_upgrade_supply(),
            counters={
                "times_market_die_rolls": 0,
                "times_public_gold_pool_hit_zero": 0,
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
        self.round_spot_history: list[int] = []
        self.max_public_gold_pool = self.s.public_gold_pool
        self.min_public_gold_pool = self.s.public_gold_pool
        self.validate_state("init")

    # ---- basics

    def log(self, msg: str) -> None:
        if self.log_enabled:
            self.s.log(msg)

    def spot_price(self) -> int:
        return TRACK_LEVELS[self.s.spot_idx]

    def move_spot(self, step: int) -> None:
        if step == 0:
            return
        old = self.spot_price()
        self.s.spot_idx = max(0, min(len(TRACK_LEVELS) - 1, self.s.spot_idx + int(step)))
        new = self.spot_price()
        if new != old:
            self.log(f"    Spot move {step:+d}: {old} -> {new}")
        self.spot_history.append(self.spot_price())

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

    def consume_external_gold(self, qty: int) -> int:
        if qty <= 0:
            return 0
        got = min(self.s.external_gold_pool, int(qty))
        self.s.external_gold_pool -= got
        return got

    def upgrade_count(self, p: PlayerState, upgrade: str) -> int:
        return int(p.upgrades.get(upgrade, 0))

    def upgrade_supply_remaining(self, upgrade: str) -> int:
        return int(self.s.upgrade_supply.get(upgrade, 0))

    def total_debt_tokens(self, p: PlayerState) -> int:
        return int(p.yellow_debt_tokens + p.red_debt_tokens)

    # ---- event flow

    def resolve_round_events(self) -> None:
        ph = self.phase()
        deck = self.s.phase_decks[ph]
        self.log(f"Round {self.s.round_index + 1:02d} [{ph}] draw 1 Commerce-Event card")
        if not deck:
            self.s.current_event = "(none)"
            self.log(f"  {ph} deck empty")
            return

        card = deck.pop()
        self.s.current_event = card.name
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
                self.resolve_interest_due()
                self.s.counters["interest_due_resolutions"] += 1
            self.s.commerce_discard.append(card)

    def maybe_roll_market_die_round(self) -> None:
        if self.vol_mode != "per_round":
            return
        if self.phase() not in ("LATE", "BEAR"):
            return
        step = self.rng.choice(MARKET_DIE_STEPS)
        self.s.counters["times_market_die_rolls"] += 1
        self.log(f"  Market die ({self.phase()}, per_round): {step:+d}")
        self.move_spot(step)

    def maybe_roll_market_die_turn(self, pid: int) -> None:
        if self.vol_mode != "per_turn":
            return
        if self.phase() not in ("LATE", "BEAR"):
            return
        step = self.rng.choice(MARKET_DIE_STEPS)
        self.s.counters["times_market_die_rolls"] += 1
        self.log(f"  Market die ({self.phase()}, per_turn) before P{pid}: {step:+d}")
        self.move_spot(step)

    def rounds_until_next_system(self, system_kind: str) -> Optional[int]:
        """Approximate rounds to next system card in remaining stacked phase decks."""
        target = str(system_kind).upper().strip()
        # Build remaining draw sequence with current phase first, respecting phase order.
        cur = self.s.round_index
        for d in range(0, ROUND_TOTAL - cur):
            rr = cur + d
            ph = phase_for_round(rr)
            # Position from top for this phase after current depletion.
            draws_done_in_phase = rr - (0 if ph == "EARLY" else ROUND_PHASE_SIZE if ph == "LATE" else ROUND_PHASE_SIZE * 2)
            remaining = self.s.phase_decks[ph]
            idx_from_top = len(remaining) - 1 - draws_done_in_phase
            if 0 <= idx_from_top < len(remaining):
                card = remaining[idx_from_top]
                if card.card_type == "SYSTEM" and card.system_kind == target:
                    return d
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
                self.log(
                    f"  END ROUND auto-commerce: removed {removed} Gold from exchange pool to external pool ({card.name})"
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
                self.log(
                    f"  END ROUND auto-commerce: added {added} Gold from external pool to exchange pool ({card.name})"
                )
                self.s.commerce_discard.append(card)
                continue

            remaining.append(card)
        self.s.commerce_pile = remaining

    def resolve_end_of_round(self) -> None:
        self.resolve_market_auto_commerce()
        self.validate_state(f"end round {self.s.round_index + 1}")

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
        for p in self.s.players:
            if p.eliminated:
                continue
            long_qty = int(p.futures_long)
            short_qty = int(p.futures_short)

            # LONG: cash-settle at spot per contract.
            if long_qty > 0:
                payout = spot * long_qty
                self.credit_cash(p.pid, payout, "LONG settlement cash")
                self.log(f"      P{p.pid} LONG settlement: +${payout} ({long_qty} @ {spot})")

            # SHORT: cash-settle at spot per contract.
            if short_qty > 0:
                owed = spot * short_qty
                ok = self._resolve_cash_obligation(p.pid, owed, "short_settlement")
                self.log(f"      P{p.pid} SHORT settlement: -${owed} ({short_qty} @ {spot}), survived={ok}")

            # Return futures cards and clear positions.
            self.s.futures_cards_remaining += long_qty + short_qty
            p.futures_long = 0
            p.futures_short = 0
            p.bot_debug["settlements_resolved"] += 1

        if self.s.futures_cards_remaining > FUTURES_CARDS_TOTAL:
            raise RuntimeError("Futures cards exceed total after settlement")

    def resolve_interest_due(self) -> None:
        self.log("    INTEREST DUE resolving debt interest")
        for p in self.s.players:
            if p.eliminated:
                continue
            p.sync_debt_totals()
            owed = int(self.total_debt_tokens(p)) * int(INTEREST_DUE_PER_TOKEN)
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
            if qty <= self.s.futures_cards_remaining and p.cash >= self.spot_price() * qty:
                actions.append(Action("FUTURES", qty, "OPEN_LONG"))
            if qty <= self.s.futures_cards_remaining:
                actions.append(Action("FUTURES", qty, "OPEN_SHORT"))
            if qty <= p.futures_long:
                actions.append(Action("FUTURES", qty, "CLOSE_LONG"))
            if qty <= p.futures_short and p.cash >= self.spot_price() * qty:
                actions.append(Action("FUTURES", qty, "CLOSE_SHORT"))

        # BANK (borrow only; repayments are secondary actions).
        for qty in range(1, BANK_ACTION_TOKEN_LIMIT + 1):
            if p.gold_hand >= qty:
                actions.append(Action("BANK", qty, "BORROW_YELLOW"))
            if p.cash >= BANK_BORROW_CASH * qty and self.s.public_gold_pool >= qty:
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
                self.log(f"    P{pid} secondary REPAY YELLOW x{q} with CASH: -${BANK_REPAY_CASH*q}, collateral gold returned")
            elif m == "GOLD":
                if p.gold_hand < q:
                    raise IllegalActionError("Not enough gold to repay yellow with gold")
                # Deliver q gold and receive q collateral gold back.
                p.gold_hand -= q
                self.add_public_gold(q)
                p.gold_collateral -= q
                p.gold_hand += q
                p.yellow_debt_tokens -= q
                p.bot_debug["bank_repay"] += q
                self.log(
                    f"    P{pid} secondary REPAY YELLOW x{q} with GOLD: collateral returned, paid gold moved to pool"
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

    def sell_upgrade_for_infrastructure(self, _pid: int, _upgrade: str) -> None:
        raise IllegalActionError("Infrastructure sale not active in Capital Markets")

    def claim_free_long_future(self, pid: int, qty: int) -> None:
        p = self.s.players[pid]
        q = max(0, min(int(qty), self.s.futures_cards_remaining))
        if q <= 0:
            return
        p.futures_long += q
        self.s.futures_cards_remaining -= q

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
            spot = self.spot_price()

            if mode == "OPEN_LONG":
                if q > self.s.futures_cards_remaining:
                    self.s.counters["times_futures_cards_exhausted"] += 1
                    raise IllegalActionError("No futures cards remaining")
                self.debit_cash(pid, spot * q)
                p.futures_long += q
                before_cards = self.s.futures_cards_remaining
                self.s.futures_cards_remaining -= q
                p.bot_debug["futures_open_long"] += q
                self.log(f"    P{pid} MAIN FUTURES OPEN_LONG x{q}: -${spot*q}")
                if before_cards > 0 and self.s.futures_cards_remaining == 0:
                    self.s.counters["times_futures_cards_exhausted"] += 1

            elif mode == "OPEN_SHORT":
                if q > self.s.futures_cards_remaining:
                    self.s.counters["times_futures_cards_exhausted"] += 1
                    raise IllegalActionError("No futures cards remaining")
                self.credit_cash(pid, spot * q, "FUTURES OPEN_SHORT")
                p.futures_short += q
                before_cards = self.s.futures_cards_remaining
                self.s.futures_cards_remaining -= q
                p.bot_debug["futures_open_short"] += q
                self.log(f"    P{pid} MAIN FUTURES OPEN_SHORT x{q}: +${spot*q}")
                if before_cards > 0 and self.s.futures_cards_remaining == 0:
                    self.s.counters["times_futures_cards_exhausted"] += 1

            elif mode == "CLOSE_LONG":
                if q > p.futures_long:
                    raise IllegalActionError("Not enough long futures to close")
                p.futures_long -= q
                self.s.futures_cards_remaining += q
                self.credit_cash(pid, spot * q, "FUTURES CLOSE_LONG")
                p.bot_debug["futures_close_long"] += q
                self.log(f"    P{pid} MAIN FUTURES CLOSE_LONG x{q}: +${spot*q}")

            elif mode == "CLOSE_SHORT":
                if q > p.futures_short:
                    raise IllegalActionError("Not enough short futures to close")
                self.debit_cash(pid, spot * q)
                p.futures_short -= q
                self.s.futures_cards_remaining += q
                p.bot_debug["futures_close_short"] += q
                self.log(f"    P{pid} MAIN FUTURES CLOSE_SHORT x{q}: -${spot*q}")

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
                self.log(
                    f"    P{pid} MAIN BANK BORROW_YELLOW x{q}: -{q} gold(collateral), +${BANK_BORROW_CASH*q}, "
                    f"yellow_debt+{q}"
                )
            elif mode == "BORROW_RED":
                if p.cash < BANK_BORROW_CASH * q:
                    raise IllegalActionError("Not enough cash to post red collateral")
                if self.s.public_gold_pool < q:
                    self.s.counters["times_exchange_buy_blocked_pool_shortage"] += 1
                    raise IllegalActionError("Not enough public gold for red borrow")
                self.debit_cash(pid, BANK_BORROW_CASH * q)
                p.cash_collateral += BANK_BORROW_CASH * q
                got = self.consume_public_gold(q)
                if got != q:
                    raise IllegalActionError("Public gold shortage for red borrow")
                p.gold_hand += got
                p.red_debt_tokens += q
                p.sync_debt_totals()
                p.bot_debug["bank_borrow"] += q
                self.log(
                    f"    P{pid} MAIN BANK BORROW_RED x{q}: -${BANK_BORROW_CASH*q}(collateral), +{q} gold, "
                    f"red_debt+{q}, pool={self.s.public_gold_pool}"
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

    def _allowed_bonus_categories(self, p: PlayerState, main_category: str) -> tuple[int, set[str]]:
        merchant = self.upgrade_count(p, UPGRADE_MERCHANT)
        financier = self.upgrade_count(p, UPGRADE_FINANCIER)
        has_magnate = self.upgrade_count(p, UPGRADE_MAGNATE) > 0

        if has_magnate:
            slots = merchant + financier
            return slots, {"TRADE", "FINANCE"}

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
            except IllegalActionError as e:
                self.record_illegal_block(pid, f"follow-up blocked: {e}")

    # ---- scoring / validation

    def net_worth(self, pid: int) -> int:
        p = self.s.players[pid]
        nw = p.cash + p.cash_collateral
        nw += self.spot_price() * (p.gold_hand + p.gold_collateral)
        nw += COMMERCE_HOLD_ENDGAME_BONUS * len(p.commerce_held)
        nw -= DEBT_ENDGAME_PENALTY * int(self.total_debt_tokens(p))
        return int(nw)

    def validate_state(self, where: str) -> None:
        if not (0 <= self.s.spot_idx < len(TRACK_LEVELS)):
            raise RuntimeError(f"Spot index out of bounds at {where}")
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
            return

        p.bought_upgrade_types_turn.clear()
        bot = self.bots[pid]

        self.log(
            f"  P{pid} {bot.name} turn start | cash={p.cash} gold={p.gold_hand} "
            f"debt(Y={p.yellow_debt_tokens},R={p.red_debt_tokens},T={p.debt_tokens}) "
            f"collat(gold={p.gold_collateral},cash={p.cash_collateral}) "
            f"fut(L={p.futures_long},S={p.futures_short}) held={len(p.commerce_held)} "
            f"upg(M={self.upgrade_count(p, UPGRADE_MERCHANT)},F={self.upgrade_count(p, UPGRADE_FINANCIER)},"
            f"G={self.upgrade_count(p, UPGRADE_MAGNATE)}) spot={self.spot_price()} "
            f"exchange_pool={self.s.public_gold_pool} external_pool={self.s.external_gold_pool}"
        )

        bot.pre_main_secondary(self, pid)

        legal = self.legal_main_actions(pid)
        if not legal:
            self.log(f"    P{pid} no legal main action")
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
                return

        self.execute_bonus_actions(pid, self.action_category(chosen.kind))
        bot.post_main_secondary(self, pid)
        self.validate_state(f"end turn P{pid}")

    def run_game(self) -> tuple[int, dict, list[str]]:
        self.s.round_index = 0
        while self.s.round_index < ROUND_TOTAL:
            self.resolve_round_events()
            self.maybe_roll_market_die_round()

            self.log(
                f"  Round state: spot={self.spot_price()} exchange_pool={self.s.public_gold_pool} "
                f"external_pool={self.s.external_gold_pool} "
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

        final_state = {
            "spot_price": self.spot_price(),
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
                    "upgrades_magnate": self.upgrade_count(p, UPGRADE_MAGNATE),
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
            "public_pool_peak": self.max_public_gold_pool,
            "public_pool_min": self.min_public_gold_pool,
        }
        return winner, final_state, list(self.s.logs)


# ============================================================================
# Simulation API + reports
# ============================================================================


BotFactory = Callable[[], BaseBot]


def make_bots() -> list[BaseBot]:
    return [TrendFollowerBot(), BasisArbBot(), RiskManagerBot(), CapitalBalancedBot()]


BOT_REGISTRY: dict[str, Type[BaseBot]] = {
    TrendFollowerBot.name: TrendFollowerBot,
    BasisArbBot.name: BasisArbBot,
    RiskManagerBot.name: RiskManagerBot,
    CapitalBalancedBot.name: CapitalBalancedBot,
    RandomLegalBot.name: RandomLegalBot,
    CapitalMarketsROI_v1.name: CapitalMarketsROI_v1,
    LiquidityArbitrageBot.name: LiquidityArbitrageBot,
    VolatilityTraderBot.name: VolatilityTraderBot,
    BankLeverageBot.name: BankLeverageBot,
    SettlementSniperBot.name: SettlementSniperBot,
    CapitalMarketsMaster.name: CapitalMarketsMaster,
}


DEFAULT_BOT_LINEUP: list[Type[BaseBot]] = [TrendFollowerBot, BasisArbBot, RiskManagerBot, CapitalBalancedBot]
ADVANCED_BOT_LINEUP: list[Type[BaseBot]] = [
    CapitalMarketsROI_v1,
    LiquidityArbitrageBot,
    VolatilityTraderBot,
    CapitalMarketsMaster,
]
NEW_TOURNAMENT_PARTICIPANTS: list[Type[BaseBot]] = [
    CapitalMarketsROI_v1,
    LiquidityArbitrageBot,
    VolatilityTraderBot,
    BankLeverageBot,
    SettlementSniperBot,
    CapitalMarketsMaster,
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
    CapitalMarketsMaster vs rational bot pool with seat rotation.
    """
    participants = [CapitalMarketsMaster, CapitalMarketsROI_v1, LiquidityArbitrageBot, RiskManagerBot]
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
        print("No valid tables for tournament.")
        return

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
    Candidate in seat0 vs 3x CapitalMarketsROI_v1.
    """
    candidates = [LiquidityArbitrageBot, VolatilityTraderBot, BankLeverageBot, SettlementSniperBot, CapitalMarketsMaster]
    baseline = CapitalMarketsROI_v1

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


def print_sample_game(seed: int, vol_mode: str) -> None:
    bots = [cls() for cls in DEFAULT_BOT_LINEUP]
    winner, st, logs = simulate_game(seed=seed, bots=bots, vol_mode=vol_mode)
    print("\n=== SAMPLE GAME LOG ===")
    print(f"seed={seed} vol_mode={vol_mode} winner=P{winner} ({st['players'][winner]['bot']})")
    for line in logs[:260]:
        print(line)
    if len(logs) > 260:
        print(f"... ({len(logs) - 260} lines truncated)")


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="AU: Capital Markets simulator")
    p.add_argument(
        "--mode",
        choices=["default", "mirror", "mixed-pool", "tournament", "counter-h2h"],
        default="default",
    )
    p.add_argument("--N", "--n", dest="n", type=int, default=DEFAULT_SIM_N)
    p.add_argument("--seed", type=int, default=DEFAULT_BASE_SEED)
    p.add_argument("--sample-seed", type=int, default=DEFAULT_SAMPLE_SEED)
    p.add_argument("--bot", type=str, default=CapitalMarketsMaster.name)
    p.add_argument("--vol-mode", choices=["per_round", "per_turn"], default=DEFAULT_VOL_MODE)
    p.add_argument("--no-sample", action="store_true", help="default mode: skip sample log")
    return p.parse_args()


def main() -> None:
    args = parse_args()

    if args.mode == "mirror":
        bot_cls = resolve_bot_class(args.bot)
        simulate_mirror(bot_cls=bot_cls, N=args.n, base_seed=args.seed, vol_mode=args.vol_mode)
        return

    if args.mode == "mixed-pool":
        run_mixed_pool(N=args.n, base_seed=args.seed, vol_mode=args.vol_mode)
        return

    if args.mode == "tournament":
        run_tournament(N=args.n, base_seed=args.seed, vol_mode=args.vol_mode)
        return

    if args.mode == "counter-h2h":
        run_counter_h2h(N=args.n, base_seed=args.seed, vol_mode=args.vol_mode)
        return

    # default
    if not args.no_sample:
        print_sample_game(seed=args.sample_seed, vol_mode=args.vol_mode)
    simulate_many(N=args.n, base_seed=args.seed, lineup=DEFAULT_BOT_LINEUP, vol_mode=args.vol_mode)


if __name__ == "__main__":
    main()
