import goldRushSource from "./python/au_gold_rush_sim.py?raw";
import capitalMarketsSource from "./python/au_capital_markets_sim.py?raw";

const PYODIDE_INDEX_URL = "https://cdn.jsdelivr.net/pyodide/v0.27.5/full/";

const BRIDGE_SOURCE = String.raw`
import json
import random
import sys
import traceback

if "/" not in sys.path:
    sys.path.append("/")

import au_gold_rush_sim as gr
import au_capital_markets_sim as cm

GAMES = {}
NEXT_GAME_ID = 1


class HumanBotGR(gr.BaseBot):
    name = "Human"

    def __init__(self):
        super().__init__()
        self.pending_action = None
        self.pending_followup_actions = []

    def pre_main_secondary(self, sim, pid):
        return

    def post_main_secondary(self, sim, pid):
        return

    def choose_main_action(self, sim, pid, legal):
        if self.pending_action in legal:
            return self.pending_action
        return legal[0]

    def choose_followup_action(self, sim, pid, category, legal, step_index):
        if self.pending_followup_actions:
            act = self.pending_followup_actions.pop(0)
            if act in legal:
                return act
        return None


class HumanBotCM(cm.BaseBot):
    name = "Human"

    def pre_main_secondary(self, sim, pid):
        return

    def post_main_secondary(self, sim, pid):
        return


def _fallback_bot_id(game_type):
    if game_type == "gold_rush":
        if "Balanced" in gr.BOT_REGISTRY:
            return "Balanced"
        bot_ids = sorted(str(k) for k in gr.BOT_REGISTRY.keys())
        return bot_ids[0]
    if cm.CapitalBalancedBot.name in cm.BOT_REGISTRY:
        return cm.CapitalBalancedBot.name
    bot_ids = sorted(str(k) for k in cm.BOT_REGISTRY.keys())
    return bot_ids[0]


def _resource_text(key, qty):
    if key == "cash":
        return f"\${qty}"
    if key == "gold":
        return f"{qty} Gold Bar{'s' if qty != 1 else ''}"
    if key == "diamond":
        return f"{qty} Diamond{'s' if qty != 1 else ''}"
    if key == "ore_any":
        return f"{qty} Ore Card{'s' if qty != 1 else ''}"
    return f"{qty} {key}"


def _gold_contract_text(contract):
    deliver = ", ".join(_resource_text(k, q) for k, q in contract.inputs)
    receive = ", ".join(_resource_text(k, q) for k, q in contract.outputs)
    title = str(contract.name).split(":", 1)[0].strip()
    return f"{title}. Deliver {deliver}. Receive {receive}."


def _capital_card_text(card):
    if str(card.card_type) == "SYSTEM":
        return str(card.name)
    deliver = ", ".join(_resource_text(k, q) for k, q in card.inputs)
    receive = ", ".join(_resource_text(k, q) for k, q in card.outputs)
    title = str(card.name).split(":", 1)[0].strip()
    return f"{title}. Deliver {deliver}. Receive {receive}."


def _action_dict(game_type, sim, action):
    kind = str(action.kind)
    out = {
        "kind": kind,
        "qty": int(getattr(action, "qty", 1)),
        "mode": str(getattr(action, "mode", "")),
    }
    if hasattr(sim, "action_category"):
        out["category"] = str(sim.action_category(kind))
    else:
        out["category"] = ""
    return out


def _decode_action(game_type, payload):
    kind = str(payload.get("kind", "")).strip()
    qty = int(payload.get("qty", 1))
    mode = str(payload.get("mode", ""))
    if game_type == "gold_rush":
        return gr.Action(kind=kind, qty=qty, mode=mode)
    return cm.Action(kind=kind, qty=qty, mode=mode)


def _player_snapshot_gold(sim, p):
    return {
        "pid": int(p.pid),
        "bot_name": str(p.bot_name),
        "cash": int(p.cash),
        "gold_hand": int(p.gold_hand),
        "ore_count": int(len(p.ore_hand)),
        "ore_cards": [str(x) for x in p.ore_hand],
        "commerce_held": int(len(p.commerce_held)),
        "upgrades_industrialist": int(sim.upgrade_count(p, gr.UPGRADE_INDUSTRIALIST)),
        "upgrades_merchant": int(sim.upgrade_count(p, gr.UPGRADE_MERCHANT)),
        "illegal_blocked": int(p.illegal_blocked_total),
        "net_worth": int(sim.net_worth(p.pid)),
    }


def _player_snapshot_capital(sim, p):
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
        "upgrades_merchant": int(sim.upgrade_count(p, cm.UPGRADE_MERCHANT)),
        "upgrades_financier": int(sim.upgrade_count(p, cm.UPGRADE_FINANCIER)),
        "upgrades_magnate": int(sim.upgrade_count(p, cm.UPGRADE_MAGNATE)),
        "illegal_blocked": int(p.illegal_blocked_total),
        "eliminated": bool(p.eliminated),
        "elimination_cause": str(p.elimination_cause),
        "net_worth": int(sim.net_worth(p.pid)),
    }


def _ensure_human_turn(game_id, pid):
    rec = GAMES[game_id]
    if int(pid) != int(rec.get("human_pid", -1)):
        raise ValueError("Secondary action allowed for human seat only")
    return rec["sim"]


def _snapshot(game_id):
    rec = GAMES[game_id]
    game_type = rec["type"]
    sim = rec["sim"]

    if game_type == "gold_rush":
        top_text = "No commerce contracts available."
        if sim.s.commerce_pile:
            top_text = _gold_contract_text(sim.s.commerce_pile[0])
        return {
            "game_type": game_type,
            "round_index": int(sim.s.round_index),
            "round_total": int(gr.ROUND_TOTAL),
            "num_players": int(gr.NUM_PLAYERS),
            "phase": str(sim.phase()),
            "spot_price": int(sim.spot_price()),
            "spot_idx": int(sim.s.spot_idx),
            "track_levels": [int(x) for x in gr.TRACK_LEVELS],
            "current_event": str(sim.s.current_event or "(not revealed yet)"),
            "top_commerce_text": top_text,
            "public_gold_pool": int(sim.s.public_gold_pool),
            "gold_exchange_pool": int(getattr(sim.s, "gold_exchange_pool", sim.s.public_gold_pool)),
            "gold_supply_remaining": int(sim.s.gold_supply_remaining),
            "ore_deck_remaining": int(len(sim.s.ore_deck)),
            "commerce_pile_size": int(len(sim.s.commerce_pile)),
            "players": [_player_snapshot_gold(sim, p) for p in sim.s.players],
        }

    top_text = "No commerce contracts available."
    if sim.s.commerce_pile:
        top_text = _capital_card_text(sim.s.commerce_pile[0])
    return {
        "game_type": game_type,
        "round_index": int(sim.s.round_index),
        "round_total": int(cm.ROUND_TOTAL),
        "num_players": int(cm.NUM_PLAYERS),
        "phase": str(sim.phase()),
        "spot_price": int(sim.spot_price()),
        "spot_idx": int(sim.s.spot_idx),
        "track_levels": [int(x) for x in cm.TRACK_LEVELS],
        "current_event": str(sim.s.current_event or "(not revealed yet)"),
        "top_commerce_text": top_text,
        "public_gold_pool": int(sim.s.public_gold_pool),
        "external_gold_pool": int(sim.s.external_gold_pool),
        "futures_cards_remaining": int(sim.s.futures_cards_remaining),
        "commerce_pile_size": int(len(sim.s.commerce_pile)),
        "players": [_player_snapshot_capital(sim, p) for p in sim.s.players],
    }


def _make_game_info(game_type):
    if game_type == "gold_rush":
        bot_ids = sorted(str(k) for k in gr.BOT_REGISTRY.keys())
        return {
            "game_type": game_type,
            "constants": {
                "num_players": int(gr.NUM_PLAYERS),
                "round_total": int(gr.ROUND_TOTAL),
                "track_levels": [int(x) for x in gr.TRACK_LEVELS],
            },
            "bot_ids": bot_ids,
            "default_bot": _fallback_bot_id(game_type),
            "vol_modes": ["per_round"],
        }

    bot_ids = sorted(str(k) for k in cm.BOT_REGISTRY.keys())
    return {
        "game_type": game_type,
        "constants": {
            "num_players": int(cm.NUM_PLAYERS),
            "round_total": int(cm.ROUND_TOTAL),
            "track_levels": [int(x) for x in cm.TRACK_LEVELS],
        },
        "bot_ids": bot_ids,
        "default_bot": _fallback_bot_id(game_type),
        "vol_modes": ["per_round", "per_turn"],
    }


def _create_game(payload):
    global NEXT_GAME_ID

    game_type = str(payload.get("game_type", "gold_rush"))
    seed = int(payload.get("seed", 12345))
    human_seat = int(payload.get("human_seat", 0))
    bot_ids_by_seat = list(payload.get("bot_ids_by_seat") or [])

    if game_type == "gold_rush":
        bots = []
        human_bot = None
        fallback = _fallback_bot_id(game_type)
        for seat in range(gr.NUM_PLAYERS):
            if seat == human_seat:
                human_bot = HumanBotGR()
                bots.append(human_bot)
                continue
            preferred = bot_ids_by_seat[seat] if seat < len(bot_ids_by_seat) else fallback
            cls = gr.BOT_REGISTRY.get(str(preferred), gr.BalancedBot)
            bots.append(cls())
        sim = gr.Simulator(rng=random.Random(seed), bots=bots, log_enabled=True)
    elif game_type == "capital_markets":
        vol_mode = str(payload.get("vol_mode", cm.DEFAULT_VOL_MODE))
        if vol_mode not in ("per_round", "per_turn"):
            vol_mode = cm.DEFAULT_VOL_MODE
        bots = []
        human_bot = None
        fallback = _fallback_bot_id(game_type)
        for seat in range(cm.NUM_PLAYERS):
            if seat == human_seat:
                human_bot = HumanBotCM()
                bots.append(human_bot)
                continue
            preferred = bot_ids_by_seat[seat] if seat < len(bot_ids_by_seat) else fallback
            cls = cm.BOT_REGISTRY.get(str(preferred), cm.CapitalBalancedBot)
            bots.append(cls())
        sim = cm.Simulator(rng=random.Random(seed), bots=bots, log_enabled=True, vol_mode=vol_mode)
    else:
        raise ValueError(f"Unknown game_type: {game_type}")

    game_id = NEXT_GAME_ID
    NEXT_GAME_ID += 1
    GAMES[game_id] = {
        "type": game_type,
        "sim": sim,
        "human_pid": human_seat,
        "human_bot": human_bot,
    }
    return {"game_id": game_id}


def _finalize(game_id):
    rec = GAMES[game_id]
    game_type = rec["type"]
    sim = rec["sim"]

    if game_type == "gold_rush":
        sim.maybe_force_final_futures_settlement()
        num_players = gr.NUM_PLAYERS
    else:
        num_players = cm.NUM_PLAYERS

    net_worths = [int(sim.net_worth(i)) for i in range(num_players)]
    best = max(net_worths)
    top = [i for i, v in enumerate(net_worths) if v == best]
    winner = int(sim.rng.choice(top))
    return {"winner": winner, "net_worths": net_worths}


def _human_turn_start_log(game_id, pid):
    rec = GAMES[game_id]
    game_type = rec["type"]
    sim = rec["sim"]
    p = sim.s.players[pid]
    p.bought_upgrade_types_turn.clear()

    if game_type == "gold_rush":
        hb = rec.get("human_bot")
        if hb is not None:
            hb.pending_followup_actions = []
        sim.log(
            f"  P{pid} {p.bot_name} turn start | cash={p.cash} gold={p.gold_hand} ore={len(p.ore_hand)} "
            f"held={len(p.commerce_held)} upg(I={sim.upgrade_count(p, gr.UPGRADE_INDUSTRIALIST)},"
            f"M={sim.upgrade_count(p, gr.UPGRADE_MERCHANT)}) spot={sim.spot_price()}"
        )
        return {"ok": True}

    p.sync_debt_totals()
    sim.log(
        f"  P{pid} {p.bot_name} turn start | cash={p.cash} gold={p.gold_hand} "
        f"debt(Y={p.yellow_debt_tokens},R={p.red_debt_tokens},T={p.debt_tokens}) "
        f"collat(gold={p.gold_collateral},cash={p.cash_collateral}) "
        f"fut(L={p.futures_long},S={p.futures_short}) held={len(p.commerce_held)} "
        f"upg(M={sim.upgrade_count(p, cm.UPGRADE_MERCHANT)},"
        f"F={sim.upgrade_count(p, cm.UPGRADE_FINANCIER)},"
        f"G={sim.upgrade_count(p, cm.UPGRADE_MAGNATE)}) spot={sim.spot_price()} "
        f"exchange_pool={sim.s.public_gold_pool} external_pool={sim.s.external_gold_pool}"
    )
    return {"ok": True}


def bridge_call(cmd, payload_json="{}"):
    try:
        payload = json.loads(payload_json or "{}")
        cmd = str(cmd)

        if cmd == "game_info":
            game_type = str(payload.get("game_type", "gold_rush"))
            return json.dumps({"ok": True, "data": _make_game_info(game_type)})

        if cmd == "create_game":
            return json.dumps({"ok": True, "data": _create_game(payload)})

        game_id = int(payload.get("game_id", 0))
        if game_id not in GAMES:
            raise ValueError(f"Unknown game_id: {game_id}")
        rec = GAMES[game_id]
        game_type = rec["type"]
        sim = rec["sim"]

        if cmd == "snapshot":
            return json.dumps({"ok": True, "data": _snapshot(game_id)})

        if cmd == "logs":
            start = max(0, int(payload.get("start", 0)))
            lines = [str(x) for x in sim.s.logs[start:]]
            return json.dumps({"ok": True, "data": {"lines": lines, "next_index": start + len(lines)}})

        if cmd == "resolve_round_events":
            sim.resolve_round_events()
            return json.dumps({"ok": True, "data": {"ok": True}})

        if cmd == "maybe_roll_market_die_round":
            sim.maybe_roll_market_die_round()
            return json.dumps({"ok": True, "data": {"ok": True}})

        if cmd == "maybe_roll_market_die_turn":
            pid = int(payload.get("pid", 0))
            sim.maybe_roll_market_die_turn(pid)
            return json.dumps({"ok": True, "data": {"ok": True}})

        if cmd == "maybe_apply_mania_bear_trigger":
            if hasattr(sim, "maybe_apply_mania_bear_trigger"):
                sim.maybe_apply_mania_bear_trigger()
            return json.dumps({"ok": True, "data": {"ok": True}})

        if cmd == "run_turn":
            pid = int(payload.get("pid", 0))
            sim.run_turn(pid)
            return json.dumps({"ok": True, "data": {"ok": True}})

        if cmd == "legal_main_actions":
            pid = int(payload.get("pid", 0))
            actions = [_action_dict(game_type, sim, a) for a in sim.legal_main_actions(pid)]
            return json.dumps({"ok": True, "data": {"actions": actions}})

        if cmd == "action_category":
            kind = str(payload.get("kind", ""))
            category = str(sim.action_category(kind)) if hasattr(sim, "action_category") else ""
            return json.dumps({"ok": True, "data": {"category": category}})

        if cmd == "execute_main_action":
            pid = int(payload.get("pid", 0))
            action = _decode_action(game_type, payload.get("action") or {})
            sim.execute_main_action(pid, action)
            return json.dumps({"ok": True, "data": {"ok": True}})

        if cmd == "secondary_buy_upgrade":
            pid = int(payload.get("pid", 0))
            upgrade = str(payload.get("upgrade", ""))
            sim = _ensure_human_turn(game_id, pid)
            sim.buy_upgrade(pid, upgrade, free=False)
            return json.dumps({"ok": True, "data": {"ok": True}})

        if cmd == "secondary_sell_ore":
            if game_type != "gold_rush":
                raise ValueError("secondary_sell_ore called for non-gold_rush game")
            pid = int(payload.get("pid", 0))
            card_name = str(payload.get("card_name", ""))
            qty = max(1, int(payload.get("qty", 1)))
            sim = _ensure_human_turn(game_id, pid)
            sold = sim.sell_ore_cards(pid, [card_name] * qty)
            return json.dumps({"ok": True, "data": {"sold": int(sold)}})

        if cmd == "secondary_sell_all_ore":
            if game_type != "gold_rush":
                raise ValueError("secondary_sell_all_ore called for non-gold_rush game")
            pid = int(payload.get("pid", 0))
            sim = _ensure_human_turn(game_id, pid)
            p = sim.s.players[pid]
            cards = list(p.ore_hand)
            sold = sim.sell_ore_cards(pid, cards) if cards else 0
            return json.dumps({"ok": True, "data": {"sold": int(sold)}})

        if cmd == "secondary_repay_debt":
            if game_type != "capital_markets":
                raise ValueError("secondary_repay_debt called for non-capital_markets game")
            pid = int(payload.get("pid", 0))
            debt_type = str(payload.get("debt_type", ""))
            pay_with = str(payload.get("pay_with", ""))
            qty = max(1, int(payload.get("qty", 1)))
            sim = _ensure_human_turn(game_id, pid)
            sim.repay_debt_secondary(pid, debt_type, pay_with, qty)
            return json.dumps({"ok": True, "data": {"ok": True}})

        if cmd == "goldrush_bonus_count":
            if game_type != "gold_rush":
                raise ValueError("goldrush_bonus_count called for non-gold_rush game")
            pid = int(payload.get("pid", 0))
            category = str(payload.get("category", ""))
            p = sim.s.players[pid]
            count = int(sim.category_bonus_actions(p, category))
            return json.dumps({"ok": True, "data": {"count": count}})

        if cmd == "goldrush_execute_followup":
            if game_type != "gold_rush":
                raise ValueError("goldrush_execute_followup called for non-gold_rush game")
            pid = int(payload.get("pid", 0))
            category = str(payload.get("category", ""))
            action = _decode_action(game_type, payload.get("action") or {})
            hb = rec.get("human_bot")
            if hb is None:
                raise RuntimeError("Missing human bot")
            hb.pending_followup_actions = [action]
            sim.execute_followup_actions(pid, category, 1)
            return json.dumps({"ok": True, "data": {"ok": True}})

        if cmd == "capital_bonus_slots":
            if game_type != "capital_markets":
                raise ValueError("capital_bonus_slots called for non-capital_markets game")
            pid = int(payload.get("pid", 0))
            main_category = str(payload.get("main_category", ""))
            p = sim.s.players[pid]
            slots, allowed = sim._allowed_bonus_categories(p, main_category)
            return json.dumps({
                "ok": True,
                "data": {"slots": int(slots), "allowed": sorted([str(x) for x in allowed])},
            })

        if cmd == "human_turn_start_log":
            pid = int(payload.get("pid", 0))
            data = _human_turn_start_log(game_id, pid)
            return json.dumps({"ok": True, "data": data})

        if cmd == "end_round_cleanup":
            if game_type == "gold_rush":
                endgame_now = bool(sim.resolve_end_of_round())
                if endgame_now:
                    sim.s.round_index = gr.ROUND_TOTAL
                else:
                    sim.s.round_index += 1
            else:
                sim.resolve_end_of_round()
                sim.round_spot_history.append(sim.spot_price())
                sim.s.round_index += 1
            return json.dumps({"ok": True, "data": {"round_index": int(sim.s.round_index)}})

        if cmd == "validate_state":
            where = str(payload.get("where", "ui"))
            sim.validate_state(where)
            return json.dumps({"ok": True, "data": {"ok": True}})

        if cmd == "finalize":
            data = _finalize(game_id)
            return json.dumps({"ok": True, "data": data})

        if cmd == "round_total":
            total = gr.ROUND_TOTAL if game_type == "gold_rush" else cm.ROUND_TOTAL
            return json.dumps({"ok": True, "data": {"round_total": int(total)}})

        raise ValueError(f"Unknown command: {cmd}")
    except Exception as exc:
        tb = traceback.format_exc()
        return json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}\n{tb}"})
`;

