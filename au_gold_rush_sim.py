#!/usr/bin/env python3
"""
AU: Gold Rush simulator (Option B: closed gold economy with recycling).

Key rules for this variant:
- Based on Standard Version ruleset (no finance domain).
- Main action categories:
  - Produce: MINE / SMELT
  - Trade: EXCHANGE_BUY / EXCHANGE_SELL / COMMERCE
- Gold supply split:
  - `gold_supply_remaining`: unminted physical bars (smelting draws from this).
  - `public_gold_pool`: exchange-circulating bars (exchange buys draw from this).
  - exchange sells return gold to public pool.
  - player-fulfilled commerce gold flows to/from external pool.
  - unfulfilled commerce may auto-resolve via market pools at end of round.
- Exchange buy is illegal when public pool is empty.
- Each fulfilled commerce card is held by the player and scores +$100 at endgame.
- Market die applies in Late Bull and Bear Market.
"""

from __future__ import annotations

import argparse
import csv
import itertools
import json
import random
import statistics
import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Type

# ============================================================================
# Tunables
# ============================================================================

NUM_PLAYERS = 4
ROUND_PHASE_SIZE = 8
ROUND_TOTAL = ROUND_PHASE_SIZE * 3  # 24

START_CASH = 300
START_GOLD_HAND = 0
START_ORE_DRAW = 0

# Legacy (current/default) track kept for quick rollback.
TRACK_LEVELS_LEGACY = [50, 100, 100, 100, 150, 200, 250, 300, 350, 400, 500, 600, 750, 1000]
# Temporary test track requested.
TRACK_LEVELS_TEMP = [50, 100, 150, 200, 250, 300, 350, 400, 450, 500, 600, 700, 800, 1000]
USE_TEMP_PRICE_TRACK = True
TRACK_LEVELS = TRACK_LEVELS_TEMP if USE_TEMP_PRICE_TRACK else TRACK_LEVELS_LEGACY
INITIAL_SPOT_INDEX = 1
UNIQUE_TRACK_LEVELS = tuple(sorted(set(TRACK_LEVELS)))

MARKET_DIE_STEPS = (+2, +1, +1, -1, -1, -2)
VOL_MODE = "per_round"  # {"off", "per_round", "per_turn"}
MARKET_DIE_PHASES = {"EARLY", "LATE", "BEAR"}

ORE_DRAW_BASE = 1
SMELT_CAPACITY_BASE = 1
EXCHANGE_BUY_FEE = 0
EXCHANGE_SELL_FEE = 0
ORE_SALE_PRICE = 50
UPGRADE_COST_INDUSTRIALIST = 500
UPGRADE_COST_MERCHANT = 500
UPGRADE_SUPPLY_PER_TYPE = 8
COMMERCE_HOLD_ENDGAME_BONUS = 0

GOLD_SUPPLY_TOTAL = 32
ORE_DECK_SIZE = 32
COMMERCE_EVENT_DECK_TOTAL = 32
RAISE_CAPITAL_CASH = 100
# Fixed starting split for abundance + visible liquidity.
INITIAL_EXCHANGE_POOL_GOLD = 16
INITIAL_EXTERNAL_POOL_GOLD = 16
# Gold Rush Option B:
# - Exchange buys must come from public_gold_pool (no cash-settle fallback).
# - Smelt mints from remaining unminted supply, remainder cash-settles.
# - Player-fulfilled commerce gold outputs draw from external/unminted supply, remainder cash-settles.
# - End-of-round market auto-commerce can move gold between external and exchange pools.
CASH_SETTLE_WHEN_GOLD_SUPPLY_EMPTY = True

ALLOW_PASS_MAIN = False

DEFAULT_SIM_N = 1000
DEFAULT_BASE_SEED = 12345
DEFAULT_SAMPLE_SEED = 20260301
SAMPLE_LOG_MAX_LINES = 220
COMMERCE_SWEEP_DEFAULT_GAMES = 3000

FIRST_PLAYER_ROTATES_EACH_ROUND = True

# Evaluation harness defaults
LEAGUE_DEFAULT_GAMES = 1000
DEGENERACY_DEFAULT_GAMES = 5000
DEGENERACY_WINRATE_THRESHOLD = 0.35
COUNTERPLAY_DEFAULT_GAMES = 2000
PARAM_SEARCH_SAMPLES = 500
PARAM_SEARCH_STAGE1_GAMES = 200
PARAM_SEARCH_TOPK = 10
PARAM_SEARCH_STAGE2_GAMES = 2000
PARAM_SEARCH_SPACE = {
    "buy_threshold": (50.0, 500.0),
    "sell_threshold": (200.0, 900.0),
    "commerce_preference": (-150.0, 250.0),
    "smelt_margin": (0.0, 160.0),
    "raise_cash_floor": (80.0, 320.0),
    "upgrade_roi_threshold": (-150.0, 250.0),
    "upgrade_reserve_pre": (100.0, 600.0),
    "upgrade_reserve_post": (80.0, 500.0),
}

# Bot knobs
BOT_TUNABLES = {
    "BALANCED": {
        "buy_spot_threshold": 130,
        "buy_cash_min": 500,
        "sell_spot_threshold": 300,
        "sell_gold_inventory_threshold": 4,
        "smelt_margin_min": 50,
        "commerce_min_score": 40,
        "upgrade_cash_reserve_pre": 520,
        "upgrade_cash_reserve_post": 420,
        "industrialist_target": 2,
        "merchant_target": 2,
        "mine_ore_target": 4,
        "raise_cash_threshold": 260,
        "implied_value_margin": 0,
    },
    "BIAS": {
        "mine_prefer_when_ore_below": 6,
        "raise_prefer_cash_below": 220,
    },
    "ULTIMATE_RATIONAL": {
        "phase_drift_steps": {"EARLY": 0.40, "LATE": 0.15, "BEAR": -0.55},
        "horizon_rounds": 2,
        "future_weight": 0.65,
        "liquidity_buffer": 200,
        "liquidity_penalty_per_dollar": 0.85,
        "sell_penalty_low_spot": 240.0,
        "acquire_penalty_bear": 190.0,
        "acquire_penalty_high_spot": 140.0,
        "underpriced_commerce_discount": 60.0,
        "ore_shadow_base": 55.0,
        "diamond_shadow_base": 180.0,
        "industrialist_min_rounds_left": 3,
        "merchant_min_rounds_left": 3,
        "industrialist_roi_margin": 50.0,
        "merchant_roi_margin": 50.0,
        "upgrade_reserve_pre": 260,
        "upgrade_reserve_post": 180,
        "raise_capital_fallback_floor": 120,
        "phase_trade_turn_ratio": {"EARLY": 0.40, "LATE": 0.72, "BEAR": 0.60},
        "phase_produce_turn_ratio": {"EARLY": 0.68, "LATE": 0.48, "BEAR": 0.34},
    },
    "COMMERCE_DENIER": {
        "merchant_target": 2,
        "industrialist_target": 1,
        "commerce_bias": 80.0,
        "raise_cash_floor": 120,
    },
    "EXCHANGE_FRONT_RUNNER": {
        "merchant_target": 2,
        "industrialist_target": 1,
        "high_spot_sell": 500,
        "low_spot_buy": 200,
    },
    "SMELT_FLOOD": {
        "industrialist_target": 3,
        "merchant_target": 1,
        "sell_spot_threshold": 250,
        "raise_cash_floor": 140,
    },
}

# ============================================================================
# Static rule data
# ============================================================================

UPGRADE_INDUSTRIALIST = "INDUSTRIALIST"
UPGRADE_MERCHANT = "MERCHANT"
ALL_UPGRADES = (UPGRADE_INDUSTRIALIST, UPGRADE_MERCHANT)

ORE_CARD_DEFS = {
    "Nugget": {"refinable": True, "refine_cost": 0},
    "High Purity Ore": {"refinable": True, "refine_cost": 50},
    "Normal Purity Ore": {"refinable": True, "refine_cost": 100},
    "Low Purity Ore": {"refinable": True, "refine_cost": 150},
    "Diamond": {"refinable": False, "refine_cost": 0},
}

ORE_COUNTS_32 = {
    "Nugget": 5,
    "High Purity Ore": 8,
    "Normal Purity Ore": 8,
    "Low Purity Ore": 8,
    "Diamond": 3,
}

def _scaled_ore_counts(base: dict[str, int], target_total: int) -> dict[str, int]:
    """Scale ore counts proportionally to target_total, preserving rarity (>=1 for positive base)."""
    if target_total <= 0:
        raise ValueError("target_total must be positive")
    base_total = sum(base.values())
    if base_total <= 0:
        raise ValueError("base ore total must be positive")
    raw: dict[str, float] = {k: (float(v) * float(target_total) / float(base_total)) for k, v in base.items()}
    counts: dict[str, int] = {}
    for k, v in base.items():
        if v > 0:
            counts[k] = max(1, int(math.floor(raw[k])))
        else:
            counts[k] = 0
    delta = target_total - sum(counts.values())
    remainders = sorted(
        ((raw[k] - math.floor(raw[k]), k) for k in base.keys()),
        key=lambda x: (x[0], x[1]),
        reverse=True,
    )
    if delta > 0:
        i = 0
        while delta > 0:
            _r, k = remainders[i % len(remainders)]
            counts[k] += 1
            delta -= 1
            i += 1
    elif delta < 0:
        i = 0
        need = -delta
        removable = [k for _r, k in remainders[::-1]]
        while need > 0:
            k = removable[i % len(removable)]
            if counts[k] > 1:
                counts[k] -= 1
                need -= 1
            i += 1
            if i > 10000:
                raise RuntimeError("Failed to rebalance ore scaling")
    if sum(counts.values()) != target_total:
        raise RuntimeError("Scaled ore composition does not match target total")
    return counts


ORE_COUNTS_ACTIVE = dict(ORE_COUNTS_32)


def current_ore_counts() -> dict[str, int]:
    return dict(ORE_COUNTS_ACTIVE)


def configure_low_supply_16(_enabled: bool) -> None:
    # Intentionally ignored in Gold Rush backend to keep Variant A/B supply fixed.
    return

EVENT_DRAWS_PER_PHASE = {
    "EARLY": 1,
    "LATE": 2,
    "BEAR": 1,
}
assert COMMERCE_EVENT_DECK_TOTAL == (
    ROUND_PHASE_SIZE * EVENT_DRAWS_PER_PHASE["EARLY"]
    + ROUND_PHASE_SIZE * EVENT_DRAWS_PER_PHASE["LATE"]
    + ROUND_PHASE_SIZE * EVENT_DRAWS_PER_PHASE["BEAR"]
)


@dataclass(frozen=True)
class CommerceContract:
    cid: int
    name: str
    inputs: tuple[tuple[str, int], ...]
    outputs: tuple[tuple[str, int], ...]
    phase: str


def _early_specs() -> list[tuple[str, tuple[tuple[str, int], ...], tuple[tuple[str, int], ...]]]:
    return [
        ("CROWN HOLDINGS: 2 Gold -> $800", (("gold", 2),), (("cash", 800),)),
        ("CROWN HOLDINGS: 2 Gold -> $800", (("gold", 2),), (("cash", 800),)),
        ("BULLION DEALER: 2 Gold -> $600", (("gold", 2),), (("cash", 600),)),
        ("BULLION DEALER: 2 Gold -> $600", (("gold", 2),), (("cash", 600),)),
        ("SMELTER'S CONTRACT: $600 -> 2 Gold", (("cash", 600),), (("gold", 2),)),
        ("SMELTER'S CONTRACT: $600 -> 2 Gold", (("cash", 600),), (("gold", 2),)),
        ("BANKING HOUSE: $400 -> 2 Gold", (("cash", 400),), (("gold", 2),)),
        ("BANKING HOUSE: $400 -> 2 Gold", (("cash", 400),), (("gold", 2),)),
    ]


