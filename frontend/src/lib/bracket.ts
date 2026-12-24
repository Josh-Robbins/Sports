import type { Board, Game, GameTeam, Round } from "../gen/live/v1/domain_pb"
import { number } from "./format"

// These constants mirror worker/src/live_worker/model.py. A user's bracket can
// meet a matchup the model never projected, so the browser prices that game
// with the same formula and the shared team ratings.
const LOGIT_SCALE = 9.0
const SEED_WEIGHT = 0.12
const MIN_PROBABILITY = 0.03
const MAX_PROBABILITY = 0.97

export const ROUND_POINTS: Record<number, number> = {
  1: 1,
  2: 2,
  3: 4,
  4: 8,
  5: 16,
  6: 32
}

export type UserPick = {
  teamId: number
  at: string
}

export type PickMap = Record<number, UserPick>

export type StoredBracket = {
  season: number
  createdAt: string
  picks: PickMap
  updatedAt?: string
  dirty?: boolean
}

export type Side = {
  teamId: number
  name: string
  seed: number
  score: number
  isWinner: boolean
  rating: number | null
}

export type BracketGameView = {
  game: Game
  teamA: Side | null
  teamB: Side | null
  feeders: number[]
  points: number
}

export type BuiltBracket = {
  season: number
  games: Map<number, BracketGameView>
  order: BracketGameView[]
  picks: PickMap
  createdAt: string
}

export type BracketScore = {
  points: number
  correct: number
  graded: number
  missed: number
  uncounted: number
  potential: number
  pickCount: number
  lockedCount: number
}

export type SimulationResult = {
  runs: number
  championName: string
  titleOdds: number
  expectedPoints: number
  p10: number
  p50: number
  p90: number
  perfectOdds: number
  maxPoints: number
  remainingPicks: number
}

function allRounds(board: Board): Round[] {
  return [...(board.regions ?? []).flatMap((region) => region.rounds), ...(board.finals ?? [])]
}

export function allGames(board: Board): Game[] {
  return allRounds(board).flatMap((round) => round.games)
}

export function roundOrder(board: Board): Round[] {
  return [...allRounds(board)].sort((left, right) => {
    const leftNumber = left.games[0]?.roundNumber ?? 0
    const rightNumber = right.games[0]?.roundNumber ?? 0
    return leftNumber - rightNumber
  })
}

function sideFrom(team: GameTeam | undefined, ratings: Map<number, number>): Side | null {
  if (!team || !team.name) {
    return null
  }
  const teamId = number(team.teamId)
  return {
    teamId,
    name: team.name,
    seed: team.seed,
    score: team.score,
    isWinner: team.isWinner,
    rating: ratings.get(teamId) ?? null
  }
}

function sideFromGame(game: Game, side: "a" | "b", ratings: Map<number, number>): Side | null {
  return sideFrom(side === "a" ? game.teamA : game.teamB, ratings)
}

export function buildBracket(board: Board, inputPicks: PickMap): BuiltBracket {
  const games = allGames(board)
  const byID = new Map<number, Game>()
  const byNext = new Map<number, Game[]>()
  const ratings = new Map<number, number>()
  for (const rating of board.ratings ?? []) {
    ratings.set(number(rating.teamId), rating.strength)
  }
  for (const game of games) {
    byID.set(game.bracketId, game)
    if (game.nextBracketId > 0) {
      const list = byNext.get(game.nextBracketId) ?? []
      list.push(game)
      byNext.set(game.nextBracketId, list)
    }
  }
  for (const list of byNext.values()) {
    list.sort((left, right) => left.slotInNext - right.slotInNext)
  }

  const picks = { ...inputPicks }
  const cache = new Map<number, BracketGameView>()

  function winnerOf(gameID: number): Side | null {
    const view = resolve(gameID)
    if (!view) {
      return null
    }
    if (view.game.status === "final" && view.game.officialWinnerTeamId) {
      const official = view.game.officialWinnerTeamId
      return [view.teamA, view.teamB].find((team) => team?.teamId === number(official)) ?? null
    }
    const pick = picks[gameID]
    if (pick) {
      const chosen = [view.teamA, view.teamB].find((team) => team?.teamId === pick.teamId)
      if (chosen) {
        return chosen
      }
    }
    if (view.game.status === "live") {
      const predicted = view.game.predictedWinnerTeamId
      return [view.teamA, view.teamB].find((team) => team?.teamId === number(predicted)) ?? null
    }
    return null
  }

  function resolve(gameID: number): BracketGameView | null {
    const cached = cache.get(gameID)
    if (cached) {
      return cached
    }
    const game = byID.get(gameID)
    if (!game) {
      return null
    }
    const feeders = byNext.get(gameID) ?? []
    let teamA: Side | null = null
    let teamB: Side | null = null

    if (game.roundNumber <= 1 || game.status === "live" || game.status === "final") {
      teamA = sideFromGame(game, "a", ratings)
      teamB = sideFromGame(game, "b", ratings)
    } else if (feeders.length >= 2) {
      const first = feeders.find((feeder) => feeder.slotInNext === 1) ?? feeders[0]
      const second = feeders.find((feeder) => feeder.slotInNext === 2) ?? feeders[1]
      teamA = winnerOf(first.bracketId)
      teamB = winnerOf(second.bracketId)
    } else {
      teamA = sideFromGame(game, "a", ratings)
      teamB = sideFromGame(game, "b", ratings)
    }

    const view: BracketGameView = {
      game,
      teamA,
      teamB,
      feeders: feeders.map((feeder) => feeder.bracketId),
      points: ROUND_POINTS[game.roundNumber] ?? 1
    }
    cache.set(gameID, view)
    return view
  }

  const order = [...games]
    .sort((left, right) => {
      if (left.roundNumber !== right.roundNumber) {
        return left.roundNumber - right.roundNumber
      }
      return left.bracketId - right.bracketId
    })
    .map((game) => resolve(game.bracketId))
    .filter((view): view is BracketGameView => view !== null)

  const gameMap = new Map<number, BracketGameView>()
  order.forEach((view) => gameMap.set(view.game.bracketId, view))

  return {
    season: board.season,
    games: gameMap,
    order,
    picks,
    createdAt: new Date().toISOString()
  }
}

