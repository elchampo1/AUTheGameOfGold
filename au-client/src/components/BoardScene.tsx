import clsx from "clsx";
import { AnimatePresence, motion } from "framer-motion";
import { Crown, Gem, Landmark, Layers3, Vault } from "lucide-react";
import type { AssetManifest, CapitalSnapshot, GoldRushSnapshot, TelemetrySnapshot } from "../lib/types";
import { arrayRange, clamp, currency } from "../lib/utils";

type BoardSceneProps = {
  snapshot: GoldRushSnapshot | CapitalSnapshot;
  boardConfig: Record<string, any>;
  assets: AssetManifest;
  replaySnapshot?: TelemetrySnapshot | null;
  currentTurnPid?: number | null;
  primaryHumanPid?: number | null;
  humanPids?: number[];
};

function pos(point: [number, number], baseWidth: number, baseHeight: number) {
  return {
    left: `${(point[0] / baseWidth) * 100}%`,
    top: `${(point[1] / baseHeight) * 100}%`
  };
}

function pickSlots(slots: [number, number][], count: number) {
  return arrayRange(Math.min(count, slots.length)).map((i) => ({ index: i, point: slots[i] }));
}

function pointsInArea(area: [number, number, number, number], count: number) {
  const [x, y, width, height] = area;
  const cols = Math.max(1, Math.min(6, Math.ceil(Math.sqrt(Math.max(count, 1)))));
  const rows = Math.max(1, Math.ceil(count / cols));
  const marginX = 64;
  const marginY = 36;
  const usableWidth = Math.max(0, width - marginX * 2);
  const usableHeight = Math.max(0, height - marginY * 2);

  return arrayRange(count).map((index) => {
    const col = index % cols;
    const row = Math.floor(index / cols);
    const xRatio = cols <= 1 ? 0.5 : col / (cols - 1);
    const yRatio = rows <= 1 ? 0.5 : row / (rows - 1);
    return {
      index,
      point: [x + marginX + usableWidth * xRatio, y + marginY + usableHeight * yRatio] as [number, number]
    };
  });
}

function rotatePlayers(players: any[], topPid: number | null | undefined) {
  if (!players.length) return [];
  if (topPid === null || topPid === undefined || topPid < 0) return players;
  const index = players.findIndex((player) => Number(player.pid) === Number(topPid));
  if (index < 0) return players;
  return [...players.slice(index), ...players.slice(0, index)];
}

