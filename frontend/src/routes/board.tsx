import { createFileRoute, Link, useNavigate } from "@tanstack/react-router"
import { useQuery } from "@tanstack/react-query"
import { type CSSProperties, useMemo } from "react"

import { BracketTree } from "../components/BracketTree"
import { PickCard } from "../components/PickCard"
import { SessionExpired } from "../components/SessionExpired"
import { StatusPill } from "../components/StatusPill"
import type { Board, GameTeam } from "../gen/live/v1/domain_pb"
import {
  type BracketGameView,
  type BuiltBracket,
  type PickMap,
  type Side,
  isPregamePick,
  pickProbability,
  winProbability
} from "../lib/bracket"
import { boardClient } from "../lib/client"
import { ago, number, pct1, shortTime } from "../lib/format"
import { requireAccount } from "../lib/session"
import { isUnauthenticatedError } from "../lib/unauthorized"
import { useMyBracket, type BracketSyncState } from "../lib/useMyBracket"

type BoardSearch = {
  region?: string
}

type RegionSummary = {
  name: string
  label: string
  code: string
  slug: string
  games: number
  final: number
  live: number
  picks: number
  topSeed: string
  accent: string
}

const REGION_ACCENTS: Record<string, string> = {
  East: "#5aa9ff",
  West: "#f4c56b",
  South: "#5fe3d2",
  Midwest: "#a78bfa",
  Finals: "#f2eee4"
}

const SEED_COLORS: Record<string, string> = {
  gold: "#f4c56b",
  blue: "#7db7ff",
  teal: "#5fe3d2",
  red: "#a78bfa",
  unknown: "#8ea3c6"
}

export const Route = createFileRoute("/board")({
  validateSearch: (search: Record<string, unknown>): BoardSearch => ({
    region: typeof search.region === "string" ? search.region : undefined
  }),
  beforeLoad: async ({ context }) => {
    await requireAccount(context.queryClient)
  },
  component: BoardPage
})

