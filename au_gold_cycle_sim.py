#!/usr/bin/env python3
"""
AU: The Gold Cycle (Full Cycle) simulator.
- Single file, standard library only
- Seedable RNG
- Strict legality enforcement
- 4 heuristic bots + RandomLegal
"""

from __future__ import annotations

import argparse
import math
import random
import statistics
import time
from dataclasses import dataclass, field

# ============================================================================
# TUNABLE CONSTANTS (edit here)
# ============================================================================

# Core
TOTAL_PLAYER_SLOTS = 6
NUM_PLAYERS = 4  # active players in-game
ACTIVE_PLAYER_IDS = (0, 1, 2, 3)
STANDBY_PLAYER_IDS = (4, 5)
EVENT_DECK_TOTAL = 32
ORE_DECK_SIZE = 36
COMMERCE_DECK_SIZE = 32
COMMERCE_EVENT_PHASE_SIZE = 8
COMMERCE_ADD_ON_EVENT = 0
UPGRADE_SUPPLY_PER_TYPE = 6
UPGRADE_COST = 600

# Physical supplies
GOLD_SUPPLY_TOTAL = 36
FUTURES_CARDS_TOTAL = 12
TOTAL_CASH_SUPPLY = 20 * 50 + 50 * 100 + 30 * 500

# Price track
TRACK_LEVELS = [50, 100, 100, 100, 150, 200, 250, 300, 350, 400, 500, 600, 750, 1000]
INITIAL_SPOT_INDEX = 1

# Market die
MARKET_DIE_STEPS = (+2, +1, +1, -1, -1, -2)
VOL_MODE = "per_round"  # {"off", "per_round", "per_turn"}

# Run defaults
DEFAULT_SIM_N = 1000
DEFAULT_BASE_SEED = 12345
DEFAULT_SAMPLE_SEED = 20260216
SAMPLE_LOG_MAX_LINES = 180

# Turn / action policy
ALLOW_PASS_MAIN = False
NO_LEGAL_MAIN_ACTION_UNSECURED_DEBT_PENALTY = 1
MAIN_ACTIONS_PER_TURN = 1
ORE_DRAW_BASE = 1
REFINE_BASE = 1
COMMERCE_BASE = 1
FUTURES_ACTION_LIMIT = 1
FUTURES_AUTO_SETTLE_EACH_ROUND = False

# Spot impacts
REFINE_PRICE_IMPACT = "none"  # {"none", "per_gold", "per_action"}
EXCHANGE_IMPACT_MODE = "per_bar"  # {"per_action", "per_bar"}
COMMERCE_MOVES_SPOT = False

# Economy
START_CASH = 500
START_GOLD_HAND = 0
START_ORE_DRAW = 0
ORE_SALE_PRICE = 50
MINE_COST_PER_ORE = 0
EXCHANGE_BUY_FEE = 0
EXCHANGE_SELL_FEE = 0
LOCAL_INVESTMENT_CASH = 150
DEVELOPMENT_GRANT_CASH = 200
CAPITAL_FLOODS_CASH = 300
STORAGE_COST_PER_GOLD = 50
MARGIN_CALL_PER_FUTURE = 50
LATE_IY_INTEREST_PER_TOKEN = 50
BEAR_IY_INTEREST_PER_TOKEN = 100
LATE_IY_YIELD_PER_VAULT = 50
BEAR_IY_YIELD_PER_VAULT = 100

# Bank / debt
BORROW_CASH_PER_TOKEN = 300
DEBT_PRINCIPAL = 300
DEBT_ENDGAME_PENALTY = 250
BANK_INTEREST_PER_TOKEN = 50
BANK_YIELD_PER_VAULT = 50
EMERGENCY_BORROW_YELLOW_CASH = 200
EMERGENCY_BORROW_RED_CASH_COST = 400
EMERGENCY_LOAN_AMOUNT = 500
EMERGENCY_LOAN_CAP_TOKENS = 10

# Commerce-event phase payout scaling for cash outputs.
# (Phase-specific contract payouts are explicitly encoded in the deck lists.)
PHASE_CASH_PAYOUT_MULT = {
    "EARLY": 1.0,
    "LATE": 1.0,
    "BEAR": 1.0,
}

# Elimination handling
ELIMINATED_NET_WORTH = -1_000_000_000

# Physical component limits (for reporting)
COMPONENT_LIMITS = {
    "ore_cards": ORE_DECK_SIZE,
    "gold_bars": GOLD_SUPPLY_TOTAL,
    "futures_contracts": FUTURES_CARDS_TOTAL,
    "debt_tokens": 36,
    "commerce_cards": COMMERCE_DECK_SIZE,
}

PHYSICAL_COUNTER_KEYS = (
    "times_gold_supply_hit_zero",
    "times_cash_settlement_smelt",
    "times_cash_settlement_exchange_buy",
    "times_cash_settlement_futures_long_settlement",
    "times_cash_settlement_commerce_gold_output",
    "times_futures_cards_exhausted",
    "times_upgrade_supply_exhausted_industrialist",
    "times_upgrade_supply_exhausted_merchant",
    "times_upgrade_supply_exhausted_financier",
    "times_commerce_deck_empty",
    "times_cash_bank_exhausted",
    "mania_bear_trigger_count",
    "debt_forgiven_by_forfeit_count",
    "eliminations_count",
)

# Bot tuning knobs
BOT_TUNABLES = {
    "COMMON": {
        "spot_floor": 100,
        "spot_cheap": 150,
        "spot_mid": 250,
        "spot_high": 400,
        "settlement_buffer_rounds": 3,
        "iy_lookahead_rounds": 3,
    },
    "SMELTER_HOARDER": {
        "mine_upgrade_target": 2,
        "refine_upgrade_target": 2,
        "gold_hold_target": 4,
        "surplus_gold_for_vault": 2,
        "refine_low_spot_threshold": 100,
        "ore_backlog_refine": 4,
        "long_spot_threshold": 100,
        "max_long_open": 2,
        "exchange_buy_cheap_threshold": 100,
        "exchange_buy_cash_reserve": 600,
        "exchange_sell_high_threshold": 400,
        "buy_reserve_pre": 520,
        "buy_reserve_post": 480,
    },
    "DERIVATIVES_SPECULATOR": {
        "max_contracts": 8,
        "max_open_per_turn": 2,
        "low_spot_threshold": 150,
        "high_spot_threshold": 400,
        "close_long_high_threshold": 400,
        "close_short_low_threshold": 150,
        "trend_window": 4,
        "settlement_buffer_rounds": 3,
        "buy_reserve_pre": 650,
        "buy_reserve_post": 600,
    },
    "COMMERCE_BROKER": {
        "contract_eval_k": 12,
        "commerce_upgrade_target": 3,
        "refine_upgrade_target": 2,
        "mine_upgrade_target": 1,
        "ore_low_target": 4,
        "exchange_sell_high_threshold": 400,
        "exchange_buy_low_threshold": 100,
        "long_spot_threshold": 120,
        "buy_reserve_pre": 580,
        "buy_reserve_post": 520,
    },
    "BANK_YIELD_CONTROLLER": {
        "max_debt": 4,
        "safe_debt": 1,
        "cash_liquidity_target": 500,
        "iy_lookahead_rounds": 3,
        "vault_spot_threshold": 250,
        "gold_hold_target": 3,
        "long_spot_threshold": 120,
        "short_high_threshold": 450,
        "buy_reserve_pre": 620,
        "buy_reserve_post": 560,
    },
    "BALANCED_V2": {
        "buy_reserve_pre": 620,
        "buy_reserve_post": 540,
        "ore_low_target": 4,
        "ore_backlog_refine": 4,
        "refine_min_spot": 180,
        "refine_low_spot_guard": 100,
        "refine_low_spot_backlog_min": 6,
        "sell_spot": 280,
        "sell_if_gold": 4,
        "buy_spot": 130,
        "buy_cash_min": 700,
        "long_low_spot": 120,
        "long_cash_min": 500,
        "short_high_spot": 420,
        "short_settlement_buffer": 3,
        "max_short_open": 2,
        "max_long_open": 2,
        "close_long_high": 360,
        "close_short_low": 170,
        "top_commerce_score_threshold": 160,
        "commerce_min_score_to_take": 20,
        "debt_bank_threshold": 2,
    },
}

BOT_DEBUG_KEYS = (
    "mines",
    "smelts",
    "exchange_buys",
    "exchange_sells",
    "commerce_fulfilled",
    "futures_long_open",
    "futures_long_close",
    "futures_short_open",
    "futures_short_close",
    "bank_borrow",
    "vault_deposit",
    "vault_withdraw",
    "eliminations",
)

# Endgame futures if still open
FINAL_FUTURES_RESOLUTION = "mark_to_market"  # {"mark_to_market", "force_settlement"}

# Event / payout counting rules
GOLD_PAYOUT_COUNTS_HAND = True
GOLD_PAYOUT_COUNTS_VAULT = False
GOLD_PAYOUT_COUNTS_COLLATERAL = True

# Upgrades (3 archetypes)
UPGRADE_INDUSTRIALIST = "INDUSTRIALIST"
UPGRADE_MERCHANT = "MERCHANT"
UPGRADE_FINANCIER = "FINANCIER"


# ============================================================================
# Static rules data
# ============================================================================

EVENT_EARLY = ["EARLY"] * COMMERCE_EVENT_PHASE_SIZE
EVENT_LATE = ["LATE"] * COMMERCE_EVENT_PHASE_SIZE
EVENT_BEAR = ["BEAR"] * COMMERCE_EVENT_PHASE_SIZE
ROUND_TOTAL = len(EVENT_EARLY) + len(EVENT_LATE) + len(EVENT_BEAR)
EVENT_DRAWS_PER_PHASE = {
    "EARLY": 1,
    "LATE": 2,
    "BEAR": 1,
}

ORE_CARD_DEFS = {
    "Nugget": {"refinable": True, "refine_cost": 0},
    "High Purity Ore": {"refinable": True, "refine_cost": 50},
    "Normal Purity Ore": {"refinable": True, "refine_cost": 100},
    "Low Purity Ore": {"refinable": True, "refine_cost": 150},
    "Diamond": {"refinable": False, "refine_cost": 0},
    "Fool's Gold": {"refinable": False, "refine_cost": 0},
}

ORE_COUNTS_36 = {
    "Nugget": 6,
    "High Purity Ore": 9,
    "Normal Purity Ore": 9,
    "Low Purity Ore": 9,
    "Diamond": 3,
}
assert sum(ORE_COUNTS_36.values()) == 36

# Fool's Gold remains in definitions for compatibility, but with zero count in this deck.
if "Fool's Gold" not in ORE_COUNTS_36:
    ORE_COUNTS_36["Fool's Gold"] = 0

assert len(EVENT_EARLY) == 8
assert len(EVENT_LATE) == 8
assert len(EVENT_BEAR) == 8
assert ROUND_TOTAL == 24
assert EVENT_DECK_TOTAL == (
    len(EVENT_EARLY) * EVENT_DRAWS_PER_PHASE["EARLY"]
    + len(EVENT_LATE) * EVENT_DRAWS_PER_PHASE["LATE"]
    + len(EVENT_BEAR) * EVENT_DRAWS_PER_PHASE["BEAR"]
)
assert len(ACTIVE_PLAYER_IDS) == NUM_PLAYERS
assert len(STANDBY_PLAYER_IDS) == (TOTAL_PLAYER_SLOTS - NUM_PLAYERS)

assert COMMERCE_DECK_SIZE == EVENT_DECK_TOTAL

EARLY_PHASE_EVENT_SPECS: list[tuple[str, str, tuple[tuple[str, int], ...], tuple[tuple[str, int], ...]]] = [
    ("contract", "SMELTER'S CONTRACT: 3 Ore -> 2 Gold", (("ore_any", 3),), (("gold", 2),)),
    ("contract", "ASSAY OFFICE: 3 Ore -> 2 Gold", (("ore_any", 3),), (("gold", 2),)),
    ("contract", "FEDERAL MINT: 2 Gold -> $500", (("gold", 2),), (("cash", 500),)),
    ("contract", "BANKING HOUSE: $300 -> 2 Gold", (("cash", 300),), (("gold", 2),)),
    ("contract", "SOVEREIGN RESERVE: 2 Gold -> $350", (("gold", 2),), (("cash", 350),)),
    ("contract", "BULLION DEALER: 2 Gold -> $400", (("gold", 2),), (("cash", 400),)),
    ("contract", "PRIVATE INVESTOR: 2 Gold -> $450", (("gold", 2),), (("cash", 450),)),
    ("contract", "FEDERAL MINT: 2 Gold -> $500", (("gold", 2),), (("cash", 500),)),
]

LATE_PHASE_EVENT_SPECS: list[tuple[str, str, tuple[tuple[str, int], ...], tuple[tuple[str, int], ...]]] = [
    ("contract", "BULLION DEALER: $750 -> 3 Gold", (("cash", 750),), (("gold", 3),)),
    ("contract", "JEWELLER'S GUILD: 1 Diamond -> 2 Gold", (("diamond", 1),), (("gold", 2),)),
    ("contract", "LUXURY RETAIL: 1 Diamond -> 3 Gold", (("diamond", 1),), (("gold", 3),)),
    ("contract", "COMMODITY FUND: 2 Gold -> $800", (("gold", 2),), (("cash", 800),)),
    ("contract", "PRIVATE INVESTOR: 2 Gold -> $900", (("gold", 2),), (("cash", 900),)),
    ("contract", "GOLDSMITH: 2 Gold -> $1000", (("gold", 2),), (("cash", 1000),)),
    ("contract", "CROWN HOLDINGS: 2 Gold -> $1100", (("gold", 2),), (("cash", 1100),)),
    ("contract", "FEDERAL MINT: 3 Gold -> $1200", (("gold", 3),), (("cash", 1200),)),
    ("contract", "SOVEREIGN RESERVE: 3 Gold -> $1300", (("gold", 3),), (("cash", 1300),)),
    ("contract", "CAPITAL TRUST: 3 Gold -> $1400", (("gold", 3),), (("cash", 1400),)),
    ("contract", "CENTRAL BANK: 3 Gold -> $1500", (("gold", 3),), (("cash", 1500),)),
    ("contract", "ASSAY OFFICE: 2 Ore -> 2 Gold", (("ore_any", 2),), (("gold", 2),)),
    ("special", "SETTLEMENT DAY!", (), ()),
    ("special", "SETTLEMENT DAY!", (), ()),
    ("special", "INTEREST & YIELD DUE!", (), ()),
    # Provided list contains 15 unique cards for a 16-card Late phase.
    # Duplicate I&Y once so Late still draws 2 cards across all 8 rounds.
    ("special", "INTEREST & YIELD DUE!", (), ()),
]

BEAR_PHASE_EVENT_SPECS: list[tuple[str, str, tuple[tuple[str, int], ...], tuple[tuple[str, int], ...]]] = [
    ("contract", "PRIVATE INVESTOR: $600 -> 2 Gold", (("cash", 600),), (("gold", 2),)),
    ("contract", "BULLION DEALER: $500 -> 2 Gold", (("cash", 500),), (("gold", 2),)),
    ("contract", "LIQUIDATION SALE: $400 -> 2 Gold", (("cash", 400),), (("gold", 2),)),
    ("contract", "BANKING HOUSE: $300 -> 2 Gold", (("cash", 300),), (("gold", 2),)),
    ("contract", "STATE BUYBACK: 2 Gold -> $500", (("gold", 2),), (("cash", 500),)),
    ("special", "SETTLEMENT DAY!", (), ()),
    ("special", "INTEREST & YIELD DUE!", (), ()),
    ("special", "MARGIN CALL!", (), ()),
]

UPGRADE_ARCHETYPE_KEYS = (
    UPGRADE_INDUSTRIALIST,
    UPGRADE_MERCHANT,
    UPGRADE_FINANCIER,
)

# Legacy aliases are kept so existing bot code still compiles, but all aliases
# route to one of the 3 archetypes and consume that archetype's shared supply.
UPGRADE_ARCHETYPE_ALIASES = {
    UPGRADE_INDUSTRIALIST: UPGRADE_INDUSTRIALIST,
    UPGRADE_MERCHANT: UPGRADE_MERCHANT,
    UPGRADE_FINANCIER: UPGRADE_FINANCIER,
    "ORE EXTRACTION": UPGRADE_INDUSTRIALIST,
    "REFINERY EXPANSION": UPGRADE_INDUSTRIALIST,
    "TRADING DESK": UPGRADE_MERCHANT,
    "MERCANTILE GUILD": UPGRADE_MERCHANT,
    "DERIVATIVES DESK": UPGRADE_FINANCIER,
    "PRIVATE BANK": UPGRADE_FINANCIER,
}

UPGRADE_ARCHETYPE_ALIAS_KEYS: dict[str, tuple[str, ...]] = {
    arch: tuple(k for k, v in UPGRADE_ARCHETYPE_ALIASES.items() if v == arch)
    for arch in UPGRADE_ARCHETYPE_KEYS
}

UPGRADE_COSTS = {name: UPGRADE_COST for name in UPGRADE_ARCHETYPE_ALIASES}
ALL_UPGRADES = tuple(UPGRADE_COSTS)


# ============================================================================
# Data model
# ============================================================================


class IllegalActionError(Exception):
    pass


def fresh_bot_debug() -> dict[str, int]:
    return {k: 0 for k in BOT_DEBUG_KEYS}


def fresh_component_ran_out() -> dict[str, bool]:
    return {k: False for k in COMPONENT_LIMITS}


def fresh_component_peak() -> dict[str, int]:
    return {k: 0 for k in COMPONENT_LIMITS}


def fresh_physical_counters() -> dict[str, int]:
    return {k: 0 for k in PHYSICAL_COUNTER_KEYS}


def fresh_elimination_causes() -> dict[str, int]:
    return {
        "short_settlement_unpaid_after_emergency_forfeit": 0,
        "interest_unpaid_after_emergency_forfeit": 0,
        "other": 0,
    }


@dataclass(frozen=True)
class Action:
    kind: str
    qty: int = 0
    mode: str = ""


@dataclass(frozen=True)
class CommerceContract:
    cid: int
    name: str
    inputs: tuple[tuple[str, int], ...]
    outputs: tuple[tuple[str, int], ...]
    phase: str = ""


@dataclass
class RoundEffects:
    exchange_fees_waived: bool = False
    mine_bonus_ore: int = 0
    exchange_capacity_bonus: int = 0
    futures_capacity_bonus: int = 0
    refine_cost_waived: bool = False
    refine_closed: bool = False
    mine_closed: bool = False
    exchange_closed: bool = False
    bank_closed: bool = False
    futures_blocked: bool = False
    buy_spot_impact: int = 1
    sell_spot_impact: int = 1
    infrastructure_sale_enabled: bool = False
    end_round_gold_cash_per_bar: int = 0


