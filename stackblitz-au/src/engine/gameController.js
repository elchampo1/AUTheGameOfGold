export const GAME_GOLD_RUSH = "gold_rush";
export const GAME_CAPITAL_MARKETS = "capital_markets";

const EMPTY_STATE = {
  gameId: null,
  gameType: GAME_GOLD_RUSH,
  constants: null,
  humanPid: 0,
  volMode: "per_round",

  roundInProgress: false,
  roundFirstPid: 0,
  turnOffset: 0,
  awaitingHuman: false,
  humanTurnInitialized: false,
  humanMainTaken: false,
  humanMainCategory: "",
  bonusCategory: null,
  bonusRemaining: 0,
  bonusUsed: 0,
  bonusAllowedCategories: [],

  gameOver: false,
  finalResults: null,
  lastBotAction: "",
  error: "",

  snapshot: null,
  logs: [],
  logCursor: 0,
};

function clone(value) {
  return JSON.parse(JSON.stringify(value));
}

function normalizeAction(action) {
  return {
    kind: String(action?.kind ?? ""),
    qty: Number(action?.qty ?? 1),
    mode: String(action?.mode ?? ""),
    category: String(action?.category ?? ""),
  };
}

function sameAction(a, b) {
  return (
    String(a?.kind ?? "") === String(b?.kind ?? "") &&
    Number(a?.qty ?? 1) === Number(b?.qty ?? 1) &&
    String(a?.mode ?? "") === String(b?.mode ?? "")
  );
}

export function actionLabel(action) {
  if (!action) {
    return "";
  }
  const kind = String(action.kind || "");
  const mode = String(action.mode || "");
  const qty = Number(action.qty || 1);

  if (kind === "FUTURES") {
    return `Futures ${mode} x${qty}`;
  }
  if (kind === "BANK") {
    return `Bank ${mode} x${qty}`;
  }
  if (kind === "PASS") {
    return "Pass";
  }
  return kind.replace(/_/g, " ");
}

export class AuGameController {
  constructor(bridge) {
    this.bridge = bridge;
    this.state = clone(EMPTY_STATE);
  }

  getState() {
    return clone(this.state);
  }

  async loadGameInfo(gameType) {
    return this.bridge.call("game_info", { game_type: gameType });
  }

  currentTurnPid() {
    if (!this.state.roundInProgress || !this.state.constants) {
      return null;
    }
    if (this.state.turnOffset >= this.state.constants.num_players) {
      return null;
    }
    return (this.state.roundFirstPid + this.state.turnOffset) % this.state.constants.num_players;
  }

  isHumanTurn() {
    return this.state.awaitingHuman && this.currentTurnPid() === this.state.humanPid;
  }

  _resetHumanTurnFlags() {
    this.state.humanTurnInitialized = false;
    this.state.humanMainTaken = false;
    this.state.humanMainCategory = "";
    this.state.bonusCategory = null;
    this.state.bonusRemaining = 0;
    this.state.bonusUsed = 0;
    this.state.bonusAllowedCategories = [];
  }

  _setError(message) {
    this.state.error = String(message || "");
  }

  async refreshSnapshot() {
    if (!this.state.gameId) {
      this.state.snapshot = null;
      return;
    }
    this.state.snapshot = await this.bridge.call("snapshot", {
      game_id: this.state.gameId,
    });
  }

  async pullLogs() {
    if (!this.state.gameId) {
      return;
    }
    const data = await this.bridge.call("logs", {
      game_id: this.state.gameId,
      start: this.state.logCursor,
    });
    const lines = Array.isArray(data?.lines) ? data.lines : [];
    if (lines.length > 0) {
      this.state.logs.push(...lines);
    }
    this.state.logCursor = Number(data?.next_index ?? this.state.logCursor);
  }

  async refreshAll() {
    await this.refreshSnapshot();
    await this.pullLogs();
  }

