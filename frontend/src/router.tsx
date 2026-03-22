import { createRouter } from "@tanstack/react-router"

import { createQueryClient } from "./lib/query-client"
import { routeTree } from "./routeTree.gen"

const queryClient = createQueryClient()

export function getRouter() {
  return createRouter({
    routeTree,
    defaultPreload: "intent",
    defaultPreloadStaleTime: 30_000,
    scrollRestoration: true,
    context: {
      queryClient
    }
  })
}

declare module "@tanstack/react-router" {
  interface Register {
    router: ReturnType<typeof getRouter>
  }
}
