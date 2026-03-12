#!/usr/bin/env python3
"""
Streamlit frontend for AU: Capital Markets.

Template: app_gold_rush.py interaction model
- human seat selectable
- bot seat assignment selectable
- step one turn / autoplay to human
- backend simulator authoritative for legality/execution
"""

from __future__ import annotations

import json
import random
import time
from typing import Dict, List, Optional, Type

import pandas as pd
import streamlit as st

import au_capital_markets_sim as simmod


st.set_page_config(page_title="AU: Capital Markets - Human vs Bots", layout="wide")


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

    def pre_main_secondary(self, sim: simmod.Simulator, pid: int) -> None:
        return

    def post_main_secondary(self, sim: simmod.Simulator, pid: int) -> None:
        return


def available_bot_classes() -> Dict[str, Type[simmod.BaseBot]]:
    out: Dict[str, Type[simmod.BaseBot]] = {}
    reg = getattr(simmod, "BOT_REGISTRY", {})
    if isinstance(reg, dict):
        for bot_id, cls in reg.items():
            if isinstance(cls, type) and issubclass(cls, simmod.BaseBot):
                out[str(bot_id)] = cls
    if not out:
        out[simmod.CapitalMarketsMaster.name] = simmod.CapitalMarketsMaster
    return out


BOT_CLASS_MAP = available_bot_classes()
BOT_IDS = sorted(BOT_CLASS_MAP.keys())
BOT_PRESETS = {
    "Master vs Competitor": {
        0: simmod.CapitalMarketsMaster.name,
        1: simmod.CapitalMarketsMasterCompetitor.name,
        2: simmod.CapitalMarketsMaster.name,
        3: simmod.CapitalMarketsMasterCompetitor.name,
    },
    "All Master": {
        0: simmod.CapitalMarketsMaster.name,
        1: simmod.CapitalMarketsMaster.name,
        2: simmod.CapitalMarketsMaster.name,
        3: simmod.CapitalMarketsMaster.name,
    },
    "All Competitor": {
        0: simmod.CapitalMarketsMasterCompetitor.name,
        1: simmod.CapitalMarketsMasterCompetitor.name,
        2: simmod.CapitalMarketsMasterCompetitor.name,
        3: simmod.CapitalMarketsMasterCompetitor.name,
    },
}
BOT_TURN_DELAY_SEC = 2.0
DISPLAY_PRICE_TRACK = list(simmod.TRACK_LEVELS)


def _fallback_bot_id(preferred: str) -> str:
    if preferred in BOT_CLASS_MAP:
        return preferred
    if simmod.CapitalMarketsMaster.name in BOT_CLASS_MAP:
        return simmod.CapitalMarketsMaster.name
    return BOT_IDS[0]


def ensure_state() -> None:
    ss = st.session_state
    ss.setdefault("sim", None)
    ss.setdefault("human_pid", 0)
    ss.setdefault("round_in_progress", False)
    ss.setdefault("round_first_pid", 0)
    ss.setdefault("turn_offset", 0)
    ss.setdefault("awaiting_human", False)
    ss.setdefault("human_turn_initialized", False)
    ss.setdefault("human_main_taken", False)
    ss.setdefault("human_main_category", "")
    ss.setdefault("bonus_remaining", 0)
    ss.setdefault("bonus_used", 0)
    ss.setdefault("bonus_allowed_categories", [])
    ss.setdefault("game_over", False)
    ss.setdefault("final_results", None)
    ss.setdefault("ui_error", "")
    ss.setdefault("last_bot_action", "")
    ss.setdefault("current_seed", None)
    ss.setdefault("vol_mode", simmod.DEFAULT_VOL_MODE)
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
    return str(value).replace("_", " ").title()


def action_label(a: simmod.Action) -> str:
    if a.kind == "FUTURES":
        return f"Futures {a.mode} x{a.qty}"
    if a.kind == "BANK":
        return f"Bank {a.mode} x{a.qty}"
    return pretty_label(a.kind)


def format_resource(key: str, qty: int) -> str:
    if key == "cash":
        return f"${qty}"
    if key == "gold":
        return f"{qty} Gold Bar{'s' if qty != 1 else ''}"
    return f"{qty} {key}"


def format_card_text(card: simmod.CommerceEventCard) -> str:
    if card.card_type == "SYSTEM":
        if card.system_kind == "SETTLEMENT_DAY":
            return "Settlement Day: resolve all open futures positions."
        if card.system_kind == "INTEREST_DUE":
            return f"Interest Due: pay ${simmod.INTEREST_DUE_PER_TOKEN} per debt token."
        return card.name
    deliver = ", ".join(format_resource(k, q) for k, q in card.inputs)
    receive = ", ".join(format_resource(k, q) for k, q in card.outputs)
    title = card.name.split(":", 1)[0].strip()
    return f"{title}. Deliver {deliver}. Receive {receive}."


def start_new_game(seed: int, human_seat: int, bot_ids_by_seat: List[str], vol_mode: str) -> None:
    bots: List[simmod.BaseBot] = []
    for seat in range(simmod.NUM_PLAYERS):
        if seat == human_seat:
            bots.append(HumanBot())
            continue
        bot_id = bot_ids_by_seat[seat] if seat < len(bot_ids_by_seat) else _fallback_bot_id(simmod.CapitalMarketsMaster.name)
        cls = BOT_CLASS_MAP.get(bot_id, simmod.CapitalMarketsMaster)
        bots.append(cls())

    sim = simmod.Simulator(rng=random.Random(seed), bots=bots, log_enabled=True, vol_mode=vol_mode)

    ss = st.session_state
    ss.sim = sim
    ss.human_pid = int(human_seat)
    ss.round_in_progress = False
    ss.round_first_pid = 0
    ss.turn_offset = 0
    ss.awaiting_human = False
    ss.human_turn_initialized = False
    ss.human_main_taken = False
    ss.human_main_category = ""
    ss.bonus_remaining = 0
    ss.bonus_used = 0
    ss.bonus_allowed_categories = []
    ss.game_over = False
    ss.final_results = None
    ss.ui_error = ""
    ss.last_bot_action = ""
    ss.current_seed = int(seed)
    ss.vol_mode = str(vol_mode)


def validate_after_ui_action(context: str) -> None:
    sim = st.session_state.sim
    if sim is not None:
        sim.validate_state(context)


