import { MutationCache, QueryCache, QueryClient } from "@tanstack/react-query"
import { RouterProvider, createRouter } from "@tanstack/react-router"
import { createRoot } from "react-dom/client"

import { liveClient } from "./lib/live"
import { clearSessionData } from "./lib/session"
import {
  isProtectedPath,
  isUnauthenticatedError,
  reportUnauthorized,
  setUnauthorizedHandler
} from "./lib/unauthorized"
import { routeTree } from "./routeTree.gen"
import "./styles.css"

const queryClient = new QueryClient({
  queryCache: new QueryCache({
    onError: (error) => {
      reportUnauthorized(error)
    }
  }),
  mutationCache: new MutationCache({
    onError: (error) => {
      reportUnauthorized(error)
    }
  }),
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      retry: (failureCount, error) => {
        if (isUnauthenticatedError(error)) {
          return false
        }
        return failureCount < 1
      },
      refetchOnWindowFocus: false
    }
  }
})

const router = createRouter({
  routeTree,
  context: { queryClient },
  defaultPreload: "intent"
})

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router
  }
}

let redirecting = false

async function handleUnauthenticated() {
  if (redirecting) {
    return
  }
  redirecting = true
  try {
    liveClient.stop()
    clearSessionData(queryClient)
    if (isProtectedPath(router.state.location.pathname)) {
      await router.navigate({ to: "/login" })
    }
  } catch {
    // The cleared session still makes the route guard send the user to sign in.
  } finally {
    redirecting = false
  }
}

setUnauthorizedHandler(() => {
  void handleUnauthenticated()
})

const root = document.getElementById("root")
if (!root) {
  throw new Error("missing #root")
}

createRoot(root).render(<RouterProvider router={router} />)
