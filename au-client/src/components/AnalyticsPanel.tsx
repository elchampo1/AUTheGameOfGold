import type { ReactNode } from "react";
import {
  Line,
  LineChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  Area,
  AreaChart
} from "recharts";
import type { GameType, TelemetrySnapshot } from "../lib/types";

type AnalyticsPanelProps = {
  telemetry: TelemetrySnapshot[];
  gameType: GameType;
};

export function AnalyticsPanel({ telemetry, gameType }: AnalyticsPanelProps) {
  const chartData = telemetry.map((row) => ({
    step: row.snapshot_index,
    round: row.round_number,
    spot: row.spot_price,
    futures: row.futures_price ?? null,
    exchange: row.exchange_pool_gold,
    external: row.external_pool_gold,
    playerGold: row.total_player_gold,
    playerCash: row.total_player_cash,
    playerOre: row.total_player_ore,
    commercePile: row.commerce_pile_size,
    longs: row.total_open_longs,
    shorts: row.total_open_shorts,
    debt: row.total_debt_tokens,
    p0: row.players[0]?.net_worth_estimate ?? 0,
    p1: row.players[1]?.net_worth_estimate ?? 0,
    p2: row.players[2]?.net_worth_estimate ?? 0,
    p3: row.players[3]?.net_worth_estimate ?? 0
  }));

  const panel = (title: string, children: ReactNode) => (
    <div className="rounded-[24px] border border-white/10 bg-black/35 p-4 shadow-board">
      <div className="mb-3 font-display text-xl uppercase tracking-[0.18em] text-amber-300">{title}</div>
      <div className="h-64">{children}</div>
    </div>
  );

  return (
    <div className="grid gap-5 xl:grid-cols-2">
      {panel(
        "Price Path",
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
      )}

      {panel(
        "Gold States",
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
      )}

      {panel(
        "Market Liquidity",
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={chartData}>
            <CartesianGrid stroke="rgba(255,255,255,0.08)" vertical={false} />
            <XAxis dataKey="round" stroke="#cfc6b5" />
            <YAxis stroke="#cfc6b5" />
            <Tooltip />
            <Line type="monotone" dataKey="playerCash" stroke="#75d3ff" strokeWidth={2.5} dot={false} />
            <Line type="monotone" dataKey="commercePile" stroke="#f7f0d2" strokeWidth={2} dot={false} />
            {gameType === "gold_rush" && <Line type="monotone" dataKey="playerOre" stroke="#7be17a" strokeWidth={2} dot={false} />}
          </LineChart>
        </ResponsiveContainer>
      )}

      {panel(
        "Player Net Worth",
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={chartData}>
            <CartesianGrid stroke="rgba(255,255,255,0.08)" vertical={false} />
            <XAxis dataKey="round" stroke="#cfc6b5" />
            <YAxis stroke="#cfc6b5" />
            <Tooltip />
            <Line type="monotone" dataKey="p0" stroke="#ffb55c" strokeWidth={2.6} dot={false} />
            <Line type="monotone" dataKey="p1" stroke="#75d3ff" strokeWidth={2.2} dot={false} />
            <Line type="monotone" dataKey="p2" stroke="#7ce18f" strokeWidth={2.2} dot={false} />
            <Line type="monotone" dataKey="p3" stroke="#d98aff" strokeWidth={2.2} dot={false} />
          </LineChart>
        </ResponsiveContainer>
      )}

      {gameType === "capital_markets" &&
        panel(
          "Futures and Debt",
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={chartData}>
              <CartesianGrid stroke="rgba(255,255,255,0.08)" vertical={false} />
              <XAxis dataKey="round" stroke="#cfc6b5" />
              <YAxis stroke="#cfc6b5" />
              <Tooltip />
              <Line type="monotone" dataKey="longs" stroke="#a966ff" strokeWidth={2.5} dot={false} />
              <Line type="monotone" dataKey="shorts" stroke="#ff6ba7" strokeWidth={2.5} dot={false} />
              <Line type="monotone" dataKey="debt" stroke="#ffd166" strokeWidth={2} dot={false} />
            </LineChart>
          </ResponsiveContainer>
        )}
    </div>
  );
}
