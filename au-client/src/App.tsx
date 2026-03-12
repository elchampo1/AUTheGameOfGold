import clsx from "clsx";
import { useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import {
  ArrowRight,
  BarChart3,
  Bot,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Copy,
  Gamepad2,
  LoaderCircle,
  Play,
  ScrollText,
  Sparkles,
  StepForward,
  Users
} from "lucide-react";
import { ActionPanel } from "./components/ActionPanel";
import { AnalyticsPanel } from "./components/AnalyticsPanel";
import { BoardScene } from "./components/BoardScene";
import { RulesPanel } from "./components/RulesPanel";
import { SimulationPanel } from "./components/SimulationPanel";
import {
  autoplayGame,
  createSimulation,
  createGame,
  endHumanTurn,
  executeHumanMain,
  fetchAssetManifest,
  fetchBoardConfig,
  fetchGameInfo,
  getLegalActions,
  getLogs,
  getSimulation,
  getTelemetry,
  secondaryBuyUpgrade,
  secondaryEmergencyBorrow,
  secondaryRepayDebt,
  secondarySellOre,
  stepGame
} from "./lib/api";
import type {
  AssetManifest,
  BoardConfig,
  EngineAction,
  GameInfo,
  GameState,
  GameType,
  SimulationJob,
  TelemetrySnapshot
} from "./lib/types";
import { currency, titleize } from "./lib/utils";

type TabKey = "play" | "replay" | "simulation" | "rules";

const GAME_LABELS: Record<GameType, string> = {
  gold_rush: "Gold Rush",
  capital_markets: "The Golden Trade"
};

const START_SEED = 20260311;

function currentTurnPid(state: GameState | null): number | null {
  if (!state?.roundInProgress) return null;
  if (state.turnOffset >= state.snapshot.num_players) return null;
  return (state.roundFirstPid + state.turnOffset) % state.snapshot.num_players;
}

function buildContiguousHumanSeats(totalSeats: number, count: number, startSeat: number | null): number[] {
  const total = Math.max(1, totalSeats);
  const safeCount = Math.max(0, Math.min(total, count));
  if (safeCount <= 0) return [];
  const start = startSeat === null ? 0 : ((startSeat % total) + total) % total;
  return Array.from({ length: safeCount }, (_, offset) => (start + offset) % total);
}

function normalizeSeatList(totalSeats: number, seats: number[]): number[] {
  const total = Math.max(1, totalSeats);
  return [...new Set(seats.map((seat) => ((seat % total) + total) % total))].sort((a, b) => a - b);
}

function useAudioCue() {
  const ctxRef = useRef<AudioContext | null>(null);

  const tone = (frequency: number, duration = 0.12, type: OscillatorType = "triangle") => {
    const ctx = ctxRef.current || new AudioContext();
    ctxRef.current = ctx;
    const oscillator = ctx.createOscillator();
    const gain = ctx.createGain();
    oscillator.type = type;
    oscillator.frequency.value = frequency;
    gain.gain.value = 0.0001;
    oscillator.connect(gain);
    gain.connect(ctx.destination);
    const now = ctx.currentTime;
    gain.gain.exponentialRampToValueAtTime(0.08, now + 0.01);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + duration);
    oscillator.start(now);
    oscillator.stop(now + duration + 0.02);
  };

  return {
    coin: () => {
      tone(880, 0.08, "triangle");
      setTimeout(() => tone(1320, 0.11, "triangle"), 60);
    },
    tick: () => tone(620, 0.08, "square"),
    flip: () => tone(520, 0.1, "sawtooth")
  };
}