def _late_specs() -> list[tuple[str, tuple[tuple[str, int], ...], tuple[tuple[str, int], ...]]]:
    return [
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


def _bear_specs() -> list[tuple[str, tuple[tuple[str, int], ...], tuple[tuple[str, int], ...]]]:
    return [
        ("BANKING HOUSE: $600 -> 2 Gold", (("cash", 600),), (("gold", 2),)),
        ("BANKING HOUSE: $600 -> 2 Gold", (("cash", 600),), (("gold", 2),)),
        ("BULLION DEALER: $500 -> 2 Gold", (("cash", 500),), (("gold", 2),)),
        ("BULLION DEALER: $500 -> 2 Gold", (("cash", 500),), (("gold", 2),)),
        ("LIQUIDATION SALE: $400 -> 2 Gold", (("cash", 400),), (("gold", 2),)),
        ("LIQUIDATION SALE: $400 -> 2 Gold", (("cash", 400),), (("gold", 2),)),
        ("FEDERAL MINT: 2 Gold -> $400", (("gold", 2),), (("cash", 400),)),
        ("FEDERAL MINT: 2 Gold -> $400", (("gold", 2),), (("cash", 400),)),
    ]


def _scaled_qty(base: int, scale: float) -> int:
    if base <= 0:
        return 0
    return max(1, int(round(float(base) * float(scale))))


def _scaled_contract_specs(
    specs: list[tuple[str, tuple[tuple[str, int], ...], tuple[tuple[str, int], ...]]],
    payout_scale: float,
    gold_output_scale: float,
) -> list[tuple[str, tuple[tuple[str, int], ...], tuple[tuple[str, int], ...]]]:
    out: list[tuple[str, tuple[tuple[str, int], ...], tuple[tuple[str, int], ...]]] = []
    for name, ins, outs in specs:
        sin: list[tuple[str, int]] = []
        sout: list[tuple[str, int]] = []
        for k, q in ins:
            nq = q
            if k == "cash":
                nq = _scaled_qty(q, payout_scale)
            sin.append((k, nq))
        for k, q in outs:
            nq = q
            if k == "cash":
                nq = _scaled_qty(q, payout_scale)
            elif k == "gold":
                nq = _scaled_qty(q, gold_output_scale)
            sout.append((k, nq))
        out.append((name, tuple(sin), tuple(sout)))
    return out


def build_phase_contracts(
    rng: random.Random,
    payout_scale: float = 1.0,
    gold_output_scale: float = 1.0,
) -> dict[str, list[CommerceContract]]:
    cid = 1
    phase_cards: dict[str, list[CommerceContract]] = {"EARLY": [], "LATE": [], "BEAR": []}
    phase_specs = {
        "EARLY": _scaled_contract_specs(_early_specs(), payout_scale=payout_scale, gold_output_scale=gold_output_scale),
        "LATE": _scaled_contract_specs(_late_specs(), payout_scale=payout_scale, gold_output_scale=gold_output_scale),
        "BEAR": _scaled_contract_specs(_bear_specs(), payout_scale=payout_scale, gold_output_scale=gold_output_scale),
    }
    for phase, specs in phase_specs.items():
        for name, ins, outs in specs:
            phase_cards[phase].append(CommerceContract(cid, name, ins, outs, phase))
            cid += 1
    assert cid - 1 == COMMERCE_EVENT_DECK_TOTAL
    for cards in phase_cards.values():
        rng.shuffle(cards)
    return phase_cards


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


@dataclass
class PlayerState:
    pid: int
    bot_name: str
    cash: int = START_CASH
    gold_hand: int = START_GOLD_HAND
    ore_hand: list[str] = field(default_factory=list)
    upgrades: dict[str, int] = field(default_factory=dict)
    bought_upgrade_types_turn: set[str] = field(default_factory=set)
    commerce_held: list[CommerceContract] = field(default_factory=list)
    commerce_fulfilled_total: int = 0
    upgrades_bought_total: int = 0
    illegal_blocked_total: int = 0
    eliminated: bool = False
    bot_debug: dict[str, int] = field(default_factory=dict)

    def total_upgrade_count(self) -> int:
        return sum(self.upgrades.get(u, 0) for u in ALL_UPGRADES)


@dataclass
class GameState:
    rng: random.Random
    players: list[PlayerState]
    phase_decks: dict[str, list[CommerceContract]]
    commerce_pile: list[CommerceContract]
    commerce_discard: list[CommerceContract]
    ore_deck: list[str]
    ore_discard: list[str]
    spot_idx: int
    # Remaining unminted physical bars (outside player/public circulation).
    gold_supply_remaining: int
    # Circulating public exchange pool; Exchange BUY draws from this pool.
    public_gold_pool: int
    # Compatibility alias for frontend metric naming.
    gold_exchange_pool: int
    round_index: int = 0
    current_event: str = ""
    logs: list[str] = field(default_factory=list)
    upgrade_supply: dict[str, int] = field(default_factory=dict)
    counters: dict[str, int] = field(default_factory=dict)
    telemetry_history: list[dict] = field(default_factory=list)
    bear_ore_reshuffle_done: bool = False

    def log(self, msg: str) -> None:
        self.logs.append(msg)


@dataclass
class SimOptions:
    disable_market_die: bool = False
    disable_cash_settlement_when_gold_zero: bool = False
    disable_phase_skip_to_bear: bool = False  # Standard has no mania-to-bear jump; kept for ablation compatibility.
    disable_upgrades: bool = False
    disable_commerce: bool = False
    commerce_payout_scale: float = 1.0
    commerce_gold_rate_scale: float = 1.0
    commerce_add_rate: int = 0


# ============================================================================
# Helpers
# ============================================================================


def canonical_upgrade(name: str) -> str:
    u = str(name).strip().upper()
    if u in ALL_UPGRADES:
        return u
    aliases = {
        "INDUSTRIALIST": UPGRADE_INDUSTRIALIST,
        "MERCHANT": UPGRADE_MERCHANT,
        "ORE EXTRACTION": UPGRADE_INDUSTRIALIST,
        "REFINERY EXPANSION": UPGRADE_INDUSTRIALIST,
        "TRADING DESK": UPGRADE_MERCHANT,
        "MERCANTILE GUILD": UPGRADE_MERCHANT,
    }
    if u in aliases:
        return aliases[u]
    raise IllegalActionError(f"Unknown upgrade: {name}")


def upgrade_cost_for(name: str) -> int:
    arch = canonical_upgrade(name)
    if arch == UPGRADE_INDUSTRIALIST:
        return int(UPGRADE_COST_INDUSTRIALIST)
    if arch == UPGRADE_MERCHANT:
        return int(UPGRADE_COST_MERCHANT)
    raise IllegalActionError(f"Unknown upgrade for cost lookup: {name}")


def init_upgrade_supply() -> dict[str, int]:
    return {UPGRADE_INDUSTRIALIST: UPGRADE_SUPPLY_PER_TYPE, UPGRADE_MERCHANT: UPGRADE_SUPPLY_PER_TYPE}


def build_ore_deck(rng: random.Random) -> list[str]:
    deck: list[str] = []
    for card, n in current_ore_counts().items():
        deck.extend([card] * n)
    rng.shuffle(deck)
    return deck


def phase_for_round(round_index: int) -> str:
    if round_index < ROUND_PHASE_SIZE:
        return "EARLY"
    if round_index < ROUND_PHASE_SIZE * 2:
        return "LATE"
    return "BEAR"


ORE_TRADE_WORST_FIRST_RANK = {
    "Low Purity Ore": 0,
    "Normal Purity Ore": 1,
    "High Purity Ore": 2,
    "Nugget": 3,
    "Diamond": 4,
}


def actions_of(legal: list[Action], kind: str) -> list[Action]:
    return [a for a in legal if a.kind == kind]


def first_or_none(lst: list[Action]) -> Optional[Action]:
    return lst[0] if lst else None


def action_exists(legal: list[Action], kind: str) -> bool:
    return any(a.kind == kind for a in legal)


def first_action(legal: list[Action], kind: str) -> Optional[Action]:
    for a in legal:
        if a.kind == kind:
            return a
    return None


def pick_by_order(legal: list[Action], kinds: list[str]) -> Optional[Action]:
    for k in kinds:
        a = first_action(legal, k)
        if a is not None:
            return a
    return None


# ============================================================================
# Bots
# ============================================================================


class BaseBot:
    name = "BaseBot"
    buy_priority = (UPGRADE_INDUSTRIALIST, UPGRADE_MERCHANT)
    buy_reserve_pre = 600
    buy_reserve_post = 500

    def _ensure_debug(self, p: PlayerState) -> None:
        keys = (
            "mines",
            "smelts",
            "exchange_buys",
            "exchange_sells",
            "commerce_fulfilled",
            "commerce_actions_taken",
            "raise_capital",
            "upgrades_bought",
            "commerce_cards_seen",
            "commerce_cash_in",
            "commerce_cash_out",
            "commerce_gold_in",
            "commerce_gold_out",
            "gold_from_smelt",
            "gold_from_exchange_buy",
            "gold_from_commerce",
            "gold_from_cash_settlement_proxy",
        )
        for k in keys:
            if k not in p.bot_debug:
                p.bot_debug[k] = 0

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        return legal[0]

    def choose_followup_action(
        self, sim: "Simulator", pid: int, category: str, legal: list[Action], step_index: int
    ) -> Optional[Action]:
        return self.choose_main_action(sim, pid, legal)

    def choose_commerce_contract(
        self, sim: "Simulator", pid: int, fulfillable: list[CommerceContract]
    ) -> Optional[CommerceContract]:
        if not fulfillable:
            return None
        return fulfillable[0]

    def _try_buy_upgrade(self, sim: "Simulator", pid: int, upgrade: str) -> bool:
        try:
            sim.buy_upgrade(pid, upgrade, free=False)
            return True
        except IllegalActionError:
            return False

    def _try_sell_ore(self, sim: "Simulator", pid: int, cards: list[str]) -> bool:
        try:
            sim.sell_ore_cards(pid, cards)
            return True
        except IllegalActionError:
            return False

    def _try_buy_upgrade_target(self, sim: "Simulator", pid: int, upgrade: str, target: int = 1) -> bool:
        p = sim.s.players[pid]
        arch = canonical_upgrade(upgrade)
        cost = upgrade_cost_for(arch)
        if sim.upgrade_count(p, arch) >= target:
            return False
        if arch in p.bought_upgrade_types_turn:
            return False
        if sim.upgrade_supply_remaining(arch) <= 0:
            return False
        if p.cash < cost:
            return False
        return self._try_buy_upgrade(sim, pid, arch)

    def maybe_sell_junk_ore(self, sim: "Simulator", pid: int) -> None:
        p = sim.s.players[pid]
        junk = [c for c in p.ore_hand if c not in ORE_CARD_DEFS]
        if junk:
            self._try_sell_ore(sim, pid, junk)

    def maybe_buy_upgrades(self, sim: "Simulator", pid: int, reserve_cash: int) -> None:
        p = sim.s.players[pid]
        for u in self.buy_priority:
            arch = canonical_upgrade(u)
            cost = upgrade_cost_for(arch)
            if arch in p.bought_upgrade_types_turn:
                continue
            if sim.upgrade_supply_remaining(arch) <= 0:
                continue
            if p.cash - cost < reserve_cash:
                continue
            self._try_buy_upgrade(sim, pid, arch)

    def pre_main_secondary(self, sim: "Simulator", pid: int) -> None:
        self.maybe_sell_junk_ore(sim, pid)
        self.maybe_buy_upgrades(sim, pid, self.buy_reserve_pre)

    def post_main_secondary(self, sim: "Simulator", pid: int) -> None:
        self.maybe_buy_upgrades(sim, pid, self.buy_reserve_post)


class BalancedCoreBot(BaseBot):
    name = "Balanced"
    bias_kind = "NONE"  # {"NONE","MINE","COMMERCE","EXCHANGE","RAISE_CAPITAL"}
    buy_priority = (UPGRADE_INDUSTRIALIST, UPGRADE_MERCHANT)
    buy_reserve_pre = BOT_TUNABLES["BALANCED"]["upgrade_cash_reserve_pre"]
    buy_reserve_post = BOT_TUNABLES["BALANCED"]["upgrade_cash_reserve_post"]

    def contract_score(self, sim: "Simulator", c: CommerceContract) -> int:
        spot = sim.spot_price()
        score = 0
        for k, q in c.outputs:
            if k == "cash":
                score += q
            elif k == "gold":
                score += q * spot
            elif k == "ore_any":
                score += q * ORE_SALE_PRICE
            elif k == "diamond":
                score += q * (spot + 50)
        for k, q in c.inputs:
            if k == "cash":
                score -= q
            elif k == "gold":
                score -= q * spot
            elif k == "ore_any":
                score -= q * ORE_SALE_PRICE
            elif k == "diamond":
                score -= q * (spot + 50)
        return score

    def _top_commerce_implied_values(self, sim: "Simulator") -> tuple[Optional[float], Optional[float]]:
        """Return (implied_buy_price_per_gold, implied_sell_price_per_gold) from top contract."""
        if not sim.s.commerce_pile:
            return None, None
        c = sim.s.commerce_pile[0]
        cash_in = sum(q for k, q in c.inputs if k == "cash")
        gold_in = sum(q for k, q in c.inputs if k == "gold")
        cash_out = sum(q for k, q in c.outputs if k == "cash")
        gold_out = sum(q for k, q in c.outputs if k == "gold")
        implied_buy = (cash_in / gold_out) if (cash_in > 0 and gold_out > 0) else None
        implied_sell = (cash_out / gold_in) if (cash_out > 0 and gold_in > 0) else None
        return implied_buy, implied_sell

    def _choose_exchange_action(
        self,
        p: PlayerState,
        buy: list[Action],
        sell: list[Action],
        buy_fav: bool,
        sell_fav: bool,
    ) -> Optional[Action]:
        if sell_fav and sell:
            return sell[0]
        if buy_fav and buy:
            return buy[0]
        if sell and p.gold_hand > 0:
            return sell[0]
        if buy:
            return buy[0]
        return None

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        t = BOT_TUNABLES["BALANCED"]
        p = sim.s.players[pid]
        spot = sim.spot_price()

        commerce = actions_of(legal, "COMMERCE")
        sell = actions_of(legal, "EXCHANGE_SELL")
        smelt = actions_of(legal, "REFINE")
        buy = actions_of(legal, "EXCHANGE_BUY")
        mine = actions_of(legal, "MINE")
        raise_cap = actions_of(legal, "RAISE_CAPITAL")

        top_score = self.contract_score(sim, sim.s.commerce_pile[0]) if (commerce and sim.s.commerce_pile) else -10**9
        commerce_fav = bool(commerce and top_score >= t["commerce_min_score"])

        smelt_fav = False
        if smelt:
            ref = sim.refinable_cards(p)
            if ref:
                smelt_fav = (spot - ref[0][0]) >= t["smelt_margin_min"]

        implied_buy, implied_sell = self._top_commerce_implied_values(sim)
        margin = int(t["implied_value_margin"])
        buy_threshold = int(t["buy_spot_threshold"])
        sell_threshold = int(t["sell_spot_threshold"])
        if implied_buy is not None:
            buy_threshold = min(buy_threshold, int(implied_buy - margin))
        if implied_sell is not None:
            sell_threshold = max(sell_threshold, int(implied_sell + margin))

        buy_fav = bool(buy and p.cash >= t["buy_cash_min"] and spot <= buy_threshold)
        sell_fav = bool(sell and (spot >= sell_threshold or p.gold_hand >= t["sell_gold_inventory_threshold"]))
        mine_fav = bool(mine and len(p.ore_hand) < t["mine_ore_target"])
        raise_fav = bool(raise_cap and p.cash < t["raise_cash_threshold"])

        # Bias preference, only when alternatives are not clearly better.
        if self.bias_kind == "MINE":
            alt = commerce_fav or smelt_fav or buy_fav or sell_fav or raise_fav
            if mine and (mine_fav or len(p.ore_hand) < BOT_TUNABLES["BIAS"]["mine_prefer_when_ore_below"]) and not alt:
                return mine[0]
        elif self.bias_kind == "COMMERCE":
            alt = sell_fav or buy_fav or smelt_fav or raise_fav
            if commerce and commerce_fav and not alt:
                return commerce[0]
        elif self.bias_kind == "EXCHANGE":
            alt = commerce_fav or smelt_fav or raise_fav
            ex = self._choose_exchange_action(p, buy, sell, buy_fav, sell_fav)
            if ex is not None and not alt:
                return ex
        elif self.bias_kind == "RAISE_CAPITAL":
            alt = commerce_fav or smelt_fav or buy_fav or sell_fav or mine_fav
            if raise_cap and (p.cash < BOT_TUNABLES["BIAS"]["raise_prefer_cash_below"]) and not alt:
                return raise_cap[0]

        # Balanced baseline ordering.
        if sell_fav and sell:
            return sell[0]
        if commerce_fav and commerce:
            return commerce[0]
        if smelt_fav and smelt:
            return smelt[0]
        if buy_fav and buy:
            return buy[0]
        if mine_fav and mine:
            return mine[0]
        if raise_fav and raise_cap:
            return raise_cap[0]

        # Neutral fallback ordering.
        ex = self._choose_exchange_action(p, buy, sell, buy_fav=False, sell_fav=False)
        if ex is not None:
            return ex
        if commerce:
            return commerce[0]
        if smelt:
            return smelt[0]
        if mine:
            return mine[0]
        if raise_cap:
            return raise_cap[0]
        return legal[0]


class BalancedBot(BalancedCoreBot):
    name = "Balanced"
    bias_kind = "NONE"


class MineBiasBot(BalancedCoreBot):
    name = "MineBias"
    bias_kind = "MINE"


class CommerceBiasBot(BalancedCoreBot):
    name = "CommerceBias"
    bias_kind = "COMMERCE"


class ExchangeBiasBot(BalancedCoreBot):
    name = "ExchangeBias"
    bias_kind = "EXCHANGE"


class RaiseCapitalBiasBot(BalancedCoreBot):
    name = "RaiseCapitalBias"
    bias_kind = "RAISE_CAPITAL"


# Compatibility aliases for earlier UI options.
class MinerBot(MineBiasBot):
    name = "Miner"


class TraderBot(ExchangeBiasBot):
    name = "Trader"


class CommerceBot(CommerceBiasBot):
    name = "Commerce"


class UltimateRationalBot(BaseBot):
    name = "UltimateRational"
    buy_priority = (UPGRADE_MERCHANT, UPGRADE_INDUSTRIALIST)
    buy_reserve_pre = int(BOT_TUNABLES["ULTIMATE_RATIONAL"]["upgrade_reserve_pre"])
    buy_reserve_post = int(BOT_TUNABLES["ULTIMATE_RATIONAL"]["upgrade_reserve_post"])

    def _phase(self, sim: "Simulator") -> str:
        return sim.phase()

    def _phase_drift(self, sim: "Simulator") -> float:
        cfg = BOT_TUNABLES["ULTIMATE_RATIONAL"]["phase_drift_steps"]
        return float(cfg.get(self._phase(sim), 0.0))

    def _expected_spot(self, sim: "Simulator", rounds: int) -> float:
        if rounds <= 0:
            return float(sim.spot_price())
        idx = float(sim.s.spot_idx) + self._phase_drift(sim) * float(rounds)
        idx = max(0.0, min(float(len(TRACK_LEVELS) - 1), idx))
        lo = int(idx)
        hi = min(lo + 1, len(TRACK_LEVELS) - 1)
        frac = idx - float(lo)
        return float(TRACK_LEVELS[lo]) * (1.0 - frac) + float(TRACK_LEVELS[hi]) * frac

    def _liquidity_buffer(self) -> int:
        return int(BOT_TUNABLES["ULTIMATE_RATIONAL"]["liquidity_buffer"])

    def _estimate_card_value(self, sim: "Simulator", card: str) -> float:
        cfg = BOT_TUNABLES["ULTIMATE_RATIONAL"]
        future_spot = self._expected_spot(sim, int(cfg["horizon_rounds"]))
        if card == "Diamond":
            return float(cfg["diamond_shadow_base"])
        info = ORE_CARD_DEFS.get(card)
        if not info:
            return 0.0
        if info.get("refinable", False):
            return max(0.0, future_spot - float(info["refine_cost"]))
        return 0.0

    def _expected_draw_ore_value(self, sim: "Simulator") -> float:
        if not sim.s.ore_deck:
            return 0.0
        total = 0.0
        for c in sim.s.ore_deck:
            total += self._estimate_card_value(sim, c)
        return total / float(len(sim.s.ore_deck))

    def _top_contract(self, sim: "Simulator") -> Optional[CommerceContract]:
        if not sim.s.commerce_pile:
            return None
        return sim.s.commerce_pile[0]

    def _contract_flows(self, c: CommerceContract) -> dict[str, int]:
        out = {
            "cash_in": 0,
            "cash_out": 0,
            "gold_in": 0,
            "gold_out": 0,
            "ore_in": 0,
            "ore_out": 0,
            "diamond_in": 0,
            "diamond_out": 0,
        }
        for k, q in c.inputs:
            if k == "cash":
                out["cash_in"] += q
            elif k == "gold":
                out["gold_in"] += q
            elif k == "ore_any":
                out["ore_in"] += q
            elif k == "diamond":
                out["diamond_in"] += q
        for k, q in c.outputs:
            if k == "cash":
                out["cash_out"] += q
            elif k == "gold":
                out["gold_out"] += q
            elif k == "ore_any":
                out["ore_out"] += q
            elif k == "diamond":
                out["diamond_out"] += q
        return out

    def _implied_prices(self, c: Optional[CommerceContract]) -> tuple[Optional[float], Optional[float]]:
        if c is None:
            return None, None
        f = self._contract_flows(c)
        implied_buy = (f["cash_in"] / f["gold_out"]) if (f["cash_in"] > 0 and f["gold_out"] > 0) else None
        implied_sell = (f["cash_out"] / f["gold_in"]) if (f["cash_out"] > 0 and f["gold_in"] > 0) else None
        return implied_buy, implied_sell

    def _is_underpriced_acquisition_contract(self, sim: "Simulator", c: Optional[CommerceContract]) -> bool:
        if c is None:
            return False
        implied_buy, _ = self._implied_prices(c)
        if implied_buy is None:
            return False
        cfg = BOT_TUNABLES["ULTIMATE_RATIONAL"]
        return implied_buy <= float(sim.spot_price()) - float(cfg["underpriced_commerce_discount"])

    def _phase_price_tie_breakers(
        self, sim: "Simulator", p: PlayerState, action: Action, base_score: float
    ) -> float:
        cfg = BOT_TUNABLES["ULTIMATE_RATIONAL"]
        phase = self._phase(sim)
        spot = sim.spot_price()
        c = self._top_contract(sim)
        flows = self._contract_flows(c) if c is not None else None
        underpriced_commerce = self._is_underpriced_acquisition_contract(sim, c)

        is_sell = action.kind == "EXCHANGE_SELL"
        is_acquire = action.kind in ("MINE", "REFINE", "EXCHANGE_BUY")
        if action.kind == "COMMERCE" and flows is not None:
            if flows["gold_in"] > flows["gold_out"]:
                is_sell = True
            if flows["gold_out"] > flows["gold_in"]:
                is_acquire = True

        score = base_score

        # Hard tie-breaker 1: in EARLY/LATE at low spot, avoid selling unless liquidity stressed.
        if phase in ("EARLY", "LATE") and spot <= 300 and is_sell:
            if p.cash >= self._liquidity_buffer():
                score -= float(cfg["sell_penalty_low_spot"])
            else:
                score -= float(cfg["sell_penalty_low_spot"]) * 0.35

        # Hard tie-breaker 2: in BEAR or very high spot, avoid acquisition unless clearly underpriced.
        if (phase == "BEAR" or spot >= 500) and is_acquire and not (
            action.kind == "COMMERCE" and underpriced_commerce
        ):
            penalty = float(cfg["acquire_penalty_bear"] if phase == "BEAR" else cfg["acquire_penalty_high_spot"])
            score -= penalty

        return score

    def _liquidity_adjustment(self, post_cash: float, raw_score: float) -> float:
        cfg = BOT_TUNABLES["ULTIMATE_RATIONAL"]
        need = float(self._liquidity_buffer()) - post_cash
        if need <= 0:
            return raw_score
        # Do not penalize if action is very compelling.
        if raw_score >= 260.0:
            return raw_score
        return raw_score - need * float(cfg["liquidity_penalty_per_dollar"])

    def _estimate_action_value(self, sim: "Simulator", pid: int, action: Action) -> float:
        cfg = BOT_TUNABLES["ULTIMATE_RATIONAL"]
        p = sim.s.players[pid]
        spot = float(sim.spot_price())
        horizon = int(cfg["horizon_rounds"])
        future_spot = self._expected_spot(sim, horizon)
        future_w = float(cfg["future_weight"])
        phase = self._phase(sim)

        cash = float(p.cash)
        gold = float(p.gold_hand)
        score = 0.0
        post_cash = cash

        if action.kind == "MINE":
            draw_ev = self._expected_draw_ore_value(sim)
            scarcity = 1.0 - (len(sim.s.ore_deck) / float(max(1, ORE_DECK_SIZE)))
            score = draw_ev + 25.0 * scarcity
            post_cash = cash

        elif action.kind == "REFINE":
            ref = sim.refinable_cards(p)
            if not ref:
                return -1e9
            cash_left = int(p.cash)
            smelt_count = 0
            cost_total = 0.0
            for cost, _idx, _name in ref:
                if cost > cash_left:
                    continue
                cash_left -= int(cost)
                cost_total += float(cost)
                smelt_count += 1
                if smelt_count >= SMELT_CAPACITY_BASE:
                    break
            if smelt_count <= 0:
                return -1e9
            delivered = min(smelt_count, sim.s.gold_supply_remaining)
            score = (spot * float(smelt_count)) - cost_total
            if delivered > 0:
                score += future_w * max(0.0, future_spot - spot) * float(delivered)
            post_cash = float(cash_left)

        elif action.kind == "EXCHANGE_BUY":
            q = 1
            next_idx = min(len(TRACK_LEVELS) - 1, sim.s.spot_idx + 1)
            next_spot = float(TRACK_LEVELS[next_idx])
            delivered = float(min(q, sim.s.public_gold_pool))
            if delivered <= 0:
                return -1e9
            pay = (spot + float(EXCHANGE_BUY_FEE)) * float(q)
            cash_delta = -pay
            # Mark-to-market impact from post-action spot on held gold.
            immediate = cash_delta + (gold + delivered) * (next_spot - spot)
            carry = future_w * max(0.0, future_spot - next_spot) * (gold + delivered)
            score = immediate + carry
            post_cash = cash + cash_delta

        elif action.kind == "EXCHANGE_SELL":
            q = 1
            if p.gold_hand < q:
                return -1e9
            next_idx = max(0, sim.s.spot_idx - 1)
            next_spot = float(TRACK_LEVELS[next_idx])
            revenue = max(0.0, spot - float(EXCHANGE_SELL_FEE)) * float(q)
            immediate = revenue + (gold - float(q)) * (next_spot - spot)
            avoid_loss = future_w * max(0.0, next_spot - future_spot)
            score = immediate + avoid_loss
            post_cash = cash + revenue

        elif action.kind == "COMMERCE":
            c = self._top_contract(sim)
            if c is None:
                return -1e9
            f = self._contract_flows(c)
            gold_out_delivered = min(f["gold_out"], sim.s.public_gold_pool)
            gold_out_missing = f["gold_out"] - gold_out_delivered
            cash_delta = float(f["cash_out"] - f["cash_in"] + gold_out_missing * int(spot))
            gold_delta = float(gold_out_delivered - f["gold_in"])
            immediate = cash_delta + gold_delta * spot + float(COMMERCE_HOLD_ENDGAME_BONUS)
            ore_shadow = float(cfg["ore_shadow_base"])
            diamond_shadow = float(cfg["diamond_shadow_base"])
            opp = (
                -float(f["ore_in"]) * ore_shadow
                - float(f["diamond_in"]) * diamond_shadow
                + float(f["ore_out"]) * ore_shadow
                + float(f["diamond_out"]) * diamond_shadow
            )
            carry = future_w * max(0.0, future_spot - spot) * max(0.0, gold_delta)
            score = immediate + opp + carry
            post_cash = cash + cash_delta

        elif action.kind == "RAISE_CAPITAL":
            # Treated as robust fallback liquidity, not automatic best line every turn.
            score = float(RAISE_CAPITAL_CASH) * 0.70
            post_cash = cash + float(RAISE_CAPITAL_CASH)
            if post_cash < float(self._liquidity_buffer()):
                score += 45.0
            if phase == "BEAR":
                score += 20.0

        else:
            return -1e9

        score = self._phase_price_tie_breakers(sim, p, action, score)
        score = self._liquidity_adjustment(post_cash, score)
        return score

    def _best_trade_value(self, sim: "Simulator", pid: int) -> float:
        p = sim.s.players[pid]
        legal = sim.legal_main_actions(pid)
        trade_actions = [a for a in legal if sim.action_category(a.kind) == "TRADE"]
        if not trade_actions:
            return 0.0
        vals = [self._estimate_action_value(sim, pid, a) for a in trade_actions]
        vals.sort(reverse=True)
        best = vals[0]
        second = vals[1] if len(vals) > 1 else 0.0
        # Merchant gives an extra TRADE action, so marginal gain is second-best trade value.
        return max(0.0, second if p.upgrades.get(UPGRADE_MERCHANT, 0) > 0 else best * 0.55)

    def _best_produce_value(self, sim: "Simulator", pid: int) -> float:
        legal = sim.legal_main_actions(pid)
        prod = [a for a in legal if sim.action_category(a.kind) == "PRODUCE"]
        if not prod:
            return 0.0
        return max(self._estimate_action_value(sim, pid, a) for a in prod)

    def _estimate_upgrade_roi(self, sim: "Simulator", pid: int, upgrade: str) -> float:
        cfg = BOT_TUNABLES["ULTIMATE_RATIONAL"]
        p = sim.s.players[pid]
        rounds_left = max(0, ROUND_TOTAL - sim.s.round_index)
        phase = self._phase(sim)
        if rounds_left <= 0:
            return -1e9

        if upgrade == UPGRADE_INDUSTRIALIST:
            upgrade_cost = float(upgrade_cost_for(UPGRADE_INDUSTRIALIST))
            if rounds_left < int(cfg["industrialist_min_rounds_left"]):
                return -1e9
            ore_thickness = len(sim.s.ore_deck) / float(max(1, ORE_DECK_SIZE))
            if ore_thickness < 0.25:
                return -1e9
            ratio = float(cfg["phase_produce_turn_ratio"].get(phase, 0.5))
            expected_produce_turns = rounds_left * ratio
            extra_value = self._best_produce_value(sim, pid)
            roi = expected_produce_turns * extra_value - upgrade_cost
            return roi - float(cfg["industrialist_roi_margin"])

        if upgrade == UPGRADE_MERCHANT:
            upgrade_cost = float(upgrade_cost_for(UPGRADE_MERCHANT))
            if rounds_left < int(cfg["merchant_min_rounds_left"]):
                return -1e9
            ratio = float(cfg["phase_trade_turn_ratio"].get(phase, 0.5))
            expected_trade_turns = rounds_left * ratio
            extra_trade = self._best_trade_value(sim, pid)
            arb_bonus = 0.0
            c = self._top_contract(sim)
            implied_buy, implied_sell = self._implied_prices(c)
            if implied_buy is not None and implied_buy < sim.spot_price():
                arb_bonus += float(sim.spot_price() - implied_buy) * 0.35
            if implied_sell is not None and implied_sell > sim.spot_price():
                arb_bonus += float(implied_sell - sim.spot_price()) * 0.35
            roi = expected_trade_turns * extra_trade + arb_bonus - upgrade_cost
            return roi - float(cfg["merchant_roi_margin"])

        return -1e9

    def maybe_buy_upgrades(self, sim: "Simulator", pid: int, reserve_cash: int) -> None:
        p = sim.s.players[pid]
        candidates: list[tuple[float, str]] = []
        for u in (UPGRADE_INDUSTRIALIST, UPGRADE_MERCHANT):
            cost = upgrade_cost_for(u)
            if u in p.bought_upgrade_types_turn:
                continue
            if sim.upgrade_supply_remaining(u) <= 0:
                continue
            if p.cash - cost < reserve_cash:
                continue
            roi = self._estimate_upgrade_roi(sim, pid, u)
            if roi > 0:
                candidates.append((roi, u))
        candidates.sort(reverse=True)
        for _roi, u in candidates:
            cost = upgrade_cost_for(u)
            if p.cash - cost < reserve_cash:
                break
            self._try_buy_upgrade(sim, pid, u)

    def pre_main_secondary(self, sim: "Simulator", pid: int) -> None:
        self.maybe_sell_junk_ore(sim, pid)
        self.maybe_buy_upgrades(sim, pid, self.buy_reserve_pre)

    def post_main_secondary(self, sim: "Simulator", pid: int) -> None:
        self.maybe_buy_upgrades(sim, pid, self.buy_reserve_post)

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        scored = [(self._estimate_action_value(sim, pid, a), a) for a in legal]
        scored.sort(key=lambda x: x[0], reverse=True)
        best_score, best_action = scored[0]
        phase = self._phase(sim)
        spot = sim.spot_price()

        # Hard tie-break: EARLY/LATE should prefer accumulation/commerce over pure grant if close.
        if phase in ("EARLY", "LATE") and best_action.kind == "RAISE_CAPITAL":
            accum = [x for x in scored if x[1].kind in ("MINE", "REFINE", "EXCHANGE_BUY", "COMMERCE")]
            if accum:
                acc_sc, acc_act = accum[0]
                if acc_sc >= best_score - 70.0:
                    best_score, best_action = acc_sc, acc_act

        # Hard tie-break: BEAR or very high spot should prefer liquidation if close.
        if phase == "BEAR" or spot >= 500:
            liquidation = []
            for sc, act in scored:
                if act.kind == "EXCHANGE_SELL":
                    liquidation.append((sc, act))
                elif act.kind == "COMMERCE":
                    c = self._top_contract(sim)
                    if c is not None:
                        f = self._contract_flows(c)
                        if f["gold_in"] > f["gold_out"] and f["cash_out"] > 0:
                            liquidation.append((sc, act))
            if liquidation:
                liq_sc, liq_act = liquidation[0]
                if liq_sc >= best_score - 40.0:
                    best_score, best_action = liq_sc, liq_act

        # Fallback behavior when nothing rates as profitable.
        if best_score < 0:
            raise_actions = actions_of(legal, "RAISE_CAPITAL")
            mine_actions = actions_of(legal, "MINE")
            floor = float(BOT_TUNABLES["ULTIMATE_RATIONAL"]["raise_capital_fallback_floor"])
            if raise_actions and (best_score < -floor or not mine_actions or self._phase(sim) == "BEAR"):
                return raise_actions[0]
            if mine_actions:
                return mine_actions[0]
        return best_action

    def choose_followup_action(
        self, sim: "Simulator", pid: int, category: str, legal: list[Action], step_index: int
    ) -> Optional[Action]:
        if not legal:
            return None
        scored = [(self._estimate_action_value(sim, pid, a), a) for a in legal]
        scored.sort(key=lambda x: x[0], reverse=True)
        return scored[0][1]


class StrategyBotBase(BaseBot):
    buy_i_target = 0
    buy_m_target = 0

    def pre_main_secondary(self, sim: "Simulator", pid: int) -> None:
        p = sim.s.players[pid]
        if self.buy_i_target > 0:
            if sim.upgrade_count(p, UPGRADE_INDUSTRIALIST) < self.buy_i_target:
                self._try_buy_upgrade_target(sim, pid, UPGRADE_INDUSTRIALIST, self.buy_i_target)
        if self.buy_m_target > 0:
            if sim.upgrade_count(p, UPGRADE_MERCHANT) < self.buy_m_target:
                self._try_buy_upgrade_target(sim, pid, UPGRADE_MERCHANT, self.buy_m_target)


class MineSellBot(StrategyBotBase):
    name = "MineSell"
    buy_i_target = UPGRADE_SUPPLY_PER_TYPE

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        return pick_by_order(legal, ["MINE", "RAISE_CAPITAL"]) or legal[0]

    def post_main_secondary(self, sim: "Simulator", pid: int) -> None:
        p = sim.s.players[pid]
        if p.ore_hand:
            self._try_sell_ore(sim, pid, list(p.ore_hand))
        super().post_main_secondary(sim, pid)


class HoarderExchangeBot(StrategyBotBase):
    name = "HoarderExchange"
    buy_m_target = UPGRADE_SUPPLY_PER_TYPE

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        return pick_by_order(legal, ["EXCHANGE_BUY", "MINE", "REFINE", "RAISE_CAPITAL"]) or legal[0]


class CommerceExchangeBot(StrategyBotBase):
    name = "CommerceExchange"
    buy_m_target = UPGRADE_SUPPLY_PER_TYPE

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        return pick_by_order(legal, ["COMMERCE", "EXCHANGE_BUY", "MINE", "RAISE_CAPITAL"]) or legal[0]


class MineFirstExchangeBot(StrategyBotBase):
    name = "MineFirstExchange"
    buy_i_target = 1

    def __init__(self):
        super().__init__()
        self.stage = 0

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        p = sim.s.players[pid]
        if self.stage == 0:
            a = first_action(legal, "MINE")
            if a is not None:
                return a
            self.stage = 1
        if self.stage == 1:
            if sim.upgrade_count(p, UPGRADE_INDUSTRIALIST) < 1:
                a = first_action(legal, "RAISE_CAPITAL")
                if a is not None:
                    return a
            self.stage = 2
        if self.stage == 2:
            a = first_action(legal, "REFINE")
            if a is not None:
                return a
            self.stage = 3
        if self.stage >= 3:
            a = first_action(legal, "EXCHANGE_SELL")
            if a is not None:
                return a
            a = first_action(legal, "RAISE_CAPITAL")
            if a is not None:
                return a
        return legal[0]


class MineFirstCommerceBot(StrategyBotBase):
    name = "MineFirstCommerce"
    buy_i_target = 1

    def __init__(self):
        super().__init__()
        self.stage = 0

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        p = sim.s.players[pid]
        if self.stage == 0:
            a = first_action(legal, "MINE")
            if a is not None:
                return a
            self.stage = 1
        if self.stage == 1:
            if sim.upgrade_count(p, UPGRADE_INDUSTRIALIST) < 1:
                a = first_action(legal, "RAISE_CAPITAL")
                if a is not None:
                    return a
            self.stage = 2
        if self.stage == 2:
            a = first_action(legal, "REFINE")
            if a is not None:
                return a
            self.stage = 3
        if self.stage >= 3:
            a = first_action(legal, "COMMERCE")
            if a is not None:
                return a
            a = first_action(legal, "EXCHANGE_SELL")
            if a is not None:
                return a
            a = first_action(legal, "RAISE_CAPITAL")
            if a is not None:
                return a
        return legal[0]


class HoarderMineBot(StrategyBotBase):
    name = "HoarderMine"

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        return pick_by_order(legal, ["MINE", "REFINE", "EXCHANGE_BUY", "RAISE_CAPITAL"]) or legal[0]


class IndustrialistMineFirstExchangeBot(MineFirstExchangeBot):
    name = "IndustrialistMineFirstExchange"
    buy_i_target = 1

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        p = sim.s.players[pid]
        if sim.upgrade_count(p, UPGRADE_INDUSTRIALIST) < 1:
            a = first_action(legal, "RAISE_CAPITAL")
            if a is not None:
                return a
        return super().choose_main_action(sim, pid, legal)


class MerchantCommerceExchangeBot(CommerceExchangeBot):
    name = "MerchantCommerceExchange"
    buy_m_target = 1

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        p = sim.s.players[pid]
        if sim.upgrade_count(p, UPGRADE_MERCHANT) < 1:
            a = first_action(legal, "RAISE_CAPITAL")
            if a is not None:
                return a
        return super().choose_main_action(sim, pid, legal)


class IndustrialistMineFirstCommerceBot(MineFirstCommerceBot):
    name = "IndustrialistMineFirstCommerce"
    buy_i_target = 1

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        p = sim.s.players[pid]
        if sim.upgrade_count(p, UPGRADE_INDUSTRIALIST) < 1:
            a = first_action(legal, "RAISE_CAPITAL")
            if a is not None:
                return a
        return super().choose_main_action(sim, pid, legal)


class MeanReversionTraderBot(StrategyBotBase):
    name = "MeanReversionTrader"
    buy_threshold = 100
    hold_values: tuple[int, ...] = ()
    sell_threshold = 300

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        spot = sim.spot_price()
        if spot <= self.buy_threshold:
            a = first_action(legal, "EXCHANGE_BUY")
            if a is not None:
                return a
        if spot >= self.sell_threshold:
            a = first_action(legal, "EXCHANGE_SELL")
            if a is not None:
                return a
        if spot in self.hold_values:
            a = first_action(legal, "RAISE_CAPITAL")
            if a is not None:
                return a
        return first_action(legal, "RAISE_CAPITAL") or legal[0]


class MeanReversionTrader200350Bot(MeanReversionTraderBot):
    name = "MeanReversionTrader200350"
    buy_threshold = 200
    hold_values = (250, 300)
    sell_threshold = 350


class MeanReversionTrader100300Bot(MeanReversionTraderBot):
    name = "MeanReversionTrader100300"
    buy_threshold = 100
    hold_values = (150, 200)
    sell_threshold = 250


class MeanReversionTrader300500Bot(MeanReversionTraderBot):
    name = "MeanReversionTrader300500"
    buy_threshold = 300
    hold_values = (350, 400)
    sell_threshold = 500


class MeanReversionTrader400750Bot(MeanReversionTraderBot):
    name = "MeanReversionTrader400750"
    buy_threshold = 400
    hold_values = (500, 600)
    sell_threshold = 750


class OpportunistEVBot(StrategyBotBase):
    name = "OpportunistEV"
    buy_m_target = 1

    def _ore_value(self, sim: "Simulator", card: str) -> float:
        info = ORE_CARD_DEFS.get(card)
        if not info:
            return 0.0
        if card == "Diamond":
            return 120.0
        return max(0.0, float(sim.spot_price()) - float(info["refine_cost"]))

    def _contract_value(self, sim: "Simulator", c: CommerceContract) -> float:
        spot = float(sim.spot_price())
        v = float(COMMERCE_HOLD_ENDGAME_BONUS)
        for k, q in c.outputs:
            if k == "cash":
                v += q
            elif k == "gold":
                v += q * spot
            elif k == "ore_any":
                v += q * 55.0
            elif k == "diamond":
                v += q * 120.0
        for k, q in c.inputs:
            if k == "cash":
                v -= q
            elif k == "gold":
                v -= q * spot
            elif k == "ore_any":
                v -= q * 55.0
            elif k == "diamond":
                v -= q * 120.0
        return v

    def _value(self, sim: "Simulator", pid: int, a: Action) -> float:
        p = sim.s.players[pid]
        spot = float(sim.spot_price())
        if a.kind == "MINE":
            if not sim.s.ore_deck:
                return -1e9
            total = sum(self._ore_value(sim, c) for c in sim.s.ore_deck)
            return total / float(max(1, len(sim.s.ore_deck)))
        if a.kind == "REFINE":
            ref = sim.refinable_cards(p)
            if not ref:
                return -1e9
            cost, _idx, _card = ref[0]
            return spot - float(cost)
        if a.kind == "EXCHANGE_BUY":
            return -float(EXCHANGE_BUY_FEE)
        if a.kind == "EXCHANGE_SELL":
            return max(0.0, spot - float(EXCHANGE_SELL_FEE))
        if a.kind == "COMMERCE":
            c = sim.s.commerce_pile[0] if sim.s.commerce_pile else None
            return self._contract_value(sim, c) if c is not None else -1e9
        if a.kind == "RAISE_CAPITAL":
            return float(RAISE_CAPITAL_CASH)
        return -1e9

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        scored = [(self._value(sim, pid, a), a) for a in legal]
        scored.sort(key=lambda x: x[0], reverse=True)
        return scored[0][1]


class FundamentalistArbBot(StrategyBotBase):
    name = "FundamentalistArb"
    buy_m_target = 1

    def _implied_buy_sell(self, c: Optional[CommerceContract]) -> tuple[Optional[float], Optional[float]]:
        if c is None:
            return None, None
        cash_in = sum(q for k, q in c.inputs if k == "cash")
        gold_out = sum(q for k, q in c.outputs if k == "gold")
        cash_out = sum(q for k, q in c.outputs if k == "cash")
        gold_in = sum(q for k, q in c.inputs if k == "gold")
        buy_p = (cash_in / gold_out) if (cash_in > 0 and gold_out > 0) else None
        sell_p = (cash_out / gold_in) if (cash_out > 0 and gold_in > 0) else None
        return buy_p, sell_p

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        p = sim.s.players[pid]
        spot = sim.spot_price()
        top = sim.s.commerce_pile[0] if sim.s.commerce_pile else None
        buy_p, sell_p = self._implied_buy_sell(top)

        if action_exists(legal, "COMMERCE") and top is not None:
            if (buy_p is not None and buy_p < spot) or (sell_p is not None and sell_p > spot):
                return first_action(legal, "COMMERCE") or legal[0]
            if any(k == "ore_any" for k, _q in top.inputs) and len(p.ore_hand) >= 2:
                return first_action(legal, "COMMERCE") or legal[0]

        if action_exists(legal, "EXCHANGE_SELL"):
            if sell_p is None and spot >= 350:
                return first_action(legal, "EXCHANGE_SELL") or legal[0]
            if sell_p is not None and spot >= sell_p:
                return first_action(legal, "EXCHANGE_SELL") or legal[0]

        if action_exists(legal, "EXCHANGE_BUY"):
            if buy_p is None and spot <= 200:
                return first_action(legal, "EXCHANGE_BUY") or legal[0]
            if buy_p is not None and spot <= buy_p:
                return first_action(legal, "EXCHANGE_BUY") or legal[0]

        if action_exists(legal, "REFINE"):
            ref = sim.refinable_cards(p)
            if ref and (spot - ref[0][0]) > 0:
                return first_action(legal, "REFINE") or legal[0]
        if action_exists(legal, "MINE"):
            return first_action(legal, "MINE") or legal[0]
        return first_action(legal, "RAISE_CAPITAL") or legal[0]


class FrontRunnerBot(StrategyBotBase):
    name = "FrontRunner"
    buy_m_target = 1

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        p = sim.s.players[pid]
        opp_gold = sum(op.gold_hand for op in sim.s.players if op.pid != pid)
        spot = sim.spot_price()
        if opp_gold >= 8 and action_exists(legal, "EXCHANGE_SELL") and p.gold_hand > 0:
            return first_action(legal, "EXCHANGE_SELL") or legal[0]
        if opp_gold <= 3 and action_exists(legal, "EXCHANGE_BUY") and spot <= 300:
            return first_action(legal, "EXCHANGE_BUY") or legal[0]
        if action_exists(legal, "COMMERCE"):
            return first_action(legal, "COMMERCE") or legal[0]
        if action_exists(legal, "REFINE"):
            return first_action(legal, "REFINE") or legal[0]
        if action_exists(legal, "MINE"):
            return first_action(legal, "MINE") or legal[0]
        return first_action(legal, "RAISE_CAPITAL") or legal[0]


class ScarcityRegimeBot(StrategyBotBase):
    name = "ScarcityRegime"
    buy_i_target = 1
    buy_m_target = 1

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        ore_ratio = len(sim.s.ore_deck) / float(max(1, ORE_DECK_SIZE))
        gold_ratio = sim.s.public_gold_pool / float(max(1, GOLD_SUPPLY_TOTAL))
        commerce_left = len(sim.s.commerce_pile) + sum(len(sim.s.phase_decks[p]) for p in ("EARLY", "LATE", "BEAR"))
        if ore_ratio < 0.2:
            return pick_by_order(legal, ["COMMERCE", "EXCHANGE_BUY", "EXCHANGE_SELL", "RAISE_CAPITAL"]) or legal[0]
        if gold_ratio < 0.2:
            return pick_by_order(legal, ["EXCHANGE_SELL", "COMMERCE", "RAISE_CAPITAL", "MINE"]) or legal[0]
        if commerce_left < 8:
            return pick_by_order(legal, ["REFINE", "MINE", "EXCHANGE_SELL", "RAISE_CAPITAL"]) or legal[0]
        return pick_by_order(legal, ["COMMERCE", "REFINE", "MINE", "EXCHANGE_BUY", "RAISE_CAPITAL"]) or legal[0]


class UpgradeROIBot(UltimateRationalBot):
    name = "UpgradeROI"


class UpgradeROI_v1(UpgradeROIBot):
    """Anti-Merchant: require large arb gap before buying Merchant; lean Industrialist."""

    name = "UpgradeROI_v1"
    buy_priority = (UPGRADE_INDUSTRIALIST, UPGRADE_MERCHANT)

    def _estimate_upgrade_roi(self, sim: "Simulator", pid: int, upgrade: str) -> float:
        roi = super()._estimate_upgrade_roi(sim, pid, upgrade)
        if upgrade == UPGRADE_INDUSTRIALIST:
            return roi + 90.0
        if upgrade == UPGRADE_MERCHANT:
            c = self._top_contract(sim)
            implied_buy, implied_sell = self._implied_prices(c)
            spot = float(sim.spot_price())
            arb_gap = 0.0
            if implied_buy is not None and implied_sell is not None:
                arb_gap = abs(implied_sell - implied_buy)
            elif implied_buy is not None:
                arb_gap = abs(spot - implied_buy)
            elif implied_sell is not None:
                arb_gap = abs(implied_sell - spot)
            if arb_gap < 220.0:
                return -1e9
            return roi - 120.0
        return roi


class UpgradeROI_v2(UpgradeROIBot):
    """Commerce-first variant."""

    name = "UpgradeROI_v2"

    def _estimate_action_value(self, sim: "Simulator", pid: int, action: Action) -> float:
        score = super()._estimate_action_value(sim, pid, action)
        if action.kind != "COMMERCE":
            return score
        c = self._top_contract(sim)
        if c is None:
            return score
        f = self._contract_flows(c)
        bonus = 80.0
        implied_buy, implied_sell = self._implied_prices(c)
        spot = float(sim.spot_price())
        if implied_buy is not None and implied_buy < spot:
            bonus += 100.0
        if implied_sell is not None and implied_sell > spot:
            bonus += 100.0
        if f["ore_in"] > 0 and f["gold_out"] > 0:
            bonus += 60.0
        if f["diamond_in"] > 0 and f["gold_out"] > 0:
            bonus += 80.0
        return score + bonus


class UpgradeROI_v3(UpgradeROIBot):
    """Price-impact aware variant."""

    name = "UpgradeROI_v3"

    def _estimate_action_value(self, sim: "Simulator", pid: int, action: Action) -> float:
        p = sim.s.players[pid]
        score = super()._estimate_action_value(sim, pid, action)
        if action.kind == "EXCHANGE_BUY":
            # Buying lifts spot and can hurt continued accumulation when already long.
            score -= 16.0 * float(max(0, p.gold_hand - 1))
        elif action.kind == "EXCHANGE_SELL":
            # Selling drops spot and hurts remaining inventory mark-to-market.
            score -= 28.0 * float(max(0, p.gold_hand - 1))
            if p.gold_hand == 1:
                score += 30.0
        return score


class UpgradeROI_v4(UpgradeROIBot):
    """Scarcity sniper: front-load gold accumulation as ore dwindles."""

    name = "UpgradeROI_v4"

    def _estimate_action_value(self, sim: "Simulator", pid: int, action: Action) -> float:
        score = super()._estimate_action_value(sim, pid, action)
        ore_ratio = len(sim.s.ore_deck) / float(max(1, ORE_DECK_SIZE))
        phase = sim.phase()
        spot = sim.spot_price()
        if ore_ratio < 0.40 and phase in ("EARLY", "LATE"):
            if action.kind == "EXCHANGE_BUY" and spot <= 500:
                score += 160.0
            elif action.kind == "COMMERCE":
                c = self._top_contract(sim)
                if c is not None:
                    f = self._contract_flows(c)
                    if f["gold_out"] > f["gold_in"]:
                        score += 130.0
            elif action.kind == "EXCHANGE_SELL":
                score -= 150.0
        if phase == "LATE" and action.kind == "EXCHANGE_SELL":
            score -= 70.0
        return score


class UpgradeROI_v4_Competitor(UpgradeROI_v3):
    """
    Lean counter to v4:
    inherits the stronger price-impact-aware policy (v3), which has
    been more robust than scarcity-hoarding in current Gold Rush settings.
    """

    name = "UpgradeROI_v4_Competitor"


class _PhaseLockedUpgradeROIv4(UpgradeROI_v4):
    """
    Phase-locked wrapper for Gold Rush testing:
    - Active phases: behaves exactly like UpgradeROI_v4.
    - Inactive phases: only takes RAISE_CAPITAL and no follow-up actions.
    """

    ACTIVE_PHASES: frozenset[str] = frozenset()

    def _is_active_phase(self, sim: "Simulator") -> bool:
        return sim.phase() in self.ACTIVE_PHASES

    def pre_main_secondary(self, sim: "Simulator", pid: int) -> None:
        if self._is_active_phase(sim):
            super().pre_main_secondary(sim, pid)

    def post_main_secondary(self, sim: "Simulator", pid: int) -> None:
        if self._is_active_phase(sim):
            super().post_main_secondary(sim, pid)

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        if self._is_active_phase(sim):
            return super().choose_main_action(sim, pid, legal)
        for a in legal:
            if a.kind == "RAISE_CAPITAL":
                return a
        return legal[0]

    def choose_followup_action(
        self, sim: "Simulator", pid: int, category: str, legal: list[Action], step_index: int
    ) -> Optional[Action]:
        if self._is_active_phase(sim):
            return super().choose_followup_action(sim, pid, category, legal, step_index)
        return None


class GoldRushEarly(_PhaseLockedUpgradeROIv4):
    name = "GoldRushEarly"
    ACTIVE_PHASES = frozenset({"EARLY"})


class GoldRushLate(_PhaseLockedUpgradeROIv4):
    name = "GoldRushLate"
    ACTIVE_PHASES = frozenset({"LATE"})


class GoldRushBear(_PhaseLockedUpgradeROIv4):
    name = "GoldRushBear"
    ACTIVE_PHASES = frozenset({"BEAR"})


class GoldRushEarlyLate(_PhaseLockedUpgradeROIv4):
    name = "GoldRushEarlyLate"
    ACTIVE_PHASES = frozenset({"EARLY", "LATE"})


class GoldRushEarlyBear(_PhaseLockedUpgradeROIv4):
    name = "GoldRushEarlyBear"
    ACTIVE_PHASES = frozenset({"EARLY", "BEAR"})


class GoldRushLateBear(_PhaseLockedUpgradeROIv4):
    name = "GoldRushLateBear"
    ACTIVE_PHASES = frozenset({"LATE", "BEAR"})


class UpgradeROI_v5(UpgradeROIBot):
    """Endgame liquidator."""

    name = "UpgradeROI_v5"

    def _estimate_action_value(self, sim: "Simulator", pid: int, action: Action) -> float:
        score = super()._estimate_action_value(sim, pid, action)
        rounds_left = max(0, ROUND_TOTAL - sim.s.round_index)
        phase = sim.phase()
        if phase == "BEAR" or rounds_left <= 5:
            if action.kind == "EXCHANGE_SELL":
                score += 220.0
            elif action.kind == "EXCHANGE_BUY":
                score -= 220.0
            elif action.kind == "COMMERCE":
                c = self._top_contract(sim)
                if c is not None:
                    f = self._contract_flows(c)
                    if f["gold_in"] > f["gold_out"] and f["cash_out"] > 0:
                        score += 180.0
                    if f["gold_out"] > f["gold_in"]:
                        score -= 140.0
            elif action.kind == "REFINE":
                score -= 60.0
        return score


class UpgradeROI_v6(UpgradeROIBot):
    """Counterplay vs UpgradeROI-style opponents (front-run inferred buy/sell pressure)."""

    name = "UpgradeROI_v6"

    def _estimate_action_value(self, sim: "Simulator", pid: int, action: Action) -> float:
        score = super()._estimate_action_value(sim, pid, action)
        spot = sim.spot_price()
        opps = [op for op in sim.s.players if op.pid != pid]
        sell_pressure = float(sum(max(0, op.gold_hand - 1) for op in opps))
        buy_pressure = float(sum(1 for op in opps if op.cash >= (spot + EXCHANGE_BUY_FEE) and op.gold_hand <= 2))
        phase = sim.phase()

        if action.kind == "EXCHANGE_SELL":
            score += 55.0 * sell_pressure
            if phase == "LATE":
                score += 30.0 * sell_pressure
        elif action.kind == "EXCHANGE_BUY":
            score += 45.0 * buy_pressure
            if spot <= 300:
                score += 35.0 * buy_pressure
        elif action.kind == "COMMERCE":
            c = self._top_contract(sim)
            if c is not None:
                f = self._contract_flows(c)
                if f["gold_out"] > f["gold_in"] and buy_pressure >= 2:
                    score += 100.0
                if f["gold_in"] > f["gold_out"] and sell_pressure >= 2:
                    score += 90.0
        return score


class CommerceDenierBot(UpgradeROIBot):
    """Consumes commerce opportunities early to deny scarcity-timing edges."""

    name = "CommerceDenier"

    def pre_main_secondary(self, sim: "Simulator", pid: int) -> None:
        p = sim.s.players[pid]
        self.maybe_sell_junk_ore(sim, pid)
        cfg = BOT_TUNABLES["COMMERCE_DENIER"]
        if sim.upgrade_count(p, UPGRADE_MERCHANT) < int(cfg["merchant_target"]):
            self._try_buy_upgrade_target(sim, pid, UPGRADE_MERCHANT, int(cfg["merchant_target"]))
        if sim.upgrade_count(p, UPGRADE_INDUSTRIALIST) < int(cfg["industrialist_target"]):
            self._try_buy_upgrade_target(sim, pid, UPGRADE_INDUSTRIALIST, int(cfg["industrialist_target"]))

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        by_kind = {a.kind: a for a in legal}
        commerce = by_kind.get("COMMERCE")
        if commerce is not None and sim.s.commerce_pile:
            base = self._estimate_action_value(sim, pid, commerce)
            deny_bonus = float(BOT_TUNABLES["COMMERCE_DENIER"]["commerce_bias"]) + 12.0 * float(
                min(4, max(0, len(sim.s.commerce_pile) - 1))
            )
            best_other = max((self._estimate_action_value(sim, pid, a) for a in legal if a.kind != "COMMERCE"), default=-1e9)
            if (base + deny_bonus) >= (best_other - 50.0):
                return commerce
        return super().choose_main_action(sim, pid, legal)

    def choose_followup_action(
        self, sim: "Simulator", pid: int, category: str, legal: list[Action], step_index: int
    ) -> Optional[Action]:
        if category == "TRADE":
            c = first_action(legal, "COMMERCE")
            if c is not None:
                return c
        return super().choose_followup_action(sim, pid, category, legal, step_index)


class ExchangeFrontRunnerBot(UpgradeROIBot):
    """Moves spot ahead of likely opponent trade demand inferred from public state."""

    name = "ExchangeFrontRunner"

    def pre_main_secondary(self, sim: "Simulator", pid: int) -> None:
        p = sim.s.players[pid]
        self.maybe_sell_junk_ore(sim, pid)
        cfg = BOT_TUNABLES["EXCHANGE_FRONT_RUNNER"]
        if sim.upgrade_count(p, UPGRADE_MERCHANT) < int(cfg["merchant_target"]):
            self._try_buy_upgrade_target(sim, pid, UPGRADE_MERCHANT, int(cfg["merchant_target"]))
        if sim.upgrade_count(p, UPGRADE_INDUSTRIALIST) < int(cfg["industrialist_target"]):
            self._try_buy_upgrade_target(sim, pid, UPGRADE_INDUSTRIALIST, int(cfg["industrialist_target"]))

    def _pressure(self, sim: "Simulator", pid: int) -> tuple[int, int]:
        top = sim.s.commerce_pile[0] if sim.s.commerce_pile else None
        if top is None:
            return 0, 0
        cash_in = sum(q for k, q in top.inputs if k == "cash")
        gold_in = sum(q for k, q in top.inputs if k == "gold")
        gold_out = sum(q for k, q in top.outputs if k == "gold")
        cash_out = sum(q for k, q in top.outputs if k == "cash")
        buy_pressure = 0
        sell_pressure = 0
        for op in sim.s.players:
            if op.pid == pid:
                continue
            if gold_out > 0 and cash_in > 0 and op.cash >= cash_in:
                buy_pressure += 1
            if cash_out > 0 and gold_in > 0 and op.gold_hand >= gold_in:
                sell_pressure += 1
            if op.gold_hand <= 1 and op.cash >= sim.spot_price():
                buy_pressure += 1
            if op.gold_hand >= 3:
                sell_pressure += 1
        return buy_pressure, sell_pressure

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        buy_pressure, sell_pressure = self._pressure(sim, pid)
        spot = sim.spot_price()
        buy = first_action(legal, "EXCHANGE_BUY")
        sell = first_action(legal, "EXCHANGE_SELL")
        if buy is not None and buy_pressure >= 2:
            return buy
        if sell is not None and sell_pressure >= 2:
            return sell
        if sell is not None and spot >= int(BOT_TUNABLES["EXCHANGE_FRONT_RUNNER"]["high_spot_sell"]):
            return sell
        if buy is not None and spot <= int(BOT_TUNABLES["EXCHANGE_FRONT_RUNNER"]["low_spot_buy"]):
            return buy
        return super().choose_main_action(sim, pid, legal)

    def choose_followup_action(
        self, sim: "Simulator", pid: int, category: str, legal: list[Action], step_index: int
    ) -> Optional[Action]:
        if category == "TRADE":
            buy_pressure, sell_pressure = self._pressure(sim, pid)
            if buy_pressure >= sell_pressure:
                a = first_action(legal, "EXCHANGE_BUY")
                if a is not None:
                    return a
            else:
                a = first_action(legal, "EXCHANGE_SELL")
                if a is not None:
                    return a
        return super().choose_followup_action(sim, pid, category, legal, step_index)


class SmeltFloodBot(UpgradeROIBot):
    """Pushes mine-smelt-sell throughput to keep physical gold circulating."""

    name = "SmeltFlood"

    def pre_main_secondary(self, sim: "Simulator", pid: int) -> None:
        p = sim.s.players[pid]
        self.maybe_sell_junk_ore(sim, pid)
        cfg = BOT_TUNABLES["SMELT_FLOOD"]
        if sim.upgrade_count(p, UPGRADE_INDUSTRIALIST) < int(cfg["industrialist_target"]):
            self._try_buy_upgrade_target(sim, pid, UPGRADE_INDUSTRIALIST, int(cfg["industrialist_target"]))
        if sim.upgrade_count(p, UPGRADE_MERCHANT) < int(cfg["merchant_target"]):
            self._try_buy_upgrade_target(sim, pid, UPGRADE_MERCHANT, int(cfg["merchant_target"]))

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        p = sim.s.players[pid]
        spot = sim.spot_price()
        sell_thr = int(BOT_TUNABLES["SMELT_FLOOD"]["sell_spot_threshold"])
        if action_exists(legal, "REFINE"):
            ref = sim.refinable_cards(p)
            if ref and (spot - ref[0][0] >= 0):
                return first_action(legal, "REFINE") or legal[0]
        if action_exists(legal, "EXCHANGE_SELL") and (spot >= sell_thr or p.gold_hand >= 2):
            return first_action(legal, "EXCHANGE_SELL") or legal[0]
        if action_exists(legal, "MINE"):
            return first_action(legal, "MINE") or legal[0]
        if action_exists(legal, "COMMERCE") and sim.s.commerce_pile:
            c = sim.s.commerce_pile[0]
            gold_out = sum(q for k, q in c.outputs if k == "gold")
            if gold_out > 0:
                return first_action(legal, "COMMERCE") or legal[0]
        if action_exists(legal, "EXCHANGE_BUY") and spot <= 150:
            return first_action(legal, "EXCHANGE_BUY") or legal[0]
        return first_action(legal, "RAISE_CAPITAL") or legal[0]

    def choose_followup_action(
        self, sim: "Simulator", pid: int, category: str, legal: list[Action], step_index: int
    ) -> Optional[Action]:
        if category == "PRODUCE":
            a = first_action(legal, "REFINE")
            if a is not None:
                return a
            a = first_action(legal, "MINE")
            if a is not None:
                return a
        if category == "TRADE":
            a = first_action(legal, "EXCHANGE_SELL")
            if a is not None:
                return a
            a = first_action(legal, "COMMERCE")
            if a is not None:
                return a
            a = first_action(legal, "EXCHANGE_BUY")
            if a is not None:
                return a
        return super().choose_followup_action(sim, pid, category, legal, step_index)


UPGRADE_ROI_COUNTER_BOT_CLASSES: list[Type[BaseBot]] = [UpgradeROI_v4_Competitor]

TARGETED_COUNTER_BOT_CLASSES: list[Type[BaseBot]] = [UpgradeROI_v4_Competitor]


class MineFirstExchange400Bot(MineFirstExchangeBot):
    name = "MineFirstExchange400"

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        p = sim.s.players[pid]
        if self.stage == 0:
            a = first_action(legal, "MINE")
            if a is not None:
                return a
            self.stage = 1
        if self.stage == 1:
            if sim.upgrade_count(p, UPGRADE_INDUSTRIALIST) < 1:
                a = first_action(legal, "RAISE_CAPITAL")
                if a is not None:
                    return a
            self.stage = 2
        if self.stage == 2:
            a = first_action(legal, "REFINE")
            if a is not None:
                return a
            self.stage = 3
        if self.stage >= 3:
            if sim.spot_price() >= 400:
                a = first_action(legal, "EXCHANGE_SELL")
                if a is not None:
                    return a
            a = first_action(legal, "RAISE_CAPITAL")
            if a is not None:
                return a
        return legal[0]


class MineFirstCommerce400Bot(MineFirstCommerceBot):
    name = "MineFirstCommerce400"

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        p = sim.s.players[pid]
        if self.stage == 0:
            a = first_action(legal, "MINE")
            if a is not None:
                return a
            self.stage = 1
        if self.stage == 1:
            if sim.upgrade_count(p, UPGRADE_INDUSTRIALIST) < 1:
                a = first_action(legal, "RAISE_CAPITAL")
                if a is not None:
                    return a
            self.stage = 2
        if self.stage == 2:
            a = first_action(legal, "REFINE")
            if a is not None:
                return a
            self.stage = 3
        if self.stage >= 3:
            a = first_action(legal, "COMMERCE")
            if a is not None:
                return a
            if sim.spot_price() >= 400:
                a = first_action(legal, "EXCHANGE_SELL")
                if a is not None:
                    return a
            a = first_action(legal, "RAISE_CAPITAL")
            if a is not None:
                return a
        return legal[0]


class ParameterBot(UltimateRationalBot):
    name = "ParameterBot"

    def __init__(self, params: Optional[dict[str, float]] = None):
        super().__init__()
        self.params = params or {}

    def _get(self, key: str, default: float) -> float:
        return float(self.params.get(key, default))

    def pre_main_secondary(self, sim: "Simulator", pid: int) -> None:
        reserve = int(self._get("upgrade_reserve_pre", float(self.buy_reserve_pre)))
        self.maybe_sell_junk_ore(sim, pid)
        self.maybe_buy_upgrades(sim, pid, reserve)

    def post_main_secondary(self, sim: "Simulator", pid: int) -> None:
        reserve = int(self._get("upgrade_reserve_post", float(self.buy_reserve_post)))
        self.maybe_buy_upgrades(sim, pid, reserve)

    def maybe_buy_upgrades(self, sim: "Simulator", pid: int, reserve_cash: int) -> None:
        p = sim.s.players[pid]
        roi_threshold = self._get("upgrade_roi_threshold", 0.0)
        candidates: list[tuple[float, str]] = []
        for u in (UPGRADE_INDUSTRIALIST, UPGRADE_MERCHANT):
            cost = upgrade_cost_for(u)
            if u in p.bought_upgrade_types_turn:
                continue
            if sim.upgrade_supply_remaining(u) <= 0:
                continue
            if p.cash - cost < reserve_cash:
                continue
            roi = self._estimate_upgrade_roi(sim, pid, u)
            if roi > roi_threshold:
                candidates.append((roi, u))
        candidates.sort(reverse=True)
        for _roi, u in candidates:
            cost = upgrade_cost_for(u)
            if p.cash - cost < reserve_cash:
                break
            self._try_buy_upgrade(sim, pid, u)

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        # Threshold-tuned policy for random-search harness.
        p = sim.s.players[pid]
        spot = sim.spot_price()
        buy_thr = self._get("buy_threshold", 180.0)
        sell_thr = self._get("sell_threshold", 420.0)
        commerce_pref = self._get("commerce_preference", 0.0)
        smelt_margin = self._get("smelt_margin", 40.0)
        raise_floor = self._get("raise_cash_floor", 160.0)

        scored: list[tuple[float, Action]] = []
        for a in legal:
            sc = self._estimate_action_value(sim, pid, a)
            if a.kind == "COMMERCE":
                sc += commerce_pref
            elif a.kind == "EXCHANGE_BUY" and spot <= buy_thr:
                sc += 65.0
            elif a.kind == "EXCHANGE_SELL" and spot >= sell_thr:
                sc += 65.0
            elif a.kind == "REFINE":
                ref = sim.refinable_cards(p)
                if ref and (spot - ref[0][0]) >= smelt_margin:
                    sc += 45.0
            elif a.kind == "RAISE_CAPITAL" and p.cash <= raise_floor:
                sc += 35.0
            scored.append((sc, a))
        scored.sort(key=lambda x: x[0], reverse=True)
        return scored[0][1]


class RandomLegalBot(BaseBot):
    name = "RandomLegal"

    def choose_main_action(self, sim: "Simulator", pid: int, legal: list[Action]) -> Action:
        return sim.rng.choice(legal)

    def choose_followup_action(
        self, sim: "Simulator", pid: int, category: str, legal: list[Action], step_index: int
    ) -> Optional[Action]:
        if not legal:
            return None
        return sim.rng.choice(legal)


DEFAULT_BOT_LINEUP = [UpgradeROI_v4, UpgradeROI_v4_Competitor, UpgradeROI_v4, UpgradeROI_v4_Competitor]


def make_bots(include_random_seat: int = -1, include_ultimate_seat: int = -1) -> list[BaseBot]:
    # Legacy selector args kept for compatibility; active roster is intentionally minimal.
    _ = include_random_seat
    _ = include_ultimate_seat
    out: list[BaseBot] = []
    for i in range(NUM_PLAYERS):
        out.append(DEFAULT_BOT_LINEUP[i]())
    return out


LEAGUE_BOT_CLASSES: list[Type[BaseBot]] = [
    UpgradeROI_v4,
    UpgradeROI_v4_Competitor,
    UpgradeROI_v4,
    UpgradeROI_v4_Competitor,
]

BOT_REGISTRY: dict[str, Type[BaseBot]] = {
    UpgradeROI_v4.name: UpgradeROI_v4,
    UpgradeROI_v4_Competitor.name: UpgradeROI_v4_Competitor,
    GoldRushEarly.name: GoldRushEarly,
    GoldRushLate.name: GoldRushLate,
    GoldRushBear.name: GoldRushBear,
    GoldRushEarlyLate.name: GoldRushEarlyLate,
    GoldRushEarlyBear.name: GoldRushEarlyBear,
    GoldRushLateBear.name: GoldRushLateBear,
}

RATIONAL_COUNTERPLAY_CLASSES: list[Type[BaseBot]] = [
    UpgradeROI_v4_Competitor,
]


# ============================================================================
# Engine
# ============================================================================


class Simulator:
    def __init__(
        self,
        rng: Optional[random.Random] = None,
        bots: Optional[list[BaseBot]] = None,
        log_enabled: bool = True,
        options: Optional[SimOptions] = None,
        strict: bool = False,
    ):
        self.rng = rng or random.Random()
        self.log_enabled = log_enabled
        self.options = options or SimOptions()
        self.strict = bool(strict)
        self.integrity_warnings: list[str] = []
        self.last_market_die_step: Optional[int] = None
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

        ore_deck = build_ore_deck(self.rng)
        phase_decks = build_phase_contracts(
            self.rng,
            payout_scale=self.options.commerce_payout_scale,
            gold_output_scale=self.options.commerce_gold_rate_scale,
        )
        seeded_exchange_liquidity = int(INITIAL_EXCHANGE_POOL_GOLD)
        seeded_external_pool = int(INITIAL_EXTERNAL_POOL_GOLD)
        if seeded_exchange_liquidity < 0 or seeded_external_pool < 0:
            raise RuntimeError("Initial pool seeds must be non-negative")
        if seeded_exchange_liquidity + seeded_external_pool != GOLD_SUPPLY_TOTAL:
            raise RuntimeError(
                f"Initial pool split must equal total gold ({GOLD_SUPPLY_TOTAL}), got "
                f"exchange={seeded_exchange_liquidity} external={seeded_external_pool}"
            )
        if seeded_exchange_liquidity > GOLD_SUPPLY_TOTAL:
            raise RuntimeError(
                f"Initial exchange liquidity ({seeded_exchange_liquidity}) exceeds total gold supply ({GOLD_SUPPLY_TOTAL})"
            )

        self.s = GameState(
            rng=self.rng,
            players=players,
            phase_decks=phase_decks,
            commerce_pile=[],
            commerce_discard=[],
            ore_deck=ore_deck,
            ore_discard=[],
            spot_idx=INITIAL_SPOT_INDEX,
            gold_supply_remaining=seeded_external_pool,
            public_gold_pool=seeded_exchange_liquidity,
            gold_exchange_pool=seeded_exchange_liquidity,
            round_index=0,
            upgrade_supply=init_upgrade_supply(),
            counters={
                "times_market_die_rolls": 0,
                "times_cash_settlement_smelt": 0,
                "times_cash_settlement_commerce_gold_output": 0,
                "times_cash_settlement_exchange_buy": 0,
                "times_gold_supply_hit_zero": 0,
                "times_exchange_buy_blocked_pool_shortage": 0,
                "times_commerce_gold_output_cash_settled_pool_shortage": 0,
                "times_ore_deck_reshuffled": 0,
                "total_ore_cards_reshuffled": 0,
                "times_ore_draw_failed_both_empty": 0,
                "integrity_warnings": 0,
                "commerce_cards_seen": 0,
                "commerce_actions_taken": 0,
                "times_commerce_player_gold_to_external": 0,
                "times_commerce_player_gold_from_external": 0,
                "times_commerce_market_removed_gold_from_exchange": 0,
                "times_commerce_market_added_gold_to_exchange": 0,
                "times_commerce_auto_resolution_failed_insufficient_pool": 0,
                "times_bear_ore_reshuffle_triggered": 0,
                "bear_ore_cards_reshuffled_total": 0,
                "times_ore_draw_failed_empty_before_bear": 0,
                "initial_exchange_pool_gold": seeded_exchange_liquidity,
                "initial_external_pool_gold": seeded_external_pool,
                "initial_exchange_liquidity": seeded_exchange_liquidity,
            },
        )
        self.log(
            "Game setup: Exchange Pool seeded with "
            f"{seeded_exchange_liquidity} gold, External Pool seeded with {seeded_external_pool} gold."
        )

        for p in self.s.players:
            if START_ORE_DRAW > 0:
                self.draw_ore_cards(p.pid, START_ORE_DRAW)

        self.spot_history = [self.spot_price()]
        self.round_spot_history: list[int] = []
        self.min_gold_supply_remaining = self.s.gold_supply_remaining
        self.min_ore_deck_remaining = len(self.s.ore_deck)
        self.max_public_gold_pool = self.s.public_gold_pool
        self.public_pool_sum = 0
        self.public_pool_samples = 0
        self.external_pool_sum = 0
        self.external_pool_samples = 0
        self.ore_exhaustion_logged_before_bear = False
        self.validate_state("init")
        self.record_telemetry_snapshot(trigger="setup", active_player=None)

    # ---- basic helpers

    def log(self, msg: str) -> None:
        if self.log_enabled:
            self.s.log(msg)

    def _warn_or_raise(self, msg: str) -> None:
        if self.strict:
            raise RuntimeError(msg)
        self.integrity_warnings.append(msg)
        self.s.counters["integrity_warnings"] = self.s.counters.get("integrity_warnings", 0) + 1
        self.log(f"WARNING: {msg}")

    def _gold_cash_settlement_enabled(self) -> bool:
        if self.options.disable_cash_settlement_when_gold_zero:
            return False
        return CASH_SETTLE_WHEN_GOLD_SUPPLY_EMPTY

    def _upgrades_enabled(self) -> bool:
        return not self.options.disable_upgrades

    def _commerce_enabled(self) -> bool:
        return not self.options.disable_commerce

    def _market_die_enabled(self) -> bool:
        return not self.options.disable_market_die

    def _remaining_commerce_deck_count(self) -> int:
        return int(sum(len(self.s.phase_decks[ph]) for ph in ("EARLY", "LATE", "BEAR")))

    def _market_die_result_this_round(self) -> Optional[str]:
        if not self.current_round_market_die_results:
            return None
        if len(self.current_round_market_die_results) == 1:
            return f"{self.current_round_market_die_results[0]:+d}"
        return ",".join(f"{v:+d}" for v in self.current_round_market_die_results)

    def record_telemetry_snapshot(self, trigger: str, active_player: Optional[int]) -> None:
        self.telemetry_seq += 1
        total_player_gold = int(sum(p.gold_hand for p in self.s.players))
        total_player_cash = int(sum(p.cash for p in self.s.players))
        total_player_ore = int(sum(len(p.ore_hand) for p in self.s.players))
        spot = int(self.spot_price())
        per_players: list[dict] = []
        for p in self.s.players:
            per_players.append(
                {
                    "pid": p.pid,
                    "cash": int(p.cash),
                    "gold": int(p.gold_hand),
                    "ore_count": int(len(p.ore_hand)),
                    "completed_commerce_count": int(len(p.commerce_held)),
                    "upgrades_owned": {
                        UPGRADE_INDUSTRIALIST: int(self.upgrade_count(p, UPGRADE_INDUSTRIALIST)),
                        UPGRADE_MERCHANT: int(self.upgrade_count(p, UPGRADE_MERCHANT)),
                    },
                    "upgrades_owned_total": int(p.total_upgrade_count()),
                    "debt_tokens": 0,
                    "long_positions": 0,
                    "short_positions": 0,
                    "net_worth_estimate": int(self.net_worth(p.pid)),
                }
            )
        rec = {
            "snapshot_index": int(self.telemetry_seq),
            "trigger": str(trigger),
            "round_number": int(self.s.round_index + 1),
            "phase": str(self.phase()),
            "active_player": active_player if active_player is None else int(active_player),
            "spot_price": spot,
            "spot_index": int(self.s.spot_idx),
            "market_die_result_this_round": self._market_die_result_this_round(),
            "exchange_pool_gold": int(self.s.public_gold_pool),
            "external_pool_gold": int(self.s.gold_supply_remaining),
            "total_player_gold": total_player_gold,
            "total_player_cash": total_player_cash,
            "total_player_ore": total_player_ore,
            "ore_deck_size": int(len(self.s.ore_deck)),
            "ore_discard_size": int(len(self.s.ore_discard)),
            "commerce_pile_size": int(len(self.s.commerce_pile)),
            "commerce_deck_remaining": int(self._remaining_commerce_deck_count()),
            "futures_deck_remaining": None,
            "total_open_longs": 0,
            "total_open_shorts": 0,
            "total_debt_tokens": 0,
            "total_unminted_gold": int(self.s.gold_supply_remaining),
            "counter_commerce_market_removed_gold_from_exchange": int(
                self.s.counters.get("times_commerce_market_removed_gold_from_exchange", 0)
            ),
            "counter_commerce_market_added_gold_to_exchange": int(
                self.s.counters.get("times_commerce_market_added_gold_to_exchange", 0)
            ),
            "players": per_players,
        }
        self.s.telemetry_history.append(rec)

    def _state_fingerprint(self) -> tuple:
        players_fp = tuple(
            (p.cash, p.gold_hand, len(p.ore_hand), len(p.commerce_held), p.total_upgrade_count())
            for p in self.s.players
        )
        return (
            self.s.spot_idx,
            self.s.gold_supply_remaining,
            self.s.public_gold_pool,
            len(self.s.ore_deck),
            len(self.s.ore_discard),
            len(self.s.commerce_pile),
            len(self.s.commerce_discard),
            tuple(len(self.s.phase_decks[ph]) for ph in ("EARLY", "LATE", "BEAR")),
            tuple(self.upgrade_supply_remaining(u) for u in ALL_UPGRADES),
            players_fp,
        )

    def spot_price(self) -> int:
        return TRACK_LEVELS[self.s.spot_idx]

    def _sync_public_pool_alias(self) -> None:
        self.s.gold_exchange_pool = self.s.public_gold_pool
        self.max_public_gold_pool = max(self.max_public_gold_pool, self.s.public_gold_pool)

    def sample_liquidity_pools(self) -> None:
        self.public_pool_sum += int(self.s.public_gold_pool)
        self.public_pool_samples += 1
        self.external_pool_sum += int(self.s.gold_supply_remaining)
        self.external_pool_samples += 1

    def move_spot(self, step: int) -> None:
        if step == 0:
            return
        old = self.spot_price()
        self.s.spot_idx = max(0, min(len(TRACK_LEVELS) - 1, self.s.spot_idx + step))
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
        p.cash -= amount

    def credit_cash(self, pid: int, amount: int, reason: str = "") -> int:
        if amount < 0:
            raise IllegalActionError("Negative cash credit")
        p = self.s.players[pid]
        p.cash += amount
        return amount

    def consume_gold_supply(self, qty: int) -> int:
        if qty <= 0:
            return 0
        before = self.s.gold_supply_remaining
        got = min(before, qty)
        self.s.gold_supply_remaining -= got
        self.min_gold_supply_remaining = min(self.min_gold_supply_remaining, self.s.gold_supply_remaining)
        if before > 0 and self.s.gold_supply_remaining == 0:
            self.s.counters["times_gold_supply_hit_zero"] += 1
        return got

    def add_gold_supply(self, qty: int) -> None:
        if qty < 0:
            raise IllegalActionError("Negative external gold add")
        self.s.gold_supply_remaining += int(qty)
        if self.s.gold_supply_remaining > GOLD_SUPPLY_TOTAL:
            raise RuntimeError("External gold pool exceeds physical total")

    def add_public_gold_pool(self, qty: int) -> None:
        if qty < 0:
            raise IllegalActionError("Negative public gold pool add")
        self.s.public_gold_pool += qty
        self._sync_public_pool_alias()
        if self.s.public_gold_pool > GOLD_SUPPLY_TOTAL:
            raise RuntimeError("Public gold pool exceeds physical total")

    def consume_public_gold_pool(self, qty: int) -> int:
        if qty <= 0:
            return 0
        got = min(self.s.public_gold_pool, qty)
        self.s.public_gold_pool -= got
        self._sync_public_pool_alias()
        return got

    def maybe_trigger_bear_ore_reshuffle(self) -> None:
        """
        One-time ore replenishment at the start of Bear:
        move the full ore discard back into ore deck (shuffled).
        """
        if self.phase() != "BEAR":
            return
        if self.s.bear_ore_reshuffle_done:
            return
        moved = len(self.s.ore_discard)
        if moved > 0:
            self.rng.shuffle(self.s.ore_discard)
            self.s.ore_deck.extend(self.s.ore_discard)
            self.s.ore_discard.clear()
        self.s.bear_ore_reshuffle_done = True
        self.s.counters["times_bear_ore_reshuffle_triggered"] = (
            self.s.counters.get("times_bear_ore_reshuffle_triggered", 0) + 1
        )
        self.s.counters["bear_ore_cards_reshuffled_total"] = (
            self.s.counters.get("bear_ore_cards_reshuffled_total", 0) + int(moved)
        )
        self.log(f"  Bear Market start: reshuffled {moved} ore cards from discard into ore deck")
        self.min_ore_deck_remaining = min(self.min_ore_deck_remaining, len(self.s.ore_deck))
        self.validate_state("after bear ore reshuffle")

    def draw_ore_cards(self, pid: int, n: int) -> int:
        p = self.s.players[pid]
        d = 0
        for _ in range(max(0, n)):
            if not self.s.ore_deck:
                if not self.s.bear_ore_reshuffle_done:
                    self.s.counters["times_ore_draw_failed_empty_before_bear"] = (
                        self.s.counters.get("times_ore_draw_failed_empty_before_bear", 0) + 1
                    )
                    if not self.ore_exhaustion_logged_before_bear:
                        self.log("  Ore deck exhausted before Bear; mining unavailable until Bear reshuffle")
                        self.ore_exhaustion_logged_before_bear = True
                else:
                    self.s.counters["times_ore_draw_failed_both_empty"] = (
                        self.s.counters.get("times_ore_draw_failed_both_empty", 0) + 1
                    )
                break
            p.ore_hand.append(self.s.ore_deck.pop())
            d += 1
        self.min_ore_deck_remaining = min(self.min_ore_deck_remaining, len(self.s.ore_deck))
        return d

    def smelt_cost(self, card: str) -> int:
        return int(ORE_CARD_DEFS.get(card, {}).get("refine_cost", 0))

    def upgrade_count(self, p: PlayerState, upgrade: str) -> int:
        return int(p.upgrades.get(canonical_upgrade(upgrade), 0))

    def upgrade_supply_remaining(self, upgrade: str) -> int:
        return int(self.s.upgrade_supply.get(canonical_upgrade(upgrade), 0))

    def set_upgrade_count(self, p: PlayerState, upgrade: str, new_value: int) -> None:
        arch = canonical_upgrade(upgrade)
        p.upgrades[arch] = max(0, int(new_value))

    def add_upgrade_count(self, p: PlayerState, upgrade: str, delta: int) -> None:
        arch = canonical_upgrade(upgrade)
        self.set_upgrade_count(p, arch, self.upgrade_count(p, arch) + int(delta))

    def set_upgrade_supply(self, upgrade: str, new_value: int) -> None:
        arch = canonical_upgrade(upgrade)
        self.s.upgrade_supply[arch] = max(0, int(new_value))

    def add_upgrade_supply(self, upgrade: str, delta: int) -> None:
        arch = canonical_upgrade(upgrade)
        nv = self.upgrade_supply_remaining(arch) + int(delta)
        if nv < 0:
            raise RuntimeError("Negative upgrade supply")
        self.set_upgrade_supply(arch, nv)

    # ---- round/event flow

    def resolve_round_events(self) -> None:
        self.current_round_market_die_results = []
        ph = self.phase()
        n = EVENT_DRAWS_PER_PHASE[ph]
        drawn: list[str] = []
        bear_reshuffle_pending = ph == "BEAR" and not self.s.bear_ore_reshuffle_done
        self.log(f"Round {self.s.round_index + 1:02d} [{ph}] draw {n} Commerce-Event card(s)")
        if not self._commerce_enabled():
            self.s.current_event = "(commerce disabled)"
            self.log("  Commerce disabled: no cards drawn this round")
            self.record_telemetry_snapshot(trigger="round_event", active_player=None)
            return

        # Optional sweep knob: add extra cards at EARLY -> LATE transition.
        if ph == "LATE" and self.s.round_index == ROUND_PHASE_SIZE and self.options.commerce_add_rate > 0:
            add_n = min(int(self.options.commerce_add_rate), len(self.s.phase_decks["LATE"]))
            if add_n > 0:
                self.log(f"  LATE transition boost: adding +{add_n} extra commerce card(s)")
                for _ in range(add_n):
                    c = self.s.phase_decks["LATE"].pop()
                    self.s.commerce_pile.insert(0, c)
                    drawn.append(c.name)
                    self.log(f"  COMMERCE-EVENT: {c.name}")
                    self.log(f"    Contract added to TOP of pile (phase={ph}) | pile={len(self.s.commerce_pile)}")

        deck = self.s.phase_decks[ph]
        for _ in range(n):
            if not deck:
                self.log(f"  {ph} commerce-event deck empty")
                break
            c = deck.pop()
            self.s.commerce_pile.insert(0, c)
            drawn.append(c.name)
            self.log(f"  COMMERCE-EVENT: {c.name}")
            self.log(f"    Contract added to TOP of pile (phase={ph}) | pile={len(self.s.commerce_pile)}")
            if bear_reshuffle_pending:
                self.maybe_trigger_bear_ore_reshuffle()
                bear_reshuffle_pending = False
        if drawn:
            seen_n = len(drawn)
            self.s.counters["commerce_cards_seen"] = self.s.counters.get("commerce_cards_seen", 0) + seen_n
            for p in self.s.players:
                p.bot_debug["commerce_cards_seen"] = p.bot_debug.get("commerce_cards_seen", 0) + seen_n
        self.s.current_event = " | ".join(drawn) if drawn else "(none)"
        self.record_telemetry_snapshot(trigger="round_event", active_player=None)

    def maybe_roll_market_die_round(self) -> None:
        self.last_market_die_step = None
        if not self._market_die_enabled():
            return
        if VOL_MODE != "per_round":
            return
        if self.phase() not in MARKET_DIE_PHASES:
            return
        step = self.rng.choice(MARKET_DIE_STEPS)
        self.last_market_die_step = step
        self.current_round_market_die_results.append(int(step))
        self.s.counters["times_market_die_rolls"] += 1
        self.log(f"  Market die ({self.phase()}, per_round): {step:+d}")
        self.move_spot(step)

    def maybe_roll_market_die_turn(self, pid: int) -> None:
        self.last_market_die_step = None
        if not self._market_die_enabled():
            return
        if VOL_MODE != "per_turn":
            return
        if self.phase() not in MARKET_DIE_PHASES:
            return
        step = self.rng.choice(MARKET_DIE_STEPS)
        self.last_market_die_step = step
        self.current_round_market_die_results.append(int(step))
        self.s.counters["times_market_die_rolls"] += 1
        self.log(f"  Market die ({self.phase()}, per_turn) before P{pid}: {step:+d}")
        self.move_spot(step)

    def maybe_apply_mania_bear_trigger(self) -> None:
        # Not used in Standard Version.
        return

    # ---- commerce resource checks

    def _count_diamonds(self, p: PlayerState) -> int:
        return sum(1 for c in p.ore_hand if c == "Diamond")

    def _count_ore_any(self, p: PlayerState) -> int:
        # In Standard now, Diamond may be treated as ore for ore_any commerce requirements.
        return len(p.ore_hand)

    def _choose_ore_any_indices_worst_first(self, p: PlayerState, qty: int) -> list[int]:
        ranked = []
        for idx, card in enumerate(p.ore_hand):
            rank = ORE_TRADE_WORST_FIRST_RANK.get(card, 99)
            ranked.append((rank, idx))
        ranked.sort(key=lambda x: (x[0], x[1]))
        return [idx for _rank, idx in ranked[:qty]]

    def _can_pay_input(self, p: PlayerState, key: str, qty: int) -> bool:
        if qty < 0:
            return False
        if key == "cash":
            return p.cash >= qty
        if key == "gold":
            # Gold Rush: Diamond may substitute as 1 Gold for player-fulfilled commerce.
            return (p.gold_hand + self._count_diamonds(p)) >= qty
        if key == "diamond":
            return self._count_diamonds(p) >= qty
        if key == "ore_any":
            return self._count_ore_any(p) >= qty
        return False

    def _can_apply_output(self, key: str, qty: int) -> bool:
        if qty < 0:
            return False
        if key == "gold":
            # Gold Rush Option B: player-fulfilled commerce gold outputs may cash-settle external-pool shortfall.
            return True
        return True

    def can_fulfill_contract(self, pid: int, c: CommerceContract) -> bool:
        p = self.s.players[pid]
        for k, q in c.inputs:
            if not self._can_pay_input(p, k, q):
                return False
        for k, q in c.outputs:
            if not self._can_apply_output(k, q):
                return False
        return True

    def _consume_input(self, p: PlayerState, key: str, qty: int) -> None:
        if key == "cash":
            self.debit_cash(p.pid, qty)
            return
        if key == "gold":
            gold_used = min(int(p.gold_hand), int(qty))
            if gold_used > 0:
                p.gold_hand -= gold_used
                self.add_gold_supply(gold_used)
                self.s.counters["times_commerce_player_gold_to_external"] = (
                    self.s.counters.get("times_commerce_player_gold_to_external", 0) + int(gold_used)
                )
            need = int(qty) - gold_used
            if need > 0:
                keep: list[str] = []
                for card in p.ore_hand:
                    if card == "Diamond" and need > 0:
                        self.s.ore_discard.append(card)
                        need -= 1
                    else:
                        keep.append(card)
                if need != 0:
                    raise IllegalActionError("insufficient gold/diamond for commerce")
                p.ore_hand = keep
            return
        if key == "diamond":
            need = qty
            keep: list[str] = []
            for card in p.ore_hand:
                if card == "Diamond" and need > 0:
                    self.s.ore_discard.append(card)
                    need -= 1
                else:
                    keep.append(card)
            if need != 0:
                raise IllegalActionError("insufficient diamonds for commerce")
            p.ore_hand = keep
            return
        if key == "ore_any":
            if qty > len(p.ore_hand):
                raise IllegalActionError("insufficient ore_any for commerce")
            remove_idxs = self._choose_ore_any_indices_worst_first(p, qty)
            if len(remove_idxs) != qty:
                raise IllegalActionError("insufficient ore_any for commerce")
            for idx in sorted(remove_idxs, reverse=True):
                self.s.ore_discard.append(p.ore_hand.pop(idx))
            return
        raise IllegalActionError(f"Unknown commerce input key: {key}")

    def _apply_output(self, pid: int, key: str, qty: int) -> int:
        p = self.s.players[pid]
        if key == "cash":
            self.credit_cash(pid, qty, "COMMERCE payout")
            return 0
        if key == "gold":
            got = self.consume_gold_supply(qty)
            if got > 0:
                p.gold_hand += got
                p.bot_debug["gold_from_commerce"] = p.bot_debug.get("gold_from_commerce", 0) + got
                self.s.counters["times_commerce_player_gold_from_external"] = (
                    self.s.counters.get("times_commerce_player_gold_from_external", 0) + int(got)
                )
            missing = qty - got
            if missing > 0:
                self.s.counters["times_cash_settlement_commerce_gold_output"] += 1
                self.s.counters["times_commerce_gold_output_cash_settled_pool_shortage"] = (
                    self.s.counters.get("times_commerce_gold_output_cash_settled_pool_shortage", 0) + 1
                )
                p.bot_debug["gold_from_cash_settlement_proxy"] = (
                    p.bot_debug.get("gold_from_cash_settlement_proxy", 0) + missing
                )
                self.credit_cash(pid, self.spot_price() * missing, "COMMERCE gold cash-settle")
            return int(got)
        if key == "ore_any":
            self.draw_ore_cards(pid, qty)
            return 0
        if key == "diamond":
            p.ore_hand.extend(["Diamond"] * qty)
            return 0
        raise IllegalActionError(f"Unknown commerce output key: {key}")

    def resolve_player_fulfilled_commerce(self, pid: int, c: CommerceContract) -> None:
        if not self.can_fulfill_contract(pid, c):
            raise IllegalActionError("Contract not fulfillable")
        p = self.s.players[pid]
        cash_in = sum(q for k, q in c.inputs if k == "cash")
        cash_out = sum(q for k, q in c.outputs if k == "cash")
        gold_in = sum(q for k, q in c.inputs if k == "gold")
        gold_out = sum(q for k, q in c.outputs if k == "gold")
        for k, q in c.inputs:
            self._consume_input(p, k, q)
        delivered_gold_from_external = 0
        for k, q in c.outputs:
            delivered_gold_from_external += int(self._apply_output(pid, k, q))
        p.commerce_held.append(c)
        p.commerce_fulfilled_total += 1
        p.bot_debug["commerce_fulfilled"] = p.bot_debug.get("commerce_fulfilled", 0) + 1
        p.bot_debug["commerce_cash_in"] = p.bot_debug.get("commerce_cash_in", 0) + cash_in
        p.bot_debug["commerce_cash_out"] = p.bot_debug.get("commerce_cash_out", 0) + cash_out
        p.bot_debug["commerce_gold_in"] = p.bot_debug.get("commerce_gold_in", 0) + gold_in
        p.bot_debug["commerce_gold_out"] = p.bot_debug.get("commerce_gold_out", 0) + gold_out
        if gold_in > 0:
            self.log(
                f"      P{pid} COMMERCE fulfilled: {gold_in} Gold moved from player to external pool"
            )
        if gold_out > 0:
            self.log(
                f"      P{pid} COMMERCE fulfilled: {delivered_gold_from_external}/{gold_out} Gold moved from external pool to player"
            )

    def fulfill_contract(self, pid: int, c: CommerceContract) -> None:
        self.resolve_player_fulfilled_commerce(pid, c)

    def _contract_gold_cash_signature(self, c: CommerceContract) -> tuple[int, int, int, int, bool]:
        cash_in = 0
        cash_out = 0
        gold_in = 0
        gold_out = 0
        has_other = False
        for k, q in c.inputs:
            if k == "cash":
                cash_in += int(q)
            elif k == "gold":
                gold_in += int(q)
            else:
                has_other = True
        for k, q in c.outputs:
            if k == "cash":
                cash_out += int(q)
            elif k == "gold":
                gold_out += int(q)
            else:
                has_other = True
        return cash_in, cash_out, gold_in, gold_out, has_other

    def can_auto_resolve_commerce_from_market(self, c: CommerceContract) -> tuple[bool, str]:
        cash_in, cash_out, gold_in, gold_out, has_other = self._contract_gold_cash_signature(c)
        if has_other:
            return False, "player-only resources"
        if gold_in > 0 and cash_out > 0 and cash_in == 0 and gold_out == 0:
            if self.s.public_gold_pool >= gold_in:
                return True, "DEMAND_GOLD_FOR_CASH"
            return False, "insufficient exchange pool"
        if cash_in > 0 and gold_out > 0 and cash_out == 0 and gold_in == 0:
            if self.s.gold_supply_remaining >= gold_out:
                return True, "SUPPLY_GOLD_FOR_CASH"
            return False, "insufficient external pool"
        return False, "unsupported contract shape"

    def resolve_market_auto_commerce(self) -> None:
        if not self.s.commerce_pile:
            return
        remaining: list[CommerceContract] = []
        for c in self.s.commerce_pile:
            ok, mode = self.can_auto_resolve_commerce_from_market(c)
            if not ok:
                if mode in ("insufficient exchange pool", "insufficient external pool"):
                    self.s.counters["times_commerce_auto_resolution_failed_insufficient_pool"] = (
                        self.s.counters.get("times_commerce_auto_resolution_failed_insufficient_pool", 0) + 1
                    )
                    self.log(f"  END ROUND auto-commerce skipped ({mode}): {c.name}")
                remaining.append(c)
                continue

            _cash_in, _cash_out, gold_in, gold_out, _has_other = self._contract_gold_cash_signature(c)
            if mode == "DEMAND_GOLD_FOR_CASH":
                if self.s.public_gold_pool < gold_in:
                    self.s.counters["times_commerce_auto_resolution_failed_insufficient_pool"] = (
                        self.s.counters.get("times_commerce_auto_resolution_failed_insufficient_pool", 0) + 1
                    )
                    self.log(f"  END ROUND auto-commerce failed (exchange pool): {c.name}")
                    remaining.append(c)
                    continue
                removed = self.consume_public_gold_pool(gold_in)
                if removed != gold_in:
                    self.s.counters["times_commerce_auto_resolution_failed_insufficient_pool"] = (
                        self.s.counters.get("times_commerce_auto_resolution_failed_insufficient_pool", 0) + 1
                    )
                    self.log(f"  END ROUND auto-commerce failed (exchange pool partial): {c.name}")
                    remaining.append(c)
                    continue
                self.add_gold_supply(removed)
                self.s.counters["times_commerce_market_removed_gold_from_exchange"] = (
                    self.s.counters.get("times_commerce_market_removed_gold_from_exchange", 0) + int(removed)
                )
                old_spot = self.spot_price()
                step = int(removed)
                self.move_spot(step)
                self.log(
                    f"  END ROUND auto-commerce: removed {removed} Gold from exchange pool to external pool; "
                    f"spot +{step} ({old_spot} -> {self.spot_price()}) ({c.name})"
                )
                self.s.commerce_discard.append(c)
                continue

            if mode == "SUPPLY_GOLD_FOR_CASH":
                if self.s.gold_supply_remaining < gold_out:
                    self.s.counters["times_commerce_auto_resolution_failed_insufficient_pool"] = (
                        self.s.counters.get("times_commerce_auto_resolution_failed_insufficient_pool", 0) + 1
                    )
                    self.log(f"  END ROUND auto-commerce failed (external pool): {c.name}")
                    remaining.append(c)
                    continue
                added = self.consume_gold_supply(gold_out)
                if added != gold_out:
                    self.s.counters["times_commerce_auto_resolution_failed_insufficient_pool"] = (
                        self.s.counters.get("times_commerce_auto_resolution_failed_insufficient_pool", 0) + 1
                    )
                    self.log(f"  END ROUND auto-commerce failed (external pool partial): {c.name}")
                    remaining.append(c)
                    continue
                self.add_public_gold_pool(added)
                self.s.counters["times_commerce_market_added_gold_to_exchange"] = (
                    self.s.counters.get("times_commerce_market_added_gold_to_exchange", 0) + int(added)
                )
                old_spot = self.spot_price()
                step = int(added)
                self.move_spot(-step)
                self.log(
                    f"  END ROUND auto-commerce: added {added} Gold from external pool to exchange pool; "
                    f"spot -{step} ({old_spot} -> {self.spot_price()}) ({c.name})"
                )
                self.s.commerce_discard.append(c)
                continue

            remaining.append(c)

        self.s.commerce_pile = remaining

    # ---- legal actions

    def action_category(self, kind: str) -> str:
        if kind in ("MINE", "REFINE"):
            return "PRODUCE"
        if kind in ("EXCHANGE_BUY", "EXCHANGE_SELL", "COMMERCE"):
            return "TRADE"
        if kind == "RAISE_CAPITAL":
            return "OTHER"
        return "OTHER"

    def category_bonus_actions(self, p: PlayerState, category: str) -> int:
        if not self._upgrades_enabled():
            return 0
        if category == "PRODUCE":
            return self.upgrade_count(p, UPGRADE_INDUSTRIALIST)
        if category == "TRADE":
            return self.upgrade_count(p, UPGRADE_MERCHANT)
        return 0

    def refinable_cards(self, p: PlayerState) -> list[tuple[int, int, str]]:
        out = []
        for idx, card in enumerate(p.ore_hand):
            info = ORE_CARD_DEFS.get(card)
            if info and info.get("refinable", False):
                out.append((int(info["refine_cost"]), idx, card))
        out.sort(key=lambda x: (x[0], x[1]))
        return out

    def legal_main_actions(self, pid: int) -> list[Action]:
        p = self.s.players[pid]
        if p.eliminated:
            return []
        actions: list[Action] = []

        # MINE
        if len(self.s.ore_deck) >= ORE_DRAW_BASE:
            actions.append(Action("MINE", 1))

        # SMELT (1 ore per action)
        ref = self.refinable_cards(p)
        if ref and p.cash >= ref[0][0]:
            actions.append(Action("REFINE", 1))

        # EXCHANGE
        buy_unit = self.spot_price() + EXCHANGE_BUY_FEE
        if buy_unit >= 0 and p.cash >= buy_unit and self.s.public_gold_pool >= 1:
            actions.append(Action("EXCHANGE_BUY", 1))

        if p.gold_hand >= 1:
            actions.append(Action("EXCHANGE_SELL", 1))

        # COMMERCE (top-first, fulfill exactly 1 contract per action)
        if self._commerce_enabled() and self.s.commerce_pile and self.can_fulfill_contract(pid, self.s.commerce_pile[0]):
            actions.append(Action("COMMERCE", 1))

        # RAISE CAPITAL fallback/economic choice (always legal).
        actions.append(Action("RAISE_CAPITAL", 1))

        if ALLOW_PASS_MAIN:
            actions.append(Action("PASS", 1))
        return actions

    # ---- secondary actions

    def sell_ore_cards(self, pid: int, card_names: list[str]) -> int:
        p = self.s.players[pid]
        sold = 0
        for card in card_names:
            try:
                idx = p.ore_hand.index(card)
            except ValueError as exc:
                raise IllegalActionError(f"Missing ore card: {card}") from exc
            p.ore_hand.pop(idx)
            self.s.ore_discard.append(card)
            self.credit_cash(pid, ORE_SALE_PRICE, "ORE SELL")
            sold += 1
        if sold > 0:
            self.log(f"    P{pid} secondary ORE SELL x{sold}: +${sold * ORE_SALE_PRICE}")
            self.record_telemetry_snapshot(trigger="secondary_sell_ore", active_player=pid)
        return sold

    def buy_upgrade(self, pid: int, upgrade: str, free: bool = False) -> None:
        if not self._upgrades_enabled():
            raise IllegalActionError("Upgrades disabled")
        p = self.s.players[pid]
        arch = canonical_upgrade(upgrade)
        cost = upgrade_cost_for(arch)
        if arch in p.bought_upgrade_types_turn:
            raise IllegalActionError(f"Already bought {arch} this turn")
        if self.upgrade_supply_remaining(arch) <= 0:
            raise IllegalActionError(f"No supply remaining for {arch}")
        if not free:
            self.debit_cash(pid, cost)
        self.add_upgrade_supply(arch, -1)
        self.add_upgrade_count(p, arch, 1)
        p.bought_upgrade_types_turn.add(arch)
        p.upgrades_bought_total += 1
        p.bot_debug["upgrades_bought"] = p.bot_debug.get("upgrades_bought", 0) + 1
        self.log(f"    P{pid} secondary BUY UPGRADE {arch}: -${0 if free else cost}")
        self.record_telemetry_snapshot(trigger="secondary_buy_upgrade", active_player=pid)

    def _require_state_change(self, before_fp: tuple, pid: int, action_kind: str) -> None:
        after_fp = self._state_fingerprint()
        if after_fp == before_fp:
            raise IllegalActionError(f"No-op action blocked for P{pid}: {action_kind}")

    # ---- main execution

    def execute_refine_selected(self, pid: int, ore_indices: list[int]) -> None:
        p = self.s.players[pid]
        if not ore_indices:
            raise IllegalActionError("No ore selected")
        if len(ore_indices) > SMELT_CAPACITY_BASE:
            raise IllegalActionError(f"Smelt action refines at most {SMELT_CAPACITY_BASE} ore")

        smelted = 0
        delivered_total = 0
        cash_settle_total = 0
        spent_total = 0
        removed_cards: list[str] = []

        for idx in sorted(set(ore_indices), reverse=True):
            if idx < 0 or idx >= len(p.ore_hand):
                raise IllegalActionError("Ore index out of range")
            card = p.ore_hand[idx]
            info = ORE_CARD_DEFS.get(card)
            if not info or not info.get("refinable", False):
                raise IllegalActionError("Selected card is not smeltable")
            cost = int(info["refine_cost"])
            if p.cash < cost:
                raise IllegalActionError("Insufficient cash to smelt selected ore")

            self.debit_cash(pid, cost)
            spent_total += cost
            card_removed = p.ore_hand.pop(idx)
            removed_cards.append(card_removed)
            self.s.ore_discard.append(card_removed)

            delivered = self.consume_gold_supply(1)
            if delivered > 0:
                p.gold_hand += delivered
                delivered_total += delivered
                p.bot_debug["gold_from_smelt"] = p.bot_debug.get("gold_from_smelt", 0) + delivered
            else:
                self.s.counters["times_cash_settlement_smelt"] += 1
                p.bot_debug["gold_from_cash_settlement_proxy"] = (
                    p.bot_debug.get("gold_from_cash_settlement_proxy", 0) + 1
                )
                cash_settle_total += self.credit_cash(pid, self.spot_price(), "SMELT cash settlement")
            smelted += 1

        p.bot_debug["smelts"] = p.bot_debug.get("smelts", 0) + 1
        self.log(
            f"    P{pid} MAIN SMELT: count={smelted}, cost=${spent_total}, "
            f"delivered_gold={delivered_total}, cash_settled=${cash_settle_total}, "
            f"ore={list(reversed(removed_cards))}"
        )

    def execute_main_action(self, pid: int, action: Action) -> None:
        p = self.s.players[pid]
        legal = self.legal_main_actions(pid)
        if action not in legal:
            raise IllegalActionError(f"Illegal main action: {action}")
        category = self.action_category(action.kind)
        bonus = self.category_bonus_actions(p, category)
        self._execute_main_action_single(pid, action)
        if bonus > 0:
            self.execute_followup_actions(pid, category, bonus)
        self.validate_player(p, f"after main action {action}")
        self.validate_state(f"after main action P{pid} {action.kind}")
        self.record_telemetry_snapshot(trigger=f"main_{action.kind.lower()}", active_player=pid)

    def execute_followup_actions(self, pid: int, category: str, count: int) -> None:
        bot = self.bots[pid]
        for step in range(max(0, count)):
            legal_cat = [a for a in self.legal_main_actions(pid) if self.action_category(a.kind) == category]
            if not legal_cat:
                break
            chosen = bot.choose_followup_action(self, pid, category, legal_cat, step + 1)
            if chosen is None:
                break
            if chosen not in legal_cat:
                self.record_illegal_block(pid, f"bad {category} follow-up choice")
                chosen = legal_cat[0]
            try:
                self._execute_main_action_single(pid, chosen)
                self.record_telemetry_snapshot(
                    trigger=f"followup_{str(chosen.kind).lower()}_{step + 1}",
                    active_player=pid,
                )
            except IllegalActionError as e:
                self.record_illegal_block(pid, f"{category} follow-up blocked: {e}")
                executed = False
                for alt in legal_cat:
                    if alt == chosen:
                        continue
                    try:
                        self._execute_main_action_single(pid, alt)
                        self.record_telemetry_snapshot(
                            trigger=f"followup_{str(alt.kind).lower()}_{step + 1}",
                            active_player=pid,
                        )
                        executed = True
                        break
                    except IllegalActionError:
                        continue
                if not executed:
                    break

    def _execute_main_action_single(self, pid: int, action: Action) -> None:
        p = self.s.players[pid]
        before_fp = self._state_fingerprint()
        if action.kind == "MINE":
            n = ORE_DRAW_BASE
            if len(self.s.ore_deck) <= 0:
                raise IllegalActionError("Ore deck empty")
            d = self.draw_ore_cards(pid, n)
            if d <= 0:
                raise IllegalActionError("No ore could be drawn")
            p.bot_debug["mines"] = p.bot_debug.get("mines", 0) + 1
            self.log(f"    P{pid} MAIN MINE: drew {d}/{n} ore")
            self._require_state_change(before_fp, pid, action.kind)
            return

        if action.kind == "REFINE":
            ref = self.refinable_cards(p)
            if not ref:
                raise IllegalActionError("No smeltable ore")
            chosen: list[int] = []
            cash_left = p.cash
            for cost, idx, _name in ref:
                if cost > cash_left:
                    continue
                chosen.append(idx)
                cash_left -= cost
                if len(chosen) >= SMELT_CAPACITY_BASE:
                    break
            if not chosen:
                raise IllegalActionError("No affordable ore to smelt")
            self.execute_refine_selected(pid, chosen)
            self._require_state_change(before_fp, pid, action.kind)
            return

        if action.kind == "EXCHANGE_BUY":
            trade_spot = self.spot_price()
            unit = trade_spot + EXCHANGE_BUY_FEE
            qty = 1
            if self.s.public_gold_pool < 1:
                self.s.counters["times_exchange_buy_blocked_pool_shortage"] = (
                    self.s.counters.get("times_exchange_buy_blocked_pool_shortage", 0) + 1
                )
                raise IllegalActionError("No public gold pool for exchange buy")
            self.debit_cash(pid, unit)
            delivered = self.consume_public_gold_pool(1)
            if delivered != 1:
                raise IllegalActionError("No public gold pool for exchange buy")
            p.gold_hand += delivered
            p.bot_debug["gold_from_exchange_buy"] = p.bot_debug.get("gold_from_exchange_buy", 0) + delivered
            p.bot_debug["exchange_buys"] = p.bot_debug.get("exchange_buys", 0) + 1
            self.log(
                f"    P{pid} MAIN EXCHANGE BUY: trade_spot={trade_spot}, fee={EXCHANGE_BUY_FEE}, "
                f"delivered_gold={delivered}, public_pool={self.s.public_gold_pool}"
            )
            self.move_spot(+1)
            self._require_state_change(before_fp, pid, action.kind)
            return

        if action.kind == "EXCHANGE_SELL":
            qty = 1
            if p.gold_hand < 1:
                raise IllegalActionError("Not enough gold to sell")
            trade_spot = self.spot_price()
            revenue_per = max(0, trade_spot - EXCHANGE_SELL_FEE)
            revenue = revenue_per
            p.gold_hand -= 1
            self.add_public_gold_pool(1)
            got = self.credit_cash(pid, revenue, "EXCHANGE SELL")
            p.bot_debug["exchange_sells"] = p.bot_debug.get("exchange_sells", 0) + 1
            self.log(
                f"    P{pid} MAIN EXCHANGE SELL: trade_spot={trade_spot}, fee={EXCHANGE_SELL_FEE}, "
                f"+${got}, public_pool={self.s.public_gold_pool}"
            )
            self.move_spot(-1)
            self._require_state_change(before_fp, pid, action.kind)
            return

        if action.kind == "COMMERCE":
            if not self.s.commerce_pile:
                raise IllegalActionError("No commerce contracts available")
            top = self.s.commerce_pile[0]
            if not self.can_fulfill_contract(pid, top):
                raise IllegalActionError("Top commerce contract not fulfillable")
            p.bot_debug["commerce_actions_taken"] = p.bot_debug.get("commerce_actions_taken", 0) + 1
            self.s.counters["commerce_actions_taken"] = self.s.counters.get("commerce_actions_taken", 0) + 1
            self.s.commerce_pile.pop(0)
            self.fulfill_contract(pid, top)
            self.s.commerce_discard.append(top)
            self.log(
                f"    P{pid} MAIN COMMERCE fulfilled: {top.name} "
                f"(held cards={len(p.commerce_held)})"
            )
            self._require_state_change(before_fp, pid, action.kind)
            return

        if action.kind == "RAISE_CAPITAL":
            got = self.credit_cash(pid, RAISE_CAPITAL_CASH, "RAISE CAPITAL")
            p.bot_debug["raise_capital"] = p.bot_debug.get("raise_capital", 0) + 1
            self.log(f"    P{pid} MAIN RAISE CAPITAL: +${got}")
            self._require_state_change(before_fp, pid, action.kind)
            return

        if action.kind == "PASS" and ALLOW_PASS_MAIN:
            self.log(f"    P{pid} MAIN PASS")
            return
        raise IllegalActionError(f"Unknown action kind: {action.kind}")

    # ---- scoring / validation / reporting

    def net_worth(self, pid: int) -> int:
        p = self.s.players[pid]
        nw = p.cash + self.spot_price() * p.gold_hand
        nw += COMMERCE_HOLD_ENDGAME_BONUS * len(p.commerce_held)
        return nw

    def maybe_force_final_futures_settlement(self) -> None:
        # No futures in Standard Version.
        return

    def record_illegal_block(self, pid: int, reason: str) -> None:
        p = self.s.players[pid]
        p.illegal_blocked_total += 1
        self.log(f"    P{pid} blocked illegal: {reason}")

    def validate_player(self, p: PlayerState, where: str) -> None:
        ints = [
            p.cash,
            p.gold_hand,
            p.commerce_fulfilled_total,
            p.upgrades_bought_total,
            p.illegal_blocked_total,
            p.total_upgrade_count(),
        ]
        if any(v < 0 for v in ints):
            self._warn_or_raise(f"Negative player state at {where}, P{p.pid}")

    def validate_state(self, where: str) -> None:
        errs: list[str] = []
        if not (0 <= self.s.spot_idx < len(TRACK_LEVELS)):
            errs.append(f"Spot index out of bounds at {where}")
        if not (0 <= self.s.round_index <= ROUND_TOTAL):
            errs.append(f"Round index out of bounds at {where}")
        if self.s.gold_supply_remaining < 0:
            errs.append(f"Negative gold supply at {where}")
        if self.s.public_gold_pool < 0:
            errs.append(f"Negative public gold pool at {where}")
        if len(self.s.ore_deck) < 0 or len(self.s.ore_discard) < 0:
            errs.append(f"Negative ore pile length at {where}")

        for p in self.s.players:
            try:
                self.validate_player(p, where)
            except RuntimeError as e:
                errs.append(str(e))

        # Gold conservation
        player_gold = sum(p.gold_hand for p in self.s.players)
        if player_gold + self.s.public_gold_pool + self.s.gold_supply_remaining != GOLD_SUPPLY_TOTAL:
            errs.append(
                f"Gold invariant failed at {where}: players={player_gold}, "
                f"public_pool={self.s.public_gold_pool}, unminted={self.s.gold_supply_remaining}, "
                f"total={GOLD_SUPPLY_TOTAL}"
            )

        # Ore conservation
        ore_total = len(self.s.ore_deck) + len(self.s.ore_discard) + sum(len(p.ore_hand) for p in self.s.players)
        if ore_total != ORE_DECK_SIZE:
            errs.append(f"Ore invariant failed at {where}: total={ore_total}, expected={ORE_DECK_SIZE}")

        # Upgrade conservation
        for u in ALL_UPGRADES:
            remaining = self.upgrade_supply_remaining(u)
            owned = sum(self.upgrade_count(p, u) for p in self.s.players)
            if owned + remaining != UPGRADE_SUPPLY_PER_TYPE:
                errs.append(f"Upgrade invariant failed for {u} at {where}")

        for e in errs:
            self._warn_or_raise(e)

    def resolve_end_of_round(self) -> bool:
        self.resolve_market_auto_commerce()
        self.validate_state(f"end round {self.s.round_index + 1}")
        self.record_telemetry_snapshot(trigger="end_of_round", active_player=None)
        return False

    # ---- turn / game loop

    def run_turn(self, pid: int) -> None:
        p = self.s.players[pid]
        bot = self.bots[pid]
        p.bought_upgrade_types_turn.clear()

        self.log(
            f"  P{pid} {bot.name} turn start | cash={p.cash} gold={p.gold_hand} "
            f"ore={len(p.ore_hand)} held={len(p.commerce_held)} "
            f"upg(I={self.upgrade_count(p, UPGRADE_INDUSTRIALIST)},M={self.upgrade_count(p, UPGRADE_MERCHANT)}) "
            f"spot={self.spot_price()} public_pool={self.s.public_gold_pool} "
            f"unminted_gold={self.s.gold_supply_remaining}"
        )

        bot.pre_main_secondary(self, pid)

        legal = self.legal_main_actions(pid)
        buy_unit = self.spot_price() + EXCHANGE_BUY_FEE
        if buy_unit >= 0 and p.cash >= buy_unit and self.s.public_gold_pool <= 0:
            self.s.counters["times_exchange_buy_blocked_pool_shortage"] = (
                self.s.counters.get("times_exchange_buy_blocked_pool_shortage", 0) + 1
            )
        if not legal:
            self.log(f"    P{pid} no legal main action")
            self.validate_player(p, f"end turn P{pid}")
            self.record_telemetry_snapshot(trigger="turn_end", active_player=pid)
            return

        chosen = bot.choose_main_action(self, pid, legal)
        if chosen.kind == "PASS" and not ALLOW_PASS_MAIN:
            self.record_illegal_block(pid, "PASS not allowed")
            chosen = legal[0]
        if chosen not in legal:
            self.record_illegal_block(pid, f"illegal main choice {chosen}")
            chosen = legal[0]

        try:
            self.execute_main_action(pid, chosen)
        except IllegalActionError as e:
            self.record_illegal_block(pid, f"main blocked: {e}")
            executed = False
            for alt in legal:
                if alt == chosen:
                    continue
                try:
                    self.execute_main_action(pid, alt)
                    executed = True
                    break
                except IllegalActionError:
                    continue
            if not executed:
                self.log(f"    P{pid} all legal main actions failed")

        bot.post_main_secondary(self, pid)
        self.validate_player(p, f"end turn P{pid}")
        self.record_telemetry_snapshot(trigger="turn_end", active_player=pid)

    def run_game(self):
        self.s.round_index = 0
        while self.s.round_index < ROUND_TOTAL:
            self.maybe_apply_mania_bear_trigger()
            self.resolve_round_events()
            self.maybe_roll_market_die_round()
            self.log(
                f"  Round state: spot={self.spot_price()} public_pool={self.s.public_gold_pool} "
                f"unminted_gold={self.s.gold_supply_remaining} ore_deck={len(self.s.ore_deck)}"
            )

            first = (self.s.round_index % NUM_PLAYERS) if FIRST_PLAYER_ROTATES_EACH_ROUND else 0
            for off in range(NUM_PLAYERS):
                pid = (first + off) % NUM_PLAYERS
                self.sample_liquidity_pools()
                self.maybe_roll_market_die_turn(pid)
                self.run_turn(pid)

            endgame_now = self.resolve_end_of_round()
            self.round_spot_history.append(self.spot_price())
            self.s.round_index += 1
            if endgame_now:
                break

        final_nw = [self.net_worth(i) for i in range(NUM_PLAYERS)]
        best_nw = max(final_nw)
        top = [i for i, v in enumerate(final_nw) if v == best_nw]
        winner = self.rng.choice(top)
        self.log("=== FINAL SCORES ===")
        for i in range(NUM_PLAYERS):
            p = self.s.players[i]
            self.log(
                f"P{i} {p.bot_name}: NW={final_nw[i]} cash={p.cash} gold={p.gold_hand} "
                f"held_commerce={len(p.commerce_held)} ore={len(p.ore_hand)} upgrades={p.total_upgrade_count()}"
            )
        self.log(f"WINNER: P{winner}")
        self.record_telemetry_snapshot(trigger="game_end", active_player=None)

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
                    "ore_count": len(p.ore_hand),
                    "commerce_held": len(p.commerce_held),
                    "upgrades_total": p.total_upgrade_count(),
                    "upgrades_industrialist": self.upgrade_count(p, UPGRADE_INDUSTRIALIST),
                    "upgrades_merchant": self.upgrade_count(p, UPGRADE_MERCHANT),
                    "illegal_blocked": p.illegal_blocked_total,
                    "net_worth": final_nw[p.pid],
                    "debug": dict(p.bot_debug),
                }
                for p in self.s.players
            ],
            "counters": dict(self.s.counters),
            "gold_supply_remaining": self.s.gold_supply_remaining,
            "public_gold_pool": self.s.public_gold_pool,
            "public_gold_pool_peak": self.max_public_gold_pool,
            "public_gold_pool_avg_turn": (
                (self.public_pool_sum / float(self.public_pool_samples)) if self.public_pool_samples > 0 else 0.0
            ),
            "external_pool_avg_turn": (
                (self.external_pool_sum / float(self.external_pool_samples))
                if self.external_pool_samples > 0
                else 0.0
            ),
            "commerce_pile_remaining": len(self.s.commerce_pile),
            "phase_deck_remaining_by_phase": {ph: len(self.s.phase_decks[ph]) for ph in ("EARLY", "LATE", "BEAR")},
            "ore_deck_remaining": len(self.s.ore_deck),
            "integrity_warnings": len(self.integrity_warnings),
            "spot_by_round": list(self.round_spot_history),
            "spot_history": list(self.spot_history),
            "telemetry_history": list(self.s.telemetry_history),
            "telemetry_snapshots": len(self.s.telemetry_history),
            "spot_histogram": {str(level): self.spot_history.count(level) for level in TRACK_LEVELS},
            "gold_supply_total": GOLD_SUPPLY_TOTAL,
            "ore_deck_total": ORE_DECK_SIZE,
            "min_gold_supply_remaining": self.min_gold_supply_remaining,
            "min_ore_deck_remaining": self.min_ore_deck_remaining,
            "gold_peak_used": GOLD_SUPPLY_TOTAL - self.min_gold_supply_remaining,
            "ore_peak_used": ORE_DECK_SIZE - self.min_ore_deck_remaining,
            "gold_ran_out": self.min_gold_supply_remaining == 0,
            "ore_ran_out": self.min_ore_deck_remaining == 0,
        }
        return winner, final_state, list(self.s.logs)