export class PyodideBridge {
  constructor() {
    this.pyodide = null;
    this.bridgeCall = null;
    this.readyPromise = null;
  }

  async init() {
    if (this.readyPromise) {
      return this.readyPromise;
    }

    this.readyPromise = this.#initImpl();
    return this.readyPromise;
  }

  async #initImpl() {
    if (typeof window.loadPyodide !== "function") {
      throw new Error("Pyodide loader not found. Ensure pyodide.js is loaded in index.html.");
    }

    this.pyodide = await window.loadPyodide({
      indexURL: PYODIDE_INDEX_URL,
    });

    this.pyodide.FS.writeFile("/au_gold_rush_sim.py", goldRushSource);
    this.pyodide.FS.writeFile("/au_capital_markets_sim.py", capitalMarketsSource);

    await this.pyodide.runPythonAsync(BRIDGE_SOURCE);

    this.bridgeCall = this.pyodide.globals.get("bridge_call");
    if (!this.bridgeCall) {
      throw new Error("Failed to initialize Python bridge function.");
    }
  }

  async call(cmd, payload = {}) {
    await this.init();

    const payloadJson = JSON.stringify(payload ?? {});
    const raw = this.bridgeCall(cmd, payloadJson);
    const parsed = JSON.parse(raw);

    if (!parsed.ok) {
      throw new Error(parsed.error || `Bridge call failed for ${cmd}`);
    }
    return parsed.data;
  }
}
