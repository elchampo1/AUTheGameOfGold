#!/usr/bin/env python3
"""
Streamlit frontend for AU: Gold Rush.

Human seat is selectable (P0-P3). Backend simulator is authoritative for legality/execution.
"""

from __future__ import annotations

import json
import random
import time
from collections import Counter
from typing import Dict, List, Optional, Type

import pandas as pd
import streamlit as st

import au_gold_rush_sim as simmod


st.set_page_config(page_title="AU: Gold Rush - Human vs Bots", layout="wide")


def inject_theme() -> None:
    st.markdown(
        """
        <style>
        :root {
            --au-bg: #111318;
            --au-panel: #191d26;
            --au-panel2: #232937;
            --au-edge: #4e5972;
            --au-text: #e8ecf5;
            --au-muted: #a9b2c8;
            --au-gold: #e0b56a;
        }
        .stApp {
            background:
                radial-gradient(1000px 380px at 50% -130px, #242a37 0%, var(--au-bg) 62%),
                linear-gradient(180deg, #151922 0%, #10131a 100%);
            color: var(--au-text);
        }
        .block-container {
            padding-top: 1.25rem;
            padding-left: 1.1rem;
            padding-right: 0.55rem;
            padding-bottom: 1.2rem;
        }
        [data-testid="stAppViewContainer"] { overflow-x: hidden; }
        .title {
            font-family: Georgia, "Times New Roman", serif;
            font-size: 2.0rem;
            font-weight: 700;
            color: var(--au-gold);
            margin-bottom: 0.15rem;
        }
        .subtitle {
            font-family: Georgia, "Times New Roman", serif;
            color: var(--au-muted);
            margin-bottom: 0.95rem;
        }
        .section-title {
            font-family: Georgia, "Times New Roman", serif;
            font-size: 1.1rem;
            font-weight: 700;
            color: var(--au-gold);
            margin: 0.3rem 0 0.55rem 0;
        }
        .legal-pill {
            display: inline-block;
            border: 1px solid var(--au-edge);
            background: var(--au-panel2);
            color: #dbe5fb;
            padding: 0.12rem 0.48rem;
            border-radius: 999px;
            font-size: 0.78rem;
            margin: 0.07rem 0.22rem 0.07rem 0;
        }
        div[data-testid="stVerticalBlock"] > div[data-testid="stVerticalBlockBorderWrapper"] > div {
            background: linear-gradient(180deg, rgba(39,45,60,0.70), rgba(24,28,37,0.74));
            border: 1px solid var(--au-edge);
            border-radius: 12px;
            padding: 0.66rem 0.76rem;
        }
        div[data-testid="stMetric"] {
            background: linear-gradient(180deg, #222938, #1a1f2b);
            border: 1px solid #404c64;
            border-radius: 10px;
            padding: 0.35rem 0.45rem;
        }
        .stButton > button {
            border-radius: 8px;
            border: 1px solid #5a6885;
            background: linear-gradient(180deg, #2a3345 0%, #202838 100%);
            color: #eef3ff;
            font-weight: 600;
            padding: 0.48rem 0.72rem;
        }
        .stButton > button:hover {
            border-color: #8ca1cc;
            background: linear-gradient(180deg, #36435b 0%, #2b364a 100%);
        }
        .stTextArea textarea {
            background: #121722 !important;
            color: #e7ebf8 !important;
            border-radius: 8px !important;
        }
        .stSelectbox label, .stMultiSelect label, .stNumberInput label, .stTextArea label {
            color: #c9d3ea !important;
            font-size: 0.86rem !important;
        }
        div[data-testid="stSidebar"] {
            background: linear-gradient(180deg, #0f131b 0%, #0c1118 100%);
            border-right: 1px solid #2e384b;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


class HumanBot(simmod.BaseBot):
    name = "Human"

    def __init__(self):
        super().__init__()
        self.pending_action: Optional[simmod.Action] = None
        self.pending_followup_actions: List[simmod.Action] = []

    def pre_main_secondary(self, sim: simmod.Simulator, pid: int) -> None:
        return

    def post_main_secondary(self, sim: simmod.Simulator, pid: int) -> None:
        return

    def choose_main_action(
        self, sim: simmod.Simulator, pid: int, legal: List[simmod.Action]
    ) -> simmod.Action:
        if self.pending_action in legal:
            return self.pending_action
        return legal[0]

    def choose_followup_action(
        self, sim: simmod.Simulator, pid: int, category: str, legal: List[simmod.Action], step_index: int
    ) -> Optional[simmod.Action]:
        if self.pending_followup_actions:
            act = self.pending_followup_actions.pop(0)
            if act in legal:
                return act
        return None


def available_bot_classes() -> Dict[str, Type[simmod.BaseBot]]:
    out: Dict[str, Type[simmod.BaseBot]] = {}
    reg = getattr(simmod, "BOT_REGISTRY", {})
    if isinstance(reg, dict):
        for bot_id, cls in reg.items():
            if isinstance(cls, type) and issubclass(cls, simmod.BaseBot):
                out[str(bot_id)] = cls
    if not out:
        out["Balanced"] = simmod.BalancedBot
    return out


BOT_CLASS_MAP = available_bot_classes()
BOT_IDS = sorted(BOT_CLASS_MAP.keys())
BOT_PRESETS = {
    "All UpgradeROI": {"default": "UpgradeROI"},
    "All Balanced": {"default": "Balanced"},
    "3x UpgradeROI + ScarcityRegime": {"default": "UpgradeROI", "special": "ScarcityRegime"},
    "3x UpgradeROI + UpgradeROI_v4": {"default": "UpgradeROI", "special": "UpgradeROI_v4"},
}
UPGRADE_TYPES = [simmod.UPGRADE_INDUSTRIALIST, simmod.UPGRADE_MERCHANT]
DISPLAY_PRICE_TRACK = list(simmod.TRACK_LEVELS)
BOT_TURN_DELAY_SEC = 2.0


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
    ss.setdefault("aggregate_result", None)
    ss.setdefault("aggregate_lineup", None)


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


def pretty_label(value: str) -> str:
    return value.replace("_", " ").title()


def _fallback_bot_id(preferred: str) -> str:
    if preferred in BOT_CLASS_MAP:
        return preferred
    if "Balanced" in BOT_CLASS_MAP:
        return "Balanced"
    return BOT_IDS[0]


def preset_bot_ids(preset_name: str, human_seat: int) -> List[str]:
    cfg = BOT_PRESETS.get(preset_name, BOT_PRESETS["All Balanced"])
    default_bot = _fallback_bot_id(str(cfg.get("default", "Balanced")))
    special_bot = cfg.get("special")
    out = [default_bot for _ in range(simmod.NUM_PLAYERS)]
    if isinstance(special_bot, str):
        special = _fallback_bot_id(special_bot)
        # Place special bot on first non-human seat.
        for seat in range(simmod.NUM_PLAYERS):
            if seat != human_seat:
                out[seat] = special
                break
    return out


def upgrade_count(sim: simmod.Simulator, p: simmod.PlayerState, upgrade: str) -> int:
    return int(sim.upgrade_count(p, upgrade))


def upgrade_supply_remaining(sim: simmod.Simulator, upgrade: str) -> int:
    return int(sim.upgrade_supply_remaining(upgrade))


def category_bonus_count(sim: simmod.Simulator, pid: int, category: str) -> int:
    p = sim.s.players[pid]
    if category == "PRODUCE":
        return int(sim.upgrade_count(p, simmod.UPGRADE_INDUSTRIALIST))
    if category == "TRADE":
        return int(sim.upgrade_count(p, simmod.UPGRADE_MERCHANT))
    return 0


def validate_after_ui_action(context: str) -> None:
    sim = st.session_state.sim
    if sim is not None:
        sim.validate_state(context)


def start_new_game(seed: int, human_seat: int, bot_ids_by_seat: List[str]) -> None:
    bots: List[simmod.BaseBot] = []
    for seat in range(simmod.NUM_PLAYERS):
        if seat == human_seat:
            bots.append(HumanBot())
            continue
        bot_id = bot_ids_by_seat[seat] if seat < len(bot_ids_by_seat) else _fallback_bot_id("Balanced")
        cls = BOT_CLASS_MAP.get(bot_id, simmod.BalancedBot)
        bots.append(cls())

    sim = simmod.Simulator(rng=random.Random(seed), bots=bots, log_enabled=True)

    ss = st.session_state
    ss.sim = sim
    ss.human_bot = bots[human_seat]
    ss.human_pid = human_seat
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
    best_nw = max(nws)
    top = [i for i, v in enumerate(nws) if v == best_nw]
    winner = sim.rng.choice(top)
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
    p.bought_upgrade_types_turn.clear()

    sim.log(
        f"  P{pid} {p.bot_name} turn start | cash={p.cash} gold={p.gold_hand} ore={len(p.ore_hand)} "
        f"held={len(p.commerce_held)} upg(I={sim.upgrade_count(p, simmod.UPGRADE_INDUSTRIALIST)},"
        f"M={sim.upgrade_count(p, simmod.UPGRADE_MERCHANT)}) spot={sim.spot_price()}"
    )

    human_bot: HumanBot = ss.human_bot
    human_bot.pending_followup_actions = []

    ss.human_turn_initialized = True
    ss.human_main_taken = False
    ss.human_main_category = ""
    ss.bonus_category = None
    ss.bonus_remaining = 0
    ss.bonus_used = 0
    validate_after_ui_action("begin_human_turn")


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


def end_round_cleanup() -> None:
    ss = st.session_state
    sim: simmod.Simulator = ss.sim
    endgame_now = sim.resolve_end_of_round()
    if endgame_now:
        sim.s.round_index = simmod.ROUND_TOTAL
    else:
        sim.s.round_index += 1
    ss.round_in_progress = False
    ss.awaiting_human = False
    ss.human_turn_initialized = False
    ss.human_main_taken = False
    ss.human_main_category = ""
    ss.bonus_category = None
    ss.bonus_remaining = 0
    ss.bonus_used = 0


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

        pre_len = len(sim.s.logs)
        sim.run_turn(pid)
        new_lines = sim.s.logs[pre_len:]
        mains = [line.strip() for line in new_lines if f"P{pid} MAIN " in line]
        ss.last_bot_action = f"P{pid}: {mains[-1]}" if mains else f"P{pid}: (no main action logged)"
        ss.turn_offset += 1
        time.sleep(BOT_TURN_DELAY_SEC)


def step_one_turn() -> None:
    ss = st.session_state
    sim: simmod.Simulator = ss.sim
    if sim is None or ss.game_over:
        return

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
        return

    pid = (ss.round_first_pid + ss.turn_offset) % simmod.NUM_PLAYERS
    sim.maybe_roll_market_die_turn(pid)
    if pid == ss.human_pid:
        ss.awaiting_human = True
        if not ss.human_turn_initialized:
            begin_human_turn()
        return

    pre_len = len(sim.s.logs)
    sim.run_turn(pid)
    new_lines = sim.s.logs[pre_len:]
    mains = [line.strip() for line in new_lines if f"P{pid} MAIN " in line]
    ss.last_bot_action = f"P{pid}: {mains[-1]}" if mains else f"P{pid}: (no main action logged)"
    ss.turn_offset += 1
    if ss.turn_offset >= simmod.NUM_PLAYERS:
        end_round_cleanup()
    elif current_turn_pid() == ss.human_pid:
        ss.awaiting_human = True
        if not ss.human_turn_initialized:
            begin_human_turn()


def end_human_turn() -> bool:
    ss = st.session_state
    sim: simmod.Simulator = ss.sim
    if sim is None or not is_human_turn():
        return False
    pid = ss.human_pid
    if not ss.human_main_taken and sim.legal_main_actions(pid):
        ss.ui_error = "Execute one legal main action before ending your turn."
        return False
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
            human_bot.pending_followup_actions = [action]
            sim.execute_followup_actions(pid, str(ss.bonus_category), 1)
            ss.bonus_used = int(ss.bonus_used) + 1
            refresh_human_bonus_state(sim, pid)
        else:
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


def format_contract_text(contract: simmod.CommerceContract) -> str:
    deliver = ", ".join(format_resource(k, q) for k, q in contract.inputs)
    receive = ", ".join(format_resource(k, q) for k, q in contract.outputs)
    title = contract.name.split(":", 1)[0].strip()
    return f"{title}. Deliver {deliver}. Receive {receive}."


def render_top_summary(sim: simmod.Simulator) -> None:
    ss = st.session_state
    round_no = min(sim.s.round_index + 1, simmod.ROUND_TOTAL)
    phase = sim.phase()
    event_name = sim.s.current_event or "(not revealed yet)"
    spot = sim.spot_price()

    st.subheader("Price Track")
    cols = st.columns(len(DISPLAY_PRICE_TRACK))
    marker_idx = max(0, min(len(DISPLAY_PRICE_TRACK) - 1, int(sim.s.spot_idx)))
    for i, col in enumerate(cols):
        col.markdown(f"**{DISPLAY_PRICE_TRACK[i]}**")
        col.caption("🟡" if i == marker_idx else "·")

    st.subheader("Game State")
    g = st.columns(8)
    g[0].metric("Round", f"{round_no}/{simmod.ROUND_TOTAL}")
    g[1].metric("Phase", phase)
    g[2].metric("Spot", spot)
    g[3].metric("Gold Exchange Pool", getattr(sim.s, "gold_exchange_pool", 0))
    g[4].metric("External Gold Supply", sim.s.gold_supply_remaining)
    g[5].metric("Ore Supply", len(sim.s.ore_deck))
    g[6].metric("Commerce Pile", len(sim.s.commerce_pile))
    g[7].metric("Turn", ss.turn_offset + 1 if ss.round_in_progress else 0)

    st.markdown("**Current Commerce-Event(s)**")
    st.info(event_name)

    st.markdown("**Top Commerce**")
    if sim.s.commerce_pile:
        st.info(format_contract_text(sim.s.commerce_pile[0]))
    else:
        st.info("No commerce contracts available.")
    st.caption(
        "Round-end auto-commerce: unfulfilled cash/gold market contracts may resolve against Exchange/External pools."
    )

    if ss.last_bot_action:
        st.markdown("**Latest Bot Main Action**")
        st.success(ss.last_bot_action)


def render_scoreboard(sim: simmod.Simulator) -> None:
    st.markdown('<div class="section-title">Scoreboard</div>', unsafe_allow_html=True)
    cols = st.columns(simmod.NUM_PLAYERS)
    for i, col in enumerate(cols):
        p = sim.s.players[i]
        nw = sim.net_worth(i)
        with col:
            with st.container(border=True):
                st.markdown(f"**P{i} - {p.bot_name}**")
                st.metric("Net Worth", f"${nw:,}")
                st.caption(
                    f"Cash ${p.cash:,} | Gold {p.gold_hand} | Held Commerce {len(p.commerce_held)}"
                )


def render_human_holdings(sim: simmod.Simulator, pid: int) -> None:
    p = sim.s.players[pid]
    st.markdown("**Your Holdings**")
    cols = st.columns(7)
    cols[0].metric("Cash", f"${p.cash:,}")
    cols[1].metric("Gold Bars", p.gold_hand)
    cols[2].metric("Ore Cards", len(p.ore_hand))
    cols[3].metric("Held Commerce", len(p.commerce_held))
    cols[4].metric("Industrialist", upgrade_count(sim, p, simmod.UPGRADE_INDUSTRIALIST))
    cols[5].metric("Merchant", upgrade_count(sim, p, simmod.UPGRADE_MERCHANT))
    cols[6].metric("Debt Tokens", 0)


def render_secondary_actions(sim: simmod.Simulator, pid: int) -> None:
    p = sim.s.players[pid]
    st.subheader("Secondary Actions")
    c1, c2 = st.columns(2)

    with c1:
        st.markdown("`Sell Ore Cards`")
        labels = [f"[{i}] {card}" for i, card in enumerate(p.ore_hand)]
        selected_labels = st.multiselect("Ore to sell", labels, key="sell_ore_labels_std")
        if st.button("Sell Selected Ore", key="sell_ore_btn_std"):
            cards = [lbl.split("] ", 1)[1] for lbl in selected_labels]
            if not cards:
                st.warning("Select at least one ore card.")
            else:
                try:
                    sim.sell_ore_cards(pid, cards)
                    validate_after_ui_action("after human sell ore")
                    st.rerun()
                except simmod.IllegalActionError as e:
                    sim.record_illegal_block(pid, f"human sell ore blocked: {e}")
                    st.error(str(e))

    with c2:
        st.markdown("`Buy Upgrade`")
        buyable = [
            u
            for u in UPGRADE_TYPES
            if u not in p.bought_upgrade_types_turn and upgrade_supply_remaining(sim, u) > 0
        ]
        if buyable:
            choice = st.selectbox("Upgrade", buyable, format_func=pretty_label, key="buy_upgrade_choice_std")
            if st.button("Buy Upgrade", key="buy_upgrade_btn_std"):
                try:
                    sim.buy_upgrade(pid, choice, free=False)
                    validate_after_ui_action("after human buy upgrade")
                    st.rerun()
                except simmod.IllegalActionError as e:
                    sim.record_illegal_block(pid, f"human buy upgrade blocked: {e}")
                    st.error(str(e))
        else:
            st.caption("No upgrade currently buyable (supply/type/turn constraints).")


def render_main_actions(sim: simmod.Simulator, pid: int) -> None:
    st.markdown('<div class="section-title">Choose Your Main Action</div>', unsafe_allow_html=True)
    st.caption("Take one main action each turn. Upgrades grant extra same-category follow-up actions.")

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
        else:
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
    allowed_cat = str(ss.bonus_category) if bonus_mode else ""

    with st.container(border=True):
        st.markdown("### 🏭 Produce")
        st.caption("Mine ore and smelt ore into gold.")
        locked = bonus_mode and allowed_cat != "PRODUCE"
        if locked:
            st.caption("Locked: current bonus category is not Produce.")
        cols = st.columns(2)
        with cols[0]:
            mine_ok = any(a.kind == "MINE" for a in legal)
            if st.button("Execute Mine", key="std_mine_btn", disabled=(not mine_ok) or locked, use_container_width=True):
                if execute_human_main(simmod.Action("MINE", 1), category="PRODUCE"):
                    st.rerun()
        with cols[1]:
            ref_ok = any(a.kind == "REFINE" for a in legal)
            if st.button(
                "Execute Smelt",
                key="std_refine_btn",
                disabled=(not ref_ok) or locked,
                use_container_width=True,
            ):
                if execute_human_main(simmod.Action("REFINE", 1), category="PRODUCE"):
                    st.rerun()
            if not ref_ok:
                st.caption("SMELT not legal this turn.")

    with st.container(border=True):
        st.markdown("### 🧭 Trade")
        st.caption("Exchange gold and fulfill commerce contracts.")
        locked = bonus_mode and allowed_cat != "TRADE"
        if locked:
            st.caption("Locked: current bonus category is not Trade.")
        cols = st.columns(2)
        with cols[0]:
            b_ok = any(a.kind == "EXCHANGE_BUY" for a in legal)
            s_ok = any(a.kind == "EXCHANGE_SELL" for a in legal)
            c1, c2 = st.columns(2)
            with c1:
                if st.button("Exchange Buy", key="std_buy_btn", disabled=(not b_ok) or locked, use_container_width=True):
                    if execute_human_main(simmod.Action("EXCHANGE_BUY", 1), category="TRADE"):
                        st.rerun()
            with c2:
                if st.button("Exchange Sell", key="std_sell_btn", disabled=(not s_ok) or locked, use_container_width=True):
                    if execute_human_main(simmod.Action("EXCHANGE_SELL", 1), category="TRADE"):
                        st.rerun()
        with cols[1]:
            c_ok = any(a.kind == "COMMERCE" for a in legal)
            if st.button(
                "Execute Commerce",
                key="std_commerce_btn",
                disabled=(not c_ok) or locked,
                use_container_width=True,
            ):
                if execute_human_main(simmod.Action("COMMERCE", 1), category="TRADE"):
                    st.rerun()

    with st.container(border=True):
        st.markdown("### 💵 Capital")
        st.caption("Raise no-strings cash from external capital markets.")
        locked = bonus_mode
        if locked:
            st.caption("Locked during bonus action window (bonus applies only to Produce/Trade).")
        rc_ok = any(a.kind == "RAISE_CAPITAL" for a in legal)
        if st.button(
            f"Raise Capital (+${simmod.RAISE_CAPITAL_CASH})",
            key="std_raise_cap_btn",
            disabled=(not rc_ok) or locked,
            use_container_width=True,
        ):
            if execute_human_main(simmod.Action("RAISE_CAPITAL", 1), category="OTHER"):
                st.rerun()


def render_status_table(sim: simmod.Simulator) -> None:
    rows = []
    for p in sim.s.players:
        ore_mix = Counter(p.ore_hand)
        rows.append(
            {
                "Player": p.pid,
                "Bot": p.bot_name,
                "Cash": p.cash,
                "Net Worth": sim.net_worth(p.pid),
                "Spot": sim.spot_price(),
                "Gold Bars": p.gold_hand,
                "Ore Cards": len(p.ore_hand),
                "Ore Mix": ", ".join(f"{k}:{v}" for k, v in sorted(ore_mix.items())),
                "Held Commerce": len(p.commerce_held),
                "Industrialist": upgrade_count(sim, p, simmod.UPGRADE_INDUSTRIALIST),
                "Merchant": upgrade_count(sim, p, simmod.UPGRADE_MERCHANT),
                "Debt Tokens": 0,
                "Illegal Blocked": p.illegal_blocked_total,
            }
        )
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


def telemetry_frame(sim: simmod.Simulator) -> pd.DataFrame:
    hist = list(getattr(sim.s, "telemetry_history", []) or [])
    if not hist:
        return pd.DataFrame()
    rows: list[dict] = []
    for s in hist:
        rows.append(
            {
                "Snapshot": int(s.get("snapshot_index", len(rows) + 1)),
                "Round": int(s.get("round_number", 0)),
                "Phase": str(s.get("phase", "")),
                "Trigger": str(s.get("trigger", "")),
                "Spot": int(s.get("spot_price", 0)),
                "ExchangePool": int(s.get("exchange_pool_gold", 0)),
                "ExternalPool": int(s.get("external_pool_gold", 0)),
                "PlayerGold": int(s.get("total_player_gold", 0)),
                "PlayerCash": int(s.get("total_player_cash", 0)),
                "CommercePile": int(s.get("commerce_pile_size", 0)),
                "CommerceDeckRemaining": int(s.get("commerce_deck_remaining", 0)),
                "OreDeck": int(s.get("ore_deck_size", 0)),
                "OreDiscard": int(s.get("ore_discard_size", 0)),
            }
        )
    return pd.DataFrame(rows)


def player_metric_frame(sim: simmod.Simulator, metric_key: str, label: str) -> pd.DataFrame:
    hist = list(getattr(sim.s, "telemetry_history", []) or [])
    rows: list[dict] = []
    for s in hist:
        snap = int(s.get("snapshot_index", 0))
        for p in s.get("players", []) or []:
            rows.append(
                {
                    "Snapshot": snap,
                    "Player": f"P{int(p.get('pid', 0))}",
                    label: float(p.get(metric_key, 0)),
                }
            )
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).pivot(index="Snapshot", columns="Player", values=label).sort_index()


def render_telemetry_dashboard(sim: simmod.Simulator) -> None:
    st.subheader("Telemetry / Market Dashboard")
    df = telemetry_frame(sim)
    if df.empty:
        st.caption("No telemetry snapshots yet.")
        return
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**Exchange Pool Over Time**")
        st.line_chart(df.set_index("Snapshot")[["ExchangePool"]], height=220)
    with c2:
        st.markdown("**Gold States Over Time**")
        st.line_chart(df.set_index("Snapshot")[["ExchangePool", "ExternalPool", "PlayerGold"]], height=220)

    c3, c4 = st.columns(2)
    with c3:
        st.markdown("**Spot Price Over Time**")
        st.line_chart(df.set_index("Snapshot")[["Spot"]], height=220)
    with c4:
        st.markdown("**Total Player Cash Over Time**")
        st.line_chart(df.set_index("Snapshot")[["PlayerCash"]], height=220)

    c5, c6 = st.columns(2)
    with c5:
        st.markdown("**Commerce Pile / Deck Over Time**")
        st.line_chart(df.set_index("Snapshot")[["CommercePile", "CommerceDeckRemaining"]], height=220)
    with c6:
        st.markdown("**Ore Deck / Discard Over Time**")
        st.line_chart(df.set_index("Snapshot")[["OreDeck", "OreDiscard"]], height=220)

    nw_df = player_metric_frame(sim, "net_worth_estimate", "NetWorth")
    if not nw_df.empty:
        st.markdown("**Player Net Worth Over Time**")
        st.line_chart(nw_df, height=240)
    gold_df = player_metric_frame(sim, "gold", "Gold")
    if not gold_df.empty:
        st.markdown("**Player Gold Holdings Over Time**")
        st.line_chart(gold_df, height=240)


def aggregate_round_frame(result: dict) -> pd.DataFrame:
    rows = list((result or {}).get("by_round", []) or [])
    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).sort_values("round_number")


def render_aggregate_dashboard() -> None:
    st.subheader("Aggregate Simulation Dashboard")
    st.caption("Averaged telemetry across many simulated Gold Rush games (default by round).")

    preset_name = st.selectbox("Lineup Preset", list(BOT_PRESETS.keys()), index=0, key="agg_preset")
    preset_ids = preset_bot_ids(preset_name, human_seat=-1)

    bot_cols = st.columns(simmod.NUM_PLAYERS)
    selected_bot_ids: List[str] = []
    for seat in range(simmod.NUM_PLAYERS):
        default_bot = preset_ids[seat] if seat < len(preset_ids) else _fallback_bot_id("Balanced")
        if default_bot not in BOT_IDS:
            default_bot = _fallback_bot_id("Balanced")
        idx = BOT_IDS.index(default_bot)
        selected = bot_cols[seat].selectbox(f"Seat P{seat}", BOT_IDS, index=idx, key=f"agg_bot_{seat}")
        selected_bot_ids.append(selected)

    c1, c2, c3 = st.columns([1, 1, 1])
    n_games = int(c1.number_input("N Games", min_value=1, value=1000, step=100, key="agg_n_games"))
    agg_seed = int(c2.number_input("Base Seed", min_value=1, value=12345, step=1, key="agg_seed"))
    run_clicked = c3.button("Run Aggregate Simulation", use_container_width=True, key="agg_run_btn")

    if run_clicked:
        factories = [BOT_CLASS_MAP.get(bot_id, simmod.BalancedBot) for bot_id in selected_bot_ids]
        with st.spinner(f"Running {n_games} games..."):
            result = simmod.collect_aggregate_telemetry(
                factories=factories,
                requested_games=n_games,
                base_seed=agg_seed,
                options=None,
                strict=False,
            )
        st.session_state.aggregate_result = result
        st.session_state.aggregate_lineup = selected_bot_ids

    result = st.session_state.aggregate_result
    if not result:
        st.caption("Run a simulation to render aggregate charts.")
        return

    summary = dict(result.get("summary", {}) or {})
    card1 = st.columns(5)
    card1[0].metric("N Games", int(result.get("n_games", 0)))
    card1[1].metric("Avg Final Spot", f"{summary.get('avg_final_spot_price', 0.0):.1f}")
    card1[2].metric("Avg Final Exchange Pool", f"{summary.get('avg_final_exchange_pool_gold', 0.0):.2f}")
    card1[3].metric("Avg Final External Pool", f"{summary.get('avg_final_external_pool_gold', 0.0):.2f}")
    card1[4].metric("Avg Final Player Gold", f"{summary.get('avg_final_total_player_gold', 0.0):.2f}")

    card2 = st.columns(5)
    card2[0].metric("Avg Final Player Cash", f"{summary.get('avg_final_total_player_cash', 0.0):.2f}")
    card2[1].metric("Avg Final Net Worth", f"{summary.get('avg_final_net_worth', 0.0):.2f}")
    ore_dep = summary.get("avg_round_of_ore_depletion", None)
    card2[2].metric("Avg Round Ore Depletion", "n/a" if ore_dep is None else f"{float(ore_dep):.2f}")
    card2[3].metric("% Exchange Pool Hit Zero", f"{summary.get('pct_games_exchange_pool_hit_zero', 0.0):.1f}%")
    card2[4].metric("% Spot Reached 500+/1000", f"{summary.get('pct_games_spot_reached_500_plus', 0.0):.1f}% / {summary.get('pct_games_spot_reached_1000', 0.0):.1f}%")

    seat_win_pcts = list(result.get("seat_win_pcts", []) or [])
    if len(seat_win_pcts) < simmod.NUM_PLAYERS:
        seat_win_pcts = [float(summary.get(f"avg_win_pct_p{i}", 0.0)) for i in range(simmod.NUM_PLAYERS)]
    seat_wins = list(result.get("seat_wins", []) or [])
    if len(seat_wins) < simmod.NUM_PLAYERS:
        seat_wins = (seat_wins + [0] * simmod.NUM_PLAYERS)[:simmod.NUM_PLAYERS]

    st.markdown("**Avg Win % by Player (Seat)**")
    win_cols = st.columns(simmod.NUM_PLAYERS)
    for i in range(simmod.NUM_PLAYERS):
        pct = float(seat_win_pcts[i]) if i < len(seat_win_pcts) else 0.0
        wins = int(seat_wins[i]) if i < len(seat_wins) else 0
        win_cols[i].metric(f"P{i} Win %", f"{pct:.2f}%", delta=f"Wins {wins}")
    win_df = pd.DataFrame(
        {
            "Player": [f"P{i}" for i in range(simmod.NUM_PLAYERS)],
            "Avg Win %": [float(seat_win_pcts[i]) if i < len(seat_win_pcts) else 0.0 for i in range(simmod.NUM_PLAYERS)],
        }
    )
    st.bar_chart(win_df.set_index("Player")[["Avg Win %"]], height=180)

    df = aggregate_round_frame(result)
    if df.empty:
        st.warning("No aggregate round rows were produced.")
        return
    ridx = df.set_index("round_number")

    ch1, ch2 = st.columns(2)
    with ch1:
        st.markdown("**Spot Price Over Time**")
        st.line_chart(ridx[["avg_spot_price"]], height=220)
    with ch2:
        st.markdown("**Gold States Over Time**")
        st.line_chart(
            ridx[["avg_exchange_pool_gold", "avg_external_pool_gold", "avg_total_player_gold"]],
            height=220,
        )

    ch3, ch4 = st.columns(2)
    with ch3:
        st.markdown("**Cash Over Time**")
        st.line_chart(ridx[["avg_total_player_cash", "avg_player_cash"]], height=220)
    with ch4:
        st.markdown("**Ore Economy Over Time**")
        st.line_chart(ridx[["avg_ore_deck_size", "avg_ore_discard_size", "avg_total_player_ore"]], height=220)

    ch5, ch6 = st.columns(2)
    with ch5:
        st.markdown("**Commerce Over Time**")
        st.line_chart(ridx[["avg_commerce_pile_size", "avg_commerce_deck_remaining"]], height=220)
    with ch6:
        st.markdown("**Action Usage Over Time**")
        st.line_chart(
            ridx[
                [
                    "avg_mine_actions_this_round",
                    "avg_smelt_actions_this_round",
                    "avg_exchange_buys_this_round",
                    "avg_exchange_sells_this_round",
                    "avg_commerce_fulfilled_this_round",
                    "avg_raise_capital_actions_this_round",
                ]
            ],
            height=220,
        )

    ch7, ch8 = st.columns(2)
    with ch7:
        st.markdown("**Scarcity / Market Pressure**")
        st.line_chart(
            ridx[
                [
                    "avg_auto_commerce_market_gold_removed_this_round",
                    "avg_auto_commerce_market_gold_added_this_round",
                ]
            ],
            height=220,
        )
    with ch8:
        st.markdown("**Net Worth Over Time**")
        nw_cols = ["avg_player_net_worth"] + [f"avg_net_worth_p{i}" for i in range(simmod.NUM_PLAYERS)]
        existing = [c for c in nw_cols if c in ridx.columns]
        st.line_chart(ridx[existing], height=220)

    st.markdown("**Aggregate Export**")
    cexp1, cexp2 = st.columns(2)
    cexp1.download_button(
        "Download Aggregate CSV",
        data=df.to_csv(index=False).encode("utf-8"),
        file_name=f"gold_rush_aggregate_n{int(result.get('n_games', 0))}.csv",
        mime="text/csv",
        use_container_width=True,
    )
    cexp2.download_button(
        "Download Aggregate JSON",
        data=json.dumps(result, indent=2).encode("utf-8"),
        file_name=f"gold_rush_aggregate_n{int(result.get('n_games', 0))}.json",
        mime="application/json",
        use_container_width=True,
    )

    with st.expander("Aggregate Counters"):
        st.json(result.get("aggregate_counters", {}))


def render_rules_tab() -> None:
    st.header("Rules")

    st.info(
        "**Quick Reference**\n\n"
        f"- **Goal:** highest Net Worth after {simmod.ROUND_TOTAL} rounds.\n"
        "- **Main actions:** Mine, Smelt, Exchange, Commerce, Raise Capital.\n"
        "- **Price moves from:** Exchange buys/sells, end-of-round auto-commerce, and market die.\n"
        "- **Gold states:** player-held gold, Exchange Pool liquidity, External Pool (unminted supply).\n"
        "- **Bear change:** after the first Bear commerce draw, the full ore discard reshuffles into the ore deck once."
    )

    st.markdown(
        "**Jump to:** "
        "[Overview](#overview) | "
        "[Actions](#main-actions) | "
        "[Price Movement](#price-movement) | "
        "[Gold States](#gold-states) | "
        "[Ore Types](#ore-types) | "
        "[Phases](#phases) | "
        "[Upgrades](#upgrades) | "
        "[Endgame](#end-of-game-scoring)"
    )

    st.subheader("Overview")
    st.markdown(
        "AU: Gold Rush is the accessible, production-focused side of the game. "
        "Players build value by mining ore, smelting into gold, trading through Exchange and Commerce, "
        "and timing actions around phase flow and market liquidity."
    )

    st.subheader("Objective")
    st.markdown(
        "Highest Net Worth wins. Current implementation scores:\n\n"
        "```text\n"
        "Net Worth =\n"
        "cash\n"
        "+ (gold_hand × current_gold_price)\n"
        f"+ ({simmod.COMMERCE_HOLD_ENDGAME_BONUS} × held_commerce_cards)\n"
        "```"
    )

    st.subheader("Game Setup")
    ore_counts = simmod.current_ore_counts() if hasattr(simmod, "current_ore_counts") else {}
    ore_text = ", ".join(f"{k}: {v}" for k, v in ore_counts.items()) if ore_counts else "Configured in simulator"
    st.markdown(
        f"- Players: `{simmod.NUM_PLAYERS}`\n"
        f"- Starting cash: `${simmod.START_CASH}`\n"
        f"- Starting gold in hand: `{simmod.START_GOLD_HAND}`\n"
        f"- Starting ore draw: `{simmod.START_ORE_DRAW}`\n"
        f"- Total physical gold: `{simmod.GOLD_SUPPLY_TOTAL}`\n"
        f"- Exchange Pool at start: `{simmod.INITIAL_EXCHANGE_POOL_GOLD}`\n"
        f"- External Pool at start: `{simmod.INITIAL_EXTERNAL_POOL_GOLD}`\n"
        f"- Ore deck total: `{simmod.ORE_DECK_SIZE}` ({ore_text})\n"
        f"- Commerce/Event deck total: `{simmod.COMMERCE_EVENT_DECK_TOTAL}`\n"
        f"- Price track: `{', '.join(str(x) for x in simmod.TRACK_LEVELS)}` (starts at `{simmod.TRACK_LEVELS[simmod.INITIAL_SPOT_INDEX]}`)"
    )

    st.subheader("Turn Structure")
    st.markdown(
        "Each round:\n"
        f"- Reveal commerce-events by phase: Early `{simmod.EVENT_DRAWS_PER_PHASE.get('EARLY', 1)}` / "
        f"Late `{simmod.EVENT_DRAWS_PER_PHASE.get('LATE', 1)}` / "
        f"Bear `{simmod.EVENT_DRAWS_PER_PHASE.get('BEAR', 1)}`.\n"
        "- Revealed cards are added to the **top** of the commerce pile.\n"
        f"- Market die is currently `{simmod.VOL_MODE}` and applies only in `{', '.join(sorted(simmod.MARKET_DIE_PHASES))}`.\n"
        "- Players take turns clockwise; first player rotates each round."
    )

    st.subheader("Main Actions")
    st.markdown("### Mine")
    st.markdown(
        f"- Draw `{simmod.ORE_DRAW_BASE}` ore card per Mine action.\n"
        "- If ore deck is empty, Mine is illegal.\n"
        "- After the first Bear commerce draw, the discard pile is reshuffled into the ore deck once (if any cards exist)."
    )

    st.markdown("### Smelt")
    st.markdown(
        f"- Smelt converts refinable ore into gold.\n"
        f"- Per Smelt action, up to `{simmod.SMELT_CAPACITY_BASE}` ore are smelted (subject to affordability).\n"
        "- Smelt costs by ore: Nugget 0, High 50, Normal 100, Low 150.\n"
        "- Smelted gold is taken from External Pool (unminted supply).\n"
        "- If External Pool is short, missing gold is cash-settled at current spot."
    )

    st.markdown("### Exchange")
    st.markdown(
        "- Exchange Buy: buy 1 gold from Exchange Pool at spot; spot `+1`.\n"
        "- Exchange Sell: sell 1 gold into Exchange Pool for spot; spot `-1`.\n"
        f"- Current buy fee: `${simmod.EXCHANGE_BUY_FEE}`; current sell fee: `${simmod.EXCHANGE_SELL_FEE}`.\n"
        "- Exchange Buy is illegal if Exchange Pool has no gold."
    )

    st.markdown("### Commerce")
    st.markdown(
        "- You can fulfill only the **top** commerce contract each Commerce action.\n"
        "- If player pays gold, that gold moves from player hand to External Pool.\n"
        "- If player receives gold, gold is drawn from External Pool to player hand.\n"
        "- Contracts requiring ore/diamond are player-only (not auto-resolved by market).\n"
        "- Diamond can be used for diamond contracts and can substitute as gold for gold-input commerce."
    )
    st.markdown(
        "**End-of-round auto-resolution (market):**\n"
        "- Demand shape (`gold -> cash`): Exchange Pool loses gold to External Pool, spot `+1` per resolved card.\n"
        "- Supply shape (`cash -> gold`): External Pool adds gold to Exchange Pool, spot `-1` per resolved card.\n"
        "- If required pool is insufficient, contract remains."
    )

    st.markdown("### Raise Capital")
    st.markdown(f"- Collect `${simmod.RAISE_CAPITAL_CASH}`. Always legal fallback action.")

    st.subheader("Price Movement")
    st.markdown(
        "- Exchange Buy moves spot `+1`.\n"
        "- Exchange Sell moves spot `-1`.\n"
        "- End-of-round auto-commerce demand/supply moves spot `+1/-1` per resolved card.\n"
        f"- Market die in Early/Late/Bear uses `{list(simmod.MARKET_DIE_STEPS)}`."
    )
    st.warning("Gold in the Exchange Pool is market liquidity; low exchange pool usually means tighter buy access.")

    st.subheader("Gold States")
    st.markdown(
        "- **Player-held gold:** bars currently owned by players.\n"
        "- **Exchange Pool:** circulating market gold used by Exchange buys/sells.\n"
        "- **External Pool:** unminted/world reserve used for smelt and commerce gold outputs."
    )
    st.info("Commerce can add or remove gold from the market by shifting bars between Exchange Pool and External Pool.")

    st.subheader("Ore Types")
    st.markdown(
        "- **Nugget:** smeltable, cost 0\n"
        "- **High Purity Ore:** smeltable, cost 50\n"
        "- **Normal Purity Ore:** smeltable, cost 100\n"
        "- **Low Purity Ore:** smeltable, cost 150\n"
        "- **Diamond:** not smeltable; usable in commerce and can substitute for gold-input commerce checks"
    )
    st.markdown(f"Secondary action: sell ore cards for `${simmod.ORE_SALE_PRICE}` each.")

    st.subheader("Phases")
    st.markdown(
        f"- **Early Bull** (rounds 1-{simmod.ROUND_PHASE_SIZE}): 1 commerce-event draw per round.\n"
        f"- **Late Bull** (rounds {simmod.ROUND_PHASE_SIZE + 1}-{simmod.ROUND_PHASE_SIZE * 2}): 2 draws per round; market die active.\n"
        f"- **Bear Market** (rounds {simmod.ROUND_PHASE_SIZE * 2 + 1}-{simmod.ROUND_TOTAL}): 1 draw per round; market die active.\n"
        "- Market die is active in all phases (Early/Late/Bear).\n"
        "- The first Bear commerce draw triggers a one-time ore discard reshuffle into the ore deck."
    )

    st.subheader("Upgrades")
    st.markdown(
        f"- **Industrialist** (`${simmod.UPGRADE_COST_INDUSTRIALIST}`): grants extra **Produce** follow-up actions in the same turn.\n"
        f"- **Merchant** (`${simmod.UPGRADE_COST_MERCHANT}`): grants extra **Trade** follow-up actions in the same turn.\n"
        f"- Upgrade supply: `{simmod.UPGRADE_SUPPLY_PER_TYPE}` each.\n"
        "- Per turn, you can buy at most one of each upgrade type."
    )

    st.subheader("End of Game / Scoring")
    st.markdown(
        f"Game ends after round `{simmod.ROUND_TOTAL}`. "
        "Winner is the player with highest Net Worth; ties are broken randomly by the simulator."
    )

    with st.expander("Current Commerce Deck (as implemented)"):
        cards = simmod.build_phase_contracts(random.Random(0))
        for ph in ("EARLY", "LATE", "BEAR"):
            counts: Dict[str, int] = {}
            for card in cards.get(ph, []):
                counts[card.name] = counts.get(card.name, 0) + 1
            st.markdown(f"**{ph.title()} ({len(cards.get(ph, []))} cards)**")
            for name in sorted(counts):
                n = counts[name]
                st.markdown(f"- {name}" + (f" (x{n})" if n > 1 else ""))


def main() -> None:
    ensure_state()
    inject_theme()
    st.markdown('<div class="title">AU: Gold Rush</div>', unsafe_allow_html=True)
    st.markdown('<div class="subtitle">Play vs Bots</div>', unsafe_allow_html=True)

    with st.sidebar:
        st.header("New Game")
        seed = st.number_input("Seed", value=20260301, step=1, format="%d")
        randomize = st.checkbox("Randomize seed each New Game", value=True)
        human_seat = int(st.selectbox("Your seat", list(range(simmod.NUM_PLAYERS)), index=0, format_func=lambda x: f"P{x}"))

        preset_name = st.selectbox("Preset", list(BOT_PRESETS.keys()), index=0)
        preset_ids = preset_bot_ids(preset_name, human_seat)
        if st.button("Apply Preset", use_container_width=True):
            for seat in range(simmod.NUM_PLAYERS):
                st.session_state[f"std_bot_{seat}"] = preset_ids[seat]
            st.rerun()

        chosen_by_seat: List[str] = []
        for seat in range(simmod.NUM_PLAYERS):
            if seat == human_seat:
                st.caption(f"P{seat}: Human")
                chosen_by_seat.append("Human")
                continue
            default_bot = preset_ids[seat] if preset_ids[seat] in BOT_CLASS_MAP else _fallback_bot_id("Balanced")
            idx = BOT_IDS.index(default_bot) if default_bot in BOT_IDS else 0
            bot_id = st.selectbox(f"P{seat} bot", BOT_IDS, index=idx, key=f"std_bot_{seat}")
            chosen_by_seat.append(bot_id)

        if st.button("Start New Game", use_container_width=True):
            start_seed = random.SystemRandom().randint(1, 2_147_483_647) if randomize else int(seed)
            start_new_game(start_seed, human_seat=human_seat, bot_ids_by_seat=chosen_by_seat)
            st.rerun()

        if st.session_state.current_seed is not None:
            st.caption(f"Current game seed: {st.session_state.current_seed}")

        st.divider()
        if st.button(
            "Step One Turn",
            use_container_width=True,
            disabled=(st.session_state.sim is None or st.session_state.game_over),
        ):
            step_one_turn()
            st.rerun()
        if st.button(
            "Auto-play to Human",
            use_container_width=True,
            disabled=(st.session_state.sim is None or st.session_state.game_over),
        ):
            step_bots_until_human()
            st.rerun()
        st.caption("Step: one turn. Auto-play: run bots until your turn or round end.")

    play_tab, agg_tab, rules_tab = st.tabs(["Play Game", "Aggregate Simulation Dashboard", "Rules"])

    with play_tab:
        sim: simmod.Simulator = st.session_state.sim
        if sim is None:
            st.info("Start a new game from the sidebar.")
        else:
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
                            "Gold Bars": p.gold_hand,
                            "Held Commerce": len(p.commerce_held),
                            "Ore Cards": len(p.ore_hand),
                        }
                    )
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
            else:
                pid = current_turn_pid()
                if is_human_turn():
                    st.info(
                        f"Human turn (P{st.session_state.human_pid}): take any number of secondary actions, then exactly one main action."
                    )
                    render_main_actions(sim, st.session_state.human_pid)
                    render_secondary_actions(sim, st.session_state.human_pid)
                    if st.button("End Human Turn", key="std_end_human_turn_btn", use_container_width=True):
                        if end_human_turn():
                            st.rerun()
                else:
                    if pid is None:
                        st.info("Round not initialized. Use Step One Turn or Auto-play to Human.")
                    else:
                        st.info(f"Awaiting progression (current pid: P{pid}). Use Step One Turn or Auto-play to Human.")

            st.subheader("Players")
            render_status_table(sim)
            render_telemetry_dashboard(sim)
            st.subheader("Game Log")
            st.text_area("Latest 30", value="\n".join(sim.s.logs[-30:]), height=260)

    with agg_tab:
        render_aggregate_dashboard()

    with rules_tab:
        render_rules_tab()


if __name__ == "__main__":
    main()
