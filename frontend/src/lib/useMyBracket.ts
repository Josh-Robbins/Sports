import { useQuery } from "@tanstack/react-query"
import { useCallback, useEffect, useMemo, useRef, useState } from "react"

import type { Board, Game, UserBracket } from "../gen/live/v1/domain_pb"
import {
  type BracketGameView,
  type BracketScore,
  type BuiltBracket,
  type PickMap,
  type Side,
  type SimulationResult,
  type StoredBracket,
  buildBracket,
  cleanPicks,
  pathProbability,
  scoreBracket,
  seedPicks,
  simulateBracket
} from "./bracket"
import { boardClient, writeOptions } from "./client"
import { sessionQueryOptions } from "./session"
import { reportUnauthorized } from "./unauthorized"

export type BracketSyncState = "local" | "syncing" | "synced" | "error"

function guestStorageKey(season: number): string {
  return `live.bracket.${season}`
}

function accountStorageKey(accountKey: string, season: number): string {
  return `live.bracket.user.${accountKey}.${season}`
}

function parsePicks(value: unknown): PickMap | null {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return null
  }
  const picks: PickMap = {}
  for (const [key, entry] of Object.entries(value as Record<string, unknown>)) {
    const gameID = Number(key)
    if (!Number.isInteger(gameID) || gameID <= 0) {
      continue
    }
    if (!entry || typeof entry !== "object" || Array.isArray(entry)) {
      continue
    }
    const teamID = Number((entry as { teamId?: unknown }).teamId)
    const at = (entry as { at?: unknown }).at
    if (!Number.isInteger(teamID) || teamID <= 0) {
      continue
    }
    if (typeof at !== "string" || Number.isNaN(Date.parse(at))) {
      continue
    }
    picks[gameID] = { teamId: teamID, at }
  }
  return picks
}

function parsePicksJSON(raw: string): PickMap | null {
  try {
    return parsePicks(JSON.parse(raw || "{}"))
  } catch {
    return null
  }
}

function parseStored(raw: string, season: number): StoredBracket | null {
  try {
    const parsed = JSON.parse(raw) as {
      season?: unknown
      createdAt?: unknown
      picks?: unknown
      updatedAt?: unknown
      dirty?: unknown
    }
    if (!parsed || parsed.season !== season) {
      return null
    }
    const picks = parsePicks(parsed.picks)
    if (!picks) {
      return null
    }
    return {
      season,
      createdAt: typeof parsed.createdAt === "string" ? parsed.createdAt : new Date().toISOString(),
      picks,
      updatedAt: typeof parsed.updatedAt === "string" ? parsed.updatedAt : undefined,
      dirty: parsed.dirty === true
    }
  } catch {
    return null
  }
}

function readLocal(key: string, season: number): StoredBracket | null {
  try {
    const raw = window.localStorage.getItem(key)
    return raw ? parseStored(raw, season) : null
  } catch {
    return null
  }
}

function readStored(season: number, accountKey: string): StoredBracket | null {
  if (!accountKey) {
    return readLocal(guestStorageKey(season), season)
  }
  const own = readLocal(accountStorageKey(accountKey, season), season)
  if (own) {
    return own
  }
  // Adopt a browser copy saved before brackets were keyed per account.
  const legacy = readLocal(guestStorageKey(season), season)
  if (legacy) {
    try {
      window.localStorage.removeItem(guestStorageKey(season))
    } catch {
      // Ignore storage that cannot be changed.
    }
    return legacy
  }
  return null
}

function writeStored(stored: StoredBracket, accountKey: string): void {
  try {
    const key = accountKey
      ? accountStorageKey(accountKey, stored.season)
      : guestStorageKey(stored.season)
    window.localStorage.setItem(key, JSON.stringify(stored))
  } catch {
    // Storage can be blocked in a private window. The bracket still works in memory.
  }
}

function bracketFromServer(season: number, remote: UserBracket | undefined): StoredBracket | null {
  if (!remote) {
    return null
  }
  const picks = parsePicksJSON(remote.picksJson)
  if (!picks) {
    return null
  }
  const updatedAt = remote.updatedAt || new Date().toISOString()
  return { season, createdAt: updatedAt, picks, updatedAt, dirty: false }
}

function markEdited(next: StoredBracket): StoredBracket {
  return { ...next, updatedAt: new Date().toISOString(), dirty: true }
}

