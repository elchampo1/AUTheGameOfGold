#!/usr/bin/env python3
"""
Streamlit frontend for AU: The Gold Cycle.

Human controls seat P0; other seats remain bots.
The simulator backend is authoritative for legality and execution.
"""

from __future__ import annotations

import random
import time
from collections import Counter
from typing import Dict, List, Optional, Type

import pandas as pd
import streamlit as st

import au_gold_cycle_sim as simmod


st.set_page_config(page_title="AU: The Gold Cycle - Human vs Bots", layout="wide")


def inject_theme() -> None:
    st.markdown(
        """
        <style>
        :root {
            --au-bg: #121317;
            --au-panel: #1a1d24;
            --au-panel-2: #222733;
            --au-edge: #4f586b;
            --au-accent: #d3a85d;
            --au-gold: #f3c677;
            --au-ink: #e8ebf2;
            --au-muted: #aab2c5;
            --au-btn: #2a3242;
            --au-btn-hover: #36435a;
        }
        .stApp {
            background:
                radial-gradient(1200px 420px at 50% -140px, #1f2430 0%, var(--au-bg) 62%),
                linear-gradient(180deg, #141922 0%, #10131a 100%);
            color: var(--au-ink);
        }
        .block-container {
            padding-top: 1.25rem;
            padding-left: 1.1rem;
            padding-right: 0.45rem;
            padding-bottom: 1.2rem;
        }
        [data-testid="stAppViewContainer"] {
            overflow-x: hidden;
        }
        .board-title {
            font-family: Georgia, "Times New Roman", serif;
            font-size: 2.1rem;
            font-weight: 700;
            letter-spacing: 0.03em;
            color: var(--au-gold);
            margin-bottom: 0.15rem;
            text-shadow: 0 1px 0 #000;
        }
        .board-subtitle {
            font-family: Georgia, "Times New Roman", serif;
            color: var(--au-muted);
            margin-bottom: 0.9rem;
        }
        .section-title {
            font-family: Georgia, "Times New Roman", serif;
            font-size: 1.15rem;
            font-weight: 700;
            color: var(--au-accent);
            margin: 0.4rem 0 0.55rem 0;
            letter-spacing: 0.02em;
        }
        .action-note {
            color: var(--au-muted);
            font-size: 0.88rem;
            margin-top: -0.15rem;
            margin-bottom: 0.35rem;
        }
        .legal-pill {
            display: inline-block;
            border: 1px solid var(--au-edge);
            background: var(--au-panel-2);
            color: #dde4f5;
            padding: 0.12rem 0.5rem;
            border-radius: 999px;
            font-size: 0.78rem;
            margin: 0.08rem 0.25rem 0.08rem 0;
        }
        div[data-testid="stVerticalBlock"] > div[data-testid="stVerticalBlockBorderWrapper"] > div {
            background: linear-gradient(180deg, rgba(38,44,58,0.72), rgba(24,28,37,0.75));
            border: 1px solid var(--au-edge);
            border-radius: 12px;
            padding: 0.65rem 0.75rem;
        }
        div[data-testid="stMetric"] {
            background: linear-gradient(180deg, #212734, #1a1f29);
            border: 1px solid #3e485d;
            border-radius: 10px;
            padding: 0.35rem 0.45rem;
        }
        .stButton > button {
            border-radius: 8px;
            border: 1px solid #55617a;
            background: linear-gradient(180deg, var(--au-btn) 0%, #1f2735 100%);
            color: #f0f4ff;
            font-weight: 600;
            padding: 0.5rem 0.75rem;
        }
        .stButton > button:hover {
            border-color: #8396bf;
            background: linear-gradient(180deg, var(--au-btn-hover) 0%, #2b3648 100%);
            color: #ffffff;
        }
        .stSelectbox label, .stMultiSelect label, .stNumberInput label, .stTextArea label {
            color: #cad3e8 !important;
            font-size: 0.86rem !important;
        }
        .stDataFrame, .stTextArea textarea, div[data-baseweb="select"] > div {
            border-radius: 8px !important;
        }
        div[data-baseweb="select"] > div {
            min-height: 2.45rem;
        }
        .stTextArea textarea {
            background: #121722 !important;
            color: #e7ebf8 !important;
        }
        div[data-testid="stSidebar"] {
            background: linear-gradient(180deg, #0f131b 0%, #0d1117 100%);
            border-right: 1px solid #2f3748;
        }
        div[data-testid="stMarkdownContainer"] p {
            color: inherit;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


class HumanBot(simmod.BaseBot):
    """UI-driven bot for P0. Actions/plans are pushed in via Streamlit state."""

    name = "Human"

    def __init__(self):
        super().__init__()
        self.pending_action: Optional[simmod.Action] = None
        self.pending_followup_actions: List[simmod.Action] = []
        self.pending_bank_plan: Dict[str, int] = {
            "borrow_tokens": 0,
            "borrow_gold_tokens": 0,
        }

    def pre_main_secondary(self, sim: simmod.Simulator, pid: int) -> None:
        return

    def post_main_secondary(self, sim: simmod.Simulator, pid: int) -> None:
        return

    def choose_main_action(
        self, sim: simmod.Simulator, pid: int, legal: List[simmod.Action]
    ) -> simmod.Action:
        if self.pending_action in legal:
            return self.pending_action  # selected in UI
        return legal[0]

    def choose_followup_action(
        self, sim: simmod.Simulator, pid: int, category: str, legal: List[simmod.Action], step_index: int
    ) -> Optional[simmod.Action]:
        if self.pending_followup_actions:
            act = self.pending_followup_actions.pop(0)
            if act in legal:
                return act
        return None

    def choose_bank_plan(self, sim: simmod.Simulator, pid: int) -> Dict[str, int]:
        return dict(self.pending_bank_plan)


def available_bot_classes() -> Dict[str, Type[simmod.BaseBot]]:
    names = [
        "BalancedBot",
        "BalancedBotV2",
        "MinerRefinerBot",
        "TraderBot",
        "CommerceFocusBot",
        "SmelterHoarderBot",
        "DerivativesSpeculatorBot",
        "CommerceBrokerBot",
        "BankYieldControllerBot",
        "RandomLegalBot",
    ]
    out: Dict[str, Type[simmod.BaseBot]] = {}
    for name in names:
        cls = getattr(simmod, name, None)
        if isinstance(cls, type) and issubclass(cls, simmod.BaseBot):
            out[name] = cls
    if not out:
        out["BalancedBot"] = simmod.BalancedBot
    return out


BOT_CLASS_MAP = available_bot_classes()
UPGRADE_ARCHETYPES = [
    simmod.UPGRADE_INDUSTRIALIST,
    simmod.UPGRADE_MERCHANT,
    simmod.UPGRADE_FINANCIER,
]
DISPLAY_PRICE_TRACK = list(simmod.TRACK_LEVELS)
BOT_TURN_DELAY_SEC = 2.0
EVENT_EFFECTS: Dict[str, str] = {
    "SETTLEMENT DAY!": "Settle all open futures at current spot.",
    "INTEREST & YIELD DUE!": "Players pay debt interest (phase rate).",
    "MARGIN CALL!": "All players pay $50 per open futures contract.",
}


def ensure_state() -> None:
    ss = st.session_state
    ss.setdefault("sim", None)
    ss.setdefault("human_bot", None)
    ss.setdefault("human_pid", 0)
    ss.setdefault("round_in_progress", False)
    ss.setdefault("round_first_pid", 0)
    ss.setdefault("turn_offset", 0)
    ss.setdefault("awaiting_human", False)
    ss.setdefault("human_turn_initialized", False)
    ss.setdefault("human_main_taken", False)
    ss.setdefault("human_main_category", "")
    ss.setdefault("bonus_category", None)
    ss.setdefault("bonus_remaining", 0)
    ss.setdefault("bonus_used", 0)
    ss.setdefault("game_over", False)
    ss.setdefault("final_results", None)
    ss.setdefault("ui_error", "")
    ss.setdefault("last_bot_action", "")
    ss.setdefault("current_seed", None)


def current_turn_pid() -> Optional[int]:
    ss = st.session_state
    if not ss.sim or not ss.round_in_progress:
        return None
    if ss.turn_offset >= simmod.NUM_PLAYERS:
        return None
    return (ss.round_first_pid + ss.turn_offset) % simmod.NUM_PLAYERS


def is_human_turn() -> bool:
    ss = st.session_state
    return bool(ss.awaiting_human and current_turn_pid() == ss.human_pid)


def upgrade_count(sim: simmod.Simulator, p: simmod.PlayerState, upgrade: str) -> int:
    if hasattr(sim, "upgrade_count"):
        return int(sim.upgrade_count(p, upgrade))
    return int(p.upgrades.get(upgrade, 0))


def upgrade_supply_remaining(sim: simmod.Simulator, upgrade: str) -> int:
    if hasattr(sim, "upgrade_supply_remaining"):
        return int(sim.upgrade_supply_remaining(upgrade))
    return int(sim.s.upgrade_supply.get(upgrade, 0))


def validate_after_ui_action(context: str) -> None:
    sim = st.session_state.sim
    if sim is not None:
        sim.validate_state(context)


def start_new_game(seed: int, bot_names_p1_p3: List[str]) -> None:
    bots: List[simmod.BaseBot] = [HumanBot()]
    for name in bot_names_p1_p3:
        cls = BOT_CLASS_MAP.get(name, simmod.BalancedBot)
        bots.append(cls())
    while len(bots) < simmod.NUM_PLAYERS:
        bots.append(simmod.BalancedBot())
    bots = bots[: simmod.NUM_PLAYERS]

    sim = simmod.Simulator(rng=random.Random(seed), bots=bots, log_enabled=True)

    ss = st.session_state
    ss.sim = sim
    ss.human_bot = bots[0]
    ss.human_pid = 0
    ss.round_in_progress = False
    ss.round_first_pid = 0
    ss.turn_offset = 0
    ss.awaiting_human = False
    ss.human_turn_initialized = False
    ss.human_main_taken = False
    ss.human_main_category = ""
    ss.bonus_category = None
    ss.bonus_remaining = 0
    ss.bonus_used = 0
    ss.game_over = False
    ss.final_results = None
    ss.ui_error = ""
    ss.last_bot_action = ""
    ss.current_seed = int(seed)


def finalize_game() -> None:
    ss = st.session_state
    sim: simmod.Simulator = ss.sim
    if sim is None or ss.game_over:
        return
    sim.maybe_force_final_futures_settlement()
    nws = [sim.net_worth(i) for i in range(simmod.NUM_PLAYERS)]
    winner = max(range(simmod.NUM_PLAYERS), key=lambda i: nws[i])
    ss.final_results = {"winner": winner, "net_worths": nws}
    ss.game_over = True
    ss.awaiting_human = False
    ss.round_in_progress = False
    ss.human_turn_initialized = False
    ss.human_main_taken = False
    ss.human_main_category = ""
    ss.bonus_category = None
    ss.bonus_remaining = 0
    ss.bonus_used = 0


def begin_human_turn() -> None:
    ss = st.session_state
    sim: simmod.Simulator = ss.sim
    pid = ss.human_pid
    p = sim.s.players[pid]

    if p.eliminated:
        sim.s.log(f"  P{pid} Human is eliminated; turn skipped")
        ss.human_turn_initialized = True
        ss.human_main_taken = True
        return

    p.bought_upgrade_types_turn.clear()
    p.infrastructure_sale_used_turn = False
    sim.s.log(
        f"  P{pid} {p.bot_name} turn start | cash={p.cash} gold={p.gold_hand} "
        f"coll_gold={p.collateral_gold} coll_cash={getattr(p, 'collateral_cash', 0)} "
        f"ore={len(p.ore_hand)} debt={p.total_debt_tokens()} "
        f"L={p.futures_long} S={p.futures_short} spot={sim.spot_price()}"
    )

    if p.free_futures_long_tokens > 0:
        try:
            sim.bots[pid].handle_free_long_tokens(sim, pid)
        except simmod.IllegalActionError as e:
            sim.record_illegal_block(pid, str(e))

    human_bot: HumanBot = ss.human_bot
    human_bot.pending_followup_actions = []
    ss.human_turn_initialized = True
    ss.human_main_taken = False
    ss.human_main_category = ""
    ss.bonus_category = None
    ss.bonus_remaining = 0
    ss.bonus_used = 0
    validate_after_ui_action("begin_human_turn")


def end_round_cleanup() -> None:
    ss = st.session_state
    sim: simmod.Simulator = ss.sim
    sim.resolve_end_of_round_payouts()
    for p in sim.s.players:
        p.free_upgrade_tokens = 0
        p.free_futures_long_tokens = 0
    sim.validate_state(f"end round {sim.s.round_index + 1}")
    sim.s.round_index += 1
    ss.round_in_progress = False
    ss.awaiting_human = False
    ss.human_turn_initialized = False
    ss.human_main_taken = False
    ss.human_main_category = ""
    ss.bonus_category = None
    ss.bonus_remaining = 0
    ss.bonus_used = 0


def refresh_human_bonus_state(sim: simmod.Simulator, pid: int) -> None:
    ss = st.session_state
    if not ss.human_main_taken:
        ss.human_main_category = ""
        ss.bonus_category = None
        ss.bonus_remaining = 0
        ss.bonus_used = 0
        return

    category = str(ss.human_main_category or "")
    if not category:
        ss.bonus_category = None
        ss.bonus_remaining = 0
        ss.bonus_used = 0
        return

    total_bonus = int(category_bonus_count(sim, pid, category))
    used = max(0, int(ss.bonus_used))
    remaining = max(0, total_bonus - used)
    ss.bonus_remaining = remaining
    ss.bonus_category = category if remaining > 0 else None


def step_bots_until_human() -> None:
    ss = st.session_state
    sim: simmod.Simulator = ss.sim
    if sim is None or ss.game_over:
        return

    while True:
        if sim.s.round_index >= simmod.ROUND_TOTAL:
            finalize_game()
            return

        if not ss.round_in_progress:
            sim.maybe_apply_mania_bear_trigger()
            if sim.s.round_index >= simmod.ROUND_TOTAL:
                finalize_game()
                return
            sim.resolve_round_events()
            sim.maybe_roll_market_die_round()
            ss.round_first_pid = sim.s.round_index % simmod.NUM_PLAYERS
            ss.turn_offset = 0
            ss.round_in_progress = True
            ss.awaiting_human = False
            ss.human_turn_initialized = False
            ss.human_main_taken = False
            ss.human_main_category = ""
            ss.bonus_category = None
            ss.bonus_remaining = 0
            ss.bonus_used = 0

        if ss.turn_offset >= simmod.NUM_PLAYERS:
            end_round_cleanup()
            continue

        pid = (ss.round_first_pid + ss.turn_offset) % simmod.NUM_PLAYERS
        sim.maybe_roll_market_die_turn(pid)
        if pid == ss.human_pid:
            ss.awaiting_human = True
            if not ss.human_turn_initialized:
                begin_human_turn()
            return

        pre_log_len = len(sim.s.logs)
        sim.run_turn(pid)
        new_lines = sim.s.logs[pre_log_len:]
        bot_main_lines = [line.strip() for line in new_lines if f"P{pid} MAIN " in line]
        if bot_main_lines:
            ss.last_bot_action = f"P{pid}: {bot_main_lines[-1]}"
        else:
            ss.last_bot_action = f"P{pid}: (no main action logged)"
        ss.turn_offset += 1
        time.sleep(BOT_TURN_DELAY_SEC)


def end_human_turn() -> bool:
    ss = st.session_state
    sim: simmod.Simulator = ss.sim
    if sim is None or not is_human_turn():
        return False

    pid = ss.human_pid
    p = sim.s.players[pid]
    if not ss.human_main_taken:
        legal = sim.legal_main_actions(pid)
        if legal:
            ss.ui_error = "Execute one legal main action before ending your turn."
            return False
        sim.apply_no_legal_main_penalty(pid, "no legal main action [human]")

    ss.turn_offset += 1
    ss.awaiting_human = False
    ss.human_turn_initialized = False
    ss.human_main_taken = False
    ss.human_main_category = ""
    ss.bonus_category = None
    ss.bonus_remaining = 0
    ss.bonus_used = 0
    validate_after_ui_action("end_human_turn")
    step_bots_until_human()
    return True


def execute_human_main(action: simmod.Action, category: Optional[str] = None) -> bool:
    ss = st.session_state
    sim: simmod.Simulator = ss.sim
    if sim is None or not is_human_turn():
        st.error("Not currently awaiting a human turn.")
        return False
    if ss.human_main_taken and int(ss.bonus_remaining) <= 0:
        st.error("Main action already taken this turn.")
        return False

    pid = ss.human_pid
    refresh_human_bonus_state(sim, pid)
    if int(ss.bonus_remaining) > 0 and ss.bonus_category:
        legal = [a for a in sim.legal_main_actions(pid) if sim.action_category(a.kind) == ss.bonus_category]
    else:
        legal = sim.legal_main_actions(pid)
    if action not in legal:
        st.error("Selected action is not legal right now.")
        return False

    human_bot: HumanBot = ss.human_bot
    human_bot.pending_action = action
    human_bot.pending_followup_actions = []
    try:
        if int(ss.bonus_remaining) > 0 and ss.bonus_category:
            # Execute one explicit bonus action in the locked category.
            human_bot.pending_followup_actions = [action]
            sim.execute_followup_actions(pid, str(ss.bonus_category), 1)
            ss.bonus_used = int(ss.bonus_used) + 1
            refresh_human_bonus_state(sim, pid)
        else:
            # Authoritative rules execution in simulator:
            sim.execute_main_action(pid, action)
            cat = category or sim.action_category(action.kind)
            ss.human_main_taken = True
            ss.human_main_category = cat
            ss.bonus_used = 0
            refresh_human_bonus_state(sim, pid)

        sim.validate_state("after human main action")
        return True
    except simmod.IllegalActionError as e:
        sim.record_illegal_block(pid, f"human main blocked: {e}")
        st.error(str(e))
        return False


def render_status_table(sim: simmod.Simulator) -> None:
    rows = []
    for p in sim.s.players:
        ore_comp = Counter(p.ore_hand)
        rows.append(
            {
                "Player": p.pid,
                "Bot": p.bot_name,
                "Cash": p.cash,
                "Net Worth": sim.net_worth(p.pid),
                "Spot Price": sim.spot_price(),
                "Gold In Hand": p.gold_hand,
                "Collateral Gold": p.collateral_gold,
                "Collateral Cash": getattr(p, "collateral_cash", 0),
                "Debt Tokens (Yellow)": p.yellow_debt_tokens(),
                "Debt Tokens (Red)": p.red_debt_tokens(),
                "Debt Tokens (Total)": p.total_debt_tokens(),
                "Futures Long": p.futures_long,
                "Futures Short": p.futures_short,
                "Ore Cards": len(p.ore_hand),
                "Ore Mix": ", ".join(f"{k}:{v}" for k, v in sorted(ore_comp.items())),
                "Industrialist Upgrades": upgrade_count(sim, p, simmod.UPGRADE_INDUSTRIALIST),
                "Merchant Upgrades": upgrade_count(sim, p, simmod.UPGRADE_MERCHANT),
                "Financier Upgrades": upgrade_count(sim, p, simmod.UPGRADE_FINANCIER),
                "Eliminated": p.eliminated,
            }
        )
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


def format_resource(key: str, qty: int) -> str:
    if key == "cash":
        return f"${qty}"
    if key == "gold":
        return f"{qty} Gold Bar{'s' if qty != 1 else ''}"
    if key == "diamond":
        return f"{qty} Diamond{'s' if qty != 1 else ''}"
    if key == "ore_any":
        return f"{qty} Ore Card{'s' if qty != 1 else ''}"
    return f"{qty} {key}"


def pretty_label(value: str) -> str:
    return value.replace("_", " ").title()


def action_to_code(a: simmod.Action) -> str:
    return f"{a.kind}|{a.qty}|{a.mode}"


def code_to_action(code: str) -> Optional[simmod.Action]:
    if not code or code == "NONE":
        return None
    parts = code.split("|", 2)
    if len(parts) != 3:
        return None
    kind, qty_s, mode = parts
    try:
        qty = int(qty_s)
    except ValueError:
        return None
    return simmod.Action(kind, qty, mode)


def action_code_label(code: str) -> str:
    a = code_to_action(code)
    if a is None:
        return "(None)"
    if a.kind == "FUTURES":
        return f"Futures {pretty_label(a.mode)} x{a.qty}"
    if a.kind in ("EXCHANGE_BUY", "EXCHANGE_SELL"):
        side = "Buy" if a.kind == "EXCHANGE_BUY" else "Sell"
        return f"Exchange {side} x{a.qty}"
    if a.kind == "REFINE":
        return f"Smelt x{a.qty}"
    if a.qty > 1:
        return f"{pretty_label(a.kind)} x{a.qty}"
    return pretty_label(a.kind)


def category_bonus_count(sim: simmod.Simulator, pid: int, category: str) -> int:
    p = sim.s.players[pid]
    if category == "PRODUCE":
        return int(sim.upgrade_count(p, simmod.UPGRADE_INDUSTRIALIST))
    if category == "TRADE":
        return int(sim.upgrade_count(p, simmod.UPGRADE_MERCHANT))
    if category == "FINANCE":
        return int(sim.upgrade_count(p, simmod.UPGRADE_FINANCIER))
    return 0


def collect_followup_actions(sim: simmod.Simulator, pid: int, category: str) -> List[simmod.Action]:
    legal_cat = [a for a in sim.legal_main_actions(pid) if sim.action_category(a.kind) == category]
    legal_codes = {action_to_code(a) for a in legal_cat}
    out: List[simmod.Action] = []
    bonus = category_bonus_count(sim, pid, category)
    for i in range(bonus):
        key = f"bonus_{category}_{i}"
        code = st.session_state.get(key, "NONE")
        if code == "NONE":
            continue
        if code not in legal_codes:
            continue
        act = code_to_action(code)
        if act is not None:
            out.append(act)
    return out


def format_contract_text(contract: simmod.CommerceContract) -> str:
    deliver = ", ".join(format_resource(k, q) for k, q in contract.inputs)
    receive = ", ".join(format_resource(k, q) for k, q in contract.outputs)
    title = contract.name.split(":", 1)[0].strip()
    return f"{title}. Deliver {deliver}. Receive {receive}."


def render_secondary_actions(sim: simmod.Simulator, pid: int) -> None:
    p = sim.s.players[pid]
    st.subheader("Secondary Actions")

    c1, c2, c3, c4 = st.columns(4)

    with c1:
        st.markdown("`Sell Ore Cards`")
        ore_labels = [f"[{i}] {card}" for i, card in enumerate(p.ore_hand)]
        selected_labels = st.multiselect("Ore to sell", ore_labels, key="sell_ore_labels")
        if st.button("Sell Selected Ore", key="sell_ore_btn"):
            cards = [label.split("] ", 1)[1] for label in selected_labels]
            if not cards:
                st.warning("Select at least one ore card.")
            else:
                try:
                    # UI calling simulator secondary action:
                    sim.sell_ore_cards(pid, cards)
                    validate_after_ui_action("after human sell_ore")
                    st.rerun()
                except simmod.IllegalActionError as e:
                    sim.record_illegal_block(pid, f"human sell ore blocked: {e}")
                    st.error(str(e))

    with c2:
        st.markdown("`Buy Upgrade`")
        buyable = [
            u
            for u in UPGRADE_ARCHETYPES
            if u not in p.bought_upgrade_types_turn and upgrade_supply_remaining(sim, u) > 0
        ]
        if buyable:
            choice = st.selectbox("Upgrade", buyable, format_func=pretty_label, key="buy_upgrade_choice")
            if st.button("Buy Upgrade", key="buy_upgrade_btn"):
                try:
                    # UI calling simulator secondary action:
                    sim.buy_upgrade(pid, choice, free=False)
                    validate_after_ui_action("after human buy_upgrade")
                    st.rerun()
                except simmod.IllegalActionError as e:
                    sim.record_illegal_block(pid, f"human buy upgrade blocked: {e}")
                    st.error(str(e))
        else:
            st.caption("No upgrade currently buyable (supply/type/turn constraints).")

    with c3:
        st.markdown("`Repay Debt`")
        if p.total_debt_tokens() <= 0:
            st.caption("No debt tokens to repay.")
        else:
            repay_mode = st.selectbox(
                "Mode",
                ["yellow", "red"],
                format_func=pretty_label,
                key="secondary_repay_mode",
            )
            if repay_mode == "yellow":
                max_repay = min(p.yellow_debt_tokens(), p.cash // simmod.DEBT_PRINCIPAL)
            else:
                max_repay = min(p.red_debt_tokens(), p.gold_hand)
            repay_tokens = st.number_input(
                "Repay Tokens",
                min_value=0,
                max_value=max(0, int(max_repay)),
                value=0,
                step=1,
                key="secondary_repay_tokens",
            )
            if st.button("Repay Debt", key="secondary_repay_btn"):
                if int(repay_tokens) <= 0:
                    st.warning("Choose at least 1 token to repay.")
                else:
                    try:
                        sim.repay_debt_secondary(pid, int(repay_tokens), mode=repay_mode)
                        validate_after_ui_action("after human repay debt")
                        st.rerun()
                    except simmod.IllegalActionError as e:
                        sim.record_illegal_block(pid, f"human repay debt blocked: {e}")
                        st.error(str(e))

    with c4:
        st.markdown("`Emergency Borrow`")
        emergency_mode = st.selectbox(
            "Mode",
            ["yellow", "red"],
            format_func=pretty_label,
            key="secondary_emergency_mode",
        )
        if emergency_mode == "yellow":
            max_tokens = min(
                int(p.gold_hand),
                int(sim.cash_bank_remaining() // simmod.EMERGENCY_BORROW_YELLOW_CASH)
                if simmod.EMERGENCY_BORROW_YELLOW_CASH > 0
                else int(p.gold_hand),
            )
            qty_label = "Yellow Tokens (Deposit Gold)"
        else:
            max_tokens = min(
                int(p.cash // simmod.EMERGENCY_BORROW_RED_CASH_COST)
                if simmod.EMERGENCY_BORROW_RED_CASH_COST > 0
                else 0,
                int(sim.s.gold_supply_remaining),
            )
            qty_label = "Red Tokens (Pay Cash)"
        qty = st.number_input(
            qty_label,
            min_value=0,
            max_value=max(0, int(max_tokens)),
            value=0,
            step=1,
            key="secondary_emergency_qty",
        )
        if emergency_mode == "yellow":
            st.caption(
                f"Per token: deposit 1 Gold, receive ${simmod.EMERGENCY_BORROW_YELLOW_CASH}. "
                f"Repay at ${simmod.DEBT_PRINCIPAL}."
            )
        else:
            st.caption(
                f"Per token: pay ${simmod.EMERGENCY_BORROW_RED_CASH_COST}, receive 1 Gold. "
                f"Repay 1 Gold to receive ${simmod.DEBT_PRINCIPAL}."
            )
        if st.button("Emergency Borrow", key="secondary_emergency_btn"):
            if int(qty) <= 0:
                st.warning("Choose at least 1 token.")
            else:
                try:
                    sim.emergency_borrow_secondary(pid, int(qty), mode=emergency_mode)
                    validate_after_ui_action("after human emergency borrow")
                    st.rerun()
                except simmod.IllegalActionError as e:
                    sim.record_illegal_block(pid, f"human emergency borrow blocked: {e}")
                    st.error(str(e))


def render_human_holdings(sim: simmod.Simulator, pid: int) -> None:
    p = sim.s.players[pid]
    st.markdown("**Your Holdings**")
    cols = st.columns(6)
    cols[0].metric("Cash", f"${p.cash:,}")
    cols[1].metric("Gold Bars", int(p.gold_hand))
    cols[2].metric("Yellow Tokens", int(p.yellow_debt_tokens()))
    cols[3].metric("Red Tokens", int(p.red_debt_tokens()))
    cols[4].metric("Futures", f"L {p.futures_long} / S {p.futures_short}")
    cols[5].metric("Ore", len(p.ore_hand))


def render_main_actions(sim: simmod.Simulator, pid: int) -> None:
    st.markdown('<div class="section-title">Choose Your Main Action</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="action-note">Take one main action each turn. '
        "Upgrades can grant bonus category actions. Secondary actions can be taken before/after.</div>",
        unsafe_allow_html=True,
    )

    ss = st.session_state
    refresh_human_bonus_state(sim, pid)
    bonus_mode = int(ss.bonus_remaining) > 0 and bool(ss.bonus_category)
    if bonus_mode:
        legal = [a for a in sim.legal_main_actions(pid) if sim.action_category(a.kind) == ss.bonus_category]
    else:
        legal = sim.legal_main_actions(pid)
    if not legal:
        if bonus_mode:
            ss.bonus_remaining = 0
            ss.bonus_category = None
            st.info("No legal bonus action available in this category.")
            return
        st.warning("No legal main action available.")
        return

    legal_pills = "".join(f'<span class="legal-pill">{pretty_label(a.kind)}</span>' for a in legal)
    if legal_pills:
        st.markdown(legal_pills, unsafe_allow_html=True)

    if ss.human_main_taken and not bonus_mode:
        st.success("Main action complete. You may still do secondary actions, then end turn.")
        return

    if bonus_mode:
        st.info(
            f"Bonus {pretty_label(str(ss.bonus_category))} actions available: {int(ss.bonus_remaining)}. "
            "Take one now, or end turn to skip."
        )

    p = sim.s.players[pid]
    mine_legal = any(a.kind == "MINE" for a in legal)
    allowed_category = str(ss.bonus_category) if bonus_mode else ""

    with st.container(border=True):
        st.markdown("### 🏭 Produce")
        st.caption("Mine ore and smelt ore into gold bars.")
        produce_locked_out = bonus_mode and allowed_category != "PRODUCE"
        if produce_locked_out:
            st.caption("Locked: current bonus category is not Produce.")
        produce_cols = st.columns(2)
        with produce_cols[0]:
            with st.container(border=True):
                st.markdown("#### ⛏️ MINE")
                st.caption("Draw ore cards.")
                mine_clicked = st.button(
                    "Execute Mine",
                    key="main_mine_btn",
                    disabled=(not mine_legal) or produce_locked_out,
                    use_container_width=True,
                )
                if mine_clicked and execute_human_main(simmod.Action("MINE", 1), category="PRODUCE"):
                    st.rerun()
        with produce_cols[1]:
            with st.container(border=True):
                st.markdown("#### 🔥 SMELT")
                st.caption("Smelt selected ore cards into gold.")
                refine_qtys = sorted(a.qty for a in legal if a.kind == "REFINE")
                if refine_qtys:
                    refinable = []
                    for idx, card in enumerate(p.ore_hand):
                        if simmod.ORE_CARD_DEFS.get(card, {}).get("refinable", False):
                            cost = sim.smelt_cost(card)
                            refinable.append((idx, card, cost))
                    refine_labels = [f"[{idx}] {card} (cost ${cost})" for idx, card, cost in refinable]
                    label_to_idx = {label: idx for label, (idx, _c, _k) in zip(refine_labels, refinable)}
                    max_qty = max(refine_qtys)
                    selected_refine = st.multiselect(
                        f"Smelt Selected Ore Cards (Choose {min(refine_qtys)} to {max_qty})",
                        refine_labels,
                        key="main_refine_cards",
                    )
                    selected_qty = len(selected_refine)
                    if selected_qty > 0 and selected_qty not in refine_qtys:
                        st.caption(f"Selected {selected_qty}; legal quantities this turn: {refine_qtys}")
                    if st.button("Execute Smelt", key="main_refine_btn", use_container_width=True):
                        if produce_locked_out:
                            st.error("Bonus action is locked to another category.")
                            return
                        if selected_qty <= 0:
                            st.error("Select at least one smeltable ore card.")
                        elif selected_qty not in refine_qtys:
                            st.error(f"Selected quantity {selected_qty} is not legal this turn.")
                        else:
                            try:
                                selected_indices = [label_to_idx[label] for label in selected_refine]
                                sim.execute_refine_selected(pid, selected_indices)
                                sim.validate_state("after human selected refine")
                                if bonus_mode:
                                    ss.bonus_used = int(ss.bonus_used) + 1
                                    refresh_human_bonus_state(sim, pid)
                                else:
                                    ss.human_main_taken = True
                                    ss.human_main_category = "PRODUCE"
                                    ss.bonus_used = 0
                                    refresh_human_bonus_state(sim, pid)
                                st.rerun()
                            except simmod.IllegalActionError as e:
                                sim.record_illegal_block(pid, f"human selected refine blocked: {e}")
                                st.error(str(e))
                else:
                    st.caption("SMELT not legal this turn.")

    with st.container(border=True):
        st.markdown("### 🧭 Trade")
        st.caption("Exchange gold and fulfill commerce contracts.")
        trade_locked_out = bonus_mode and allowed_category != "TRADE"
        if trade_locked_out:
            st.caption("Locked: current bonus category is not Trade.")
        trade_cols = st.columns(2)
        with trade_cols[0]:
            with st.container(border=True):
                st.markdown("#### 🏛️ EXCHANGE")
                st.caption("Buy and sell gold from one panel (no exchange fees).")
                ex_cols = st.columns(2)
                xbuy_qtys = sorted(a.qty for a in legal if a.kind == "EXCHANGE_BUY")
                xsell_qtys = sorted(a.qty for a in legal if a.kind == "EXCHANGE_SELL")
                with ex_cols[0]:
                    st.markdown("**Buy**")
                    if xbuy_qtys:
                        bq = st.selectbox("Buy Qty", xbuy_qtys, key="main_xbuy_qty")
                        buy_clicked = st.button("Execute Buy", key="main_xbuy_btn", use_container_width=True)
                        if buy_clicked and execute_human_main(
                            simmod.Action("EXCHANGE_BUY", int(bq)), category="TRADE"
                        ):
                            st.rerun()
                    else:
                        st.caption("No legal BUY.")
                with ex_cols[1]:
                    st.markdown("**Sell**")
                    if xsell_qtys:
                        sq = st.selectbox("Sell Qty", xsell_qtys, key="main_xsell_qty")
                        sell_clicked = st.button("Execute Sell", key="main_xsell_btn", use_container_width=True)
                        if sell_clicked and execute_human_main(
                            simmod.Action("EXCHANGE_SELL", int(sq)), category="TRADE"
                        ):
                            st.rerun()
                    else:
                        st.caption("No legal SELL.")
        with trade_cols[1]:
            with st.container(border=True):
                st.markdown("#### 🤝 COMMERCE")
                st.caption("Fulfill contracts from the commerce pile.")
                commerce_legal = any(a.kind == "COMMERCE" for a in legal)
                commerce_clicked = st.button(
                    "Execute Commerce",
                    key="main_commerce_btn",
                    disabled=(not commerce_legal) or trade_locked_out,
                    use_container_width=True,
                )
                if commerce_clicked and execute_human_main(simmod.Action("COMMERCE", 1), category="TRADE"):
                    st.rerun()

    with st.container(border=True):
        st.markdown("### 💼 Finance")
        st.caption("Manage futures positions and bank operations.")
        finance_locked_out = bonus_mode and allowed_category != "FINANCE"
        if finance_locked_out:
            st.caption("Locked: current bonus category is not Finance.")
        finance_cols = st.columns(2)
        with finance_cols[0]:
            with st.container(border=True):
                st.markdown("#### 📈 FUTURES")
                st.caption("Open/close long or short futures.")
                futures_actions = [a for a in legal if a.kind == "FUTURES"]
                if futures_actions:
                    mode_options = sorted({a.mode for a in futures_actions})
                    selected_mode_label = st.selectbox(
                        "Mode",
                        [pretty_label(m) for m in mode_options],
                        key="main_futures_mode",
                    )
                    mode_label_to_raw = {pretty_label(m): m for m in mode_options}
                    mode = mode_label_to_raw[selected_mode_label]
                    qty_options = sorted(a.qty for a in futures_actions if a.mode == mode)
                    fq = st.selectbox("Qty", qty_options, key="main_futures_qty")
                    futures_clicked = st.button("Execute Futures", key="main_futures_btn", use_container_width=True)
                    if futures_clicked and execute_human_main(
                        simmod.Action("FUTURES", int(fq), mode), category="FINANCE"
                    ):
                        st.rerun()
                else:
                    st.caption("No legal FUTURES action.")
        with finance_cols[1]:
            with st.container(border=True):
                st.markdown("#### 🏦 BANK")
                st.caption("Yellow debt: post gold -> receive cash. Red debt: post cash -> receive gold.")
                if any(a.kind == "BANK" for a in legal):
                    cols = st.columns(2)
                    with cols[0]:
                        b = st.number_input("Yellow Debt Tokens", min_value=0, value=0, step=1, key="bank_b")
                    with cols[1]:
                        bg = st.number_input("Red Debt Tokens", min_value=0, value=0, step=1, key="bank_bg")
                    st.caption("In one BANK action, choose Yellow or Red (not both).")
                    run_bank = st.button("Execute Bank", key="main_bank_btn", use_container_width=True)
                    if run_bank:
                        human_bot: HumanBot = st.session_state.human_bot
                        human_bot.pending_bank_plan = {
                            "borrow_tokens": int(b),
                            "borrow_gold_tokens": int(bg),
                        }
                        if execute_human_main(simmod.Action("BANK", 1), category="FINANCE"):
                            st.rerun()
                else:
                    st.caption("No legal BANK action this turn.")


def render_top_summary(sim: simmod.Simulator) -> None:
    ss = st.session_state
    current_round = min(sim.s.round_index + 1, simmod.ROUND_TOTAL)
    phase = sim.s.phase()
    event_name = sim.s.current_event or "(not revealed yet)"
    spot = sim.spot_price()

    st.subheader("Price Track")
    price_cols = st.columns(len(DISPLAY_PRICE_TRACK))
    if len(DISPLAY_PRICE_TRACK) == len(simmod.TRACK_LEVELS):
        marker_idx = max(0, min(len(DISPLAY_PRICE_TRACK) - 1, int(sim.s.spot_idx)))
    else:
        nearest = min(range(len(DISPLAY_PRICE_TRACK)), key=lambda i: abs(DISPLAY_PRICE_TRACK[i] - spot))
        marker_idx = nearest
    for i, col in enumerate(price_cols):
        marker = "⬤" if i == marker_idx else "·"
        col.markdown(f"**{DISPLAY_PRICE_TRACK[i]}**")
        col.caption(marker)

    st.subheader("Game State")
    c = st.columns(8)
    c[0].metric("Round", f"{current_round}/{simmod.ROUND_TOTAL}")
    c[1].metric("Phase", phase)
    c[2].metric("Spot", spot)
    c[3].metric("Gold Supply", sim.s.gold_supply_remaining)
    c[4].metric("Futures Cards", sim.s.futures_cards_remaining)
    c[5].metric("Ore Deck", len(sim.s.ore_deck))
    c[6].metric("Commerce Pile", len(sim.s.commerce_pile))
    c[7].metric("Turn", ss.turn_offset + 1 if ss.round_in_progress else 0)

    st.markdown("**Current Event**")
    if event_name == "(not revealed yet)":
        st.info("(not revealed yet)")
    else:
        event_names = [name.strip() for name in event_name.split("|") if name.strip()]
        if not event_names:
            event_names = [event_name]
        lines = []
        for name in event_names:
            effect = EVENT_EFFECTS.get(name)
            if effect is None:
                effect = "Commerce contract card revealed and added to the commerce pile."
            lines.append(f"{name}\n{effect}")
        st.info("\n\n".join(lines))

    st.markdown("**Top Commerce**")
    if sim.s.commerce_pile:
        st.info(format_contract_text(sim.s.commerce_pile[0]))
    else:
        st.info("No commerce contracts available.")

    last_bot_action = st.session_state.get("last_bot_action", "")
    if last_bot_action:
        st.markdown("**Latest Bot Main Action**")
        st.success(last_bot_action)


def render_scoreboard(sim: simmod.Simulator) -> None:
    st.markdown('<div class="section-title">Scoreboard</div>', unsafe_allow_html=True)
    cols = st.columns(simmod.NUM_PLAYERS)
    for i, col in enumerate(cols):
        p = sim.s.players[i]
        nw = sim.net_worth(i)
        gold_held = p.gold_hand + p.collateral_gold
        with col:
            with st.container(border=True):
                st.markdown(f"**P{i} - {p.bot_name}**")
                st.metric("Net Worth", f"${nw:,}")
                st.caption(
                    f"Cash ${p.cash:,} | Gold {gold_held} | Debt {p.total_debt_tokens()}"
                )


def main() -> None:
    ensure_state()
    inject_theme()
    st.markdown('<div class="board-title">AU: The Gold Cycle</div>', unsafe_allow_html=True)
    st.markdown('<div class="board-subtitle">Human (P0) vs Bots</div>', unsafe_allow_html=True)

    with st.sidebar:
        st.header("New Game")
        seed = st.number_input("Seed", value=20260224, step=1, format="%d")
        randomize_each_game = st.checkbox("Randomize seed each New Game", value=True)

        bot_names = list(BOT_CLASS_MAP.keys())
        default_bot_name = "BalancedBotV2" if "BalancedBotV2" in bot_names else "BalancedBot"
        defaults = [default_bot_name] * max(0, simmod.NUM_PLAYERS - 1)
        chosen = []
        for seat in range(1, simmod.NUM_PLAYERS):
            default_name = defaults[seat - 1] if (seat - 1) < len(defaults) else bot_names[0]
            idx = bot_names.index(default_name) if default_name in bot_names else 0
            chosen.append(
                st.selectbox(f"P{seat} bot", bot_names, index=idx, key=f"seat_bot_{seat}")
            )

        if st.button("Start New Game", use_container_width=True):
            if randomize_each_game:
                start_seed = random.SystemRandom().randint(1, 2_147_483_647)
            else:
                start_seed = int(seed)
            start_new_game(start_seed, chosen)
            st.rerun()

        if st.session_state.current_seed is not None:
            st.caption(f"Current game seed: {st.session_state.current_seed}")

        st.divider()
        if st.button("Step Bots Until Human", use_container_width=True, disabled=(st.session_state.sim is None or st.session_state.game_over)):
            step_bots_until_human()
            st.rerun()
        st.caption("Auto-plays bot turns and pauses at the next Human (P0) decision point.")

    sim: simmod.Simulator = st.session_state.sim
    if sim is None:
        st.info("Start a new game from the sidebar.")
        return

    if st.session_state.ui_error:
        st.error(st.session_state.ui_error)
        st.session_state.ui_error = ""

    render_top_summary(sim)
    render_scoreboard(sim)
    if not st.session_state.game_over:
        render_human_holdings(sim, st.session_state.human_pid)

    if st.session_state.game_over:
        st.success("Game Over")
        fr = st.session_state.final_results or {}
        winner = fr.get("winner", None)
        if winner is not None:
            st.markdown(f"**Winner: P{winner} ({sim.s.players[winner].bot_name})**")
        rows = []
        nws = fr.get("net_worths", [])
        for p in sim.s.players:
            nw = nws[p.pid] if p.pid < len(nws) else sim.net_worth(p.pid)
            rows.append(
                {
                    "Player": p.pid,
                    "Bot": p.bot_name,
                    "Net Worth": nw,
                    "Cash": p.cash,
                    "Gold Total": p.gold_hand + p.collateral_gold,
                    "Debt Total": p.total_debt_tokens(),
                    "Eliminated": p.eliminated,
                }
            )
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    else:
        pid = current_turn_pid()
        if is_human_turn():
            hp = sim.s.players[st.session_state.human_pid]
            if hp.eliminated:
                st.warning("P0 is eliminated. End turn to continue bots.")
            else:
                st.info("Human turn: take any number of secondary actions, then exactly one main action.")
                render_main_actions(sim, st.session_state.human_pid)
                render_secondary_actions(sim, st.session_state.human_pid)

            if st.button("End Human Turn", key="end_human_turn_btn", use_container_width=True):
                if end_human_turn():
                    st.rerun()
        else:
            if pid is None:
                st.info("Round not initialized. Use 'Step Bots Until Human'.")
            else:
                st.info(f"Awaiting bot progression (current pid: P{pid}). Click 'Step Bots Until Human'.")

    st.subheader("Players")
    render_status_table(sim)

    st.subheader("Game Log")
    st.text_area("Log", value="\n".join(sim.s.logs[-300:]), height=360)


if __name__ == "__main__":
    main()