function BoardPage() {
  const navigate = useNavigate({ from: Route.fullPath })
  const { region: selectedRegion } = Route.useSearch()
  const boardQuery = useQuery({
    queryKey: ["board"],
    queryFn: async () => (await boardClient.getBoard({})).board,
    staleTime: Number.POSITIVE_INFINITY
  })
  const board = boardQuery.data
  const my = useMyBracket(board)
  const regions = board?.regions ?? []

  const activeRegion = useMemo(() => {
    if (regions.length === 0) return undefined
    return regions.find((entry) => entry.name === selectedRegion) ?? regions[0]
  }, [regions, selectedRegion])

  const rounds = useMemo(
    () => (selectedRegion === "Finals" ? board?.finals ?? [] : activeRegion?.rounds ?? []),
    [activeRegion, board, selectedRegion]
  )
  const summaries = useMemo(
    () => (board ? buildRegionSummaries(board, my.picks) : []),
    [board, my.picks]
  )
  const activeSummary = useMemo(
    () =>
      summaries.find(
        (summary) =>
          summary.name === (selectedRegion === "Finals" ? "Finals" : activeRegion?.name)
      ) ?? summaries[0],
    [activeRegion, selectedRegion, summaries]
  )
  const featured = useMemo(() => featuredGame(my.bracket), [my.bracket])
  const path = useMemo(() => championPath(my.bracket, my.champion), [my.bracket, my.champion])
  const bracketGameCount = rounds.reduce((total, round) => total + round.games.length, 0)

  if (boardQuery.isPending) {
    return <Skeleton />
  }

  if (isUnauthenticatedError(boardQuery.error)) {
    return <SessionExpired />
  }

  if (!board || board.gameCount === 0) {
    return (
      <section className="panel empty">
        <h1>No tournament loaded</h1>
        <p className="muted">
          The board is empty. An operator can start an ingest from the Ops page. A local seed also
          works: <code>go run ./cmd/seed -season 2026</code>.
        </p>
      </section>
    )
  }

  if (!my.bracket || !my.stored || !my.score) {
    return <Skeleton />
  }

  const bracket = my.bracket
  const score = my.score
  const accent = activeSummary?.accent ?? "#5aa9ff"
  const activePicks = activeSummary?.picks ?? 0
  const activeGames = activeSummary?.games ?? 0
  const bracketTitle =
    activeSummary?.name === "Finals"
      ? "Final Four"
      : `${activeSummary?.label ?? "Region"} quadrant`

  const winnerOf = my.winnerOf
  const teamsOf = my.teamsOf

  return (
    <div className="page arena-page">
      <section className="arena-hero">
        <span className="arena-hero__year" aria-hidden="true">
          {board.season}
        </span>
        <div className="arena-hero__copy">
          <p className="eyebrow">NCAA tournament · Season {board.season}</p>
          <h1>
            Own the <span>bracket.</span>
          </h1>
          <p className="arena-hero__lede">
            Pick every game. Watch the field move. Run 10,000 futures before the next tip.
          </p>
          <div className="arena-chips">
            <span className="arena-chip arena-chip--live">
              <i className="arena-chip__dot" aria-hidden="true" />
              {board.liveCount} live
            </span>
            <span className="arena-chip">{board.finalCount} final</span>
            <span className="arena-chip">{board.gameCount} games</span>
          </div>
        </div>

        <YourCard
          score={{
            points: score.points,
            possible: score.potential,
            correct: score.correct,
            graded: score.graded,
            late: score.uncounted,
            picks: my.picksMade,
            total: my.totalGames
          }}
          champion={my.champion}
          titlePath={my.titlePath}
          syncState={my.syncState}
        />

        <FeaturedGame view={featured} pick={featured ? my.picks[featured.game.bracketId] : undefined} />
      </section>

      <section className="region-deck" role="tablist" aria-label="Region">
        {summaries.map((summary) => {
          const active = summary.name === activeSummary?.name
          const progress = summary.games > 0 ? Math.round((summary.final / summary.games) * 100) : 0
          return (
            <button
              key={summary.name}
              type="button"
              role="tab"
              aria-label={summary.name}
              aria-selected={active}
              aria-controls="bracket-board"
              className={`region-tile${active ? " is-active" : ""}`}
              style={{ "--tile-accent": summary.accent } as CSSProperties}
              onClick={() => navigate({ search: { region: summary.name } })}
            >
              <span className="region-tile__watermark" aria-hidden="true">
                {summary.code}
              </span>
              <span className="region-tile__code">{summary.code}</span>
              <span className="region-tile__name">{summary.label}</span>
              <span className="region-tile__seed">{summary.topSeed}</span>
              <span className="region-tile__meta">
                {summary.final}/{summary.games} final · {summary.picks} picks
              </span>
              {summary.live > 0 ? (
                <span className="region-tile__live">
                  <i aria-hidden="true" /> {summary.live} live
                </span>
              ) : null}
              <span className="region-tile__bar" aria-hidden="true">
                <span style={{ width: `${progress}%` }} />
              </span>
            </button>
          )
        })}
      </section>

      <section
        className="bracket-shell arena-bracket"
        id="bracket-board"
        style={{ "--region-accent": accent } as CSSProperties}
        aria-label="Tournament bracket and your picks"
      >
        <span className="bracket-watermark" aria-hidden="true">
          {activeSummary?.code ?? "E"}
        </span>
        <header className="bracket-head">
          <div className="bracket-head__id">
            <span className="region-stamp" aria-hidden="true">
              {activeSummary?.code ?? "E"}
            </span>
            <div>
              <p className="eyebrow">Your bracket board</p>
              <h2>{bracketTitle}</h2>
            </div>
          </div>
          <div className="bracket-head__legend">
            <span>
              <i className="legend-dot legend-dot--solid" aria-hidden="true" /> Your path
            </span>
            <span>
              <i className="legend-dot legend-dot--dash" aria-hidden="true" /> Path ended
            </span>
          </div>
          <div className="bracket-head__actions">
            <span className="bracket-head__count">{bracketGameCount} games</span>
            <button className="bracket-action" type="button" onClick={my.handleFillModel}>
              Model picks
            </button>
            <button className="bracket-action" type="button" onClick={my.handleClear}>
              Clear
            </button>
          </div>
        </header>

        <div className="bracket-intro">
          <p>
            Click a team to make your pick. Solid lines follow your winners; dashed lines end a
            path. Each team carries its model win probability.
          </p>
          <div className="bracket-progress-wrap">
            <span className="bracket-progress__label">
              {activePicks}/{activeGames} picks
            </span>
            <div
              className="bracket-progress"
              aria-label={`${activePicks} of ${activeGames} games picked`}
            >
              <span style={{ width: `${activeGames > 0 ? (activePicks / activeGames) * 100 : 0}%` }} />
            </div>
          </div>
        </div>

        {rounds.length === 0 ? (
          <p className="bracket-empty">
            {selectedRegion === "Finals"
              ? "The Final Four fills after the regional finals."
              : "No games in this region yet."}
          </p>
        ) : (
          <BracketTree
            rounds={rounds}
            winnerOf={winnerOf}
            teamsOf={teamsOf}
            renderGame={(game) => {
              const view = bracket.games.get(game.bracketId)
              if (!view) {
                return null
              }
              return (
                <PickCard
                  view={view}
                  pick={my.picks[game.bracketId]}
                  onPick={my.handlePick}
                />
              )
            }}
          />
        )}
      </section>

      <PathStrip path={path} champion={my.champion} titlePath={my.titlePath} picks={my.picks} />

      <OddsLab
        board={board}
        simulation={my.simulation}
        simulating={my.simulating}
        onRun={my.handleSimulate}
        champion={my.champion}
        titlePath={my.titlePath}
        score={score}
        picksMade={my.picksMade}
        totalGames={my.totalGames}
      />

      <p className="arena-footnote">
        Picks sync to your account when you sign in, and this browser keeps a copy as a fallback.
        They count only when saved before tip-off; a pick made after the start stays visible but
        is not scored.
      </p>
    </div>
  )
}

