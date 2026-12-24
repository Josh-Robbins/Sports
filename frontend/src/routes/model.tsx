import { createFileRoute } from "@tanstack/react-router"
import { useQuery, useQueryClient } from "@tanstack/react-query"

import { SessionExpired } from "../components/SessionExpired"
import type { Board } from "../gen/live/v1/domain_pb"
import { boardClient } from "../lib/client"
import { ago, dec, number, pct1 } from "../lib/format"
import { requireAccount } from "../lib/session"
import { isUnauthenticatedError } from "../lib/unauthorized"

export const Route = createFileRoute("/model")({
  beforeLoad: async ({ context }) => {
    await requireAccount(context.queryClient)
  },
  component: ModelPage
})

function ModelPage() {
  const queryClient = useQueryClient()
  const board = queryClient.getQueryData<Board>(["board"])
  const revision = board ? number(board.revision) : 0

  const summaryQuery = useQuery({
    queryKey: ["model-summary", revision],
    queryFn: async () => {
      const response = await boardClient.getModelSummary({})
      return response.summary
    },
    staleTime: Number.POSITIVE_INFINITY
  })

  const summary = summaryQuery.data

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <p className="eyebrow">Season {summary?.season ?? "—"}</p>
          <h1>Model</h1>
          <p className="lede">
            Every number here comes from a prediction stored before the game started. Nothing is
            tuned on the games it is graded on.
          </p>
        </div>
        <div className="model-version">
          <span className="muted small">Version</span>
          <strong>{summary?.modelVersion || "not run"}</strong>
          <span className="muted small">{summary?.lastRunAt ? ago(summary.lastRunAt) : ""}</span>
        </div>
      </header>

      {summaryQuery.isPending ? (
        <div className="panel">
          <div className="skeleton-line" />
        </div>
      ) : isUnauthenticatedError(summaryQuery.error) ? (
        <SessionExpired />
      ) : !summary || summary.evaluatedGames === 0 ? (
        <>
          <section className="panel empty">
            <h2>No graded games yet</h2>
            <p className="muted">
              The model has not been graded on a finished game. Predictions are stored before
              tip-off, and the first metric appears after a game ends and the source reports the
              result.
            </p>
          </section>
          <RunsTable runs={summary?.recentRuns ?? []} />
        </>
      ) : (
        <>
          <section className="metrics metrics-wide" aria-label="Model metrics">
            <Metric label="Graded games" value={String(summary.evaluatedGames)} foot="finished games with a pregame call" />
            <Metric label="Correct picks" value={String(summary.correctPicks)} foot={pct1(summary.accuracy)} />
            <Metric label="Brier" value={dec(summary.brier)} foot="coin flip = 0.250" />
            <Metric label="Log loss" value={dec(summary.logLoss)} foot="lower is better" />
            <Metric label="Baseline Brier" value={dec(summary.baselineBrier)} foot="for comparison" />
          </section>

          <div className="detail-grid">
            <section className="panel">
              <h2>By round</h2>
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Round</th>
                      <th>Games</th>
                      <th>Correct</th>
                      <th>Brier</th>
                      <th>Log loss</th>
                    </tr>
                  </thead>
                  <tbody>
                    {summary.rounds.map((round) => (
                      <tr key={round.roundNumber}>
                        <td>{round.label}</td>
                        <td>{round.games}</td>
                        <td>{round.correct}</td>
                        <td>{dec(round.brier)}</td>
                        <td>{dec(round.logLoss)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="panel">
              <h2>Calibration</h2>
              {summary.calibration.length === 0 ? (
                <p className="muted small">No buckets yet.</p>
              ) : (
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Confidence</th>
                        <th>Games</th>
                        <th>Predicted</th>
                        <th>Observed</th>
                      </tr>
                    </thead>
                    <tbody>
                      {summary.calibration.map((bucket) => (
                        <tr key={bucket.label}>
                          <td>{bucket.label}</td>
                          <td>{bucket.games}</td>
                          <td>{pct1(bucket.predicted)}</td>
                          <td>{pct1(bucket.observed)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </div>

          <RunsTable runs={summary.recentRuns} />
        </>
      )}
    </div>
  )
}

function RunsTable({
  runs
}: {
  runs: { id: bigint; startedAt: string; outcome: string; modelVersion: string; predictions: number }[]
}) {
  return (
    <section className="panel">
      <h2>Runs</h2>
      {runs.length === 0 ? (
        <p className="muted small">No runs yet. Press run model in Ops.</p>
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>Started</th>
                <th>Outcome</th>
                <th>Version</th>
                <th>Predictions</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((run) => (
                <tr key={String(run.id)}>
                  <td>{ago(run.startedAt)}</td>
                  <td>{run.outcome}</td>
                  <td>{run.modelVersion}</td>
                  <td>{run.predictions}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

function Metric({ label, value, foot }: { label: string; value: string; foot: string }) {
  return (
    <div className="metric">
      <span>{label}</span>
      <strong>{value}</strong>
      <small>{foot}</small>
    </div>
  )
}
