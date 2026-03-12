import type { ReactNode } from "react";
import type { GameInfo, GameType } from "../lib/types";

type RulesPanelProps = {
  gameType: GameType;
  gameInfo: GameInfo | null;
};

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="rounded-[24px] border border-white/10 bg-black/30 p-5 shadow-board">
      <h3 className="font-display text-2xl uppercase tracking-[0.16em] text-amber-300">{title}</h3>
      <div className="mt-3 space-y-3 text-sm leading-7 text-stone-200">{children}</div>
    </section>
  );
}

function BulletList({ items }: { items: string[] }) {
  return (
    <ul className="space-y-2">
      {items.map((item) => (
        <li key={item} className="flex gap-3">
          <span className="mt-2 h-1.5 w-1.5 rounded-full bg-amber-300/90" />
          <span dangerouslySetInnerHTML={{ __html: item }} />
        </li>
      ))}
    </ul>
  );
}

function GoldRushRules({ gameInfo }: { gameInfo: GameInfo | null }) {
  const levels = gameInfo?.constants.track_levels.join(", ") || "50, 100, 150, 200, 250, 300, 350, 400, 450, 500, 600, 700, 800, 1000";
  const rounds = gameInfo?.constants.round_total ?? 24;
  return (
    <div className="space-y-5">
      <Section title="Quick Reference">
        <BulletList
          items={[
            `Goal: finish with the highest <strong>Net Worth</strong> after <strong>${rounds}</strong> rounds.`,
            "Main actions: <strong>Mine</strong>, <strong>Smelt</strong>, <strong>Exchange</strong>, <strong>Commerce</strong>, <strong>Raise Capital</strong>.",
            "Spot price moves from <strong>Exchange trades</strong>, <strong>end-of-round market auto-commerce</strong>, and the <strong>market die</strong>.",
            "Gold exists in three states: <strong>player-held gold</strong>, the <strong>Exchange Pool</strong>, and the <strong>External Pool</strong>.",
            "After the <strong>first Bear Market commerce card is drawn</strong>, the full ore discard pile is reshuffled back into the ore deck once."
          ]}
        />
      </Section>

      <Section title="Overview">
        <p>
          AU: Gold Rush is the production-focused side of the game. Players create value by mining ore, smelting it into gold,
          trading through the Exchange, and exploiting visible commerce demand and supply while market liquidity tightens and loosens.
        </p>
      </Section>

      <Section title="Objective">
        <p>Highest Net Worth wins.</p>
        <pre className="overflow-x-auto rounded-2xl border border-white/10 bg-black/35 p-4 text-sm text-stone-100">{`Net Worth =
cash
+ (gold in hand × current gold price)`}</pre>
        <p>Held commerce cards currently do not add any endgame bonus.</p>
      </Section>

      <Section title="Game Setup">
        <BulletList
          items={[
            "Players: <strong>4</strong>",
            "Starting cash: <strong>$300</strong>",
            "Starting gold in hand: <strong>0</strong>",
            "Total physical gold: <strong>32</strong>",
            "Exchange Pool at start: <strong>16 gold</strong>",
            "External Pool at start: <strong>16 gold</strong>",
            "Ore deck: <strong>32 cards</strong> made of 3 Diamonds, 5 Nuggets, 8 High Purity Ore, 8 Normal Purity Ore, 8 Low Purity Ore",
            `Price track: <strong>${levels}</strong>, starting at <strong>$100</strong>`
          ]}
        />
      </Section>

      <Section title="Turn Structure">
        <BulletList
          items={[
            "Early Bull reveals <strong>1</strong> commerce-event per round.",
            "Late Bull reveals <strong>2</strong> commerce-events per round.",
            "Bear Market reveals <strong>1</strong> commerce-event per round.",
            "Revealed commerce cards are added to the <strong>top of the commerce pile</strong>.",
            "First player rotates clockwise each round.",
            "The market die currently applies in <strong>Early, Late, and Bear</strong>."
          ]}
        />
      </Section>

      <Section title="Main Actions">
        <h4 className="font-display text-lg uppercase tracking-[0.14em] text-amber-200">Mine</h4>
        <BulletList
          items={[
            "Draw <strong>1 ore card</strong> per Mine action.",
            "If the ore deck is empty before Bear, you cannot mine.",
            "After the first Bear commerce card is drawn, the full ore discard is shuffled back into the ore deck once."
          ]}
        />

        <h4 className="pt-2 font-display text-lg uppercase tracking-[0.14em] text-amber-200">Smelt</h4>
        <BulletList
          items={[
            "Smelt converts up to <strong>1 ore</strong> into gold per action.",
            "Smelt costs are: Nugget 0, High 50, Normal 100, Low 150.",
            "Smelted gold comes from the <strong>External Pool</strong> into the player’s hand."
          ]}
        />

        <h4 className="pt-2 font-display text-lg uppercase tracking-[0.14em] text-amber-200">Exchange</h4>
        <BulletList
          items={[
            "Buy <strong>1 gold</strong> from the Exchange Pool at spot, then spot moves <strong>+1</strong>.",
            "Sell <strong>1 gold</strong> into the Exchange Pool for spot, then spot moves <strong>-1</strong>.",
            "Exchange buy is illegal if the Exchange Pool has no gold."
          ]}
        />

        <h4 className="pt-2 font-display text-lg uppercase tracking-[0.14em] text-amber-200">Commerce</h4>
        <BulletList
          items={[
            "You fulfill the <strong>top</strong> commerce contract only.",
            "If you pay gold, that gold moves from your hand to the <strong>External Pool</strong>.",
            "If you receive gold, that gold moves from the <strong>External Pool</strong> into your hand.",
            "Diamonds can substitute for <strong>1 gold</strong> when a commerce contract requires gold.",
            "Diamonds cannot be bought or sold on the Exchange and are not a substitute for cash."
          ]}
        />

        <h4 className="pt-2 font-display text-lg uppercase tracking-[0.14em] text-amber-200">Raise Capital</h4>
        <BulletList items={["Collect <strong>$100</strong>. This is always legal and serves as the fallback action."]} />
      </Section>

      <Section title="Price Movement">
        <BulletList
          items={[
            "Exchange buy moves spot <strong>+1</strong>.",
            "Exchange sell moves spot <strong>-1</strong>.",
            "At end of round, unfulfilled commerce may auto-resolve through the market pools.",
            "If market auto-commerce removes gold from the Exchange Pool, spot moves <strong>up by the number of gold bars removed</strong>.",
            "If market auto-commerce adds gold to the Exchange Pool, spot moves <strong>down by the number of gold bars added</strong>.",
            "The market die can also move spot."
          ]}
        />
      </Section>

      <Section title="Gold States">
        <BulletList
          items={[
            "<strong>Player-held gold</strong>: gold currently owned by players.",
            "<strong>Exchange Pool</strong>: market liquidity available for Exchange buying and selling.",
            "<strong>External Pool</strong>: the world reserve used for smelting and commerce gold payouts."
          ]}
        />
      </Section>

      <Section title="Ore Types">
        <BulletList
          items={[
            "<strong>Nugget</strong>: smeltable, cost 0",
            "<strong>High Purity Ore</strong>: smeltable, cost 50",
            "<strong>Normal Purity Ore</strong>: smeltable, cost 100",
            "<strong>Low Purity Ore</strong>: smeltable, cost 150",
            "<strong>Diamond</strong>: not smeltable, can satisfy diamond commerce, can substitute for 1 gold in gold-input commerce, and can be sold for <strong>$50</strong>"
          ]}
        />
      </Section>

      <Section title="Phases">
        <BulletList
          items={[
            "Early Bull: lighter commerce flow and early production build-up.",
            "Late Bull: heavier commerce flow with <strong>2 cards per round</strong> and stronger liquidity tension.",
            "Bear Market: supply returns through cash-to-gold contracts and the ore discard reshuffle happens immediately after the first Bear commerce draw."
          ]}
        />
      </Section>

      <Section title="Upgrades">
        <BulletList
          items={[
            "Industrialist costs <strong>$500</strong> and grants bonus <strong>Produce</strong> follow-up actions.",
            "Merchant costs <strong>$500</strong> and grants bonus <strong>Trade</strong> follow-up actions.",
            "There are <strong>8</strong> copies of each upgrade type in supply.",
            "You may buy at most one of each upgrade type per turn."
          ]}
        />
      </Section>

      <Section title="End of Game">
        <p>
          The game ends after round <strong>{rounds}</strong>. The player with the highest Net Worth wins. Ties are broken by
          the simulator.
        </p>
      </Section>
    </div>
  );
}

