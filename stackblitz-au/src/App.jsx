import { useEffect, useMemo, useRef, useState } from "react";
import {
  actionLabel,
  AuGameController,
  GAME_CAPITAL_MARKETS,
  GAME_GOLD_RUSH,
} from "./engine/gameController";
import { PyodideBridge } from "./engine/pyodideBridge";

const GAME_OPTIONS = [
  { value: GAME_GOLD_RUSH, label: "AU: Gold Rush" },
  { value: GAME_CAPITAL_MARKETS, label: "AU: Capital Markets" },
];

const START_SEED = 20260306;

function buildSeatBots(info, humanSeat, prior = []) {
  if (!info?.constants?.num_players) {
    return [];
  }
  const numPlayers = Number(info.constants.num_players);
  const botIds = Array.isArray(info.bot_ids) ? info.bot_ids : [];
  const defaultBot = String(info.default_bot || botIds[0] || "");

  return Array.from({ length: numPlayers }, (_, seat) => {
    if (seat === Number(humanSeat)) {
      return defaultBot;
    }
    const priorBot = String(prior?.[seat] || "");
    if (botIds.includes(priorBot)) {
      return priorBot;
    }
    return defaultBot;
  });
}

function formatNumber(value) {
  return Number(value || 0).toLocaleString();
}

function isCapital(gameType) {
  return gameType === GAME_CAPITAL_MARKETS;
}

function categoryLabel(category) {
  if (!category) {
    return "Other";
  }
  return String(category).replace(/_/g, " ");
}