def finalize_game() -> None:
    ss = st.session_state
    sim: simmod.Simulator = ss.sim
    if sim is None or ss.game_over:
        return

    # Keep frontend step-mode consistent with backend run_game():
    # settle all open futures after the last round and before endgame scoring.
    sim.log("=== FINAL SETTLEMENT (before endgame tally) ===")
    sim.resolve_settlement_day()
    sim.s.counters["settlement_day_resolutions"] += 1
    sim.validate_state("after final settlement before scoring (ui)")
    sim.record_telemetry_snapshot(trigger="final_settlement", active_player=None)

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
    ss.bonus_remaining = 0
    ss.bonus_used = 0
    ss.bonus_allowed_categories = []

    sim.log("=== FINAL SCORES ===")
    for i in range(simmod.NUM_PLAYERS):
        p = sim.s.players[i]
        sim.log(
            f"P{i} {p.bot_name}: NW={nws[i]} cash={p.cash} gold={p.gold_hand} "
            f"debt(Y={p.yellow_debt_tokens},R={p.red_debt_tokens},T={p.debt_tokens}) "
            f"fut(L={p.futures_long},S={p.futures_short}) held_commerce={len(p.commerce_held)}"
        )
    sim.log(f"WINNER: P{winner}")
    sim.record_telemetry_snapshot(trigger="game_end", active_player=None)


def begin_human_turn() -> None:
    ss = st.session_state
    sim: simmod.Simulator = ss.sim
    pid = ss.human_pid
    p = sim.s.players[pid]
    p.bought_upgrade_types_turn.clear()

    sim.log(
        f"  P{pid} {p.bot_name} turn start | cash={p.cash} gold={p.gold_hand} "
        f"debt(Y={p.yellow_debt_tokens},R={p.red_debt_tokens},T={p.debt_tokens}) "
        f"collat(gold={p.gold_collateral},cash={p.cash_collateral}) "
        f"fut(L={p.futures_long},S={p.futures_short}) held={len(p.commerce_held)} "
        f"upg(M={sim.upgrade_count(p, simmod.UPGRADE_MERCHANT)},"
        f"F={sim.upgrade_count(p, simmod.UPGRADE_FINANCIER)}) spot={sim.spot_price()} "
        f"exchange_pool={sim.s.public_gold_pool} external_pool={getattr(sim.s, 'external_gold_pool', 0)}"
    )

    ss.human_turn_initialized = True
    ss.human_main_taken = False
    ss.human_main_category = ""
    ss.bonus_remaining = 0
    ss.bonus_used = 0
    ss.bonus_allowed_categories = []
    validate_after_ui_action("begin_human_turn")


def refresh_human_bonus_state(sim: simmod.Simulator, pid: int) -> None:
    ss = st.session_state
    if not ss.human_main_taken:
        ss.bonus_remaining = 0
        ss.bonus_used = 0
        ss.bonus_allowed_categories = []
        return

    main_cat = str(ss.human_main_category or "")
    if not main_cat:
        ss.bonus_remaining = 0
        ss.bonus_used = 0
        ss.bonus_allowed_categories = []
        return

    p = sim.s.players[pid]
    slots, allowed = sim._allowed_bonus_categories(p, main_cat)
    used = max(0, int(ss.bonus_used))
    rem = max(0, int(slots) - used)
    ss.bonus_remaining = rem
    ss.bonus_allowed_categories = sorted(list(allowed)) if rem > 0 else []


def end_round_cleanup() -> None:
    ss = st.session_state
    sim: simmod.Simulator = ss.sim
    sim.resolve_end_of_round()
    sim.round_spot_history.append(sim.spot_price())
    sim.s.round_index += 1

    ss.round_in_progress = False
    ss.awaiting_human = False
    ss.human_turn_initialized = False
    ss.human_main_taken = False
    ss.human_main_category = ""
    ss.bonus_remaining = 0
    ss.bonus_used = 0
    ss.bonus_allowed_categories = []

    if sim.s.round_index >= simmod.ROUND_TOTAL:
        finalize_game()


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
            sim.resolve_round_events()
            sim.maybe_roll_market_die_round()
            ss.round_first_pid = sim.s.round_index % simmod.NUM_PLAYERS
            ss.turn_offset = 0
            ss.round_in_progress = True
            ss.awaiting_human = False
            ss.human_turn_initialized = False
            ss.human_main_taken = False
            ss.human_main_category = ""
            ss.bonus_remaining = 0
            ss.bonus_used = 0
            ss.bonus_allowed_categories = []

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
        sim.resolve_round_events()
        sim.maybe_roll_market_die_round()
        ss.round_first_pid = sim.s.round_index % simmod.NUM_PLAYERS
        ss.turn_offset = 0
        ss.round_in_progress = True
        ss.awaiting_human = False
        ss.human_turn_initialized = False
        ss.human_main_taken = False
        ss.human_main_category = ""
        ss.bonus_remaining = 0
        ss.bonus_used = 0
        ss.bonus_allowed_categories = []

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


def execute_human_main(action: simmod.Action, category: Optional[str] = None) -> bool:
    ss = st.session_state
    sim: simmod.Simulator = ss.sim
    if sim is None or not is_human_turn():
        st.error("Not currently awaiting a human turn.")
        return False

    pid = ss.human_pid
    refresh_human_bonus_state(sim, pid)

    if ss.human_main_taken and int(ss.bonus_remaining) <= 0:
        st.error("Main action already taken this turn.")
        return False

    if ss.human_main_taken and int(ss.bonus_remaining) > 0:
        allowed = set(ss.bonus_allowed_categories)
        legal = [a for a in sim.legal_main_actions(pid) if sim.action_category(a.kind) in allowed]
    else:
        legal = sim.legal_main_actions(pid)

    if action not in legal:
        st.error("Selected action is not legal right now.")
        return False

    try:
        sim.execute_main_action(pid, action)
        if not ss.human_main_taken:
            ss.human_main_taken = True
            ss.human_main_category = category or sim.action_category(action.kind)
            ss.bonus_used = 0
        else:
            ss.bonus_used = int(ss.bonus_used) + 1
        refresh_human_bonus_state(sim, pid)
        sim.validate_state("after human main action")
        return True
    except simmod.IllegalActionError as e:
        sim.record_illegal_block(pid, f"human main blocked: {e}")
        st.error(str(e))
        return False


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
    ss.bonus_remaining = 0
    ss.bonus_used = 0
    ss.bonus_allowed_categories = []

    validate_after_ui_action("end_human_turn")
    step_bots_until_human()
    return True