# ============================================================================
# Public simulation API
# ============================================================================


BotFactory = Callable[[], BaseBot]
ScheduledGame = tuple[int, list[BotFactory]]
TRACKED_ACTION_KEYS = (
    "mines",
    "smelts",
    "exchange_buys",
    "exchange_sells",
    "commerce_fulfilled",
    "raise_capital",
)


def _instantiate_bot(factory: BotFactory) -> BaseBot:
    bot = factory()
    if not isinstance(bot, BaseBot):
        raise TypeError(f"Bot factory did not return BaseBot: {factory}")
    return bot


def _run_game_with_factories(
    seed: int,
    factories: list[BotFactory],
    log_enabled: bool,
    options: Optional[SimOptions] = None,
    strict: bool = False,
):
    bots = [_instantiate_bot(f) for f in factories]
    sim = Simulator(rng=random.Random(seed), bots=bots, log_enabled=log_enabled, options=options, strict=strict)
    return sim.run_game()


def simulate_game(seed: int, bots: Optional[list[BaseBot]] = None):
    sim = Simulator(rng=random.Random(seed), bots=bots, log_enabled=True)
    return sim.run_game()


def _mean(xs: list[float]) -> float:
    return statistics.mean(xs) if xs else 0.0


def _std(xs: list[float]) -> float:
    if len(xs) <= 1:
        return 0.0
    return statistics.pstdev(xs)