export default function App() {
  const controllerRef = useRef(null);

  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [fatalError, setFatalError] = useState("");

  const [gameInfo, setGameInfo] = useState(null);
  const [ui, setUi] = useState(null);
  const [legalActions, setLegalActions] = useState([]);

  const [config, setConfig] = useState({
    gameType: GAME_GOLD_RUSH,
    seed: START_SEED,
    humanSeat: 0,
    volMode: "per_round",
    botIdsBySeat: [],
  });

  const numPlayers = Number(gameInfo?.constants?.num_players || 4);

  const syncUiFromController = async () => {
    const ctl = controllerRef.current;
    if (!ctl) {
      return;
    }
    setUi(ctl.getState());

    if (ctl.isHumanTurn()) {
      const actions = await ctl.legalActionsForHuman();
      setLegalActions(actions);
    } else {
      setLegalActions([]);
    }
  };

  const runController = async (work) => {
    const ctl = controllerRef.current;
    if (!ctl) {
      return;
    }

    setBusy(true);
    setFatalError("");

    try {
      await work(ctl);
      await syncUiFromController();
    } catch (err) {
      setFatalError(String(err?.message || err));
      await syncUiFromController();
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    let canceled = false;

    const init = async () => {
      setBusy(true);
      setFatalError("");
      try {
        const bridge = new PyodideBridge();
        const controller = new AuGameController(bridge);
        controllerRef.current = controller;

        await bridge.init();
        const info = await controller.loadGameInfo(config.gameType);

        if (canceled) {
          return;
        }

        setGameInfo(info);
        setConfig((prev) => ({
          ...prev,
          volMode: Array.isArray(info.vol_modes) && info.vol_modes.includes(prev.volMode) ? prev.volMode : info.vol_modes[0],
          botIdsBySeat: buildSeatBots(info, prev.humanSeat, prev.botIdsBySeat),
        }));

        setUi(controller.getState());
        setReady(true);
      } catch (err) {
        if (!canceled) {
          setFatalError(String(err?.message || err));
        }
      } finally {
        if (!canceled) {
          setBusy(false);
        }
      }
    };

    init();

    return () => {
      canceled = true;
    };
  }, []);

  const handleGameTypeChange = async (nextGameType) => {
    const ctl = controllerRef.current;
    if (!ctl) {
      return;
    }

    setBusy(true);
    setFatalError("");

    try {
      const info = await ctl.loadGameInfo(nextGameType);
      setGameInfo(info);
      setConfig((prev) => {
        const humanSeat = Math.min(Number(prev.humanSeat || 0), Number(info.constants.num_players) - 1);
        return {
          ...prev,
          gameType: nextGameType,
          humanSeat,
          volMode:
            Array.isArray(info.vol_modes) && info.vol_modes.includes(prev.volMode)
              ? prev.volMode
              : String(info.vol_modes?.[0] || "per_round"),
          botIdsBySeat: buildSeatBots(info, humanSeat, prev.botIdsBySeat),
        };
      });
      setLegalActions([]);
    } catch (err) {
      setFatalError(String(err?.message || err));
    } finally {
      setBusy(false);
    }
  };

  const handleHumanSeatChange = (seat) => {
    const humanSeat = Number(seat);
    setConfig((prev) => ({
      ...prev,
      humanSeat,
      botIdsBySeat: buildSeatBots(gameInfo, humanSeat, prev.botIdsBySeat),
    }));
  };

  const handleBotChange = (seat, botId) => {
    setConfig((prev) => {
      const next = [...prev.botIdsBySeat];
      next[seat] = String(botId);
      return {
        ...prev,
        botIdsBySeat: next,
      };
    });
  };

  const roundDisplay = useMemo(() => {
    const snapshot = ui?.snapshot;
    if (!snapshot) {
      return "-";
    }
    const roundTotal = Number(snapshot.round_total || 0);
    const roundIndex = Number(snapshot.round_index || 0);
    const roundNo = Math.min(roundIndex + 1, roundTotal);
    return `${roundNo}/${roundTotal}`;
  }, [ui]);

  const startGame = async () => {
    await runController((ctl) =>
      ctl.startNewGame({
        gameType: config.gameType,
        seed: Number(config.seed || START_SEED),
        humanSeat: Number(config.humanSeat || 0),
        volMode: String(config.volMode || "per_round"),
        botIdsBySeat: config.botIdsBySeat,
      })
    );
  };

  const isHumanTurn = Boolean(ui && ui.awaitingHuman && ui.humanTurnInitialized);
  const snapshot = ui?.snapshot;
  const humanPlayer = snapshot?.players?.find((p) => Number(p.pid) === Number(ui?.humanPid));

  const groupedMainActions = useMemo(() => {
    const groups = new Map();
    for (const action of legalActions || []) {
      const category = String(action?.category || "OTHER");
      if (!groups.has(category)) {
        groups.set(category, []);
      }
      groups.get(category).push(action);
    }
    return Array.from(groups.entries()).map(([category, actions]) => ({ category, actions }));
  }, [legalActions]);

  const oreCardCounts = useMemo(() => {
    const cards = Array.isArray(humanPlayer?.ore_cards) ? humanPlayer.ore_cards : [];
    const counts = {};
    for (const card of cards) {
      const key = String(card);
      counts[key] = (counts[key] || 0) + 1;
    }
    return Object.entries(counts).sort((a, b) => a[0].localeCompare(b[0]));
  }, [humanPlayer]);

  const errorMessage = ui?.error || fatalError;

  return (
    <div className="app">
      <header className="hero">
        <h1>AU: The Gold Cycle</h1>
        <p>StackBlitz-ready JSX frontend with in-browser Python simulation backend.</p>
      </header>

      <section className="panel config-grid">
        <div className="field">
          <label>Game</label>
          <select
            value={config.gameType}
            disabled={!ready || busy}
            onChange={(e) => void handleGameTypeChange(e.target.value)}
          >
            {GAME_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        <div className="field">
          <label>Seed</label>
          <input
            type="number"
            value={config.seed}
            disabled={!ready || busy}
            onChange={(e) => setConfig((prev) => ({ ...prev, seed: Number(e.target.value || 0) }))}
          />
        </div>

        <div className="field">
          <label>Human Seat</label>
          <select
            value={config.humanSeat}
            disabled={!ready || busy}
            onChange={(e) => handleHumanSeatChange(Number(e.target.value))}
          >
            {Array.from({ length: numPlayers }, (_, idx) => (
              <option key={idx} value={idx}>
                P{idx}
              </option>
            ))}
          </select>
        </div>

        <div className="field">
          <label>Volatility Mode</label>
          <select
            value={config.volMode}
            disabled={!ready || busy || !isCapital(config.gameType)}
            onChange={(e) => setConfig((prev) => ({ ...prev, volMode: e.target.value }))}
          >
            {(gameInfo?.vol_modes || ["per_round"]).map((mode) => (
              <option key={mode} value={mode}>
                {mode}
              </option>
            ))}
          </select>
        </div>

        <div className="actions-row">
          <button type="button" disabled={!ready || busy} onClick={() => setConfig((prev) => ({ ...prev, seed: Date.now() % 1000000000 }))}>
            New Random Seed
          </button>
          <button type="button" disabled={!ready || busy} onClick={() => void startGame()}>
            Start New Game
          </button>
        </div>
      </section>

      <section className="panel">
        <h2>Bot Seats</h2>
        <div className="bot-grid">
          {Array.from({ length: numPlayers }, (_, seat) => {
            const isHuman = Number(config.humanSeat) === seat;
            return (
              <div key={seat} className="field">
                <label>P{seat}</label>
                {isHuman ? (
                  <div className="pill human">Human</div>
                ) : (
                  <select
                    value={config.botIdsBySeat?.[seat] || gameInfo?.default_bot || ""}
                    disabled={!ready || busy}
                    onChange={(e) => handleBotChange(seat, e.target.value)}
                  >
                    {(gameInfo?.bot_ids || []).map((botId) => (
                      <option key={botId} value={botId}>
                        {botId}
                      </option>
                    ))}
                  </select>
                )}
              </div>
            );
          })}
        </div>
      </section>

      <section className="panel controls">
        <h2>Turn Controls</h2>
        <div className="actions-row sticky-cta">
          <button type="button" disabled={!ui?.gameId || busy || ui?.gameOver} onClick={() => void runController((ctl) => ctl.stepOneTurn())}>
            Step One Turn
          </button>
          <button type="button" disabled={!ui?.gameId || busy || ui?.gameOver} onClick={() => void runController((ctl) => ctl.stepBotsUntilHuman())}>
            Autoplay To Human
          </button>
          <button className="end-turn" type="button" disabled={!isHumanTurn || busy || ui?.gameOver} onClick={() => void runController((ctl) => ctl.endHumanTurn())}>
            End Human Turn
          </button>
        </div>
      </section>

      {errorMessage ? <section className="panel error">{errorMessage}</section> : null}

      {snapshot ? (
        <>
          <section className="panel top-grid">
            <div className="metric">
              <span className="k">Round</span>
              <span className="v">{roundDisplay}</span>
            </div>
            <div className="metric">
              <span className="k">Phase</span>
              <span className="v">{snapshot.phase}</span>
            </div>
            <div className="metric">
              <span className="k">Spot</span>
              <span className="v">${formatNumber(snapshot.spot_price)}</span>
            </div>
            <div className="metric">
              <span className="k">Turn</span>
              <span className="v">{ui.roundInProgress ? ui.turnOffset + 1 : 0}</span>
            </div>
            <div className="metric">
              <span className="k">Commerce Pile</span>
              <span className="v">{formatNumber(snapshot.commerce_pile_size)}</span>
            </div>
            <div className="metric">
              <span className="k">Exchange Pool</span>
              <span className="v">{formatNumber(snapshot.public_gold_pool)}</span>
            </div>

            {snapshot.game_type === GAME_GOLD_RUSH ? (
              <>
                <div className="metric">
                  <span className="k">External Gold Supply</span>
                  <span className="v">{formatNumber(snapshot.gold_supply_remaining)}</span>
                </div>
                <div className="metric">
                  <span className="k">Ore Deck</span>
                  <span className="v">{formatNumber(snapshot.ore_deck_remaining)}</span>
                </div>
              </>
            ) : (
              <>
                <div className="metric">
                  <span className="k">External Pool</span>
                  <span className="v">{formatNumber(snapshot.external_gold_pool)}</span>
                </div>
                <div className="metric">
                  <span className="k">Futures Cards</span>
                  <span className="v">{formatNumber(snapshot.futures_cards_remaining)}</span>
                </div>
              </>
            )}
          </section>

          <section className="panel">
            <h2>Price Track</h2>
            <div className="price-track">
              {(snapshot.track_levels || []).map((level, idx) => (
                <div key={`${level}-${idx}`} className={`track-node ${idx === Number(snapshot.spot_idx) ? "active" : ""}`}>
                  <span>{level}</span>
                </div>
              ))}
            </div>
          </section>

          <section className="panel">
            <h2>Current Event</h2>
            <p className="event-text">{snapshot.current_event}</p>
            <h3>Top Commerce</h3>
            <p className="event-text">{snapshot.top_commerce_text}</p>
            {ui?.lastBotAction ? <p className="bot-action">Latest Bot Main Action: {ui.lastBotAction}</p> : null}
          </section>

          <section className="panel">
            <h2>Scoreboard</h2>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Player</th>
                    <th>Bot</th>
                    <th>Net Worth</th>
                    <th>Cash</th>
                    <th>Gold</th>
                    <th>Commerce Held</th>
                    {snapshot.game_type === GAME_GOLD_RUSH ? (
                      <>
                        <th>Ore</th>
                        <th>Upg I/M</th>
                      </>
                    ) : (
                      <>
                        <th>Debt Y/R/T</th>
                        <th>Futures L/S</th>
                        <th>Upg M/F/G</th>
                      </>
                    )}
                  </tr>
                </thead>
                <tbody>
                  {(snapshot.players || []).map((p) => (
                    <tr key={p.pid} className={Number(p.pid) === Number(ui.humanPid) ? "human-row" : ""}>
                      <td>P{p.pid}</td>
                      <td>{p.bot_name}</td>
                      <td>${formatNumber(p.net_worth)}</td>
                      <td>${formatNumber(p.cash)}</td>
                      <td>{formatNumber(p.gold_hand)}</td>
                      <td>{formatNumber(p.commerce_held)}</td>
                      {snapshot.game_type === GAME_GOLD_RUSH ? (
                        <>
                          <td>{formatNumber(p.ore_count)}</td>
                          <td>{formatNumber(p.upgrades_industrialist)}/{formatNumber(p.upgrades_merchant)}</td>
                        </>
                      ) : (
                        <>
                          <td>{formatNumber(p.yellow_debt_tokens)}/{formatNumber(p.red_debt_tokens)}/{formatNumber(p.debt_tokens)}</td>
                          <td>{formatNumber(p.futures_long)}/{formatNumber(p.futures_short)}</td>
                          <td>{formatNumber(p.upgrades_merchant)}/{formatNumber(p.upgrades_financier)}/{formatNumber(p.upgrades_magnate)}</td>
                        </>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="panel">
            <h2>Main Actions</h2>
            {!isHumanTurn ? <p>Run "Autoplay To Human" or "Step One Turn" until your turn appears.</p> : null}
            {isHumanTurn ? (
              <>
                <div className="turn-chips">
                  <span className="pill">Main: {ui.humanMainTaken ? "Used" : "Available"}</span>
                  <span className="pill">Bonus Remaining: {formatNumber(ui.bonusRemaining)}</span>
                  {ui.gameType === GAME_GOLD_RUSH && ui.bonusCategory ? <span className="pill">Bonus Category: {ui.bonusCategory}</span> : null}
                  {ui.gameType === GAME_CAPITAL_MARKETS && ui.bonusAllowedCategories?.length ? <span className="pill">Allowed: {ui.bonusAllowedCategories.join(", ")}</span> : null}
                </div>

                <div className="main-action-groups">
                  {groupedMainActions.length === 0 ? (
                    <p>No legal main actions available.</p>
                  ) : (
                    groupedMainActions.map(({ category, actions }) => (
                      <div key={category} className="action-group-card">
                        <h3>{categoryLabel(category)}</h3>
                        <div className="actions-wrap">
                          {actions.map((action, idx) => (
                            <button
                              key={`${category}-${action.kind}-${action.mode}-${action.qty}-${idx}`}
                              type="button"
                              disabled={busy || ui?.gameOver}
                              onClick={() => void runController((ctl) => ctl.executeHumanMain(action))}
                            >
                              {actionLabel(action)}
                            </button>
                          ))}
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </>
            ) : null}
          </section>

          <section className="panel">
            <h2>Secondary Actions</h2>
            {!isHumanTurn ? <p>Secondary actions are available only during your human turn.</p> : null}
            {isHumanTurn && snapshot.game_type === GAME_GOLD_RUSH ? (
              <>
                <div className="secondary-group">
                  <h3>Upgrades</h3>
                  <div className="actions-wrap">
                    <button type="button" disabled={busy || ui?.gameOver} onClick={() => void runController((ctl) => ctl.executeSecondaryBuyUpgrade("INDUSTRIALIST"))}>
                      Buy Industrialist
                    </button>
                    <button type="button" disabled={busy || ui?.gameOver} onClick={() => void runController((ctl) => ctl.executeSecondaryBuyUpgrade("MERCHANT"))}>
                      Buy Merchant
                    </button>
                  </div>
                </div>

                <div className="secondary-group">
                  <h3>Sell Ore</h3>
                  <div className="actions-wrap">
                    <button type="button" disabled={busy || ui?.gameOver || !humanPlayer?.ore_count} onClick={() => void runController((ctl) => ctl.executeSecondarySellAllOre())}>
                      Sell All Ore
                    </button>
                  </div>
                  <div className="ore-pill-row">
                    {oreCardCounts.length === 0 ? (
                      <span className="muted">No ore cards in hand.</span>
                    ) : (
                      oreCardCounts.map(([card, count]) => (
                        <button
                          key={card}
                          type="button"
                          className="pill"
                          disabled={busy || ui?.gameOver}
                          onClick={() => void runController((ctl) => ctl.executeSecondarySellOre(card, 1))}
                        >
                          Sell 1 {card} ({count})
                        </button>
                      ))
                    )}
                  </div>
                </div>
              </>
            ) : null}

            {isHumanTurn && snapshot.game_type === GAME_CAPITAL_MARKETS ? (
              <>
                <div className="secondary-group">
                  <h3>Upgrades</h3>
                  <div className="actions-wrap">
                    <button type="button" disabled={busy || ui?.gameOver} onClick={() => void runController((ctl) => ctl.executeSecondaryBuyUpgrade("MERCHANT"))}>
                      Buy Merchant
                    </button>
                    <button type="button" disabled={busy || ui?.gameOver} onClick={() => void runController((ctl) => ctl.executeSecondaryBuyUpgrade("FINANCIER"))}>
                      Buy Financier
                    </button>
                    <button type="button" disabled={busy || ui?.gameOver} onClick={() => void runController((ctl) => ctl.executeSecondaryBuyUpgrade("MAGNATE"))}>
                      Buy Magnate
                    </button>
                  </div>
                </div>

                <div className="secondary-group">
                  <h3>Repay Debt</h3>
                  <div className="actions-wrap">
                    <button type="button" disabled={busy || ui?.gameOver} onClick={() => void runController((ctl) => ctl.executeSecondaryRepayDebt("YELLOW", "CASH", 1))}>
                      Repay Yellow (Cash)
                    </button>
                    <button type="button" disabled={busy || ui?.gameOver} onClick={() => void runController((ctl) => ctl.executeSecondaryRepayDebt("YELLOW", "GOLD", 1))}>
                      Repay Yellow (Gold)
                    </button>
                    <button type="button" disabled={busy || ui?.gameOver} onClick={() => void runController((ctl) => ctl.executeSecondaryRepayDebt("RED", "CASH", 1))}>
                      Repay Red (Cash)
                    </button>
                    <button type="button" disabled={busy || ui?.gameOver} onClick={() => void runController((ctl) => ctl.executeSecondaryRepayDebt("RED", "GOLD", 1))}>
                      Repay Red (Gold)
                    </button>
                  </div>
                </div>
              </>
            ) : null}
          </section>

          {ui?.gameOver && ui?.finalResults ? (
            <section className="panel final">
              <h2>Final Results</h2>
              <p>
                Winner: <strong>P{ui.finalResults.winner}</strong>
              </p>
              <div className="net-worth-list">
                {(ui.finalResults.net_worths || []).map((nw, idx) => (
                  <div key={idx} className="pill">
                    P{idx}: ${formatNumber(nw)}
                  </div>
                ))}
              </div>
            </section>
          ) : null}

          <section className="panel">
            <h2>Logs</h2>
            <pre className="log-box">{(ui.logs || []).join("\n")}</pre>
          </section>
        </>
      ) : null}
    </div>
  );
}
