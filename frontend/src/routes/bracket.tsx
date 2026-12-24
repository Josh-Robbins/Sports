import { createFileRoute, redirect } from "@tanstack/react-router"

type BracketSearch = {
  region?: string
}

export const Route = createFileRoute("/bracket")({
  validateSearch: (search: Record<string, unknown>): BracketSearch => ({
    region: typeof search.region === "string" ? search.region : undefined
  }),
  beforeLoad: ({ search }) => {
    throw redirect({ to: "/board", search: { region: search.region } })
  }
})