def _new_bot_metric() -> dict:
    return {
        "games": 0,
        "wins": 0,
        "seat_counts": [0] * NUM_PLAYERS,
        "nw": [],
        "cash": [],
        "gold": [],
        "ore": [],
        "commerce_held": [],
        "upg_ind": [],
        "upg_mer": [],
        "illegal": [],
        "action_counts": {k: 0 for k in TRACKED_ACTION_KEYS},
        "commerce_cards_seen": [],
        "commerce_actions_taken": [],
        "commerce_games_with_any": [],
        "commerce_contracts_fulfilled": [],
        "commerce_net_cash_delta": [],
        "commerce_gold_delta": [],
        "commerce_efficiency": [],
        "gold_from_smelt": [],
        "gold_from_exchange_buy": [],
        "gold_from_commerce": [],
        "gold_from_cash_settlement_proxy": [],
    }


def _action_freq(action_counts: dict[str, int], key: str) -> float:
    total = sum(action_counts.values())
    if total <= 0:
        return 0.0
    return float(action_counts.get(key, 0)) / float(total)


def _rows_from_metrics(metrics: dict[str, dict]) -> list[dict]:
    rows: list[dict] = []
    for name, m in metrics.items():
        games = int(m["games"])
        action_counts = m["action_counts"]
        avg_gold_smelt = _mean(m["gold_from_smelt"])
        avg_gold_buy = _mean(m["gold_from_exchange_buy"])
        avg_gold_commerce = _mean(m["gold_from_commerce"])
        avg_gold_proxy = _mean(m["gold_from_cash_settlement_proxy"])
        throughput_total = avg_gold_smelt + avg_gold_buy + avg_gold_commerce + avg_gold_proxy
        rows.append(
            {
                "bot": name,
                "games": games,
                "wins": int(m["wins"]),
                "win_rate": (float(m["wins"]) / float(games)) if games > 0 else 0.0,
                "avg_nw": _mean(m["nw"]),
                "std_nw": _std(m["nw"]),
                "avg_cash": _mean(m["cash"]),
                "avg_gold": _mean(m["gold"]),
                "avg_ore": _mean(m["ore"]),
                "avg_commerce_held": _mean(m["commerce_held"]),
                "avg_upg_industrialist": _mean(m["upg_ind"]),
                "avg_upg_merchant": _mean(m["upg_mer"]),
                "avg_illegal_blocked": _mean(m["illegal"]),
                "avg_commerce_cards_seen": _mean(m["commerce_cards_seen"]),
                "avg_commerce_actions_taken": _mean(m["commerce_actions_taken"]),
                "avg_commerce_game_usage_rate": _mean(m["commerce_games_with_any"]),
                "avg_commerce_contracts_fulfilled": _mean(m["commerce_contracts_fulfilled"]),
                "avg_commerce_net_cash_delta": _mean(m["commerce_net_cash_delta"]),
                "avg_commerce_gold_delta": _mean(m["commerce_gold_delta"]),
                "avg_commerce_efficiency": _mean(m["commerce_efficiency"]),
                "avg_gold_from_smelt": avg_gold_smelt,
                "avg_gold_from_exchange_buy": avg_gold_buy,
                "avg_gold_from_commerce": avg_gold_commerce,
                "avg_gold_from_cash_settlement_proxy": avg_gold_proxy,
                "share_gold_from_smelt": (avg_gold_smelt / throughput_total) if throughput_total > 0 else 0.0,
                "share_gold_from_exchange_buy": (avg_gold_buy / throughput_total) if throughput_total > 0 else 0.0,
                "share_gold_from_commerce": (avg_gold_commerce / throughput_total) if throughput_total > 0 else 0.0,
                "share_gold_from_cash_settlement_proxy": (avg_gold_proxy / throughput_total) if throughput_total > 0 else 0.0,
                "seat_counts": list(m["seat_counts"]),
                "freq_mine": _action_freq(action_counts, "mines"),
                "freq_smelt": _action_freq(action_counts, "smelts"),
                "freq_buy": _action_freq(action_counts, "exchange_buys"),
                "freq_sell": _action_freq(action_counts, "exchange_sells"),
                "freq_commerce": _action_freq(action_counts, "commerce_fulfilled"),
                "freq_raise": _action_freq(action_counts, "raise_capital"),
            }
        )
    rows.sort(key=lambda r: (r["win_rate"], r["avg_nw"]), reverse=True)
    return rows