function syncLabel(state: BracketSyncState): string {
  if (state === "synced") return "SYNCED"
  if (state === "syncing") return "SYNCING"
  if (state === "error") return "LOCAL ONLY"
  return "LOCAL"
}

function YourCard({
  score,
  champion,
  titlePath,
  syncState
}: {
  score: {
    points: number
    possible: number
    correct: number
    graded: number
    late: number
    picks: number
    total: number
  }
  champion?: Side
  titlePath: number | null
  syncState: BracketSyncState
}) {
  const progress = score.total > 0 ? (score.picks / score.total) * 100 : 0
  return (
    <aside className="arena-card" aria-label="Your bracket card">
      <div className="arena-card__top">
        <span className="eyebrow">Your card</span>
        <span
          className="arena-card__local"
          title={
            syncState === "error"
              ? "The server could not be reached. Your picks stay in this browser and will retry."
              : syncState === "synced"
                ? "Saved to your account."
                : "Saved in this browser."
          }
        >
          {syncLabel(syncState)}
        </span>
      </div>
      <div className="arena-card__score">
        <strong>{score.points}</strong>
        <div>
          <span>points</span>
          <small>
            {score.graded > 0
              ? `${score.correct} correct of ${score.graded} graded`
              : "No graded picks yet"}
          </small>
        </div>
      </div>
      <div className="arena-card__grid">
        <div>
          <span>Possible</span>
          <strong>+{score.possible}</strong>
        </div>
        <div>
          <span>Picks</span>
          <strong>
            {score.picks}/{score.total}
          </strong>
        </div>
        <div>
          <span>Path</span>
          <strong>{titlePath === null ? "—" : pct1(titlePath)}</strong>
        </div>
      </div>
      <div className="arena-card__champion">
        <span>Your champion</span>
        <strong>{champion?.name ?? "Not picked"}</strong>
      </div>
      <div className="arena-card__bar" aria-hidden="true">
        <span style={{ width: `${progress}%` }} />
      </div>
      <div className="arena-card__foot">
        {score.late > 0
          ? `${score.late} past picks not scored`
          : "Picks count before tip-off"}
      </div>
    </aside>
  )
}

function FeaturedGame({ view, pick }: { view?: BracketGameView; pick?: { teamId: number } }) {
  if (!view) {
    return (
      <div className="spotlight spotlight--empty">
        <p className="eyebrow">Spotlight</p>
        <h2>The bracket is complete</h2>
        <p>Every game has a result. Open any card for the full forecast.</p>
      </div>
    )
  }

  const game = view.game
  const live = game.status === "live"
  const final = game.status === "final"
  const kicker = live ? "Live now" : final ? "Latest result" : "Next tip"
  const teamAProbability = view.teamA && view.teamB ? winProbability(view.teamA, view.teamB) : null
  const teamBProbability = teamAProbability === null ? null : 1 - teamAProbability
  const pickedTeam = [view.teamA, view.teamB].find((team) => team?.teamId === pick?.teamId)

  return (
    <Link
      to="/game/$bracketId"
      params={{ bracketId: String(game.bracketId) }}
      className={`spotlight${live ? " spotlight--live" : final ? " spotlight--final" : ""}`}
      aria-label={`${kicker}: open game ${game.bracketId}`}
    >
      <div className="spotlight__top">
        <span className="eyebrow">{kicker}</span>
        <StatusPill status={game.status} label={game.stateLabel} />
      </div>
      <div className="spotlight__matchup">
        <SpotlightTeam
          side={view.teamA}
          score={game.teamA?.score ?? 0}
          probability={teamAProbability}
          started={live || final}
          picked={Boolean(view.teamA && pick?.teamId === view.teamA.teamId)}
        />
        <span className="spotlight__vs">vs</span>
        <SpotlightTeam
          side={view.teamB}
          score={game.teamB?.score ?? 0}
          probability={teamBProbability}
          started={live || final}
          picked={Boolean(view.teamB && pick?.teamId === view.teamB.teamId)}
        />
      </div>
      <div className="spotlight__foot">
        <span>{live ? "Tap for the live forecast" : final ? "Full game detail" : shortTime(game.startsAt)}</span>
        <span className="spotlight__pick">
          {pickedTeam ? `Your pick · ${pickedTeam.name}` : "No pick yet"}
        </span>
      </div>
    </Link>
  )
}