export default function App() {
  const [assets, setAssets] = useState<AssetManifest | null>(null);
  const [boardConfig, setBoardConfig] = useState<BoardConfig | null>(null);
  const [gameInfo, setGameInfo] = useState<GameInfo | null>(null);
  const [gameType, setGameType] = useState<GameType>("gold_rush");
  const [simulationGameType, setSimulationGameType] = useState<GameType>("gold_rush");
  const [seed, setSeed] = useState<number>(START_SEED);
  const [simulationSeed, setSimulationSeed] = useState<number>(START_SEED);
  const [simulationNGames, setSimulationNGames] = useState<number>(100);
  const [humanPlayerCount, setHumanPlayerCount] = useState<number>(1);
  const [humanSeat, setHumanSeat] = useState<number | null>(0);
  const [customHumanSeats, setCustomHumanSeats] = useState<number[] | null>(null);
  const [volMode, setVolMode] = useState<string>("per_round");
  const [simulationVolMode, setSimulationVolMode] = useState<string>("per_round");
  const [botIdsBySeat, setBotIdsBySeat] = useState<string[]>([]);
  const [simulationInfo, setSimulationInfo] = useState<GameInfo | null>(null);
  const [simulationBotIdsBySeat, setSimulationBotIdsBySeat] = useState<string[]>([]);
  const [state, setState] = useState<GameState | null>(null);
  const [logs, setLogs] = useState<string[]>([]);
  const [logCursor, setLogCursor] = useState<number>(0);
  const [telemetry, setTelemetry] = useState<TelemetrySnapshot[]>([]);
  const [legalActions, setLegalActions] = useState<EngineAction[]>([]);
  const [busy, setBusy] = useState<boolean>(false);
  const [autoRunning, setAutoRunning] = useState<boolean>(false);
  const [showLanding, setShowLanding] = useState<boolean>(true);
  const [landingAdvancedOpen, setLandingAdvancedOpen] = useState<boolean>(false);
  const [tab, setTab] = useState<TabKey>("play");
  const [speedMs, setSpeedMs] = useState<number>(450);
  const [replayMode, setReplayMode] = useState<boolean>(false);
  const [replayIndex, setReplayIndex] = useState<number>(0);
  const [error, setError] = useState<string>("");
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(false);
  const [simulationJob, setSimulationJob] = useState<SimulationJob | null>(null);
  const [simulationBusy, setSimulationBusy] = useState<boolean>(false);
  const audio = useAudioCue();
  const prevSpotRef = useRef<number | null>(null);
  const prevEventRef = useRef<string>("");

  useEffect(() => {
    const load = async () => {
      try {
        const [manifest, config, info] = await Promise.all([
          fetchAssetManifest(),
          fetchBoardConfig(),
          fetchGameInfo(gameType)
        ]);
        setAssets(manifest);
        setBoardConfig(config);
        setGameInfo(info);
        setVolMode(info.vol_modes[0] || "per_round");
        setBotIdsBySeat(Array.from({ length: info.constants.num_players }, () => info.default_bot));
        setSimulationInfo(info);
        setSimulationVolMode(info.vol_modes[0] || "per_round");
        setSimulationBotIdsBySeat(Array.from({ length: info.constants.num_players }, () => info.default_bot));
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      }
    };
    load();
  }, []);

  useEffect(() => {
    const loadGameInfo = async () => {
      try {
        const info = await fetchGameInfo(gameType);
        setGameInfo(info);
        setVolMode((current) => (info.vol_modes.includes(current) ? current : info.vol_modes[0] || "per_round"));
        setBotIdsBySeat((current) =>
          Array.from({ length: info.constants.num_players }, (_, seat) => current[seat] || info.default_bot)
        );
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      }
    };
    loadGameInfo();
  }, [gameType]);

  useEffect(() => {
    const loadSimulationInfo = async () => {
      try {
        const info = await fetchGameInfo(simulationGameType);
        setSimulationInfo(info);
        setSimulationVolMode((current) =>
          info.vol_modes.includes(current) ? current : info.vol_modes[0] || "per_round"
        );
        setSimulationBotIdsBySeat((current) =>
          Array.from({ length: info.constants.num_players }, (_, seat) => current[seat] || info.default_bot)
        );
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      }
    };
    loadSimulationInfo();
  }, [simulationGameType]);

  useEffect(() => {
    if (!state) return;
    const spot = state.snapshot.spot_price;
    if (prevSpotRef.current !== null && prevSpotRef.current !== spot) {
      audio.tick();
    }
    prevSpotRef.current = spot;

    if (prevEventRef.current && prevEventRef.current !== state.snapshot.current_event) {
      audio.flip();
    }
    prevEventRef.current = state.snapshot.current_event;
  }, [state, audio]);

  useEffect(() => {
    if (!autoRunning || !state || busy || state.gameOver || state.awaitingHuman) {
      return;
    }
    const timer = window.setTimeout(async () => {
      await runStateMutation(async () => stepGame(state.gameId));
    }, speedMs);
    return () => window.clearTimeout(timer);
  }, [autoRunning, state, busy, speedMs]);

  useEffect(() => {
    if (!simulationJob || simulationJob.status === "completed" || simulationJob.status === "failed") {
      return;
    }
    const timer = window.setTimeout(async () => {
      try {
        const next = await getSimulation(simulationJob.jobId);
        setSimulationJob(next);
        setSimulationBusy(next.status === "queued" || next.status === "running");
        if (next.status === "failed") {
          setError(next.error || "Simulation failed.");
        }
      } catch (err) {
        setSimulationBusy(false);
        setError(err instanceof Error ? err.message : String(err));
      }
    }, 800);
    return () => window.clearTimeout(timer);
  }, [simulationJob]);

  const activeReplay = useMemo(
    () => (replayMode && telemetry.length > 0 ? telemetry[Math.min(replayIndex, telemetry.length - 1)] : null),
    [replayMode, replayIndex, telemetry]
  );

  const syncArtifacts = async (gameId: number) => {
    const [logData, telemetryData] = await Promise.all([getLogs(gameId, logCursor), getTelemetry(gameId)]);
    if (logData.lines.length > 0) {
      setLogs((prev) => [...prev, ...logData.lines]);
    }
    setLogCursor(logData.next_index);
    setTelemetry(telemetryData.history);
  };

  const refreshLegalActions = async (nextState: GameState) => {
    if (nextState.awaitingHuman) {
      const legal = await getLegalActions(nextState.gameId);
      setLegalActions(legal.actions);
    } else {
      setLegalActions([]);
    }
  };

  const runStateMutation = async (work: () => Promise<GameState>) => {
    try {
      setBusy(true);
      const nextState = await work();
      setState(nextState);
      setError(nextState.error || "");
      await syncArtifacts(nextState.gameId);
      await refreshLegalActions(nextState);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setAutoRunning(false);
    } finally {
      setBusy(false);
    }
  };

  const handleCreateGame = async (options?: { enterGame?: boolean }) => {
    if (!gameInfo) return;
    setBusy(true);
    setLogs([]);
    setLogCursor(0);
    setTelemetry([]);
    setLegalActions([]);
    setAutoRunning(false);
    setReplayMode(false);
    try {
      const resolvedHumanSeats = humanSeatsList;
      const created = await createGame({
        game_type: gameType,
        seed,
        human_seat: humanSeat,
        human_player_count: humanPlayerCount,
        human_seats: resolvedHumanSeats,
        bot_ids_by_seat: botIdsBySeat,
        vol_mode: volMode
      });
      setState(created.state);
      setGameInfo(created.gameInfo);
      setError("");
      if (options?.enterGame !== false) {
        enterGameScreen("play");
      }
      await syncArtifacts(created.gameId);
      await refreshLegalActions(created.state);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const handleRunSimulation = async () => {
    if (!simulationInfo) return;
    try {
      setSimulationBusy(true);
      setError("");
      const job = await createSimulation({
        game_type: simulationGameType,
        seed: simulationSeed,
        n_games: simulationNGames,
        bot_ids_by_seat: simulationBotIdsBySeat,
        vol_mode: simulationVolMode
      });
      setSimulationJob(job);
    } catch (err) {
      setSimulationBusy(false);
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleCopyShareLink = async () => {
    try {
      await navigator.clipboard.writeText(window.location.href);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const topScoreboard = useMemo(() => {
    if (!state) return [];
    return [...state.snapshot.players].sort((a, b) => b.net_worth - a.net_worth);
  }, [state]);
  const totalPlayers = gameInfo?.constants.num_players ?? 4;
  const logoUrl = assets?.branding?.logo || "/assets/source/raw/au_the_game_of_gold_logo.png";

  const humanSeatsPreview = useMemo(() => {
    const total = gameInfo?.constants.num_players ?? 4;
    if (customHumanSeats && customHumanSeats.length > 0) {
      return new Set<number>(normalizeSeatList(total, customHumanSeats));
    }
    return new Set<number>(buildContiguousHumanSeats(total, humanPlayerCount, humanSeat));
  }, [customHumanSeats, gameInfo, humanPlayerCount, humanSeat]);

  const humanSeatsList = useMemo(
    () => Array.from(humanSeatsPreview).sort((a, b) => a - b),
    [humanSeatsPreview]
  );

  const handleSimpleHumanCountChange = (count: number) => {
    setCustomHumanSeats(null);
    setHumanPlayerCount(count);
  };

  const handleSimpleHumanSeatChange = (seat: number) => {
    setCustomHumanSeats(null);
    setHumanSeat(seat);
  };

  const handleAdvancedSeatModeChange = (seat: number, mode: "human" | "bot") => {
    const total = gameInfo?.constants.num_players ?? 4;
    const nextSeats = new Set(humanSeatsList);
    if (mode === "human") {
      nextSeats.add(seat);
    } else {
      nextSeats.delete(seat);
    }
    const normalized = normalizeSeatList(total, Array.from(nextSeats));
    setCustomHumanSeats(normalized);
    setHumanPlayerCount(normalized.length);
    setHumanSeat(normalized.length > 0 ? normalized[0] : 0);
  };

  const enterGameScreen = (nextTab: TabKey = "play") => {
    setShowLanding(false);
    setSidebarCollapsed(true);
    setTab(nextTab);
  };

  const handleMainAction = async (action: EngineAction) => {
    if (!state) return;
    audio.coin();
    await runStateMutation(async () => executeHumanMain(state.gameId, action));
  };

  const landingView = (
    <div className="min-h-screen bg-parchment text-stone-100">
      <div className="mx-auto flex min-h-screen max-w-[1560px] flex-col px-4 py-8 lg:px-8">
        {error && (
          <div className="mb-4 rounded-2xl border border-red-300/20 bg-red-500/10 px-4 py-3 text-sm text-red-100">
            {error}
          </div>
        )}
        <div className="grid flex-1 gap-8 lg:grid-cols-[minmax(0,1.15fr)_minmax(360px,520px)] lg:items-start">
          <div className="space-y-6 lg:sticky lg:top-8 lg:self-start">
            <div className="inline-flex items-center gap-2 rounded-full border border-amber-300/25 bg-amber-300/8 px-4 py-1 text-xs uppercase tracking-[0.32em] text-amber-200">
              <Sparkles className="h-4 w-4" />
              Prototype Digital Edition
            </div>

            <div className="rounded-[36px] border border-amber-200/15 bg-black/28 p-6 shadow-board backdrop-blur-xl">
              <div className="flex justify-center lg:justify-start">
                <img
                  src={logoUrl}
                  alt="AU: The Game of Gold"
                  className="max-h-[240px] w-full max-w-[860px] object-contain drop-shadow-[0_18px_30px_rgba(0,0,0,0.4)] md:max-h-[280px]"
                />
              </div>
              <div className="mt-6 max-w-3xl space-y-4 text-lg leading-8 text-stone-200">
                <p>
                  AU: The Game of Gold is a strategy game about the rise and fall of the gold economy. Play <span className="text-amber-200">AU: Gold Rush</span>, a production-focused contest of ore, smelting, and liquidity, or <span className="text-amber-200">AU: The Golden Trade</span>, a sharper market game of speculation, leverage, and timing.
                </p>
                <p className="text-stone-300">
                  This digital edition is a playable prototype built for testing, iteration, and presentation. It uses the live Python engine behind the board game, with real market telemetry, bots, replay, and simulation tools.
                </p>
              </div>
            </div>

            <div className="rounded-[30px] border border-amber-200/15 bg-gradient-to-r from-amber-500/10 via-white/5 to-black/15 p-5 shadow-board">
              <div className="flex items-center gap-3 text-amber-100">
                <Users className="h-5 w-5" />
                <div className="font-display text-lg uppercase tracking-[0.2em]">Prototype Notice</div>
              </div>
              <div className="mt-2 text-sm leading-7 text-stone-300">
                This version is for playtesting and showcase use. Rules, balance, visuals, and interaction details may continue to evolve.
              </div>
            </div>
          </div>

          <div className="rounded-[36px] border border-white/10 bg-black/34 p-6 shadow-board backdrop-blur-xl">
            <div className="mb-5">
              <div className="font-display text-2xl uppercase tracking-[0.2em] text-amber-300">Session Setup</div>
              <div className="mt-2 text-sm text-stone-300">
                Start quickly with a standard table, or expand the session options for exact seats, bots, seed, and autoplay settings.
              </div>
            </div>

            <div className="grid gap-4">
              <label className="block text-sm text-stone-200">
                <div className="mb-2 uppercase tracking-[0.18em] text-stone-400">Game</div>
                <select
                  value={gameType}
                  onChange={(e) => setGameType(e.target.value as GameType)}
                  className="w-full rounded-2xl border border-white/10 bg-black/35 px-4 py-3"
                >
                  <option value="gold_rush">AU: Gold Rush</option>
                  <option value="capital_markets">AU: The Golden Trade</option>
                </select>
              </label>

              <label className="block text-sm text-stone-200">
                <div className="mb-2 uppercase tracking-[0.18em] text-stone-400">Players</div>
                <select
                  value={String(totalPlayers)}
                  disabled
                  className="w-full rounded-2xl border border-white/10 bg-black/25 px-4 py-3 opacity-80"
                >
                  <option value={totalPlayers}>{totalPlayers} Players (current prototype)</option>
                </select>
              </label>

              <label className="block text-sm text-stone-200">
                <div className="mb-2 uppercase tracking-[0.18em] text-stone-400">Humans</div>
                <select
                  value={String(humanPlayerCount)}
                  onChange={(e) => handleSimpleHumanCountChange(Number(e.target.value))}
                  className="w-full rounded-2xl border border-white/10 bg-black/35 px-4 py-3"
                >
                  {gameInfo &&
                    Array.from({ length: gameInfo.constants.num_players + 1 }, (_, count) => (
                      <option key={count} value={count}>
                        {count === 0 ? "0 (Bots vs Bots)" : String(count)}
                      </option>
                    ))}
                </select>
              </label>

              <div className="rounded-2xl border border-white/10 bg-white/5 px-4 py-3 text-xs uppercase tracking-[0.16em] text-stone-300">
                Human seats: {humanSeatsList.length > 0 ? humanSeatsList.map((seat) => `P${seat}`).join(", ") : "None"}
              </div>

              <button
                type="button"
                onClick={() => handleCreateGame({ enterGame: true })}
                disabled={busy || !gameInfo}
                className="w-full rounded-2xl border border-amber-200/30 bg-gradient-to-r from-amber-600/75 to-yellow-500/55 px-4 py-4 font-display text-lg uppercase tracking-[0.18em] text-white disabled:opacity-40"
              >
                <span className="inline-flex items-center gap-2">
                  {busy ? "Preparing Session..." : "Start Game"}
                  <ArrowRight className="h-5 w-5" />
                </span>
              </button>

              <button
                type="button"
                onClick={() => {
                  setSimulationGameType(gameType);
                  setSimulationVolMode(volMode);
                  setSimulationBotIdsBySeat(botIdsBySeat);
                  enterGameScreen("simulation");
                }}
                className="w-full rounded-2xl border border-white/12 bg-white/6 px-4 py-3 text-sm font-semibold text-stone-100"
              >
                Open Simulation Mode
              </button>
            </div>

            <div className="mt-6 rounded-[24px] border border-white/10 bg-white/5">
              <button
                type="button"
                onClick={() => setLandingAdvancedOpen((prev) => !prev)}
                className="flex w-full items-center justify-between px-5 py-4 text-left"
              >
                <div>
                  <div className="font-display text-lg uppercase tracking-[0.18em] text-amber-200">Advanced Setup</div>
                  <div className="mt-1 text-sm text-stone-400">Exact seat roles, bot lineup, seed, and pacing controls.</div>
                </div>
                {landingAdvancedOpen ? (
                  <ChevronUp className="h-5 w-5 text-amber-200" />
                ) : (
                  <ChevronDown className="h-5 w-5 text-amber-200" />
                )}
              </button>

              <AnimatePresence initial={false}>
                {landingAdvancedOpen && (
                  <motion.div
                    initial={{ opacity: 0, height: 0 }}
                    animate={{ opacity: 1, height: "auto" }}
                    exit={{ opacity: 0, height: 0 }}
                    className="overflow-hidden"
                  >
                    <div className="space-y-4 border-t border-white/10 px-5 py-5">
                      <label className="block text-sm text-stone-200">
                        <div className="mb-2 uppercase tracking-[0.18em] text-stone-400">Seed</div>
                        <input
                          type="number"
                          value={seed}
                          onChange={(e) => setSeed(Number(e.target.value))}
                          className="w-full rounded-2xl border border-white/10 bg-black/35 px-4 py-3"
                        />
                      </label>

                      <label className="block text-sm text-stone-200">
                        <div className="mb-2 uppercase tracking-[0.18em] text-stone-400">Starting Human Seat</div>
                        <select
                          value={String(humanSeat ?? 0)}
                          onChange={(e) => handleSimpleHumanSeatChange(Number(e.target.value))}
                          className="w-full rounded-2xl border border-white/10 bg-black/35 px-4 py-3 disabled:opacity-40"
                          disabled={!gameInfo || humanPlayerCount <= 0}
                        >
                          {gameInfo &&
                            Array.from({ length: gameInfo.constants.num_players }, (_, seat) => (
                              <option key={seat} value={seat}>
                                Seat P{seat}
                              </option>
                            ))}
                        </select>
                      </label>

                      {gameInfo?.vol_modes?.length ? (
                        <label className="block text-sm text-stone-200">
                          <div className="mb-2 uppercase tracking-[0.18em] text-stone-400">Volatility Mode</div>
                          <select
                            value={volMode}
                            onChange={(e) => setVolMode(e.target.value)}
                            className="w-full rounded-2xl border border-white/10 bg-black/35 px-4 py-3"
                          >
                            {gameInfo.vol_modes.map((mode) => (
                              <option key={mode} value={mode}>
                                {titleize(mode)}
                              </option>
                            ))}
                          </select>
                        </label>
                      ) : null}

                      <div className="rounded-2xl border border-white/10 bg-black/20 p-4">
                        <div className="mb-3 uppercase tracking-[0.18em] text-stone-400">Seat Roles & Bots</div>
                        <div className="grid gap-3">
                          {gameInfo &&
                            Array.from({ length: gameInfo.constants.num_players }, (_, seat) => {
                              const seatIsHuman = humanSeatsPreview.has(seat);
                              return (
                                <div key={`landing-seat-${seat}`} className="rounded-2xl border border-white/10 bg-white/5 p-3">
                                  <div className="mb-3 flex items-center justify-between">
                                    <div className="font-display text-base uppercase tracking-[0.16em] text-amber-200">Seat P{seat}</div>
                                    <select
                                      value={seatIsHuman ? "human" : "bot"}
                                      onChange={(e) => handleAdvancedSeatModeChange(seat, e.target.value as "human" | "bot")}
                                      className="rounded-xl border border-white/10 bg-black/35 px-3 py-2 text-sm"
                                    >
                                      <option value="bot">Bot</option>
                                      <option value="human">Human</option>
                                    </select>
                                  </div>
                                  <select
                                    disabled={seatIsHuman}
                                    value={botIdsBySeat[seat] || gameInfo.default_bot}
                                    onChange={(e) =>
                                      setBotIdsBySeat((prev) => {
                                        const next = [...prev];
                                        next[seat] = e.target.value;
                                        return next;
                                      })
                                    }
                                    className="w-full rounded-2xl border border-white/10 bg-black/35 px-4 py-3 disabled:opacity-40"
                                  >
                                    {gameInfo.bot_ids.map((botId) => (
                                      <option key={botId} value={botId}>
                                        {botId}
                                      </option>
                                    ))}
                                  </select>
                                </div>
                              );
                            })}
                        </div>
                      </div>

                      <div className="rounded-2xl border border-white/10 bg-white/5 p-4">
                        <div className="mb-2 uppercase tracking-[0.18em] text-stone-400">Autoplay Speed</div>
                        <input
                          type="range"
                          min={120}
                          max={1500}
                          step={30}
                          value={speedMs}
                          onChange={(e) => setSpeedMs(Number(e.target.value))}
                          className="w-full"
                        />
                        <div className="mt-2 text-sm text-stone-300">{speedMs} ms / action</div>
                      </div>
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>
          </div>
        </div>

        <div className="mt-10 border-t border-white/10 pt-5 text-center text-xs uppercase tracking-[0.2em] text-stone-400">
          © 2026 AU: The Game of Gold — Prototype by Benjamin Chinnock. All rights reserved.
        </div>
      </div>
    </div>
  );

  const sidebar = (
    <div className="space-y-4 rounded-[28px] border border-white/10 bg-black/30 p-5 shadow-board">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="font-display text-xl uppercase tracking-[0.18em] text-amber-300">Session Setup</div>
          <div className="text-sm text-stone-300">Choose board, seats, bots, and launch a playable match.</div>
        </div>
        <button
          type="button"
          onClick={() => setSidebarCollapsed(true)}
          className="rounded-full border border-white/10 bg-white/5 p-2 text-stone-200 transition hover:border-amber-300/40 hover:text-amber-100"
          aria-label="Hide setup"
          title="Hide setup"
        >
          <ChevronLeft className="h-4 w-4" />
        </button>
      </div>

      <label className="block text-sm text-stone-200">
        <div className="mb-2 uppercase tracking-[0.18em] text-stone-400">Board</div>
        <select
          value={gameType}
          onChange={(e) => setGameType(e.target.value as GameType)}
          className="w-full rounded-2xl border border-white/10 bg-black/35 px-4 py-3"
        >
          <option value="gold_rush">Gold Rush</option>
          <option value="capital_markets">The Golden Trade</option>
        </select>
      </label>

      <label className="block text-sm text-stone-200">
        <div className="mb-2 uppercase tracking-[0.18em] text-stone-400">Seed</div>
        <input
          type="number"
          value={seed}
          onChange={(e) => setSeed(Number(e.target.value))}
          className="w-full rounded-2xl border border-white/10 bg-black/35 px-4 py-3"
        />
      </label>

      <label className="block text-sm text-stone-200">
        <div className="mb-2 uppercase tracking-[0.18em] text-stone-400">Human Players</div>
        <select
          value={String(humanPlayerCount)}
          onChange={(e) => handleSimpleHumanCountChange(Number(e.target.value))}
          className="w-full rounded-2xl border border-white/10 bg-black/35 px-4 py-3"
        >
          {gameInfo &&
            Array.from({ length: gameInfo.constants.num_players + 1 }, (_, count) => (
              <option key={count} value={count}>
                {count === 0 ? "0 (Bots vs Bots)" : String(count)}
              </option>
            ))}
        </select>
      </label>

      <label className="block text-sm text-stone-200">
        <div className="mb-2 uppercase tracking-[0.18em] text-stone-400">Starting Human Seat</div>
        <select
          value={String(humanSeat ?? 0)}
          onChange={(e) => handleSimpleHumanSeatChange(Number(e.target.value))}
          className="w-full rounded-2xl border border-white/10 bg-black/35 px-4 py-3 disabled:opacity-40"
          disabled={!gameInfo || humanPlayerCount <= 0}
        >
          {gameInfo &&
            Array.from({ length: gameInfo.constants.num_players }, (_, seat) => (
              <option key={seat} value={seat}>
                Seat P{seat}
              </option>
            ))}
        </select>
      </label>

      {gameInfo && humanPlayerCount > 0 && (
        <div className="rounded-2xl border border-white/10 bg-white/5 px-4 py-3 text-xs uppercase tracking-[0.16em] text-stone-300">
          Human seats: {humanSeatsList.map((seat) => `P${seat}`).join(", ")}
        </div>
      )}

      {gameInfo?.vol_modes?.length ? (
        <label className="block text-sm text-stone-200">
          <div className="mb-2 uppercase tracking-[0.18em] text-stone-400">Volatility Mode</div>
          <select
            value={volMode}
            onChange={(e) => setVolMode(e.target.value)}
            className="w-full rounded-2xl border border-white/10 bg-black/35 px-4 py-3"
          >
            {gameInfo.vol_modes.map((mode) => (
              <option key={mode} value={mode}>
                {titleize(mode)}
              </option>
            ))}
          </select>
        </label>
      ) : null}

      {gameInfo && (
        <div className="grid gap-3">
          <div className="uppercase tracking-[0.18em] text-stone-400">Seat Bots</div>
          {Array.from({ length: gameInfo.constants.num_players }, (_, seat) => (
            <label key={seat} className="block text-sm text-stone-200">
              <div className="mb-2 flex items-center justify-between">
                <span>P{seat}</span>
                {humanSeatsPreview.has(seat) && <span className="rounded-full bg-amber-300/15 px-2 py-1 text-[11px] uppercase tracking-[0.2em] text-amber-200">Human</span>}
              </div>
              <select
                disabled={humanSeatsPreview.has(seat)}
                value={botIdsBySeat[seat] || gameInfo.default_bot}
                onChange={(e) =>
                  setBotIdsBySeat((prev) => {
                    const next = [...prev];
                    next[seat] = e.target.value;
                    return next;
                  })
                }
                className="w-full rounded-2xl border border-white/10 bg-black/35 px-4 py-3 disabled:opacity-40"
              >
                {gameInfo.bot_ids.map((botId) => (
                  <option key={botId} value={botId}>
                    {botId}
                  </option>
                ))}
              </select>
            </label>
          ))}
        </div>
      )}

      <button
        type="button"
        onClick={() => handleCreateGame({ enterGame: false })}
        disabled={busy || !gameInfo}
        className="w-full rounded-2xl border border-amber-200/30 bg-gradient-to-r from-amber-600/70 to-yellow-500/50 px-4 py-4 font-display text-lg uppercase tracking-[0.18em] text-white disabled:opacity-40"
      >
        {busy ? "Preparing..." : "Start New Game"}
      </button>

      <div className="rounded-2xl border border-white/10 bg-white/5 p-4">
        <div className="mb-2 uppercase tracking-[0.18em] text-stone-400">Simulation Speed</div>
        <input
          type="range"
          min={120}
          max={1500}
          step={30}
          value={speedMs}
          onChange={(e) => setSpeedMs(Number(e.target.value))}
          className="w-full"
        />
        <div className="mt-2 text-sm text-stone-300">{speedMs} ms / action</div>
      </div>
    </div>
  );

  if (showLanding) {
    return landingView;
  }

  return (
    <div className="min-h-screen bg-parchment text-stone-100">
      <div className="mx-auto max-w-[1800px] px-4 py-6 lg:px-6">
        <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
          <div>
            <div className="mb-2 inline-flex items-center gap-2 rounded-full border border-amber-300/25 bg-amber-300/8 px-4 py-1 text-xs uppercase tracking-[0.32em] text-amber-200">
              <Sparkles className="h-4 w-4" />
              Digital Prototype
            </div>
            <h1 className="font-display text-4xl uppercase tracking-[0.2em] text-amber-200 md:text-5xl">
              AU: The Game of Gold
            </h1>
            <p className="mt-2 max-w-3xl text-stone-300">
              AU: The Game of Gold — Play Gold Rush or The Golden Trade. A browser-ready digital prototype driven by the
              existing Python engine.
            </p>
          </div>

          <div className="flex flex-wrap gap-2">
            {[
              { key: "play", label: "Play", icon: Gamepad2 },
              { key: "replay", label: "Replay", icon: ScrollText },
              { key: "simulation", label: "Simulation", icon: BarChart3 },
              { key: "rules", label: "Rules", icon: ScrollText }
            ].map((item) => (
              <button
                key={item.key}
                type="button"
                onClick={() => setTab(item.key as TabKey)}
                className={`rounded-full border px-4 py-2 text-sm font-semibold ${
                  tab === item.key
                    ? "border-amber-300/50 bg-amber-300/12 text-amber-100"
                    : "border-white/10 bg-white/5 text-stone-200"
                }`}
              >
                <span className="inline-flex items-center gap-2">
                  <item.icon className="h-4 w-4" />
                  {item.label}
                </span>
              </button>
            ))}
            <button
              type="button"
              onClick={handleCopyShareLink}
              className="rounded-full border border-white/10 bg-white/5 px-4 py-2 text-sm font-semibold text-stone-200"
            >
              <span className="inline-flex items-center gap-2">
                <Copy className="h-4 w-4" />
                Copy Share Link
              </span>
            </button>
            <button
              type="button"
              onClick={() => setTab("simulation")}
              className="rounded-full border border-amber-300/25 bg-amber-300/10 px-4 py-2 text-sm font-semibold text-amber-100"
            >
              Open Simulation Demo
            </button>
          </div>
        </div>

        {error && (
          <div className="mb-4 rounded-2xl border border-red-300/20 bg-red-500/10 px-4 py-3 text-sm text-red-100">
            {error}
          </div>
        )}

        <div className={clsx("grid gap-5", sidebarCollapsed ? "xl:grid-cols-[72px_minmax(0,1fr)]" : "xl:grid-cols-[360px_minmax(0,1fr)]")}>
          <div className="space-y-4">
            {!sidebarCollapsed ? sidebar : (
              <div className="flex justify-center">
                <button
                  type="button"
                  onClick={() => setSidebarCollapsed(false)}
                  className="rounded-full border border-white/10 bg-black/30 p-3 text-stone-200 shadow-board transition hover:border-amber-300/40 hover:text-amber-100"
                  aria-label="Show setup"
                  title="Show setup"
                >
                  <ChevronRight className="h-5 w-5" />
                </button>
              </div>
            )}
          </div>

          <div className="space-y-5">
            {state && (
              <div className="grid gap-3 rounded-[28px] border border-white/10 bg-black/30 p-4 shadow-board md:grid-cols-4">
                {topScoreboard.map((player) => (
                  <div key={player.pid} className="rounded-2xl border border-white/10 bg-white/5 px-4 py-3">
                    <div className="mb-1 flex items-center justify-between">
                      <div className="font-display text-lg uppercase tracking-[0.15em] text-amber-200">P{player.pid}</div>
                      <div className="text-xs uppercase tracking-[0.2em] text-stone-400">{player.bot_name}</div>
                    </div>
                    <div className="text-2xl font-semibold">{currency(player.net_worth)}</div>
                    <div className="mt-1 text-xs uppercase tracking-[0.18em] text-stone-400">
                      Cash {currency(player.cash)} · Gold {player.gold_hand}
                    </div>
                  </div>
                ))}
              </div>
            )}

            {tab === "play" && assets && boardConfig && state && (
              <>
                <div className="flex flex-wrap items-center gap-3 rounded-[24px] border border-white/10 bg-black/30 px-4 py-3 shadow-board">
                  <button
                    type="button"
                    onClick={() => runStateMutation(async () => stepGame(state.gameId))}
                    disabled={busy || state.gameOver}
                    className="rounded-full border border-white/10 bg-white/5 px-4 py-2 text-sm font-semibold text-stone-100 disabled:opacity-40"
                  >
                    <span className="inline-flex items-center gap-2">
                      <StepForward className="h-4 w-4" />
                      Step
                    </span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      if (state.awaitingHuman) return;
                      setAutoRunning((prev) => !prev);
                    }}
                    disabled={busy || state.gameOver || state.awaitingHuman}
                    className="rounded-full border border-amber-300/25 bg-amber-300/10 px-4 py-2 text-sm font-semibold text-amber-100 disabled:opacity-40"
                  >
                    <span className="inline-flex items-center gap-2">
                      <Play className="h-4 w-4" />
                      {autoRunning ? "Pause Autoplay" : "Autoplay"}
                    </span>
                  </button>
                  <div className="rounded-full border border-white/10 bg-white/5 px-4 py-2 text-sm text-stone-200">
                    {state.gameOver
                      ? `Winner: P${state.finalResults?.winner ?? "-"}`
                      : state.awaitingHuman
                        ? `Human turn: P${state.humanPid}`
                        : `Current turn: P${currentTurnPid(state) ?? "-"}`}
                  </div>
                  {state.lastBotAction && (
                    <div className="rounded-full border border-emerald-300/20 bg-emerald-500/10 px-4 py-2 text-sm text-emerald-100">
                      <span className="inline-flex items-center gap-2">
                        <Bot className="h-4 w-4" />
                        {state.lastBotAction}
                      </span>
                    </div>
                  )}
                  {busy && (
                    <div className="text-stone-300">
                      <span className="inline-flex items-center gap-2">
                        <LoaderCircle className="h-4 w-4 animate-spin" />
                        Syncing engine
                      </span>
                    </div>
                  )}
                </div>

                <BoardScene
                  snapshot={state.snapshot}
                  boardConfig={boardConfig}
                  assets={assets}
                  replaySnapshot={activeReplay}
                  currentTurnPid={currentTurnPid(state)}
                  primaryHumanPid={state.humanPids[0] ?? state.humanPid}
                  humanPids={state.humanPids}
                />

                {!replayMode && (
                  <ActionPanel
                    gameType={state.gameType}
                    snapshot={state.snapshot}
                    humanPid={state.humanPid}
                    legalActions={legalActions}
                    disabled={busy || !state.awaitingHuman}
                    onExecuteMain={handleMainAction}
                    onEndTurn={() => runStateMutation(async () => endHumanTurn(state.gameId))}
                    onBuyUpgrade={(upgrade) => runStateMutation(async () => secondaryBuyUpgrade(state.gameId, upgrade))}
                    onSellOre={(cardName) => runStateMutation(async () => secondarySellOre(state.gameId, cardName))}
                    onRepayDebt={(debtType, payWith, qty) =>
                      runStateMutation(async () => secondaryRepayDebt(state.gameId, debtType, payWith, qty))
                    }
                    onEmergencyBorrow={(debtType, qty) =>
                      runStateMutation(async () => secondaryEmergencyBorrow(state.gameId, debtType, qty))
                    }
                    humanTurn={state.awaitingHuman}
                  />
                )}

                <div className="rounded-[28px] border border-white/10 bg-black/35 p-5 shadow-board">
                  <div className="mb-3 font-display text-xl uppercase tracking-[0.18em] text-amber-300">Turn Log</div>
                  <div className="max-h-[260px] overflow-y-auto rounded-2xl border border-white/10 bg-black/35 p-4 font-mono text-xs leading-6 text-stone-200">
                    {logs.slice(-30).map((line, idx) => (
                      <div key={`${idx}-${line}`}>{line}</div>
                    ))}
                  </div>
                </div>
              </>
            )}

            {tab === "play" && (!assets || !boardConfig || !state) && (
              <div className="rounded-[28px] border border-white/10 bg-black/30 p-6 shadow-board">
                <div className="font-display text-2xl uppercase tracking-[0.18em] text-amber-300">Ready To Launch</div>
                <div className="mt-2 max-w-2xl text-stone-300">
                  Configure a board, seed, seats, and bot lineup in Session Setup, then start a new game. For automated
                  showcase runs, open the Simulation tab.
                </div>
              </div>
            )}

            {tab === "replay" && (
              <div className="space-y-4">
                <div className="rounded-[28px] border border-white/10 bg-black/30 p-5 shadow-board">
                  <div className="flex flex-wrap items-center justify-between gap-4">
                    <div>
                      <div className="font-display text-xl uppercase tracking-[0.18em] text-amber-300">Replay Timeline</div>
                      <div className="text-sm text-stone-300">
                        Scrub through telemetry snapshots and inspect the current game’s price path, liquidity, and net worth.
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => setReplayMode((prev) => !prev)}
                      className={`rounded-full border px-4 py-2 text-sm font-semibold ${
                        replayMode
                          ? "border-amber-300/50 bg-amber-300/12 text-amber-100"
                          : "border-white/10 bg-white/5 text-stone-200"
                      }`}
                    >
                      {replayMode ? "Exit Replay Overlay" : "Enable Replay Overlay"}
                    </button>
                  </div>

                  <input
                    type="range"
                    min={0}
                    max={Math.max(0, telemetry.length - 1)}
                    value={Math.min(replayIndex, Math.max(0, telemetry.length - 1))}
                    onChange={(e) => setReplayIndex(Number(e.target.value))}
                    className="mt-4 w-full"
                  />

                  {activeReplay ? (
                    <div className="mt-4 grid gap-4 md:grid-cols-4">
                      <div className="rounded-2xl border border-white/10 bg-white/5 p-4">
                        <div className="text-[11px] uppercase tracking-[0.2em] text-stone-400">Round</div>
                        <div className="font-display text-3xl text-white">{activeReplay.round_number}</div>
                      </div>
                      <div className="rounded-2xl border border-white/10 bg-white/5 p-4">
                        <div className="text-[11px] uppercase tracking-[0.2em] text-stone-400">Phase</div>
                        <div className="font-display text-3xl text-white">{activeReplay.phase}</div>
                      </div>
                      <div className="rounded-2xl border border-white/10 bg-white/5 p-4">
                        <div className="text-[11px] uppercase tracking-[0.2em] text-stone-400">Spot</div>
                        <div className="font-display text-3xl text-white">{currency(activeReplay.spot_price)}</div>
                      </div>
                      <div className="rounded-2xl border border-white/10 bg-white/5 p-4">
                        <div className="text-[11px] uppercase tracking-[0.2em] text-stone-400">Trigger</div>
                        <div className="font-display text-xl text-white">{titleize(activeReplay.trigger)}</div>
                      </div>
                    </div>
                  ) : (
                    <div className="mt-4 text-stone-300">No telemetry snapshots yet. Start or step a game first.</div>
                  )}
                </div>
                <AnalyticsPanel telemetry={telemetry} gameType={gameType} />
              </div>
            )}

            {tab === "simulation" && (
              <SimulationPanel
                gameType={simulationGameType}
                gameInfo={simulationInfo}
                botIdsBySeat={simulationBotIdsBySeat}
                seed={simulationSeed}
                nGames={simulationNGames}
                volMode={simulationVolMode}
                busy={simulationBusy}
                job={simulationJob}
                error={simulationJob?.status === "failed" ? simulationJob.error : ""}
                onChangeGameType={setSimulationGameType}
                onChangeBotId={(seat, botId) =>
                  setSimulationBotIdsBySeat((prev) => {
                    const next = [...prev];
                    next[seat] = botId;
                    return next;
                  })
                }
                onChangeSeed={setSimulationSeed}
                onChangeNGames={setSimulationNGames}
                onChangeVolMode={setSimulationVolMode}
                onRun={handleRunSimulation}
              />
            )}

            {tab === "rules" && (
              <div className="space-y-4">
                <div className="rounded-[24px] border border-white/10 bg-black/30 p-4 shadow-board">
                  <div className="font-display text-xl uppercase tracking-[0.18em] text-amber-300">Rules</div>
                  <div className="mt-1 text-sm text-stone-300">
                    Readable reference for the currently selected board and ruleset.
                  </div>
                </div>
                <RulesPanel gameType={gameType} gameInfo={gameInfo} />
              </div>
            )}
          </div>
        </div>
      </div>

      <AnimatePresence>
        {busy && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="pointer-events-none fixed inset-0 z-50 bg-black/15"
          />
        )}
      </AnimatePresence>
    </div>
  );
}
