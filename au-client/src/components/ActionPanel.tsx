import clsx from "clsx";
import { Coins, Gem, Hammer, Landmark, Pickaxe, PlusCircle, TrendingUp, Vault } from "lucide-react";
import type { CapitalSnapshot, EngineAction, GameType, GoldRushSnapshot } from "../lib/types";
import { groupBy, titleize } from "../lib/utils";

type ActionPanelProps = {
  gameType: GameType;
  snapshot: GoldRushSnapshot | CapitalSnapshot;
  humanPid: number | null;
  legalActions: EngineAction[];
  disabled?: boolean;
  onExecuteMain: (action: EngineAction) => void;
  onEndTurn: () => void;
  onBuyUpgrade: (upgrade: string) => void;
  onSellOre: (cardName: string) => void;
  onRepayDebt: (debtType: string, payWith: string, qty: number) => void;
  onEmergencyBorrow: (debtType: string, qty: number) => void;
  humanTurn: boolean;
};

const DOMAIN_META: Record<string, { label: string; icon: any }> = {
  PRODUCE: { label: "Produce", icon: Hammer },
  TRADE: { label: "Trade", icon: Landmark },
  EXCHANGE: { label: "Exchange", icon: TrendingUp },
  COMMERCE: { label: "Commerce", icon: Gem },
  FUTURES: { label: "Futures", icon: TrendingUp },
  BANK: { label: "Bank", icon: Vault },
  OTHER: { label: "Raise Capital", icon: Coins }
};

function actionButtonLabel(action: EngineAction) {
  if (action.kind === "FUTURES") return `Futures ${titleize(action.mode)} x${action.qty}`;
  if (action.kind === "BANK") return `Bank ${titleize(action.mode)} x${action.qty}`;
  return titleize(action.kind);
}

