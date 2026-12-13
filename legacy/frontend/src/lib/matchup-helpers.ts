import type { Matchup } from "./types"

export type ModelVerdict = {
  actualWinner: string | null
  label: string
  status: "correct" | "wrong" | "pending"
}

export function matchupLabel(matchup: Matchup): string {
  return `${matchup.team_a.seed} ${matchup.team_a.name} vs ${matchup.team_b.seed} ${matchup.team_b.name}`
}

export function getActualWinner(matchup: Matchup): string | null {
  if (
    matchup.state.team_a_score === null
    || matchup.state.team_b_score === null
    || matchup.state.team_a_score === matchup.state.team_b_score
  ) {
    return null
  }

  return matchup.state.team_a_score > matchup.state.team_b_score
    ? matchup.team_a.name
    : matchup.team_b.name
}

export function getModelVerdict(matchup: Matchup): ModelVerdict {
  const actualWinner = getActualWinner(matchup)
  const isFinalOfficial = matchup.state.status === "final" && matchup.state.is_official

  if (!isFinalOfficial || !actualWinner) {
    return {
      actualWinner,
      label: "Awaiting result",
      status: "pending"
    }
  }

  const storedResult = matchup.prediction_result?.was_correct
  if (typeof storedResult !== "boolean") {
    return {
      actualWinner,
      label: "No saved pregame pick",
      status: "pending"
    }
  }

  return {
    actualWinner,
    label: storedResult ? "Model got it right" : "Model missed",
    status: storedResult ? "correct" : "wrong"
  }
}

export function getModelPickName(matchup: Matchup): string {
  return matchup.prediction_result?.predicted_winner_name ?? matchup.predicted_winner.name
}
