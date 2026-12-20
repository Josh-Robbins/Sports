import { useCallback, useEffect, useMemo, useRef, useState } from "react"

import type { Board, Game } from "../gen/live/v1/domain_pb"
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
function storageKey(season: number): string {
  return `live.bracket.${season}`
}

function readStored(season: number): StoredBracket | null {
  try {
    const raw = window.localStorage.getItem(storageKey(season))
    if (!raw) {
      return null
    }
    const parsed = JSON.parse(raw) as StoredBracket
    if (
      !parsed ||
      parsed.season !== season ||
      typeof parsed.picks !== "object" ||
      Array.isArray(parsed.picks)
    ) {
      return null
    }
    return parsed
  } catch {
    return null
  }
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
  handlePick: (gameID: number, teamID: number) => void
  handleFillModel: () => void
  handleClear: () => void
  handleSimulate: () => void
  winnerOf: (game: Game) => string
  teamsOf: (game: Game) => Array<string | undefined>
}

export function useMyBracket(board: Board | undefined): MyBracketState {
  const [stored, setStored] = useState<StoredBracket | null>(null)
  const [simulation, setSimulation] = useState<SimulationResult | null>(null)
  const [simulating, setSimulating] = useState(false)
  const loadedSeason = useRef<number | null>(null)

  useEffect(() => {
    if (!board || board.gameCount === 0 || loadedSeason.current === board.season) {
      return
    }
    loadedSeason.current = board.season
    const saved = readStored(board.season)
    if (saved) {
      setStored(saved)
      return
    }
    setStored(seedPicks(board))
  }, [board])

  useEffect(() => {
    if (!stored) {
      return
    }
    try {
      window.localStorage.setItem(storageKey(stored.season), JSON.stringify(stored))
    } catch {
      // Storage can be blocked in a private window. The bracket still works in memory.
    }
  }, [stored])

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
    setStored({ ...stored, picks })
  }, [picks, picksKey, stored, storedKey])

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
        return { ...current, picks: cleanPicks(board, nextPicks) }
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
    setStored(seedPicks(board))
    setSimulation(null)
  }, [board, picksMade])

  const handleClear = useCallback(() => {
    if (!window.confirm("Clear every pick on this device?")) {
      return
    }
    setStored((current) => (current ? { ...current, picks: {} } : current))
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
    handlePick,
    handleFillModel,
    handleClear,
    handleSimulate,
    winnerOf,
    teamsOf
  }
}