function SpotlightTeam({
  side,
  score,
  probability,
  started,
  picked
}: {
  side: Side | null
  score: number
  probability: number | null
  started: boolean
  picked: boolean
}) {
  return (
    <div className={`spotlight-team${picked ? " is-picked" : ""}${side?.isWinner ? " is-winner" : ""}`}>
      <span className="spotlight-team__seed">{side?.seed ?? "—"}</span>
      <span className="spotlight-team__name">{side?.name ?? "TBD"}</span>
      <strong>{started ? score : probability === null ? "—" : pct1(probability)}</strong>
    </div>
  )
}

function PathStrip({
  path,
  champion,
  titlePath,
  picks
}: {
  path: Array<{ view: BracketGameView; opponent: Side | null; probability: number | null }>
  champion?: Side
  titlePath: number | null
  picks: PickMap
}) {
  if (!champion || path.length === 0) {
    return (
      <section className="path-strip path-strip--empty">
        <div>
          <p className="eyebrow">Your road</p>
          <h2>Pick a champion to light the road</h2>
          <p>Your six-game path, opponent by opponent, will sit here.</p>
        </div>
        <span className="path-strip__ghost" aria-hidden="true">
          {champion?.seed ?? "—"}
        </span>
      </section>
    )
  }

  return (
    <section className="path-strip" aria-label="Your road to the title">
      <header className="path-strip__head">
        <div>
          <p className="eyebrow">Your road</p>
          <h2>{champion.name} to the title</h2>
        </div>
        <span className="path-strip__odds">{titlePath === null ? "—" : pct1(titlePath)} path</span>
      </header>
      <div className="path-track">
        {path.map((step) => {
          const game = step.view.game
          const pick = picks[game.bracketId]
          const won = Boolean(
            game.status === "final" &&
              pick &&
              isPregamePick(pick, game) &&
              number(game.officialWinnerTeamId) === pick.teamId
          )
          return (
            <div className="path-step" key={game.bracketId}>
              <span className="path-step__round">{roundShort(game.roundNumber)}</span>
              <div className="path-step__opponent">
                <em>vs</em>
                <span className="path-step__seed">{step.opponent?.seed ?? "—"}</span>
                <strong>{step.opponent?.name ?? "TBD"}</strong>
              </div>
              <div className="path-step__bottom">
                <span>{pathPointsLabel(step.view, pick)}</span>
                <strong>{step.probability === null ? "—" : pct1(step.probability)}</strong>
              </div>
              {won ? <span className="path-step__won">✓</span> : null}
            </div>
          )
        })}
      </div>
    </section>
  )
}

