import {
  Link,
  Outlet,
  createRootRouteWithContext
} from "@tanstack/react-router"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { useEffect, useState } from "react"

import { liveClient, type LiveStatus } from "../lib/live"

type RouterContext = {
  queryClient: QueryClient
}

export const Route = createRootRouteWithContext<RouterContext>()({
  component: RootComponent,
  notFoundComponent: () => (
    <Layout status="offline">
      <section className="panel">
        <h1>Page not found</h1>
        <p className="muted">That route does not exist.</p>
        <Link to="/" className="button">
          Back to the board
        </Link>
      </section>
    </Layout>
  )
})

function RootComponent() {
  const { queryClient } = Route.useRouteContext()
  const [status, setStatus] = useState<LiveStatus>(liveClient.getStatus())

  useEffect(() => {
    const offStatus = liveClient.onStatus(setStatus)
    const offBoard = liveClient.onBoard((board) => {
      queryClient.setQueryData(["board"], board)
    })
    void liveClient.start()
    return () => {
      offStatus()
      offBoard()
    }
  }, [queryClient])

  return (
    <QueryClientProvider client={queryClient}>
      <Layout status={status}>
        <Outlet />
      </Layout>
    </QueryClientProvider>
  )
}

const statusLabel: Record<LiveStatus, string> = {
  connecting: "Connecting",
  live: "Live",
  recovering: "Recovering",
  offline: "Offline"
}

function Layout({ status, children }: { status: LiveStatus; children: React.ReactNode }) {
  return (
    <div className="shell">
      <a className="skip" href="#main">
        Skip to content
      </a>
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            ⌗
          </span>
          <span>
            <strong>Live Sports Board</strong>
            <small>NCAA bracket · honest projections</small>
          </span>
        </div>

        <nav className="nav" aria-label="Main">
          <Link to="/" activeOptions={{ exact: true }}>
            Board
          </Link>
          <Link to="/news">News</Link>
          <Link to="/model">Model</Link>
          <Link to="/ops">Ops</Link>
        </nav>

        <span className={`live-status live-${status}`} title={`Stream ${statusLabel[status]}`}>
          <span className="dot" aria-hidden="true" />
          {statusLabel[status]}
        </span>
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
