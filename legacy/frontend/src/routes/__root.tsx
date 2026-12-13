/// <reference types="vite/client" />

import "@mantine/core/styles.css"
import "../styles.css"

import type { QueryClient } from "@tanstack/react-query"
import { QueryClientProvider } from "@tanstack/react-query"
import {
  Alert,
  ColorSchemeScript,
  MantineProvider,
  createTheme
} from "@mantine/core"
import {
  HeadContent,
  Outlet,
  Scripts,
  createRootRouteWithContext
} from "@tanstack/react-router"
import type { ReactNode } from "react"

const theme = createTheme({
  primaryColor: "red",
  defaultRadius: "md",
  fontFamily: "\"Segoe UI Variable Text\", \"Segoe UI\", system-ui, sans-serif",
  headings: {
    fontFamily: "\"Bahnschrift\", \"Segoe UI Variable Display\", \"Segoe UI\", sans-serif",
    fontWeight: "700"
  },
  spacing: {
    xs: "0.5rem",
    sm: "0.75rem",
    md: "1rem",
    lg: "1.5rem",
    xl: "2rem"
  },
  components: {
    Button: {
      defaultProps: {
        radius: "md",
        size: "md"
      }
    },
    Paper: {
      defaultProps: {
        radius: "lg"
      }
    },
    Tabs: {
      defaultProps: {
        radius: "md"
      }
    }
  }
})

type RouterContext = {
  queryClient: QueryClient
}

export const Route = createRootRouteWithContext<RouterContext>()({
  ssr: false,
  head: () => ({
    meta: [
      { charSet: "utf-8" },
      { name: "viewport", content: "width=device-width, initial-scale=1" },
      {
        name: "description",
        content: "NCAA plus ESPN tournament control room with live stream health, bracket state, and simulation detail."
      },
      { name: "theme-color", content: "#0c1322" },
      { title: "NCAA + ESPN Bracket Dashboard" }
    ],
    links: [
      { rel: "icon", href: "/dashboard/favicon.svg", type: "image/svg+xml" }
    ]
  }),
  errorComponent: ({ error }) => (
    <RootDocument>
      <MantineProvider theme={theme} defaultColorScheme="dark">
        <div className="app-fallback">
          <Alert color="red" title="Dashboard error" variant="light">
            {error.message}
          </Alert>
        </div>
      </MantineProvider>
    </RootDocument>
  ),
  notFoundComponent: () => (
    <RootDocument>
      <MantineProvider theme={theme} defaultColorScheme="dark">
        <div className="app-fallback">
          <Alert color="red" title="Not found" variant="light">
            The dashboard route could not be found.
          </Alert>
        </div>
      </MantineProvider>
    </RootDocument>
  ),
  component: RootComponent
})

function RootComponent() {
  const { queryClient } = Route.useRouteContext()

  return (
    <RootDocument>
      <QueryClientProvider client={queryClient}>
        <MantineProvider theme={theme} defaultColorScheme="dark">
          <Outlet />
        </MantineProvider>
      </QueryClientProvider>
    </RootDocument>
  )
}

function RootDocument({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <head>
        <ColorSchemeScript defaultColorScheme="dark" />
        <HeadContent />
      </head>
      <body>{children}<Scripts /></body>
    </html>
  )
}