/** Remove picks that no longer meet either team in their game. Repeat so a
 * cleared feeder also clears its downstream picks. */
export function cleanPicks(board: Board, picks: PickMap): PickMap {
  let current = { ...picks }
  for (let pass = 0; pass < 8; pass += 1) {
    const bracket = buildBracket(board, current)
    let changed = false
    const next: PickMap = {}
    for (const view of bracket.order) {
      const pick = current[view.game.bracketId]
      if (!pick) {
        continue
      }
      const valid = [view.teamA, view.teamB].some((team) => team?.teamId === pick.teamId)
      if (valid) {
        next[view.game.bracketId] = pick
      } else {
        changed = true
      }
    }
    current = next
    if (!changed) {
      break
    }
  }
  return current
}

export function seedPicks(board: Board): StoredBracket {
  const picks: PickMap = {}
  const rounds = roundOrder(board)
  for (const round of rounds) {
    const bracket = buildBracket(board, picks)
    const views = round.games
      .map((game) => bracket.games.get(game.bracketId))
      .filter((view): view is BracketGameView => Boolean(view))
    for (const view of views) {
      if (picks[view.game.bracketId]) {
        continue
      }
      const candidates = [view.teamA, view.teamB].filter((team): team is Side => Boolean(team))
      if (candidates.length === 0) {
        continue
      }
      let chosen: Side | undefined
      if (view.game.status === "final" && view.game.officialWinnerTeamId) {
        chosen = candidates.find((team) => team.teamId === number(view.game.officialWinnerTeamId))
      }
      if (!chosen && view.game.predictedWinnerTeamId) {
        chosen = candidates.find((team) => team.teamId === number(view.game.predictedWinnerTeamId))
      }
      chosen = chosen ?? candidates[0]
      picks[view.game.bracketId] = { teamId: chosen.teamId, at: new Date().toISOString() }
    }
  }
  return {
    season: board.season,
    createdAt: new Date().toISOString(),
    picks: cleanPicks(board, picks)
  }
}

export function scoreBracket(bracket: BuiltBracket): BracketScore {
  const score: BracketScore = {
    points: 0,
    correct: 0,
    graded: 0,
    missed: 0,
    uncounted: 0,
    potential: 0,
    pickCount: 0,
    lockedCount: 0
  }

  for (const view of bracket.order) {
    const pick = bracket.picks[view.game.bracketId]
    if (view.game.status !== "scheduled") {
      score.lockedCount += 1
    }
    if (!pick) {
      continue
    }
    score.pickCount += 1
    const pregame = isPregamePick(pick, view.game)
    if (view.game.status === "final") {
      if (!pregame) {
        score.uncounted += 1
        continue
      }
      score.graded += 1
      if (number(view.game.officialWinnerTeamId) === pick.teamId) {
        score.points += view.points
        score.correct += 1
      } else {
        score.missed += 1
      }
      continue
    }
    if (!pregame) {
      continue
    }
    const alive = [view.teamA, view.teamB].some((team) => team?.teamId === pick.teamId)
    if (alive) {
      score.potential += view.points
    }
  }
  return score
}

export function isPregamePick(pick: UserPick, game: Game): boolean {
  if (!game.startsAt) {
    return true
  }
  const start = Date.parse(game.startsAt)
  if (Number.isNaN(start)) {
    return true
  }
  return Date.parse(pick.at) < start
}

export function canPick(game: Game, now = Date.now()): boolean {
  if (game.status !== "scheduled") {
    return false
  }
  if (!game.startsAt) {
    return true
  }
  const start = Date.parse(game.startsAt)
  return Number.isNaN(start) || start > now
}

export function winProbability(teamA: Side, teamB: Side): number | null {
  if (teamA.rating === null || teamB.rating === null) {
    return null
  }
  const edge = (teamA.rating - teamB.rating) + (teamB.seed - teamA.seed) * SEED_WEIGHT
  const probability = 1 / (1 + Math.exp(-edge / LOGIT_SCALE))
  return Math.min(MAX_PROBABILITY, Math.max(MIN_PROBABILITY, probability))
}