def _merge_counters(dst: dict[str, int], src: dict[str, int]) -> None:
    for k, v in src.items():
        dst[k] = dst.get(k, 0) + int(v)


def evaluate_scheduled_games(
    games: list[ScheduledGame],
    expected_bot_names: Optional[list[str]] = None,
    options: Optional[SimOptions] = None,
    strict: bool = False,
) -> dict:
    metrics: dict[str, dict] = {}
    counters: dict[str, int] = {}
    ore_peak_used_vals: list[float] = []
    gold_peak_used_vals: list[float] = []
    public_pool_peak_vals: list[float] = []
    public_pool_avg_turn_vals: list[float] = []
    external_pool_avg_turn_vals: list[float] = []
    ore_ran_out_games = 0
    gold_ran_out_games = 0
    spot_by_round_accum: list[float] = [0.0 for _ in range(ROUND_TOTAL)]
    spot_by_round_counts: list[int] = [0 for _ in range(ROUND_TOTAL)]
    spot_hist: dict[int, int] = {level: 0 for level in UNIQUE_TRACK_LEVELS}

    if expected_bot_names:
        for name in expected_bot_names:
            metrics.setdefault(name, _new_bot_metric())

    for seed, lineup in games:
        winner, final_state, _ = _run_game_with_factories(
            seed,
            lineup,
            log_enabled=False,
            options=options,
            strict=strict,
        )
        winner_name = str(final_state["players"][winner]["bot"])
        metrics.setdefault(winner_name, _new_bot_metric())
        metrics[winner_name]["wins"] += 1

        for seat, p in enumerate(final_state["players"]):
            name = str(p["bot"])
            m = metrics.setdefault(name, _new_bot_metric())
            m["games"] += 1
            m["seat_counts"][seat] += 1
            m["nw"].append(float(p["net_worth"]))
            m["cash"].append(float(p["cash"]))
            m["gold"].append(float(p["gold_hand"]))
            m["ore"].append(float(p["ore_count"]))
            m["commerce_held"].append(float(p["commerce_held"]))
            m["upg_ind"].append(float(p["upgrades_industrialist"]))
            m["upg_mer"].append(float(p["upgrades_merchant"]))
            m["illegal"].append(float(p["illegal_blocked"]))
            debug = p.get("debug", {})
            for k in TRACKED_ACTION_KEYS:
                m["action_counts"][k] += int(debug.get(k, 0))
            commerce_seen = int(debug.get("commerce_cards_seen", 0))
            commerce_actions = int(debug.get("commerce_actions_taken", 0))
            commerce_fulfilled = int(debug.get("commerce_fulfilled", 0))
            cash_in = int(debug.get("commerce_cash_in", 0))
            cash_out = int(debug.get("commerce_cash_out", 0))
            gold_in = int(debug.get("commerce_gold_in", 0))
            gold_out = int(debug.get("commerce_gold_out", 0))
            net_cash = cash_out - cash_in
            net_gold = gold_out - gold_in
            commerce_nw_attr = net_cash + (net_gold * int(final_state.get("spot_price", 0))) + (
                commerce_fulfilled * int(COMMERCE_HOLD_ENDGAME_BONUS)
            )
            eff = (commerce_nw_attr / float(commerce_actions)) if commerce_actions > 0 else 0.0
            m["commerce_cards_seen"].append(float(commerce_seen))
            m["commerce_actions_taken"].append(float(commerce_actions))
            m["commerce_games_with_any"].append(1.0 if commerce_actions > 0 else 0.0)
            m["commerce_contracts_fulfilled"].append(float(commerce_fulfilled))
            m["commerce_net_cash_delta"].append(float(net_cash))
            m["commerce_gold_delta"].append(float(net_gold))
            m["commerce_efficiency"].append(float(eff))
            m["gold_from_smelt"].append(float(debug.get("gold_from_smelt", 0)))
            m["gold_from_exchange_buy"].append(float(debug.get("gold_from_exchange_buy", 0)))
            m["gold_from_commerce"].append(float(debug.get("gold_from_commerce", 0)))
            m["gold_from_cash_settlement_proxy"].append(float(debug.get("gold_from_cash_settlement_proxy", 0)))

        _merge_counters(counters, final_state.get("counters", {}))
        ore_peak_used_vals.append(float(final_state.get("ore_peak_used", 0)))
        gold_peak_used_vals.append(float(final_state.get("gold_peak_used", 0)))
        public_pool_peak_vals.append(float(final_state.get("public_gold_pool_peak", 0)))
        public_pool_avg_turn_vals.append(float(final_state.get("public_gold_pool_avg_turn", 0)))
        external_pool_avg_turn_vals.append(float(final_state.get("external_pool_avg_turn", 0)))
        if bool(final_state.get("ore_ran_out", False)):
            ore_ran_out_games += 1
        if bool(final_state.get("gold_ran_out", False)):
            gold_ran_out_games += 1
        for i, v in enumerate(final_state.get("spot_by_round", [])):
            if i >= ROUND_TOTAL:
                break
            spot_by_round_accum[i] += float(v)
            spot_by_round_counts[i] += 1
        for k, v in final_state.get("spot_histogram", {}).items():
            try:
                level = int(k)
            except ValueError:
                continue
            spot_hist[level] = spot_hist.get(level, 0) + int(v)

    rows = _rows_from_metrics(metrics)
    avg_spot_by_round = [
        (spot_by_round_accum[i] / float(spot_by_round_counts[i])) if spot_by_round_counts[i] > 0 else 0.0
        for i in range(ROUND_TOTAL)
    ]
    game_n = max(1, len(games))
    return {
        "games": len(games),
        "rows": rows,
        "metrics": metrics,
        "counters": counters,
        "avg_spot_by_round": avg_spot_by_round,
        "time_at_each_spot_level": {int(level): int(spot_hist.get(level, 0)) for level in UNIQUE_TRACK_LEVELS},
        "component_runout": {
            "ore_peak_used_avg": _mean(ore_peak_used_vals),
            "gold_peak_used_avg": _mean(gold_peak_used_vals),
            "public_pool_peak_avg": _mean(public_pool_peak_vals),
            "public_pool_avg_turn": _mean(public_pool_avg_turn_vals),
            "external_pool_avg_turn": _mean(external_pool_avg_turn_vals),
            "ore_ran_out_games": ore_ran_out_games,
            "gold_ran_out_games": gold_ran_out_games,
            "ore_ran_out_rate": ore_ran_out_games / float(game_n),
            "gold_ran_out_rate": gold_ran_out_games / float(game_n),
        },
    }


def _normalize_games(requested_games: int, cycle_size: int) -> int:
    if requested_games <= 0:
        raise ValueError("games must be positive")
    if cycle_size <= 0:
        raise ValueError("cycle_size must be positive")
    if requested_games % cycle_size == 0:
        return requested_games
    return int(math.ceil(float(requested_games) / float(cycle_size)) * cycle_size)


def _seed_list(count: int, base_seed: int) -> list[int]:
    rng = random.Random(base_seed)
    return [rng.randrange(1, 2**63 - 1) for _ in range(max(0, count))]


def build_balanced_pooled_schedule(
    bot_factories: list[BotFactory],
    requested_games: int,
    base_seed: int,
) -> tuple[list[ScheduledGame], int]:
    bot_count = len(bot_factories)
    if bot_count == 0:
        return [], 0
    if bot_count % NUM_PLAYERS != 0:
        raise ValueError("League bot count must be divisible by NUM_PLAYERS for exact seat balancing")

    cycle_games = bot_count  # one full cycle => every bot appears once per seat.
    effective_games = _normalize_games(requested_games, cycle_games)

    perm_rng = random.Random(base_seed ^ 0x51A7E123)
    seed_rng = random.Random(base_seed ^ 0xA17E5EED)
    schedule: list[ScheduledGame] = []

    while len(schedule) < effective_games:
        idxs = list(range(bot_count))
        perm_rng.shuffle(idxs)
        groups = [idxs[i : i + NUM_PLAYERS] for i in range(0, bot_count, NUM_PLAYERS)]
        # Common random seeds for all groups in this cycle (fairness across candidates/matchups).
        rotation_seeds = [seed_rng.randrange(1, 2**63 - 1) for _ in range(NUM_PLAYERS)]
        for group in groups:
            for rot in range(NUM_PLAYERS):
                seats = group[rot:] + group[:rot]
                lineup = [bot_factories[i] for i in seats]
                schedule.append((rotation_seeds[rot], lineup))
                if len(schedule) >= effective_games:
                    break
            if len(schedule) >= effective_games:
                break

    return schedule, effective_games


def build_fixed_matchup_schedule(
    lineup_factories: list[BotFactory],
    requested_games: int,
    base_seed: int,
) -> tuple[list[ScheduledGame], int]:
    if len(lineup_factories) != NUM_PLAYERS:
        raise ValueError(f"Fixed matchup requires exactly {NUM_PLAYERS} bots")
    effective_games = _normalize_games(requested_games, NUM_PLAYERS)
    seed_count = effective_games // NUM_PLAYERS
    seeds = _seed_list(seed_count, base_seed)
    schedule: list[ScheduledGame] = []
    for seed in seeds:
        for rot in range(NUM_PLAYERS):
            lineup = lineup_factories[rot:] + lineup_factories[:rot]
            schedule.append((seed, lineup))
    return schedule, effective_games


def build_fixed_matchup_schedule_from_seeds(
    lineup_factories: list[BotFactory],
    seeds: list[int],
) -> list[ScheduledGame]:
    if len(lineup_factories) != NUM_PLAYERS:
        raise ValueError(f"Fixed matchup requires exactly {NUM_PLAYERS} bots")
    schedule: list[ScheduledGame] = []
    for seed in seeds:
        for rot in range(NUM_PLAYERS):
            lineup = lineup_factories[rot:] + lineup_factories[:rot]
            schedule.append((seed, lineup))
    return schedule


def simulate_many(N: int, base_seed: int, include_random_seat: int = -1, include_ultimate_seat: int = -1):
    """
    Legacy seat-index aggregate API retained for compatibility with existing tooling.
    """
    wins = [0] * NUM_PLAYERS
    nw_vals = [[] for _ in range(NUM_PLAYERS)]
    cash_vals = [[] for _ in range(NUM_PLAYERS)]
    gold_vals = [[] for _ in range(NUM_PLAYERS)]
    ore_vals = [[] for _ in range(NUM_PLAYERS)]
    commerce_held_vals = [[] for _ in range(NUM_PLAYERS)]
    upgrades_industrialist_vals = [[] for _ in range(NUM_PLAYERS)]
    upgrades_merchant_vals = [[] for _ in range(NUM_PLAYERS)]
    illegal_vals = [[] for _ in range(NUM_PLAYERS)]
    action_counts = [{k: 0 for k in TRACKED_ACTION_KEYS} for _ in range(NUM_PLAYERS)]
    agg_counters: Dict[str, int] = {}
    ore_peak_used_vals: list[float] = []
    gold_peak_used_vals: list[float] = []
    public_pool_peak_vals: list[float] = []
    public_pool_avg_turn_vals: list[float] = []
    external_pool_avg_turn_vals: list[float] = []
    ore_ran_out_games = 0
    gold_ran_out_games = 0

    for g in range(N):
        seed = base_seed + g
        bots = make_bots(include_random_seat=include_random_seat, include_ultimate_seat=include_ultimate_seat)
        winner, st, _log = simulate_game(seed, bots=bots)
        wins[winner] += 1
        for p in st["players"]:
            i = p["pid"]
            nw_vals[i].append(float(p["net_worth"]))
            cash_vals[i].append(float(p["cash"]))
            gold_vals[i].append(float(p["gold_hand"]))
            ore_vals[i].append(float(p["ore_count"]))
            commerce_held_vals[i].append(float(p["commerce_held"]))
            upgrades_industrialist_vals[i].append(float(p["upgrades_industrialist"]))
            upgrades_merchant_vals[i].append(float(p["upgrades_merchant"]))
            illegal_vals[i].append(float(p["illegal_blocked"]))
            debug = p.get("debug", {})
            for k in TRACKED_ACTION_KEYS:
                action_counts[i][k] += int(debug.get(k, 0))
        for k, v in st["counters"].items():
            agg_counters[k] = agg_counters.get(k, 0) + int(v)
        ore_peak_used_vals.append(float(st.get("ore_peak_used", 0)))
        gold_peak_used_vals.append(float(st.get("gold_peak_used", 0)))
        public_pool_peak_vals.append(float(st.get("public_gold_pool_peak", 0)))
        public_pool_avg_turn_vals.append(float(st.get("public_gold_pool_avg_turn", 0)))
        external_pool_avg_turn_vals.append(float(st.get("external_pool_avg_turn", 0)))
        if bool(st.get("ore_ran_out", False)):
            ore_ran_out_games += 1
        if bool(st.get("gold_ran_out", False)):
            gold_ran_out_games += 1

    per_player = []
    for i in range(NUM_PLAYERS):
        ac = action_counts[i]
        per_player.append(
            {
                "pid": i,
                "win_rate": wins[i] / N,
                "avg_nw": _mean(nw_vals[i]),
                "std_nw": _std(nw_vals[i]),
                "avg_cash": _mean(cash_vals[i]),
                "avg_gold": _mean(gold_vals[i]),
                "avg_ore": _mean(ore_vals[i]),
                "avg_commerce_held": _mean(commerce_held_vals[i]),
                "avg_upg_industrialist": _mean(upgrades_industrialist_vals[i]),
                "avg_upg_merchant": _mean(upgrades_merchant_vals[i]),
                "avg_illegal_blocked": _mean(illegal_vals[i]),
                "freq_mine": _action_freq(ac, "mines"),
                "freq_smelt": _action_freq(ac, "smelts"),
                "freq_buy": _action_freq(ac, "exchange_buys"),
                "freq_sell": _action_freq(ac, "exchange_sells"),
                "freq_commerce": _action_freq(ac, "commerce_fulfilled"),
                "freq_raise": _action_freq(ac, "raise_capital"),
            }
        )
    out = {
        "N": N,
        "base_seed": base_seed,
        "wins": wins,
        "per_player": per_player,
        "counters": agg_counters,
        "component_runout": {
            "ore_peak_used_avg": _mean(ore_peak_used_vals),
            "gold_peak_used_avg": _mean(gold_peak_used_vals),
            "public_pool_peak_avg": _mean(public_pool_peak_vals),
            "public_pool_avg_turn": _mean(public_pool_avg_turn_vals),
            "external_pool_avg_turn": _mean(external_pool_avg_turn_vals),
            "ore_ran_out_games": ore_ran_out_games,
            "gold_ran_out_games": gold_ran_out_games,
            "ore_ran_out_rate": ore_ran_out_games / float(max(1, N)),
            "gold_ran_out_rate": gold_ran_out_games / float(max(1, N)),
        },
    }

    print("\n=== SIMULATE_MANY COMPONENT REPORT ===")
    tgsz = int(agg_counters.get("times_gold_supply_hit_zero", 0))
    print(
        f"times_gold_supply_hit_zero total={tgsz} avg/game={tgsz / float(max(1, N)):.4f}"
    )
    cr = out["component_runout"]
    print(
        f"ore_cards peak(avg used)={cr['ore_peak_used_avg']:.2f}/{ORE_DECK_SIZE} "
        f"ran_out={cr['ore_ran_out_games']}/{N} ({100.0 * cr['ore_ran_out_rate']:.2f}%)"
    )
    print(
        f"gold_bars peak(avg used)={cr['gold_peak_used_avg']:.2f}/{GOLD_SUPPLY_TOTAL} "
        f"ran_out={cr['gold_ran_out_games']}/{N} ({100.0 * cr['gold_ran_out_rate']:.2f}%)"
    )
    print(
        f"public_gold_pool avg_turn={cr['public_pool_avg_turn']:.2f} "
        f"avg_peak={cr['public_pool_peak_avg']:.2f} "
        f"| external_pool avg_turn={cr['external_pool_avg_turn']:.2f}"
    )
    print("existing_physical_limit_counters:")
    for k in sorted(agg_counters):
        v = int(agg_counters[k])
        print(f"  {k:40s} total={v:8d} avg/game={v / float(max(1, N)):8.4f}")
    return out


def run_league_evaluation(
    requested_games: int = LEAGUE_DEFAULT_GAMES,
    base_seed: int = DEFAULT_BASE_SEED,
    league_classes: Optional[list[Type[BaseBot]]] = None,
) -> dict:
    classes = league_classes or LEAGUE_BOT_CLASSES
    factories: list[BotFactory] = [cls for cls in classes]
    schedule, effective_games = build_balanced_pooled_schedule(factories, requested_games, base_seed)
    expected_names = [cls.name for cls in classes]
    result = evaluate_scheduled_games(schedule, expected_bot_names=expected_names)
    result["requested_games"] = requested_games
    result["effective_games"] = effective_games
    result["base_seed"] = base_seed
    return result


def _new_seat_metric() -> dict:
    return {
        "wins": 0,
        "nw": [],
        "cash": [],
        "gold": [],
        "ore": [],
        "upg_ind": [],
        "upg_mer": [],
        "illegal": [],
        "action_counts": {k: 0 for k in TRACKED_ACTION_KEYS},
    }