function OddsLab({
  board,
  simulation,
  simulating,
  onRun,
  champion,
  titlePath,
  score,
  picksMade,
  totalGames
}: {
  board: Board
  simulation: ReturnType<typeof useMyBracket>["simulation"]
  simulating: boolean
  onRun: () => void
  champion?: Side
  titlePath: number | null
  score: ReturnType<typeof useMyBracket>["score"]
  picksMade: number
  totalGames: number
}) {
  const odds = simulation ? simulation.titleOdds : titlePath ?? 0
  const accent = SEED_COLORS[champion ? seedTone(champion.seed) : "unknown"]
  const max = simulation?.maxPoints ?? 0
  const p10 = max > 0 && simulation ? (simulation.p10 / max) * 100 : 0
  const p90 = max > 0 && simulation ? (simulation.p90 / max) * 100 : 0
  const expected = max > 0 && simulation ? (simulation.expectedPoints / max) * 100 : 0

  return (
    <section
      className="odds-lab"
      style={{ "--lab-accent": accent } as CSSProperties}
      aria-label="Probability lab"
    >
      <div className="odds-lab__head">
        <div>
          <p className="eyebrow">Probability lab</p>
          <h2>Run 10,000 futures</h2>
          <p>
            The same team ratings as the worker, the official results already in, and your picks.
            No betting, no market prices.
          </p>
        </div>
        <button
          className="button odds-run"
          type="button"
          onClick={onRun}
          disabled={simulating || picksMade === 0}
        >
          {simulating ? "Running…" : "Run 10,000 futures"}
        </button>
      </div>

      <div className="odds-lab__body">
        <div className="odds-dial-wrap">
          <div
            className="odds-dial"
            style={{ "--odds": `${Math.round(odds * 100)}%` } as CSSProperties}
          >
            <div className="odds-dial__core">
              <strong>{pct1(odds)}</strong>
              <span>{simulation ? "title chance" : "path chance"}</span>
            </div>
          </div>
          <p className="odds-dial__caption">
            {simulation
              ? `${simulation.championName} wins it all in the model`
              : champion
                ? `${champion.name}'s saved path`
                : "Pick a champion to start"}
          </p>
        </div>

        <div className="odds-readout">
          {simulation ? (
            <>
              <div className="odds-scoreline">
                <span>Expected score</span>
                <strong>{simulation.expectedPoints.toFixed(1)}</strong>
                <small>
                  middle 80%: {simulation.p10}–{simulation.p90} points
                </small>
              </div>
              <div className="odds-range" aria-hidden="true">
                <div className="odds-range__track">
                  <span
                    className="odds-range__band"
                    style={{ left: `${p10}%`, width: `${Math.max(1, p90 - p10)}%` }}
                  />
                  <span className="odds-range__mark" style={{ left: `${expected}%` }} />
                </div>
                <div className="odds-range__labels">
                  <span>0</span>
                  <span>max {simulation.maxPoints}</span>
                </div>
              </div>
              <div className="odds-mini-grid">
                <div>
                  <span>Perfect run</span>
                  <strong>
                    {simulation.perfectOdds === 0 ? "<0.01%" : pct1(simulation.perfectOdds)}
                  </strong>
                </div>
                <div>
                  <span>Picks live</span>
                  <strong>{simulation.remainingPicks}</strong>
                </div>
                <div>
                  <span>Simulations</span>
                  <strong>{simulation.runs.toLocaleString()}</strong>
                </div>
              </div>
            </>
          ) : (
            <>
              <div className="odds-prompts">
                <div>
                  <span>Open games</span>
                  <strong>{Math.max(0, totalGames - (score?.lockedCount ?? 0))}</strong>
                </div>
                <div>
                  <span>Points possible</span>
                  <strong>+{score?.potential ?? 0}</strong>
                </div>
                <div>
                  <span>Picks</span>
                  <strong>
                    {picksMade}/{totalGames}
                  </strong>
                </div>
              </div>
              <p className="odds-hint">
                The dial shows your saved path probability. Run the futures to test every branch,
                not just this one.
              </p>
            </>
          )}
        </div>
      </div>

      <ModelPulse board={board} />
    </section>
  )
}

function ModelPulse({ board }: { board: Board }) {
  const metrics = board.metrics
  const graded = metrics?.evaluatedGames ?? 0
  return (
    <div className="model-pulse">
      <span className="model-pulse__label">Model pulse</span>
      <span>
        Record{" "}
        <strong>
          {graded > 0 ? `${metrics?.correctPicks ?? 0}–${graded - (metrics?.correctPicks ?? 0)}` : "—"}
        </strong>
      </span>
      <span>
        Brier <strong>{graded > 0 ? metrics?.brier.toFixed(3) : "—"}</strong>
      </span>
      <span>
        Log loss <strong>{graded > 0 ? metrics?.logLoss.toFixed(3) : "—"}</strong>
      </span>
      <span>
        Model <strong>{metrics?.modelVersion || "not run"}</strong>
      </span>
      <span>
        Updated <strong>{metrics?.lastRunAt ? ago(metrics.lastRunAt) : "not yet"}</strong>
      </span>
    </div>
  )
}