export type MyBracketState = {
  stored: StoredBracket | null
  bracket: BuiltBracket | null
  picks: PickMap
  score: BracketScore | null
  picksMade: number
  totalGames: number
  lockedGames: number
  champion: Side | undefined
  titlePath: number | null
  simulation: SimulationResult | null
  simulating: boolean
  syncState: BracketSyncState
  handlePick: (gameID: number, teamID: number) => void
  handleFillModel: () => void
  handleClear: () => void
  handleSimulate: () => void
  winnerOf: (game: Game) => string
  teamsOf: (game: Game) => Array<string | undefined>
}

export function useMyBracket(board: Board | undefined): MyBracketState {
  const sessionQuery = useQuery(sessionQueryOptions)
  const sessionReady = !sessionQuery.isPending
  const accountKey =
    sessionQuery.data && !sessionQuery.data.operator && sessionQuery.data.userId > 0n
      ? String(sessionQuery.data.userId)
      : ""

  const [stored, setStored] = useState<StoredBracket | null>(null)
  const [syncState, setSyncState] = useState<BracketSyncState>("local")
  const [saveTick, setSaveTick] = useState(0)
  const [simulation, setSimulation] = useState<SimulationResult | null>(null)
  const [simulating, setSimulating] = useState(false)
  const loadedKey = useRef("")
  const serverKey = useRef("")
  const serverInFlight = useRef("")
  const savingRef = useRef(false)
  const storedRef = useRef<StoredBracket | null>(null)
  const accountKeyRef = useRef(accountKey)
  storedRef.current = stored
  accountKeyRef.current = accountKey

  // Load the browser copy first, or start from the model's picks.
  useEffect(() => {
    if (!board || board.gameCount === 0 || !sessionReady) {
      return
    }
    const key = `${accountKey}:${board.season}`
    if (loadedKey.current === key) {
      return
    }
    loadedKey.current = key
    const saved = readStored(board.season, accountKey)
    setStored(saved ?? seedPicks(board))
    setSyncState(accountKey ? "syncing" : "local")
  }, [accountKey, board, sessionReady])

  // Read the account bracket once. The server copy wins over a clean browser
  // copy; unsynced local edits win and are uploaded by the save effect below.
  useEffect(() => {
    if (!board || board.gameCount === 0 || !accountKey || !sessionReady) {
      return
    }
    const season = board.season
    const key = `${accountKey}:${season}`
    if (serverKey.current === key || serverInFlight.current === key) {
      return
    }
    serverInFlight.current = key
    setSyncState("syncing")
    boardClient
      .getBracket({ season })
      .then((response) => {
        serverInFlight.current = ""
        serverKey.current = key
        if (accountKeyRef.current !== accountKey) {
          return
        }
        const remote = bracketFromServer(season, response.bracket)
        const local = storedRef.current
        if (remote && (!local || !local.dirty)) {
          setStored(remote)
          setSyncState("synced")
          return
        }
        if (!remote && local && local.season === season && !local.dirty) {
          setStored({ ...local, dirty: true })
          return
        }
        if (!local?.dirty) {
          setSyncState("local")
        }
      })
      .catch((error) => {
        serverInFlight.current = ""
        if (reportUnauthorized(error)) {
          return
        }
        if (accountKeyRef.current === accountKey) {
          setSyncState((current) => (current === "syncing" ? "local" : current))
        }
      })
  }, [accountKey, board, sessionReady])

  useEffect(() => {
    if (!stored) {
      return
    }
    writeStored(stored, accountKey)
  }, [accountKey, stored])

  const boardRevision = board?.revision?.toString() ?? ""
  useEffect(() => {
    setSimulation(null)
  }, [boardRevision])

  const picks = useMemo<PickMap>(
    () => (stored && board ? cleanPicks(board, stored.picks) : {}),
    [board, stored]
  )
  const picksKey = useMemo(() => JSON.stringify(picks), [picks])
  const storedKey = useMemo(() => JSON.stringify(stored?.picks ?? {}), [stored])

  useEffect(() => {
    if (!stored || picksKey === storedKey) {
      return
    }
    setStored({
      ...stored,
      picks,
      updatedAt: new Date().toISOString(),
      dirty: stored.dirty || Boolean(accountKey)
    })
  }, [accountKey, picks, picksKey, stored, storedKey])

  // Save local changes to the account bracket. The local copy stays on error
  // and is retried on the next edit or visit.
  useEffect(() => {
    if (!stored?.dirty || !accountKey || !board || stored.season !== board.season) {
      return
    }
    if (savingRef.current) {
      return
    }
    const season = stored.season
    const payload = JSON.stringify(stored.picks)
    setSyncState("syncing")
    const timer = window.setTimeout(() => {
      savingRef.current = true
      boardClient
        .saveBracket({ season, picksJson: payload }, writeOptions)
        .then((response) => {
          const savedAt = response.bracket?.updatedAt || new Date().toISOString()
          setStored((current) => {
            if (!current || current.season !== season) {
              return current
            }
            if (JSON.stringify(current.picks) !== payload) {
              return current
            }
            return { ...current, dirty: false, updatedAt: savedAt }
          })
          setSyncState("synced")
          setSaveTick((tick) => tick + 1)
        })
        .catch((error) => {
          if (!reportUnauthorized(error)) {
            setSyncState("error")
          }
        })
        .finally(() => {
          savingRef.current = false
        })
    }, 350)
    return () => window.clearTimeout(timer)
  }, [accountKey, board, saveTick, stored])

  const bracket = useMemo(
    () => (board && stored ? buildBracket(board, picks) : null),
    [board, picks, stored]
  )
  const score = useMemo(() => (bracket ? scoreBracket(bracket) : null), [bracket])
  const picksMade = Object.keys(picks).length
  const totalGames = bracket?.order.length ?? 0
  const lockedGames = bracket?.order.filter((view) => view.game.status !== "scheduled").length ?? 0

  const championship = bracket?.order.find((view) => view.game.nextBracketId === 0)
  const championPick = championship ? picks[championship.game.bracketId] : undefined
  const champion = championship
    ? ([championship.teamA, championship.teamB].find(
        (team) => team?.teamId === championPick?.teamId
      ) ?? undefined)
    : undefined
  const titlePath = bracket ? pathProbability(bracket) : null

  const handlePick = useCallback(
    (gameID: number, teamID: number) => {
      if (!board) {
        return
      }
      setStored((current) => {
        if (!current) {
          return current
        }
        const nextPicks: PickMap = {
          ...current.picks,
          [gameID]: { teamId: teamID, at: new Date().toISOString() }
        }
        return markEdited({ ...current, picks: cleanPicks(board, nextPicks) })
      })
      setSimulation(null)
    },
    [board]
  )

  const handleFillModel = useCallback(() => {
    if (!board) {
      return
    }
    if (picksMade > 0 && !window.confirm("Replace your picks with the model's current picks?")) {
      return
    }
    setStored(markEdited(seedPicks(board)))
    setSimulation(null)
  }, [board, picksMade])

  const handleClear = useCallback(() => {
    if (!window.confirm("Clear every pick on your bracket?")) {
      return
    }
    setStored((current) => (current ? markEdited({ ...current, picks: {} }) : current))
    setSimulation(null)
  }, [])

  const handleSimulate = useCallback(() => {
    if (!bracket) {
      return
    }
    setSimulating(true)
    window.setTimeout(() => {
      setSimulation(simulateBracket(bracket, 10000))
      setSimulating(false)
    }, 30)
  }, [bracket])

  const winnerOf = useCallback(
    (game: Game): string => {
      if (!bracket) {
        return ""
      }
      const view = bracket.games.get(game.bracketId)
      if (!view) {
        return ""
      }
      const pick = picks[game.bracketId]
      return [view.teamA, view.teamB].find((team) => team?.teamId === pick?.teamId)?.name ?? ""
    },
    [bracket, picks]
  )

  const teamsOf = useCallback(
    (game: Game): Array<string | undefined> => {
      const view: BracketGameView | undefined = bracket?.games.get(game.bracketId)
      return view ? [view.teamA?.name, view.teamB?.name] : []
    },
    [bracket]
  )

  return {
    stored,
    bracket,
    picks,
    score,
    picksMade,
    totalGames,
    lockedGames,
    champion,
    titlePath,
    simulation,
    simulating,
    syncState,
    handlePick,
    handleFillModel,
    handleClear,
    handleSimulate,
    winnerOf,
    teamsOf
  }
}