def render_top_summary(sim: simmod.Simulator) -> None:
    ss = st.session_state
    round_no = min(sim.s.round_index + 1, simmod.ROUND_TOTAL)
    phase = sim.phase()
    event_name = sim.s.current_event or "(not revealed yet)"
    spot = sim.spot_price()
    fut_px = sim.futures_price() if hasattr(sim, "futures_price") else spot
    total_open_longs = sum(p.futures_long for p in sim.s.players)
    total_open_shorts = sum(p.futures_short for p in sim.s.players)
    total_debt_tokens = sum(int(getattr(p, "debt_tokens", 0)) for p in sim.s.players)

    st.subheader("Price Track")
    cols = st.columns(len(DISPLAY_PRICE_TRACK))
    spot_idx = max(0, min(len(DISPLAY_PRICE_TRACK) - 1, int(sim.s.spot_idx)))
    fut_idx = max(0, min(len(DISPLAY_PRICE_TRACK) - 1, int(getattr(sim.s, "futures_idx", sim.s.spot_idx))))
    for i, col in enumerate(cols):
        col.markdown(f"**{DISPLAY_PRICE_TRACK[i]}**")
        marker = ""
        if i == spot_idx:
            marker += "🟡"
        if i == fut_idx:
            marker += "🟣"
        col.caption(marker if marker else "·")
    st.caption("Legend: 🟡 Spot marker, 🟣 Futures marker")

    st.subheader("Game State")
    g = st.columns(11)
    g[0].metric("Round", f"{round_no}/{simmod.ROUND_TOTAL}")
    g[1].metric("Phase", phase)
    g[2].metric("Spot", spot)
    g[3].metric("Futures Price", fut_px)
    g[4].metric("Exchange Gold Pool", sim.s.public_gold_pool)
    g[5].metric("External Gold Pool", getattr(sim.s, "external_gold_pool", 0))
    g[6].metric("Open Longs", total_open_longs)
    g[7].metric("Open Shorts", total_open_shorts)
    g[8].metric("Debt Tokens", total_debt_tokens)
    g[9].metric("Futures Cards", sim.s.futures_cards_remaining)
    g[10].metric("Commerce Pile", len(sim.s.commerce_pile))

    st.markdown("**Current Commerce-Event**")
    st.info(event_name)

    st.markdown("**Top Commerce Card**")
    if sim.s.commerce_pile:
        st.info(format_card_text(sim.s.commerce_pile[0]))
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
                    f"Cash ${p.cash:,} | Gold {p.gold_hand} | Debt Y/R/T {p.yellow_debt_tokens}/{p.red_debt_tokens}/{p.debt_tokens} | "
                    f"Fut L/S {p.futures_long}/{p.futures_short}"
                )


def render_human_holdings(sim: simmod.Simulator, pid: int) -> None:
    p = sim.s.players[pid]
    st.markdown("**Your Holdings**")
    cols = st.columns(11)
    cols[0].metric("Cash", f"${p.cash:,}")
    cols[1].metric("Gold Bars", p.gold_hand)
    cols[2].metric("Yellow Debt", p.yellow_debt_tokens)
    cols[3].metric("Red Debt", p.red_debt_tokens)
    cols[4].metric("Debt Total", p.debt_tokens)
    cols[5].metric("Gold Collateral", p.gold_collateral)
    cols[6].metric("Cash Collateral", f"${p.cash_collateral:,}")
    cols[7].metric("Futures Long", p.futures_long)
    cols[8].metric("Futures Short", p.futures_short)
    cols[9].metric("Held Commerce", len(p.commerce_held))
    cols[10].metric("Upgrades M/F", f"{sim.upgrade_count(p, simmod.UPGRADE_MERCHANT)}/{sim.upgrade_count(p, simmod.UPGRADE_FINANCIER)}")