def simulate_mirror(
    bot_cls: Type[BaseBot],
    requested_games: int = 10_000,
    base_seed: int = DEFAULT_BASE_SEED,
    options: Optional[SimOptions] = None,
    strict: bool = False,
) -> dict:
    if requested_games <= 0:
        raise ValueError("requested_games must be positive")

    seeds = _seed_list(requested_games, base_seed)
    per_seat = [_new_seat_metric() for _ in range(NUM_PLAYERS)]
    counters: dict[str, int] = {}
    ore_peak_used_vals: list[float] = []
    gold_peak_used_vals: list[float] = []
    public_pool_peak_vals: list[float] = []
    public_pool_avg_turn_vals: list[float] = []
    external_pool_avg_turn_vals: list[float] = []
    ore_ran_out_games = 0
    gold_ran_out_games = 0

    lineup_factories: list[BotFactory] = [bot_cls for _ in range(NUM_PLAYERS)]

    for seed in seeds:
        winner, final_state, _ = _run_game_with_factories(
            seed,
            lineup_factories,
            log_enabled=False,
            options=options,
            strict=strict,
        )
        per_seat[winner]["wins"] += 1
        for seat, p in enumerate(final_state["players"]):
            m = per_seat[seat]
            m["nw"].append(float(p["net_worth"]))
            m["cash"].append(float(p["cash"]))
            m["gold"].append(float(p["gold_hand"]))
            m["ore"].append(float(p["ore_count"]))
            m["upg_ind"].append(float(p["upgrades_industrialist"]))
            m["upg_mer"].append(float(p["upgrades_merchant"]))
            m["illegal"].append(float(p["illegal_blocked"]))
            debug = p.get("debug", {})
            for k in TRACKED_ACTION_KEYS:
                m["action_counts"][k] += int(debug.get(k, 0))
        _merge_counters(counters, final_state.get("counters", {}))
        ore_peak_used_vals.append(float(final_state.get("ore_peak_used", 0)))
        gold_peak_used_vals.append(float(final_state.get("gold_peak_used", 0)))
        public_pool_peak_vals.append(float(final_state.get("public_gold_pool_peak", 0)))
        public_pool_avg_turn_vals.append(float(final_state.get("public_gold_pool_avg_turn", 0)))
        external_pool_avg_turn_vals.append(float(final_state.get("external_pool_avg_turn", 0)))
        if bool(final_state.get("ore_ran_out", False)):
            ore_ran_out_games += 1
        if bool(final_state.get("gold_ran_out", False)):
            gold_ran_out_games += 1

    rows: list[dict] = []
    for seat in range(NUM_PLAYERS):
        m = per_seat[seat]
        avg_actions = {k: (m["action_counts"][k] / float(requested_games)) for k in TRACKED_ACTION_KEYS}
        rows.append(
            {
                "seat": seat,
                "games": requested_games,
                "wins": int(m["wins"]),
                "win_rate": float(m["wins"]) / float(requested_games),
                "avg_nw": _mean(m["nw"]),
                "std_nw": _std(m["nw"]),
                "avg_cash": _mean(m["cash"]),
                "avg_gold": _mean(m["gold"]),
                "avg_ore": _mean(m["ore"]),
                "avg_upg_industrialist": _mean(m["upg_ind"]),
                "avg_upg_merchant": _mean(m["upg_mer"]),
                "avg_illegal_blocked": _mean(m["illegal"]),
                "avg_actions": avg_actions,
            }
        )

    win_rates = [r["win_rate"] for r in rows]
    overall_avg_nw = _mean([x for r in rows for x in [r["avg_nw"]]])
    overall_avg_merchant = _mean([r["avg_upg_merchant"] for r in rows])
    overall_avg_total_actions = _mean([sum(r["avg_actions"].values()) for r in rows])

    return {
        "bot": bot_cls.name,
        "requested_games": requested_games,
        "base_seed": base_seed,
        "first_player_rotation_enabled": FIRST_PLAYER_ROTATES_EACH_ROUND,
        "rows": rows,
        "win_rate_spread": (max(win_rates) - min(win_rates)) if win_rates else 0.0,
        "overall_avg_nw": overall_avg_nw,
        "overall_avg_merchant_purchases": overall_avg_merchant,
        "overall_avg_total_actions": overall_avg_total_actions,
        "counters": counters,
        "component_runout": {
            "ore_peak_used_avg": _mean(ore_peak_used_vals),
            "gold_peak_used_avg": _mean(gold_peak_used_vals),
            "public_pool_peak_avg": _mean(public_pool_peak_vals),
            "public_pool_avg_turn": _mean(public_pool_avg_turn_vals),
            "external_pool_avg_turn": _mean(external_pool_avg_turn_vals),
            "ore_ran_out_games": ore_ran_out_games,
            "gold_ran_out_games": gold_ran_out_games,
            "ore_ran_out_rate": ore_ran_out_games / float(max(1, requested_games)),
            "gold_ran_out_rate": gold_ran_out_games / float(max(1, requested_games)),
        },
    }


def run_merchant_cost_sweep(
    bot_cls: Type[BaseBot],
    merchant_costs: list[int],
    requested_games: int = 10_000,
    base_seed: int = DEFAULT_BASE_SEED,
) -> list[dict]:
    global UPGRADE_COST_MERCHANT
    if not merchant_costs:
        return []
    original_cost = int(UPGRADE_COST_MERCHANT)
    rows: list[dict] = []
    try:
        for c in merchant_costs:
            UPGRADE_COST_MERCHANT = int(c)
            mirror = simulate_mirror(bot_cls=bot_cls, requested_games=requested_games, base_seed=base_seed)
            rows.append(
                {
                    "merchant_cost": int(c),
                    "win_rate_spread": mirror["win_rate_spread"],
                    "avg_nw_overall": mirror["overall_avg_nw"],
                    "avg_merchant_purchases": mirror["overall_avg_merchant_purchases"],
                    "avg_total_actions": mirror["overall_avg_total_actions"],
                }
            )
    finally:
        UPGRADE_COST_MERCHANT = original_cost
    return rows


def _fmt_actions_avg(avg_actions: dict[str, float]) -> str:
    return (
        f"M={avg_actions.get('mines', 0.0):.2f} "
        f"Sm={avg_actions.get('smelts', 0.0):.2f} "
        f"Buy={avg_actions.get('exchange_buys', 0.0):.2f} "
        f"Sell={avg_actions.get('exchange_sells', 0.0):.2f} "
        f"Com={avg_actions.get('commerce_fulfilled', 0.0):.2f} "
        f"Raise={avg_actions.get('raise_capital', 0.0):.2f}"
    )


def print_mirror_results(result: dict) -> None:
    print("\n=== MIRROR SELF-PLAY ===")
    print(
        f"bot={result['bot']} games={result['requested_games']} seed={result['base_seed']} "
        f"first_player_rotation_enabled={result['first_player_rotation_enabled']}"
    )
    print("Seat | Win%   | AvgNW  | StdNW  | AvgUpgradesBought(I,M) | AvgActions | AvgIllegalBlocked")
    print("-" * 126)
    for r in result["rows"]:
        print(
            f"{r['seat']:>4d} | {100.0 * r['win_rate']:6.2f} | {r['avg_nw']:6.1f} | {r['std_nw']:6.1f} | "
            f"({r['avg_upg_industrialist']:.2f},{r['avg_upg_merchant']:.2f})"
            f"{' ' * 9}| {_fmt_actions_avg(r['avg_actions'])} | {r['avg_illegal_blocked']:.4f}"
        )
    print(f"Win-rate spread (max-min): {100.0 * result['win_rate_spread']:.3f}%")
    cr = result.get("component_runout", {})
    if cr:
        print(
            "Component runout: "
            f"ore_peak_used_avg={cr.get('ore_peak_used_avg',0.0):.2f}/{ORE_DECK_SIZE} "
            f"ore_ran_out={cr.get('ore_ran_out_games',0)}/{max(1,result['requested_games'])} "
            f"({100.0 * cr.get('ore_ran_out_rate',0.0):.2f}%) | "
                f"gold_peak_used_avg={cr.get('gold_peak_used_avg',0.0):.2f}/{GOLD_SUPPLY_TOTAL} "
                f"gold_ran_out={cr.get('gold_ran_out_games',0)}/{max(1,result['requested_games'])} "
                f"({100.0 * cr.get('gold_ran_out_rate',0.0):.2f}%) | "
                f"public_pool_avg_turn={cr.get('public_pool_avg_turn',0.0):.2f} "
                f"public_pool_peak_avg={cr.get('public_pool_peak_avg',0.0):.2f} "
                f"external_pool_avg_turn={cr.get('external_pool_avg_turn',0.0):.2f}"
        )
    print("\nAggregate counters:")
    for k in sorted(result["counters"]):
        v = int(result["counters"][k])
        print(f"{k:40s} total={v:8d}  avg/game={v / max(1, result['requested_games']):8.4f}")


def print_merchant_cost_sweep(rows: list[dict], requested_games: int, bot_name: str) -> None:
    print("\n=== MERCHANT COST SENSITIVITY SWEEP ===")
    print(f"bot={bot_name} games_per_cost={requested_games}")
    print("MerchantCost | Win% spread | AvgNW overall | Avg Merchant purchases | Avg total actions")
    print("-" * 90)
    for r in rows:
        print(
            f"{r['merchant_cost']:12d} | {100.0 * r['win_rate_spread']:10.3f}% | "
            f"{r['avg_nw_overall']:13.2f} | {r['avg_merchant_purchases']:22.4f} | {r['avg_total_actions']:17.4f}"
        )


def _lookup_row(rows: list[dict], bot_name: str) -> Optional[dict]:
    for r in rows:
        if r.get("bot") == bot_name:
            return r
    return None


def run_commerce_sweep(
    requested_games: int = COMMERCE_SWEEP_DEFAULT_GAMES,
    base_seed: int = DEFAULT_BASE_SEED,
    payout_scales: Optional[list[float]] = None,
    gold_rate_scales: Optional[list[float]] = None,
    add_rates: Optional[list[int]] = None,
    merchant_costs: Optional[list[int]] = None,
) -> dict:
    global UPGRADE_COST_MERCHANT
    payout_vals = payout_scales or [0.9, 1.0, 1.1]
    gold_vals = gold_rate_scales or [0.9, 1.0]
    add_vals = add_rates or [0, 2, 4]
    mcost_vals = merchant_costs or [int(UPGRADE_COST_MERCHANT)]
    combos = list(itertools.product(payout_vals, gold_vals, add_vals, mcost_vals))

    rows: list[dict] = []
    original_merchant = int(UPGRADE_COST_MERCHANT)
    try:
        for idx, (payout_k, gold_k, add_rate, merchant_cost) in enumerate(combos, start=1):
            UPGRADE_COST_MERCHANT = int(merchant_cost)
            options = SimOptions(
                commerce_payout_scale=float(payout_k),
                commerce_gold_rate_scale=float(gold_k),
                commerce_add_rate=int(add_rate),
            )
            mirror = simulate_mirror(
                bot_cls=UpgradeROI_v4,
                requested_games=requested_games,
                base_seed=base_seed,
                options=options,
                strict=False,
            )
            schedule, effective_games = build_fixed_matchup_schedule(
                [UpgradeROI_v4_Competitor, UpgradeROI_v4, UpgradeROI_v4, UpgradeROI_v4],
                requested_games,
                base_seed,
            )
            eval_match = evaluate_scheduled_games(
                schedule,
                expected_bot_names=[UpgradeROI_v4_Competitor.name, UpgradeROI_v4.name],
                options=options,
                strict=False,
            )
            cand = _lookup_row(eval_match["rows"], UpgradeROI_v4_Competitor.name)
            if cand is None:
                continue
            dominance_win = float(cand["win_rate"]) - 0.25
            dominance_nw = float(cand["avg_nw"]) - float(mirror["overall_avg_nw"])
            commerce_used_ok = (
                float(cand["avg_commerce_game_usage_rate"]) >= 0.20
                or float(cand["avg_commerce_contracts_fulfilled"]) >= 1.0
            )
            goal_met = (dominance_win <= 0.03) and (dominance_nw <= 150.0) and commerce_used_ok
            penalty = max(0.0, dominance_win - 0.03) * 10000.0 + max(0.0, dominance_nw - 150.0)
            rows.append(
                {
                    "combo_index": idx,
                    "payout_scale": float(payout_k),
                    "gold_rate_scale": float(gold_k),
                    "commerce_add_rate": int(add_rate),
                    "merchant_cost": int(merchant_cost),
                    "effective_games": int(effective_games),
                    "mirror_avg_nw": float(mirror["overall_avg_nw"]),
                    "v4_win_rate": float(cand["win_rate"]),
                    "v4_avg_nw": float(cand["avg_nw"]),
                    "dominance_win_vs_25": dominance_win,
                    "dominance_nw_vs_mirror": dominance_nw,
                    "v4_commerce_use_rate": float(cand["avg_commerce_game_usage_rate"]),
                    "v4_avg_commerce_actions": float(cand["avg_commerce_actions_taken"]),
                    "v4_avg_commerce_contracts": float(cand["avg_commerce_contracts_fulfilled"]),
                    "v4_share_gold_smelt": float(cand["share_gold_from_smelt"]),
                    "v4_share_gold_exchange_buy": float(cand["share_gold_from_exchange_buy"]),
                    "v4_share_gold_commerce": float(cand["share_gold_from_commerce"]),
                    "v4_share_gold_cash_proxy": float(cand["share_gold_from_cash_settlement_proxy"]),
                    "goal_met": bool(goal_met),
                    "goal_penalty": float(penalty),
                }
            )
    finally:
        UPGRADE_COST_MERCHANT = original_merchant

    rows.sort(
        key=lambda r: (
            0 if r["goal_met"] else 1,
            r["goal_penalty"],
            abs(r["dominance_win_vs_25"]),
            abs(r["dominance_nw_vs_mirror"]),
            -r["v4_commerce_use_rate"],
        )
    )
    return {
        "requested_games": requested_games,
        "base_seed": base_seed,
        "rows": rows,
        "top5": rows[:5],
    }


def print_commerce_sweep(rep: dict) -> None:
    print("\n=== COMMERCE SWEEP ===")
    print(f"games_per_combo={rep['requested_games']} base_seed={rep['base_seed']} combos={len(rep['rows'])}")
    print(
        "k_cash | g_gold | add | m_cost | v4_win% | v4_avgNW | mirror_avgNW | dWin(vs25) | dNW(vsMirror) | "
        "comm_use% | gold_from_commerce% | goal"
    )
    print("-" * 164)
    for r in rep["rows"]:
        print(
            f"{r['payout_scale']:6.2f} | {r['gold_rate_scale']:6.2f} | {r['commerce_add_rate']:3d} | "
            f"{r['merchant_cost']:6d} | {100.0 * r['v4_win_rate']:7.2f} | {r['v4_avg_nw']:8.1f} | "
            f"{r['mirror_avg_nw']:11.1f} | {100.0 * r['dominance_win_vs_25']:9.2f}% | "
            f"{r['dominance_nw_vs_mirror']:13.1f} | {100.0 * r['v4_commerce_use_rate']:8.2f}% | "
            f"{100.0 * r['v4_share_gold_commerce']:18.2f}% | {'YES' if r['goal_met'] else 'NO'}"
        )
    if rep["top5"]:
        print("\nTop 5 settings (goal-focused):")
        for i, r in enumerate(rep["top5"], start=1):
            print(
                f"{i}. k={r['payout_scale']:.2f}, g={r['gold_rate_scale']:.2f}, add={r['commerce_add_rate']}, "
                f"merchant={r['merchant_cost']}, v4_win={100.0 * r['v4_win_rate']:.2f}%, "
                f"dWin={100.0 * r['dominance_win_vs_25']:.2f}%, dNW={r['dominance_nw_vs_mirror']:.1f}, "
                f"comm_use={100.0 * r['v4_commerce_use_rate']:.2f}%"
            )


def explain_upgrade_roi_logic() -> list[str]:
    t = BOT_TUNABLES["ULTIMATE_RATIONAL"]
    lines: list[str] = []
    lines.append("UpgradeROI policy = UltimateRationalBot with identical logic (name alias only).")
    lines.append("Policy entrypoints:")
    lines.append("  - pre_main_secondary(): sells junk ore, then maybe_buy_upgrades(reserve_pre).")
    lines.append("  - choose_main_action(): scores all legal actions via _estimate_action_value(); picks max with tie-breakers.")
    lines.append("  - post_main_secondary(): maybe_buy_upgrades(reserve_post).")
    lines.append("Action scoring core (_estimate_action_value):")
    lines.append("  - MINE: expected ore draw value from remaining deck + scarcity bonus.")
    lines.append("  - REFINE: immediate (spot - smelt_cost) + carry if future spot projected above current.")
    lines.append("  - EXCHANGE_BUY: immediate cash delta + mark-to-market impact after +1 spot move + carry.")
    lines.append("  - EXCHANGE_SELL: immediate revenue + post -1 spot inventory effect + avoid-future-loss bonus.")
    lines.append("  - COMMERCE: input/output cash+gold valuation + commerce endgame bonus + ore/diamond opportunity shadow.")
    lines.append("  - RAISE_CAPITAL: fallback liquidity value (+extra in BEAR / low-cash states).")
    lines.append("Phase/price tie-breakers:")
    lines.append("  - EARLY/LATE and spot<=300: selling actions penalized unless liquidity stressed.")
    lines.append("  - BEAR or spot>=500: gold-acquisition penalized unless commerce is underpriced.")
    lines.append("Liquidity guard:")
    lines.append(
        f"  - Buffer={int(t['liquidity_buffer'])}; low post-action cash incurs penalty {t['liquidity_penalty_per_dollar']}/$."
    )
    lines.append("Upgrade valuation (_estimate_upgrade_roi):")
    lines.append("  - Industrialist ROI = expected_extra_produce_turns * best_produce_value - upgrade_cost - margin.")
    lines.append("  - Merchant ROI = expected_extra_trade_turns * extra_trade_value + arb_bonus - upgrade_cost - margin.")
    lines.append("Decision thresholds (BOT_TUNABLES['ULTIMATE_RATIONAL']):")
    lines.append(
        f"  - phase_drift_steps={t['phase_drift_steps']}, horizon_rounds={int(t['horizon_rounds'])}, "
        f"future_weight={t['future_weight']}"
    )
    lines.append(
        f"  - sell_penalty_low_spot={t['sell_penalty_low_spot']}, acquire_penalty_bear={t['acquire_penalty_bear']}, "
        f"acquire_penalty_high_spot={t['acquire_penalty_high_spot']}"
    )
    lines.append(
        f"  - underpriced_commerce_discount={t['underpriced_commerce_discount']}, "
        f"industrialist_roi_margin={t['industrialist_roi_margin']}, merchant_roi_margin={t['merchant_roi_margin']}"
    )
    lines.append("Concise decision trace (deterministic):")
    lines.append("  1) Enumerate legal main actions.")
    lines.append("  2) Compute EV-like score per action.")
    lines.append("  3) Apply phase/price and liquidity penalties.")
    lines.append("  4) Pick highest score.")
    lines.append("  5) If best<0, fallback to Raise Capital or Mine depending on phase/liquidity.")
    return lines


def print_upgrade_roi_explanation() -> None:
    print("\n=== UPGRADEROI DECISION TRACE (CODE-LEVEL) ===")
    for line in explain_upgrade_roi_logic():
        print(line)


def _remaining_commerce_deck_count(sim: Simulator) -> int:
    return sum(len(sim.s.phase_decks[ph]) for ph in ("EARLY", "LATE", "BEAR"))


def _upgrade_supply_snapshot(sim: Simulator) -> dict[str, int]:
    return {u: sim.upgrade_supply_remaining(u) for u in ALL_UPGRADES}


def _ultimate_action_breakdown(bot: UltimateRationalBot, sim: Simulator, pid: int, action: Action) -> dict:
    cfg = BOT_TUNABLES["ULTIMATE_RATIONAL"]
    p = sim.s.players[pid]
    spot = float(sim.spot_price())
    horizon = int(cfg["horizon_rounds"])
    future_spot = bot._expected_spot(sim, horizon)
    future_w = float(cfg["future_weight"])
    phase = sim.phase()

    cash = float(p.cash)
    gold = float(p.gold_hand)
    raw = -1e9
    post_cash = cash
    detail: dict[str, float | str] = {"phase": phase, "spot": spot, "future_spot": future_spot}

    if action.kind == "MINE":
        draw_ev = bot._expected_draw_ore_value(sim)
        scarcity = 1.0 - (len(sim.s.ore_deck) / float(max(1, ORE_DECK_SIZE)))
        raw = draw_ev + 25.0 * scarcity
        detail.update({"draw_ev": draw_ev, "scarcity_bonus": 25.0 * scarcity})
    elif action.kind == "REFINE":
        ref = sim.refinable_cards(p)
        if ref:
            cash_left = int(p.cash)
            smelt_count = 0
            cost_total = 0.0
            for cost, _idx, _name in ref:
                if cost > cash_left:
                    continue
                cash_left -= int(cost)
                cost_total += float(cost)
                smelt_count += 1
                if smelt_count >= SMELT_CAPACITY_BASE:
                    break
            delivered = min(smelt_count, sim.s.gold_supply_remaining)
            carry = future_w * max(0.0, future_spot - spot) * float(max(0, delivered))
            raw = (spot * float(smelt_count) - cost_total) + carry
            post_cash = float(cash_left)
            detail.update({"smelt_count": float(smelt_count), "refine_cost_total": cost_total, "carry": carry})
    elif action.kind == "EXCHANGE_BUY":
        q = 1
        next_idx = min(len(TRACK_LEVELS) - 1, sim.s.spot_idx + 1)
        next_spot = float(TRACK_LEVELS[next_idx])
        pay = (spot + float(EXCHANGE_BUY_FEE)) * float(q)
        delivered = float(min(q, sim.s.public_gold_pool))
        cash_delta = -pay if delivered > 0 else 0.0
        immediate = cash_delta + (gold + delivered) * (next_spot - spot)
        carry = future_w * max(0.0, future_spot - next_spot) * (gold + delivered)
        raw = immediate + carry
        post_cash = cash + cash_delta
        detail.update(
            {
                "qty": float(q),
                "cash_delta": cash_delta,
                "immediate": immediate,
                "carry": carry,
                "next_spot": next_spot,
                "delivered_gold": delivered,
            }
        )
    elif action.kind == "EXCHANGE_SELL":
        q = 1
        if p.gold_hand >= q:
            next_idx = max(0, sim.s.spot_idx - 1)
            next_spot = float(TRACK_LEVELS[next_idx])
            revenue = max(0.0, spot - float(EXCHANGE_SELL_FEE)) * float(q)
            immediate = revenue + (gold - float(q)) * (next_spot - spot)
            avoid_loss = future_w * max(0.0, next_spot - future_spot)
            raw = immediate + avoid_loss
            post_cash = cash + revenue
            detail.update(
                {
                    "qty": float(q),
                    "revenue": revenue,
                    "immediate": immediate,
                    "avoid_loss": avoid_loss,
                    "next_spot": next_spot,
                }
            )
    elif action.kind == "COMMERCE":
        c = bot._top_contract(sim)
        if c is not None:
            f = bot._contract_flows(c)
            gold_out_delivered = min(f["gold_out"], sim.s.public_gold_pool)
            gold_out_missing = f["gold_out"] - gold_out_delivered
            cash_delta = float(f["cash_out"] - f["cash_in"] + gold_out_missing * int(spot))
            gold_delta = float(gold_out_delivered - f["gold_in"])
            immediate = cash_delta + gold_delta * spot + float(COMMERCE_HOLD_ENDGAME_BONUS)
            ore_shadow = float(cfg["ore_shadow_base"])
            diamond_shadow = float(cfg["diamond_shadow_base"])
            opp = (
                -float(f["ore_in"]) * ore_shadow
                - float(f["diamond_in"]) * diamond_shadow
                + float(f["ore_out"]) * ore_shadow
                + float(f["diamond_out"]) * diamond_shadow
            )
            carry = future_w * max(0.0, future_spot - spot) * max(0.0, gold_delta)
            raw = immediate + opp + carry
            post_cash = cash + cash_delta
            detail.update(
                {
                    "contract": c.name,
                    "cash_delta": cash_delta,
                    "gold_delta": gold_delta,
                    "immediate": immediate,
                    "opp": opp,
                    "carry": carry,
                }
            )
    elif action.kind == "RAISE_CAPITAL":
        raw = float(RAISE_CAPITAL_CASH) * 0.70
        post_cash = cash + float(RAISE_CAPITAL_CASH)
        if post_cash < float(bot._liquidity_buffer()):
            raw += 45.0
            detail["liq_boost"] = 45.0
        if phase == "BEAR":
            raw += 20.0
            detail["bear_boost"] = 20.0

    phase_adjusted = bot._phase_price_tie_breakers(sim, p, action, raw)
    final_base = bot._liquidity_adjustment(post_cash, phase_adjusted)
    detail.update(
        {
            "raw": raw,
            "phase_delta": phase_adjusted - raw,
            "liquidity_delta": final_base - phase_adjusted,
            "post_cash": post_cash,
            "final_base": final_base,
        }
    )
    return detail


def _action_score_details(bot: BaseBot, sim: Simulator, pid: int, action: Action) -> dict:
    details: dict = {"action": action.kind}
    score: Optional[float] = None
    if hasattr(bot, "_estimate_action_value"):
        try:
            score = float(getattr(bot, "_estimate_action_value")(sim, pid, action))
        except Exception:
            score = None
    details["score"] = score
    if isinstance(bot, UltimateRationalBot):
        base = _ultimate_action_breakdown(bot, sim, pid, action)
        details["base"] = base
        base_score = float(base.get("final_base", score if score is not None else 0.0))
        if score is not None:
            details["variant_delta"] = score - base_score
    return details


def _upgrade_roi_details(bot: BaseBot, sim: Simulator, pid: int, upgrade: str) -> Optional[dict]:
    if not isinstance(bot, UltimateRationalBot):
        return None
    p = sim.s.players[pid]
    phase = sim.phase()
    rounds_left = max(0, ROUND_TOTAL - sim.s.round_index)
    ore_thickness = len(sim.s.ore_deck) / float(max(1, ORE_DECK_SIZE))
    ratio = 0.0
    if upgrade == UPGRADE_INDUSTRIALIST:
        ratio = float(BOT_TUNABLES["ULTIMATE_RATIONAL"]["phase_produce_turn_ratio"].get(phase, 0.0))
    elif upgrade == UPGRADE_MERCHANT:
        ratio = float(BOT_TUNABLES["ULTIMATE_RATIONAL"]["phase_trade_turn_ratio"].get(phase, 0.0))
    try:
        base_roi = float(UltimateRationalBot._estimate_upgrade_roi(bot, sim, pid, upgrade))
    except Exception:
        base_roi = float("-inf")
    try:
        final_roi = float(bot._estimate_upgrade_roi(sim, pid, upgrade))
    except Exception:
        final_roi = float("-inf")
    return {
        "upgrade": upgrade,
        "phase": phase,
        "rounds_left": rounds_left,
        "ore_thickness": ore_thickness,
        "ratio": ratio,
        "cost": upgrade_cost_for(upgrade),
        "current_owned": sim.upgrade_count(p, upgrade),
        "base_roi": base_roi,
        "final_roi": final_roi,
        "variant_delta": final_roi - base_roi,
    }


def _run_turn_capture(sim: Simulator, pid: int, top_n_scores: int = 3) -> dict:
    p = sim.s.players[pid]
    bot = sim.bots[pid]
    counters_before = dict(sim.s.counters)
    upg_before = dict(p.upgrades)

    p.bought_upgrade_types_turn.clear()
    roi_details: list[dict] = []
    for u in ALL_UPGRADES:
        d = _upgrade_roi_details(bot, sim, pid, u)
        if d is not None:
            roi_details.append(d)

    bot.pre_main_secondary(sim, pid)
    upg_after_pre = dict(p.upgrades)
    pre_upg_delta = {u: upg_after_pre.get(u, 0) - upg_before.get(u, 0) for u in ALL_UPGRADES}

    legal = sim.legal_main_actions(pid)
    score_rows: list[dict] = []
    for a in legal:
        score_rows.append(_action_score_details(bot, sim, pid, a))
    score_rows.sort(
        key=lambda d: (float("-inf") if d.get("score") is None else float(d["score"])),
        reverse=True,
    )
    top_scores = score_rows[:max(1, top_n_scores)]

    chosen: Optional[Action] = None
    executed: Optional[Action] = None
    fallback_used = False
    error: Optional[str] = None

    if legal:
        chosen = bot.choose_main_action(sim, pid, legal)
        if chosen.kind == "PASS" and not ALLOW_PASS_MAIN:
            sim.record_illegal_block(pid, "PASS not allowed")
            chosen = legal[0]
        if chosen not in legal:
            sim.record_illegal_block(pid, f"illegal main choice {chosen}")
            chosen = legal[0]
        try:
            sim.execute_main_action(pid, chosen)
            executed = chosen
        except IllegalActionError as e:
            fallback_used = True
            error = str(e)
            sim.record_illegal_block(pid, f"main blocked: {e}")
            for alt in legal:
                if alt == chosen:
                    continue
                try:
                    sim.execute_main_action(pid, alt)
                    executed = alt
                    break
                except IllegalActionError:
                    continue
    else:
        error = "no legal actions"

    bot.post_main_secondary(sim, pid)
    upg_after_post = dict(p.upgrades)
    post_upg_delta = {u: upg_after_post.get(u, 0) - upg_after_pre.get(u, 0) for u in ALL_UPGRADES}

    counter_delta: dict[str, int] = {}
    for k, v in sim.s.counters.items():
        dv = int(v) - int(counters_before.get(k, 0))
        if dv != 0:
            counter_delta[k] = dv

    return {
        "pid": pid,
        "bot": bot.name,
        "legal_actions": [a.kind for a in legal],
        "top_scores": top_scores,
        "chosen_action": None if chosen is None else chosen.kind,
        "executed_action": None if executed is None else executed.kind,
        "fallback_used": fallback_used,
        "error": error,
        "upgrade_roi": roi_details,
        "pre_upgrade_delta": pre_upg_delta,
        "post_upgrade_delta": post_upg_delta,
        "counter_delta": counter_delta,
    }


def run_explain_bot(
    bot_cls: Type[BaseBot],
    seed: int,
    max_rounds: int = ROUND_TOTAL,
    tables: int = 1,
    strict: bool = False,
) -> None:
    print("\n=== EXPLAIN BOT TRACE ===")
    print(
        f"bot={bot_cls.name} seed={seed} tables={tables} max_rounds={max_rounds} "
        f"first_player_rotation_enabled={FIRST_PLAYER_ROTATES_EACH_ROUND} strict={strict}"
    )
    for t in range(max(1, tables)):
        game_seed = seed + t
        lineup: list[BaseBot] = [bot_cls(), UpgradeROI_v4(), UpgradeROI_v4(), UpgradeROI_v4()]
        sim = Simulator(
            rng=random.Random(game_seed),
            bots=lineup,
            log_enabled=False,
            options=SimOptions(),
            strict=strict,
        )
        print(f"\n--- TABLE {t + 1} seed={game_seed} lineup={[b.name for b in lineup]} ---")
        sim.s.round_index = 0
        while sim.s.round_index < min(ROUND_TOTAL, max_rounds):
            sim.resolve_round_events()
            sim.maybe_roll_market_die_round()
            round_die = sim.last_market_die_step
            first = (sim.s.round_index % NUM_PLAYERS) if FIRST_PLAYER_ROTATES_EACH_ROUND else 0
            for off in range(NUM_PLAYERS):
                pid = (first + off) % NUM_PLAYERS
                sim.maybe_roll_market_die_turn(pid)
                turn_die = sim.last_market_die_step
                p = sim.s.players[pid]
                print(
                    f"R{sim.s.round_index + 1:02d} P{pid} {p.bot_name} | phase={sim.phase()} spot_idx={sim.s.spot_idx} "
                    f"spot={sim.spot_price()} die_round={round_die} die_turn={turn_die}"
                )
                print(
                    f"  Supplies: unminted_gold={sim.s.gold_supply_remaining} public_pool={sim.s.public_gold_pool} "
                    f"ore_deck={len(sim.s.ore_deck)} "
                    f"ore_discard={len(sim.s.ore_discard)} commerce_deck_remaining={_remaining_commerce_deck_count(sim)} "
                    f"commerce_pile={len(sim.s.commerce_pile)} futures_remaining=0 "
                    f"upgrades_remaining={_upgrade_supply_snapshot(sim)}"
                )
                print(
                    f"  Player: cash={p.cash} gold={p.gold_hand} ore={len(p.ore_hand)} "
                    f"upgrades={{I:{sim.upgrade_count(p, UPGRADE_INDUSTRIALIST)},M:{sim.upgrade_count(p, UPGRADE_MERCHANT)}}} "
                    f"held_commerce={len(p.commerce_held)}"
                )
                info = _run_turn_capture(sim, pid, top_n_scores=3)
                print(f"  Legal: {info['legal_actions']}")
                for srow in info["top_scores"]:
                    base = srow.get("base", {})
                    score_txt = "n/a" if srow.get("score") is None else f"{float(srow['score']):.2f}"
                    if base:
                        print(
                            f"  Score {srow['action']}: final={score_txt} raw={base.get('raw', 0.0):.2f} "
                            f"phase_delta={base.get('phase_delta', 0.0):.2f} "
                            f"liq_delta={base.get('liquidity_delta', 0.0):.2f} "
                            f"variant_delta={float(srow.get('variant_delta', 0.0)):.2f}"
                        )
                    else:
                        print(f"  Score {srow['action']}: final={score_txt}")
                for ud in info["upgrade_roi"]:
                    print(
                        f"  ROI {ud['upgrade']}: base={ud['base_roi']:.2f} final={ud['final_roi']:.2f} "
                        f"delta={ud['variant_delta']:.2f} rounds_left={ud['rounds_left']} "
                        f"ore_thickness={ud['ore_thickness']:.2f}"
                    )
                print(
                    f"  Chosen={info['chosen_action']} Executed={info['executed_action']} "
                    f"fallback={info['fallback_used']} pre_upg={info['pre_upgrade_delta']} post_upg={info['post_upgrade_delta']}"
                )
                if info["error"]:
                    print(f"  Error/FallbackReason: {info['error']}")
                if info["counter_delta"]:
                    print(f"  Counter increments this turn: {info['counter_delta']}")

            endgame_now = sim.resolve_end_of_round()
            sim.s.round_index += 1
            if endgame_now:
                break

        final_nw = [sim.net_worth(i) for i in range(NUM_PLAYERS)]
        print(f"  Final NW by seat: {final_nw} | winner=P{max(range(NUM_PLAYERS), key=lambda i: final_nw[i])}")
        if sim.integrity_warnings:
            print(f"  Integrity warnings: {len(sim.integrity_warnings)}")


