import type { ReactNode } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis
} from "recharts";
import type { GameInfo, GameType, SimulationJob } from "../lib/types";
import { currency, titleize } from "../lib/utils";

type SimulationPanelProps = {
  gameType: GameType;
  gameInfo: GameInfo | null;
  botIdsBySeat: string[];
  seed: number;
  nGames: number;
  volMode: string;
  busy: boolean;
  job: SimulationJob | null;
  error?: string;
  onChangeGameType: (gameType: GameType) => void;
  onChangeBotId: (seat: number, botId: string) => void;
  onChangeSeed: (seed: number) => void;
  onChangeNGames: (nGames: number) => void;
  onChangeVolMode: (volMode: string) => void;
  onRun: () => void;
};

function section(title: string, children: ReactNode, subtitle = "") {
  return (
    <div className="rounded-[24px] border border-white/10 bg-black/35 p-4 shadow-board">
      <div className="mb-1 font-display text-xl uppercase tracking-[0.18em] text-amber-300">{title}</div>
      {subtitle && <div className="mb-4 text-sm text-stone-300">{subtitle}</div>}
      {children}
    </div>
  );
}

export function SimulationPanel({
  gameType,
  gameInfo,
  botIdsBySeat,
  seed,
  nGames,
  volMode,
  busy,
  job,
  error,
  onChangeGameType,
  onChangeBotId,
  onChangeSeed,
  onChangeNGames,
  onChangeVolMode,
  onRun
}: SimulationPanelProps) {
  const result = job?.result ?? null;
  const byRound = result?.byRound ?? [];
  const summary = result?.summary ?? null;
  const chartData = byRound.map((row) => ({
    round: row.round_number,
    spot: row.avg_spot_price,
    futures: row.avg_futures_price ?? null,
    exchange: row.avg_exchange_pool_gold,
    external: row.avg_external_pool_gold,
    playerGold: row.avg_total_player_gold,
    playerCash: row.avg_total_player_cash,
    playerOre: row.avg_total_player_ore ?? null,
    netWorth: row.avg_player_net_worth
  }));

  const progressPct = Math.max(0, Math.min(100, Math.round(100 * (job?.progress ?? 0))));

  return (
    <div className="space-y-5">
      {section(
        "Simulation Mode",
        <div className="grid gap-4 xl:grid-cols-[1.2fr_1fr]">
          <div className="grid gap-4 md:grid-cols-2">
            <label className="block text-sm text-stone-200">
              <div className="mb-2 uppercase tracking-[0.18em] text-stone-400">Board</div>
              <select
                value={gameType}
                onChange={(e) => onChangeGameType(e.target.value as GameType)}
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
                onChange={(e) => onChangeSeed(Number(e.target.value))}
                className="w-full rounded-2xl border border-white/10 bg-black/35 px-4 py-3"
              />
            </label>

            <label className="block text-sm text-stone-200">
              <div className="mb-2 uppercase tracking-[0.18em] text-stone-400">Games</div>
              <select
                value={String(nGames)}
                onChange={(e) => onChangeNGames(Number(e.target.value))}
                className="w-full rounded-2xl border border-white/10 bg-black/35 px-4 py-3"
              >
                {[1, 10, 25, 50, 100, 250, 500, 1000].map((count) => (
                  <option key={count} value={count}>
                    {count}
                  </option>
                ))}
              </select>
            </label>

            <label className="block text-sm text-stone-200">
              <div className="mb-2 uppercase tracking-[0.18em] text-stone-400">Volatility Mode</div>
              <select
                value={volMode}
                onChange={(e) => onChangeVolMode(e.target.value)}
                className="w-full rounded-2xl border border-white/10 bg-black/35 px-4 py-3"
                disabled={!gameInfo}
              >
                {(gameInfo?.vol_modes ?? ["per_round"]).map((mode) => (
                  <option key={mode} value={mode}>
                    {titleize(mode)}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="space-y-3">
            <div className="uppercase tracking-[0.18em] text-stone-400">Bot Lineup</div>
            {gameInfo &&
              Array.from({ length: gameInfo.constants.num_players }, (_, seat) => (
                <label key={seat} className="block text-sm text-stone-200">
                  <div className="mb-2">Seat P{seat}</div>
                  <select
                    value={botIdsBySeat[seat] || gameInfo.default_bot}
                    onChange={(e) => onChangeBotId(seat, e.target.value)}
                    className="w-full rounded-2xl border border-white/10 bg-black/35 px-4 py-3"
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

          <div className="md:col-span-2 xl:col-span-2">
            <button
              type="button"
              onClick={onRun}
              disabled={busy || !gameInfo}
              className="w-full rounded-2xl border border-amber-200/30 bg-gradient-to-r from-amber-600/70 to-yellow-500/50 px-4 py-4 font-display text-lg uppercase tracking-[0.18em] text-white disabled:opacity-40"
            >
              {busy ? "Launching..." : nGames === 1 ? "Run Single Simulation" : "Run Batch Simulation"}
            </button>
          </div>
        </div>,
        "Run one full bot game or a batch of automated simulations without entering play mode."
      )}

      {error ? (
        <div className="rounded-2xl border border-red-300/20 bg-red-500/10 px-4 py-3 text-sm text-red-100">{error}</div>
      ) : null}

      {job && job.status !== "completed" && job.status !== "failed" && (
        <div className="rounded-[24px] border border-white/10 bg-black/35 p-4 shadow-board">
          <div className="mb-3 flex items-center justify-between gap-4">
            <div>
              <div className="font-display text-xl uppercase tracking-[0.18em] text-amber-300">Simulation Progress</div>
              <div className="text-sm text-stone-300">
                {job.status === "queued" ? "Queued on backend." : "Running on backend."} {job.completedGames}/{job.totalGames} games complete.
              </div>
            </div>
            <div className="font-display text-2xl text-white">{progressPct}%</div>
          </div>
          <div className="h-3 overflow-hidden rounded-full bg-white/8">
            <div className="h-full bg-gradient-to-r from-amber-400 to-yellow-300" style={{ width: `${progressPct}%` }} />
          </div>
        </div>
      )}

      {job?.status === "failed" && (
        <div className="rounded-2xl border border-red-300/20 bg-red-500/10 px-4 py-3 text-sm text-red-100">
          {job.error || "Simulation failed."}
        </div>
      )}

      {summary &&
        section(
          "Simulation Summary",
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
            {[
              ["Games Run", String(summary.gamesRun)],
              ["Avg Winner NW", currency(summary.avgWinnerNW)],
              ["Avg Final NW", currency(summary.avgFinalNW)],
              ["Highest NW", currency(summary.highestNWObserved)],
              ["Lowest NW", currency(summary.lowestNWObserved)],
              ["Spot 500+", `${summary.pctGamesSpotHit500Plus.toFixed(1)}%`],
              ["Spot 1000", `${summary.pctGamesSpotHit1000.toFixed(1)}%`],
              ["Avg Final Spot", currency(summary.avgFinalSpotPrice)]
            ].map(([label, value]) => (
              <div key={label} className="rounded-2xl border border-white/10 bg-white/5 px-4 py-3">
                <div className="mb-2 text-[11px] uppercase tracking-[0.25em] text-stone-400">{label}</div>
                <div className="font-display text-2xl text-white">{value}</div>
              </div>
            ))}
          </div>
        )}

      {result?.botStats?.length
        ? section(
            "Bot Outcomes",
            <div className="overflow-x-auto">
              <table className="min-w-full border-separate border-spacing-y-2 text-sm text-stone-200">
                <thead>
                  <tr className="text-left text-[11px] uppercase tracking-[0.2em] text-stone-400">
                    <th className="px-3 py-2">Bot</th>
                    <th className="px-3 py-2">Appear</th>
                    <th className="px-3 py-2">Wins</th>
                    <th className="px-3 py-2">Win %</th>
                    <th className="px-3 py-2">Avg NW</th>
                    <th className="px-3 py-2">Avg Finish</th>
                    <th className="px-3 py-2">Avg Cash</th>
                    <th className="px-3 py-2">Avg Gold</th>
                  </tr>
                </thead>
                <tbody>
                  {result.botStats.map((row) => (
                    <tr key={row.bot} className="rounded-2xl bg-white/5">
                      <td className="px-3 py-3 font-semibold text-stone-50">{row.bot}</td>
                      <td className="px-3 py-3">{row.appearances}</td>
                      <td className="px-3 py-3">{row.wins}</td>
                      <td className="px-3 py-3">{(100 * row.winRate).toFixed(1)}%</td>
                      <td className="px-3 py-3">{currency(row.avgNW)}</td>
                      <td className="px-3 py-3">{row.avgFinish.toFixed(2)}</td>
                      <td className="px-3 py-3">{currency(row.avgCash)}</td>
                      <td className="px-3 py-3">{row.avgGold.toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        : null}

      {chartData.length > 0 &&
        section(
          "Simulation Charts",
          <div className="grid gap-5 xl:grid-cols-2">
            {section(
              "Average Spot Price",
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={chartData}>
                    <CartesianGrid stroke="rgba(255,255,255,0.08)" vertical={false} />
                    <XAxis dataKey="round" stroke="#cfc6b5" />
                    <YAxis stroke="#cfc6b5" />
                    <Tooltip />
                    <Line type="monotone" dataKey="spot" stroke="#f4c354" strokeWidth={3} dot={false} />
                    {gameType === "capital_markets" && (
                      <Line type="monotone" dataKey="futures" stroke="#a966ff" strokeWidth={2} dot={false} />
                    )}
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}

            {section(
              "Gold States",
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={chartData}>
                    <CartesianGrid stroke="rgba(255,255,255,0.08)" vertical={false} />
                    <XAxis dataKey="round" stroke="#cfc6b5" />
                    <YAxis stroke="#cfc6b5" />
                    <Tooltip />
                    <Area type="monotone" dataKey="exchange" stackId="a" stroke="#f4c354" fill="rgba(244,195,84,0.45)" />
                    <Area type="monotone" dataKey="external" stackId="a" stroke="#8a6f38" fill="rgba(138,111,56,0.35)" />
                    <Area type="monotone" dataKey="playerGold" stackId="a" stroke="#ffffff" fill="rgba(255,255,255,0.2)" />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            )}

            {section(
              "Cash and Net Worth",
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={chartData}>
                    <CartesianGrid stroke="rgba(255,255,255,0.08)" vertical={false} />
                    <XAxis dataKey="round" stroke="#cfc6b5" />
                    <YAxis stroke="#cfc6b5" />
                    <Tooltip />
                    <Line type="monotone" dataKey="playerCash" stroke="#75d3ff" strokeWidth={2.5} dot={false} />
                    <Line type="monotone" dataKey="netWorth" stroke="#f7f0d2" strokeWidth={2.5} dot={false} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}

            {section(
              gameType === "gold_rush" ? "Player Gold and Ore" : "Player Gold",
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={chartData}>
                    <CartesianGrid stroke="rgba(255,255,255,0.08)" vertical={false} />
                    <XAxis dataKey="round" stroke="#cfc6b5" />
                    <YAxis stroke="#cfc6b5" />
                    <Tooltip />
                    <Line type="monotone" dataKey="playerGold" stroke="#f4c354" strokeWidth={2.5} dot={false} />
                    {gameType === "gold_rush" && (
                      <Line type="monotone" dataKey="playerOre" stroke="#7be17a" strokeWidth={2.2} dot={false} />
                    )}
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>
        )}

      {result?.mode === "single" && result.sampleGame
        ? section(
            "Single Game Result",
            <div className="space-y-4">
              <div className="rounded-2xl border border-white/10 bg-white/5 px-4 py-3 text-sm text-stone-200">
                Winner: <span className="font-semibold text-stone-50">P{result.sampleGame.winnerSeat}</span> ·{" "}
                <span className="text-amber-200">{result.sampleGame.winnerBot}</span> · Final Spot{" "}
                <span className="font-semibold text-stone-50">{currency(result.sampleGame.finalSpotPrice)}</span>
              </div>
              <div className="overflow-x-auto">
                <table className="min-w-full border-separate border-spacing-y-2 text-sm text-stone-200">
                  <thead>
                    <tr className="text-left text-[11px] uppercase tracking-[0.2em] text-stone-400">
                      <th className="px-3 py-2">Seat</th>
                      <th className="px-3 py-2">Bot</th>
                      <th className="px-3 py-2">Cash</th>
                      <th className="px-3 py-2">Gold</th>
                      <th className="px-3 py-2">NW</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.sampleGame.players.map((player) => (
                      <tr key={player.pid} className="rounded-2xl bg-white/5">
                        <td className="px-3 py-3">P{player.pid}</td>
                        <td className="px-3 py-3">{player.bot}</td>
                        <td className="px-3 py-3">{currency(player.cash)}</td>
                        <td className="px-3 py-3">{player.gold_hand}</td>
                        <td className="px-3 py-3">{currency(player.net_worth)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="rounded-2xl border border-white/10 bg-black/35 p-4 font-mono text-xs leading-6 text-stone-200">
                {result.sampleGame.logs.slice(-80).map((line, idx) => (
                  <div key={`${idx}-${line}`}>{line}</div>
                ))}
              </div>
            </div>
          )
        : null}
    </div>
  );
}