function PlayerBand({
  player,
  isActive,
  gameType,
  assets,
  isHuman
}: {
  player: any;
  isActive: boolean;
  gameType: string;
  assets: AssetManifest;
  isHuman: boolean;
}) {
  const orePreview = Array.isArray(player.ore_cards) ? player.ore_cards.slice(0, 3) : [];
  const moreOre = Math.max(0, (player.ore_count || 0) - orePreview.length);
  const upgradeCards =
    gameType === "gold_rush"
      ? [
          {
            key: "industrialist",
            label: "Industrialist",
            count: Number(player.upgrades_industrialist || 0),
            image: assets.upgradeCards.Industrialist,
          },
          {
            key: "merchant",
            label: "Merchant",
            count: Number(player.upgrades_merchant || 0),
            image: assets.upgradeCards.Merchant,
          },
        ]
      : [
          {
            key: "merchant",
            label: "Merchant",
            count: Number(player.upgrades_merchant || 0),
            image: assets.upgradeCards.Merchant,
          },
          {
            key: "financier",
            label: "Financier",
            count: Number(player.upgrades_financier || 0),
            image: assets.upgradeCards.Financier,
          },
        ];
  const visibleUpgrades = upgradeCards.filter((card) => card.count > 0 && card.image);
  const futuresCards =
    gameType === "capital_markets"
      ? [
          {
            key: "long",
            label: "Long",
            count: Number(player.futures_long || 0),
            image: assets.futuresCards?.long,
          },
          {
            key: "short",
            label: "Short",
            count: Number(player.futures_short || 0),
            image: assets.futuresCards?.short,
          },
        ].filter((card) => card.count > 0 && card.image)
      : [];

  return (
    <motion.div
      layout
      className={clsx(
        "h-full min-h-[210px] rounded-[22px] border p-4 backdrop-blur-md",
        isActive
          ? "border-amber-300/80 bg-black/58 shadow-glow"
          : "border-white/15 bg-black/46 shadow-board",
        isHuman ? "ring-1 ring-amber-300/30" : ""
      )}
    >
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0 flex-1">
          <div className="mb-2 flex items-center gap-2">
            <div className="font-display text-lg uppercase tracking-[0.25em] text-amber-300">P{player.pid}</div>
            {isHuman && (
              <span className="rounded-full border border-amber-300/35 bg-amber-300/10 px-2 py-1 text-[10px] uppercase tracking-[0.2em] text-amber-100">
                Human
              </span>
            )}
          </div>
          <div className="truncate text-xs uppercase tracking-[0.2em] text-stone-300/80">{player.bot_name}</div>
        </div>
        <div className="rounded-full bg-white/8 px-3 py-1 text-sm font-semibold text-white/90">
          NW {currency(player.net_worth)}
        </div>
      </div>

      <div className="mt-3 grid grid-cols-2 gap-2 text-sm text-stone-100">
        <div className="rounded-xl bg-white/8 p-2">
          <div className="text-[10px] uppercase tracking-[0.2em] text-stone-300">Cash</div>
          <div className="mt-1 text-lg font-semibold">{currency(player.cash)}</div>
        </div>
        <div className="rounded-xl bg-white/8 p-2">
          <div className="text-[10px] uppercase tracking-[0.2em] text-stone-300">Gold</div>
          <div className="mt-1 flex items-center gap-2 text-lg font-semibold">
            <img src={assets.tokens.goldBar} alt="" className="h-5 w-8 object-contain" />
            {player.gold_hand}
          </div>
        </div>
      </div>

      <div className="mt-3 flex flex-wrap gap-2 text-xs uppercase tracking-[0.16em] text-stone-200/90">
        {gameType === "gold_rush" ? (
          <>
            <span className="rounded-full bg-emerald-950/60 px-3 py-1">Ore {player.ore_count}</span>
          </>
        ) : (
          <>
            <span className="rounded-full bg-rose-950/60 px-3 py-1">Y {player.yellow_debt_tokens}</span>
            <span className="rounded-full bg-red-950/60 px-3 py-1">R {player.red_debt_tokens}</span>
          </>
        )}
      </div>

      {visibleUpgrades.length > 0 && (
        <div className="mt-3">
          <div className="mb-1 text-[10px] uppercase tracking-[0.2em] text-stone-300">Upgrades</div>
          <div className="flex min-h-[84px] gap-2 overflow-x-auto rounded-xl bg-white/5 p-2">
            {visibleUpgrades.map((card) => (
              <div key={`${player.pid}-${card.key}`} className="relative h-[68px] w-[48px] shrink-0 overflow-hidden rounded-lg border border-white/15 bg-black/25 shadow-token">
                <img src={card.image} alt={card.label} className="h-full w-full object-cover" />
                <div className="absolute inset-x-1 bottom-1 rounded-full bg-black/70 px-1 py-0.5 text-center text-[9px] font-semibold uppercase tracking-[0.14em] text-white">
                  x{card.count}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {futuresCards.length > 0 && (
        <div className="mt-3">
          <div className="mb-1 text-[10px] uppercase tracking-[0.2em] text-stone-300">Futures</div>
          <div className="flex min-h-[84px] gap-2 overflow-x-auto rounded-xl bg-white/5 p-2">
            {futuresCards.map((card) => (
              <div key={`${player.pid}-${card.key}`} className="relative h-[68px] w-[48px] shrink-0 overflow-hidden rounded-lg border border-white/15 bg-black/25 shadow-token">
                <img src={card.image} alt={card.label} className="h-full w-full object-cover" />
                <div className="absolute inset-x-1 bottom-1 rounded-full bg-black/70 px-1 py-0.5 text-center text-[9px] font-semibold uppercase tracking-[0.14em] text-white">
                  x{card.count}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {gameType === "gold_rush" && (
        <div className="mt-3">
          <div className="mb-1 text-[10px] uppercase tracking-[0.2em] text-stone-300">Ore Hand</div>
          <div className="flex min-h-[58px] items-center gap-2 overflow-hidden rounded-xl bg-white/5 p-2">
            {orePreview.map((card: string, idx: number) => (
              <img
                key={`${player.pid}-ore-${idx}-${card}`}
                src={assets.oreCards[card] || assets.backs.ore}
                alt={card}
                className="h-14 w-10 rounded-lg border border-white/10 object-cover shadow-token"
              />
            ))}
            {moreOre > 0 && (
              <div className="rounded-full border border-white/10 bg-black/30 px-3 py-2 text-xs uppercase tracking-[0.18em] text-stone-200">
                +{moreOre}
              </div>
            )}
          </div>
        </div>
      )}
    </motion.div>
  );
}

function CardDisplay({
  title,
  text,
  image,
  phase
}: {
  title: string;
  text: string;
  image?: string;
  phase: string;
}) {
  const phaseClass =
    phase === "BEAR"
      ? "from-red-950/90 to-red-900/70"
      : phase === "LATE"
        ? "from-emerald-950/90 to-emerald-900/70"
        : "from-amber-950/90 to-yellow-800/60";

  if (image) {
    return (
      <div className="overflow-hidden rounded-[18px] border border-white/20 bg-black/20 shadow-board">
        <img src={image} alt={title} className="h-full w-full object-cover" />
      </div>
    );
  }

  return (
    <div className={clsx("h-full w-full rounded-[18px] border border-white/20 bg-gradient-to-br p-4 shadow-board", phaseClass)}>
      <div className="font-display text-lg uppercase tracking-[0.14em] text-white">{title}</div>
      <div className="mt-3 text-sm leading-relaxed text-stone-100/90">{text}</div>
    </div>
  );
}

export function BoardScene({
  snapshot,
  boardConfig,
  assets,
  replaySnapshot,
  currentTurnPid,
  primaryHumanPid,
  humanPids = []
}: BoardSceneProps) {
  const baseWidth = Number(boardConfig.baseWidth || 2000);
  const baseHeight = Number(boardConfig.baseHeight || 2000);
  const board = boardConfig.games?.[snapshot.board_key] || {};
  const liveOrReplay = replaySnapshot || null;
  const exchangePoolGold = liveOrReplay ? liveOrReplay.exchange_pool_gold : snapshot.public_gold_pool;
  const externalPoolGold = liveOrReplay ? liveOrReplay.external_pool_gold : snapshot.external_gold_pool;
  const totalPlayerGold = liveOrReplay
    ? liveOrReplay.total_player_gold
    : snapshot.players.reduce((sum: number, p: any) => sum + Number(p.gold_hand || 0), 0);
  const phase = liveOrReplay ? liveOrReplay.phase : snapshot.phase;
  const spotIdx = liveOrReplay ? liveOrReplay.spot_index : snapshot.spot_idx;
  const futuresIdx =
    "futures_idx" in snapshot ? (liveOrReplay?.futures_index ?? snapshot.futures_idx) : undefined;
  const boardImage = assets.boards[snapshot.board_key];

  const regime = (() => {
    const price = liveOrReplay ? liveOrReplay.spot_price : snapshot.spot_price;
    if (price >= 1000) return "Mania";
    if (price >= 700) return "Euphoria";
    if (price >= 500) return "Greed";
    if (price >= 250) return "Boom";
    if (price >= 100) return "Stable";
    return "Bust";
  })();

  const commercePileCount = snapshot.commerce_pile.length;
  const topCommerce = snapshot.commerce_pile[0] || null;
  const sideOrder = rotatePlayers(snapshot.players, primaryHumanPid);
  const metricCards = [
    { label: "Round", value: `${snapshot.round_index + 1}/${snapshot.round_total}`, icon: Crown },
    { label: "Phase", value: phase, icon: Landmark },
    { label: "Regime", value: regime, icon: Vault },
    { label: "Spot", value: currency(liveOrReplay ? liveOrReplay.spot_price : snapshot.spot_price), icon: Gem },
    { label: "Exchange Pool", value: String(exchangePoolGold), icon: Layers3 }
  ];

  if ("ore_deck_remaining" in snapshot) {
    metricCards.push({ label: "Ore Deck", value: String(snapshot.ore_deck_remaining), icon: Layers3 });
  }
  if ("futures_cards_remaining" in snapshot) {
    metricCards.push({ label: "Futures Deck", value: String(snapshot.futures_cards_remaining), icon: Layers3 });
  }

  return (
    <div className="relative overflow-hidden rounded-[34px] border border-amber-300/20 bg-black/45 p-4 shadow-board">
      <div className="mb-4 flex flex-wrap gap-3">
        {metricCards.map((metric) => (
          <div key={metric.label} className="min-w-[140px] rounded-2xl border border-white/10 bg-white/6 px-4 py-3">
            <div className="mb-2 flex items-center gap-2 text-[11px] uppercase tracking-[0.25em] text-stone-300">
              <metric.icon className="h-4 w-4 text-amber-300" />
              {metric.label}
            </div>
            <div className="font-display text-2xl text-white">{metric.value}</div>
          </div>
        ))}
      </div>

      <div className="overflow-x-auto">
        <div className="mx-auto min-w-[1100px] max-w-[1440px]">
          <div className="relative aspect-square w-full rounded-[28px] border border-amber-200/10 bg-black/20 shadow-board">
            <img src={boardImage} alt={snapshot.title} className="absolute inset-0 h-full w-full rounded-[28px] object-cover" />
            <div className="absolute inset-0 rounded-[28px] bg-gradient-to-b from-black/12 via-transparent to-black/18" />

            <div
              className="absolute z-10 h-[16%] w-[11%] -translate-x-1/2 -translate-y-1/2"
              style={pos(board.commercePile || [1360, 420], baseWidth, baseHeight)}
            >
              {topCommerce ? (
                <>
                  {commercePileCount > 1 && (
                    <>
                      <div className="absolute inset-0 translate-x-[4px] translate-y-[4px] rounded-[18px] border border-white/10 bg-black/25 shadow-board" />
                      <div className="absolute inset-0 translate-x-[8px] translate-y-[8px] rounded-[18px] border border-white/10 bg-black/20 shadow-board" />
                    </>
                  )}
                  <motion.div
                    key={`${topCommerce.name}-${snapshot.round_index}-${commercePileCount}`}
                    className="absolute inset-0"
                    initial={{ rotate: -5, opacity: 0.7, y: 8 }}
                    animate={{ rotate: -2, opacity: 1, y: 0 }}
                    transition={{ duration: 0.28 }}
                  >
                    <CardDisplay
                      title={topCommerce.name}
                      text={topCommerce.text}
                      image={assets.commerceCards[topCommerce.name]}
                      phase={phase}
                    />
                  </motion.div>
                  {commercePileCount > 1 && (
                    <div className="absolute -right-2 -top-2 rounded-full border border-white/15 bg-black/60 px-2 py-1 text-[10px] uppercase tracking-[0.18em] text-stone-100">
                      +{commercePileCount - 1}
                    </div>
                  )}
                </>
              ) : (
                <CardDisplay title="Commerce" text="Pile empty" phase={phase} />
              )}
            </div>

            <div className="absolute z-[9] h-[16%] w-[11%] -translate-x-1/2 -translate-y-1/2" style={pos(board.commerceDeck || [1360, 260], baseWidth, baseHeight)}>
              <CardDisplay title="Deck" text="Commerce / Event" image={assets.backs.commerce[String(phase).toLowerCase()] || assets.backs.commerce.early} phase={phase} />
            </div>

            {"oreDeck" in board && (
              <div className="absolute z-10 h-[16%] w-[11%] -translate-x-1/2 -translate-y-1/2" style={pos(board.oreDeck || [640, 260], baseWidth, baseHeight)}>
                <CardDisplay title="Ore Deck" text={`${"ore_deck_remaining" in snapshot ? snapshot.ore_deck_remaining : 0} cards`} image={assets.backs.ore} phase={phase} />
              </div>
            )}

            {"futuresDeck" in board && (
              <div className="absolute z-10 h-[16%] w-[11%] -translate-x-1/2 -translate-y-1/2" style={pos(board.futuresDeck || [720, 260], baseWidth, baseHeight)}>
                <CardDisplay
                  title="Futures"
                  text={`${"futures_cards_remaining" in snapshot ? snapshot.futures_cards_remaining : 0} cards`}
                  image={assets.futuresCards?.long}
                  phase={phase}
                />
              </div>
            )}

            <div className="absolute inset-0 z-10">
              {(board.exchangePoolArea
                ? pointsInArea(board.exchangePoolArea as [number, number, number, number], exchangePoolGold)
                : pickSlots(board.exchangePoolSlots || [], exchangePoolGold)
              ).map(({ index, point }) => (
                <motion.img
                  layout
                  key={`exchange-${index}`}
                  src={assets.tokens.goldBar}
                  alt=""
                  className="absolute h-[2.4%] w-[3.84%] object-contain -translate-x-1/2 -translate-y-1/2 drop-shadow-[0_8px_10px_rgba(0,0,0,0.4)]"
                  style={pos(point, baseWidth, baseHeight)}
                  initial={{ opacity: 0, scale: 0.7 }}
                  animate={{ opacity: 1, scale: 1 }}
                  exit={{ opacity: 0 }}
                  transition={{ duration: 0.4 }}
                />
              ))}

            </div>

            <motion.img
              src={assets.tokens.spotMarker}
              alt="Spot"
              className={clsx(
                "absolute z-20 h-[4.1%] w-[4.1%] -translate-x-1/2 -translate-y-1/2",
                regime === "Greed" || regime === "Euphoria" || regime === "Mania" ? "drop-shadow-[0_0_30px_rgba(255,219,124,0.7)]" : ""
              )}
              animate={pos((board.priceTrack || [])[clamp(spotIdx, 0, (board.priceTrack || []).length - 1)] || [190, 1050], baseWidth, baseHeight)}
              transition={{ type: "spring", stiffness: 180, damping: 20 }}
            />

            {typeof futuresIdx === "number" && board.futuresTrack && (
              <motion.img
                src={assets.tokens.futuresMarker}
                alt="Futures"
                className="absolute z-20 h-[4.1%] w-[4.1%] -translate-x-1/2 -translate-y-1/2 drop-shadow-[0_0_24px_rgba(175,96,255,0.45)]"
                animate={pos((board.futuresTrack || [])[clamp(futuresIdx, 0, (board.futuresTrack || []).length - 1)] || [190, 1165], baseWidth, baseHeight)}
                transition={{ type: "spring", stiffness: 180, damping: 20 }}
              />
            )}

            <div className="absolute bottom-[3%] left-1/2 z-20 flex -translate-x-1/2 items-center gap-6 rounded-full border border-amber-200/20 bg-black/45 px-6 py-3 backdrop-blur-lg">
              <div className="text-center">
                <div className="text-[10px] uppercase tracking-[0.28em] text-stone-400">Players</div>
                <div className="font-display text-2xl text-white">{totalPlayerGold}</div>
              </div>
              <div className="h-10 w-px bg-white/10" />
              <div className="text-center">
                <div className="text-[10px] uppercase tracking-[0.28em] text-stone-400">Event</div>
                <div className="max-w-[440px] text-sm text-stone-200">{snapshot.top_commerce_text}</div>
              </div>
            </div>
          </div>

          <div className="mt-4 grid grid-cols-4 gap-4">
            {sideOrder.map((player) => (
              <PlayerBand
                key={`player-row-${player.pid}`}
                player={player}
                gameType={snapshot.game_type}
                isActive={Number(currentTurnPid) === Number(player.pid)}
                assets={assets}
                isHuman={humanPids.includes(Number(player.pid))}
              />
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
