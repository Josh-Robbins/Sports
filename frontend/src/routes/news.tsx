import { createFileRoute } from "@tanstack/react-router"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { useMemo, useState } from "react"

import { SessionExpired } from "../components/SessionExpired"
import type { NewsItem } from "../gen/live/v1/domain_pb"
import { boardClient } from "../lib/client"
import { ago, shortTime } from "../lib/format"
import { requireAccount } from "../lib/session"
import { isUnauthenticatedError } from "../lib/unauthorized"

export const Route = createFileRoute("/news")({
  beforeLoad: async ({ context }) => {
    await requireAccount(context.queryClient)
  },
  component: NewsPage
})

type ToneFilter = "all" | "positive" | "negative"

function NewsPage() {
  const queryClient = useQueryClient()
  const [tone, setTone] = useState<ToneFilter>("all")
  const newsQuery = useQuery({
    queryKey: ["news"],
    queryFn: async () => (await boardClient.getNews({ limit: 40 })).items,
    staleTime: 5 * 60 * 1000,
    refetchOnWindowFocus: false
  })

  const items = newsQuery.data ?? []
  const filtered = items.filter((item) => {
    if (tone === "all") return true
    return item.sentimentLabel === tone
  })
  const moods = useMemo(() => teamMoods(items), [items])
  const lastUpdated = newsQuery.dataUpdatedAt
    ? new Date(newsQuery.dataUpdatedAt).toISOString()
    : ""

  return (
    <div className="page news-page">
      <header className="page-head">
        <div>
          <p className="eyebrow">ESPN headlines · Headline tone</p>
          <h1>News &amp; mood</h1>
          <p className="lede">
            The latest college basketball stories. Tone is a word-list score from the headline and
            summary, not a poll of fans and not a claim about a team's locker room.
          </p>
        </div>
        <div className="news-head__side">
          <span className="muted small">
            {lastUpdated ? `Loaded ${ago(lastUpdated)}` : "Not loaded"}
          </span>
          <button
            className="button ghost"
            type="button"
            onClick={() => queryClient.invalidateQueries({ queryKey: ["news"] })}
            disabled={newsQuery.isFetching}
          >
            {newsQuery.isFetching ? "Refreshing…" : "Refresh"}
          </button>
        </div>
      </header>

      {newsQuery.isPending ? (
        <section className="panel">
          <div className="skeleton-line" />
          <div className="skeleton-line short" />
        </section>
      ) : newsQuery.isError ? (
        isUnauthenticatedError(newsQuery.error) ? (
          <SessionExpired />
        ) : (
          <section className="panel empty">
            <h2>News is not available</h2>
            <p className="muted">
              The feed could not be read. Check the worker and the news job in Ops.
            </p>
          </section>
        )
      ) : items.length === 0 ? (
        <section className="panel empty">
          <h2>No headlines yet</h2>
          <p className="muted">
            The worker adds ESPN headlines on its schedule. To load the first batch now, run{" "}
            <code>uv run --project worker python -m live_worker news-once</code>.
          </p>
        </section>
      ) : (
        <div className="news-layout">
          <section className="news-feed" aria-label="News headlines">
            <div className="news-filter" role="tablist" aria-label="Headline tone">
              {(["all", "positive", "negative"] as const).map((value) => (
                <button
                  key={value}
                  role="tab"
                  aria-selected={tone === value}
                  className={tone === value ? "tab tab-active" : "tab"}
                  onClick={() => setTone(value)}
                >
                  {value === "all" ? "All" : value === "positive" ? "Positive" : "Negative"}
                </button>
              ))}
              <span className="news-filter__count">{filtered.length} stories</span>
            </div>

            {filtered.map((item) => (
              <NewsCard key={item.id} item={item} />
            ))}
            {filtered.length === 0 ? (
              <p className="muted pad">No stories with that tone in the current feed.</p>
            ) : null}
          </section>

          <aside className="news-side">
            <section className="panel news-mood">
              <p className="eyebrow">Team mood</p>
              <h2>Headline tone</h2>
              <p className="muted small">
                Averaged over the current feed. Teams need at least two stories.
              </p>
              <div className="mood-list">
                {moods.map((mood) => (
                  <div key={mood.team} className="mood-row">
                    <div className="mood-row__head">
                      <span>{mood.team}</span>
                      <strong className={`tone-${toneOf(mood.average)}`}>
                        {mood.average > 0 ? "+" : ""}
                        {mood.average.toFixed(2)}
                      </strong>
                    </div>
                    <div className="mood-bar" aria-hidden="true">
                      <span
                        className={`mood-bar__fill tone-bg-${toneOf(mood.average)}`}
                        style={{ width: `${Math.round(((mood.average + 1) / 2) * 100)}%` }}
                      />
                    </div>
                    <small>{mood.count} stories</small>
                  </div>
                ))}
                {moods.length === 0 ? (
                  <p className="muted small">No team appears twice in the current feed.</p>
                ) : null}
              </div>
            </section>

            <section className="panel news-note">
              <h3>How tone works</h3>
              <p>
                Each story gets a sentiment score from -1 to +1. Positive words and a positive
                result push it up. Negative words push it down. The score is useful for scanning a
                feed. It cannot hear a coach, a player or a crowd.
              </p>
            </section>
          </aside>
        </div>
      )}
    </div>
  )
}

function NewsCard({ item }: { item: NewsItem }) {
  const tone = item.sentimentLabel || toneOf(item.sentiment)
  return (
    <article className={`news-card tone-border-${tone}`}>
      <div className="news-card__top">
        <span className="news-card__source">
          {item.source.toUpperCase()} · {item.publishedAt ? ago(item.publishedAt) : "just in"}
        </span>
        <span className={`tone-pill tone-pill--${tone}`}>
          {tone} {item.sentiment > 0 ? "+" : ""}{item.sentiment.toFixed(2)}
        </span>
      </div>
      <h2>
        {item.url ? (
          <a href={item.url} target="_blank" rel="noreferrer">
            {item.headline}
          </a>
        ) : (
          item.headline
        )}
      </h2>
      {item.summary && item.summary !== item.headline ? (
        <p className="news-card__summary">{item.summary}</p>
      ) : null}
      <div className="news-card__foot">
        <div className="news-card__teams">
          {item.teams.map((team) => (
            <span key={team} className="team-chip">{team}</span>
          ))}
        </div>
        {item.publishedAt ? (
          <span className="muted small">{shortTime(item.publishedAt)}</span>
        ) : null}
      </div>
    </article>
  )
}

function toneOf(score: number): "positive" | "negative" | "neutral" {
  if (score >= 0.05) return "positive"
  if (score <= -0.05) return "negative"
  return "neutral"
}

function teamMoods(items: NewsItem[]) {
  const map = new Map<string, { total: number; count: number }>()
  for (const item of items) {
    for (const team of item.teams) {
      const current = map.get(team) ?? { total: 0, count: 0 }
      current.total += item.sentiment
      current.count += 1
      map.set(team, current)
    }
  }
  return [...map.entries()]
    .map(([team, value]) => ({ team, count: value.count, average: value.total / value.count }))
    .filter((entry) => entry.count >= 2)
    .sort((left, right) => right.count - left.count || right.average - left.average)
    .slice(0, 10)
}