  async startNewGame(config) {
    const gameType = String(config?.gameType || GAME_GOLD_RUSH);
    const info = await this.loadGameInfo(gameType);

    const createPayload = {
      game_type: gameType,
      seed: Number(config?.seed ?? 12345),
      human_seat: Number(config?.humanSeat ?? 0),
      bot_ids_by_seat: Array.isArray(config?.botIdsBySeat) ? config.botIdsBySeat : [],
      vol_mode: String(config?.volMode || "per_round"),
    };
    const created = await this.bridge.call("create_game", createPayload);

    this.state = clone(EMPTY_STATE);
    this.state.gameId = Number(created.game_id);
    this.state.gameType = gameType;
    this.state.constants = info.constants;
    this.state.humanPid = Number(config?.humanSeat ?? 0);
    this.state.volMode = String(config?.volMode || "per_round");

    await this.refreshAll();
    return this.getState();
  }

  async beginHumanTurn() {
    if (!this.state.gameId) {
      return;
    }
    await this.bridge.call("human_turn_start_log", {
      game_id: this.state.gameId,
      pid: this.state.humanPid,
    });

    this.state.humanTurnInitialized = true;
    this.state.humanMainTaken = false;
    this.state.humanMainCategory = "";
    this.state.bonusCategory = null;
    this.state.bonusRemaining = 0;
    this.state.bonusUsed = 0;
    this.state.bonusAllowedCategories = [];

    await this.pullLogs();
    await this.refreshSnapshot();
  }

  async refreshHumanBonusState() {
    if (!this.state.gameId) {
      return;
    }

    if (!this.state.humanMainTaken) {
      this.state.humanMainCategory = "";
      this.state.bonusCategory = null;
      this.state.bonusRemaining = 0;
      this.state.bonusUsed = 0;
      this.state.bonusAllowedCategories = [];
      return;
    }

    const category = String(this.state.humanMainCategory || "").trim();
    if (!category) {
      this.state.bonusCategory = null;
      this.state.bonusRemaining = 0;
      this.state.bonusAllowedCategories = [];
      return;
    }

    if (this.state.gameType === GAME_GOLD_RUSH) {
      const data = await this.bridge.call("goldrush_bonus_count", {
        game_id: this.state.gameId,
        pid: this.state.humanPid,
        category,
      });
      const total = Number(data?.count ?? 0);
      const used = Math.max(0, Number(this.state.bonusUsed || 0));
      const remaining = Math.max(0, total - used);
      this.state.bonusRemaining = remaining;
      this.state.bonusCategory = remaining > 0 ? category : null;
      this.state.bonusAllowedCategories = remaining > 0 ? [category] : [];
      return;
    }

    const data = await this.bridge.call("capital_bonus_slots", {
      game_id: this.state.gameId,
      pid: this.state.humanPid,
      main_category: category,
    });
    const slots = Number(data?.slots ?? 0);
    const used = Math.max(0, Number(this.state.bonusUsed || 0));
    const remaining = Math.max(0, slots - used);
    const allowed = Array.isArray(data?.allowed) ? data.allowed.map((x) => String(x)) : [];

    this.state.bonusRemaining = remaining;
    this.state.bonusAllowedCategories = remaining > 0 ? allowed : [];
    this.state.bonusCategory = null;
  }

  async finalizeGame() {
    if (!this.state.gameId || this.state.gameOver) {
      return this.getState();
    }

    const result = await this.bridge.call("finalize", {
      game_id: this.state.gameId,
    });

    this.state.finalResults = result;
    this.state.gameOver = true;
    this.state.awaitingHuman = false;
    this.state.roundInProgress = false;
    this._resetHumanTurnFlags();

    await this.refreshAll();
    return this.getState();
  }

