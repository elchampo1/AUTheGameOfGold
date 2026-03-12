export type GameType = "gold_rush" | "capital_markets";

export type EngineAction = {
  kind: string;
  qty: number;
  mode: string;
  category: string;
};

export type GoldRushPlayer = {
  pid: number;
  bot_name: string;
  cash: number;
  gold_hand: number;
  ore_count: number;
  ore_cards: string[];
  commerce_held: number;
  commerce_held_cards: string[];
  upgrades_industrialist: number;
  upgrades_merchant: number;
  illegal_blocked: number;
  net_worth: number;
  eliminated: boolean;
};

export type CapitalPlayer = {
  pid: number;
  bot_name: string;
  cash: number;
  gold_hand: number;
  debt_tokens: number;
  yellow_debt_tokens: number;
  red_debt_tokens: number;
  gold_collateral: number;
  cash_collateral: number;
  futures_long: number;
  futures_short: number;
  commerce_held: number;
  commerce_held_cards: string[];
  upgrades_merchant: number;
  upgrades_financier: number;
  illegal_blocked: number;
  eliminated: boolean;
  elimination_cause: string;
  net_worth: number;
};

export type SnapshotBase = {
  game_type: GameType;
  title: string;
  board_key: "goldRush" | "goldenTrade";
  round_index: number;
  round_total: number;
  num_players: number;
  phase: string;
  spot_price: number;
  spot_idx: number;
  track_levels: number[];
  current_event: string;
  top_commerce_text: string;
  commerce_pile: Array<{ name: string; text: string; type?: string }>;
  public_gold_pool: number;
  external_gold_pool: number;
  commerce_pile_size: number;
  telemetry_snapshots: number;
};

export type GoldRushSnapshot = SnapshotBase & {
  board_key: "goldRush";
  gold_supply_remaining: number;
  ore_deck_remaining: number;
  ore_discard_remaining: number;
  players: GoldRushPlayer[];
};

export type CapitalSnapshot = SnapshotBase & {
  board_key: "goldenTrade";
  futures_price: number;
  futures_idx: number;
  futures_cards_remaining: number;
  players: CapitalPlayer[];
};

export type GameState = {
  gameId: number;
  gameType: GameType;
  humanPid: number | null;
  humanPids: number[];
  volMode: string;
  roundInProgress: boolean;
  roundFirstPid: number;
  turnOffset: number;
  awaitingHuman: boolean;
  humanTurnInitialized: boolean;
  humanMainTaken: boolean;
  humanMainCategory: string;
  bonusCategory: string | null;
  bonusRemaining: number;
  bonusUsed: number;
  bonusAllowedCategories: string[];
  gameOver: boolean;
  finalResults: { winner: number; net_worths: number[] } | null;
  lastBotAction: string;
  error: string;
  snapshot: GoldRushSnapshot | CapitalSnapshot;
};

export type GameInfo = {
  game_type: GameType;
  title: string;
  constants: {
    num_players: number;
    round_total: number;
    track_levels: number[];
  };
  bot_ids: string[];
  default_bot: string;
  vol_modes: string[];
};

export type AssetManifest = {
  branding?: {
    logo?: string;
  };
  boards: Record<string, string>;
  backs: {
    ore: string;
    upgrade: string;
    commerce: Record<string, string>;
  };
  oreCards: Record<string, string>;
  upgradeCards: Record<string, string>;
  commerceCards: Record<string, string>;
  futuresCards?: {
    long: string;
    short: string;
  };
  tokens: Record<string, string>;
};

export type BoardConfig = {
  version: number;
  baseWidth: number;
  baseHeight: number;
  games: Record<string, Record<string, unknown>>;
};

export type TelemetrySnapshot = {
  snapshot_index: number;
  trigger: string;
  round_number: number;
  phase: string;
  active_player: number | null;
  spot_price: number;
  spot_index: number;
  futures_price?: number;
  futures_index?: number;
  market_die_result_this_round?: string | null;
  exchange_pool_gold: number;
  external_pool_gold: number;
  total_player_gold: number;
  total_player_cash: number;
  total_player_ore: number;
  ore_deck_size: number;
  ore_discard_size: number;
  commerce_pile_size: number;
  commerce_deck_remaining: number;
  futures_deck_remaining?: number | null;
  total_open_longs: number;
  total_open_shorts: number;
  total_debt_tokens: number;
  players: Array<{
    pid: number;
    cash: number;
    gold: number;
    ore_count: number;
    completed_commerce_count: number;
    upgrades_owned_total: number;
    debt_tokens: number;
    long_positions: number;
    short_positions: number;
    net_worth_estimate: number;
  }>;
};

export type TelemetryResponse = {
  count: number;
  history: TelemetrySnapshot[];
};

export type SimulationCreatePayload = {
  game_type: GameType;
  seed: number;
  n_games: number;
  bot_ids_by_seat: string[];
  vol_mode: string;
};

export type SimulationSummary = {
  gamesRun: number;
  avgWinnerNW: number;
  avgFinalNW: number;
  highestNWObserved: number;
  lowestNWObserved: number;
  pctGamesSpotHit500Plus: number;
  pctGamesSpotHit1000: number;
  avgFinalSpotPrice: number;
};

export type SimulationBotStat = {
  bot: string;
  appearances: number;
  wins: number;
  winRate: number;
  avgNW: number;
  avgFinish: number;
  avgCash: number;
  avgGold: number;
};

export type SimulationByRound = {
  round_number: number;
  avg_spot_price: number;
  avg_exchange_pool_gold: number;
  avg_external_pool_gold: number;
  avg_total_player_gold: number;
  avg_total_player_cash: number;
  avg_player_net_worth: number;
  avg_total_player_ore?: number;
  avg_futures_price?: number;
};

export type SimulationSampleGame = {
  winnerSeat: number;
  winnerBot: string;
  players: Array<{
    pid: number;
    bot: string;
    cash: number;
    gold_hand: number;
    net_worth: number;
    ore_count: number;
    debt_tokens: number;
    yellow_debt_tokens: number;
    red_debt_tokens: number;
    futures_long: number;
    futures_short: number;
  }>;
  logs: string[];
  telemetry: TelemetrySnapshot[];
  finalSpotPrice: number;
};

export type SimulationResult = {
  mode: "single" | "batch";
  gameType: GameType;
  seed: number;
  nGames: number;
  lineup: string[];
  summary: SimulationSummary;
  botStats: SimulationBotStat[];
  byRound: SimulationByRound[];
  sampleGame?: SimulationSampleGame;
};

export type SimulationJob = {
  jobId: number;
  gameType: GameType;
  seed: number;
  nGames: number;
  lineup: string[];
  volMode: string;
  status: "queued" | "running" | "completed" | "failed";
  progress: number;
  completedGames: number;
  totalGames: number;
  createdAt: number;
  startedAt: number | null;
  finishedAt: number | null;
  error: string;
  result: SimulationResult | null;
};