export function pickProbability(bracket: BuiltBracket, gameID: number): number | null {
  const view = bracket.games.get(gameID)
  const pick = bracket.picks[gameID]
  if (!view || !pick) {
    return null
  }
  if (view.game.status === "final") {
    return number(view.game.officialWinnerTeamId) === pick.teamId ? 1 : 0
  }
  const picked = [view.teamA, view.teamB].find((team) => team?.teamId === pick.teamId)
  const other = [view.teamA, view.teamB].find((team) => team && team.teamId !== pick.teamId)
  if (!picked || !other) {
    return null
  }
  return winProbability(picked, other)
}

/** The chance the picked champion wins every remaining game on this exact path. */
export function pathProbability(bracket: BuiltBracket): number | null {
  const finalGame = bracket.order.find((view) => view.game.nextBracketId === 0)
  if (!finalGame) {
    return null
  }
  const championPick = bracket.picks[finalGame.game.bracketId]
  if (!championPick) {
    return null
  }
  let current: BracketGameView | undefined = finalGame
  let odds = 1
  const seen = new Set<number>()
  while (current && !seen.has(current.game.bracketId)) {
    seen.add(current.game.bracketId)
    const probability = pickProbability(bracket, current.game.bracketId)
    if (probability === null) {
      return null
    }
    odds *= probability
    const pickedTeam = [current.teamA, current.teamB].find(
      (team) => team?.teamId === championPick.teamId
    )
    if (!pickedTeam) {
      return 0
    }
    const feeder: BracketGameView | undefined = current.feeders
      .map((id) => bracket.games.get(id))
      .find((view) =>
        view
          ? [view.teamA, view.teamB].some((team) => team?.teamId === championPick.teamId)
          : false
      )
    current = feeder
  }
  return odds
}

export function simulateBracket(bracket: BuiltBracket, runs = 10000): SimulationResult {
  const games = bracket.order
  const championship = games.find((view) => view.game.nextBracketId === 0)
  const championshipID = championship?.game.bracketId ?? 0
  const userChampion = bracket.picks[championshipID]
  const maxPoints = games.reduce((total, view) => {
    const pick = bracket.picks[view.game.bracketId]
    return pick && isPregamePick(pick, view.game) ? total + view.points : total
  }, 0)

  const scores: number[] = []
  let titles = 0
  let perfect = 0

  for (let run = 0; run < runs; run += 1) {
    const winners = new Map<number, Side | null>()
    const simTeams = new Map<number, [Side | null, Side | null]>()

    for (const view of games) {
      const game = view.game
      let teamA: Side | null
      let teamB: Side | null

      if (game.roundNumber <= 1 || game.status === "live" || game.status === "final") {
        teamA = view.teamA
        teamB = view.teamB
      } else {
        teamA = winners.get(view.feeders[0]) ?? null
        teamB = winners.get(view.feeders[1]) ?? null
      }
      simTeams.set(game.bracketId, [teamA, teamB])

      let winner: Side | null = null
      if (game.status === "final" && game.officialWinnerTeamId) {
        const official = number(game.officialWinnerTeamId)
        winner = [teamA, teamB].find((team) => team?.teamId === official) ?? null
      } else if (teamA && teamB) {
        const probability = winProbability(teamA, teamB) ?? 0.5
        winner = Math.random() < probability ? teamA : teamB
      }
      winners.set(game.bracketId, winner)
      if (game.bracketId === championshipID) {
        if (userChampion && winner?.teamId === userChampion.teamId) {
          titles += 1
        }
      }
    }

    let score = 0
    for (const view of games) {
      const pick = bracket.picks[view.game.bracketId]
      if (!pick || !isPregamePick(pick, view.game)) {
        continue
      }
      const [teamA, teamB] = simTeams.get(view.game.bracketId) ?? [null, null]
      const picked = [teamA, teamB].find((team) => team?.teamId === pick.teamId)
      if (!picked) {
        continue
      }
      const winner = winners.get(view.game.bracketId)
      if (winner?.teamId === pick.teamId) {
        score += view.points
      }
    }
    scores.push(score)
    if (score === maxPoints && maxPoints > 0) {
      perfect += 1
    }
  }

  const sorted = [...scores].sort((left, right) => left - right)
  const percentile = (value: number) => sorted[Math.min(sorted.length - 1, Math.floor(value * sorted.length))] ?? 0
  const championName =
    [championship?.teamA, championship?.teamB].find((team) => team?.teamId === userChampion?.teamId)?.name ??
    "No champion picked"

  return {
    runs,
    championName,
    titleOdds: runs > 0 ? titles / runs : 0,
    expectedPoints: scores.reduce((total, value) => total + value, 0) / Math.max(runs, 1),
    p10: percentile(0.1),
    p50: percentile(0.5),
    p90: percentile(0.9),
    perfectOdds: runs > 0 ? perfect / runs : 0,
    maxPoints,
    remainingPicks: games.filter((view) => {
      const pick = bracket.picks[view.game.bracketId]
      return pick && isPregamePick(pick, view.game) && view.game.status !== "final"
    }).length
  }
}