  async startRoundIfNeeded() {
    if (!this.state.gameId || this.state.gameOver || this.state.roundInProgress) {
      return;
    }

    await this.bridge.call("maybe_apply_mania_bear_trigger", {
      game_id: this.state.gameId,
    });

    await this.refreshSnapshot();
    const roundIndex = Number(this.state.snapshot?.round_index ?? 0);
    if (roundIndex >= Number(this.state.constants?.round_total ?? 0)) {
      return;
    }

    await this.bridge.call("resolve_round_events", {
      game_id: this.state.gameId,
    });
    await this.bridge.call("maybe_roll_market_die_round", {
      game_id: this.state.gameId,
    });

    this.state.roundFirstPid = roundIndex % Number(this.state.constants?.num_players ?? 4);
    this.state.turnOffset = 0;
    this.state.roundInProgress = true;
    this.state.awaitingHuman = false;
    this._resetHumanTurnFlags();

    await this.refreshAll();
  }

  async endRoundCleanup() {
    if (!this.state.gameId) {
      return;
    }

    await this.bridge.call("end_round_cleanup", {
      game_id: this.state.gameId,
    });

    this.state.roundInProgress = false;
    this.state.awaitingHuman = false;
    this._resetHumanTurnFlags();

    await this.refreshAll();

    const roundIndex = Number(this.state.snapshot?.round_index ?? 0);
    if (roundIndex >= Number(this.state.constants?.round_total ?? 0)) {
      await this.finalizeGame();
    }
  }

  _captureLastBotAction(pid, startIndex) {
    const tail = this.state.logs.slice(startIndex);
    const marker = `P${pid} MAIN `;
    const mains = tail.filter((line) => String(line).includes(marker));
    if (mains.length > 0) {
      this.state.lastBotAction = `P${pid}: ${mains[mains.length - 1].trim()}`;
    } else {
      this.state.lastBotAction = `P${pid}: (no main action logged)`;
    }
  }

  async stepBotsUntilHuman() {
    if (!this.state.gameId || this.state.gameOver) {
      return this.getState();
    }

    let safety = 0;
    while (safety < 5000) {
      safety += 1;
      await this.refreshSnapshot();

      const roundIndex = Number(this.state.snapshot?.round_index ?? 0);
      if (roundIndex >= Number(this.state.constants?.round_total ?? 0)) {
        await this.finalizeGame();
        return this.getState();
      }

      await this.startRoundIfNeeded();

      if (this.state.turnOffset >= Number(this.state.constants?.num_players ?? 4)) {
        await this.endRoundCleanup();
        continue;
      }

      const pid = (this.state.roundFirstPid + this.state.turnOffset) % Number(this.state.constants?.num_players ?? 4);

      await this.bridge.call("maybe_roll_market_die_turn", {
        game_id: this.state.gameId,
        pid,
      });
      await this.pullLogs();
      await this.refreshSnapshot();

      if (pid === this.state.humanPid) {
        this.state.awaitingHuman = true;
        if (!this.state.humanTurnInitialized) {
          await this.beginHumanTurn();
        }
        this._setError("");
        return this.getState();
      }

      const startIndex = this.state.logCursor;
      await this.bridge.call("run_turn", {
        game_id: this.state.gameId,
        pid,
      });
      await this.pullLogs();
      await this.refreshSnapshot();

      this._captureLastBotAction(pid, startIndex);
      this.state.turnOffset += 1;
    }

    throw new Error("Step loop exceeded safety limit.");
  }

