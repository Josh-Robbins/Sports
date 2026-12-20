import { Link } from "@tanstack/react-router"

import type { BracketGameView, Side } from "../lib/bracket"
import { canPick, isPregamePick, winProbability } from "../lib/bracket"
import { number, pct1 } from "../lib/format"
import { StatusPill } from "./StatusPill"

function seedTone(seed: number | undefined): string {
  if (!seed) return "unknown"
  if (seed <= 4) return "gold"
  if (seed <= 8) return "blue"
  if (seed <= 12) return "teal"
  return "red"
}

export function PickCard({
  view,
  pick,
  onPick
}: {
  view: BracketGameView
  pick?: { teamId: number; at: string }
  onPick: (gameID: number, teamID: number) => void
}) {
  const game = view.game
  const pickable = canPick(game) && Boolean(view.teamA) && Boolean(view.teamB)
  const winnerID = number(game.officialWinnerTeamId)
  const teamAProbability = view.teamA && view.teamB ? winProbability(view.teamA, view.teamB) : null
  const teamBProbability = teamAProbability === null ? null : 1 - teamAProbability
  const pickedTeam = [view.teamA, view.teamB].find((team) => team?.teamId === pick?.teamId)
  const pregame = pick ? isPregamePick(pick, game) : false
  const pointsLabel =
    pick && !pregame
      ? "Not scored"
      : game.status === "final"
        ? pick && winnerID !== 0 && winnerID === pick.teamId
          ? `+${view.points} pts`
          : "0 pts"
        : `+${view.points} max`
  const note = !view.teamA || !view.teamB
    ? "Waiting for earlier picks"
    : game.status === "final"
      ? "Official result"
      : game.status === "live"
        ? "In progress · locked"
        : !pickable
          ? "Locked at tip-off"
          : pick
            ? "Your pick"
            : "Choose a winner"
  const statusClass =
    game.status === "live" ? " pick-card--live" : game.status === "final" ? " pick-card--final" : ""
  const pickedClass = pick ? " pick-card--picked" : ""

  return (
    <div className={`game pick-card${pickable ? " pick-card--open" : ""}${statusClass}${pickedClass}`}>
      <div className="game-top">
        <StatusPill status={game.status} label={game.stateLabel} />
        <span
          className={
            pointsLabel === "Not scored" || pointsLabel === "0 pts"
              ? "pick-points pick-points--muted"
              : "pick-points"
          }
        >
          {pointsLabel}
        </span>
      </div>

      <PickRow
        side={view.teamA}
        score={game.teamA?.score ?? 0}
        probability={teamAProbability}
        picked={Boolean(pick && view.teamA && pick.teamId === view.teamA.teamId)}
        winner={winnerID !== 0 && view.teamA?.teamId === winnerID}
        showScore={game.status !== "scheduled"}
        disabled={!pickable}
        onPick={() => view.teamA && onPick(game.bracketId, view.teamA.teamId)}
      />
      <PickRow
        side={view.teamB}
        score={game.teamB?.score ?? 0}
        probability={teamBProbability}
        picked={Boolean(pick && view.teamB && pick.teamId === view.teamB.teamId)}
        winner={winnerID !== 0 && view.teamB?.teamId === winnerID}
        showScore={game.status !== "scheduled"}
        disabled={!pickable}
        onPick={() => view.teamB && onPick(game.bracketId, view.teamB.teamId)}
      />

      {game.status === "scheduled" && teamAProbability !== null && teamBProbability !== null ? (
        <div className="pick-meter" aria-hidden="true">
          <span className="pick-meter__a" style={{ width: `${Math.round(teamAProbability * 100)}%` }} />
          <span className="pick-meter__b" style={{ width: `${Math.round(teamBProbability * 100)}%` }} />
        </div>
      ) : null}

      <div className="pick-foot">
        <span className={pickedTeam ? "pick-foot__chosen" : "pick-foot__note"}>{note}</span>
        <Link
          to="/game/$bracketId"
          params={{ bracketId: String(game.bracketId) }}
          className="pick-detail"
          aria-label={`Open game ${game.bracketId} details`}
        >
          Details <span aria-hidden="true">↗</span>
        </Link>
      </div>
    </div>
  )
}

function PickRow({
  side,
  score,
  probability,
  picked,
  winner,
  showScore,
  disabled,
  onPick
}: {
  side: Side | null
  score: number
  probability: number | null
  picked: boolean
  winner: boolean
  showScore: boolean
  disabled: boolean
  onPick: () => void
}) {
  const value = showScore ? String(score) : probability === null ? "—" : pct1(probability)
  const className = `pick-team${picked ? " is-picked" : ""}${winner ? " is-winner" : ""}`
  const content = (
    <>
      <span className={`seed seed--${seedTone(side?.seed)}`}>{side?.seed ?? "—"}</span>
      <span className="team-name" title={side?.name}>
        {side?.name ?? "TBD"}
      </span>
      {winner ? (
        <span className="pick-check" aria-label="Official winner">
          ✓
        </span>
      ) : null}
      <span className="value">{value}</span>
    </>
  )
  if (disabled) {
    return <div className={className}>{content}</div>
  }
  return (
    <button
      type="button"
      className={className}
      onClick={onPick}
      aria-pressed={picked}
      aria-label={`Pick ${side?.name ?? "TBD"}`}
    >
      {content}
    </button>
  )
}
