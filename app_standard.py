#!/usr/bin/env python3
"""
Streamlit frontend for AU: Standard Version.

Human seat is selectable (P0-P3). Backend simulator is authoritative for legality/execution.
"""

from __future__ import annotations

import random
import time
from collections import Counter
from typing import Dict, List, Optional, Type

import pandas as pd
import streamlit as st

import au_standard_sim as simmod


st.set_page_config(page_title="AU: Standard Version - Human vs Bots", layout="wide")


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
        col.caption("⬤" if i == marker_idx else "·")

    st.subheader("Game State")
    g = st.columns(7)
    g[0].metric("Round", f"{round_no}/{simmod.ROUND_TOTAL}")
    g[1].metric("Phase", phase)
    g[2].metric("Spot", spot)
    g[3].metric("Gold Supply", sim.s.gold_supply_remaining)
    g[4].metric("Ore Deck", len(sim.s.ore_deck))
    g[5].metric("Commerce Pile", len(sim.s.commerce_pile))
    g[6].metric("Turn", ss.turn_offset + 1 if ss.round_in_progress else 0)

    st.markdown("**Current Commerce-Event(s)**")
    st.info(event_name)

    st.markdown("**Top Commerce**")
    if sim.s.commerce_pile:
        st.info(format_contract_text(sim.s.commerce_pile[0]))
    else:
        st.info("No commerce contracts available.")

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
            if ref_ok:
                refinable = []
                for idx, card in enumerate(p.ore_hand):
                    info = simmod.ORE_CARD_DEFS.get(card, {})
                    if info.get("refinable", False):
                        refinable.append((idx, card, sim.smelt_cost(card)))
                labels = [f"[{idx}] {card} (cost ${cost})" for idx, card, cost in refinable]
                selected = st.selectbox("Smelt Ore Card", [""] + labels, key="std_refine_card")
                if st.button("Execute Smelt", key="std_refine_btn", disabled=locked, use_container_width=True):
                    if not selected:
                        st.error("Select one smeltable ore card.")
                    else:
                        try:
                            idx = int(selected.split("]", 1)[0][1:])
                            sim.execute_refine_selected(pid, [idx])
                            sim.validate_state("after human selected smelt")
                            if bonus_mode:
                                ss.bonus_used = int(ss.bonus_used) + 1
                                refresh_human_bonus_state(sim, pid)
                            else:
                                ss.human_main_taken = True
                                ss.human_main_category = "PRODUCE"
                                ss.bonus_used = 0
                                refresh_human_bonus_state(sim, pid)
                            st.rerun()
                        except (ValueError, simmod.IllegalActionError) as e:
                            sim.record_illegal_block(pid, f"human selected smelt blocked: {e}")
                            st.error(str(e))
            else:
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
            if st.button("Execute Commerce", key="std_commerce_btn", disabled=(not c_ok) or locked, use_container_width=True):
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


def main() -> None:
    ensure_state()
    inject_theme()
    st.markdown('<div class="title">AU: Standard Version</div>', unsafe_allow_html=True)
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
                    "Gold Bars": p.gold_hand,
                    "Held Commerce": len(p.commerce_held),
                    "Ore Cards": len(p.ore_hand),
                }
            )
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    else:
        pid = current_turn_pid()
        if is_human_turn():
            st.info(f"Human turn (P{st.session_state.human_pid}): take any number of secondary actions, then exactly one main action.")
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

    st.subheader("Game Log")
    st.text_area("Latest 30", value="\n".join(sim.s.logs[-30:]), height=260)


if __name__ == "__main__":
    main()