def render_secondary_actions(sim: simmod.Simulator, pid: int) -> None:
    p = sim.s.players[pid]
    st.subheader("Secondary Actions")
    c1, c2, c3 = st.columns(3)

    with c1:
        st.markdown("`Buy Upgrade`")
        buyable = [u for u in simmod.ALL_UPGRADES if u not in p.bought_upgrade_types_turn and sim.upgrade_supply_remaining(u) > 0]
        if buyable:
            choice = st.selectbox("Upgrade", buyable, format_func=pretty_label, key="cm_buy_upgrade_choice")
            if st.button("Buy Upgrade", key="cm_buy_upgrade_btn"):
                try:
                    sim.buy_upgrade(pid, choice, free=False)
                    validate_after_ui_action("after human buy upgrade")
                    st.rerun()
                except simmod.IllegalActionError as e:
                    sim.record_illegal_block(pid, f"human buy upgrade blocked: {e}")
                    st.error(str(e))
        else:
            st.caption("No upgrade currently buyable (supply/type/turn constraints).")

    with c2:
        st.markdown("`Repay Debt (Secondary)`")
        repay_types: list[str] = []
        if p.yellow_debt_tokens > 0:
            repay_types.append("YELLOW")
        if p.red_debt_tokens > 0:
            repay_types.append("RED")

        if repay_types:
            debt_type = st.selectbox("Debt Type", repay_types, key="cm_repay_debt_type")
            max_qty = int(p.yellow_debt_tokens if debt_type == "YELLOW" else p.red_debt_tokens)
            pay_opts = []
            if p.cash >= simmod.BANK_REPAY_CASH:
                pay_opts.append("CASH")
            if p.gold_hand >= 1:
                pay_opts.append("GOLD")
            qty = st.number_input(
                "Repay Qty",
                min_value=1,
                max_value=max(1, max_qty),
                value=1,
                step=1,
                key="cm_repay_qty",
            )
            pay_with = st.selectbox(
                "Pay With",
                pay_opts if pay_opts else ["CASH"],
                key="cm_repay_paywith",
                disabled=(len(pay_opts) == 0),
            )
            if st.button("Repay Debt", key="cm_repay_btn", disabled=(len(pay_opts) == 0)):
                try:
                    sim.repay_debt_secondary(pid, debt_type, pay_with, int(qty))
                    validate_after_ui_action("after human repay debt secondary")
                    st.rerun()
                except simmod.IllegalActionError as e:
                    sim.record_illegal_block(pid, f"human repay debt blocked: {e}")
                    st.error(str(e))
        else:
            st.caption("No debt tokens to repay.")

    with c3:
        st.markdown("`Emergency Borrow (Secondary)`")
        debt_type = st.selectbox("Emergency Type", ["YELLOW", "RED"], key="cm_emergency_type")
        if debt_type == "YELLOW":
            max_qty = int(p.gold_hand)
            st.caption(f"Deposit gold collateral: +${simmod.EMERGENCY_BORROW_YELLOW_CASH} cash and +1 yellow debt per gold.")
        else:
            max_cash_qty = int(p.cash // simmod.EMERGENCY_BORROW_RED_CASH)
            max_qty = int(min(max_cash_qty, sim.s.external_gold_pool))
            st.caption(
                f"Deposit ${simmod.EMERGENCY_BORROW_RED_CASH} cash: +1 gold (from external pool) and +1 red debt."
            )
            st.caption(f"External pool available: {sim.s.external_gold_pool}")
        if max_qty > 0:
            qty = st.number_input(
                "Emergency Qty",
                min_value=1,
                max_value=max_qty,
                value=1,
                step=1,
                key="cm_emergency_qty",
            )
            if st.button("Execute Emergency Borrow", key="cm_emergency_btn"):
                try:
                    sim.emergency_borrow_secondary(pid, debt_type, int(qty))
                    validate_after_ui_action("after human emergency borrow secondary")
                    st.rerun()
                except simmod.IllegalActionError as e:
                    sim.record_illegal_block(pid, f"human emergency borrow blocked: {e}")
                    st.error(str(e))
        else:
            st.caption("Emergency borrow currently unavailable for selected type.")


def render_main_actions(sim: simmod.Simulator, pid: int) -> None:
    st.markdown('<div class="section-title">Choose Your Main Action</div>', unsafe_allow_html=True)
    st.caption("Take one main action each turn. Upgrades can grant bonus follow-up actions.")

    ss = st.session_state
    refresh_human_bonus_state(sim, pid)
    bonus_mode = int(ss.bonus_remaining) > 0 and len(ss.bonus_allowed_categories) > 0

    if bonus_mode:
        allowed = set(ss.bonus_allowed_categories)
        legal = [a for a in sim.legal_main_actions(pid) if sim.action_category(a.kind) in allowed]
    else:
        legal = sim.legal_main_actions(pid)

    if not legal:
        if bonus_mode:
            st.info("No legal bonus action available in allowed categories.")
        else:
            st.warning("No legal main action available.")
        return

    legal_pills = "".join(f'<span class="legal-pill">{action_label(a)}</span>' for a in legal)
    if legal_pills:
        st.markdown(legal_pills, unsafe_allow_html=True)

    if ss.human_main_taken and not bonus_mode:
        st.success("Main action complete. You may still do secondary actions, then end turn.")
        return

    if bonus_mode:
        st.info(
            f"Bonus actions available: {int(ss.bonus_remaining)}. "
            f"Allowed categories: {', '.join(ss.bonus_allowed_categories)}."
        )

    allowed_cat = set(ss.bonus_allowed_categories) if bonus_mode else set()

    with st.container(border=True):
        st.markdown("### 🧭 Trade")
        st.caption("Exchange and Commerce")
        locked = bonus_mode and "TRADE" not in allowed_cat
        if locked:
            st.caption("Locked: bonus action categories do not include Trade.")

        cols = st.columns(3)
        with cols[0]:
            b_ok = any(a.kind == "EXCHANGE_BUY" for a in legal)
            if st.button("Exchange Buy", key="cm_buy_btn", disabled=(not b_ok) or locked, use_container_width=True):
                if execute_human_main(simmod.Action("EXCHANGE_BUY", 1), category="TRADE"):
                    st.rerun()
        with cols[1]:
            s_ok = any(a.kind == "EXCHANGE_SELL" for a in legal)
            if st.button("Exchange Sell", key="cm_sell_btn", disabled=(not s_ok) or locked, use_container_width=True):
                if execute_human_main(simmod.Action("EXCHANGE_SELL", 1), category="TRADE"):
                    st.rerun()
        with cols[2]:
            c_ok = any(a.kind == "COMMERCE" for a in legal)
            if st.button("Execute Commerce", key="cm_commerce_btn", disabled=(not c_ok) or locked, use_container_width=True):
                if execute_human_main(simmod.Action("COMMERCE", 1), category="TRADE"):
                    st.rerun()

    with st.container(border=True):
        st.markdown("### 💼 Finance")
        st.caption("Futures and Bank")
        locked = bonus_mode and "FINANCE" not in allowed_cat
        if locked:
            st.caption("Locked: bonus action categories do not include Finance.")

        # Futures row
        f_legal = [a for a in legal if a.kind == "FUTURES"]
        f_modes = sorted({a.mode for a in f_legal})
        futures_mode = st.selectbox("Futures Mode", f_modes if f_modes else ["OPEN_LONG"], key="cm_f_mode", disabled=(len(f_legal)==0) or locked)
        f_qty = sorted({a.qty for a in f_legal if a.mode == futures_mode})
        futures_qty = st.selectbox("Futures Qty", f_qty if f_qty else [1], key="cm_f_qty", disabled=(len(f_qty)==0) or locked)
        if st.button("Execute Futures", key="cm_futures_btn", disabled=(len(f_legal)==0) or locked, use_container_width=True):
            if execute_human_main(simmod.Action("FUTURES", int(futures_qty), str(futures_mode)), category="FINANCE"):
                st.rerun()

        # Bank row
        b_legal = [a for a in legal if a.kind == "BANK"]
        b_modes = sorted({a.mode for a in b_legal})
        bank_mode = st.selectbox(
            "Bank Mode",
            b_modes if b_modes else ["BORROW_YELLOW"],
            key="cm_b_mode",
            disabled=(len(b_legal) == 0) or locked,
        )
        qty_choices = sorted({a.qty for a in b_legal if a.mode == bank_mode})
        bank_qty = st.selectbox(
            "Bank Qty",
            qty_choices if qty_choices else [1],
            key="cm_b_qty",
            disabled=(len(qty_choices) == 0) or locked,
        )
        if st.button("Execute Bank", key="cm_bank_btn", disabled=(len(b_legal)==0) or locked, use_container_width=True):
            if execute_human_main(simmod.Action("BANK", int(bank_qty), str(bank_mode)), category="FINANCE"):
                st.rerun()

    with st.container(border=True):
        st.markdown("### 💵 Capital")
        st.caption("Raise no-strings cash from external capital markets.")
        locked = bonus_mode
        if locked:
            st.caption("Locked during bonus action window (bonus applies to Trade/Finance).")
        rc_ok = any(a.kind == "RAISE_CAPITAL" for a in legal)
        if st.button(
            f"Raise Capital (+${simmod.RAISE_CAPITAL_CASH})",
            key="cm_raise_cap_btn",
            disabled=(not rc_ok) or locked,
            use_container_width=True,
        ):
            if execute_human_main(simmod.Action("RAISE_CAPITAL", 1), category="OTHER"):
                st.rerun()


def render_status_table(sim: simmod.Simulator) -> None:
    rows = []
    for p in sim.s.players:
        rows.append(
            {
                "Player": p.pid,
                "Bot": p.bot_name,
                "Cash": p.cash,
                "Net Worth": sim.net_worth(p.pid),
                "Spot": sim.spot_price(),
                "Gold Bars": p.gold_hand,
                "Yellow Debt": p.yellow_debt_tokens,
                "Red Debt": p.red_debt_tokens,
                "Debt Tokens": p.debt_tokens,
                "Gold Collateral": p.gold_collateral,
                "Cash Collateral": p.cash_collateral,
                "Futures Long": p.futures_long,
                "Futures Short": p.futures_short,
                "Held Commerce": len(p.commerce_held),
                "Merchant": sim.upgrade_count(p, simmod.UPGRADE_MERCHANT),
                "Financier": sim.upgrade_count(p, simmod.UPGRADE_FINANCIER),
                "Eliminated": p.eliminated,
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
                "FuturesPrice": int(s.get("futures_price", s.get("spot_price", 0))),
                "ExchangePool": int(s.get("exchange_pool_gold", 0)),
                "ExternalPool": int(s.get("external_pool_gold", 0)),
                "PlayerGold": int(s.get("total_player_gold", 0)),
                "PlayerCash": int(s.get("total_player_cash", 0)),
                "CommercePile": int(s.get("commerce_pile_size", 0)),
                "CommerceDeckRemaining": int(s.get("commerce_deck_remaining", 0)),
                "FuturesRemaining": int(s.get("futures_deck_remaining", 0) or 0),
                "OpenLongs": int(s.get("total_open_longs", 0)),
                "OpenShorts": int(s.get("total_open_shorts", 0)),
                "DebtTokens": int(s.get("total_debt_tokens", 0)),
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
        st.markdown("**Spot & Futures Price Over Time**")
        st.line_chart(df.set_index("Snapshot")[["Spot", "FuturesPrice"]], height=220)
    with c4:
        st.markdown("**Total Player Cash Over Time**")
        st.line_chart(df.set_index("Snapshot")[["PlayerCash"]], height=220)

    c5, c6 = st.columns(2)
    with c5:
        st.markdown("**Commerce Pile / Deck Over Time**")
        st.line_chart(df.set_index("Snapshot")[["CommercePile", "CommerceDeckRemaining"]], height=220)
    with c6:
        st.markdown("**Open Longs / Shorts / Debt Over Time**")
        st.line_chart(df.set_index("Snapshot")[["OpenLongs", "OpenShorts", "DebtTokens"]], height=220)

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
    st.caption("Averaged telemetry across many simulated Capital Markets games (default by round).")

    preset_name = st.selectbox("Lineup Preset", list(BOT_PRESETS.keys()), index=0, key="cm_agg_preset")
    preset = BOT_PRESETS[preset_name]

    bot_cols = st.columns(simmod.NUM_PLAYERS)
    selected_bot_ids: List[str] = []
    for seat in range(simmod.NUM_PLAYERS):
        default_bot = _fallback_bot_id(preset.get(seat, simmod.CapitalMarketsMaster.name))
        idx = BOT_IDS.index(default_bot) if default_bot in BOT_IDS else 0
        selected = bot_cols[seat].selectbox(f"Seat P{seat}", BOT_IDS, index=idx, key=f"cm_agg_bot_{seat}")
        selected_bot_ids.append(selected)

    c1, c2, c3, c4 = st.columns([1, 1, 1, 1])
    n_games = int(c1.number_input("N Games", min_value=1, value=1000, step=100, key="cm_agg_n_games"))
    agg_seed = int(c2.number_input("Base Seed", min_value=1, value=12345, step=1, key="cm_agg_seed"))
    agg_vol = c3.selectbox("Vol Mode", ["per_round", "per_turn"], index=0, key="cm_agg_vol_mode")
    run_clicked = c4.button("Run Aggregate Simulation", use_container_width=True, key="cm_agg_run_btn")

    if run_clicked:
        factories = [BOT_CLASS_MAP.get(bot_id, simmod.CapitalMarketsMaster) for bot_id in selected_bot_ids]
        with st.spinner(f"Running {n_games} games..."):
            result = simmod.collect_aggregate_telemetry(
                factories=factories,
                requested_games=n_games,
                base_seed=agg_seed,
                vol_mode=agg_vol,
            )
        st.session_state.aggregate_result = result
        st.session_state.aggregate_lineup = selected_bot_ids

    result = st.session_state.aggregate_result
    if not result:
        st.caption("Run a simulation to render aggregate charts.")
        return

    summary = dict(result.get("summary", {}) or {})
    ctop1 = st.columns(6)
    ctop1[0].metric("N Games", int(result.get("n_games", 0)))
    ctop1[1].metric("Avg Final Spot", f"{summary.get('avg_final_spot_price', 0.0):.1f}")
    ctop1[2].metric("Avg Final Exchange Pool", f"{summary.get('avg_final_exchange_pool_gold', 0.0):.2f}")
    ctop1[3].metric("Avg Final External Pool", f"{summary.get('avg_final_external_pool_gold', 0.0):.2f}")
    ctop1[4].metric("Avg Final Player Gold", f"{summary.get('avg_final_total_player_gold', 0.0):.2f}")
    ctop1[5].metric("Avg Final Player Cash", f"{summary.get('avg_final_total_player_cash', 0.0):.2f}")

    ctop2 = st.columns(6)
    ctop2[0].metric("Avg Final Net Worth", f"{summary.get('avg_final_net_worth', 0.0):.2f}")
    ctop2[1].metric("% Exchange Pool Hit Zero", f"{summary.get('pct_games_exchange_pool_hit_zero', 0.0):.1f}%")
    ctop2[2].metric("% Spot Reached 500+", f"{summary.get('pct_games_spot_reached_500_plus', 0.0):.1f}%")
    ctop2[3].metric("% Spot Reached 1000", f"{summary.get('pct_games_spot_reached_1000', 0.0):.1f}%")
    ctop2[4].metric("Avg Open Longs Peak", f"{summary.get('avg_total_open_longs_peak', 0.0):.2f}")
    ctop2[5].metric("Avg Open Shorts Peak / Debt Peak", f"{summary.get('avg_total_open_shorts_peak', 0.0):.2f} / {summary.get('avg_total_debt_peak', 0.0):.2f}")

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

    r1c1, r1c2 = st.columns(2)
    with r1c1:
        st.markdown("**Spot Price Over Time**")
        st.line_chart(ridx[["avg_spot_price"]], height=220)
    with r1c2:
        st.markdown("**Gold States Over Time**")
        st.line_chart(
            ridx[["avg_exchange_pool_gold", "avg_external_pool_gold", "avg_total_player_gold"]],
            height=220,
        )

    r2c1, r2c2 = st.columns(2)
    with r2c1:
        st.markdown("**Cash Over Time**")
        st.line_chart(ridx[["avg_total_player_cash", "avg_player_cash"]], height=220)
    with r2c2:
        st.markdown("**Futures Exposure Over Time**")
        st.line_chart(ridx[["avg_total_open_longs", "avg_total_open_shorts"]], height=220)

    r3c1, r3c2 = st.columns(2)
    with r3c1:
        st.markdown("**Debt / Bank Over Time**")
        st.line_chart(
            ridx[
                [
                    "avg_total_debt_tokens",
                    "avg_bank_borrow_cash_this_round",
                    "avg_bank_borrow_gold_this_round",
                    "avg_bank_repay_this_round",
                ]
            ],
            height=220,
        )
    with r3c2:
        st.markdown("**Commerce Over Time**")
        st.line_chart(ridx[["avg_commerce_pile_size", "avg_commerce_deck_remaining"]], height=220)

    r4c1, r4c2 = st.columns(2)
    with r4c1:
        st.markdown("**Action Usage Over Time**")
        st.line_chart(
            ridx[
                [
                    "avg_exchange_buys_this_round",
                    "avg_exchange_sells_this_round",
                    "avg_commerce_fulfilled_this_round",
                    "avg_futures_long_opened_this_round",
                    "avg_futures_short_opened_this_round",
                    "avg_raise_capital_actions_this_round",
                ]
            ],
            height=220,
        )
    with r4c2:
        st.markdown("**Scarcity / Market Pressure**")
        st.line_chart(
            ridx[
                [
                    "avg_auto_commerce_market_gold_removed_this_round",
                    "avg_auto_commerce_market_gold_added_this_round",
                    "avg_exchange_pool_gold",
                ]
            ],
            height=220,
        )

    r5c1, r5c2 = st.columns(2)
    with r5c1:
        st.markdown("**Net Worth Over Time**")
        nw_cols = ["avg_player_net_worth"] + [f"avg_net_worth_p{i}" for i in range(simmod.NUM_PLAYERS)]
        existing = [c for c in nw_cols if c in ridx.columns]
        st.line_chart(ridx[existing], height=220)
    with r5c2:
        st.markdown("**System Event Timeline**")
        st.line_chart(
            ridx[
                [
                    "avg_settlement_events_triggered",
                    "avg_interest_due_events_triggered",
                    "avg_market_die_result_this_round",
                ]
            ],
            height=220,
        )

    st.markdown("**Aggregate Export**")
    exp1, exp2 = st.columns(2)
    exp1.download_button(
        "Download Aggregate CSV",
        data=df.to_csv(index=False).encode("utf-8"),
        file_name=f"capital_markets_aggregate_n{int(result.get('n_games', 0))}.csv",
        mime="text/csv",
        use_container_width=True,
    )
    exp2.download_button(
        "Download Aggregate JSON",
        data=json.dumps(result, indent=2).encode("utf-8"),
        file_name=f"capital_markets_aggregate_n{int(result.get('n_games', 0))}.json",
        mime="application/json",
        use_container_width=True,
    )

    with st.expander("Aggregate Counters"):
        st.json(result.get("aggregate_counters", {}))


def render_rules_tab() -> None:
    st.header("Rules")

    st.info(
        "**Quick Reference**\n\n"
        f"- **Goal:** finish with the highest Net Worth after {simmod.ROUND_TOTAL} rounds.\n"
        "- **Main actions:** Exchange, Commerce, Futures, Bank, Raise Capital.\n"
        "- **Price moves from:** Exchange trades, end-of-round market auto-commerce, market die (Early/Late/Bear).\n"
        "- **Futures marker:** separate from Spot, starts at 100 on the same track.\n"
        "- **Settlement Day:** futures settle at phase starts (Late and Bear) and once more after the final commerce draw, before endgame scoring."
    )

    st.markdown(
        "**Jump to:** "
        "[Overview](#overview) | "
        "[Actions](#main-actions) | "
        "[Price Movement](#price-movement) | "
        "[Gold States](#gold-states) | "
        "[Phases](#phases) | "
        "[Upgrades](#upgrades) | "
        "[Endgame](#end-of-game-scoring)"
    )

    st.subheader("Overview")
    st.markdown(
        "AU: Capital Markets is the finance-focused side of the game. "
        "Players compete through market timing, exchange liquidity, commerce conversion, futures positioning, and bank leverage. "
        "There is no mine/smelt domain on this side."
    )

    st.subheader("Objective")
    st.markdown(
        "At game end, highest Net Worth wins. "
        "Futures are settled first, then Net Worth is tallied as:\n\n"
        "```text\n"
        "Net Worth =\n"
        "cash\n"
        "+ (gold_hand × current_gold_price)\n"
        "- (100 × red_debt_tokens)\n"
        f"+ ((current_gold_price - {simmod.YELLOW_DEBT_NW_SPOT_REFERENCE}) × yellow_debt_tokens)\n"
        "```"
    )

    st.subheader("Game Setup")
    st.markdown(
        f"- Players: `{simmod.NUM_PLAYERS}`\n"
        f"- Starting cash: `${simmod.START_CASH}`\n"
        f"- Starting gold in hand: `{simmod.START_GOLD_HAND}`\n"
        f"- Total physical gold: `{simmod.GOLD_SUPPLY_TOTAL}`\n"
        f"- Exchange Pool at start: `{simmod.PUBLIC_GOLD_POOL_START}`\n"
        f"- External Pool at start: `{simmod.EXTERNAL_GOLD_POOL_START}`\n"
        f"- Price track: `{', '.join(str(x) for x in simmod.TRACK_LEVELS)}` (starts at `{simmod.TRACK_LEVELS[simmod.INITIAL_SPOT_INDEX]}`)\n"
        f"- Futures cards: `{simmod.FUTURES_CARDS_TOTAL}`\n"
        f"- Commerce/Event deck size: `{simmod.COMMERCE_EVENT_DECK_TOTAL}`"
    )

    st.subheader("Turn Structure")
    st.markdown(
        f"Each round reveals Commerce-Event cards by phase: "
        f"Early `{simmod.EVENT_DRAWS_PER_PHASE.get('EARLY', 1)}` / "
        f"Late `{simmod.EVENT_DRAWS_PER_PHASE.get('LATE', 1)}` / "
        f"Bear `{simmod.EVENT_DRAWS_PER_PHASE.get('BEAR', 1)}`.\n\n"
        "Contracts are added to the top of the commerce pile. "
        "System cards resolve immediately if present.\n\n"
        f"Market die mode default is `{simmod.DEFAULT_VOL_MODE}` and applies in Early/Late/Bear.\n\n"
        "First player rotates each round (`round_index % num_players`) and play proceeds clockwise."
    )

    st.subheader("Main Actions")
    st.markdown("### Exchange")
    st.markdown(
        "- **Buy 1 Gold:** pay current spot, take 1 gold from Exchange Pool, spot `+1`.\n"
        "- **Sell 1 Gold:** give 1 gold to Exchange Pool, receive current spot cash, spot `-1`.\n"
        "- Buy is illegal if Exchange Pool has no gold."
    )

    st.markdown("### Commerce")
    st.markdown(
        "- You can fulfill only the **top** contract if legal.\n"
        "- If you **pay gold**, gold moves from your hand to the **External Pool**.\n"
        "- If you **receive gold**, gold moves from **External Pool** to your hand.\n"
        "- Player-fulfilled commerce does not directly move spot."
    )
    st.markdown(
        "**End-of-round market auto-resolution:** unfulfilled cash/gold contracts are auto-resolved by pools when possible.\n"
        "- Demand shape (`gold -> cash`): remove gold from Exchange Pool to External Pool, consume card, spot `+1` per resolved card.\n"
        "- Supply shape (`cash -> gold`): move gold from External Pool to Exchange Pool, consume card, spot `-1` per resolved card.\n"
        "- If required pool is insufficient, card remains in pile."
    )

    st.markdown("### Futures")
    st.markdown(
        f"- Per futures action, quantity limit is `{simmod.FUTURES_ACTION_LIMIT}`.\n"
        f"- Futures use a **separate futures price marker** on the same track (starts at `{simmod.TRACK_LEVELS[simmod.INITIAL_FUTURES_INDEX]}`).\n"
        "- **OPEN_LONG:** pay `futures_price * qty`, gain long contracts, then futures marker `+1`.\n"
        "- **OPEN_SHORT:** receive `futures_price * qty`, gain short contracts, then futures marker `-1`.\n"
        "- **CLOSE_LONG:** receive `futures_price * qty`, reduce long contracts, then futures marker `-1`.\n"
        "- **CLOSE_SHORT:** pay `futures_price * qty`, reduce short contracts, then futures marker `+1`.\n"
        "- Futures actions do not directly move spot."
    )

    st.markdown("### Bank")
    st.markdown(
        f"- **BORROW_YELLOW (main):** post 1 gold collateral per token, gain `${simmod.BANK_BORROW_CASH}` cash per token.\n"
        f"- **BORROW_RED (main):** post `${simmod.BANK_BORROW_CASH}` cash collateral per token, receive 1 gold per token from External Pool.\n"
        f"- Main BANK action supports up to `{simmod.BANK_ACTION_TOKEN_LIMIT}` tokens in one action.\n"
        "- If External Pool is empty, red borrow is illegal."
    )
    st.markdown(
        "**Bank-related secondary actions:**\n"
        f"- **Repay RED debt:** with `${simmod.BANK_REPAY_CASH}` cash or 1 gold per token; releases `${simmod.BANK_REPAY_CASH}` collateral.\n"
        f"- **Repay YELLOW debt:** with `${simmod.BANK_REPAY_CASH}` cash (release 1 collateral gold) or with 1 gold per token.\n"
        f"- **Emergency Borrow YELLOW:** deposit gold, gain `${simmod.EMERGENCY_BORROW_YELLOW_CASH}` + yellow debt token.\n"
        f"- **Emergency Borrow RED:** deposit `${simmod.EMERGENCY_BORROW_RED_CASH}`, gain 1 gold from External Pool + red debt token."
    )

    st.markdown("### Raise Capital")
    st.markdown(f"- Gain `${simmod.RAISE_CAPITAL_CASH}`. Always legal fallback action.")

    st.subheader("Price Movement")
    st.markdown(
        "- Exchange buy/sell moves spot (`+1` / `-1`).\n"
        "- End-of-round auto-commerce demand/supply moves spot (`+1` / `-1` per resolved card).\n"
        f"- Market die in Early/Late/Bear uses steps `{list(simmod.MARKET_DIE_STEPS)}`.\n"
        "- Futures and Bank actions do not directly move spot."
    )
    st.warning("Price only moves from Exchange trades, auto-commerce market resolution, and market die rolls.")

    st.subheader("Gold States")
    st.markdown(
        "- **Player-held gold:** gold in a player’s hand (plus collateral tracked on player board).\n"
        "- **Exchange Pool:** market liquidity available for Exchange buys.\n"
        "- **External Pool:** world reserve used by commerce payouts and red-bank borrowing.\n\n"
        "Gold is conserved across these pools by invariant checks."
    )
    st.info("Exchange Pool gold is market liquidity. Low pool means tighter buy access and stronger scarcity pressure.")

    st.subheader("Phases")
    st.markdown(
        f"- **Early Bull** (rounds 1-{simmod.ROUND_PHASE_SIZE}): 1 card drawn each round.\n"
        f"- **Late Bull** (rounds {simmod.ROUND_PHASE_SIZE + 1}-{simmod.ROUND_PHASE_SIZE * 2}): 2 cards drawn each round; market die active.\n"
        f"- **Bear Market** (rounds {simmod.ROUND_PHASE_SIZE * 2 + 1}-{simmod.ROUND_TOTAL}): 1 card drawn each round; market die active.\n"
        "- Market die is active in all phases (Early/Late/Bear)."
    )

    st.subheader("Settlement Day / Interest Due")
    st.markdown(
        "Under current implementation, these are phase-start system triggers:\n"
        "- **Start of Late Bull (after first card draw):** Settlement Day auto-resolves all open futures.\n"
        "- **Start of Bear (after first card draw):** Settlement Day auto-resolves all open futures, then Interest Due auto-resolves.\n"
        "- **After the final round (after the last commerce draw):** Settlement Day resolves again before final Net Worth scoring.\n"
        f"- **Interest Due cost:** `${simmod.INTEREST_DUE_PER_TOKEN}` per debt token.\n\n"
        "Settlement mechanics:\n"
        "- Shorts deliver gold to Exchange Pool; missing gold falls back to cash obligation at spot.\n"
        "- Longs receive gold from Exchange Pool; missing gold falls back to cash payout at spot."
    )

    st.subheader("Upgrades")
    st.markdown(
        f"- **Merchant** (`${simmod.UPGRADE_COSTS[simmod.UPGRADE_MERCHANT]}`): gives bonus **Trade** actions in the same turn "
        "(Exchange/Commerce only), equal to Merchant copies.\n"
        f"- **Financier** (`${simmod.UPGRADE_COSTS[simmod.UPGRADE_FINANCIER]}`): gives bonus **Finance** actions in the same turn "
        "(Futures/Bank only), equal to Financier copies.\n"
        f"- Supply: `{simmod.UPGRADE_SUPPLY_PER_TYPE}` copies per type.\n"
        "- Purchase limit: max one of each upgrade type per player turn."
    )

    st.subheader("End of Game / Scoring")
    st.markdown(
        f"Game ends after round `{simmod.ROUND_TOTAL}`. "
        "Before scoring, all open futures are settled one final time. "
        "Highest Net Worth wins; ties are broken randomly by the simulator."
    )

    with st.expander("Current Commerce Deck (as implemented)"):
        cards = simmod.build_phase_cards(random.Random(0))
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

    st.markdown('<div class="title">AU: Capital Markets</div>', unsafe_allow_html=True)
    st.markdown('<div class="subtitle">Play vs Bots</div>', unsafe_allow_html=True)

    with st.sidebar:
        st.header("New Game")
        seed = st.number_input("Seed", value=20260304, step=1, format="%d")
        randomize = st.checkbox("Randomize seed each New Game", value=True)
        human_seat = int(
            st.selectbox("Your seat", list(range(simmod.NUM_PLAYERS)), index=0, format_func=lambda x: f"P{x}")
        )
        vol_mode = st.selectbox("Vol Mode", ["per_round", "per_turn"], index=0)

        preset_name = st.selectbox("Preset", list(BOT_PRESETS.keys()), index=0)
        preset = BOT_PRESETS[preset_name]

        if st.button("Apply Preset", use_container_width=True):
            for seat in range(simmod.NUM_PLAYERS):
                st.session_state[f"cm_bot_{seat}"] = _fallback_bot_id(preset.get(seat, simmod.CapitalMarketsMaster.name))
            st.rerun()

        chosen_by_seat: List[str] = []
        for seat in range(simmod.NUM_PLAYERS):
            if seat == human_seat:
                st.caption(f"P{seat}: Human")
                chosen_by_seat.append("Human")
                continue
            default_bot = _fallback_bot_id(preset.get(seat, simmod.CapitalMarketsMaster.name))
            idx = BOT_IDS.index(default_bot) if default_bot in BOT_IDS else 0
            bot_id = st.selectbox(f"P{seat} bot", BOT_IDS, index=idx, key=f"cm_bot_{seat}")
            chosen_by_seat.append(bot_id)

        if st.button("Start New Game", use_container_width=True):
            start_seed = random.SystemRandom().randint(1, 2_147_483_647) if randomize else int(seed)
            start_new_game(start_seed, human_seat=human_seat, bot_ids_by_seat=chosen_by_seat, vol_mode=vol_mode)
            st.rerun()

        if st.session_state.current_seed is not None:
            st.caption(f"Current game seed: {st.session_state.current_seed}")
        st.caption(f"Vol mode: {st.session_state.vol_mode}")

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
                winner = fr.get("winner")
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
                            "Yellow Debt": p.yellow_debt_tokens,
                            "Red Debt": p.red_debt_tokens,
                            "Debt Tokens": p.debt_tokens,
                            "Gold Collateral": p.gold_collateral,
                            "Cash Collateral": p.cash_collateral,
                            "Futures Long": p.futures_long,
                            "Futures Short": p.futures_short,
                            "Held Commerce": len(p.commerce_held),
                            "Eliminated": p.eliminated,
                            "Elimination Cause": p.elimination_cause,
                        }
                    )
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
            else:
                pid = current_turn_pid()
                if is_human_turn():
                    st.info(
                        f"Human turn (P{st.session_state.human_pid}): take secondary actions, then one main action. "
                        "If bonus actions are available, take them or end turn to skip."
                    )
                    render_main_actions(sim, st.session_state.human_pid)
                    render_secondary_actions(sim, st.session_state.human_pid)
                    if st.button("End Human Turn", key="cm_end_human_turn_btn", use_container_width=True):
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
