import { createFileRoute } from "@tanstack/react-router"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { ConnectError } from "@connectrpc/connect"
import { useState } from "react"

import { authClient, opsClient, writeOptions } from "../lib/client"
import { ago, shortTime } from "../lib/format"
import { sessionQueryOptions, useSession, useSignOut } from "../lib/session"

export const Route = createFileRoute("/ops")({
  component: OpsPage
})

const INGEST_SOURCES = [
  { value: "all", label: "All sources" },
  { value: "ncaa-bracket", label: "NCAA bracket" },
  { value: "ncaa-stats", label: "NCAA stats" },
  { value: "espn-news", label: "ESPN news" }
] as const

type IngestSource = (typeof INGEST_SOURCES)[number]["value"]

function OpsPage() {
  const queryClient = useQueryClient()
  const [password, setPassword] = useState("")
  const [message, setMessage] = useState("")
  const [messageIsError, setMessageIsError] = useState(false)
  const [source, setSource] = useState<IngestSource>("all")

  const sessionQuery = useSession()
  const operator = sessionQuery.data?.operator ?? false
  const operatorConfigured = sessionQuery.data?.operatorConfigured !== false
  const signOut = useSignOut()

  const opsQuery = useQuery({
    queryKey: ["ops"],
    queryFn: async () => (await opsClient.getOpsState({})).state,
    enabled: operator,
    staleTime: 15_000
  })

  const login = useMutation({
    mutationFn: async () => (await authClient.login({ password }, writeOptions)).session,
    onSuccess: async (session) => {
      setPassword("")
      setMessage("")
      setMessageIsError(false)
      queryClient.setQueryData(sessionQueryOptions.queryKey, session)
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["session"] }),
        queryClient.invalidateQueries({ queryKey: ["ops"] })
      ])
    },
    onError: (error) => {
      setMessage(error instanceof ConnectError ? error.rawMessage : "Login failed.")
      setMessageIsError(true)
    }
  })

  const trigger = useMutation({
    mutationFn: async (
      input: { kind: "ingest"; source: IngestSource } | { kind: "model" }
    ) => {
      const response =
        input.kind === "ingest"
          ? await opsClient.triggerIngest({ source: input.source }, writeOptions)
          : await opsClient.triggerModel({}, writeOptions)
      return response.job
    },
    onSuccess: async (job) => {
      setMessage(`Job ${job?.id} queued (${job?.kind}).`)
      setMessageIsError(false)
      await queryClient.invalidateQueries({ queryKey: ["ops"] })
    },
    onError: (error) => {
      setMessage(error instanceof ConnectError ? error.rawMessage : "Command failed.")
      setMessageIsError(true)
    }
  })

  const state = opsQuery.data

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <p className="eyebrow">
            {state?.season ? `Season ${state.season}` : "Operator access"}
          </p>
          <h1>Operations</h1>
          <p className="lede">
            The worker listens for a job notification. Nothing polls. The schedule asks a source
            again only when its adaptive timer is due.
          </p>
        </div>
        {state ? (
          <div className="ops-status">
            <span className={`pill ${state.workerOnline ? "pill-live" : "pill-scheduled"}`}>
              {state.workerOnline ? "Worker online" : "Worker idle"}
            </span>
            <span className="muted small">Next check {shortTime(state.nextCheckAt)}</span>
            <button
              className="button ghost"
              onClick={() => queryClient.invalidateQueries({ queryKey: ["ops"] })}
            >
              Refresh
            </button>
          </div>
        ) : null}
      </header>

      <section className="panel auth-panel">
        {sessionQuery.isPending ? (
          <p className="muted">Checking session…</p>
        ) : operator ? (
          <div className="row">
            <span>
              Signed in as <strong>operator</strong>. Session ends{" "}
              {sessionQuery.data?.expiresAt ? shortTime(sessionQuery.data.expiresAt) : "later"}.
            </span>
            <div className="row-actions">
              <select
                className="source-select"
                aria-label="Source"
                value={source}
                onChange={(event) => setSource(event.target.value as IngestSource)}
              >
                {INGEST_SOURCES.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
              <button
                className="button"
                onClick={() => trigger.mutate({ kind: "ingest", source })}
                disabled={trigger.isPending}
              >
                Sync source
              </button>
              <button
                className="button"
                onClick={() => trigger.mutate({ kind: "model" })}
                disabled={trigger.isPending}
              >
                Run model
              </button>
              <button
                className="button ghost"
                onClick={() => signOut.mutate()}
                disabled={signOut.isPending}
              >
                Sign out
              </button>
            </div>
          </div>
        ) : (
          <form
            className="row"
            onSubmit={(event) => {
              event.preventDefault()
              login.mutate()
            }}
          >
            <label className="field">
              <span>Operator password</span>
              <input
                type="password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                autoComplete="current-password"
                required
              />
            </label>
            <button className="button" type="submit" disabled={login.isPending}>
              Sign in
            </button>
            {!operatorConfigured ? (
              <p className="muted small">
                Set <code>LIVE_OPERATOR_PASSWORD</code> on the server to enable this form.
              </p>
            ) : null}
          </form>
        )}
        {message ? (
          <p className={`notice${messageIsError ? " notice-error" : ""}`} role={messageIsError ? "alert" : undefined}>
            {message}
          </p>
        ) : null}
      </section>

      {operator ? (
        <>
      <section className="panel">
        <h2>Jobs</h2>
        {state?.jobs.length ? (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Kind</th>
                  <th>Status</th>
                  <th>Attempts</th>
                  <th>Created</th>
                  <th className="col-error">Error</th>
                </tr>
              </thead>
              <tbody>
                {state.jobs.map((job) => (
                  <tr key={String(job.id)}>
                    <td>{String(job.id)}</td>
                    <td>{job.kind}</td>
                    <td>
                      <span className={`pill pill-${job.status === "failed" ? "live" : "scheduled"}`}>
                        {job.status}
                      </span>
                    </td>
                    <td>{job.attempts}</td>
                    <td>{ago(job.createdAt)}</td>
                    <td className="error-cell">{job.error}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="muted small">No jobs yet.</p>
        )}
      </section>

      <div className="detail-grid">
        <section className="panel">
          <h2>Runs</h2>
          {state?.runs.length ? (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Kind</th>
                    <th>Source</th>
                    <th>Outcome</th>
                    <th>Started</th>
                  </tr>
                </thead>
                <tbody>
                  {state.runs.map((run) => (
                    <tr key={`${run.kind}-${run.id}`}>
                      <td>{run.kind}</td>
                      <td>{run.source}</td>
                      <td>{run.outcome}</td>
                      <td>{ago(run.startedAt)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="muted small">No runs recorded.</p>
          )}
        </section>

        <section className="panel">
          <h2>Sources</h2>
          {state?.sources.length ? (
            <div className="table-wrap">
              <table className="table table-sources">
                <thead>
                  <tr>
                    <th>Source</th>
                    <th>Last</th>
                    <th>Next</th>
                    <th>Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {state.sources.map((source) => (
                    <tr key={source.source}>
                      <td>{source.source}</td>
                      <td>{source.lastOutcome || "—"}</td>
                      <td>{shortTime(source.nextCheckAt)}</td>
                      <td>{source.reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="muted small">No source schedule.</p>
          )}
        </section>
      </div>

      <section className="panel">
        <h2>Snapshots</h2>
        {state?.snapshots.length ? (
          <div className="table-wrap">
            <table className="table table-snapshots">
              <thead>
                <tr>
                  <th>Source</th>
                  <th>Fetched</th>
                  <th>Bytes</th>
                  <th>Changed</th>
                  <th>Checksum</th>
                </tr>
              </thead>
              <tbody>
                {state.snapshots.map((snapshot) => (
                  <tr key={String(snapshot.id)}>
                    <td>{snapshot.source}</td>
                    <td>{ago(snapshot.fetchedAt)}</td>
                    <td>{snapshot.bytes}</td>
                    <td>{snapshot.changed ? "yes" : "no"}</td>
                    <td className="mono">{snapshot.checksum.slice(0, 12)}…</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="muted small">No snapshots yet.</p>
        )}
      </section>
        </>
      ) : null}
    </div>
  )
}
