import { Link } from "@tanstack/react-router"
import type { Game } from "../gen/live/v1/domain_pb"
import { number, pct, shortTime } from "../lib/format"
import { StatusPill } from "./StatusPill"

export function GameCard({ game }: { game: Game }) {
  const hasPrediction = game.hasPrediction && game.winProbability > 0
  const predictedId = number(game.predictedWinnerTeamId)
  const teamA = game.teamA
  const teamB = game.teamB
  const teamAId = number(teamA?.teamId)
  const teamBId = number(teamB?.teamId)
  const predictedName =
    predictedId !== 0 && predictedId === teamAId
      ? teamA?.name
      : predictedId !== 0 && predictedId === teamBId
        ? teamB?.name
        : ""
  const started = game.status === "live" || game.status === "final"
  const teamAProb = !hasPrediction
    ? null
    : predictedId === teamAId
      ? game.winProbability
      : 1 - game.winProbability
  const teamBProb = teamAProb === null ? null : 1 - teamAProb
  const meterA = teamAProb === null ? 50 : Math.round(teamAProb * 100)
  const meterB = 100 - meterA
  const officialName = teamA?.isWinner ? teamA.name : teamB?.isWinner ? teamB.name : ""
  const footer =
    game.status === "final"
      ? officialName
        ? `Official: ${officialName} advanced`
        : "Official final"
      : !hasPrediction
        ? "No projection"
        : game.status === "live"
          ? `Live edge: ${predictedName}`
          : `Projection: ${predictedName}`

  return (
    <Link
      to="/game/$bracketId"
      params={{ bracketId: String(game.bracketId) }}
      className={`game${game.status === "live" ? " game-live" : ""}${
        game.status === "final" ? " game-final" : ""
      }`}
      aria-label={`Game ${game.bracketId}: ${teamA?.name || "TBD"} vs ${teamB?.name || "TBD"}`}
    >
      <div className="game-top">
        <StatusPill status={game.status} label={game.stateLabel} />
        <span className="game-region">{game.region}</span>
      </div>

      <div className={`game-team${teamA?.isWinner ? " is-winner" : ""}`}>
        <span className="seed">{teamA?.seed || "—"}</span>
        <span className="team-name">{teamA?.name || "TBD"}</span>
        <span className={`value${started ? " is-score" : ""}`}>
          {started ? teamA?.score ?? 0 : teamAProb === null ? "—" : pct(teamAProb)}
        </span>
      </div>

      <div className={`game-team${teamB?.isWinner ? " is-winner" : ""}`}>
        <span className="seed">{teamB?.seed || "—"}</span>
        <span className="team-name">{teamB?.name || "TBD"}</span>
        <span className={`value${started ? " is-score" : ""}`}>
          {started ? teamB?.score ?? 0 : teamBProb === null ? "—" : pct(teamBProb)}
        </span>
      </div>

      <div
        className={`game-meter${hasPrediction ? "" : " game-meter--empty"}`}
        aria-hidden="true"
        style={{ gridTemplateColumns: `${meterA}% ${meterB}%` }}
      >
        <span className="game-meter__a" />
        <span className="game-meter__b" />
      </div>

      <div className="game-foot">
        <span className="game-note">{footer}</span>
        <span className="game-time">
          {game.status === "scheduled" && game.startsAt ? shortTime(game.startsAt) : ""}
        </span>
      </div>
    </Link>
  )
}
