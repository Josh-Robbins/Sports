import type {
  BracketEvaluation,
  ClientState,
  ModelActivity,
  OperationsPayload,
  StreamHealth,
  StreamRefreshResponse,
  TournamentBracket
} from "./types"

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "")

function apiUrl(path: string): string {
  return API_BASE ? `${API_BASE}${path}` : path
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(apiUrl(path), init)
  if (!response.ok) {
    throw new Error(`Request failed: ${response.status}`)
  }
  return response.json() as Promise<T>
}

export function getBracket(simulations?: number | null): Promise<TournamentBracket> {
  const query = typeof simulations === "number" ? `?simulations=${simulations}` : ""
  return fetchJson<TournamentBracket>(`/bracket${query}`)
}

export function runBracket(simulations?: number | null): Promise<TournamentBracket> {
  const query = typeof simulations === "number" ? `?simulations=${simulations}` : ""
  return fetchJson<TournamentBracket>(`/bracket/run${query}`, { method: "POST" })
}

export function getBracketEvaluation(simulations?: number | null): Promise<BracketEvaluation> {
  const query = typeof simulations === "number" ? `?simulations=${simulations}` : ""
  return fetchJson<BracketEvaluation>(`/bracket/evaluation${query}`)
}

export function getModelActivity(): Promise<ModelActivity> {
  return fetchJson<ModelActivity>("/model-activity")
}

export function getStreamHealth(): Promise<StreamHealth> {
  return fetchJson<StreamHealth>("/stream-health")
}

export function getClientState(): Promise<ClientState> {
  return fetchJson<ClientState>("/client-state")
}

export async function getOperations(): Promise<OperationsPayload> {
  const [watches, watchRuns, checkpoints, tournaments] = await Promise.all([
    fetchJson<OperationsPayload["watches"]>("/watches?active_only=true&limit=50"),
    fetchJson<OperationsPayload["watchRuns"]>("/watch-runs?limit=6"),
    fetchJson<OperationsPayload["checkpoints"]>("/checkpoints?limit=3"),
    fetchJson<OperationsPayload["tournaments"]>("/tournaments")
  ])

  return { watches, watchRuns, checkpoints, tournaments }
}

export function refreshStream(): Promise<StreamRefreshResponse> {
  return fetchJson<StreamRefreshResponse>("/stream/refresh", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      force_all_watches: true,
      include_tournament_sync: true,
      create_checkpoint: true,
      checkpoint_label: "Dashboard refresh"
    })
  })
}