def _collect_game_trace(
    bot_cls: Type[BaseBot],
    seed: int,
    max_rounds: int = ROUND_TOTAL,
    strict: bool = False,
) -> dict:
    lineup: list[BaseBot] = [bot_cls(), UpgradeROI_v4(), UpgradeROI_v4(), UpgradeROI_v4()]
    sim = Simulator(
        rng=random.Random(seed),
        bots=lineup,
        log_enabled=False,
        options=SimOptions(),
        strict=strict,
    )
    rounds: list[dict] = []
    sim.s.round_index = 0
    while sim.s.round_index < min(ROUND_TOTAL, max_rounds):
        spot_start = sim.spot_price()
        sim.resolve_round_events()
        sim.maybe_roll_market_die_round()
        round_die = sim.last_market_die_step
        first = (sim.s.round_index % NUM_PLAYERS) if FIRST_PLAYER_ROTATES_EACH_ROUND else 0
        actions: list[tuple[int, Optional[str]]] = []
        upg_buys: list[tuple[int, dict[str, int]]] = []
        for off in range(NUM_PLAYERS):
            pid = (first + off) % NUM_PLAYERS
            sim.maybe_roll_market_die_turn(pid)
            info = _run_turn_capture(sim, pid, top_n_scores=2)
            actions.append((pid, info["executed_action"]))
            upg_delta = {
                u: info["pre_upgrade_delta"].get(u, 0) + info["post_upgrade_delta"].get(u, 0) for u in ALL_UPGRADES
            }
            upg_buys.append((pid, upg_delta))
        endgame_now = sim.resolve_end_of_round()
        rounds.append(
            {
                "round": sim.s.round_index + 1,
                "phase": sim.phase(),
                "spot_start": spot_start,
                "spot_end": sim.spot_price(),
                "round_die": round_die,
                "actions": actions,
                "upgrades_bought": upg_buys,
                "gold_supply": sim.s.gold_supply_remaining,
                "public_pool": sim.s.public_gold_pool,
                "ore_deck": len(sim.s.ore_deck),
                "ore_discard": len(sim.s.ore_discard),
                "commerce_pile": len(sim.s.commerce_pile),
                "commerce_deck_remaining": _remaining_commerce_deck_count(sim),
            }
        )
        sim.s.round_index += 1
        if endgame_now:
            break
    final_nw = [sim.net_worth(i) for i in range(NUM_PLAYERS)]
    return {
        "bot": bot_cls.name,
        "seed": seed,
        "lineup": [b.name for b in lineup],
        "rounds": rounds,
        "final_nw": final_nw,
        "final_cash": [p.cash for p in sim.s.players],
        "final_gold": [p.gold_hand for p in sim.s.players],
        "final_upgrades": [dict(p.upgrades) for p in sim.s.players],
        "integrity_warnings": list(sim.integrity_warnings),
    }


def compare_bots_trace(
    bot_a: Type[BaseBot],
    bot_b: Type[BaseBot],
    seed: int,
    max_rounds: int = ROUND_TOTAL,
    strict: bool = False,
) -> None:
    ta = _collect_game_trace(bot_a, seed=seed, max_rounds=max_rounds, strict=strict)
    tb = _collect_game_trace(bot_b, seed=seed, max_rounds=max_rounds, strict=strict)
    print("\n=== COMPARE BOTS TRACE ===")
    print(
        f"seed={seed} max_rounds={max_rounds} first_player_rotation_enabled={FIRST_PLAYER_ROTATES_EACH_ROUND} "
        f"lineupA={ta['lineup']} lineupB={tb['lineup']}"
    )
    n = min(len(ta["rounds"]), len(tb["rounds"]))
    for i in range(n):
        ra = ta["rounds"][i]
        rb = tb["rounds"][i]
        a_actions = ",".join(f"P{pid}:{act}" for pid, act in ra["actions"])
        b_actions = ",".join(f"P{pid}:{act}" for pid, act in rb["actions"])
        a_upg = ",".join(
            f"P{pid}:I+{d.get(UPGRADE_INDUSTRIALIST,0)} M+{d.get(UPGRADE_MERCHANT,0)}" for pid, d in ra["upgrades_bought"]
        )
        b_upg = ",".join(
            f"P{pid}:I+{d.get(UPGRADE_INDUSTRIALIST,0)} M+{d.get(UPGRADE_MERCHANT,0)}" for pid, d in rb["upgrades_bought"]
        )
        print(
            f"R{i+1:02d} {ra['phase']} | Spot A {ra['spot_start']}->{ra['spot_end']} (die={ra['round_die']}) "
            f"| Spot B {rb['spot_start']}->{rb['spot_end']} (die={rb['round_die']})"
        )
        print(f"  Actions A: {a_actions}")
        print(f"  Actions B: {b_actions}")
        print(f"  Upgrades A: {a_upg}")
        print(f"  Upgrades B: {b_upg}")
        print(
            f"  Supplies A(unminted={ra['gold_supply']},pool={ra.get('public_pool', 0)},"
            f"ore={ra['ore_deck']},commerce_pile={ra['commerce_pile']}) "
            f"| B(unminted={rb['gold_supply']},pool={rb.get('public_pool', 0)},"
            f"ore={rb['ore_deck']},commerce_pile={rb['commerce_pile']})"
        )
    print(
        f"Final NW A={ta['final_nw']} cash={ta['final_cash']} gold={ta['final_gold']} upgrades={ta['final_upgrades']}"
    )
    print(
        f"Final NW B={tb['final_nw']} cash={tb['final_cash']} gold={tb['final_gold']} upgrades={tb['final_upgrades']}"
    )
    if ta["integrity_warnings"] or tb["integrity_warnings"]:
        print(
            f"Integrity warnings A={len(ta['integrity_warnings'])}, B={len(tb['integrity_warnings'])}"
        )


def run_ablate_v4(
    requested_games: int = 3000,
    base_seed: int = DEFAULT_BASE_SEED,
    strict: bool = False,
) -> dict:
    if requested_games <= 0:
        raise ValueError("requested_games must be positive")
    seeds = _seed_list(requested_games, base_seed)
    configs: list[tuple[str, SimOptions]] = [
        ("BASELINE", SimOptions()),
        ("DISABLE_MARKET_DIE", SimOptions(disable_market_die=True)),
        ("DISABLE_CASH_SETTLEMENT_WHEN_GOLD_ZERO", SimOptions(disable_cash_settlement_when_gold_zero=True)),
        ("DISABLE_PHASE_SKIP_TO_BEAR", SimOptions(disable_phase_skip_to_bear=True)),
        ("DISABLE_UPGRADES", SimOptions(disable_upgrades=True)),
        ("DISABLE_COMMERCE", SimOptions(disable_commerce=True)),
    ]

    out_rows: list[dict] = []
    for cname, opt in configs:
        wins = 0
        nw_vals: list[float] = []
        counters: dict[str, int] = {}
        commerce_empty_games = 0
        max_spot_games = 0
        integrity_warn_games = 0
        for seed in seeds:
            lineup: list[BotFactory] = [UpgradeROI_v4, UpgradeROI_v4_Competitor, UpgradeROI_v4_Competitor, UpgradeROI_v4_Competitor]
            winner, st, _ = _run_game_with_factories(
                seed,
                lineup,
                log_enabled=False,
                options=opt,
                strict=strict,
            )
            if winner == 0:
                wins += 1
            p0 = next(p for p in st["players"] if p["pid"] == 0)
            nw_vals.append(float(p0["net_worth"]))
            _merge_counters(counters, st.get("counters", {}))
            phase_remaining = st.get("phase_deck_remaining_by_phase", {"EARLY": 0, "LATE": 0, "BEAR": 0})
            if st.get("commerce_pile_remaining", 0) == 0 and sum(phase_remaining.values()) == 0:
                commerce_empty_games += 1
            if st.get("max_spot_price", 0) >= TRACK_LEVELS[-1]:
                max_spot_games += 1
            if int(st.get("integrity_warnings", 0)) > 0:
                integrity_warn_games += 1

        row = {
            "config": cname,
            "games": requested_games,
            "win_rate": wins / float(requested_games),
            "avg_nw": _mean(nw_vals),
            "std_nw": _std(nw_vals),
            "commerce_empty_pct": commerce_empty_games / float(requested_games),
            "spot_hits_max_pct": max_spot_games / float(requested_games),
            "integrity_warn_pct": integrity_warn_games / float(requested_games),
            "counters": counters,
        }
        out_rows.append(row)

    base = next(r for r in out_rows if r["config"] == "BASELINE")
    ranking: list[dict] = []
    for r in out_rows:
        if r["config"] == "BASELINE":
            continue
        ranking.append(
            {
                "config": r["config"],
                "win_rate_drop": base["win_rate"] - r["win_rate"],
                "avg_nw_drop": base["avg_nw"] - r["avg_nw"],
            }
        )
    ranking.sort(key=lambda x: (x["win_rate_drop"], x["avg_nw_drop"]), reverse=True)
    return {"base_seed": base_seed, "games": requested_games, "rows": out_rows, "ranking": ranking}


def print_ablate_v4(rep: dict) -> None:
    print("\n=== ABLATE V4 (Seat0=UpgradeROI_v4 vs 3xV4_Competitor) ===")
    print(
        f"games={rep['games']} seed={rep['base_seed']} first_player_rotation_enabled={FIRST_PLAYER_ROTATES_EACH_ROUND}"
    )
    print(
        "Config                              | Win%   | AvgNW  | StdNW  | spot@max% | commerce_empty% | integrity_warn%"
    )
    print("-" * 122)
    for r in rep["rows"]:
        print(
            f"{r['config'][:34]:34s} | {100.0 * r['win_rate']:6.2f} | {r['avg_nw']:6.1f} | {r['std_nw']:6.1f} | "
            f"{100.0 * r['spot_hits_max_pct']:8.2f}% | {100.0 * r['commerce_empty_pct']:13.2f}% | "
            f"{100.0 * r['integrity_warn_pct']:13.2f}%"
        )
        c = r["counters"]
        print(
            f"  counters: gold_zero={c.get('times_gold_supply_hit_zero',0)} "
            f"cash_settle_buy={c.get('times_cash_settlement_exchange_buy',0)} "
            f"cash_settle_smelt={c.get('times_cash_settlement_smelt',0)} "
            f"cash_settle_commerce={c.get('times_cash_settlement_commerce_gold_output',0)} "
            f"market_die_rolls={c.get('times_market_die_rolls',0)}"
        )

    print("\nAdvantage-drop ranking vs BASELINE:")
    for r in rep["ranking"]:
        print(
            f"  {r['config']}: win_rate_drop={100.0 * r['win_rate_drop']:.2f}% "
            f"avg_nw_drop={r['avg_nw_drop']:.2f}"
        )