  async stepOneTurn() {
    if (!this.state.gameId || this.state.gameOver) {
      return this.getState();
    }

    await this.refreshSnapshot();
    const roundIndex = Number(this.state.snapshot?.round_index ?? 0);
    if (roundIndex >= Number(this.state.constants?.round_total ?? 0)) {
      await this.finalizeGame();
      return this.getState();
    }

    await this.startRoundIfNeeded();

    if (this.state.turnOffset >= Number(this.state.constants?.num_players ?? 4)) {
      await this.endRoundCleanup();
      return this.getState();
    }

    const pid = (this.state.roundFirstPid + this.state.turnOffset) % Number(this.state.constants?.num_players ?? 4);

    await this.bridge.call("maybe_roll_market_die_turn", {
      game_id: this.state.gameId,
      pid,
    });
    await this.pullLogs();
    await this.refreshSnapshot();

    if (pid === this.state.humanPid) {
      this.state.awaitingHuman = true;
      if (!this.state.humanTurnInitialized) {
        await this.beginHumanTurn();
      }
      this._setError("");
      return this.getState();
    }

    const startIndex = this.state.logCursor;
    await this.bridge.call("run_turn", {
      game_id: this.state.gameId,
      pid,
    });
    await this.pullLogs();
    await this.refreshSnapshot();

    this._captureLastBotAction(pid, startIndex);
    this.state.turnOffset += 1;

    if (this.state.turnOffset >= Number(this.state.constants?.num_players ?? 4)) {
      await this.endRoundCleanup();
      return this.getState();
    }

    if (this.currentTurnPid() === this.state.humanPid) {
      this.state.awaitingHuman = true;
      if (!this.state.humanTurnInitialized) {
        await this.beginHumanTurn();
      }
    }

    return this.getState();
  }

  async legalActionsForHuman() {
    if (!this.state.gameId || !this.isHumanTurn()) {
      return [];
    }

    await this.refreshHumanBonusState();

    const data = await this.bridge.call("legal_main_actions", {
      game_id: this.state.gameId,
      pid: this.state.humanPid,
    });
    const all = Array.isArray(data?.actions) ? data.actions.map(normalizeAction) : [];

    if (!this.state.humanMainTaken) {
      return all;
    }

    if (Number(this.state.bonusRemaining || 0) <= 0) {
      return [];
    }

    if (this.state.gameType === GAME_GOLD_RUSH && this.state.bonusCategory) {
      return all.filter((a) => String(a.category) === String(this.state.bonusCategory));
    }

    if (this.state.gameType === GAME_CAPITAL_MARKETS && this.state.bonusAllowedCategories.length > 0) {
      const allowed = new Set(this.state.bonusAllowedCategories.map((x) => String(x)));
      return all.filter((a) => allowed.has(String(a.category)));
    }

    return [];
  }

  async executeHumanMain(action) {
    if (!this.state.gameId || !this.isHumanTurn()) {
      this._setError("Not currently awaiting a human turn.");
      return this.getState();
    }

    const normalized = normalizeAction(action);
    await this.refreshHumanBonusState();

    if (this.state.humanMainTaken && Number(this.state.bonusRemaining || 0) <= 0) {
      this._setError("Main action already taken this turn.");
      return this.getState();
    }

    const legal = await this.legalActionsForHuman();
    const isLegal = legal.some((a) => sameAction(a, normalized));
    if (!isLegal) {
      this._setError("Selected action is not legal right now.");
      return this.getState();
    }

    const pid = this.state.humanPid;

    if (
      this.state.gameType === GAME_GOLD_RUSH &&
      this.state.humanMainTaken &&
      Number(this.state.bonusRemaining || 0) > 0 &&
      this.state.bonusCategory
    ) {
      await this.bridge.call("goldrush_execute_followup", {
        game_id: this.state.gameId,
        pid,
        category: this.state.bonusCategory,
        action: normalized,
      });
      this.state.bonusUsed = Number(this.state.bonusUsed || 0) + 1;
    } else {
      await this.bridge.call("execute_main_action", {
        game_id: this.state.gameId,
        pid,
        action: normalized,
      });

      if (!this.state.humanMainTaken) {
        this.state.humanMainTaken = true;
        this.state.humanMainCategory = normalized.category || "";
        if (!this.state.humanMainCategory) {
          const catData = await this.bridge.call("action_category", {
            game_id: this.state.gameId,
            kind: normalized.kind,
          });
          this.state.humanMainCategory = String(catData?.category || "");
        }
        this.state.bonusUsed = 0;
      } else {
        this.state.bonusUsed = Number(this.state.bonusUsed || 0) + 1;
      }
    }

    await this.bridge.call("validate_state", {
      game_id: this.state.gameId,
      where: "after human main action",
    });

    await this.refreshHumanBonusState();
    await this.refreshAll();
    this._setError("");
    return this.getState();
  }

