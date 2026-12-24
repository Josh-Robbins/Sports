import { Link, createFileRoute } from "@tanstack/react-router"
import { useQuery, useQueryClient } from "@tanstack/react-query"

import type { Board, Game } from "../gen/live/v1/domain_pb"
import { SessionExpired } from "../components/SessionExpired"
import { StatusPill } from "../components/StatusPill"
import { boardClient } from "../lib/client"
import { number, pct1, shortTime } from "../lib/format"
import { requireAccount } from "../lib/session"
import { isUnauthenticatedError } from "../lib/unauthorized"

export const Route = createFileRoute("/game/$bracketId")({
  beforeLoad: async ({ context }) => {
    await requireAccount(context.queryClient)
  },
  component: GamePage
})

function GamePage() {
  const { bracketId } = Route.useParams()
  const queryClient = useQueryClient()
  const board = queryClient.getQueryData<Board>(["board"])
  const revision = board ? number(board.revision) : 0

  const gameQuery = useQuery({
    queryKey: ["game", bracketId, revision],
    queryFn: async () => {
      const response = await boardClient.getGame({ bracketId: Number(bracketId) })
      return response
    },
    staleTime: Number.POSITIVE_INFINITY
  })

  if (gameQuery.isPending) {
    return (
      <div className="detail">
        <div className="panel">
          <div className="skeleton-line" />
          <div className="skeleton-line short" />
        </div>
      </div>
    )
  }

  if (isUnauthenticatedError(gameQuery.error)) {
    return <SessionExpired />
  }

  if (gameQuery.isError || !gameQuery.data?.game) {
    return (
      <section className="panel">
        <h1>Game not found</h1>
        <Link to="/board" className="button">
          Back to the board
        </Link>
      </section>
    )
  }

  const game = gameQuery.data.game
  const earlier = gameQuery.data.earlier ?? []
  const later = gameQuery.data.later ?? []
  const winnerId = number(game.predictedWinnerTeamId)

  return (
    <article className="detail">
      <Link to="/board" className="back">
        ← Board
      </Link>

      <header className="detail-head">
        <div>
          <p className="eyebrow">
            {game.region} · {game.roundLabel} · Game {game.bracketId}
          </p>
          <h1>
            {game.teamA?.name || "TBD"} <span className="vs">vs</span>{" "}
            {game.teamB?.name || "TBD"}
          </h1>
        </div>
        <StatusPill status={game.status} label={game.stateLabel} />
      </header>

      <section className="scoreboard" aria-label="Teams">
        <TeamBlock game={game} side="a" predictedId={winnerId} />
        <div className="scoreboard-mid">
          {game.status === "final" || game.status === "live" ? (
            <strong className="score-big">
              {game.teamA?.score ?? 0} – {game.teamB?.score ?? 0}
            </strong>
          ) : (
            <span className="muted">{game.startsAt || "Tip-off not set"}</span>
          )}
          <span className="muted small">{game.venue || "Venue not set"}</span>
        </div>
        <TeamBlock game={game} side="b" predictedId={winnerId} />
      </section>

      <div className="detail-grid">
        <section className="panel">
          <h2>Projection</h2>
          {game.hasPrediction ? (
            <>
              <p className="lede">{game.summary || "No summary was written for this game."}</p>
              <div className="prob-row">
                <span className="prob-big">{pct1(game.winProbability)}</span>
                <span className="muted">
                  chance the projected winner advances
                </span>
              </div>
              <ul className="factors">
                {game.factors.map((factor) => (
                  <li key={factor}>{factor}</li>
                ))}
              </ul>
              <p className="muted small">
                The model uses efficiency margin, schedule strength, recent form and one seed
                prior. It does not use injuries or private information.
              </p>
            </>
          ) : (
            <p className="muted">
              No projection yet. Either the teams are not set, or the source has no stats for
              both teams. The board shows nothing rather than a guess.
            </p>
          )}
        </section>

        <section className="panel">
          <h2>Bracket path</h2>
          <h3>Feeds from</h3>
          {earlier.length === 0 ? (
            <p className="muted small">This is a first-round game.</p>
          ) : (
            <ul className="path-list">
              {earlier.map((entry) => (
                <li key={entry.bracketId}>
                  <Link to="/game/$bracketId" params={{ bracketId: String(entry.bracketId) }}>
                    {entry.teamA?.name || "TBD"} vs {entry.teamB?.name || "TBD"}
                  </Link>
                  <span className="muted small"> · {entry.stateLabel}</span>
                </li>
              ))}
            </ul>
          )}

          <h3>Feeds into</h3>
          {later.length === 0 ? (
            <p className="muted small">This is the championship game.</p>
          ) : (
            <ul className="path-list">
              {later.map((entry) => (
                <li key={entry.bracketId}>
                  <Link to="/game/$bracketId" params={{ bracketId: String(entry.bracketId) }}>
                    Game {entry.bracketId} · {entry.roundLabel}
                  </Link>
                </li>
              ))}
            </ul>
          )}

          {game.startsAt ? (
            <>
              <h3>Tip-off</h3>
              <p className="muted small">{shortTime(game.startsAt)}</p>
            </>
          ) : null}
        </section>
      </div>
    </article>
  )
}

function TeamBlock({
  game,
  side,
  predictedId
}: {
  game: Game
  side: "a" | "b"
  predictedId: number
}) {
  const team = side === "a" ? game.teamA : game.teamB
  const isProjected = team ? number(team.teamId) === predictedId : false
  const isWinner = team?.isWinner ?? false

  return (
    <div className={`team-block ${isWinner ? "is-winner" : ""}`}>
      <span className="seed-badge">{team?.seed ?? "—"}</span>
      <div>
        <h2>{team?.name || "TBD"}</h2>
        <p className="muted small">
          {isWinner ? "Official winner" : isProjected ? "Projected winner" : "—"}
        </p>
      </div>
    </div>
  )
}