def run_upgrade_roi_head_to_head(
    candidates: Optional[list[Type[BaseBot]]] = None,
    requested_games: int = 5000,
    base_seed: int = DEFAULT_BASE_SEED,
) -> dict:
    cand_classes = candidates or UPGRADE_ROI_COUNTER_BOT_CLASSES
    if requested_games <= 0:
        raise ValueError("requested_games must be positive")

    effective_games = _normalize_games(requested_games, NUM_PLAYERS)
    seed_list = _seed_list(effective_games // NUM_PLAYERS, base_seed)
    baseline = simulate_mirror(UpgradeROI_v4, requested_games=effective_games, base_seed=base_seed)

    rows: list[dict] = []
    for cls in cand_classes:
        lineup: list[BotFactory] = [cls, UpgradeROI_v4, UpgradeROI_v4, UpgradeROI_v4]
        schedule = build_fixed_matchup_schedule_from_seeds(lineup, seed_list)
        result = evaluate_scheduled_games(
            schedule,
            expected_bot_names=[cls.name, UpgradeROI_v4.name],
        )
        by_name = {r["bot"]: r for r in result["rows"]}
        cand = by_name.get(cls.name)
        if cand is None:
            continue
        row = {
            "bot": cls.name,
            "games": effective_games,
            "win_rate": cand["win_rate"],
            "avg_nw": cand["avg_nw"],
            "std_nw": cand["std_nw"],
            "avg_cash": cand["avg_cash"],
            "avg_gold": cand["avg_gold"],
            "avg_ore": cand["avg_ore"],
            "avg_illegal_blocked": cand["avg_illegal_blocked"],
            "delta_win_vs_mirror": cand["win_rate"] - 0.25,
            "delta_nw_vs_mirror": cand["avg_nw"] - baseline["overall_avg_nw"],
        }
        rows.append(row)
    rows.sort(key=lambda r: (r["win_rate"], r["avg_nw"]), reverse=True)
    return {
        "requested_games": requested_games,
        "effective_games": effective_games,
        "base_seed": base_seed,
        "baseline_mirror_avg_nw": baseline["overall_avg_nw"],
        "baseline_mirror_win_rate": 0.25,
        "first_player_rotation_enabled": FIRST_PLAYER_ROTATES_EACH_ROUND,
        "rows": rows,
    }


def run_counter_h2h(
    candidates: Optional[list[Type[BaseBot]]] = None,
    requested_games: int = 3000,
    base_seed: int = DEFAULT_BASE_SEED,
) -> dict:
    cand_classes = candidates or TARGETED_COUNTER_BOT_CLASSES
    if requested_games <= 0:
        raise ValueError("requested_games must be positive")
    effective_games = _normalize_games(requested_games, NUM_PLAYERS)
    seeds = _seed_list(effective_games // NUM_PLAYERS, base_seed)
    opponents: list[Type[BaseBot]] = [UpgradeROI_v4]

    rows: list[dict] = []
    for opp in opponents:
        for cls in cand_classes:
            lineup = [cls, opp, opp, opp]
            schedule = build_fixed_matchup_schedule_from_seeds(lineup, seeds)
            result = evaluate_scheduled_games(schedule, expected_bot_names=[cls.name, opp.name])
            cand = _lookup_row(result["rows"], cls.name)
            if cand is None:
                continue
            rows.append(
                {
                    "candidate": cls.name,
                    "opponent": opp.name,
                    "games": effective_games,
                    "win_rate": float(cand["win_rate"]),
                    "avg_nw": float(cand["avg_nw"]),
                    "std_nw": float(cand["std_nw"]),
                    "avg_cash": float(cand["avg_cash"]),
                    "avg_gold": float(cand["avg_gold"]),
                    "avg_commerce_actions": float(cand["avg_commerce_actions_taken"]),
                    "avg_commerce_contracts": float(cand["avg_commerce_contracts_fulfilled"]),
                    "share_gold_from_commerce": float(cand["share_gold_from_commerce"]),
                    "avg_illegal_blocked": float(cand["avg_illegal_blocked"]),
                    "delta_win_vs_25": float(cand["win_rate"]) - 0.25,
                }
            )
    rows.sort(key=lambda r: (r["opponent"], r["win_rate"], r["avg_nw"]), reverse=True)
    return {
        "requested_games": requested_games,
        "effective_games": effective_games,
        "base_seed": base_seed,
        "rows": rows,
    }


def print_counter_h2h(rep: dict) -> None:
    print("\n=== COUNTER H2H ===")
    print(
        f"requested_games={rep['requested_games']} effective_games={rep['effective_games']} "
        f"seed={rep['base_seed']} first_player_rotation_enabled={FIRST_PLAYER_ROTATES_EACH_ROUND}"
    )
    print(
        "Candidate          | Opponent       | Win%   | AvgNW  | StdNW  | dWin(vs25) | "
        "ComActs | ComCards | GoldFromCom% | AvgIllegal"
    )
    print("-" * 136)
    for r in rep["rows"]:
        print(
            f"{r['candidate'][:18]:18s} | {r['opponent'][:14]:14s} | {100.0 * r['win_rate']:6.2f} | "
            f"{r['avg_nw']:6.1f} | {r['std_nw']:6.1f} | {100.0 * r['delta_win_vs_25']:10.2f}% | "
            f"{r['avg_commerce_actions']:7.2f} | {r['avg_commerce_contracts']:8.2f} | "
            f"{100.0 * r['share_gold_from_commerce']:12.2f}% | {r['avg_illegal_blocked']:.4f}"
        )


def print_upgrade_roi_head_to_head(result: dict) -> None:
    print("\n=== UPGRADEROI COUNTER-BOT HEAD-TO-HEAD ===")
    print(
        f"effective_games={result['effective_games']} seed={result['base_seed']} "
        f"first_player_rotation_enabled={result['first_player_rotation_enabled']} "
        f"baseline_mirror_win={100.0 * result['baseline_mirror_win_rate']:.2f}% "
        f"baseline_mirror_avg_nw={result['baseline_mirror_avg_nw']:.2f}"
    )
    print("Bot            | Win%   | AvgNW  | StdNW  | DeltaWin vs 25% | DeltaNW vs mirror | AvgIllegalBlocked")
    print("-" * 108)
    for r in result["rows"]:
        print(
            f"{r['bot'][:14]:14s} | {100.0 * r['win_rate']:6.2f} | {r['avg_nw']:6.1f} | {r['std_nw']:6.1f} | "
            f"{100.0 * r['delta_win_vs_mirror']:15.2f}% | {r['delta_nw_vs_mirror']:16.2f} | {r['avg_illegal_blocked']:.4f}"
        )


def run_upgrade_roi_tournament(
    participants: Optional[list[Type[BaseBot]]] = None,
    repeats_per_table: int = 20,
    base_seed: int = DEFAULT_BASE_SEED,
) -> dict:
    bots = participants or ([UpgradeROI_v4] + UPGRADE_ROI_COUNTER_BOT_CLASSES)
    if len(bots) < NUM_PLAYERS:
        raise ValueError(f"Tournament requires at least {NUM_PLAYERS} participants")
    if repeats_per_table <= 0:
        raise ValueError("repeats_per_table must be positive")

    idx_combos = list(itertools.combinations(range(len(bots)), NUM_PLAYERS))
    seed_list = _seed_list(len(idx_combos) * repeats_per_table, base_seed)

    schedule: list[ScheduledGame] = []
    seed_i = 0
    for combo in idx_combos:
        factories = [bots[i] for i in combo]
        for _ in range(repeats_per_table):
            seed = seed_list[seed_i]
            seed_i += 1
            for rot in range(NUM_PLAYERS):
                lineup = factories[rot:] + factories[:rot]
                schedule.append((seed, lineup))

    expected = [cls.name for cls in bots]
    result = evaluate_scheduled_games(schedule, expected_bot_names=expected)
    result["base_seed"] = base_seed
    result["repeats_per_table"] = repeats_per_table
    result["tables"] = len(idx_combos)
    result["participants"] = expected
    return result


def print_upgrade_roi_tournament(result: dict) -> None:
    print("\n=== UPGRADEROI VARIANT TOURNAMENT ===")
    print(
        f"participants={result['participants']} tables={result['tables']} "
        f"repeats_per_table={result['repeats_per_table']} games={result['games']} seed={result['base_seed']}"
    )
    print("Bot            | Win%   | AvgNW  | StdNW  | AvgCash | AvgGold | AvgOre | AvgIllegalBlocked")
    print("-" * 102)
    for r in result["rows"]:
        print(
            f"{r['bot'][:14]:14s} | {100.0 * r['win_rate']:6.2f} | {r['avg_nw']:6.1f} | {r['std_nw']:6.1f} | "
            f"{r['avg_cash']:7.1f} | {r['avg_gold']:7.2f} | {r['avg_ore']:6.2f} | {r['avg_illegal_blocked']:.4f}"
        )


def run_counterplay_for_bot(
    target_cls: Type[BaseBot],
    requested_games: int,
    base_seed: int,
    rational_classes: Optional[list[Type[BaseBot]]] = None,
) -> dict:
    rationals = rational_classes or RATIONAL_COUNTERPLAY_CLASSES
    if len(rationals) != NUM_PLAYERS - 1:
        raise ValueError(f"Counterplay requires exactly {NUM_PLAYERS - 1} rational bots")
    lineup: list[BotFactory] = [target_cls] + [cls for cls in rationals]
    schedule, effective_games = build_fixed_matchup_schedule(lineup, requested_games, base_seed)
    expected = [target_cls.name] + [cls.name for cls in rationals]
    result = evaluate_scheduled_games(schedule, expected_bot_names=expected)
    result["requested_games"] = requested_games
    result["effective_games"] = effective_games
    result["base_seed"] = base_seed
    result["target_bot"] = target_cls.name
    return result


def run_degeneracy_report(
    requested_games: int = DEGENERACY_DEFAULT_GAMES,
    base_seed: int = DEFAULT_BASE_SEED,
    threshold: float = DEGENERACY_WINRATE_THRESHOLD,
    counterplay_games: int = COUNTERPLAY_DEFAULT_GAMES,
) -> dict:
    mixed = run_league_evaluation(requested_games=requested_games, base_seed=base_seed, league_classes=LEAGUE_BOT_CLASSES)
    flagged = [r for r in mixed["rows"] if r["win_rate"] > threshold]

    counterplay_rows: list[dict] = []
    counterplay_seed_base = base_seed + 100_003
    for row in flagged:
        cls = BOT_REGISTRY.get(row["bot"])
        if cls is None:
            continue
        cp = run_counterplay_for_bot(
            cls,
            requested_games=counterplay_games,
            base_seed=counterplay_seed_base,
            rational_classes=RATIONAL_COUNTERPLAY_CLASSES,
        )
        by_name = {r["bot"]: r for r in cp["rows"]}
        target = by_name.get(cls.name)
        rational_win = _mean(
            [by_name.get(r.name, {"win_rate": 0.0})["win_rate"] for r in RATIONAL_COUNTERPLAY_CLASSES]
        )
        if target is None:
            continue
        counterplay_rows.append(
            {
                "bot": cls.name,
                "win_rate_vs_rationals": target["win_rate"],
                "avg_nw_vs_rationals": target["avg_nw"],
                "rational_mean_win_rate": rational_win,
                "overperform_vs_rationals": target["win_rate"] > max(0.25, rational_win),
                "effective_games": cp["effective_games"],
            }
        )
    counterplay_rows.sort(key=lambda r: r["win_rate_vs_rationals"], reverse=True)

    return {
        "mixed_pool": mixed,
        "threshold": threshold,
        "flagged": flagged,
        "counterplay": counterplay_rows,
    }


def _sample_parameter_set(rng: random.Random) -> dict[str, float]:
    buy_threshold = rng.uniform(*PARAM_SEARCH_SPACE["buy_threshold"])
    sell_threshold = rng.uniform(*PARAM_SEARCH_SPACE["sell_threshold"])
    if sell_threshold < buy_threshold + 80.0:
        sell_threshold = min(PARAM_SEARCH_SPACE["sell_threshold"][1], buy_threshold + 80.0)
    return {
        "buy_threshold": round(buy_threshold, 2),
        "sell_threshold": round(sell_threshold, 2),
        "commerce_preference": round(rng.uniform(*PARAM_SEARCH_SPACE["commerce_preference"]), 2),
        "smelt_margin": round(rng.uniform(*PARAM_SEARCH_SPACE["smelt_margin"]), 2),
        "raise_cash_floor": round(rng.uniform(*PARAM_SEARCH_SPACE["raise_cash_floor"]), 2),
        "upgrade_roi_threshold": round(rng.uniform(*PARAM_SEARCH_SPACE["upgrade_roi_threshold"]), 2),
        "upgrade_reserve_pre": round(rng.uniform(*PARAM_SEARCH_SPACE["upgrade_reserve_pre"]), 2),
        "upgrade_reserve_post": round(rng.uniform(*PARAM_SEARCH_SPACE["upgrade_reserve_post"]), 2),
    }


def _evaluate_parameter_candidate(
    params: dict[str, float],
    seed_list: list[int],
    opponents: list[Type[BaseBot]],
) -> dict:
    candidate_factory: BotFactory = lambda p=dict(params): ParameterBot(params=p)
    lineup: list[BotFactory] = [candidate_factory] + [cls for cls in opponents]
    schedule = build_fixed_matchup_schedule_from_seeds(lineup, seed_list)
    effective_games = len(schedule)
    expected_names = [ParameterBot.name] + [cls.name for cls in opponents]
    result = evaluate_scheduled_games(schedule, expected_bot_names=expected_names)
    row = next((r for r in result["rows"] if r["bot"] == ParameterBot.name), None)
    if row is None:
        row = {
            "bot": ParameterBot.name,
            "win_rate": 0.0,
            "avg_nw": 0.0,
            "std_nw": 0.0,
            "avg_cash": 0.0,
            "avg_gold": 0.0,
            "avg_ore": 0.0,
            "avg_commerce_held": 0.0,
            "avg_upg_industrialist": 0.0,
            "avg_upg_merchant": 0.0,
            "avg_illegal_blocked": 0.0,
            "games": 0,
            "wins": 0,
        }
    row = dict(row)
    row["params"] = dict(params)
    row["effective_games"] = effective_games
    return row


def run_parameter_search(
    base_seed: int = DEFAULT_BASE_SEED,
    samples: int = PARAM_SEARCH_SAMPLES,
    stage1_games: int = PARAM_SEARCH_STAGE1_GAMES,
    topk: int = PARAM_SEARCH_TOPK,
    stage2_games: int = PARAM_SEARCH_STAGE2_GAMES,
    opponents: Optional[list[Type[BaseBot]]] = None,
) -> dict:
    opp = opponents or RATIONAL_COUNTERPLAY_CLASSES
    if len(opp) != NUM_PLAYERS - 1:
        raise ValueError(f"Parameter search requires exactly {NUM_PLAYERS - 1} opponent bots")

    rng = random.Random(base_seed ^ 0x77A55123)
    stage1_effective_games = _normalize_games(stage1_games, NUM_PLAYERS)
    stage2_effective_games = _normalize_games(stage2_games, NUM_PLAYERS)
    stage1_seed_list = _seed_list(stage1_effective_games // NUM_PLAYERS, base_seed + 10_000)
    stage2_seed_list = _seed_list(stage2_effective_games // NUM_PLAYERS, base_seed + 90_000)

    stage1_rows: list[dict] = []
    for i in range(samples):
        params = _sample_parameter_set(rng)
        row = _evaluate_parameter_candidate(
            params=params,
            seed_list=stage1_seed_list,
            opponents=opp,
        )
        stage1_rows.append(row)

    stage1_rows.sort(key=lambda r: (r["win_rate"], r["avg_nw"]), reverse=True)
    finalists = stage1_rows[: max(1, topk)]

    stage2_rows: list[dict] = []
    for cand in finalists:
        row = _evaluate_parameter_candidate(
            params=cand["params"],
            seed_list=stage2_seed_list,
            opponents=opp,
        )
        stage2_rows.append(row)
    stage2_rows.sort(key=lambda r: (r["win_rate"], r["avg_nw"]), reverse=True)

    best = stage2_rows[0] if stage2_rows else None
    return {
        "samples": samples,
        "stage1_games": stage1_games,
        "topk": topk,
        "stage2_games": stage2_games,
        "opponents": [c.name for c in opp],
        "stage1_top": finalists,
        "stage2": stage2_rows,
        "best": best,
    }


def _short_action_mix(row: dict) -> str:
    return (
        f"M{row['freq_mine'] * 100:4.1f}% "
        f"S{row['freq_smelt'] * 100:4.1f}% "
        f"B{row['freq_buy'] * 100:4.1f}% "
        f"X{row['freq_sell'] * 100:4.1f}% "
        f"C{row['freq_commerce'] * 100:4.1f}% "
        f"R{row['freq_raise'] * 100:4.1f}%"
    )


def print_sample_game_log(sample_seed: int, lineup_classes: Optional[list[Type[BaseBot]]] = None) -> None:
    classes = lineup_classes or LEAGUE_BOT_CLASSES[:NUM_PLAYERS]
    if len(classes) != NUM_PLAYERS:
        raise ValueError(f"Sample lineup requires exactly {NUM_PLAYERS} bots")
    winner, _st, logs = _run_game_with_factories(sample_seed, [cls for cls in classes], log_enabled=True)
    names = ", ".join(cls.name for cls in classes)
    print(f"=== SAMPLE GAME ===")
    print(f"seed={sample_seed} lineup=[{names}] winner={classes[winner].name}")
    if len(logs) > SAMPLE_LOG_MAX_LINES:
        head = SAMPLE_LOG_MAX_LINES // 2
        tail = SAMPLE_LOG_MAX_LINES - head
        show = logs[:head] + ["... (log truncated) ..."] + logs[-tail:]
    else:
        show = logs
    for line in show:
        print(line)


def print_league_results(result: dict, title: str = "LEAGUE EVALUATION") -> None:
    print(f"\n=== {title} ===")
    print(
        f"requested_games={result['requested_games']} effective_games={result['effective_games']} "
        f"base_seed={result['base_seed']}"
    )
    print(
        "bot                          | games | win%   | avg_nw  | std_nw  | avg_cash | avg_gold | avg_ore | action_mix"
    )
    print("-" * 118)
    for r in result["rows"]:
        print(
            f"{r['bot'][:28]:28s} | {r['games']:5d} | {100.0 * r['win_rate']:6.2f} | "
            f"{r['avg_nw']:7.1f} | {r['std_nw']:7.1f} | {r['avg_cash']:8.1f} | "
            f"{r['avg_gold']:8.2f} | {r['avg_ore']:7.2f} | {_short_action_mix(r)}"
        )
        print(
            f"  commerce: seen={r['avg_commerce_cards_seen']:.2f} actions={r['avg_commerce_actions_taken']:.2f} "
            f"fulfilled={r['avg_commerce_contracts_fulfilled']:.2f} net_cash={r['avg_commerce_net_cash_delta']:.1f} "
            f"net_gold={r['avg_commerce_gold_delta']:.2f} eff={r['avg_commerce_efficiency']:.1f} "
            f"use_rate={100.0 * r['avg_commerce_game_usage_rate']:.1f}%"
        )
        print(
            f"  gold throughput: smelt={r['avg_gold_from_smelt']:.2f} ({100.0 * r['share_gold_from_smelt']:.1f}%) "
            f"buy={r['avg_gold_from_exchange_buy']:.2f} ({100.0 * r['share_gold_from_exchange_buy']:.1f}%) "
            f"commerce={r['avg_gold_from_commerce']:.2f} ({100.0 * r['share_gold_from_commerce']:.1f}%) "
            f"cash_proxy={r['avg_gold_from_cash_settlement_proxy']:.2f} "
            f"({100.0 * r['share_gold_from_cash_settlement_proxy']:.1f}%)"
        )

    if "avg_spot_by_round" in result and result["avg_spot_by_round"]:
        avg_spot = result["avg_spot_by_round"]
        shown = " ".join(f"R{i+1}:{int(round(v))}" for i, v in enumerate(avg_spot[: min(12, len(avg_spot))]) if v > 0)
        if shown:
            print(f"Avg spot by round (first 12): {shown}")
    if "time_at_each_spot_level" in result and result["time_at_each_spot_level"]:
        hist = result["time_at_each_spot_level"]
        hist_txt = " ".join(f"{k}:{hist.get(k,0)}" for k in UNIQUE_TRACK_LEVELS)
        print(f"Time-at-spot histogram: {hist_txt}")
    if "component_runout" in result:
        cr = result["component_runout"]
        print(
            "Component runout: "
            f"ore_peak_used_avg={cr.get('ore_peak_used_avg',0.0):.2f}/{ORE_DECK_SIZE} "
            f"ore_ran_out={cr.get('ore_ran_out_games',0)}/{max(1,result.get('games',0))} "
            f"({100.0 * cr.get('ore_ran_out_rate',0.0):.2f}%) | "
            f"gold_peak_used_avg={cr.get('gold_peak_used_avg',0.0):.2f}/{GOLD_SUPPLY_TOTAL} "
            f"gold_ran_out={cr.get('gold_ran_out_games',0)}/{max(1,result.get('games',0))} "
            f"({100.0 * cr.get('gold_ran_out_rate',0.0):.2f}%)"
        )
    if "counters" in result and result["counters"]:
        print("Physical-limit counters:")
        games = max(1, int(result.get("games", 1)))
        for k in sorted(result["counters"]):
            v = int(result["counters"][k])
            print(f"  {k:40s} total={v:8d}  avg/game={v / games:8.4f}")

    imbalanced = [r for r in result["rows"] if len(set(r["seat_counts"])) > 1]
    if not imbalanced:
        print("Seat-balance check: OK (all bots appear equally in each seat).")
    else:
        print(f"Seat-balance check: WARNING ({len(imbalanced)} bot(s) not perfectly balanced).")


def print_degeneracy_report(rep: dict) -> None:
    mixed = rep["mixed_pool"]
    print_league_results(mixed, title="DEGENERACY MIXED-POOL EVALUATION")
    print(f"\nThreshold: win_rate > {100.0 * rep['threshold']:.1f}%")
    flagged = rep["flagged"]
    if not flagged:
        print("No degenerate strategies flagged.")
        return
    print("Flagged bots:")
    for r in flagged:
        print(f"  - {r['bot']}: win%={100.0 * r['win_rate']:.2f}, avg_nw={r['avg_nw']:.1f}")

    print("\nCounterplay vs 3 rational bots:")
    print("bot                          | win% vs rationals | avg_nw | rational_mean_win% | overperform")
    print("-" * 98)
    for r in rep["counterplay"]:
        print(
            f"{r['bot'][:28]:28s} | {100.0 * r['win_rate_vs_rationals']:16.2f} | "
            f"{r['avg_nw_vs_rationals']:6.1f} | {100.0 * r['rational_mean_win_rate']:17.2f} | "
            f"{'YES' if r['overperform_vs_rationals'] else 'NO'}"
        )


def print_parameter_search_results(rep: dict) -> None:
    print("\n=== PARAMETER SEARCH ===")
    print(
        f"samples={rep['samples']} stage1_games={rep['stage1_games']} "
        f"topk={rep['topk']} stage2_games={rep['stage2_games']} opponents={rep['opponents']}"
    )
    print("Stage-2 finalists:")
    print("rank | win%   | avg_nw  | avg_cash | avg_gold | avg_ore | params")
    print("-" * 120)
    for i, r in enumerate(rep["stage2"], start=1):
        print(
            f"{i:>4d} | {100.0 * r['win_rate']:6.2f} | {r['avg_nw']:7.1f} | "
            f"{r['avg_cash']:8.1f} | {r['avg_gold']:8.2f} | {r['avg_ore']:7.2f} | {r['params']}"
        )
    if rep["best"] is not None:
        b = rep["best"]
        print(
            f"\nBest parameter set: win%={100.0 * b['win_rate']:.2f}, avg_nw={b['avg_nw']:.1f}, "
            f"params={b['params']}"
        )


def resolve_bot_class(bot_name: str) -> Type[BaseBot]:
    if bot_name in BOT_REGISTRY:
        return BOT_REGISTRY[bot_name]
    lowered = {k.lower(): v for k, v in BOT_REGISTRY.items()}
    key = bot_name.lower().strip()
    if key in lowered:
        return lowered[key]
    available = ", ".join(sorted(BOT_REGISTRY.keys()))
    raise ValueError(f"Unknown bot '{bot_name}'. Available: {available}")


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
            row[f"{pref}ore_count"] = int(p.get("ore_count", 0))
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


def _export_representative_telemetry(
    seed: int,
    factories: list[BotFactory],
    csv_path: str = "",
    json_path: str = "",
    options: Optional[SimOptions] = None,
    strict: bool = False,
) -> None:
    if not csv_path and not json_path:
        return
    _winner, st, _log = _run_game_with_factories(
        seed=seed,
        factories=factories,
        log_enabled=False,
        options=options,
        strict=strict,
    )
    telemetry = st.get("telemetry_history", [])
    _export_telemetry_files(telemetry=telemetry, csv_path=csv_path, json_path=json_path)


def _action_key_from_trigger(trigger: str) -> Optional[str]:
    t = str(trigger or "").strip().lower()
    if t.startswith("main_"):
        payload = t[5:]
    elif t.startswith("followup_"):
        payload = t[len("followup_") :]
        parts = payload.rsplit("_", 1)
        if len(parts) == 2 and parts[1].isdigit():
            payload = parts[0]
    else:
        return None
    if payload == "mine":
        return "mine"
    if payload == "refine":
        return "smelt"
    if payload == "exchange_buy":
        return "exchange_buy"
    if payload == "exchange_sell":
        return "exchange_sell"
    if payload == "commerce":
        return "commerce"
    if payload == "raise_capital":
        return "raise_capital"
    return None


def _round_action_counts_from_telemetry(telemetry: list[dict]) -> dict[int, dict[str, int]]:
    by_round: dict[int, dict[str, int]] = {}
    for snap in telemetry:
        r = int(snap.get("round_number", 0))
        if r <= 0:
            continue
        key = _action_key_from_trigger(str(snap.get("trigger", "")))
        if key is None:
            continue
        if r not in by_round:
            by_round[r] = {
                "mine": 0,
                "smelt": 0,
                "exchange_buy": 0,
                "exchange_sell": 0,
                "commerce": 0,
                "raise_capital": 0,
            }
        by_round[r][key] += 1
    return by_round


def _factory_name(factory: BotFactory) -> str:
    if isinstance(factory, type) and issubclass(factory, BaseBot):
        return str(factory.name)
    name = getattr(factory, "__name__", "")
    if name:
        return str(name)
    return str(factory)


def collect_aggregate_telemetry(
    factories: list[BotFactory],
    requested_games: int,
    base_seed: int,
    options: Optional[SimOptions] = None,
    strict: bool = False,
) -> dict:
    if requested_games <= 0:
        raise ValueError("requested_games must be positive")
    if len(factories) != NUM_PLAYERS:
        raise ValueError(f"Expected {NUM_PLAYERS} factories, got {len(factories)}")

    round_sums: dict[int, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    round_samples: dict[int, int] = defaultdict(int)
    agg_counters: dict[str, int] = {}

    final_spot_sum = 0.0
    final_exchange_pool_sum = 0.0
    final_external_pool_sum = 0.0
    final_total_player_gold_sum = 0.0
    final_total_player_cash_sum = 0.0
    final_avg_player_nw_sum = 0.0

    games_exchange_pool_hit_zero = 0
    games_spot_500_plus = 0
    games_spot_1000 = 0
    ore_depletion_round_sum = 0.0
    ore_depletion_round_count = 0
    seat_wins = [0 for _ in range(NUM_PLAYERS)]

    for g in range(requested_games):
        seed = int(base_seed) + g
        rot = g % NUM_PLAYERS
        lineup = factories[rot:] + factories[:rot]
        winner, final_state, _logs = _run_game_with_factories(
            seed=seed,
            factories=lineup,
            log_enabled=False,
            options=options,
            strict=strict,
        )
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

        ore_depletion_round: Optional[int] = None
        for s in telemetry:
            if int(s.get("ore_deck_size", 0)) <= 0:
                ore_depletion_round = int(s.get("round_number", 0))
                break
        if ore_depletion_round is not None and ore_depletion_round > 0:
            ore_depletion_round_sum += float(ore_depletion_round)
            ore_depletion_round_count += 1

        action_counts_by_round = _round_action_counts_from_telemetry(telemetry)
        end_round_snaps: dict[int, dict] = {}
        for s in telemetry:
            if str(s.get("trigger", "")) == "end_of_round":
                r = int(s.get("round_number", 0))
                if r > 0:
                    end_round_snaps[r] = s

        prev_removed = 0
        prev_added = 0
        for r in range(1, ROUND_TOTAL + 1):
            snap = end_round_snaps.get(r)
            if not snap:
                continue
            players = list(snap.get("players", []) or [])
            player_count = len(players)

            avg_player_cash = 0.0
            avg_player_gold = 0.0
            avg_player_ore = 0.0
            avg_player_nw = 0.0
            avg_upgrades_total = 0.0
            avg_industrialist_owned = 0.0
            avg_merchant_owned = 0.0
            if player_count > 0:
                avg_player_cash = float(sum(float(p.get("cash", 0.0)) for p in players)) / float(player_count)
                avg_player_gold = float(sum(float(p.get("gold", 0.0)) for p in players)) / float(player_count)
                avg_player_ore = float(sum(float(p.get("ore_count", 0.0)) for p in players)) / float(player_count)
                avg_player_nw = float(sum(float(p.get("net_worth_estimate", 0.0)) for p in players)) / float(player_count)
                avg_upgrades_total = (
                    float(sum(float(p.get("upgrades_owned_total", 0.0)) for p in players)) / float(player_count)
                )
                avg_industrialist_owned = (
                    float(
                        sum(
                            float((p.get("upgrades_owned", {}) or {}).get(UPGRADE_INDUSTRIALIST, 0.0))
                            for p in players
                        )
                    )
                    / float(player_count)
                )
                avg_merchant_owned = (
                    float(
                        sum(float((p.get("upgrades_owned", {}) or {}).get(UPGRADE_MERCHANT, 0.0)) for p in players)
                    )
                    / float(player_count)
                )

            a = action_counts_by_round.get(r, {})
            removed_total = int(snap.get("counter_commerce_market_removed_gold_from_exchange", prev_removed))
            added_total = int(snap.get("counter_commerce_market_added_gold_to_exchange", prev_added))
            removed_this_round = max(0, removed_total - prev_removed)
            added_this_round = max(0, added_total - prev_added)
            prev_removed = removed_total
            prev_added = added_total

            ssum = round_sums[r]
            ssum["spot_price"] += float(snap.get("spot_price", 0.0))
            ssum["exchange_pool_gold"] += float(snap.get("exchange_pool_gold", 0.0))
            ssum["external_pool_gold"] += float(snap.get("external_pool_gold", 0.0))
            ssum["total_player_gold"] += float(snap.get("total_player_gold", 0.0))
            ssum["total_player_cash"] += float(snap.get("total_player_cash", 0.0))
            ssum["total_player_ore"] += float(snap.get("total_player_ore", 0.0))
            ssum["ore_deck_size"] += float(snap.get("ore_deck_size", 0.0))
            ssum["ore_discard_size"] += float(snap.get("ore_discard_size", 0.0))
            ssum["commerce_pile_size"] += float(snap.get("commerce_pile_size", 0.0))
            ssum["commerce_deck_remaining"] += float(snap.get("commerce_deck_remaining", 0.0))
            ssum["exchange_buys_this_round"] += float(a.get("exchange_buy", 0))
            ssum["exchange_sells_this_round"] += float(a.get("exchange_sell", 0))
            ssum["commerce_fulfilled_this_round"] += float(a.get("commerce", 0))
            ssum["auto_commerce_market_gold_removed_this_round"] += float(removed_this_round)
            ssum["auto_commerce_market_gold_added_this_round"] += float(added_this_round)
            ssum["raise_capital_actions_this_round"] += float(a.get("raise_capital", 0))
            ssum["mine_actions_this_round"] += float(a.get("mine", 0))
            ssum["smelt_actions_this_round"] += float(a.get("smelt", 0))
            ssum["player_cash"] += avg_player_cash
            ssum["player_gold"] += avg_player_gold
            ssum["player_ore"] += avg_player_ore
            ssum["player_net_worth"] += avg_player_nw
            ssum["upgrades_owned_total"] += avg_upgrades_total
            ssum["industrialist_owned"] += avg_industrialist_owned
            ssum["merchant_owned"] += avg_merchant_owned

            for seat in range(NUM_PLAYERS):
                seat_nw = 0.0
                for p in players:
                    if int(p.get("pid", -1)) == seat:
                        seat_nw = float(p.get("net_worth_estimate", 0.0))
                        break
                ssum[f"net_worth_p{seat}"] += seat_nw

            round_samples[r] += 1

        final_snap = end_round_snaps.get(ROUND_TOTAL, telemetry[-1])
        final_spot_sum += float(final_snap.get("spot_price", 0.0))
        final_exchange_pool_sum += float(final_snap.get("exchange_pool_gold", 0.0))
        final_external_pool_sum += float(final_snap.get("external_pool_gold", 0.0))
        final_total_player_gold_sum += float(final_snap.get("total_player_gold", 0.0))
        final_total_player_cash_sum += float(final_snap.get("total_player_cash", 0.0))
        final_players = list(final_snap.get("players", []) or [])
        if final_players:
            final_avg_player_nw_sum += float(
                sum(float(p.get("net_worth_estimate", 0.0)) for p in final_players) / float(len(final_players))
            )

    by_round: list[dict] = []
    for r in range(1, ROUND_TOTAL + 1):
        n = int(round_samples.get(r, 0))
        if n <= 0:
            continue
        ssum = round_sums[r]
        row = {
            "round_number": r,
            "games_sampled": n,
            "avg_spot_price": ssum["spot_price"] / n,
            "avg_exchange_pool_gold": ssum["exchange_pool_gold"] / n,
            "avg_external_pool_gold": ssum["external_pool_gold"] / n,
            "avg_total_player_gold": ssum["total_player_gold"] / n,
            "avg_total_player_cash": ssum["total_player_cash"] / n,
            "avg_total_player_ore": ssum["total_player_ore"] / n,
            "avg_ore_deck_size": ssum["ore_deck_size"] / n,
            "avg_ore_discard_size": ssum["ore_discard_size"] / n,
            "avg_commerce_pile_size": ssum["commerce_pile_size"] / n,
            "avg_commerce_deck_remaining": ssum["commerce_deck_remaining"] / n,
            "avg_exchange_buys_this_round": ssum["exchange_buys_this_round"] / n,
            "avg_exchange_sells_this_round": ssum["exchange_sells_this_round"] / n,
            "avg_commerce_fulfilled_this_round": ssum["commerce_fulfilled_this_round"] / n,
            "avg_auto_commerce_market_gold_removed_this_round": ssum[
                "auto_commerce_market_gold_removed_this_round"
            ]
            / n,
            "avg_auto_commerce_market_gold_added_this_round": ssum[
                "auto_commerce_market_gold_added_this_round"
            ]
            / n,
            "avg_raise_capital_actions_this_round": ssum["raise_capital_actions_this_round"] / n,
            "avg_mine_actions_this_round": ssum["mine_actions_this_round"] / n,
            "avg_smelt_actions_this_round": ssum["smelt_actions_this_round"] / n,
            "avg_player_cash": ssum["player_cash"] / n,
            "avg_player_gold": ssum["player_gold"] / n,
            "avg_player_ore": ssum["player_ore"] / n,
            "avg_player_net_worth": ssum["player_net_worth"] / n,
            "avg_upgrades_owned_total": ssum["upgrades_owned_total"] / n,
            "avg_industrialist_owned": ssum["industrialist_owned"] / n,
            "avg_merchant_owned": ssum["merchant_owned"] / n,
        }
        for seat in range(NUM_PLAYERS):
            row[f"avg_net_worth_p{seat}"] = ssum[f"net_worth_p{seat}"] / n
        by_round.append(row)

    game_den = float(max(1, requested_games))
    summary = {
        "n_games": int(requested_games),
        "avg_final_spot_price": final_spot_sum / game_den,
        "avg_final_exchange_pool_gold": final_exchange_pool_sum / game_den,
        "avg_final_external_pool_gold": final_external_pool_sum / game_den,
        "avg_final_total_player_gold": final_total_player_gold_sum / game_den,
        "avg_final_total_player_cash": final_total_player_cash_sum / game_den,
        "avg_final_net_worth": final_avg_player_nw_sum / game_den,
        "avg_round_of_ore_depletion": (
            ore_depletion_round_sum / float(ore_depletion_round_count) if ore_depletion_round_count > 0 else None
        ),
        "pct_games_exchange_pool_hit_zero": (100.0 * float(games_exchange_pool_hit_zero) / game_den),
        "pct_games_spot_reached_500_plus": (100.0 * float(games_spot_500_plus) / game_den),
        "pct_games_spot_reached_1000": (100.0 * float(games_spot_1000) / game_den),
    }
    for seat in range(NUM_PLAYERS):
        summary[f"avg_win_pct_p{seat}"] = 100.0 * float(seat_wins[seat]) / game_den
    return {
        "n_games": int(requested_games),
        "base_seed": int(base_seed),
        "lineup": [_factory_name(f) for f in factories],
        "by_round": by_round,
        "summary": summary,
        "aggregate_counters": agg_counters,
        "seat_wins": list(seat_wins),
        "seat_win_rates": [float(seat_wins[i]) / game_den for i in range(NUM_PLAYERS)],
        "seat_win_pcts": [100.0 * float(seat_wins[i]) / game_den for i in range(NUM_PLAYERS)],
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
    print("\n=== AGGREGATE TELEMETRY (GOLD RUSH) ===")
    print(
        f"N={aggregate.get('n_games', 0)} base_seed={aggregate.get('base_seed', 0)} "
        f"lineup={aggregate.get('lineup', [])}"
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
    ore_dep = summary.get("avg_round_of_ore_depletion", None)
    ore_dep_str = f"{ore_dep:.2f}" if isinstance(ore_dep, (int, float)) else "n/a"
    print(
        "Stress flags: "
        f"exchange_pool_zero={summary.get('pct_games_exchange_pool_hit_zero', 0.0):.2f}% "
        f"spot>=500={summary.get('pct_games_spot_reached_500_plus', 0.0):.2f}% "
        f"spot=1000={summary.get('pct_games_spot_reached_1000', 0.0):.2f}% "
        f"avg_ore_depletion_round={ore_dep_str}"
    )
    rows = list(aggregate.get("by_round", []) or [])
    if rows:
        last = rows[-1]
        print(
            "Last round avg actions: "
            f"mine={last.get('avg_mine_actions_this_round', 0.0):.2f} "
            f"smelt={last.get('avg_smelt_actions_this_round', 0.0):.2f} "
            f"buy={last.get('avg_exchange_buys_this_round', 0.0):.2f} "
            f"sell={last.get('avg_exchange_sells_this_round', 0.0):.2f} "
            f"commerce={last.get('avg_commerce_fulfilled_this_round', 0.0):.2f} "
            f"raise={last.get('avg_raise_capital_actions_this_round', 0.0):.2f}"
        )


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="AU: Standard Version simulator + strategy stress harness")
    p.add_argument(
        "--mode",
        choices=[
            "default",
            "mirror",
            "aggregate-telemetry",
            "merchant-sweep",
            "commerce-sweep",
            "explain-upgraderoi",
            "counter-h2h",
            "tournament",
            "explain-bot",
            "compare-bots",
            "ablate-v4",
        ],
        default="default",
        help="Run mode: default (sample/league/degen/search), mirror self-play, or merchant cost sweep",
    )
    p.add_argument("--seed", type=int, default=DEFAULT_BASE_SEED, help="Base seed")
    p.add_argument("--sample-seed", type=int, default=DEFAULT_SAMPLE_SEED, help="Seed for sample game log")
    p.add_argument("--bot", type=str, default=UpgradeROI_v4.name, help="Bot name for mirror/sweep modes")
    p.add_argument(
        "--lineup",
        type=str,
        default="",
        help="Comma-separated 4-bot lineup for aggregate-telemetry mode",
    )
    p.add_argument("--botA", type=str, default=UpgradeROI_v4.name, help="Bot A for compare-bots mode")
    p.add_argument("--botB", type=str, default=UpgradeROI_v4_Competitor.name, help="Bot B for compare-bots mode")
    p.add_argument("--max-rounds", type=int, default=ROUND_TOTAL, help="Max rounds for explain/compare traces")
    p.add_argument("--tables", type=int, default=1, help="Table count for explain-bot mode")
    p.add_argument("--strict", action="store_true", help="Strict integrity checks: raise on first violation")
    p.add_argument(
        "--low-supply-16",
        action="store_true",
        help="Ignored in Gold Rush backend (fixed 32 ore / 32 gold).",
    )

    p.add_argument("--N", "--n", dest="n", type=int, default=LEAGUE_DEFAULT_GAMES, help="Game count")
    p.add_argument(
        "--run-sample",
        action="store_true",
        help="Print a sample game log",
    )
    p.add_argument(
        "--run-league",
        action="store_true",
        help="Run league evaluation",
    )
    p.add_argument(
        "--run-degeneracy",
        action="store_true",
        help="Run degeneracy report on mixed pool",
    )
    p.add_argument(
        "--run-param-search",
        action="store_true",
        help="Run random-search tuning for ParameterBot",
    )

    p.add_argument("--degeneracy-n", type=int, default=DEGENERACY_DEFAULT_GAMES, help="Degeneracy games")
    p.add_argument("--counterplay-n", type=int, default=COUNTERPLAY_DEFAULT_GAMES, help="Counterplay games")
    p.add_argument("--degeneracy-threshold", type=float, default=DEGENERACY_WINRATE_THRESHOLD, help="Degeneracy win-rate threshold")

    p.add_argument("--param-samples", type=int, default=PARAM_SEARCH_SAMPLES, help="Parameter search sample count")
    p.add_argument("--param-stage1", type=int, default=PARAM_SEARCH_STAGE1_GAMES, help="Stage-1 games per parameter set")
    p.add_argument("--param-topk", type=int, default=PARAM_SEARCH_TOPK, help="Top-K finalists after stage-1")
    p.add_argument("--param-stage2", type=int, default=PARAM_SEARCH_STAGE2_GAMES, help="Stage-2 games per finalist")
    p.add_argument(
        "--merchant-costs",
        type=str,
        default="600,700,800,900",
        help="Comma-separated merchant costs for sweep mode",
    )
    p.add_argument(
        "--commerce-payout-scales",
        type=str,
        default="0.9,1.0,1.1",
        help="Comma-separated payout scales for commerce-sweep",
    )
    p.add_argument(
        "--commerce-gold-rate-scales",
        type=str,
        default="0.9,1.0",
        help="Comma-separated gold-output scales for commerce-sweep",
    )
    p.add_argument(
        "--commerce-add-rates",
        type=str,
        default="0,2,4",
        help="Comma-separated extra card adds at Early->Late transition for commerce-sweep",
    )
    p.add_argument(
        "--commerce-sweep-merchant-costs",
        type=str,
        default="",
        help="Optional comma-separated merchant costs for commerce-sweep (default uses current cost only)",
    )
    p.add_argument(
        "--counter-bots",
        type=str,
        default="",
        help="Comma-separated bot names for counter-h2h mode (default: UpgradeROI_v1..v6)",
    )
    p.add_argument(
        "--tournament-repeats",
        type=int,
        default=20,
        help="Tournament repeats per 4-bot table (each repeat includes 4 seat rotations)",
    )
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
        help="Optional path to export aggregate telemetry as CSV (by round)",
    )
    p.add_argument(
        "--export-aggregate-json",
        type=str,
        default="",
        help="Optional path to export aggregate telemetry as JSON",
    )
    return p.parse_args()


def main() -> None:
    args = parse_args()
    export_csv = str(args.export_telemetry_csv or "").strip()
    export_json = str(args.export_telemetry_json or "").strip()
    agg_export_csv = str(args.export_aggregate_csv or "").strip()
    agg_export_json = str(args.export_aggregate_json or "").strip()
    configure_low_supply_16(bool(args.low_supply_16))
    if args.low_supply_16:
        print(
            "LOW_SUPPLY_16 ignored for Gold Rush backend: "
            f"GOLD_SUPPLY_TOTAL={GOLD_SUPPLY_TOTAL}, ORE_DECK_SIZE={ORE_DECK_SIZE}, "
            f"ore_counts={current_ore_counts()}"
        )
    if args.mode == "mirror":
        bot_cls = resolve_bot_class(args.bot)
        mirror = simulate_mirror(bot_cls=bot_cls, requested_games=args.n, base_seed=args.seed, strict=args.strict)
        print_mirror_results(mirror)
        _export_representative_telemetry(
            seed=args.seed,
            factories=[bot_cls for _ in range(NUM_PLAYERS)],
            csv_path=export_csv,
            json_path=export_json,
            strict=args.strict,
        )
        return
    if args.mode == "aggregate-telemetry":
        if str(args.lineup or "").strip():
            names = [x.strip() for x in str(args.lineup).split(",") if x.strip()]
            if len(names) != NUM_PLAYERS:
                raise ValueError(f"--lineup must include exactly {NUM_PLAYERS} bot names")
            factories: list[BotFactory] = [resolve_bot_class(name) for name in names]
        else:
            factories = [cls for cls in LEAGUE_BOT_CLASSES[:NUM_PLAYERS]]
        aggregate = collect_aggregate_telemetry(
            factories=factories,
            requested_games=args.n,
            base_seed=args.seed,
            options=None,
            strict=args.strict,
        )
        print_aggregate_telemetry_summary(aggregate)
        _export_aggregate_telemetry_files(
            aggregate=aggregate,
            csv_path=agg_export_csv,
            json_path=agg_export_json,
        )
        return
    if args.mode == "merchant-sweep":
        bot_cls = resolve_bot_class(args.bot)
        costs = [int(x.strip()) for x in str(args.merchant_costs).split(",") if x.strip()]
        rows = run_merchant_cost_sweep(
            bot_cls=bot_cls,
            merchant_costs=costs,
            requested_games=args.n,
            base_seed=args.seed,
        )
        print_merchant_cost_sweep(rows, requested_games=args.n, bot_name=bot_cls.name)
        _export_representative_telemetry(
            seed=args.seed,
            factories=[bot_cls for _ in range(NUM_PLAYERS)],
            csv_path=export_csv,
            json_path=export_json,
            strict=args.strict,
        )
        return
    if args.mode == "commerce-sweep":
        payout_scales = [float(x.strip()) for x in str(args.commerce_payout_scales).split(",") if x.strip()]
        gold_scales = [float(x.strip()) for x in str(args.commerce_gold_rate_scales).split(",") if x.strip()]
        add_rates = [int(x.strip()) for x in str(args.commerce_add_rates).split(",") if x.strip()]
        merchant_costs = (
            [int(x.strip()) for x in str(args.commerce_sweep_merchant_costs).split(",") if x.strip()]
            if str(args.commerce_sweep_merchant_costs).strip()
            else None
        )
        rep = run_commerce_sweep(
            requested_games=args.n,
            base_seed=args.seed,
            payout_scales=payout_scales,
            gold_rate_scales=gold_scales,
            add_rates=add_rates,
            merchant_costs=merchant_costs,
        )
        print_commerce_sweep(rep)
        _export_representative_telemetry(
            seed=args.seed,
            factories=[cls for cls in LEAGUE_BOT_CLASSES[:NUM_PLAYERS]],
            csv_path=export_csv,
            json_path=export_json,
            strict=args.strict,
        )
        return
    if args.mode == "explain-upgraderoi":
        print_upgrade_roi_explanation()
        _export_representative_telemetry(
            seed=args.seed,
            factories=[UpgradeROI_v4 for _ in range(NUM_PLAYERS)],
            csv_path=export_csv,
            json_path=export_json,
            strict=args.strict,
        )
        return
    if args.mode == "explain-bot":
        bot_cls = resolve_bot_class(args.bot)
        run_explain_bot(
            bot_cls=bot_cls,
            seed=args.seed,
            max_rounds=args.max_rounds,
            tables=args.tables,
            strict=args.strict,
        )
        _export_representative_telemetry(
            seed=args.seed,
            factories=[bot_cls for _ in range(NUM_PLAYERS)],
            csv_path=export_csv,
            json_path=export_json,
            strict=args.strict,
        )
        return
    if args.mode == "compare-bots":
        bot_a = resolve_bot_class(args.botA)
        bot_b = resolve_bot_class(args.botB)
        compare_bots_trace(
            bot_a=bot_a,
            bot_b=bot_b,
            seed=args.seed,
            max_rounds=args.max_rounds,
            strict=args.strict,
        )
        _export_representative_telemetry(
            seed=args.seed,
            factories=[bot_a, bot_b, bot_a, bot_b],
            csv_path=export_csv,
            json_path=export_json,
            strict=args.strict,
        )
        return
    if args.mode == "counter-h2h":
        if args.counter_bots.strip():
            cand_classes = [resolve_bot_class(x.strip()) for x in args.counter_bots.split(",") if x.strip()]
        else:
            cand_classes = TARGETED_COUNTER_BOT_CLASSES
        rep = run_counter_h2h(
            candidates=cand_classes,
            requested_games=args.n,
            base_seed=args.seed,
        )
        print_counter_h2h(rep)
        _export_representative_telemetry(
            seed=args.seed,
            factories=[cand_classes[0], UpgradeROI_v4, UpgradeROI_v4, UpgradeROI_v4],
            csv_path=export_csv,
            json_path=export_json,
            strict=args.strict,
        )
        return
    if args.mode == "tournament":
        rep = run_upgrade_roi_tournament(
            participants=[UpgradeROI_v4] + UPGRADE_ROI_COUNTER_BOT_CLASSES,
            repeats_per_table=args.tournament_repeats,
            base_seed=args.seed,
        )
        print_upgrade_roi_tournament(rep)
        _export_representative_telemetry(
            seed=args.seed,
            factories=[UpgradeROI_v4, UpgradeROI_v4_Competitor, UpgradeROI_v4, UpgradeROI_v4_Competitor],
            csv_path=export_csv,
            json_path=export_json,
            strict=args.strict,
        )
        return
    if args.mode == "ablate-v4":
        rep = run_ablate_v4(requested_games=args.n, base_seed=args.seed, strict=args.strict)
        print_ablate_v4(rep)
        _export_representative_telemetry(
            seed=args.seed,
            factories=[UpgradeROI_v4, UpgradeROI_v4_Competitor, UpgradeROI_v4_Competitor, UpgradeROI_v4_Competitor],
            csv_path=export_csv,
            json_path=export_json,
            strict=args.strict,
        )
        return

    run_any = args.run_sample or args.run_league or args.run_degeneracy or args.run_param_search

    # Default behavior: sample + league.
    run_sample = args.run_sample or not run_any
    run_league = args.run_league or not run_any
    run_degeneracy = args.run_degeneracy
    run_param_search = args.run_param_search

    if args.n <= 0:
        raise ValueError("--n must be positive")
    if args.degeneracy_n <= 0:
        raise ValueError("--degeneracy-n must be positive")
    if args.counterplay_n <= 0:
        raise ValueError("--counterplay-n must be positive")
    if args.param_samples <= 0 or args.param_stage1 <= 0 or args.param_topk <= 0 or args.param_stage2 <= 0:
        raise ValueError("parameter-search counts must be positive")

    if run_sample:
        print_sample_game_log(args.sample_seed, LEAGUE_BOT_CLASSES[:NUM_PLAYERS])
    if run_league:
        league = run_league_evaluation(requested_games=args.n, base_seed=args.seed)
        print_league_results(league, title="LEAGUE EVALUATION")
    if run_degeneracy:
        rep = run_degeneracy_report(
            requested_games=args.degeneracy_n,
            base_seed=args.seed + 1_000_000,
            threshold=args.degeneracy_threshold,
            counterplay_games=args.counterplay_n,
        )
        print_degeneracy_report(rep)
    if run_param_search:
        ps = run_parameter_search(
            base_seed=args.seed + 2_000_000,
            samples=args.param_samples,
            stage1_games=args.param_stage1,
            topk=args.param_topk,
            stage2_games=args.param_stage2,
            opponents=RATIONAL_COUNTERPLAY_CLASSES,
        )
        print_parameter_search_results(ps)
    _export_representative_telemetry(
        seed=args.sample_seed if run_sample else args.seed,
        factories=[cls for cls in LEAGUE_BOT_CLASSES[:NUM_PLAYERS]],
        csv_path=export_csv,
        json_path=export_json,
        strict=args.strict,
    )


if __name__ == "__main__":
    main()