@dataclass
class PlayerState:
    pid: int
    bot_name: str
    cash: int = START_CASH
    gold_hand: int = START_GOLD_HAND
    ore_hand: list[str] = field(default_factory=list)

    secured_debt_tokens: int = 0
    unsecured_debt_tokens: int = 0
    collateral_gold: int = 0
    collateral_cash: int = 0
    vault_gold: int = 0

    futures_long: int = 0
    futures_short: int = 0

    upgrades: dict[str, int] = field(default_factory=dict)
    free_upgrade_tokens: int = 0
    free_futures_long_tokens: int = 0

    bought_upgrade_types_turn: set[str] = field(default_factory=set)
    infrastructure_sale_used_turn: bool = False

    # stats
    commerce_fulfilled_total: int = 0
    upgrades_bought_total: int = 0
    illegal_blocked_total: int = 0
    eliminated: bool = False
    elimination_reason: str = ""
    debt_forgiven_by_forfeit: int = 0
    bot_debug: dict[str, int] = field(default_factory=fresh_bot_debug)

    def yellow_debt_tokens(self) -> int:
        return int(self.collateral_gold)

    def red_debt_tokens(self) -> int:
        return int(self.collateral_cash // DEBT_PRINCIPAL)

    def total_debt_tokens(self) -> int:
        # Debt is fully collateralized by design in this ruleset:
        # yellow debt = collateral gold, red debt = collateral cash / principal.
        return self.yellow_debt_tokens() + self.red_debt_tokens() + self.unsecured_debt_tokens

    def total_upgrade_count(self) -> int:
        return sum(self.upgrades.get(u, 0) for u in UPGRADE_ARCHETYPE_KEYS)

    def payout_gold_count(self) -> int:
        n = 0
        if GOLD_PAYOUT_COUNTS_HAND:
            n += self.gold_hand
        if GOLD_PAYOUT_COUNTS_VAULT:
            n += self.vault_gold
        if GOLD_PAYOUT_COUNTS_COLLATERAL:
            n += self.collateral_gold
        return n


@dataclass
class GameState:
    rng: random.Random
    players: list[PlayerState]

    event_deck: list[CommerceContract | str]
    ore_deck: list[str]
    ore_discard: list[str]

    commerce_deck: list[CommerceContract]
    commerce_pile: list[CommerceContract]
    commerce_discard: list[CommerceContract]

    upgrade_supply: dict[str, int]

    spot_idx: int
    gold_supply_remaining: int
    futures_cards_remaining: int
    round_index: int = 0
    event_draw_index: int = 0
    current_event: str = ""
    round_effects: RoundEffects = field(default_factory=RoundEffects)
    mania_triggered: bool = False
    mania_forced_bear_start_round: int = -1
    late_bull_commerce_release_done: bool = False
    bear_market_ore_refresh_done: bool = False

    logs: list[str] = field(default_factory=list)
    log_enabled: bool = True
    component_ran_out: dict[str, bool] = field(default_factory=fresh_component_ran_out)
    component_peak: dict[str, int] = field(default_factory=fresh_component_peak)
    counters: dict[str, int] = field(default_factory=fresh_physical_counters)
    elimination_causes: dict[str, int] = field(default_factory=fresh_elimination_causes)
    commerce_empty_recorded: bool = False

    def log(self, msg: str) -> None:
        if self.log_enabled:
            self.logs.append(msg)

    def phase(self) -> str:
        if self.mania_forced_bear_start_round >= 0 and self.round_index >= self.mania_forced_bear_start_round:
            return "BEAR"
        early_cut = len(EVENT_EARLY)
        late_cut = len(EVENT_EARLY) + len(EVENT_LATE)
        if self.round_index < early_cut:
            return "EARLY"
        if self.round_index < late_cut:
            return "LATE"
        return "BEAR"

    def spot_price(self) -> int:
        return TRACK_LEVELS[self.spot_idx]


# ============================================================================
# Deck builders
# ============================================================================


def build_ore_deck(rng: random.Random) -> list[str]:
    base_size = 36
    if ORE_DECK_SIZE != base_size:
        # Keep simple and deterministic: proportional scaling from 36.
        raw = {k: (v * ORE_DECK_SIZE) / float(base_size) for k, v in ORE_COUNTS_36.items()}
        counts = {k: int(math.floor(v)) for k, v in raw.items()}
        rem = ORE_DECK_SIZE - sum(counts.values())
        order = sorted(raw, key=lambda k: raw[k] - counts[k], reverse=True)
        for i in range(rem):
            counts[order[i % len(order)]] += 1
    else:
        counts = dict(ORE_COUNTS_36)

    deck: list[str] = []
    for card, n in counts.items():
        deck.extend([card] * n)
    rng.shuffle(deck)
    return deck


def _contract(
    cid: int,
    name: str,
    inputs: tuple[tuple[str, int], ...],
    outputs: tuple[tuple[str, int], ...],
    phase: str = "",
) -> CommerceContract:
    return CommerceContract(cid=cid, name=name, inputs=inputs, outputs=outputs, phase=phase)


def build_event_deck(rng: random.Random) -> list[CommerceContract | str]:
    # Commerce-Event deck (32 total): 8 Early, 16 Late, 8 Bear.
    cid = 0
    phase_spec_t = tuple[str, str, tuple[tuple[str, int], ...], tuple[tuple[str, int], ...]]

    def build_phase(phase: str, specs: list[phase_spec_t]) -> list[CommerceContract | str]:
        nonlocal cid
        cards: list[CommerceContract | str] = []
        for kind, name, inputs, outputs in specs:
            if kind == "special":
                cards.append(name)
            elif kind == "contract":
                cards.append(_contract(cid, name, inputs, outputs, phase=phase))
                cid += 1
            else:
                raise RuntimeError(f"Unknown phase-card kind: {kind}")
        rng.shuffle(cards)
        return cards

    early = build_phase("EARLY", EARLY_PHASE_EVENT_SPECS)
    late = build_phase("LATE", LATE_PHASE_EVENT_SPECS)
    bear = build_phase("BEAR", BEAR_PHASE_EVENT_SPECS)
    deck = early + late + bear
    assert len(deck) == EVENT_DECK_TOTAL
    return deck


def build_commerce_deck(rng: random.Random) -> list[CommerceContract]:
    # Legacy compatibility: commerce contracts now come from the Commerce-Event deck.
    return []


# ============================================================================
# Utility
# ============================================================================


def actions_of(legal: list[Action], kind: str, mode: str | None = None) -> list[Action]:
    if mode is None:
        return [a for a in legal if a.kind == kind]
    return [a for a in legal if a.kind == kind and a.mode == mode]


def max_qty(actions: list[Action]) -> Action | None:
    return max(actions, key=lambda a: a.qty) if actions else None


def min_qty(actions: list[Action]) -> Action | None:
    return min(actions, key=lambda a: a.qty) if actions else None


def max_qty_leq(actions: list[Action], qty_cap: int) -> Action | None:
    if qty_cap <= 0:
        return None
    cands = [a for a in actions if a.qty <= qty_cap]
    return max_qty(cands)


def canonical_upgrade(upgrade: str) -> str:
    if upgrade not in UPGRADE_ARCHETYPE_ALIASES:
        raise IllegalActionError(f"Unknown upgrade: {upgrade}")
    return UPGRADE_ARCHETYPE_ALIASES[upgrade]


def fresh_player_upgrades() -> dict[str, int]:
    return {u: 0 for u in ALL_UPGRADES}


def fresh_upgrade_supply() -> dict[str, int]:
    d = {u: UPGRADE_SUPPLY_PER_TYPE for u in ALL_UPGRADES}
    for arch in UPGRADE_ARCHETYPE_KEYS:
        for alias in UPGRADE_ARCHETYPE_ALIAS_KEYS[arch]:
            d[alias] = UPGRADE_SUPPLY_PER_TYPE
    return d


# ============================================================================
# Simulator engine
# ============================================================================


class Simulator:
    def __init__(self, rng: random.Random, bots: list["BaseBot"], log_enabled: bool = True):
        self.rng = rng
        self.bots = bots

        players: list[PlayerState] = []
        for i, b in enumerate(bots):
            players.append(PlayerState(pid=i, bot_name=b.name, upgrades=fresh_player_upgrades()))

        self.s = GameState(
            rng=rng,
            players=players,
            event_deck=build_event_deck(rng),
            ore_deck=build_ore_deck(rng),
            ore_discard=[],
            commerce_deck=build_commerce_deck(rng),
            commerce_pile=[],
            commerce_discard=[],
            upgrade_supply=fresh_upgrade_supply(),
            spot_idx=INITIAL_SPOT_INDEX,
            gold_supply_remaining=GOLD_SUPPLY_TOTAL - sum(p.gold_hand + p.collateral_gold for p in players),
            futures_cards_remaining=FUTURES_CARDS_TOTAL,
            logs=[],
            log_enabled=log_enabled,
        )
        self.spot_history: list[int] = [self.s.spot_price()]

        if START_ORE_DRAW > 0:
            for p in self.s.players:
                self.draw_ore_cards(p.pid, START_ORE_DRAW)

        self.update_component_tracking()
        self.validate_state("init")

    # ---------- state helpers ----------

    def record_illegal_block(self, pid: int, msg: str) -> None:
        p = self.s.players[pid]
        p.illegal_blocked_total += 1
        self.s.log(f"    P{pid} illegal blocked: {msg}")

    def spot_price(self) -> int:
        return self.s.spot_price()

    def move_spot(self, delta: int) -> None:
        old = self.s.spot_idx
        self.s.spot_idx = max(0, min(len(TRACK_LEVELS) - 1, self.s.spot_idx + delta))
        if old != self.s.spot_idx:
            self.s.log(f"    Spot move {delta:+d}: {TRACK_LEVELS[old]} -> {TRACK_LEVELS[self.s.spot_idx]}")
        else:
            self.s.log(f"    Spot move {delta:+d}: clamped at {TRACK_LEVELS[self.s.spot_idx]}")
        if self.s.spot_price() >= 1000:
            self.s.mania_triggered = True
        self.spot_history.append(self.s.spot_price())

    def add_bot_debug(self, pid: int, key: str, amount: int = 1) -> None:
        if amount <= 0:
            return
        p = self.s.players[pid]
        if key not in p.bot_debug:
            p.bot_debug[key] = 0
        p.bot_debug[key] += amount

    def bump_counter(self, key: str, amount: int = 1) -> None:
        if amount <= 0:
            return
        if key not in self.s.counters:
            self.s.counters[key] = 0
        self.s.counters[key] += amount

    def total_player_cash(self) -> int:
        return sum(p.cash for p in self.s.players)

    def cash_bank_remaining(self) -> int:
        return max(0, TOTAL_CASH_SUPPLY - self.total_player_cash())

    def player_physical_gold_total(self) -> int:
        return sum(p.gold_hand + p.collateral_gold for p in self.s.players)

    def upgrade_count(self, p: PlayerState, upgrade_name: str) -> int:
        arch = canonical_upgrade(upgrade_name)
        return p.upgrades.get(arch, 0)

    def set_upgrade_count(self, p: PlayerState, upgrade_name: str, new_value: int) -> None:
        arch = canonical_upgrade(upgrade_name)
        v = max(0, int(new_value))
        p.upgrades[arch] = v
        for alias in UPGRADE_ARCHETYPE_ALIAS_KEYS[arch]:
            p.upgrades[alias] = v

    def add_upgrade_count(self, p: PlayerState, upgrade_name: str, delta: int) -> None:
        arch = canonical_upgrade(upgrade_name)
        self.set_upgrade_count(p, arch, self.upgrade_count(p, arch) + delta)

    def upgrade_supply_remaining(self, upgrade_name: str) -> int:
        arch = canonical_upgrade(upgrade_name)
        return self.s.upgrade_supply.get(arch, 0)

    def set_upgrade_supply(self, upgrade_name: str, new_value: int) -> None:
        arch = canonical_upgrade(upgrade_name)
        v = max(0, int(new_value))
        self.s.upgrade_supply[arch] = v
        for alias in UPGRADE_ARCHETYPE_ALIAS_KEYS[arch]:
            self.s.upgrade_supply[alias] = v

    def add_upgrade_supply(self, upgrade_name: str, delta: int) -> None:
        arch = canonical_upgrade(upgrade_name)
        before = self.upgrade_supply_remaining(arch)
        after = before + delta
        if after < 0:
            raise RuntimeError(f"Negative upgrade supply for {arch}")
        self.set_upgrade_supply(arch, after)
        if before > 0 and after == 0:
            key = f"times_upgrade_supply_exhausted_{arch.lower()}"
            self.bump_counter(key, 1)

    def _note_gold_supply_decrease(self, before: int, after: int) -> None:
        if before > 0 and after == 0:
            self.bump_counter("times_gold_supply_hit_zero", 1)
            self.s.component_ran_out["gold_bars"] = True

    def consume_gold_supply(self, qty: int) -> int:
        if qty <= 0:
            return 0
        before = self.s.gold_supply_remaining
        taken = min(qty, before)
        self.s.gold_supply_remaining -= taken
        self._note_gold_supply_decrease(before, self.s.gold_supply_remaining)
        return taken

    def add_gold_supply(self, qty: int) -> None:
        if qty <= 0:
            return
        self.s.gold_supply_remaining += qty
        if self.s.gold_supply_remaining > GOLD_SUPPLY_TOTAL:
            raise RuntimeError("Gold supply exceeds total physical bars")

    def consume_futures_cards_supply(self, qty: int) -> int:
        if qty <= 0:
            return 0
        before = self.s.futures_cards_remaining
        taken = min(qty, before)
        self.s.futures_cards_remaining -= taken
        if before > 0 and self.s.futures_cards_remaining == 0:
            self.bump_counter("times_futures_cards_exhausted", 1)
            self.s.component_ran_out["futures_contracts"] = True
        return taken

    def add_futures_cards_supply(self, qty: int) -> None:
        if qty <= 0:
            return
        self.s.futures_cards_remaining += qty
        if self.s.futures_cards_remaining > FUTURES_CARDS_TOTAL:
            raise RuntimeError("Futures cards supply exceeds total physical cards")

    def credit_cash(self, pid: int, amount: int, reason: str) -> int:
        if amount <= 0:
            return 0
        p = self.s.players[pid]
        bank_remaining = self.cash_bank_remaining()
        granted = min(amount, bank_remaining)
        if granted < amount:
            self.bump_counter("times_cash_bank_exhausted", 1)
            self.s.log(
                f"    CASH BANK EXHAUSTED during {reason}: requested=${amount}, granted=${granted}, bank_remaining=${bank_remaining}"
            )
        p.cash += granted
        return granted

    def debit_cash(self, pid: int, amount: int) -> None:
        if amount < 0:
            raise IllegalActionError("Negative debit amount")
        p = self.s.players[pid]
        if p.cash < amount:
            raise IllegalActionError("Insufficient cash")
        p.cash -= amount

    def component_usage(self) -> dict[str, int]:
        total_gold = self.player_physical_gold_total()
        total_futures = sum(p.futures_long + p.futures_short for p in self.s.players)
        total_debt = sum(p.total_debt_tokens() for p in self.s.players)
        unrevealed_commerce_events = sum(
            1 for ev in self.s.event_deck[self.s.event_draw_index :] if isinstance(ev, CommerceContract)
        )
        total_commerce_cards = unrevealed_commerce_events + len(self.s.commerce_pile) + len(self.s.commerce_discard)
        total_ore_cards = len(self.s.ore_deck) + len(self.s.ore_discard) + sum(len(p.ore_hand) for p in self.s.players)
        return {
            "ore_cards": total_ore_cards,
            "gold_bars": total_gold,
            "futures_contracts": total_futures,
            "debt_tokens": total_debt,
            "commerce_cards": total_commerce_cards,
        }

    def update_component_tracking(self) -> None:
        usage = self.component_usage()
        s = self.s
        for key, value in usage.items():
            if value > s.component_peak[key]:
                s.component_peak[key] = value

        # "Ran out" semantics:
        # - ore_cards: ore draw pile emptied at least once.
        # - commerce_cards: no contracts available in deck or pile at least once.
        # - gold/futures supply runout tracked via dedicated counters.
        if len(s.ore_deck) == 0:
            s.component_ran_out["ore_cards"] = True
        unrevealed = sum(1 for ev in s.event_deck[s.event_draw_index :] if isinstance(ev, CommerceContract))
        if unrevealed + len(s.commerce_pile) == 0:
            s.component_ran_out["commerce_cards"] = True
            if not s.commerce_empty_recorded:
                s.commerce_empty_recorded = True
                self.bump_counter("times_commerce_deck_empty", 1)
        else:
            s.commerce_empty_recorded = False

        for key in ("debt_tokens",):
            if usage[key] > COMPONENT_LIMITS[key]:
                s.component_ran_out[key] = True

    def rounds_until_next_event(self, key: str) -> int | None:
        key_u = key.upper()
        draw_ptr = self.s.event_draw_index
        for round_i in range(self.s.round_index + 1, ROUND_TOTAL):
            if round_i < len(EVENT_EARLY):
                phase = "EARLY"
            elif round_i < len(EVENT_EARLY) + len(EVENT_LATE):
                phase = "LATE"
            else:
                phase = "BEAR"
            draws = EVENT_DRAWS_PER_PHASE[phase]
            if draw_ptr >= len(self.s.event_deck):
                return None
            for j in range(draws):
                idx = draw_ptr + j
                if idx >= len(self.s.event_deck):
                    break
                ev = self.s.event_deck[idx]
                ev_name = ev.name if isinstance(ev, CommerceContract) else str(ev)
                if key_u in ev_name.upper():
                    return round_i - self.s.round_index
            draw_ptr += draws
        return None

    def recent_spot_delta(self, window: int = 4) -> int:
        if len(self.spot_history) < 2:
            return 0
        w = max(1, window)
        start = self.spot_history[max(0, len(self.spot_history) - (w + 1))]
        end = self.spot_history[-1]
        return end - start

    def smelt_cost(self, card: str) -> int:
        info = ORE_CARD_DEFS.get(card)
        if not info or not info["refinable"]:
            return 10**9
        if self.s.round_effects.refine_cost_waived:
            return 0
        return int(info["refine_cost"])

    def ore_value_rank(self, card: str) -> int:
        rank = {
            "Nugget": 0,
            "High Purity Ore": 1,
            "Normal Purity Ore": 2,
            "Low Purity Ore": 3,
            "Diamond": 4,
            "Fool's Gold": 5,
        }
        return rank.get(card, 9)

    def estimate_can_cover_shorts(self, pid: int, lookahead_rounds: int) -> int:
        p = self.s.players[pid]
        if p.eliminated:
            return 0

        # Cash-settled short risk estimate: how many short contracts can be paid at settlement spot.
        spot = max(1, self.spot_price())
        liquidatable_gold_value = spot * p.gold_hand
        long_cash_value = spot * p.futures_long
        total_cash_equiv = p.cash + liquidatable_gold_value + long_cash_value
        return total_cash_equiv // spot

    def _shadow_value_contract(self, contract: CommerceContract) -> int:
        spot = self.spot_price()
        fee = EXCHANGE_BUY_FEE
        sell_fee = EXCHANGE_SELL_FEE
        ore_shadow = max(ORE_SALE_PRICE, spot - 75)
        diamond_shadow = max(2 * spot, 180)

        score = 0
        for key, qty in contract.outputs:
            if key == "cash":
                score += qty
            elif key == "gold":
                score += qty * max(0, spot - sell_fee)
            elif key == "ore_any":
                score += qty * ore_shadow
            elif key == "diamond":
                score += qty * diamond_shadow
        for key, qty in contract.inputs:
            if key == "cash":
                score -= qty
            elif key == "gold":
                # Gold spent has opportunity cost near spot + effective fee to reacquire.
                score -= qty * (spot + max(0, fee // 2))
            elif key == "ore_any":
                score -= qty * ore_shadow
            elif key == "diamond":
                score -= qty * diamond_shadow
        return score

    def best_commerce_actions(self, pid: int, limit: int | None = None) -> list[tuple[int, CommerceContract]]:
        fulfillable = [c for c in self.s.commerce_pile if self.can_fulfill_contract(pid, c)]
        ranked: list[tuple[int, CommerceContract]] = []
        for c in fulfillable:
            ranked.append((self._shadow_value_contract(c), c))
        ranked.sort(key=lambda x: x[0], reverse=True)
        if limit is not None:
            return ranked[: max(0, limit)]
        return ranked

    def exchange_buy_fee(self, p: PlayerState) -> int:
        if self.s.round_effects.exchange_fees_waived:
            return 0
        return EXCHANGE_BUY_FEE

    def exchange_sell_fee(self, p: PlayerState) -> int:
        if self.s.round_effects.exchange_fees_waived:
            return 0
        return EXCHANGE_SELL_FEE

    def exchange_capacity(self, p: PlayerState) -> int:
        return 1 + self.s.round_effects.exchange_capacity_bonus

    def futures_capacity(self, p: PlayerState) -> int:
        return FUTURES_ACTION_LIMIT + self.s.round_effects.futures_capacity_bonus

    def mine_draw_count(self, p: PlayerState) -> int:
        return ORE_DRAW_BASE + self.s.round_effects.mine_bonus_ore

    def refine_capacity(self, p: PlayerState) -> int:
        return REFINE_BASE

    def commerce_capacity(self, p: PlayerState) -> int:
        return COMMERCE_BASE

    def private_bank_multiplier(self, p: PlayerState) -> int:
        # Borrow multiplier removed in current bank rules.
        return 1

    def sync_debt_from_collateral(self, p: PlayerState) -> None:
        p.secured_debt_tokens = p.yellow_debt_tokens() + p.red_debt_tokens()
        p.unsecured_debt_tokens = 0

    def action_category(self, kind: str) -> str:
        if kind in ("MINE", "REFINE"):
            return "PRODUCE"
        if kind in ("EXCHANGE_BUY", "EXCHANGE_SELL", "COMMERCE"):
            return "TRADE"
        if kind in ("FUTURES", "BANK"):
            return "FINANCE"
        return "OTHER"

    def category_bonus_actions(self, p: PlayerState, category: str) -> int:
        if category == "PRODUCE":
            return self.upgrade_count(p, UPGRADE_INDUSTRIALIST)
        if category == "TRADE":
            return self.upgrade_count(p, UPGRADE_MERCHANT)
        if category == "FINANCE":
            return self.upgrade_count(p, UPGRADE_FINANCIER)
        return 0

    def collateral_capacity_tokens(self, p: PlayerState) -> int:
        return p.yellow_debt_tokens() + p.red_debt_tokens()

    def normalize_secured_capacity(self, p: PlayerState, reason: str) -> None:
        # Debt is represented by collateral directly in this ruleset.
        self.sync_debt_from_collateral(p)

    def eliminate_player(self, pid: int, reason: str, cause_key: str) -> None:
        p = self.s.players[pid]
        if p.eliminated:
            return
        p.eliminated = True
        p.elimination_reason = reason
        self.add_bot_debug(pid, "eliminations", 1)
        self.bump_counter("eliminations_count", 1)
        if cause_key not in self.s.elimination_causes:
            self.s.elimination_causes[cause_key] = 0
        self.s.elimination_causes[cause_key] += 1
        self.s.log(f"    P{pid} ELIMINATED: {reason}")

    def forfeit_all_upgrades(self, pid: int, reason: str) -> int:
        p = self.s.players[pid]
        forfeited = 0
        for arch in UPGRADE_ARCHETYPE_KEYS:
            qty = self.upgrade_count(p, arch)
            if qty <= 0:
                continue
            self.add_upgrade_supply(arch, qty)
            self.set_upgrade_count(p, arch, 0)
            forfeited += qty
        if forfeited > 0:
            self.normalize_secured_capacity(p, f"upgrade forfeit ({reason})")
            p.debt_forgiven_by_forfeit += 1
            self.bump_counter("debt_forgiven_by_forfeit_count", 1)
            self.s.log(f"    P{pid} forfeits all upgrades ({forfeited}) and debt obligation remainder is forgiven")
        return forfeited

    def take_emergency_loan(self, pid: int, reason: str) -> int:
        p = self.s.players[pid]
        if p.total_debt_tokens() >= EMERGENCY_LOAN_CAP_TOKENS:
            return 0
        if self.cash_bank_remaining() <= 0:
            return 0

        # Emergency loan uses yellow debt mechanics: post 1 gold collateral.
        if p.gold_hand <= 0:
            return 0
        p.gold_hand -= 1
        p.collateral_gold += 1

        granted = self.credit_cash(pid, EMERGENCY_LOAN_AMOUNT, f"EMERGENCY LOAN for {reason}")
        if granted <= 0:
            p.collateral_gold -= 1
            p.gold_hand += 1
            return 0
        self.sync_debt_from_collateral(p)
        self.s.log(
            f"    P{pid} emergency loan: +${granted}, +1 YELLOW debt"
        )
        return granted

    def apply_no_legal_main_penalty(self, pid: int, source: str) -> None:
        p = self.s.players[pid]
        penalty = NO_LEGAL_MAIN_ACTION_UNSECURED_DEBT_PENALTY
        if penalty <= 0:
            return
        if p.gold_hand < penalty:
            self.eliminate_player(
                pid,
                f"{source}: cannot secure no-legal-action debt penalty",
                "other",
            )
            return
        p.gold_hand -= penalty
        p.collateral_gold += penalty
        self.sync_debt_from_collateral(p)
        self.s.log(f"    P{pid} {source} -> +{penalty} YELLOW debt")

    def resolve_cash_obligation(self, pid: int, amount_due: int, reason: str, elimination_cause: str) -> bool:
        if amount_due <= 0:
            return True
        p = self.s.players[pid]
        if p.eliminated:
            return False

        remaining = amount_due
        paid_now = min(p.cash, remaining)
        p.cash -= paid_now
        remaining -= paid_now

        while remaining > 0:
            granted = self.take_emergency_loan(pid, reason)
            if granted <= 0:
                break
            chunk = min(p.cash, remaining)
            p.cash -= chunk
            remaining -= chunk

        if remaining <= 0:
            return True

        if p.total_upgrade_count() > 0:
            self.forfeit_all_upgrades(pid, reason)
            return True

        self.eliminate_player(pid, f"{reason} unpaid ${remaining}", elimination_cause)
        return False

    # ---------- invariants ----------

    def validate_player(self, p: PlayerState, where: str) -> None:
        self.sync_debt_from_collateral(p)
        ints = [
            p.cash,
            p.gold_hand,
            p.secured_debt_tokens,
            p.unsecured_debt_tokens,
            p.collateral_gold,
            p.collateral_cash,
            p.vault_gold,
            p.futures_long,
            p.futures_short,
            p.free_upgrade_tokens,
            p.free_futures_long_tokens,
            p.commerce_fulfilled_total,
            p.upgrades_bought_total,
            p.illegal_blocked_total,
        ]
        if any(v < 0 for v in ints):
            raise RuntimeError(f"Negative player state at {where}, P{p.pid}")
        if p.collateral_cash % DEBT_PRINCIPAL != 0:
            raise RuntimeError(f"Collateral cash misaligned to token size at {where}, P{p.pid}")
        if p.unsecured_debt_tokens != 0:
            raise RuntimeError(f"Unsecured debt is disabled in this ruleset at {where}, P{p.pid}")
        if p.secured_debt_tokens != self.collateral_capacity_tokens(p):
            raise RuntimeError(f"Debt/collateral mismatch at {where}, P{p.pid}")

    def validate_state(self, where: str) -> None:
        if not (0 <= self.s.spot_idx < len(TRACK_LEVELS)):
            raise RuntimeError(f"Spot out of range at {where}")

        if len(self.s.event_deck) != EVENT_DECK_TOTAL:
            raise RuntimeError(f"Event deck size mismatch at {where}: {len(self.s.event_deck)} != {EVENT_DECK_TOTAL}")
        if not (0 <= self.s.round_index <= ROUND_TOTAL):
            raise RuntimeError(f"Round index out of bounds at {where}")
        if not (0 <= self.s.event_draw_index <= len(self.s.event_deck)):
            raise RuntimeError(f"Event draw index out of bounds at {where}")

        for arch in UPGRADE_ARCHETYPE_KEYS:
            remaining = self.upgrade_supply_remaining(arch)
            if remaining < 0:
                raise RuntimeError(f"Negative upgrade supply {arch} at {where}")
            owned = sum(self.upgrade_count(p, arch) for p in self.s.players)
            if owned + remaining != UPGRADE_SUPPLY_PER_TYPE:
                raise RuntimeError(f"Upgrade accounting mismatch for {arch} at {where}")

        for p in self.s.players:
            self.validate_player(p, where)

        player_gold = self.player_physical_gold_total()
        if player_gold + self.s.gold_supply_remaining != GOLD_SUPPLY_TOTAL:
            raise RuntimeError(
                f"Gold invariant failed at {where}: players={player_gold}, supply={self.s.gold_supply_remaining}, total={GOLD_SUPPLY_TOTAL}"
            )
        if self.s.gold_supply_remaining < 0:
            raise RuntimeError(f"Negative gold supply at {where}")

        open_futures = sum(p.futures_long + p.futures_short for p in self.s.players)
        if open_futures + self.s.futures_cards_remaining != FUTURES_CARDS_TOTAL:
            raise RuntimeError(
                f"Futures card invariant failed at {where}: open={open_futures}, supply={self.s.futures_cards_remaining}, total={FUTURES_CARDS_TOTAL}"
            )
        if self.s.futures_cards_remaining < 0:
            raise RuntimeError(f"Negative futures cards supply at {where}")

        if self.total_player_cash() > TOTAL_CASH_SUPPLY:
            raise RuntimeError(
                f"Cash supply invariant failed at {where}: player_cash={self.total_player_cash()}, total={TOTAL_CASH_SUPPLY}"
            )

        self.update_component_tracking()

    # ---------- deck operations ----------

    def draw_ore_cards(self, pid: int, n: int) -> int:
        p = self.s.players[pid]
        drawn = 0
        for _ in range(n):
            if not self.s.ore_deck:
                break
            p.ore_hand.append(self.s.ore_deck.pop())
            drawn += 1
        return drawn

    def add_commerce_to_pile(self, n: int, source: str) -> int:
        moved = 0
        for _ in range(n):
            if not self.s.commerce_deck:
                break
            # New cards enter on top of the pile.
            self.s.commerce_pile.insert(0, self.s.commerce_deck.pop())
            moved += 1
        self.s.log(
            f"  {source}: +{moved} commerce contracts (pile={len(self.s.commerce_pile)}, deck={len(self.s.commerce_deck)})"
        )
        return moved

    def reshuffle_ore_discard_into_deck(self) -> None:
        if not self.s.ore_discard:
            self.s.log("  Ore refresh: ore discard empty")
            return
        self.s.ore_deck.extend(self.s.ore_discard)
        self.s.ore_discard.clear()
        self.rng.shuffle(self.s.ore_deck)
        self.s.log("  Ore refresh: ore discard reshuffled into ore deck")

    # ---------- resource checks for commerce ----------

    def _count_diamonds(self, p: PlayerState) -> int:
        return sum(1 for c in p.ore_hand if c == "Diamond")

    def _count_ore_any(self, p: PlayerState) -> int:
        # Any ore card except Diamond counts as ore_any here.
        return sum(1 for c in p.ore_hand if c != "Diamond")

    def _can_pay_input(self, p: PlayerState, key: str, qty: int) -> bool:
        if qty < 0:
            return False
        if key == "cash":
            return p.cash >= qty
        if key == "gold":
            return p.gold_hand >= qty
        if key == "diamond":
            return self._count_diamonds(p) >= qty
        if key == "ore_any":
            return self._count_ore_any(p) >= qty
        return False

    def _can_apply_output(self, key: str, qty: int) -> bool:
        if qty < 0:
            return False
        if key == "draw_ore":
            return len(self.s.ore_deck) >= qty
        return True

    def can_fulfill_contract(self, pid: int, contract: CommerceContract) -> bool:
        p = self.s.players[pid]
        for key, qty in contract.inputs:
            if not self._can_pay_input(p, key, qty):
                return False
        for key, qty in contract.outputs:
            if not self._can_apply_output(key, qty):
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
            self.add_gold_supply(qty)
            return
        if key == "diamond":
            need = qty
            new_hand: list[str] = []
            for card in p.ore_hand:
                if card == "Diamond" and need > 0:
                    self.s.ore_discard.append(card)
                    need -= 1
                else:
                    new_hand.append(card)
            if need != 0:
                raise IllegalActionError("insufficient diamond for commerce")
            p.ore_hand = new_hand
            return
        if key == "ore_any":
            need = qty
            new_hand = []
            for card in p.ore_hand:
                if card != "Diamond" and need > 0:
                    self.s.ore_discard.append(card)
                    need -= 1
                else:
                    new_hand.append(card)
            if need != 0:
                raise IllegalActionError("insufficient ore_any for commerce")
            p.ore_hand = new_hand
            return
        raise IllegalActionError(f"unknown commerce input key {key}")

    def _apply_output(self, pid: int, key: str, qty: int) -> None:
        self._apply_output_with_phase(pid, key, qty, phase="")

    def _apply_output_with_phase(self, pid: int, key: str, qty: int, phase: str) -> None:
        p = self.s.players[pid]
        if key == "cash":
            mult = PHASE_CASH_PAYOUT_MULT.get(phase, 1.0) if phase else 1.0
            scaled = int(round(qty * mult))
            self.credit_cash(pid, scaled, "COMMERCE payout")
            return
        if key == "gold":
            delivered = self.consume_gold_supply(qty)
            if delivered > 0:
                p.gold_hand += delivered
            missing = qty - delivered
            if missing > 0:
                self.bump_counter("times_cash_settlement_commerce_gold_output", 1)
                cash_settle = self.spot_price() * missing
                got = self.credit_cash(pid, cash_settle, "COMMERCE gold cash settlement")
                self.s.log(
                    f"    P{pid} COMMERCE gold cash-settled x{missing}: +${got} (requested=${cash_settle})"
                )
            return
        if key == "draw_ore":
            drawn = self.draw_ore_cards(pid, qty)
            if drawn != qty:
                raise IllegalActionError("commerce output draw_ore could not fully draw")
            return
        if key == "upgrade_token":
            p.free_upgrade_tokens += qty
            return
        raise IllegalActionError(f"unknown commerce output key {key}")

    def fulfill_contract(self, pid: int, contract: CommerceContract) -> None:
        if not self.can_fulfill_contract(pid, contract):
            raise IllegalActionError(f"P{pid} cannot fulfill contract {contract.name}")

        p = self.s.players[pid]
        for key, qty in contract.inputs:
            self._consume_input(p, key, qty)
        for key, qty in contract.outputs:
            self._apply_output_with_phase(pid, key, qty, contract.phase)

        # Remove from pile to discard.
        for i, c in enumerate(self.s.commerce_pile):
            if c.cid == contract.cid:
                self.s.commerce_discard.append(self.s.commerce_pile.pop(i))
                break
        else:
            raise RuntimeError("contract missing from pile during fulfill")

        p.commerce_fulfilled_total += 1
        self.add_bot_debug(pid, "commerce_fulfilled", 1)
        self.s.log(f"    P{pid} COMMERCE fulfilled: {contract.name}")

    # ---------- event handling ----------

    def resolve_event(self, event: CommerceContract | str, phase_for_effect: str | None = None) -> str:
        s = self.s
        phase = phase_for_effect or s.phase()

        if isinstance(event, CommerceContract):
            # Revealed commerce-event card is placed on top of commerce pile.
            s.commerce_pile.insert(0, event)
            s.log(f"  COMMERCE-EVENT: {event.name}")
            s.log(f"    Contract added to TOP of pile (phase={event.phase}) | pile={len(s.commerce_pile)}")
            self.validate_state(f"after event {event.name}")
            return event.name

        event_name = str(event).strip()
        event_key = event_name.upper()
        s.log(f"  SPECIAL EVENT: {event_name}")

        if "MARGIN CALL" in event_key:
            self.resolve_margin_call()
        elif "INTEREST & YIELD DUE" in event_key:
            if phase == "BEAR":
                self.resolve_interest_and_yield_due(
                    interest_per_token=BEAR_IY_INTEREST_PER_TOKEN,
                    yield_per_vault=BEAR_IY_YIELD_PER_VAULT,
                )
            else:
                self.resolve_interest_and_yield_due(
                    interest_per_token=LATE_IY_INTEREST_PER_TOKEN,
                    yield_per_vault=LATE_IY_YIELD_PER_VAULT,
                )
        elif "SETTLEMENT DAY" in event_key:
            self.resolve_settlement_day()
        elif "STORAGE COSTS" in event_key:
            self.resolve_storage_costs()

        self.validate_state(f"after event {event_name}")
        return event_name

    def resolve_round_events(self) -> None:
        s = self.s
        if s.round_index >= ROUND_TOTAL:
            return
        phase = s.phase()
        draws = EVENT_DRAWS_PER_PHASE[phase]
        s.round_effects = RoundEffects()
        s.current_event = ""

        # First Bear round trigger: replenish ore deck from discard.
        if phase == "BEAR" and not s.bear_market_ore_refresh_done:
            self.reshuffle_ore_discard_into_deck()
            s.bear_market_ore_refresh_done = True

        s.log(f"Round {s.round_index + 1:02d} [{phase}] draw {draws} Commerce-Event card(s)")
        resolved_labels: list[str] = []
        for _ in range(draws):
            if s.event_draw_index >= len(s.event_deck):
                s.log("  Event deck exhausted early; no card drawn")
                break
            ev = s.event_deck[s.event_draw_index]
            s.event_draw_index += 1
            resolved_labels.append(self.resolve_event(ev, phase_for_effect=phase))

        s.current_event = " | ".join(resolved_labels) if resolved_labels else "(no card drawn)"
        self.validate_state(f"after round event draws R{s.round_index + 1}")

    def maybe_roll_market_die_round(self) -> None:
        if VOL_MODE == "off":
            return
        if self.s.phase() != "LATE":
            return
        if VOL_MODE == "per_round":
            step = self.rng.choice(MARKET_DIE_STEPS)
            self.s.log(f"  Late Bull market die (per_round): {step:+d}")
            self.move_spot(step)
        elif VOL_MODE not in ("per_turn", "off"):
            raise RuntimeError("Invalid VOL_MODE")

    def maybe_roll_market_die_turn(self, pid: int) -> None:
        if VOL_MODE == "off":
            return
        if self.s.phase() == "LATE" and VOL_MODE == "per_turn":
            step = self.rng.choice(MARKET_DIE_STEPS)
            self.s.log(f"  Late Bull market die (per_turn) before P{pid}: {step:+d}")
            self.move_spot(step)

    def resolve_end_of_round_payouts(self) -> None:
        if FUTURES_AUTO_SETTLE_EACH_ROUND:
            self.resolve_settlement_day()

        per_bar = self.s.round_effects.end_round_gold_cash_per_bar
        if per_bar <= 0:
            return
        for p in self.s.players:
            if p.eliminated:
                continue
            bars = p.payout_gold_count()
            payout = per_bar * bars
            got = self.credit_cash(p.pid, payout, "END-ROUND BAR PAYOUT")
            self.s.log(f"  End-round payout P{p.pid}: {bars} bars * ${per_bar} = ${got}")
        self.validate_state("after end-of-round payouts")

    # ---------- Bank event ----------

    def resolve_storage_costs(self) -> None:
        for p in self.s.players:
            if p.eliminated:
                continue
            held_in_hand = p.gold_hand
            due = STORAGE_COST_PER_GOLD * held_in_hand
            self.resolve_cash_obligation(p.pid, due, "STORAGE COSTS", "other")
            self.s.log(f"  P{p.pid} Storage Costs: hand_gold={held_in_hand} due=${due} cash={p.cash}")
        self.validate_state("after STORAGE COSTS")

    def resolve_margin_call(self) -> None:
        for p in self.s.players:
            if p.eliminated:
                continue
            futures_held = p.futures_long + p.futures_short
            due = MARGIN_CALL_PER_FUTURE * futures_held
            self.resolve_cash_obligation(p.pid, due, "MARGIN CALL", "other")
            self.s.log(f"  P{p.pid} Margin Call: futures={futures_held} due=${due} cash={p.cash}")
        self.validate_state("after MARGIN CALL")

    def resolve_interest_and_yield_due(
        self,
        interest_per_token: int = BANK_INTEREST_PER_TOKEN,
        yield_per_vault: int = BANK_YIELD_PER_VAULT,
    ) -> None:
        for p in self.s.players:
            if p.eliminated:
                continue
            y = 0
            i = interest_per_token * p.total_debt_tokens()
            got_yield = self.credit_cash(p.pid, y, "INTEREST & YIELD DUE yield")
            start_cash = p.cash
            covered = self.resolve_cash_obligation(
                p.pid, i, "INTEREST & YIELD DUE interest", "interest_unpaid_after_emergency_forfeit"
            )
            unpaid = 0 if covered else max(0, i - start_cash)

            self.s.log(
                f"  P{p.pid} Interest/Yield: +{got_yield} yield, -{i} interest, unpaid={unpaid}, "
                f"debt={p.total_debt_tokens()}, cash={p.cash}"
            )

        self.validate_state("after INTEREST & YIELD DUE")

    # ---------- Futures settlement ----------

    def _deliver_gold_any_liquid(self, p: PlayerState, qty: int) -> int:
        # Delivery priority: hand only (collateral is not deliverable directly).
        delivered = 0
        use_hand = min(qty, p.gold_hand)
        p.gold_hand -= use_hand
        delivered += use_hand
        return delivered

    def resolve_settlement_day(self) -> None:
        spot = self.spot_price()
        self.s.log(f"  Settlement Day resolves futures for all players at spot={spot}")
        for p in self.s.players:
            card_return_qty = p.futures_long + p.futures_short

            if p.eliminated:
                if card_return_qty > 0:
                    self.s.log(
                        f"    P{p.pid}: eliminated, clearing futures L={p.futures_long} S={p.futures_short}"
                    )
                else:
                    self.s.log(f"    P{p.pid}: eliminated, no futures")
                p.futures_long = 0
                p.futures_short = 0
                self.add_futures_cards_supply(card_return_qty)
                continue

            long_due = p.futures_long
            if long_due > 0:
                payout = spot * long_due
                got = self.credit_cash(p.pid, payout, "FUTURES LONG SETTLEMENT")
                self.s.log(f"    P{p.pid}: LONG settle x{long_due}: +${got}")
            else:
                self.s.log(f"    P{p.pid}: no LONG futures")
            p.futures_long = 0

            short_due = p.futures_short
            if short_due > 0:
                cash_due = short_due * spot
                covered = self.resolve_cash_obligation(
                    p.pid, cash_due, "SHORT settlement", "short_settlement_unpaid_after_emergency_forfeit"
                )
                unpaid = 0 if covered else cash_due
                self.s.log(
                    f"    P{p.pid}: SHORT settle x{short_due}: -${cash_due}, unpaid={unpaid}, eliminated={p.eliminated}"
                )
            else:
                self.s.log(f"    P{p.pid}: no SHORT futures")
            p.futures_short = 0

            self.add_futures_cards_supply(card_return_qty)

        self.validate_state("after SETTLEMENT DAY")

    # ---------- legal action generation ----------

    def refinable_cards(self, p: PlayerState) -> list[tuple[int, int, str]]:
        out = []
        for idx, card in enumerate(p.ore_hand):
            info = ORE_CARD_DEFS[card]
            if info["refinable"]:
                cost = 0 if self.s.round_effects.refine_cost_waived else int(info["refine_cost"])
                out.append((cost, idx, card))
        out.sort(key=lambda x: (x[0], x[1]))
        return out

    def legal_main_actions(self, pid: int) -> list[Action]:
        p = self.s.players[pid]
        actions: list[Action] = []
        if p.eliminated:
            return actions

        # MINE
        if not self.s.round_effects.mine_closed and self.s.ore_deck:
            mine_draw = min(self.mine_draw_count(p), len(self.s.ore_deck))
            mine_cost = MINE_COST_PER_ORE * mine_draw
            if p.cash >= mine_cost:
                actions.append(Action("MINE", 1))

        # REFINE
        r_cards = self.refinable_cards(p)
        cap = self.refine_capacity(p)
        if (not self.s.round_effects.refine_closed) and r_cards and cap > 0:
            total = 0
            maxq = 0
            for i, (c, _idx, _name) in enumerate(r_cards[:cap], start=1):
                total += c
                if total <= p.cash:
                    maxq = i
                else:
                    break
            for q in range(1, maxq + 1):
                actions.append(Action("REFINE", q))

        # EXCHANGE
        if not self.s.round_effects.exchange_closed:
            xcap = self.exchange_capacity(p)
            fee = self.exchange_buy_fee(p)
            unit_buy = self.spot_price() + fee
            max_buy = min(xcap, p.cash // unit_buy) if unit_buy > 0 else xcap
            for q in range(1, max_buy + 1):
                actions.append(Action("EXCHANGE_BUY", q))

            max_sell = min(xcap, p.gold_hand)
            for q in range(1, max_sell + 1):
                actions.append(Action("EXCHANGE_SELL", q))

        # COMMERCE (top-of-pile only)
        if (
            self.commerce_capacity(p) > 0
            and self.s.commerce_pile
            and self.can_fulfill_contract(pid, self.s.commerce_pile[0])
        ):
            actions.append(Action("COMMERCE", 1))

        # BANK
        can_borrow = p.gold_hand > 0 and self.cash_bank_remaining() >= BORROW_CASH_PER_TOKEN
        can_borrow_gold = p.cash >= DEBT_PRINCIPAL and self.s.gold_supply_remaining > 0
        if (not self.s.round_effects.bank_closed) and (can_borrow or can_borrow_gold):
            actions.append(Action("BANK", 1))

        # FUTURES open/close, limit per action
        lim = self.futures_capacity(p)
        spot = self.spot_price()
        if self.s.round_effects.futures_blocked:
            lim = 0

        card_supply = self.s.futures_cards_remaining
        max_open_long = min(lim, card_supply, (p.cash // spot) if spot > 0 else lim)
        for q in range(1, max_open_long + 1):
            actions.append(Action("FUTURES", q, "OPEN_LONG"))

        max_open_short = min(lim, card_supply)
        for q in range(1, max_open_short + 1):
            actions.append(Action("FUTURES", q, "OPEN_SHORT"))

        max_close_long = min(lim, p.futures_long)
        for q in range(1, max_close_long + 1):
            actions.append(Action("FUTURES", q, "CLOSE_LONG"))

        max_close_short = min(lim, p.futures_short, (p.cash // spot) if spot > 0 else p.futures_short)
        for q in range(1, max_close_short + 1):
            actions.append(Action("FUTURES", q, "CLOSE_SHORT"))

        if ALLOW_PASS_MAIN:
            actions.append(Action("PASS", 1))

        return actions

    # ---------- secondary operations ----------

    def sell_ore_cards(self, pid: int, card_names: list[str]) -> int:
        p = self.s.players[pid]
        sold = 0
        for card in card_names:
            if card == "Diamond":
                raise IllegalActionError("Diamond cannot be sold as ore cash")
            try:
                idx = p.ore_hand.index(card)
            except ValueError as exc:
                raise IllegalActionError(f"Cannot sell missing ore card: {card}") from exc
            p.ore_hand.pop(idx)
            self.s.ore_discard.append(card)
            self.credit_cash(pid, ORE_SALE_PRICE, "ORE SELL")
            sold += 1
        if sold > 0:
            self.s.log(f"    P{pid} sold {sold} ore card(s) for ${sold * ORE_SALE_PRICE}")
        return sold

    def repay_debt_secondary(self, pid: int, tokens: int, mode: str = "cash") -> int:
        p = self.s.players[pid]
        if tokens <= 0:
            raise IllegalActionError("Repay tokens must be positive")
        mode_n = mode.lower().strip()

        # Yellow debt repayment: pay cash, receive gold collateral.
        if mode_n in ("cash", "yellow"):
            yellow = p.yellow_debt_tokens()
            if tokens > yellow:
                raise IllegalActionError("Repay exceeds yellow debt tokens")
            total_cost = tokens * DEBT_PRINCIPAL
            if p.cash < total_cost:
                raise IllegalActionError("Cannot afford yellow debt repayment")
            self.debit_cash(pid, total_cost)
            p.collateral_gold -= tokens
            p.gold_hand += tokens
            self.sync_debt_from_collateral(p)
            self.s.log(
                f"    P{pid} secondary REPAY(YELLOW) x{tokens}: -${total_cost}, hand_gold +{tokens}"
            )
            return tokens

        # Red debt repayment: pay gold, receive cash collateral.
        if mode_n in ("gold", "red"):
            red = p.red_debt_tokens()
            if tokens > red:
                raise IllegalActionError("Repay exceeds red debt tokens")
            if p.gold_hand < tokens:
                raise IllegalActionError("Not enough gold for red debt repayment")
            release_cash = tokens * DEBT_PRINCIPAL
            p.gold_hand -= tokens
            self.add_gold_supply(tokens)
            p.collateral_cash -= release_cash
            p.cash += release_cash
            self.sync_debt_from_collateral(p)
            self.s.log(
                f"    P{pid} secondary REPAY(RED) x{tokens}: -{tokens} gold, +${release_cash} cash"
            )
            return tokens

        raise IllegalActionError("Repay mode must be yellow/cash or red/gold")

    def emergency_borrow_secondary(self, pid: int, tokens: int, mode: str = "yellow") -> int:
        p = self.s.players[pid]
        if tokens <= 0:
            raise IllegalActionError("Emergency borrow tokens must be positive")

        mode_n = mode.lower().strip()

        # Yellow token emergency borrow:
        # post 1 gold collateral, receive $200, repay later at $300.
        if mode_n in ("yellow", "cash"):
            if p.gold_hand < tokens:
                raise IllegalActionError("Not enough hand gold for yellow emergency borrow")
            payout = tokens * EMERGENCY_BORROW_YELLOW_CASH
            if self.cash_bank_remaining() < payout:
                raise IllegalActionError("Bank cash exhausted for emergency borrow")

            p.gold_hand -= tokens
            p.collateral_gold += tokens
            self.sync_debt_from_collateral(p)
            got = self.credit_cash(pid, payout, "EMERGENCY BORROW YELLOW (secondary)")
            self.add_bot_debug(pid, "bank_borrow", tokens)
            self.s.log(
                f"    P{pid} secondary EMERGENCY BORROW(YELLOW) x{tokens}: "
                f"collateral_gold +{tokens}, debt +{tokens}, +${got}"
            )
            return tokens

        # Red token emergency borrow:
        # pay $400, post $300 cash collateral, receive 1 gold per token.
        # Repayment remains red repay: pay 1 gold to release $300.
        if mode_n in ("red", "gold"):
            total_cost = tokens * EMERGENCY_BORROW_RED_CASH_COST
            collateral_cash_add = tokens * DEBT_PRINCIPAL
            if p.cash < total_cost:
                raise IllegalActionError("Not enough cash for red emergency borrow")
            if self.s.gold_supply_remaining < tokens:
                raise IllegalActionError("No gold supply available for red emergency borrow")

            self.debit_cash(pid, total_cost)
            p.collateral_cash += collateral_cash_add
            self.sync_debt_from_collateral(p)
            delivered = self.consume_gold_supply(tokens)
            if delivered != tokens:
                raise IllegalActionError("Could not deliver full gold for red emergency borrow")
            p.gold_hand += delivered
            self.add_bot_debug(pid, "bank_borrow", tokens)
            self.s.log(
                f"    P{pid} secondary EMERGENCY BORROW(RED) x{tokens}: "
                f"-${total_cost}, collateral_cash +${collateral_cash_add}, +{delivered} gold"
            )
            return tokens

        raise IllegalActionError("Emergency borrow mode must be yellow or red")

    def execute_refine_selected(self, pid: int, ore_indices: list[int]) -> None:
        p = self.s.players[pid]
        if p.eliminated:
            raise IllegalActionError("Eliminated players cannot act")
        if self.s.round_effects.refine_closed:
            raise IllegalActionError("Smelting is unavailable this round")
        if not ore_indices:
            raise IllegalActionError("No ore selected for refine")

        q = len(ore_indices)
        legal = self.legal_main_actions(pid)
        if Action("REFINE", q) not in legal:
            raise IllegalActionError(f"Illegal refine quantity: {q}")
        if q > self.refine_capacity(p):
            raise IllegalActionError("Refine selection exceeds capacity")

        uniq = set(ore_indices)
        if len(uniq) != q:
            raise IllegalActionError("Duplicate ore selected for refine")

        total_cost = 0
        selected_cards: list[str] = []
        for idx in ore_indices:
            if idx < 0 or idx >= len(p.ore_hand):
                raise IllegalActionError("Selected ore index out of range")
            card = p.ore_hand[idx]
            info = ORE_CARD_DEFS[card]
            if not info["refinable"]:
                raise IllegalActionError(f"Selected ore is not refinable: {card}")
            cost = 0 if self.s.round_effects.refine_cost_waived else int(info["refine_cost"])
            total_cost += cost
            selected_cards.append(card)

        if p.cash < total_cost:
            raise IllegalActionError("Selected ore refine cost exceeds available cash")

        self.debit_cash(pid, total_cost)
        for idx in sorted(uniq, reverse=True):
            card = p.ore_hand.pop(idx)
            self.s.ore_discard.append(card)

        delivered = self.consume_gold_supply(q)
        if delivered > 0:
            p.gold_hand += delivered
        missing = q - delivered
        cash_settle = 0
        if missing > 0:
            self.bump_counter("times_cash_settlement_smelt", 1)
            cash_settle = self.credit_cash(pid, self.spot_price() * missing, "SMELT cash settlement")

        self.s.log(
            f"    P{pid} MAIN SMELT x{q}: selected={selected_cards}, cost=${total_cost}, "
            f"delivered_gold={delivered}, cash_settled={missing} (+${cash_settle})"
        )

        if REFINE_PRICE_IMPACT == "none":
            pass
        elif REFINE_PRICE_IMPACT == "per_gold":
            self.move_spot(-q)
        elif REFINE_PRICE_IMPACT == "per_action":
            self.move_spot(-1)
        else:
            raise RuntimeError("Invalid REFINE_PRICE_IMPACT")

        self.add_bot_debug(pid, "smelts", q)
        self.validate_player(p, f"after selected refine P{pid}")

    def buy_upgrade(self, pid: int, upgrade: str, free: bool = False) -> None:
        p = self.s.players[pid]
        self.sync_debt_from_collateral(p)
        arch = canonical_upgrade(upgrade)
        if arch in p.bought_upgrade_types_turn:
            raise IllegalActionError(f"Already bought {arch} this turn")
        if self.upgrade_supply_remaining(arch) <= 0:
            raise IllegalActionError(f"No supply for {arch}")

        pre_total_debt = p.total_debt_tokens()
        if arch == UPGRADE_FINANCIER and pre_total_debt > 0:
            # Financier pickup rule: add +1 debt token per current debt token, all secured.
            new_mult = max(1, self.private_bank_multiplier(p) + 1)
            base_collateral = p.collateral_gold + (p.collateral_cash // DEBT_PRINCIPAL)
            required_tokens = p.secured_debt_tokens + pre_total_debt
            token_deficit = max(0, required_tokens - (base_collateral * new_mult))
            needed_collateral = math.ceil(token_deficit / new_mult)
            if needed_collateral > p.gold_hand:
                raise IllegalActionError(
                    "Cannot buy FINANCIER: insufficient gold to collateralize bonus secured debt"
                )

        cost = UPGRADE_COSTS[upgrade]
        if free:
            if p.free_upgrade_tokens <= 0:
                raise IllegalActionError("No free upgrade token available")
            p.free_upgrade_tokens -= 1
        else:
            self.debit_cash(pid, cost)

        self.add_upgrade_count(p, arch, 1)
        for alias in UPGRADE_ARCHETYPE_ALIAS_KEYS[arch]:
            p.bought_upgrade_types_turn.add(alias)
        p.upgrades_bought_total += 1
        self.add_upgrade_supply(arch, -1)

        mode = "FREE" if free else f"-${cost}"
        self.s.log(f"    P{pid} bought {arch} ({mode})")

        if arch == UPGRADE_FINANCIER and pre_total_debt > 0:
            mult = max(1, self.private_bank_multiplier(p))
            required_tokens = p.secured_debt_tokens + pre_total_debt
            token_deficit = max(0, required_tokens - self.collateral_capacity_tokens(p))
            needed_collateral = math.ceil(token_deficit / mult)
            if needed_collateral > 0:
                from_hand = min(needed_collateral, p.gold_hand)
                if from_hand > 0:
                    p.gold_hand -= from_hand
                    p.collateral_gold += from_hand
                    needed_collateral -= from_hand
            if needed_collateral > 0:
                raise IllegalActionError("Failed to collateralize FINANCIER bonus debt")
            self.sync_debt_from_collateral(p)
            bonus_cash = self.credit_cash(pid, pre_total_debt * DEBT_PRINCIPAL, "FINANCIER debt bonus")
            self.s.log(
                f"    P{pid} FINANCIER bonus: debt +{pre_total_debt}, cash +${bonus_cash}"
            )

    def sell_upgrade_for_infrastructure(self, pid: int, upgrade: str) -> None:
        p = self.s.players[pid]
        arch = canonical_upgrade(upgrade)
        if not self.s.round_effects.infrastructure_sale_enabled:
            raise IllegalActionError("Infrastructure sale not active")
        if p.infrastructure_sale_used_turn:
            raise IllegalActionError("Infrastructure sale already used this turn")
        if self.upgrade_count(p, arch) <= 0:
            raise IllegalActionError(f"Player does not own {arch}")

        self.add_upgrade_count(p, arch, -1)
        self.add_upgrade_supply(arch, 1)
        self.normalize_secured_capacity(p, "INFRASTRUCTURE WANTED sale")
        self.credit_cash(pid, 500, "INFRASTRUCTURE WANTED sale")
        p.infrastructure_sale_used_turn = True
        self.s.log(f"    P{pid} sold {arch} for $500 via INFRASTRUCTURE WANTED!")

    def claim_free_long_future(self, pid: int, qty: int = 1) -> int:
        if qty <= 0:
            return 0
        p = self.s.players[pid]
        if p.free_futures_long_tokens <= 0:
            raise IllegalActionError("No free long futures tokens")
        qty = min(qty, p.free_futures_long_tokens, self.s.futures_cards_remaining)
        if qty <= 0:
            raise IllegalActionError("No futures cards remaining for free long token")
        p.free_futures_long_tokens -= qty
        p.futures_long += qty
        self.consume_futures_cards_supply(qty)
        self.s.log(f"    P{pid} claimed {qty} free LONG future token(s)")
        return qty

    # ---------- main action executor ----------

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

    def execute_followup_actions(self, pid: int, category: str, count: int) -> None:
        if count <= 0:
            return
        bot = self.bots[pid]
        for step in range(count):
            legal_cat = [a for a in self.legal_main_actions(pid) if self.action_category(a.kind) == category]
            if not legal_cat:
                break
            chosen = bot.choose_followup_action(self, pid, category, legal_cat, step + 1)
            if chosen is None:
                break
            if chosen not in legal_cat:
                self.record_illegal_block(pid, f"bad {category} follow-up action choice")
                chosen = legal_cat[0]
            self._execute_main_action_single(pid, chosen)

    def _execute_main_action_single(self, pid: int, action: Action) -> None:
        p = self.s.players[pid]
        legal = self.legal_main_actions(pid)
        if action not in legal:
            raise IllegalActionError(f"Illegal main action: {action}")

        if action.kind == "MINE":
            if self.s.round_effects.mine_closed:
                raise IllegalActionError("Mine is closed")
            if not self.s.ore_deck:
                raise IllegalActionError("Ore deck empty")
            n = self.mine_draw_count(p)
            mine_draw = min(n, len(self.s.ore_deck))
            mine_cost = MINE_COST_PER_ORE * mine_draw
            self.debit_cash(pid, mine_cost)
            d = self.draw_ore_cards(pid, n)
            self.add_bot_debug(pid, "mines", 1)
            self.s.log(f"    P{pid} MAIN MINE: drew {d}/{n} ore, cost=${mine_cost}")

        elif action.kind == "REFINE":
            if self.s.round_effects.refine_closed:
                raise IllegalActionError("Smelting is unavailable this round")
            q = action.qty
            if q <= 0:
                raise IllegalActionError("Bad refine quantity")
            r_cards = self.refinable_cards(p)
            if len(r_cards) < q:
                raise IllegalActionError("Not enough refinable ore")
            chosen_indices = [idx for _c, idx, _name in r_cards[:q]]
            self.execute_refine_selected(pid, chosen_indices)

        elif action.kind == "EXCHANGE_BUY":
            if self.s.round_effects.exchange_closed:
                raise IllegalActionError("Exchange closed")
            q = action.qty
            cap = self.exchange_capacity(p)
            if q <= 0 or q > cap:
                raise IllegalActionError("Bad exchange buy quantity")

            trade_spot = self.spot_price()
            fee = self.exchange_buy_fee(p)
            unit = trade_spot + fee
            total = unit * q
            self.debit_cash(pid, total)

            delivered = self.consume_gold_supply(q)
            if delivered > 0:
                p.gold_hand += delivered
            missing = q - delivered
            cash_back = 0
            if missing > 0:
                # Supply is exhausted: buy cash-settles to spot value and player still pays fee.
                self.bump_counter("times_cash_settlement_exchange_buy", 1)
                cash_back = self.credit_cash(pid, self.spot_price() * missing, "EXCHANGE BUY cash settlement")

            self.s.log(
                f"    P{pid} MAIN EXCHANGE BUY x{q}: trade_spot={trade_spot}, fee={fee}, paid=${total}, "
                f"delivered_gold={delivered}, cash_settled={missing} (+${cash_back})"
            )

            impact = self.s.round_effects.buy_spot_impact
            if EXCHANGE_IMPACT_MODE == "per_bar":
                impact *= q
            self.move_spot(+impact)

            self.add_bot_debug(pid, "exchange_buys", q)

        elif action.kind == "EXCHANGE_SELL":
            if self.s.round_effects.exchange_closed:
                raise IllegalActionError("Exchange closed")
            q = action.qty
            cap = self.exchange_capacity(p)
            if q <= 0 or q > cap:
                raise IllegalActionError("Bad exchange sell quantity")
            if p.gold_hand < q:
                raise IllegalActionError("Not enough gold to sell")

            trade_spot = self.spot_price()
            fee = self.exchange_sell_fee(p)
            revenue = max(0, (trade_spot - fee) * q)
            p.gold_hand -= q
            self.add_gold_supply(q)
            got = self.credit_cash(pid, revenue, "EXCHANGE SELL")

            self.s.log(
                f"    P{pid} MAIN EXCHANGE SELL x{q}: trade_spot={trade_spot}, sell_fee={fee}, +${got}"
            )

            impact = self.s.round_effects.sell_spot_impact
            if EXCHANGE_IMPACT_MODE == "per_bar":
                impact *= q
            self.move_spot(-impact)

            self.add_bot_debug(pid, "exchange_sells", q)

        elif action.kind == "COMMERCE":
            self.execute_commerce_action(pid)

        elif action.kind == "BANK":
            self.execute_bank_action(pid)

        elif action.kind == "FUTURES":
            self.execute_futures_action(pid, action)

        elif action.kind == "PASS":
            if not ALLOW_PASS_MAIN:
                raise IllegalActionError("PASS not allowed")
            self.s.log(f"    P{pid} MAIN PASS")

        else:
            raise IllegalActionError(f"Unknown main action kind {action.kind}")

        self.validate_player(p, f"after main action {action}")

    def execute_futures_action(self, pid: int, action: Action) -> None:
        p = self.s.players[pid]
        q = action.qty
        if q <= 0 or q > self.futures_capacity(p):
            raise IllegalActionError("Bad futures quantity")

        spot = self.spot_price()
        mode = action.mode

        if mode == "OPEN_LONG":
            total = spot * q
            self.debit_cash(pid, total)
            if self.consume_futures_cards_supply(q) != q:
                raise IllegalActionError("No futures cards remaining")
            p.futures_long += q
            self.add_bot_debug(pid, "futures_long_open", q)
            self.s.log(f"    P{pid} MAIN FUTURES OPEN_LONG x{q}: paid ${total} at spot={spot}")
            return

        if mode == "OPEN_SHORT":
            total = spot * q
            if self.consume_futures_cards_supply(q) != q:
                raise IllegalActionError("No futures cards remaining")
            got = self.credit_cash(pid, total, "FUTURES OPEN_SHORT")
            p.futures_short += q
            self.add_bot_debug(pid, "futures_short_open", q)
            self.s.log(f"    P{pid} MAIN FUTURES OPEN_SHORT x{q}: received ${got} at spot={spot}")
            return

        if mode == "CLOSE_LONG":
            if p.futures_long < q:
                raise IllegalActionError("Not enough LONG futures to close")
            revenue = spot * q
            p.futures_long -= q
            self.add_futures_cards_supply(q)
            got = self.credit_cash(pid, revenue, "FUTURES CLOSE_LONG")
            self.add_bot_debug(pid, "futures_long_close", q)
            self.s.log(f"    P{pid} MAIN FUTURES CLOSE_LONG x{q}: received ${got} at spot={spot}")
            return

        if mode == "CLOSE_SHORT":
            if p.futures_short < q:
                raise IllegalActionError("Not enough SHORT futures to close")
            cost = spot * q
            self.debit_cash(pid, cost)
            p.futures_short -= q
            self.add_futures_cards_supply(q)
            self.add_bot_debug(pid, "futures_short_close", q)
            self.s.log(f"    P{pid} MAIN FUTURES CLOSE_SHORT x{q}: paid ${cost} at spot={spot}")
            return

        raise IllegalActionError(f"Unknown futures mode {mode}")

    def execute_commerce_action(self, pid: int) -> None:
        p = self.s.players[pid]
        cap = self.commerce_capacity(p)
        if cap <= 0:
            raise IllegalActionError("No commerce capacity")

        fulfilled = 0
        for _ in range(cap):
            if not self.s.commerce_pile:
                break

            # Strict top-of-pile rule: only the top card is eligible each step.
            top = self.s.commerce_pile[0]
            if not self.can_fulfill_contract(pid, top):
                break

            self.fulfill_contract(pid, top)
            fulfilled += 1

            if COMMERCE_MOVES_SPOT:
                self.move_spot(+1)

        if fulfilled <= 0:
            if not self.s.commerce_pile:
                raise IllegalActionError("COMMERCE chosen but pile is empty")
            raise IllegalActionError("COMMERCE chosen but top contract is not fulfillable")

        self.s.log(f"    P{pid} MAIN COMMERCE: fulfilled {fulfilled} contract(s)")

    def execute_bank_action(self, pid: int) -> None:
        p = self.s.players[pid]
        if self.s.round_effects.bank_closed:
            raise IllegalActionError("Bank is closed")
        plan = self.bots[pid].choose_bank_plan(self, pid)
        if plan is None:
            raise IllegalActionError("BANK chosen with no plan")

        borrow = int(plan.get("borrow_tokens", 0))
        borrow_gold = int(plan.get("borrow_gold_tokens", 0))
        # Legacy keys are ignored in the no-vault ruleset.
        _withdraw_ignored = int(plan.get("withdraw_vault", 0))
        _deposit_ignored = int(plan.get("deposit_vault", 0))
        _repay_ignored = int(plan.get("repay_tokens", 0))

        if min(borrow, borrow_gold) < 0:
            raise IllegalActionError("Negative bank plan quantity")
        if borrow > 0 and borrow_gold > 0:
            raise IllegalActionError("Cannot take Yellow and Red debt in the same BANK action")
        if borrow == 0 and borrow_gold == 0:
            # Backwards-compatible fallback for legacy bot bank plans.
            if p.gold_hand > 0 and self.cash_bank_remaining() >= BORROW_CASH_PER_TOKEN:
                borrow = 1
            elif p.cash >= DEBT_PRINCIPAL and self.s.gold_supply_remaining > 0:
                borrow_gold = 1

        changed = False

        # Yellow debt: post gold collateral, receive cash.
        if borrow > 0:
            if p.gold_hand < borrow:
                raise IllegalActionError("Not enough hand gold for collateral borrow")
            max_tokens_by_bank_cash = self.cash_bank_remaining() // BORROW_CASH_PER_TOKEN
            if borrow > max_tokens_by_bank_cash:
                raise IllegalActionError("Bank cash exhausted for borrow")

            p.gold_hand -= borrow
            p.collateral_gold += borrow
            self.sync_debt_from_collateral(p)
            got = self.credit_cash(pid, borrow * BORROW_CASH_PER_TOKEN, "BANK BORROW CASH")
            changed = True
            self.add_bot_debug(pid, "bank_borrow", borrow)
            self.s.log(
                f"    P{pid} BANK YELLOW debt x{borrow}: collateral_gold +{borrow}, +${got}"
            )

        # Red debt: post cash collateral, receive gold.
        if borrow_gold > 0:
            cash_needed = borrow_gold * DEBT_PRINCIPAL
            if p.cash < cash_needed:
                raise IllegalActionError("Not enough cash for gold collateral borrow")
            if self.s.gold_supply_remaining < borrow_gold:
                raise IllegalActionError("No gold supply available for bank gold borrow")

            self.debit_cash(pid, cash_needed)
            p.collateral_cash += cash_needed
            self.sync_debt_from_collateral(p)
            delivered = self.consume_gold_supply(borrow_gold)
            if delivered != borrow_gold:
                raise IllegalActionError("Bank could not deliver full borrowed gold quantity")
            p.gold_hand += delivered
            changed = True
            self.add_bot_debug(pid, "bank_borrow", borrow_gold)
            self.s.log(
                f"    P{pid} BANK RED debt x{borrow_gold}: collateral_cash +${cash_needed}, +{delivered} gold"
            )

        if not changed:
            raise IllegalActionError("BANK action made no legal changes")

    # ---------- net worth ----------

    def futures_mtm(self, p: PlayerState) -> int:
        # Positive for long, negative for short.
        return self.spot_price() * (p.futures_long - p.futures_short)

    def maybe_force_final_futures_settlement(self) -> None:
        if FINAL_FUTURES_RESOLUTION != "force_settlement":
            return
        self.s.log("Final futures force-settlement")
        self.resolve_settlement_day()

    def net_worth(self, pid: int) -> int:
        p = self.s.players[pid]
        if p.eliminated:
            return ELIMINATED_NET_WORTH
        nw = p.cash + p.collateral_cash + self.spot_price() * (p.gold_hand + p.collateral_gold)
        nw -= DEBT_ENDGAME_PENALTY * p.total_debt_tokens()
        if FINAL_FUTURES_RESOLUTION == "mark_to_market":
            nw += self.futures_mtm(p)
        return nw

    # ---------- turn flow ----------

    def run_turn(self, pid: int) -> None:
        p = self.s.players[pid]
        bot = self.bots[pid]

        if p.eliminated:
            self.s.log(f"  P{pid} {bot.name} is eliminated; turn skipped")
            return

        p.bought_upgrade_types_turn.clear()
        p.infrastructure_sale_used_turn = False

        self.s.log(
            f"  P{pid} {bot.name} turn start | cash={p.cash} gold={p.gold_hand} "
            f"coll_gold={p.collateral_gold} coll_cash={p.collateral_cash} ore={len(p.ore_hand)} debt={p.total_debt_tokens()} "
            f"L={p.futures_long} S={p.futures_short} spot={self.spot_price()}"
        )

        # Auto claim free long futures if this interpretation is active.
        if p.free_futures_long_tokens > 0:
            try:
                bot.handle_free_long_tokens(self, pid)
            except IllegalActionError as e:
                self.record_illegal_block(pid, str(e))

        # Secondary pre-main
        bot.pre_main_secondary(self, pid)

        # Main actions (advanced play can require more than one per turn).
        for action_slot in range(MAIN_ACTIONS_PER_TURN):
            legal = self.legal_main_actions(pid)
            if not legal:
                self.apply_no_legal_main_penalty(
                    pid, f"no legal main action [{action_slot + 1}/{MAIN_ACTIONS_PER_TURN}]"
                )
                continue

            chosen = bot.choose_main_action(self, pid, legal)
            if chosen.kind == "PASS" and not ALLOW_PASS_MAIN:
                self.record_illegal_block(pid, "PASS not allowed")
                chosen = legal[0]
            if chosen not in legal:
                self.record_illegal_block(pid, f"illegal main action {chosen}")
                chosen = legal[0]
            try:
                self.execute_main_action(pid, chosen)
            except IllegalActionError as e:
                self.record_illegal_block(pid, f"main action execution blocked: {e}")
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
                    self.apply_no_legal_main_penalty(
                        pid,
                        f"all legal main actions failed at execution [{action_slot + 1}/{MAIN_ACTIONS_PER_TURN}]",
                    )

        # Secondary post-main
        bot.post_main_secondary(self, pid)

        self.validate_player(p, f"end turn P{pid}")

    def maybe_apply_mania_bear_trigger(self) -> None:
        # Disabled in the simplified Commerce-Event ruleset.
        return

    def run_game(self):
        s = self.s

        s.round_index = 0
        s.event_draw_index = 0
        while s.round_index < ROUND_TOTAL:
            self.maybe_apply_mania_bear_trigger()
            self.resolve_round_events()
            self.maybe_roll_market_die_round()

            first = s.round_index % NUM_PLAYERS
            for off in range(NUM_PLAYERS):
                pid = (first + off) % NUM_PLAYERS
                self.maybe_roll_market_die_turn(pid)
                self.run_turn(pid)

            self.resolve_end_of_round_payouts()

            # Round-end cleanup for temporary tokens.
            for p in s.players:
                p.free_upgrade_tokens = 0
                p.free_futures_long_tokens = 0

            self.validate_state(f"end round {s.round_index + 1}")
            s.round_index += 1

        self.maybe_force_final_futures_settlement()

        final_nw = [self.net_worth(i) for i in range(NUM_PLAYERS)]
        winner = max(range(NUM_PLAYERS), key=lambda i: final_nw[i])

        s.log("Final Scores:")
        for i, p in enumerate(s.players):
            s.log(
                f"  P{i} {p.bot_name}: NW={final_nw[i]} cash={p.cash} gold={p.gold_hand} "
                f"coll_gold={p.collateral_gold} coll_cash={p.collateral_cash} debt={p.total_debt_tokens()} "
                f"L={p.futures_long} S={p.futures_short} "
                f"eliminated={p.eliminated}"
            )
        s.log(f"Winner: P{winner} {s.players[winner].bot_name}")

        final_state = {
            "winner": winner,
            "spot_price": self.spot_price(),
            "rounds": s.round_index,
            "gold_supply_remaining": s.gold_supply_remaining,
            "futures_cards_remaining": s.futures_cards_remaining,
            "cash_bank_remaining": self.cash_bank_remaining(),
            "cash_in_circulation": self.total_player_cash(),
            "component_limits": dict(COMPONENT_LIMITS),
            "component_peak": dict(s.component_peak),
            "components_ran_out": dict(s.component_ran_out),
            "counters": dict(s.counters),
            "elimination_causes": dict(s.elimination_causes),
            "players": [],
        }
        for i, p in enumerate(s.players):
            final_state["players"].append(
                {
                    "pid": i,
                    "bot": p.bot_name,
                    "cash": p.cash,
                    "gold_hand": p.gold_hand,
                    "collateral_gold": p.collateral_gold,
                    "collateral_cash": p.collateral_cash,
                    "total_gold_for_score": p.gold_hand + p.collateral_gold,
                    "secured_debt_tokens": p.secured_debt_tokens,
                    "unsecured_debt_tokens": p.unsecured_debt_tokens,
                    "total_debt_tokens": p.total_debt_tokens(),
                    "futures_long": p.futures_long,
                    "futures_short": p.futures_short,
                    "commerce_fulfilled": p.commerce_fulfilled_total,
                    "upgrades_total": p.total_upgrade_count(),
                    "upgrades_bought_total": p.upgrades_bought_total,
                    "illegal_blocked_actions": p.illegal_blocked_total,
                    "eliminated": p.eliminated,
                    "elimination_reason": p.elimination_reason,
                    "debt_forgiven_by_forfeit": p.debt_forgiven_by_forfeit,
                    "bot_debug": dict(p.bot_debug),
                    "net_worth": final_nw[i],
                }
            )

        return winner, final_state, list(s.logs)


# ============================================================================
# Bot framework
# ============================================================================


class BaseBot:
    name = "Base"
    buy_priority: tuple[str, ...] = ()
    buy_reserve_pre = 600
    buy_reserve_post = 500

    def choose_free_upgrade(self, sim: Simulator, pid: int) -> str | None:
        p = sim.s.players[pid]
        for u in self.buy_priority:
            if canonical_upgrade(u) in p.bought_upgrade_types_turn:
                continue
            if sim.upgrade_supply_remaining(u) <= 0:
                continue
            return u
        return None

    def _try_buy_upgrade(self, sim: Simulator, pid: int, upgrade: str, free: bool = False) -> bool:
        try:
            sim.buy_upgrade(pid, upgrade, free=free)
            return True
        except IllegalActionError as e:
            sim.record_illegal_block(pid, str(e))
            return False

    def _try_sell_infra_upgrade(self, sim: Simulator, pid: int, upgrade: str) -> bool:
        try:
            sim.sell_upgrade_for_infrastructure(pid, upgrade)
            return True
        except IllegalActionError as e:
            sim.record_illegal_block(pid, str(e))
            return False

    def _try_sell_ore(self, sim: Simulator, pid: int, cards: list[str]) -> bool:
        try:
            sim.sell_ore_cards(pid, cards)
            return True
        except IllegalActionError as e:
            sim.record_illegal_block(pid, str(e))
            return False

    def _try_repay_debt(self, sim: Simulator, pid: int, tokens: int, mode: str = "cash") -> bool:
        try:
            sim.repay_debt_secondary(pid, tokens, mode=mode)
            return True
        except IllegalActionError as e:
            sim.record_illegal_block(pid, str(e))
            return False

    def _try_emergency_borrow(self, sim: Simulator, pid: int, tokens: int, mode: str = "yellow") -> bool:
        try:
            sim.emergency_borrow_secondary(pid, tokens, mode=mode)
            return True
        except IllegalActionError as e:
            sim.record_illegal_block(pid, str(e))
            return False

    def _try_claim_free_long(self, sim: Simulator, pid: int, qty: int = 1) -> bool:
        try:
            sim.claim_free_long_future(pid, qty)
            return True
        except IllegalActionError as e:
            sim.record_illegal_block(pid, str(e))
            return False

    def handle_free_long_tokens(self, sim: Simulator, pid: int) -> None:
        p = sim.s.players[pid]
        if p.free_futures_long_tokens > 0:
            self._try_claim_free_long(sim, pid, p.free_futures_long_tokens)

    def maybe_use_free_upgrade_tokens(self, sim: Simulator, pid: int) -> None:
        p = sim.s.players[pid]
        while p.free_upgrade_tokens > 0:
            choice = self.choose_free_upgrade(sim, pid)
            if choice is None:
                break
            ok = self._try_buy_upgrade(sim, pid, choice, free=True)
            if not ok:
                break

    def maybe_buy_upgrades(self, sim: Simulator, pid: int, reserve_cash: int) -> None:
        p = sim.s.players[pid]
        for u in self.buy_priority:
            if canonical_upgrade(u) in p.bought_upgrade_types_turn:
                continue
            if sim.upgrade_supply_remaining(u) <= 0:
                continue
            c = UPGRADE_COSTS[u]
            if p.cash - c < reserve_cash:
                continue
            self._try_buy_upgrade(sim, pid, u, free=False)

    def maybe_sell_junk_ore(self, sim: Simulator, pid: int) -> None:
        # Default: sell only Fool's Gold.
        p = sim.s.players[pid]
        cards = [c for c in p.ore_hand if c == "Fool's Gold"]
        if cards:
            self._try_sell_ore(sim, pid, cards)

    def maybe_sell_infrastructure_if_desperate(self, sim: Simulator, pid: int) -> None:
        p = sim.s.players[pid]
        if not sim.s.round_effects.infrastructure_sale_enabled:
            return
        if p.infrastructure_sale_used_turn:
            return
        if p.cash >= 100:
            return
        for u in reversed(self.buy_priority):
            if p.upgrades.get(u, 0) > 0:
                if self._try_sell_infra_upgrade(sim, pid, u):
                    return

    def maybe_repay_debt_secondary(self, sim: Simulator, pid: int) -> None:
        p = sim.s.players[pid]
        if p.total_debt_tokens() <= 0:
            return
        reserve = max(200, DEBT_PRINCIPAL)
        max_affordable = (p.cash - reserve) // DEBT_PRINCIPAL
        if max_affordable <= 0:
            return
        repay_tokens = min(p.total_debt_tokens(), max_affordable)
        self._try_repay_debt(sim, pid, repay_tokens)

    def maybe_emergency_borrow_secondary(self, sim: Simulator, pid: int) -> None:
        p = sim.s.players[pid]
        if p.cash >= 150:
            return
        if p.gold_hand <= 0:
            return
        bars = min(1, p.gold_hand)
        self._try_emergency_borrow(sim, pid, bars, mode="yellow")

    def choose_bank_plan(self, sim: Simulator, pid: int) -> dict[str, int]:
        p = sim.s.players[pid]
        plan = {"withdraw_vault": 0, "borrow_tokens": 0, "deposit_vault": 0}

        # Basic: borrow small if cash-starved; vault excess gold.
        if p.cash < 200 and p.gold_hand > 0:
            plan["borrow_tokens"] = min(1, p.gold_hand)

        if p.gold_hand >= 2 and p.cash >= 400:
            plan["deposit_vault"] = p.gold_hand // 2

        return plan

    def choose_commerce_contract(
        self, sim: Simulator, pid: int, fulfillable: list[CommerceContract]
    ) -> CommerceContract | None:
        # Default: best immediate cash delta from outputs-inputs.
        best: CommerceContract | None = None
        best_score = -10**9
        for c in fulfillable:
            score = self.estimate_contract_score(sim, pid, c)
            if score > best_score:
                best_score = score
                best = c
        return best

    def estimate_contract_score(self, sim: Simulator, pid: int, c: CommerceContract) -> int:
        # Coarse heuristic using spot as value proxy.
        spot = sim.spot_price()
        score = 0
        for k, q in c.outputs:
            if k == "cash":
                score += q
            elif k == "gold":
                score += q * spot
            elif k == "draw_ore":
                score += q * 70
            elif k == "upgrade_token":
                score += q * 220
        for k, q in c.inputs:
            if k == "cash":
                score -= q
            elif k == "gold":
                score -= q * spot
            elif k == "diamond":
                score -= q * 120
            elif k == "ore_any":
                score -= q * 55
        return score

    def pre_main_secondary(self, sim: Simulator, pid: int) -> None:
        self.maybe_use_free_upgrade_tokens(sim, pid)
        self.maybe_sell_junk_ore(sim, pid)
        self.maybe_repay_debt_secondary(sim, pid)
        self.maybe_emergency_borrow_secondary(sim, pid)
        self.maybe_buy_upgrades(sim, pid, self.buy_reserve_pre)

    def post_main_secondary(self, sim: Simulator, pid: int) -> None:
        self.maybe_repay_debt_secondary(sim, pid)
        self.maybe_sell_infrastructure_if_desperate(sim, pid)
        self.maybe_buy_upgrades(sim, pid, self.buy_reserve_post)

    def choose_main_action(self, sim: Simulator, pid: int, legal: list[Action]) -> Action:
        return legal[0]

    def choose_followup_action(
        self, sim: Simulator, pid: int, category: str, legal: list[Action], step_index: int
    ) -> Action | None:
        # Default: pick using the bot's main-action policy from the same-category legal set.
        return self.choose_main_action(sim, pid, legal)


class MinerRefinerBot(BaseBot):
    name = "MinerRefiner"
    buy_priority = (
        "ORE EXTRACTION",
        "REFINERY EXPANSION",
        "TRADING DESK",
        "DERIVATIVES DESK",
        "MERCANTILE GUILD",
    )
    buy_reserve_pre = 500
    buy_reserve_post = 450

    def choose_main_action(self, sim: Simulator, pid: int, legal: list[Action]) -> Action:
        p = sim.s.players[pid]
        spot = sim.spot_price()
        r = sim.s.round_index

        mine = actions_of(legal, "MINE")
        refine = actions_of(legal, "REFINE")
        sell = actions_of(legal, "EXCHANGE_SELL")
        buy = actions_of(legal, "EXCHANGE_BUY")
        commerce = actions_of(legal, "COMMERCE")
        fut_open_long = actions_of(legal, "FUTURES", "OPEN_LONG")

        refinable_n = sum(1 for c in p.ore_hand if ORE_CARD_DEFS[c]["refinable"])

        if r < 8 and mine and refinable_n < 2:
            return mine[0]
        if refine and refinable_n > 0:
            return max_qty(refine) or refine[0]
        if sell and (spot >= 250 or p.gold_hand >= 4):
            return max_qty(sell) or sell[0]
        if buy and spot <= 150 and p.cash >= 700:
            return max_qty(buy) or buy[0]
        if fut_open_long and spot <= 150 and p.cash >= 600:
            return max_qty(fut_open_long) or fut_open_long[0]
        if commerce:
            return commerce[0]

        for k in ["REFINE", "MINE", "EXCHANGE_SELL", "EXCHANGE_BUY", "COMMERCE", "FUTURES", "BANK"]:
            cands = actions_of(legal, k)
            if cands:
                return max_qty(cands) or cands[0]
        return legal[0]


class TraderBot(BaseBot):
    name = "Trader"
    buy_priority = (
        "DERIVATIVES DESK",
        "TRADING DESK",
        "MERCANTILE GUILD",
        "REFINERY EXPANSION",
        "ORE EXTRACTION",
    )
    buy_reserve_pre = 650
    buy_reserve_post = 600

    def maybe_sell_junk_ore(self, sim: Simulator, pid: int) -> None:
        p = sim.s.players[pid]
        cards = [c for c in p.ore_hand if c in ("Fool's Gold",)]
        if cards:
            self._try_sell_ore(sim, pid, cards)

    def choose_main_action(self, sim: Simulator, pid: int, legal: list[Action]) -> Action:
        p = sim.s.players[pid]
        spot = sim.spot_price()

        sell = actions_of(legal, "EXCHANGE_SELL")
        buy = actions_of(legal, "EXCHANGE_BUY")

        f_ol = actions_of(legal, "FUTURES", "OPEN_LONG")
        f_os = actions_of(legal, "FUTURES", "OPEN_SHORT")
        f_cl = actions_of(legal, "FUTURES", "CLOSE_LONG")
        f_cs = actions_of(legal, "FUTURES", "CLOSE_SHORT")

        mine = actions_of(legal, "MINE")
        refine = actions_of(legal, "REFINE")
        commerce = actions_of(legal, "COMMERCE")
        bank = actions_of(legal, "BANK")

        if f_cl and spot >= 350:
            return max_qty(f_cl) or f_cl[0]
        if f_cs and spot <= 180:
            return max_qty(f_cs) or f_cs[0]

        if sell and (spot >= 260 or p.gold_hand >= 4):
            return max_qty(sell) or sell[0]
        if buy and spot <= 150 and p.cash >= 700:
            return max_qty(buy) or buy[0]

        if f_os and spot >= 400:
            return max_qty(f_os) or f_os[0]
        if f_ol and spot <= 150 and p.cash >= 600:
            return max_qty(f_ol) or f_ol[0]

        if commerce:
            return commerce[0]

        if sim.s.round_index < 8 and mine:
            return mine[0]
        if refine:
            return max_qty(refine) or refine[0]
        if bank:
            return bank[0]

        for k in ["EXCHANGE_SELL", "EXCHANGE_BUY", "FUTURES", "COMMERCE", "REFINE", "MINE", "BANK"]:
            cands = actions_of(legal, k)
            if cands:
                return max_qty(cands) or cands[0]
        return legal[0]


class CommerceFocusBot(BaseBot):
    name = "CommerceFocus"
    buy_priority = (
        "MERCANTILE GUILD",
        "REFINERY EXPANSION",
        "ORE EXTRACTION",
        "TRADING DESK",
        "DERIVATIVES DESK",
    )
    buy_reserve_pre = 550
    buy_reserve_post = 500

    def maybe_sell_junk_ore(self, sim: Simulator, pid: int) -> None:
        # Keep diamonds for commerce; sell only Fool's Gold.
        p = sim.s.players[pid]
        cards = [c for c in p.ore_hand if c == "Fool's Gold"]
        if cards:
            self._try_sell_ore(sim, pid, cards)

    def choose_commerce_contract(
        self, sim: Simulator, pid: int, fulfillable: list[CommerceContract]
    ) -> CommerceContract | None:
        # Prefer non-gold-consuming contracts first, then best score.
        best = None
        best_key = (-10**9, -10**9)
        for c in fulfillable:
            consumes_gold = sum(q for k, q in c.inputs if k == "gold")
            score = self.estimate_contract_score(sim, pid, c)
            key = (-consumes_gold, score)
            if key > best_key:
                best_key = key
                best = c
        return best

    def choose_main_action(self, sim: Simulator, pid: int, legal: list[Action]) -> Action:
        commerce = actions_of(legal, "COMMERCE")
        refine = actions_of(legal, "REFINE")
        mine = actions_of(legal, "MINE")
        sell = actions_of(legal, "EXCHANGE_SELL")
        buy = actions_of(legal, "EXCHANGE_BUY")
        f_ol = actions_of(legal, "FUTURES", "OPEN_LONG")

        spot = sim.spot_price()
        p = sim.s.players[pid]

        if commerce:
            return commerce[0]
        if refine:
            return max_qty(refine) or refine[0]
        if mine and len(p.ore_hand) < 5:
            return mine[0]
        if sell and spot >= 260:
            return max_qty(sell) or sell[0]
        if buy and spot <= 130:
            return max_qty(buy) or buy[0]
        if f_ol and spot <= 130 and p.cash >= 500:
            return max_qty(f_ol) or f_ol[0]

        for k in ["COMMERCE", "REFINE", "MINE", "EXCHANGE_SELL", "EXCHANGE_BUY", "FUTURES", "BANK"]:
            cands = actions_of(legal, k)
            if cands:
                return max_qty(cands) or cands[0]
        return legal[0]


class BalancedBot(BaseBot):
    name = "Balanced"
    buy_priority = (
        "ORE EXTRACTION",
        "MERCANTILE GUILD",
        "TRADING DESK",
        "REFINERY EXPANSION",
        "DERIVATIVES DESK",
    )
    buy_reserve_pre = 600
    buy_reserve_post = 520

    def choose_main_action(self, sim: Simulator, pid: int, legal: list[Action]) -> Action:
        p = sim.s.players[pid]
        spot = sim.spot_price()
        r = sim.s.round_index

        mine = actions_of(legal, "MINE")
        refine = actions_of(legal, "REFINE")
        commerce = actions_of(legal, "COMMERCE")
        sell = actions_of(legal, "EXCHANGE_SELL")
        buy = actions_of(legal, "EXCHANGE_BUY")
        f_ol = actions_of(legal, "FUTURES", "OPEN_LONG")
        f_os = actions_of(legal, "FUTURES", "OPEN_SHORT")
        f_cl = actions_of(legal, "FUTURES", "CLOSE_LONG")
        f_cs = actions_of(legal, "FUTURES", "CLOSE_SHORT")
        bank = actions_of(legal, "BANK")

        if f_cl and spot >= 350:
            return max_qty(f_cl) or f_cl[0]
        if f_cs and spot <= 180:
            return max_qty(f_cs) or f_cs[0]

        if r < 6:
            if mine:
                return mine[0]
            if refine:
                return max_qty(refine) or refine[0]

        if commerce and (len(sim.s.commerce_pile) >= 2 or p.upgrades.get("MERCANTILE GUILD", 0) > 0):
            return commerce[0]

        if refine:
            return max_qty(refine) or refine[0]

        if sell and spot >= 250:
            return max_qty(sell) or sell[0]
        if buy and spot <= 140 and p.cash >= 700:
            return max_qty(buy) or buy[0]

        if f_os and spot >= 420:
            return min_qty(f_os) or f_os[0]
        if f_ol and spot <= 140 and p.cash >= 600:
            return min_qty(f_ol) or f_ol[0]

        if bank and (p.cash < 150 or p.total_debt_tokens() > 0):
            return bank[0]

        for k in ["REFINE", "MINE", "COMMERCE", "EXCHANGE_SELL", "EXCHANGE_BUY", "FUTURES", "BANK"]:
            cands = actions_of(legal, k)
            if cands:
                return max_qty(cands) or cands[0]
        return legal[0]


class BalancedBotV2(BaseBot):
    name = "BalancedV2"
    buy_priority = (
        "MERCANTILE GUILD",
        "ORE EXTRACTION",
        "TRADING DESK",
        "REFINERY EXPANSION",
        "DERIVATIVES DESK",
        "PRIVATE BANK",
    )
    buy_reserve_pre = BOT_TUNABLES["BALANCED_V2"]["buy_reserve_pre"]
    buy_reserve_post = BOT_TUNABLES["BALANCED_V2"]["buy_reserve_post"]

    def _commerce_score(self, sim: Simulator, pid: int, c: CommerceContract) -> int:
        p = sim.s.players[pid]
        spot = sim.spot_price()
        base_score = sim._shadow_value_contract(c)
        score = float(base_score)

        name_u = c.name.upper()
        if "CROWN HOLDINGS" in name_u:
            score += 80
        elif "BULLION DEALER" in name_u:
            score += 50
        elif "PRIVATE INVESTOR" in name_u:
            score += 30
        elif "JEWELLERS GUILD" in name_u:
            score += 25

        in_cash = sum(q for k, q in c.inputs if k == "cash")
        in_gold = sum(q for k, q in c.inputs if k == "gold")
        in_ore = sum(q for k, q in c.inputs if k == "ore_any")
        out_cash = sum(q for k, q in c.outputs if k == "cash")
        out_gold = sum(q for k, q in c.outputs if k == "gold")

        exchange_open = not sim.s.round_effects.exchange_closed
        sell_unit = max(0, spot - sim.exchange_sell_fee(p))
        buy_unit = spot + sim.exchange_buy_fee(p)

        # Gold->cash: compare contract payout vs selling the same bars at Exchange.
        if in_gold > 0 and out_cash > 0:
            implied_cash_per_gold = out_cash / float(in_gold)
            delta = implied_cash_per_gold - sell_unit
            score += delta * in_gold
            if exchange_open and delta < 0:
                score -= 200

        # Cash->gold: compare contract implied buy price vs Exchange buy price.
        if in_cash > 0 and out_gold > 0:
            implied_buy_price = in_cash / float(out_gold)
            delta = buy_unit - implied_buy_price  # positive means contract is better than exchange
            score += delta * out_gold
            if exchange_open and delta < 0:
                score -= 160

        # Ore->gold: compare against raw ore liquidation as baseline.
        if in_ore > 0 and out_gold > 0:
            ore_baseline = in_ore * ORE_SALE_PRICE
            gold_value = out_gold * sell_unit
            score += 0.5 * (gold_value - ore_baseline)

        return int(score)

    def _rank_commerce(self, sim: Simulator, pid: int, contracts: list[CommerceContract]) -> list[tuple[int, CommerceContract]]:
        ranked: list[tuple[int, CommerceContract]] = []
        for c in contracts:
            ranked.append((self._commerce_score(sim, pid, c), c))
        ranked.sort(key=lambda x: x[0], reverse=True)
        return ranked

    def choose_commerce_contract(
        self, sim: Simulator, pid: int, fulfillable: list[CommerceContract]
    ) -> CommerceContract | None:
        if not fulfillable:
            return None
        ranked = self._rank_commerce(sim, pid, fulfillable)
        min_score = BOT_TUNABLES["BALANCED_V2"]["commerce_min_score_to_take"]
        if not ranked or ranked[0][0] < min_score:
            return None
        return ranked[0][1]

    def choose_main_action(self, sim: Simulator, pid: int, legal: list[Action]) -> Action:
        p = sim.s.players[pid]
        t = BOT_TUNABLES["BALANCED_V2"]
        spot = sim.spot_price()
        round_no = sim.s.round_index

        mine = actions_of(legal, "MINE")
        refine = actions_of(legal, "REFINE")
        commerce = actions_of(legal, "COMMERCE")
        sell = actions_of(legal, "EXCHANGE_SELL")
        buy = actions_of(legal, "EXCHANGE_BUY")
        f_ol = actions_of(legal, "FUTURES", "OPEN_LONG")
        f_os = actions_of(legal, "FUTURES", "OPEN_SHORT")
        f_cl = actions_of(legal, "FUTURES", "CLOSE_LONG")
        f_cs = actions_of(legal, "FUTURES", "CLOSE_SHORT")
        bank = actions_of(legal, "BANK")

        refinable_n = len(sim.refinable_cards(p))
        fulfillable = [c for c in sim.s.commerce_pile if sim.can_fulfill_contract(pid, c)]
        ranked_commerce = self._rank_commerce(sim, pid, fulfillable) if fulfillable else []
        best_commerce_score = ranked_commerce[0][0] if ranked_commerce else -10**9
        settlement_dist = sim.rounds_until_next_event("SETTLEMENT DAY!")
        if settlement_dist is None:
            settlement_dist = 99

        # Risk-first: keep shorts covered as settlement approaches.
        short_cover_now = p.gold_hand + p.vault_gold + p.futures_long
        short_gap = max(0, p.futures_short - short_cover_now)
        if short_gap > 0:
            a = max_qty_leq(f_cs, short_gap)
            if a:
                return a
            if refine and refinable_n > 0:
                return max_qty(refine) or refine[0]
            a = max_qty_leq(buy, short_gap)
            if a:
                return a
            if commerce:
                if best_commerce_score >= t["commerce_min_score_to_take"]:
                    return commerce[0]
            if mine:
                return mine[0]
            if bank:
                return bank[0]

        if f_cl and (spot >= t["close_long_high"] or settlement_dist <= 1):
            return max_qty(f_cl) or f_cl[0]
        if f_cs and (spot <= t["close_short_low"] or settlement_dist <= 1):
            return max_qty(f_cs) or f_cs[0]

        # Event-reactive opportunism.
        if sim.s.round_effects.refine_cost_waived and refine and refinable_n > 0:
            if not (
                spot <= t["refine_low_spot_guard"]
                and refinable_n < t["refine_low_spot_backlog_min"]
                and mine
            ):
                return max_qty(refine) or refine[0]

        if commerce:
            if best_commerce_score >= t["top_commerce_score_threshold"]:
                return commerce[0]
            # Early/late liquidity conversion when contract is at least modestly positive.
            if best_commerce_score >= t["commerce_min_score_to_take"] and (
                round_no >= 6 or len(sim.s.commerce_pile) >= 3
            ):
                return commerce[0]

        if sim.s.round_effects.exchange_capacity_bonus > 0:
            if sell and (spot >= t["sell_spot"] or p.gold_hand >= t["sell_if_gold"]):
                return max_qty(sell) or sell[0]
            if buy and spot <= t["buy_spot"] and p.cash >= t["buy_cash_min"]:
                return max_qty(buy) or buy[0]

        # Core cycle behavior.
        if round_no < 6 and mine and len(p.ore_hand) < t["ore_low_target"]:
            return mine[0]

        if refine and refinable_n > 0:
            if spot >= t["refine_min_spot"] or refinable_n >= t["ore_backlog_refine"]:
                return max_qty(refine) or refine[0]
            if mine and len(p.ore_hand) < t["ore_low_target"]:
                return mine[0]
            return min_qty(refine) or refine[0]

        if sell and (spot >= t["sell_spot"] or p.gold_hand >= t["sell_if_gold"]):
            return max_qty(sell) or sell[0]
        if buy and spot <= t["buy_spot"] and p.cash >= t["buy_cash_min"]:
            return max_qty(buy) or buy[0]

        if f_os and spot >= t["short_high_spot"] and settlement_dist > t["short_settlement_buffer"]:
            cover_est = sim.estimate_can_cover_shorts(pid, settlement_dist)
            short_room = max(0, cover_est - p.futures_short)
            a = max_qty_leq(f_os, min(t["max_short_open"], short_room))
            if a:
                return a

        if f_ol and spot <= t["long_low_spot"] and p.cash >= t["long_cash_min"]:
            a = max_qty_leq(f_ol, t["max_long_open"])
            if a:
                return a

        if mine and len(p.ore_hand) < t["ore_low_target"]:
            return mine[0]

        if bank and (p.cash < 180 or p.total_debt_tokens() > t["debt_bank_threshold"]):
            return bank[0]

        # Fallback: prefer non-commerce actions unless commerce is still positive EV.
        for k in ["EXCHANGE_SELL", "REFINE", "MINE", "EXCHANGE_BUY", "FUTURES", "BANK"]:
            cands = actions_of(legal, k)
            if cands:
                return max_qty(cands) or cands[0]
        if commerce and best_commerce_score >= t["commerce_min_score_to_take"]:
            return commerce[0]
        if commerce:
            # If only commerce exists, still act to avoid no-legal-action penalty.
            return commerce[0]
        return legal[0]


class SmelterHoarderBot(BaseBot):
    name = "SmelterHoarder"
    buy_priority = (
        "ORE EXTRACTION",
        "REFINERY EXPANSION",
        "TRADING DESK",
        "MERCANTILE GUILD",
        "DERIVATIVES DESK",
        "PRIVATE BANK",
    )
    buy_reserve_pre = BOT_TUNABLES["SMELTER_HOARDER"]["buy_reserve_pre"]
    buy_reserve_post = BOT_TUNABLES["SMELTER_HOARDER"]["buy_reserve_post"]

    def choose_free_upgrade(self, sim: Simulator, pid: int) -> str | None:
        p = sim.s.players[pid]
        target_m = BOT_TUNABLES["SMELTER_HOARDER"]["mine_upgrade_target"]
        target_r = BOT_TUNABLES["SMELTER_HOARDER"]["refine_upgrade_target"]
        if p.upgrades["ORE EXTRACTION"] < target_m and "ORE EXTRACTION" not in p.bought_upgrade_types_turn:
            if sim.s.upgrade_supply["ORE EXTRACTION"] > 0:
                return "ORE EXTRACTION"
        if p.upgrades["REFINERY EXPANSION"] < target_r and "REFINERY EXPANSION" not in p.bought_upgrade_types_turn:
            if sim.s.upgrade_supply["REFINERY EXPANSION"] > 0:
                return "REFINERY EXPANSION"
        return super().choose_free_upgrade(sim, pid)

    def maybe_buy_upgrades(self, sim: Simulator, pid: int, reserve_cash: int) -> None:
        p = sim.s.players[pid]
        t = BOT_TUNABLES["SMELTER_HOARDER"]
        target_cap = {
            "ORE EXTRACTION": t["mine_upgrade_target"],
            "REFINERY EXPANSION": t["refine_upgrade_target"],
        }
        for u in self.buy_priority:
            if u in p.bought_upgrade_types_turn:
                continue
            if sim.s.upgrade_supply[u] <= 0:
                continue
            if u in target_cap and p.upgrades[u] >= target_cap[u]:
                continue
            c = UPGRADE_COSTS[u]
            if p.cash - c < reserve_cash:
                continue
            self._try_buy_upgrade(sim, pid, u, free=False)

    def choose_bank_plan(self, sim: Simulator, pid: int) -> dict[str, int]:
        p = sim.s.players[pid]
        t = BOT_TUNABLES["SMELTER_HOARDER"]
        common = BOT_TUNABLES["COMMON"]
        plan = {"withdraw_vault": 0, "borrow_tokens": 0, "deposit_vault": 0}

        short_gap = max(0, p.futures_short - (p.gold_hand + p.futures_long))
        if short_gap > 0 and p.vault_gold > 0:
            plan["withdraw_vault"] = min(short_gap, p.vault_gold)

        iy_dist = sim.rounds_until_next_event("INTEREST & YIELD DUE!")
        hold = t["gold_hold_target"]
        surplus = p.gold_hand - hold
        if surplus >= t["surplus_gold_for_vault"] and (iy_dist is not None and iy_dist <= common["iy_lookahead_rounds"]):
            plan["deposit_vault"] = surplus
        return plan

    def choose_main_action(self, sim: Simulator, pid: int, legal: list[Action]) -> Action:
        p = sim.s.players[pid]
        t = BOT_TUNABLES["SMELTER_HOARDER"]
        spot = sim.spot_price()
        round_no = sim.s.round_index

        mine = actions_of(legal, "MINE")
        refine = actions_of(legal, "REFINE")
        buy = actions_of(legal, "EXCHANGE_BUY")
        sell = actions_of(legal, "EXCHANGE_SELL")
        bank = actions_of(legal, "BANK")
        commerce = actions_of(legal, "COMMERCE")
        f_open_long = actions_of(legal, "FUTURES", "OPEN_LONG")
        f_close_short = actions_of(legal, "FUTURES", "CLOSE_SHORT")

        short_gap = max(0, p.futures_short - (p.gold_hand + p.vault_gold + p.futures_long))
        if short_gap > 0:
            a = max_qty_leq(f_close_short, short_gap)
            if a:
                return a
            if refine:
                return max_qty(refine) or refine[0]
            if buy:
                return max_qty(buy) or buy[0]
            if mine:
                return mine[0]
            if bank:
                return bank[0]

        refinable_n = len(sim.refinable_cards(p))
        low_refine_zone = spot <= t["refine_low_spot_threshold"]
        if round_no < 8 and mine and refinable_n < 2:
            return mine[0]

        if refine and refinable_n > 0:
            if low_refine_zone and refinable_n < t["ore_backlog_refine"] and mine:
                return mine[0]
            if low_refine_zone:
                return min_qty(refine) or refine[0]
            return max_qty(refine) or refine[0]

        if sell and spot >= t["exchange_sell_high_threshold"] and p.gold_hand > t["gold_hold_target"]:
            return max_qty(sell) or sell[0]

        if buy and spot <= t["exchange_buy_cheap_threshold"] and p.cash >= t["exchange_buy_cash_reserve"]:
            return max_qty(buy) or buy[0]

        max_new_long = max(0, t["max_long_open"] - p.futures_long)
        if f_open_long and max_new_long > 0 and spot <= t["long_spot_threshold"]:
            a = max_qty_leq(f_open_long, max_new_long)
            if a:
                return a

        iy_dist = sim.rounds_until_next_event("INTEREST & YIELD DUE!")
        if (
            bank
            and p.gold_hand > (t["gold_hold_target"] + t["surplus_gold_for_vault"])
            and iy_dist is not None
            and iy_dist <= BOT_TUNABLES["COMMON"]["iy_lookahead_rounds"]
        ):
            return bank[0]

        if commerce:
            return commerce[0]
        if mine:
            return mine[0]
        if bank:
            return bank[0]
        return legal[0]


class DerivativesSpeculatorBot(BaseBot):
    name = "DerivativesSpeculator"
    buy_priority = (
        "TRADING DESK",
        "DERIVATIVES DESK",
        "MERCANTILE GUILD",
        "REFINERY EXPANSION",
        "ORE EXTRACTION",
        "PRIVATE BANK",
    )
    buy_reserve_pre = BOT_TUNABLES["DERIVATIVES_SPECULATOR"]["buy_reserve_pre"]
    buy_reserve_post = BOT_TUNABLES["DERIVATIVES_SPECULATOR"]["buy_reserve_post"]

    def choose_main_action(self, sim: Simulator, pid: int, legal: list[Action]) -> Action:
        p = sim.s.players[pid]
        t = BOT_TUNABLES["DERIVATIVES_SPECULATOR"]
        spot = sim.spot_price()

        fut_open_long = actions_of(legal, "FUTURES", "OPEN_LONG")
        fut_open_short = actions_of(legal, "FUTURES", "OPEN_SHORT")
        fut_close_long = actions_of(legal, "FUTURES", "CLOSE_LONG")
        fut_close_short = actions_of(legal, "FUTURES", "CLOSE_SHORT")
        refine = actions_of(legal, "REFINE")
        buy = actions_of(legal, "EXCHANGE_BUY")
        mine = actions_of(legal, "MINE")
        commerce = actions_of(legal, "COMMERCE")
        sell = actions_of(legal, "EXCHANGE_SELL")
        bank = actions_of(legal, "BANK")

        settle_dist = sim.rounds_until_next_event("SETTLEMENT DAY!")
        if settle_dist is None:
            settle_dist = 99
        cover_now = p.gold_hand + p.vault_gold + p.futures_long
        cover_est = sim.estimate_can_cover_shorts(pid, settle_dist)
        short_uncovered = max(0, p.futures_short - cover_now)
        short_risky = p.futures_short > cover_est

        if short_uncovered > 0 or (settle_dist <= t["settlement_buffer_rounds"] and short_risky):
            a = max_qty(fut_close_short)
            if a:
                return a
            if refine:
                return max_qty(refine) or refine[0]
            if buy:
                return max_qty(buy) or buy[0]
            if commerce:
                ranked = sim.best_commerce_actions(pid, limit=6)
                if ranked and any("-> 2 Gold" in c.name for _s, c in ranked[:2]):
                    return commerce[0]
            if mine:
                return mine[0]
            if bank:
                return bank[0]

        if fut_close_long and spot >= t["close_long_high_threshold"]:
            return max_qty(fut_close_long) or fut_close_long[0]
        if fut_close_short and spot <= t["close_short_low_threshold"]:
            return max_qty(fut_close_short) or fut_close_short[0]

        total_open = p.futures_long + p.futures_short
        room = max(0, t["max_contracts"] - total_open)
        trend = sim.recent_spot_delta(t["trend_window"])
        near_floor = sim.s.spot_idx <= 1
        near_ceiling = sim.s.spot_idx >= len(TRACK_LEVELS) - 2
        open_long_signal = spot <= t["low_spot_threshold"] and (trend >= 0 or near_floor)
        open_short_signal = spot >= t["high_spot_threshold"] and (trend <= 0 or near_ceiling)

        if fut_open_long and room > 0 and open_long_signal:
            a = max_qty_leq(fut_open_long, min(room, t["max_open_per_turn"]))
            if a:
                return a

        if fut_open_short and room > 0 and open_short_signal:
            short_room = max(0, cover_est - p.futures_short)
            qty_cap = min(room, t["max_open_per_turn"], short_room)
            a = max_qty_leq(fut_open_short, qty_cap)
            if a:
                return a

        if sell and spot >= BOT_TUNABLES["COMMON"]["spot_high"] and p.gold_hand >= 3:
            return max_qty(sell) or sell[0]
        if buy and spot <= BOT_TUNABLES["COMMON"]["spot_floor"] and p.cash >= 500:
            return max_qty(buy) or buy[0]
        if commerce:
            return commerce[0]
        if refine:
            return max_qty(refine) or refine[0]
        if mine:
            return mine[0]
        if bank:
            return bank[0]
        if fut_open_long:
            return min_qty(fut_open_long) or fut_open_long[0]
        return legal[0]


class CommerceBrokerBot(BaseBot):
    name = "CommerceBroker"
    buy_priority = (
        "MERCANTILE GUILD",
        "REFINERY EXPANSION",
        "ORE EXTRACTION",
        "TRADING DESK",
        "DERIVATIVES DESK",
        "PRIVATE BANK",
    )
    buy_reserve_pre = BOT_TUNABLES["COMMERCE_BROKER"]["buy_reserve_pre"]
    buy_reserve_post = BOT_TUNABLES["COMMERCE_BROKER"]["buy_reserve_post"]

    def choose_free_upgrade(self, sim: Simulator, pid: int) -> str | None:
        p = sim.s.players[pid]
        t = BOT_TUNABLES["COMMERCE_BROKER"]
        if p.upgrades["MERCANTILE GUILD"] < t["commerce_upgrade_target"] and "MERCANTILE GUILD" not in p.bought_upgrade_types_turn:
            if sim.s.upgrade_supply["MERCANTILE GUILD"] > 0:
                return "MERCANTILE GUILD"
        if p.upgrades["REFINERY EXPANSION"] < t["refine_upgrade_target"] and "REFINERY EXPANSION" not in p.bought_upgrade_types_turn:
            if sim.s.upgrade_supply["REFINERY EXPANSION"] > 0:
                return "REFINERY EXPANSION"
        if p.upgrades["ORE EXTRACTION"] < t["mine_upgrade_target"] and "ORE EXTRACTION" not in p.bought_upgrade_types_turn:
            if sim.s.upgrade_supply["ORE EXTRACTION"] > 0:
                return "ORE EXTRACTION"
        return super().choose_free_upgrade(sim, pid)

    def maybe_sell_junk_ore(self, sim: Simulator, pid: int) -> None:
        p = sim.s.players[pid]
        cards = [c for c in p.ore_hand if c == "Fool's Gold"]
        if cards:
            self._try_sell_ore(sim, pid, cards)

    def maybe_buy_upgrades(self, sim: Simulator, pid: int, reserve_cash: int) -> None:
        p = sim.s.players[pid]
        t = BOT_TUNABLES["COMMERCE_BROKER"]
        target_cap = {
            "MERCANTILE GUILD": t["commerce_upgrade_target"],
            "REFINERY EXPANSION": t["refine_upgrade_target"],
            "ORE EXTRACTION": t["mine_upgrade_target"],
        }
        for u in self.buy_priority:
            if u in p.bought_upgrade_types_turn:
                continue
            if sim.s.upgrade_supply[u] <= 0:
                continue
            if u in target_cap and p.upgrades[u] >= target_cap[u]:
                continue
            c = UPGRADE_COSTS[u]
            if p.cash - c < reserve_cash:
                continue
            self._try_buy_upgrade(sim, pid, u, free=False)

    def choose_commerce_contract(
        self, sim: Simulator, pid: int, fulfillable: list[CommerceContract]
    ) -> CommerceContract | None:
        p = sim.s.players[pid]
        spot = sim.spot_price()
        fee = sim.exchange_buy_fee(p)
        eval_k = BOT_TUNABLES["COMMERCE_BROKER"]["contract_eval_k"]

        ranked = sim.best_commerce_actions(pid, limit=eval_k)
        if not ranked:
            return None

        by_id = {c.cid for c in fulfillable}
        best: CommerceContract | None = None
        best_score = -10**9
        for base_score, c in ranked:
            if c.cid not in by_id:
                continue
            score = base_score
            if "JEWELLERS GUILD" in c.name and any(card == "Diamond" for card in p.ore_hand):
                score += 5000
            if "GOLDSMITH" in c.name:
                refinable = len(sim.refinable_cards(p))
                if refinable > sim.refine_capacity(p):
                    score += 1200
            if "FEDERAL MINT: $500" in c.name and (spot + fee) > 250:
                score += 1000
            if "FEDERAL MINT: $600" in c.name and (spot + fee) > 320:
                score += 800
            if "BANKING HOUSE" in c.name and spot >= BOT_TUNABLES["COMMON"]["spot_mid"]:
                score += 900
            if score > best_score:
                best_score = score
                best = c
        return best

    def choose_main_action(self, sim: Simulator, pid: int, legal: list[Action]) -> Action:
        p = sim.s.players[pid]
        t = BOT_TUNABLES["COMMERCE_BROKER"]
        spot = sim.spot_price()

        commerce = actions_of(legal, "COMMERCE")
        refine = actions_of(legal, "REFINE")
        mine = actions_of(legal, "MINE")
        buy = actions_of(legal, "EXCHANGE_BUY")
        sell = actions_of(legal, "EXCHANGE_SELL")
        bank = actions_of(legal, "BANK")
        fut_open_long = actions_of(legal, "FUTURES", "OPEN_LONG")
        fut_open_short = actions_of(legal, "FUTURES", "OPEN_SHORT")
        fut_close_short = actions_of(legal, "FUTURES", "CLOSE_SHORT")

        settle_dist = sim.rounds_until_next_event("SETTLEMENT DAY!")
        if settle_dist is None:
            settle_dist = 99
        short_gap = max(0, p.futures_short - (p.gold_hand + p.vault_gold + p.futures_long))
        if short_gap > 0:
            a = max_qty_leq(fut_close_short, short_gap)
            if a:
                return a
            if refine:
                return max_qty(refine) or refine[0]
            if buy:
                return max_qty(buy) or buy[0]
            if commerce:
                return commerce[0]
            if mine:
                return mine[0]
            if bank:
                return bank[0]

        if commerce:
            ranked = sim.best_commerce_actions(pid, limit=t["contract_eval_k"])
            if ranked and ranked[0][0] >= 0:
                return commerce[0]

        if refine:
            refinable = len(sim.refinable_cards(p))
            if refinable > 0 and (spot >= BOT_TUNABLES["COMMON"]["spot_floor"] or refinable >= sim.refine_capacity(p) + 1):
                return max_qty(refine) or refine[0]

        if mine and len(p.ore_hand) < t["ore_low_target"]:
            return mine[0]

        if sell and spot >= t["exchange_sell_high_threshold"] and p.gold_hand >= 3:
            return max_qty(sell) or sell[0]
        if buy and spot <= t["exchange_buy_low_threshold"] and p.cash >= 500:
            return max_qty(buy) or buy[0]

        has_gold_sale = any("BANKING HOUSE" in c.name for c in sim.s.commerce_pile)
        if fut_open_long and has_gold_sale and spot <= t["long_spot_threshold"] and settle_dist >= 2:
            return min_qty(fut_open_long) or fut_open_long[0]

        if fut_open_short and spot >= BOT_TUNABLES["COMMON"]["spot_high"]:
            cover_now = p.gold_hand + p.vault_gold + p.futures_long
            qty_cap = max(0, cover_now - p.futures_short)
            a = max_qty_leq(fut_open_short, qty_cap)
            if a:
                return a

        if mine:
            return mine[0]
        if bank:
            return bank[0]
        return legal[0]


class BankYieldControllerBot(BaseBot):
    name = "BankYieldController"
    buy_priority = (
        "PRIVATE BANK",
        "DERIVATIVES DESK",
        "TRADING DESK",
        "REFINERY EXPANSION",
        "MERCANTILE GUILD",
        "ORE EXTRACTION",
    )
    buy_reserve_pre = BOT_TUNABLES["BANK_YIELD_CONTROLLER"]["buy_reserve_pre"]
    buy_reserve_post = BOT_TUNABLES["BANK_YIELD_CONTROLLER"]["buy_reserve_post"]

    def choose_bank_plan(self, sim: Simulator, pid: int) -> dict[str, int]:
        p = sim.s.players[pid]
        t = BOT_TUNABLES["BANK_YIELD_CONTROLLER"]
        plan = {"withdraw_vault": 0, "borrow_tokens": 0, "deposit_vault": 0}

        short_gap = max(0, p.futures_short - (p.gold_hand + p.futures_long))
        if short_gap > 0 and p.vault_gold > 0:
            plan["withdraw_vault"] = min(short_gap, p.vault_gold)

        iy_dist = sim.rounds_until_next_event("INTEREST & YIELD DUE!")
        if iy_dist is None or iy_dist > t["iy_lookahead_rounds"]:
            if p.total_debt_tokens() < t["max_debt"] and p.cash < t["cash_liquidity_target"]:
                available_gold = max(0, p.gold_hand - t["gold_hold_target"])
                debt_room = t["max_debt"] - p.total_debt_tokens()
                mult = sim.private_bank_multiplier(p)
                max_bars_for_debt_room = debt_room // max(1, mult)
                plan["borrow_tokens"] = min(available_gold, max_bars_for_debt_room)

        spot = sim.spot_price()
        remaining_hand = p.gold_hand - plan["borrow_tokens"]
        if spot >= t["vault_spot_threshold"]:
            surplus = max(0, remaining_hand - t["gold_hold_target"])
            plan["deposit_vault"] = surplus

        return plan

    def choose_main_action(self, sim: Simulator, pid: int, legal: list[Action]) -> Action:
        p = sim.s.players[pid]
        t = BOT_TUNABLES["BANK_YIELD_CONTROLLER"]
        spot = sim.spot_price()

        bank = actions_of(legal, "BANK")
        refine = actions_of(legal, "REFINE")
        mine = actions_of(legal, "MINE")
        commerce = actions_of(legal, "COMMERCE")
        buy = actions_of(legal, "EXCHANGE_BUY")
        sell = actions_of(legal, "EXCHANGE_SELL")
        fut_open_long = actions_of(legal, "FUTURES", "OPEN_LONG")
        fut_open_short = actions_of(legal, "FUTURES", "OPEN_SHORT")
        fut_close_short = actions_of(legal, "FUTURES", "CLOSE_SHORT")

        short_gap = max(0, p.futures_short - (p.gold_hand + p.vault_gold + p.futures_long))
        if short_gap > 0:
            a = max_qty_leq(fut_close_short, short_gap)
            if a:
                return a
            if bank:
                plan = self.choose_bank_plan(sim, pid)
                if any(v > 0 for v in plan.values()):
                    return bank[0]
            if refine:
                return max_qty(refine) or refine[0]
            if buy:
                return max_qty(buy) or buy[0]
            if commerce:
                return commerce[0]
            if mine:
                return mine[0]

        if bank:
            plan = self.choose_bank_plan(sim, pid)
            if any(v > 0 for v in plan.values()):
                return bank[0]

        if commerce:
            ranked = sim.best_commerce_actions(pid, limit=6)
            if ranked and ranked[0][0] >= 0:
                return commerce[0]

        if refine and (spot >= BOT_TUNABLES["COMMON"]["spot_floor"] or len(sim.refinable_cards(p)) > 2):
            return max_qty(refine) or refine[0]

        if mine and len(p.ore_hand) < 4:
            return mine[0]

        if fut_open_long and spot <= t["long_spot_threshold"] and p.cash >= 400:
            return min_qty(fut_open_long) or fut_open_long[0]

        if fut_open_short and spot >= t["short_high_threshold"]:
            cover_now = p.gold_hand + p.vault_gold + p.futures_long
            qty_cap = max(0, cover_now - p.futures_short)
            a = max_qty_leq(fut_open_short, qty_cap)
            if a:
                return a

        if sell and spot >= BOT_TUNABLES["COMMON"]["spot_high"] and p.gold_hand > t["gold_hold_target"] + 1:
            return max_qty(sell) or sell[0]
        if buy and spot <= BOT_TUNABLES["COMMON"]["spot_floor"] and p.cash > t["cash_liquidity_target"] + 200:
            return min_qty(buy) or buy[0]

        if mine:
            return mine[0]
        return legal[0]


class RandomLegalBot(BaseBot):
    name = "RandomLegal"
    buy_priority = tuple(ALL_UPGRADES)
    buy_reserve_pre = 200
    buy_reserve_post = 100

    def choose_free_upgrade(self, sim: Simulator, pid: int) -> str | None:
        p = sim.s.players[pid]
        cands = [u for u in ALL_UPGRADES if u not in p.bought_upgrade_types_turn and sim.s.upgrade_supply[u] > 0]
        return sim.rng.choice(cands) if cands else None

    def pre_main_secondary(self, sim: Simulator, pid: int) -> None:
        self.maybe_use_free_upgrade_tokens(sim, pid)

        p = sim.s.players[pid]
        # Random ore sales
        if p.ore_hand:
            q = sim.rng.randint(0, len(p.ore_hand))
            if q > 0:
                cards = list(p.ore_hand)
                sim.rng.shuffle(cards)
                self._try_sell_ore(sim, pid, cards[:q])

        # Random upgrades
        order = list(ALL_UPGRADES)
        sim.rng.shuffle(order)
        for u in order:
            if sim.rng.random() < 0.4:
                self._try_buy_upgrade(sim, pid, u, free=False)

    def post_main_secondary(self, sim: Simulator, pid: int) -> None:
        p = sim.s.players[pid]
        if sim.s.round_effects.infrastructure_sale_enabled and sim.rng.random() < 0.3:
            owned = [u for u in ALL_UPGRADES if p.upgrades.get(u, 0) > 0]
            sim.rng.shuffle(owned)
            for u in owned:
                if self._try_sell_infra_upgrade(sim, pid, u):
                    break

    def choose_bank_plan(self, sim: Simulator, pid: int) -> dict[str, int]:
        p = sim.s.players[pid]
        return {
            "withdraw_vault": sim.rng.randint(0, p.vault_gold) if p.vault_gold > 0 else 0,
            "borrow_tokens": sim.rng.randint(0, p.gold_hand) if p.gold_hand > 0 else 0,
            "deposit_vault": sim.rng.randint(0, p.gold_hand) if p.gold_hand > 0 else 0,
        }

    def choose_commerce_contract(
        self, sim: Simulator, pid: int, fulfillable: list[CommerceContract]
    ) -> CommerceContract | None:
        if not fulfillable or sim.rng.random() < 0.1:
            return None
        return sim.rng.choice(fulfillable)

    def choose_main_action(self, sim: Simulator, pid: int, legal: list[Action]) -> Action:
        return sim.rng.choice(legal)


DEFAULT_BOT_LINEUP = [BalancedBotV2 for _ in range(NUM_PLAYERS)]
# Standby seats are kept in code but not active in simulation unless NUM_PLAYERS is increased.
STANDBY_BOT_LINEUP = [BalancedBotV2 for _ in STANDBY_PLAYER_IDS]
# Backward-compatible alias used throughout the script.
DEFAULT_BOT_CLASSES = DEFAULT_BOT_LINEUP


def make_bots(bot_classes=None) -> list[BaseBot]:
    if bot_classes is None:
        bot_classes = DEFAULT_BOT_LINEUP

    out: list[BaseBot] = []
    for b in bot_classes:
        if isinstance(b, BaseBot):
            out.append(b)
        elif isinstance(b, type) and issubclass(b, BaseBot):
            out.append(b())
        else:
            raise TypeError(f"Invalid bot spec: {b}")

    if len(out) != NUM_PLAYERS:
        raise ValueError(f"Expected {NUM_PLAYERS} bots, got {len(out)}")
    return out


# ============================================================================
# Public API
# ============================================================================


def _normalize_bots(bots=None) -> list[BaseBot]:
    return make_bots(bots)


def simulate_game(seed: int, bots=None, log_enabled: bool = True):
    rng = random.Random(seed)
    sim = Simulator(rng=rng, bots=_normalize_bots(bots), log_enabled=log_enabled)
    return sim.run_game()


def simulate_many(n: int = DEFAULT_SIM_N, base_seed: int = DEFAULT_BASE_SEED, bot_classes=None) -> dict[str, object]:
    if n <= 0:
        raise ValueError("n must be > 0")
    if bot_classes is None:
        bot_classes = DEFAULT_BOT_CLASSES

    bot_names = [b.name for b in _normalize_bots(bot_classes)]

    wins = [0] * NUM_PLAYERS

    nw_vals = [[] for _ in range(NUM_PLAYERS)]
    cash_vals = [[] for _ in range(NUM_PLAYERS)]
    gold_vals = [[] for _ in range(NUM_PLAYERS)]
    debt_vals = [[] for _ in range(NUM_PLAYERS)]
    commerce_vals = [[] for _ in range(NUM_PLAYERS)]
    upgrades_vals = [[] for _ in range(NUM_PLAYERS)]
    illegal_vals = [[] for _ in range(NUM_PLAYERS)]
    debug_vals = {k: [[] for _ in range(NUM_PLAYERS)] for k in BOT_DEBUG_KEYS}
    counter_totals = {k: 0 for k in PHYSICAL_COUNTER_KEYS}
    elimination_cause_totals: dict[str, int] = {}

    t0 = time.time()
    for i in range(n):
        seed = base_seed + i
        winner, final_state, _ = simulate_game(seed=seed, bots=bot_classes, log_enabled=False)
        wins[winner] += 1

        c = final_state.get("counters", {})
        if isinstance(c, dict):
            for k in PHYSICAL_COUNTER_KEYS:
                counter_totals[k] += int(c.get(k, 0))

        causes = final_state.get("elimination_causes", {})
        if isinstance(causes, dict):
            for k, v in causes.items():
                elimination_cause_totals[k] = elimination_cause_totals.get(k, 0) + int(v)

        for p in final_state["players"]:
            j = p["pid"]
            nw_vals[j].append(p["net_worth"])
            cash_vals[j].append(p["cash"])
            gold_vals[j].append(p["total_gold_for_score"])
            debt_vals[j].append(p["total_debt_tokens"])
            commerce_vals[j].append(p["commerce_fulfilled"])
            upgrades_vals[j].append(p["upgrades_total"])
            illegal_vals[j].append(p["illegal_blocked_actions"])
            dbg = p.get("bot_debug", {})
            for key in BOT_DEBUG_KEYS:
                debug_vals[key][j].append(int(dbg.get(key, 0)))

    elapsed = time.time() - t0

    rows = []
    for i in range(NUM_PLAYERS):
        rows.append(
            {
                "seat": i,
                "bot": bot_names[i],
                "wins": wins[i],
                "win_rate": wins[i] / n,
                "avg_nw": statistics.fmean(nw_vals[i]) if nw_vals[i] else 0.0,
                "std_nw": statistics.stdev(nw_vals[i]) if len(nw_vals[i]) > 1 else 0.0,
                "avg_cash": statistics.fmean(cash_vals[i]) if cash_vals[i] else 0.0,
                "avg_gold": statistics.fmean(gold_vals[i]) if gold_vals[i] else 0.0,
                "avg_debt": statistics.fmean(debt_vals[i]) if debt_vals[i] else 0.0,
                "avg_commerce_fulfilled": statistics.fmean(commerce_vals[i]) if commerce_vals[i] else 0.0,
                "avg_upgrades": statistics.fmean(upgrades_vals[i]) if upgrades_vals[i] else 0.0,
                "avg_illegal_blocked": statistics.fmean(illegal_vals[i]) if illegal_vals[i] else 0.0,
                "avg_bot_debug": {
                    key: (statistics.fmean(debug_vals[key][i]) if debug_vals[key][i] else 0.0)
                    for key in BOT_DEBUG_KEYS
                },
            }
        )

    return {
        "n": n,
        "base_seed": base_seed,
        "elapsed_sec": elapsed,
        "rows": rows,
        "bots": bot_names,
        "counter_totals": counter_totals,
        "counter_avg_per_game": {k: (counter_totals[k] / n) for k in PHYSICAL_COUNTER_KEYS},
        "elimination_cause_totals": elimination_cause_totals,
    }


# ============================================================================
# CLI / printing
# ============================================================================


def print_sample_log(log: list[str], max_lines: int = SAMPLE_LOG_MAX_LINES) -> None:
    print("\n=== SAMPLE GAME LOG (condensed) ===")
    if len(log) <= max_lines:
        for line in log:
            print(line)
    else:
        for line in log[:max_lines]:
            print(line)
        print(f"... ({len(log) - max_lines} more lines omitted)")


def print_component_report(final_state: dict[str, object]) -> None:
    print("\n=== COMPONENT RUNOUT CHECK (sample game) ===")
    limits = final_state.get("component_limits", {})
    peaks = final_state.get("component_peak", {})
    ran_out = final_state.get("components_ran_out", {})
    for key in COMPONENT_LIMITS:
        limit = limits.get(key, COMPONENT_LIMITS[key]) if isinstance(limits, dict) else COMPONENT_LIMITS[key]
        peak = peaks.get(key, 0) if isinstance(peaks, dict) else 0
        out = ran_out.get(key, False) if isinstance(ran_out, dict) else False
        print(f"{key:<18} limit={int(limit):>3}  peak={int(peak):>3}  ran_out={bool(out)}")

    print("\nSample Physical-Limit Counters:")
    counters = final_state.get("counters", {})
    if isinstance(counters, dict):
        for k in PHYSICAL_COUNTER_KEYS:
            print(f"{k:<48} {int(counters.get(k, 0))}")
    causes = final_state.get("elimination_causes", {})
    if isinstance(causes, dict):
        print("eliminations_causes:")
        for k in sorted(causes):
            print(f"  {k}: {int(causes[k])}")


def print_summary(summary: dict[str, object]) -> None:
    print("\n=== AGGREGATE RESULTS ===")
    n = int(summary["n"])
    elapsed = float(summary["elapsed_sec"])
    print(
        f"Runs={n}  base_seed={summary['base_seed']}  elapsed={elapsed:.2f}s  "
        f"games/sec={n / max(1e-9, elapsed):.2f}"
    )

    header = (
        "Seat  Bot            Win%    Wins   AvgNW    StdNW   AvgCash  AvgGold  "
        "AvgDebt  AvgCommerce  AvgUpgrades  AvgIllegalBlocked"
    )
    print(header)
    print("-" * len(header))

    for r in summary["rows"]:  # type: ignore[index]
        print(
            f"{r['seat']:>4}  {r['bot']:<13}  {100.0 * r['win_rate']:>5.1f}%  {r['wins']:>6}  "
            f"{r['avg_nw']:>7.1f}  {r['std_nw']:>7.1f}  {r['avg_cash']:>7.1f}  {r['avg_gold']:>7.2f}  "
            f"{r['avg_debt']:>7.2f}  {r['avg_commerce_fulfilled']:>11.2f}  {r['avg_upgrades']:>11.2f}  "
            f"{r['avg_illegal_blocked']:>17.2f}"
        )

    print("\nAvg Bot Counters (per game):")
    header2 = (
        "Seat  Bot                Mine Smelt XBuy XSell Comm  L+   L-   S+   S-  Borrow VDep VWdr Elim"
    )
    print(header2)
    print("-" * len(header2))
    for r in summary["rows"]:  # type: ignore[index]
        d = r["avg_bot_debug"]
        print(
            f"{r['seat']:>4}  {r['bot']:<17}"
            f" {d['mines']:>4.2f} {d['smelts']:>5.2f} {d['exchange_buys']:>4.2f} {d['exchange_sells']:>5.2f}"
            f" {d['commerce_fulfilled']:>4.2f} {d['futures_long_open']:>4.2f} {d['futures_long_close']:>4.2f}"
            f" {d['futures_short_open']:>4.2f} {d['futures_short_close']:>4.2f}"
            f" {d['bank_borrow']:>6.2f} {d['vault_deposit']:>4.2f} {d['vault_withdraw']:>4.2f} {d['eliminations']:>4.2f}"
        )

    counter_totals = summary.get("counter_totals", {})
    counter_avg = summary.get("counter_avg_per_game", {})
    if isinstance(counter_totals, dict) and isinstance(counter_avg, dict):
        print("\nPhysical Limit Counters (aggregate):")
        for k in PHYSICAL_COUNTER_KEYS:
            print(f"{k:<48} total={int(counter_totals.get(k, 0)):>8}  avg/game={float(counter_avg.get(k, 0.0)):>8.4f}")
        print(
            "times_upgrade_supply_exhausted_by_type: "
            f"industrialist={int(counter_totals.get('times_upgrade_supply_exhausted_industrialist', 0))}, "
            f"merchant={int(counter_totals.get('times_upgrade_supply_exhausted_merchant', 0))}, "
            f"financier={int(counter_totals.get('times_upgrade_supply_exhausted_financier', 0))}"
        )

    causes = summary.get("elimination_cause_totals", {})
    if isinstance(causes, dict):
        print("Eliminations Causes:")
        for k in sorted(causes):
            print(f"  {k}: {int(causes[k])}")


def main() -> None:
    parser = argparse.ArgumentParser(description="AU: The Gold Cycle (Full Cycle) simulator")
    parser.add_argument("--n", type=int, default=DEFAULT_SIM_N, help="number of games for aggregate simulation")
    parser.add_argument("--seed", type=int, default=DEFAULT_BASE_SEED, help="base seed for aggregate simulation")
    parser.add_argument("--sample-seed", type=int, default=DEFAULT_SAMPLE_SEED, help="seed for sample logged game")
    parser.add_argument(
        "--include-random-seat",
        type=int,
        default=-1,
        help="seat index (0-3) replaced with RandomLegal bot; -1 disables",
    )
    args = parser.parse_args()

    if args.include_random_seat >= NUM_PLAYERS:
        raise ValueError(f"--include-random-seat must be in [0,{NUM_PLAYERS - 1}] or -1")

    bot_classes: list[object] = list(DEFAULT_BOT_CLASSES)
    if args.include_random_seat >= 0:
        bot_classes[args.include_random_seat] = RandomLegalBot

    winner, final_state, log = simulate_game(seed=args.sample_seed, bots=bot_classes, log_enabled=True)
    print(f"Sample game seed={args.sample_seed} winner=P{winner}")
    print_sample_log(log)
    print_component_report(final_state)

    summary = simulate_many(n=args.n, base_seed=args.seed, bot_classes=bot_classes)
    print_summary(summary)


if __name__ == "__main__":
    main()
