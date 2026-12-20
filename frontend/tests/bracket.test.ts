import { describe, expect, it } from "vitest"

import type { Board } from "../src/gen/live/v1/domain_pb"
import {
  buildBracket,
  canPick,
  cleanPicks,
  pathProbability,
  scoreBracket,
  seedPicks,
  simulateBracket,
  winProbability
} from "../src/lib/bracket"

const FUTURE = "2030-03-20T12:00:00Z"
const PAST = "2026-03-20T12:00:00Z"
const BEFORE = "2026-03-20T11:00:00Z"

function team(teamId: number, name: string, seed: number, score = 0) {
  return { teamId, name, seed, score, isWinner: false }
}

function game(overrides: Record<string, unknown>) {
  return {
    bracketId: 1,
    roundNumber: 1,
    nextBracketId: 0,
    slotInNext: 0,
    status: "scheduled",
    stateLabel: "Scheduled",
    startsAt: FUTURE,
    teamA: undefined,
    teamB: undefined,
    officialWinnerTeamId: 0,
    predictedWinnerTeamId: 0,
    ...overrides
  }
}

function makeBoard(status: "scheduled" | "final" = "scheduled"): Board {
  const first = {
    ...game({
      bracketId: 1,
      roundNumber: 1,
      nextBracketId: 3,
      slotInNext: 1,
      status,
      startsAt: status === "final" ? PAST : FUTURE,
      teamA: team(1, "Duke", 1),
      teamB: team(16, "Yale", 16),
      officialWinnerTeamId: status === "final" ? 1 : 0,
      predictedWinnerTeamId: 1
    })
  }
  const second = {
    ...game({
      bracketId: 2,
      roundNumber: 1,
      nextBracketId: 3,
      slotInNext: 2,
      status,
      startsAt: status === "final" ? PAST : FUTURE,
      teamA: team(8, "North Carolina", 8),
      teamB: team(9, "Kentucky", 9),
      officialWinnerTeamId: status === "final" ? 9 : 0,
      predictedWinnerTeamId: 8
    })
  }
  const final = game({
    bracketId: 3,
    roundNumber: 2,
    nextBracketId: 0,
    status: "scheduled",
    startsAt: FUTURE,
    predictedWinnerTeamId: 1
  })
  return {
    season: 2026,
    regions: [
      {
        name: "East",
        rounds: [
          { title: "Round of 64", games: [first, second] },
          { title: "Regional final", games: [final] }
        ]
      }
    ],
    finals: [],
    ratings: [
      { teamId: 1, strength: 0.9 },
      { teamId: 16, strength: 0.2 },
      { teamId: 8, strength: 0.7 },
      { teamId: 9, strength: 0.65 }
    ]
  } as unknown as Board
}

describe("bracket model", () => {
  it("resolves later games from the winners in the bracket", () => {
    const bracket = buildBracket(makeBoard("final"), {})
    const final = bracket.games.get(3)

    expect(final?.teamA?.name).toBe("Duke")
    expect(final?.teamB?.name).toBe("Kentucky")
    expect(final?.points).toBe(2)
  })

  it("removes a downstream pick that no longer meets a resolved team", () => {
    const picks = cleanPicks(makeBoard("final"), {
      1: { teamId: 1, at: BEFORE },
      2: { teamId: 8, at: BEFORE },
      3: { teamId: 16, at: BEFORE }
    })

    expect(picks[1]).toBeDefined()
    expect(picks[2]).toBeDefined()
    expect(picks[3]).toBeUndefined()
  })

  it("scores only picks saved before tip-off", () => {
    const bracket = buildBracket(makeBoard("final"), {
      1: { teamId: 1, at: BEFORE },
      2: { teamId: 8, at: BEFORE },
      3: { teamId: 1, at: BEFORE },
      4: { teamId: 1, at: "2026-03-20T12:30:00Z" }
    })
    const score = scoreBracket(bracket)

    expect(score.points).toBe(1)
    expect(score.correct).toBe(1)
    expect(score.missed).toBe(1)
    expect(score.graded).toBe(2)
    expect(score.potential).toBe(2)
  })

  it("makes a full model path and prices it", () => {
    const seeded = seedPicks(makeBoard("scheduled"))
    const bracket = buildBracket(makeBoard("scheduled"), seeded.picks)
    const odds = pathProbability(bracket)

    expect(Object.keys(seeded.picks)).toHaveLength(3)
    expect(odds).not.toBeNull()
    expect(odds).toBeGreaterThan(0)
    expect(odds).toBeLessThanOrEqual(1)
    expect(canPick(bracket.games.get(1)!.game)).toBe(true)
  })

  it("keeps the probability symmetric and inside the clamp", () => {
    const bracket = buildBracket(makeBoard("scheduled"), {})
    const first = bracket.games.get(1)!
    const forward = winProbability(first.teamA!, first.teamB!)!
    const reverse = winProbability(first.teamB!, first.teamA!)!

    expect(forward).toBeGreaterThanOrEqual(0.03)
    expect(forward).toBeLessThanOrEqual(0.97)
    expect(forward + reverse).toBeCloseTo(1, 6)
  })

  it("runs a simulation with bounded results", () => {
    const seeded = seedPicks(makeBoard("scheduled"))
    const bracket = buildBracket(makeBoard("scheduled"), seeded.picks)
    const result = simulateBracket(bracket, 500)

    expect(result.runs).toBe(500)
    expect(result.titleOdds).toBeGreaterThanOrEqual(0)
    expect(result.titleOdds).toBeLessThanOrEqual(1)
    expect(result.expectedPoints).toBeGreaterThanOrEqual(0)
    expect(result.expectedPoints).toBeLessThanOrEqual(result.maxPoints)
    expect(result.p10).toBeLessThanOrEqual(result.p50)
    expect(result.p50).toBeLessThanOrEqual(result.p90)
  })
})