function CapitalMarketsRules({ gameInfo }: { gameInfo: GameInfo | null }) {
  const levels = gameInfo?.constants.track_levels.join(", ") || "50, 100, 150, 200, 250, 300, 350, 400, 450, 500, 600, 700, 800, 1000";
  const rounds = gameInfo?.constants.round_total ?? 24;
  return (
    <div className="space-y-5">
      <Section title="Quick Reference">
        <BulletList
          items={[
            `Goal: finish with the highest <strong>Net Worth</strong> after <strong>${rounds}</strong> rounds.`,
            "Main actions: <strong>Exchange</strong>, <strong>Commerce</strong>, <strong>Futures</strong>, <strong>Bank</strong>, <strong>Raise Capital</strong>.",
            "Spot and futures have <strong>separate markers</strong> on the same price track.",
            "Spot moves from <strong>Exchange</strong>, <strong>market auto-commerce</strong>, and the <strong>market die</strong>.",
            "Futures settle automatically at the start of <strong>Late Bull</strong>, the start of <strong>Bear</strong>, and once more after the final commerce draw before endgame scoring."
          ]}
        />
      </Section>

      <Section title="Overview">
        <p>
          AU: The Golden Trade is the finance-focused side of the game. Players compete through exchange liquidity, commerce
          timing, futures positioning, and bank leverage. There is no mine or smelt domain on this side.
        </p>
      </Section>

      <Section title="Objective">
        <p>Highest Net Worth wins. Futures settle first, then final scoring is calculated.</p>
        <pre className="overflow-x-auto rounded-2xl border border-white/10 bg-black/35 p-4 text-sm text-stone-100">{`Net Worth =
cash
+ (spot price × gold in hand)
- (100 × red debt tokens)
+ ((spot price - 500) × yellow debt tokens)`}</pre>
      </Section>

      <Section title="Game Setup">
        <BulletList
          items={[
            "Players: <strong>4</strong>",
            "Starting cash: <strong>$800</strong>",
            "Starting gold in hand: <strong>0</strong>",
            "Total physical gold: <strong>32</strong>",
            "Exchange Pool at start: <strong>28 gold</strong>",
            "External Pool at start: <strong>4 gold</strong>",
            "Futures cards total: <strong>16</strong>",
            `Price track: <strong>${levels}</strong>, with both spot and futures starting at <strong>$100</strong>`
          ]}
        />
      </Section>

      <Section title="Turn Structure">
        <BulletList
          items={[
            "Early Bull reveals <strong>1</strong> commerce-event per round.",
            "Late Bull reveals <strong>2</strong> commerce-events per round.",
            "Bear Market reveals <strong>1</strong> commerce-event per round.",
            "First player rotates clockwise each round.",
            "Market die is active in <strong>Early, Late, and Bear</strong>.",
            "At the first card of Late Bull and Bear, futures settlement resolves automatically."
          ]}
        />
      </Section>

      <Section title="Main Actions">
        <h4 className="font-display text-lg uppercase tracking-[0.14em] text-amber-200">Exchange</h4>
        <BulletList
          items={[
            "Buy <strong>1 gold</strong> from the Exchange Pool at spot, then spot moves <strong>+1</strong>.",
            "Sell <strong>1 gold</strong> into the Exchange Pool for spot, then spot moves <strong>-1</strong>.",
            "Exchange buy is illegal if the Exchange Pool has no gold."
          ]}
        />

        <h4 className="pt-2 font-display text-lg uppercase tracking-[0.14em] text-amber-200">Commerce</h4>
        <BulletList
          items={[
            "You fulfill the <strong>top</strong> commerce contract only.",
            "If you pay gold, that gold moves from your hand to the <strong>External Pool</strong>.",
            "If you receive gold, that gold moves from the <strong>External Pool</strong> into your hand.",
            "Player-fulfilled commerce does not directly move spot."
          ]}
        />

        <h4 className="pt-2 font-display text-lg uppercase tracking-[0.14em] text-amber-200">Futures</h4>
        <BulletList
          items={[
            "Per Futures action you may open or close <strong>1</strong> contract.",
            "Open Long: pay the current <strong>futures price</strong>, gain 1 long, then futures price moves <strong>+1</strong>.",
            "Open Short: receive the current <strong>futures price</strong>, gain 1 short, then futures price moves <strong>-1</strong>.",
            "Close Long: receive the current futures price, reduce longs, then futures price moves <strong>-1</strong>.",
            "Close Short: pay the current futures price, reduce shorts, then futures price moves <strong>+1</strong>.",
            "Futures do not directly move spot."
          ]}
        />

        <h4 className="pt-2 font-display text-lg uppercase tracking-[0.14em] text-amber-200">Bank</h4>
        <BulletList
          items={[
            "Main bank actions are limited to <strong>1 token per action</strong>.",
            "Yellow debt: deposit <strong>1 gold</strong>, receive <strong>$400</strong>.",
            "Red debt: deposit <strong>$400</strong>, receive <strong>1 gold</strong> from the External Pool.",
            "Red borrow is illegal if the External Pool has no gold."
          ]}
        />
        <BulletList
          items={[
            "Repay Red debt with <strong>$400</strong> or <strong>1 gold</strong> to recover the posted cash collateral.",
            "Repay Yellow debt with <strong>$400</strong> or <strong>1 gold</strong> to recover the posted gold collateral, if gold can be returned.",
            "Emergency Yellow: deposit gold, take <strong>$300</strong> and a yellow debt token.",
            "Emergency Red: deposit <strong>$500</strong>, receive <strong>1 gold</strong> and a red debt token if External Pool gold is available."
          ]}
        />

        <h4 className="pt-2 font-display text-lg uppercase tracking-[0.14em] text-amber-200">Raise Capital</h4>
        <BulletList items={["Collect <strong>$100</strong>. This is always legal and serves as the fallback action."]} />
      </Section>

      <Section title="Price Movement">
        <BulletList
          items={[
            "Exchange buy moves spot <strong>+1</strong>.",
            "Exchange sell moves spot <strong>-1</strong>.",
            "At end of round, unfulfilled commerce may auto-resolve through the market pools.",
            "If market auto-commerce removes gold from the Exchange Pool, spot moves <strong>up by the number of gold bars removed</strong>.",
            "If market auto-commerce adds gold to the Exchange Pool, spot moves <strong>down by the number of gold bars added</strong>.",
            "The market die also affects spot."
          ]}
        />
      </Section>

      <Section title="Gold States">
        <BulletList
          items={[
            "<strong>Player-held gold</strong>: gold owned by players.",
            "<strong>Exchange Pool</strong>: visible market liquidity used by Exchange buying and selling.",
            "<strong>External Pool</strong>: reserve gold used by commerce payouts and red-bank borrowing."
          ]}
        />
      </Section>

      <Section title="Phases">
        <BulletList
          items={[
            "Early Bull: lighter commerce flow and early positioning.",
            "Late Bull: two commerce draws per round and the first automatic futures settlement.",
            "Bear Market: tighter conditions, another automatic settlement at phase start, plus interest due."
          ]}
        />
      </Section>

      <Section title="Settlement and Interest">
        <BulletList
          items={[
            "At the start of <strong>Late Bull</strong>, all open futures settle.",
            "At the start of <strong>Bear</strong>, all open futures settle again, then <strong>Interest Due</strong> resolves.",
            "After the final commerce draw of the game, futures settle one last time before final Net Worth is tallied.",
            "Interest Due currently costs <strong>$50 per red or yellow debt token</strong>."
          ]}
        />
      </Section>

      <Section title="Upgrades">
        <BulletList
          items={[
            "Merchant costs <strong>$500</strong> and grants bonus <strong>Trade</strong> follow-up actions.",
            "Financier costs <strong>$500</strong> and grants bonus <strong>Finance</strong> follow-up actions.",
            "There are <strong>8</strong> copies of each upgrade type in supply.",
            "You may buy at most one of each upgrade type per turn."
          ]}
        />
      </Section>

      <Section title="End of Game">
        <p>
          The game ends after round <strong>{rounds}</strong>. All futures settle after the final commerce draw, then Net Worth
          is scored. Highest Net Worth wins.
        </p>
      </Section>
    </div>
  );
}

export function RulesPanel({ gameType, gameInfo }: RulesPanelProps) {
  return gameType === "gold_rush" ? <GoldRushRules gameInfo={gameInfo} /> : <CapitalMarketsRules gameInfo={gameInfo} />;
}