function buildRegionSummaries(board: Board, picks: PickMap): RegionSummary[] {
  const summaries: RegionSummary[] = board.regions.map((region) => {
    const games = region.rounds.flatMap((round) => round.games)
    const teams = region.rounds
      .flatMap((round) => round.games)
      .flatMap((game) => [game.teamA, game.teamB])
      .filter((team): team is GameTeam => Boolean(team?.name))
      .sort((left, right) => left.seed - right.seed)
    const top = teams[0]
    return {
      name: region.name,
      label: region.name,
      code: region.name.slice(0, 1).toUpperCase(),
      slug: region.name.toLowerCase(),
      games: games.length,
      final: games.filter((game) => game.status === "final").length,
      live: games.filter((game) => game.status === "live").length,
      picks: games.filter((game) => picks[game.bracketId]).length,
      topSeed: top ? `${top.seed} ${top.name}` : "TBD",
      accent: REGION_ACCENTS[region.name] ?? "#8ea3c6"
    }
  })

  const finals = (board.finals ?? []).flatMap((round) => round.games)
  summaries.push({
    name: "Finals",
    label: "Final Four",
    code: "FF",
    slug: "finals",
    games: finals.length,
    final: finals.filter((game) => game.status === "final").length,
    live: finals.filter((game) => game.status === "live").length,
    picks: finals.filter((game) => picks[game.bracketId]).length,
    topSeed: "Final Four",
    accent: REGION_ACCENTS.Finals
  })
  return summaries
}

function featuredGame(bracket: BuiltBracket | null): BracketGameView | undefined {
  if (!bracket) {
    return undefined
  }
  const live = bracket.order.find((view) => view.game.status === "live")
  if (live) {
    return live
  }
  const next = bracket.order
    .filter(
      (view) =>
        view.game.status === "scheduled" &&
        Boolean(view.game.startsAt) &&
        Boolean(view.teamA) &&
        Boolean(view.teamB)
    )
    .sort((left, right) => startTime(left.game.startsAt) - startTime(right.game.startsAt))[0]
  if (next) {
    return next
  }
  return bracket.order.filter((view) => view.game.status === "final").at(-1)
}

function startTime(value: string): number {
  const parsed = Date.parse(value)
  return Number.isNaN(parsed) ? Number.POSITIVE_INFINITY : parsed
}

function championPath(
  bracket: BuiltBracket | null,
  champion: Side | undefined
): Array<{ view: BracketGameView; opponent: Side | null; probability: number | null }> {
  if (!bracket || !champion) {
    return []
  }
  const final = bracket.order.find((view) => view.game.nextBracketId === 0)
  if (!final) {
    return []
  }
  let current: BracketGameView | undefined = final
  const seen = new Set<number>()
  const path: Array<{ view: BracketGameView; opponent: Side | null; probability: number | null }> = []

  while (current && !seen.has(current.game.bracketId)) {
    seen.add(current.game.bracketId)
    const teams = [current.teamA, current.teamB]
    if (!teams.some((team) => team?.teamId === champion.teamId)) {
      break
    }
    const opponent = teams.find((team) => team && team.teamId !== champion.teamId) ?? null
    path.push({
      view: current,
      opponent,
      probability: pickProbability(bracket, current.game.bracketId)
    })
    current = current.feeders
      .map((id) => bracket.games.get(id))
      .find((view) =>
        view ? [view.teamA, view.teamB].some((team) => team?.teamId === champion.teamId) : false
      )
  }
  return path.reverse()
}

function pathPointsLabel(
  view: BracketGameView,
  pick: PickMap[number] | undefined
): string {
  if (!pick) {
    return "No pick"
  }
  if (!isPregamePick(pick, view.game)) {
    return "Not scored"
  }
  if (view.game.status === "final") {
    return number(view.game.officialWinnerTeamId) === pick.teamId ? `+${view.points} pts` : "0 pts"
  }
  if (view.game.status === "live") {
    return `+${view.points} live`
  }
  return `+${view.points} max`
}

function roundShort(roundNumber: number): string {
  return (
    {
      1: "R64",
      2: "R32",
      3: "S16",
      4: "E8",
      5: "F4",
      6: "NCG"
    }[roundNumber] ?? `R${roundNumber}`
  )
}

function seedTone(seed: number): string {
  if (seed <= 4) return "gold"
  if (seed <= 8) return "blue"
  if (seed <= 12) return "teal"
  return "red"
}

function Skeleton() {
  return (
    <div className="page arena-page">
      <section className="panel">
        <div className="skeleton-line" />
        <div className="skeleton-line short" />
        <div className="skeleton-grid">
          <div className="skeleton-card" />
          <div className="skeleton-card" />
          <div className="skeleton-card" />
        </div>
      </section>
    </div>
  )
}
