import {
  Link,
  Outlet,
  createRootRouteWithContext,
  useLocation,
  useNavigate
} from "@tanstack/react-router"
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query"
import { useEffect, useState } from "react"

import type { Session } from "../gen/live/v1/domain_pb"
import { liveClient, type LiveStatus } from "../lib/live"
import { isSignedIn, sessionLabel, sessionQueryOptions, useSignOut } from "../lib/session"
import { isProtectedPath } from "../lib/unauthorized"

type RouterContext = {
  queryClient: QueryClient
}

export const Route = createRootRouteWithContext<RouterContext>()({
  component: RootComponent,
  notFoundComponent: NotFound
})

function RootComponent() {
  const { queryClient } = Route.useRouteContext()
  return (
    <QueryClientProvider client={queryClient}>
      <RootShell queryClient={queryClient} />
    </QueryClientProvider>
  )
}

function RootShell({ queryClient }: { queryClient: QueryClient }) {
  const sessionQuery = useQuery(sessionQueryOptions)
  const session = sessionQuery.data
  const signedIn = isSignedIn(session)
  const [status, setStatus] = useState<LiveStatus>(liveClient.getStatus())
  const signOut = useSignOut()
  const navigate = useNavigate()
  const location = useLocation()
  const onProtected = isProtectedPath(location.pathname)

  // The session check also runs on a timer and on window focus. If the cookie
  // has expired, leave the protected page for the sign-in form.
  useEffect(() => {
    if (!sessionQuery.isSuccess || signedIn || !onProtected || signOut.isPending) {
      return
    }
    void navigate({ to: "/login" })
  }, [navigate, onProtected, sessionQuery.isSuccess, signOut.isPending, signedIn])

  useEffect(() => {
    if (!signedIn) {
      liveClient.stop()
      setStatus(liveClient.getStatus())
      return
    }
    const offStatus = liveClient.onStatus(setStatus)
    const offBoard = liveClient.onBoard((board) => {
      queryClient.setQueryData(["board"], board)
    })
    void liveClient.start()
    return () => {
      offStatus()
      offBoard()
    }
  }, [queryClient, signedIn])

  return (
    <Layout
      status={status}
      signedIn={signedIn}
      session={session}
      signingOut={signOut.isPending}
      onSignOut={() => signOut.mutate()}
    >
      <Outlet />
    </Layout>
  )
}

const statusLabel: Record<LiveStatus, string> = {
  connecting: "Connecting",
  live: "Live",
  recovering: "Recovering",
  offline: "Offline"
}

function Layout({
  status,
  signedIn,
  session,
  signingOut,
  onSignOut,
  children
}: {
  status: LiveStatus
  signedIn: boolean
  session?: Session
  signingOut: boolean
  onSignOut: () => void
  children: React.ReactNode
}) {
  const label = sessionLabel(session)
  return (
    <div className="shell">
      <a className="skip" href="#main">
        Skip to content
      </a>
      <header className="topbar">
        <Link to={signedIn ? "/board" : "/"} className="brand">
          <span className="brand-mark" aria-hidden="true">
            ⌗
          </span>
          <span>
            <strong>Live Sports Board</strong>
            <small>NCAA bracket · honest projections</small>
          </span>
        </Link>

        {signedIn ? (
          <>
            <nav className="nav" aria-label="Main">
              <Link to="/board">Board</Link>
              <Link to="/news">News</Link>
              <Link to="/model">Model</Link>
              <Link to="/ops">Ops</Link>
            </nav>
            <div className="nav-account">
              <span
                className={`live-status live-${status}`}
                title={`Stream ${statusLabel[status]}`}
              >
                <span className="dot" aria-hidden="true" />
                {statusLabel[status]}
              </span>
              <span className="nav-user" title={session?.email || label}>
                {label}
              </span>
              <button
                type="button"
                className="nav-signout"
                onClick={onSignOut}
                disabled={signingOut}
              >
                {signingOut ? "Signing out…" : "Sign out"}
              </button>
            </div>
          </>
        ) : (
          <nav className="nav nav--public" aria-label="Account">
            <Link to="/login">Sign in</Link>
            <Link to="/register" className="nav-cta">
              Create account
            </Link>
          </nav>
        )}
      </header>

      <main id="main" className="main">
        {children}
      </main>

      <footer className="footer">
        <span>Official results come from the NCAA feed.</span>
        <span>Projections are model output, not official data.</span>
      </footer>
    </div>
  )
}

function NotFound() {
  return (
    <div className="shell">
      <main id="main" className="main">
        <section className="panel">
          <p className="eyebrow">404</p>
          <h1>Page not found</h1>
          <p className="muted">That route does not exist.</p>
          <p>
            <Link to="/" className="button">
              Back to the front page
            </Link>
          </p>
        </section>
      </main>
    </div>
  )
}