export function ActionPanel({
  gameType,
  snapshot,
  humanPid,
  legalActions,
  disabled,
  onExecuteMain,
  onEndTurn,
  onBuyUpgrade,
  onSellOre,
  onRepayDebt,
  onEmergencyBorrow,
  humanTurn
}: ActionPanelProps) {
  const grouped = groupBy(legalActions, (action) => {
    if (gameType === "gold_rush") {
      if (["MINE", "REFINE"].includes(action.kind)) return "PRODUCE";
      if (["EXCHANGE_BUY", "EXCHANGE_SELL", "COMMERCE"].includes(action.kind)) return "TRADE";
      return "OTHER";
    }
    if (["EXCHANGE_BUY", "EXCHANGE_SELL"].includes(action.kind)) return "EXCHANGE";
    if (action.kind === "COMMERCE") return "COMMERCE";
    if (action.kind === "FUTURES") return "FUTURES";
    if (action.kind === "BANK") return "BANK";
    return "OTHER";
  });

  const humanPlayer = snapshot.players.find((player) => player.pid === humanPid) || snapshot.players[0];

  return (
    <div className="rounded-[28px] border border-white/10 bg-black/35 p-5 shadow-board">
      <div className="mb-4 flex items-center justify-between">
        <div>
          <div className="font-display text-2xl uppercase tracking-[0.18em] text-amber-300">Action Console</div>
          <div className="text-sm text-stone-300">
            {humanTurn ? "Your turn. Choose a legal main action, then finish the turn." : "Awaiting bot flow or game setup."}
          </div>
        </div>
        <button
          type="button"
          onClick={onEndTurn}
          disabled={disabled || !humanTurn}
          className="rounded-full border border-amber-300/40 bg-amber-400/10 px-4 py-2 text-sm font-semibold text-amber-100 disabled:cursor-not-allowed disabled:opacity-40"
        >
          End Turn
        </button>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        {Object.entries(grouped).map(([domain, actions]) => {
          const meta = DOMAIN_META[domain] || DOMAIN_META.OTHER;
          return (
            <div key={domain} className="rounded-[22px] border border-white/10 bg-white/5 p-4">
              <div className="mb-3 flex items-center gap-2 font-display text-lg uppercase tracking-[0.16em] text-stone-100">
                <meta.icon className="h-5 w-5 text-amber-300" />
                {meta.label}
              </div>
              <div className="flex flex-wrap gap-2">
                {actions.map((action) => (
                  <button
                    key={`${action.kind}-${action.mode}-${action.qty}`}
                    type="button"
                    disabled={disabled || !humanTurn}
                    onClick={() => onExecuteMain(action)}
                    className={clsx(
                      "rounded-2xl border px-4 py-3 text-left text-sm font-semibold transition",
                      "border-white/10 bg-gradient-to-br from-stone-700/50 to-stone-900/70 text-stone-100",
                      "hover:border-amber-300/60 hover:text-amber-100 disabled:cursor-not-allowed disabled:opacity-40"
                    )}
                  >
                    {actionButtonLabel(action)}
                  </button>
                ))}
              </div>
            </div>
          );
        })}
      </div>

      <div className="mt-5 grid gap-4 xl:grid-cols-3">
        <div className="rounded-[22px] border border-white/10 bg-white/5 p-4">
          <div className="mb-3 flex items-center gap-2 font-display text-lg uppercase tracking-[0.16em] text-stone-100">
            <PlusCircle className="h-5 w-5 text-amber-300" />
            Upgrades
          </div>
          <div className="flex flex-wrap gap-2">
            {(gameType === "gold_rush" ? ["INDUSTRIALIST", "MERCHANT"] : ["MERCHANT", "FINANCIER"]).map((upgrade) => (
              <button
                key={upgrade}
                type="button"
                disabled={disabled || !humanTurn}
                onClick={() => onBuyUpgrade(upgrade)}
                className="rounded-full border border-amber-200/25 bg-amber-300/10 px-3 py-2 text-xs uppercase tracking-[0.18em] text-amber-100 disabled:opacity-40"
              >
                {titleize(upgrade)}
              </button>
            ))}
          </div>
        </div>

        {gameType === "gold_rush" ? (
          <div className="rounded-[22px] border border-white/10 bg-white/5 p-4">
            <div className="mb-3 flex items-center gap-2 font-display text-lg uppercase tracking-[0.16em] text-stone-100">
              <Pickaxe className="h-5 w-5 text-amber-300" />
              Sell Ore
            </div>
            <div className="flex flex-wrap gap-2">
              {"ore_cards" in humanPlayer &&
                [...new Set(humanPlayer.ore_cards)].map((ore) => (
                  <button
                    key={ore}
                    type="button"
                    disabled={disabled || !humanTurn}
                    onClick={() => onSellOre(ore)}
                    className="rounded-full border border-emerald-300/20 bg-emerald-400/10 px-3 py-2 text-xs uppercase tracking-[0.16em] text-emerald-100 disabled:opacity-40"
                  >
                    Sell {ore}
                  </button>
                ))}
            </div>
          </div>
        ) : (
          <div className="rounded-[22px] border border-white/10 bg-white/5 p-4">
            <div className="mb-3 flex items-center gap-2 font-display text-lg uppercase tracking-[0.16em] text-stone-100">
              <Vault className="h-5 w-5 text-amber-300" />
              Debt Actions
            </div>
            <div className="grid gap-2">
              <button
                type="button"
                disabled={disabled || !humanTurn}
                onClick={() => onRepayDebt("RED", "CASH", 1)}
                className="rounded-full border border-white/10 bg-white/8 px-3 py-2 text-left text-xs uppercase tracking-[0.16em] text-stone-100 disabled:opacity-40"
              >
                Repay Red with Cash
              </button>
              <button
                type="button"
                disabled={disabled || !humanTurn}
                onClick={() => onRepayDebt("RED", "GOLD", 1)}
                className="rounded-full border border-white/10 bg-white/8 px-3 py-2 text-left text-xs uppercase tracking-[0.16em] text-stone-100 disabled:opacity-40"
              >
                Repay Red with Gold
              </button>
              <button
                type="button"
                disabled={disabled || !humanTurn}
                onClick={() => onEmergencyBorrow("YELLOW", 1)}
                className="rounded-full border border-yellow-200/25 bg-yellow-300/10 px-3 py-2 text-left text-xs uppercase tracking-[0.16em] text-yellow-100 disabled:opacity-40"
              >
                Emergency Yellow
              </button>
              <button
                type="button"
                disabled={disabled || !humanTurn}
                onClick={() => onEmergencyBorrow("RED", 1)}
                className="rounded-full border border-red-200/25 bg-red-300/10 px-3 py-2 text-left text-xs uppercase tracking-[0.16em] text-red-100 disabled:opacity-40"
              >
                Emergency Red
              </button>
            </div>
          </div>
        )}

        <div className="rounded-[22px] border border-white/10 bg-white/5 p-4">
          <div className="mb-3 flex items-center gap-2 font-display text-lg uppercase tracking-[0.16em] text-stone-100">
            <Coins className="h-5 w-5 text-amber-300" />
            Holdings
          </div>
          <div className="grid grid-cols-2 gap-2 text-sm text-stone-200">
            <div className="rounded-xl bg-white/6 p-3">Cash: {humanPlayer.cash}</div>
            <div className="rounded-xl bg-white/6 p-3">Gold: {humanPlayer.gold_hand}</div>
            {"ore_count" in humanPlayer && <div className="rounded-xl bg-white/6 p-3">Ore: {humanPlayer.ore_count}</div>}
            {"yellow_debt_tokens" in humanPlayer && <div className="rounded-xl bg-white/6 p-3">Yellow: {humanPlayer.yellow_debt_tokens}</div>}
            {"red_debt_tokens" in humanPlayer && <div className="rounded-xl bg-white/6 p-3">Red: {humanPlayer.red_debt_tokens}</div>}
            {"futures_long" in humanPlayer && <div className="rounded-xl bg-white/6 p-3">Longs: {humanPlayer.futures_long}</div>}
            {"futures_short" in humanPlayer && <div className="rounded-xl bg-white/6 p-3">Shorts: {humanPlayer.futures_short}</div>}
          </div>
        </div>
      </div>
    </div>
  );
}