  async executeSecondaryBuyUpgrade(upgrade) {
    if (!this.state.gameId || !this.isHumanTurn()) {
      this._setError("Secondary actions are only available during your turn.");
      return this.getState();
    }
    await this.bridge.call("secondary_buy_upgrade", {
      game_id: this.state.gameId,
      pid: this.state.humanPid,
      upgrade: String(upgrade || ""),
    });
    await this.bridge.call("validate_state", {
      game_id: this.state.gameId,
      where: "after secondary buy upgrade",
    });
    await this.refreshAll();
    this._setError("");
    return this.getState();
  }

  async executeSecondarySellOre(cardName, qty = 1) {
    if (!this.state.gameId || !this.isHumanTurn()) {
      this._setError("Secondary actions are only available during your turn.");
      return this.getState();
    }
    if (this.state.gameType !== GAME_GOLD_RUSH) {
      this._setError("Ore sale is only available in Gold Rush.");
      return this.getState();
    }
    await this.bridge.call("secondary_sell_ore", {
      game_id: this.state.gameId,
      pid: this.state.humanPid,
      card_name: String(cardName || ""),
      qty: Number(qty || 1),
    });
    await this.bridge.call("validate_state", {
      game_id: this.state.gameId,
      where: "after secondary sell ore",
    });
    await this.refreshAll();
    this._setError("");
    return this.getState();
  }

  async executeSecondarySellAllOre() {
    if (!this.state.gameId || !this.isHumanTurn()) {
      this._setError("Secondary actions are only available during your turn.");
      return this.getState();
    }
    if (this.state.gameType !== GAME_GOLD_RUSH) {
      this._setError("Ore sale is only available in Gold Rush.");
      return this.getState();
    }
    await this.bridge.call("secondary_sell_all_ore", {
      game_id: this.state.gameId,
      pid: this.state.humanPid,
    });
    await this.bridge.call("validate_state", {
      game_id: this.state.gameId,
      where: "after secondary sell all ore",
    });
    await this.refreshAll();
    this._setError("");
    return this.getState();
  }

  async executeSecondaryRepayDebt(debtType, payWith, qty = 1) {
    if (!this.state.gameId || !this.isHumanTurn()) {
      this._setError("Secondary actions are only available during your turn.");
      return this.getState();
    }
    if (this.state.gameType !== GAME_CAPITAL_MARKETS) {
      this._setError("Debt repay is only available in Capital Markets.");
      return this.getState();
    }
    await this.bridge.call("secondary_repay_debt", {
      game_id: this.state.gameId,
      pid: this.state.humanPid,
      debt_type: String(debtType || ""),
      pay_with: String(payWith || ""),
      qty: Number(qty || 1),
    });
    await this.bridge.call("validate_state", {
      game_id: this.state.gameId,
      where: "after secondary repay debt",
    });
    await this.refreshAll();
    this._setError("");
    return this.getState();
  }

  async endHumanTurn() {
    if (!this.state.gameId || !this.isHumanTurn()) {
      return this.getState();
    }

    if (!this.state.humanMainTaken) {
      const legalData = await this.bridge.call("legal_main_actions", {
        game_id: this.state.gameId,
        pid: this.state.humanPid,
      });
      const legal = Array.isArray(legalData?.actions) ? legalData.actions : [];
      if (legal.length > 0) {
        this._setError("Execute one legal main action before ending your turn.");
        return this.getState();
      }
    }

    this.state.turnOffset += 1;
    this.state.awaitingHuman = false;
    this._resetHumanTurnFlags();

    await this.bridge.call("validate_state", {
      game_id: this.state.gameId,
      where: "end_human_turn",
    });

    this._setError("");
    return this.stepBotsUntilHuman();
  }
}
