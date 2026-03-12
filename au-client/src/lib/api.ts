import type {
  AssetManifest,
  BoardConfig,
  EngineAction,
  GameInfo,
  GameState,
  GameType,
  SimulationCreatePayload,
  SimulationJob,
  TelemetryResponse
} from "./types";

const RAW_API_BASE = (import.meta.env.VITE_API_BASE as string | undefined)?.trim() || "";
const API_BASE = RAW_API_BASE.endsWith("/") ? RAW_API_BASE.slice(0, -1) : RAW_API_BASE;

type CreateGamePayload = {
  game_type: GameType;
  seed: number;
  human_seat: number | null;
  human_player_count: number;
  human_seats?: number[];
  bot_ids_by_seat: string[];
  vol_mode: string;
};

type FetchOptions = RequestInit & {
  json?: unknown;
};

async function request<T>(path: string, options: FetchOptions = {}): Promise<T> {
  const headers = new Headers(options.headers || {});
  if (options.json !== undefined) {
    headers.set("Content-Type", "application/json");
  }
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers,
      body: options.json !== undefined ? JSON.stringify(options.json) : options.body
    });
  } catch (error) {
    const detail = error instanceof Error ? error.message : String(error);
    throw new Error(
      `Unable to reach the AU engine API at ${API_BASE || "this origin"}. ${detail}`
    );
  }
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `${res.status} ${res.statusText}`);
  }
  return (await res.json()) as T;
}

export async function fetchGameInfo(gameType: GameType): Promise<GameInfo> {
  return request<GameInfo>(`/api/game-info/${gameType}`);
}

export async function fetchAssetManifest(): Promise<AssetManifest> {
  return request<AssetManifest>("/api/assets/manifest");
}

export async function fetchBoardConfig(): Promise<BoardConfig> {
  return request<BoardConfig>("/api/config/board");
}

export async function createGame(payload: CreateGamePayload): Promise<{ gameId: number; state: GameState; gameInfo: GameInfo }> {
  return request("/api/games", { method: "POST", json: payload });
}

export async function getState(gameId: number): Promise<GameState> {
  return request(`/api/games/${gameId}/state`);
}

export async function getLogs(gameId: number, start: number): Promise<{ lines: string[]; next_index: number }> {
  return request(`/api/games/${gameId}/logs?start=${start}`);
}

export async function getTelemetry(gameId: number): Promise<TelemetryResponse> {
  return request(`/api/games/${gameId}/telemetry`);
}

export async function getLegalActions(gameId: number): Promise<{ actions: EngineAction[] }> {
  return request(`/api/games/${gameId}/legal-actions`);
}

export async function stepGame(gameId: number): Promise<GameState> {
  return request(`/api/games/${gameId}/step`, { method: "POST" });
}

export async function autoplayGame(gameId: number, maxSteps = 5000): Promise<GameState> {
  return request(`/api/games/${gameId}/autoplay`, { method: "POST", json: { max_steps: maxSteps } });
}

export async function executeHumanMain(gameId: number, action: EngineAction): Promise<GameState> {
  return request(`/api/games/${gameId}/human/main`, { method: "POST", json: action });
}

export async function endHumanTurn(gameId: number): Promise<GameState> {
  return request(`/api/games/${gameId}/human/end`, { method: "POST" });
}

export async function secondaryBuyUpgrade(gameId: number, upgrade: string): Promise<GameState> {
  return request(`/api/games/${gameId}/secondary/buy-upgrade`, { method: "POST", json: { upgrade } });
}

export async function secondarySellOre(gameId: number, cardName: string, qty = 1): Promise<GameState> {
  return request(`/api/games/${gameId}/secondary/sell-ore`, {
    method: "POST",
    json: { card_name: cardName, qty }
  });
}

export async function secondaryRepayDebt(
  gameId: number,
  debtType: string,
  payWith: string,
  qty = 1
): Promise<GameState> {
  return request(`/api/games/${gameId}/secondary/repay-debt`, {
    method: "POST",
    json: { debt_type: debtType, pay_with: payWith, qty }
  });
}

export async function secondaryEmergencyBorrow(gameId: number, debtType: string, qty = 1): Promise<GameState> {
  return request(`/api/games/${gameId}/secondary/emergency-borrow`, {
    method: "POST",
    json: { debt_type: debtType, qty }
  });
}

export async function createSimulation(payload: SimulationCreatePayload): Promise<SimulationJob> {
  return request("/api/simulations", { method: "POST", json: payload });
}

export async function getSimulation(jobId: number): Promise<SimulationJob> {
  return request(`/api/simulations/${jobId}`);
}
