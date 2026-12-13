import {
  AppShell,
  Alert,
  Badge,
  Burger,
  Button,
  Container,
  Divider,
  Group,
  Loader,
  NumberInput,
  Paper,
  Stack,
  Switch,
  Text,
  Title,
  UnstyledButton
} from "@mantine/core"
import { useMediaQuery } from "@mantine/hooks"
import { useMutation, useQuery } from "@tanstack/react-query"
import { createFileRoute } from "@tanstack/react-router"
import { type CSSProperties, type ChangeEvent, useEffect, useMemo, useRef, useState } from "react"

import { DetailPanel } from "../components/detail-panel"
import { FocusedRoundTree } from "../components/focused-round-tree"
import {
  getBracket,
  getBracketEvaluation,
  getClientState,
  getModelActivity,
  getOperations,
  getStreamHealth,
  refreshStream,
  runBracket
} from "../lib/api"
import { getModelPickName, getModelVerdict, matchupLabel } from "../lib/matchup-helpers"
import type { BracketEvaluation, ClientState, LiveReport, Matchup, MatchupConnections, ModelActivity, Round, TournamentBracket } from "../lib/types"

const PREDICTION_QUEUE_LIMIT = 4

type PredictionQueueItem = {
  id: string
  label: string
  detail: string
  status: "queued" | "running" | "synced"
}

type DashboardSearch = {
  view?: "menu"
}

export const Route = createFileRoute("/")({
  validateSearch: (search: Record<string, unknown>): DashboardSearch => ({
    view: search.view === "menu" ? "menu" : undefined
  }),
  component: DashboardPage
})

function formatTime(value: string | null | undefined): string {
  if (!value) {
    return "--"
  }

  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) {
    return "--"
  }

  return parsed.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit"
  })
}

function formatRelativeTime(value: string | null | undefined): string {
  if (!value) {
    return "No recent sync"
  }

  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) {
    return "No recent sync"
  }

  const diffMs = Date.now() - parsed.getTime()
  const diffMinutes = Math.round(diffMs / 60_000)

  if (diffMinutes < 1) {
    return "just now"
  }
  if (diffMinutes < 60) {
    return `${diffMinutes}m ago`
  }

  const diffHours = Math.round(diffMinutes / 60)
  if (diffHours < 24) {
    return `${diffHours}h ago`
  }

  const diffDays = Math.round(diffHours / 24)
  return `${diffDays}d ago`
}

function pct(value: number): string {
  return `${(value * 100).toFixed(1)}%`
}

function liveWindowLabel(matchup: Matchup): string {
  const parts = [
    matchup.state.current_period ?? matchup.state.label,
    matchup.state.contest_clock
  ].filter((part): part is string => Boolean(part))

  return parts.join(" · ")
}

function clampSimulations(value: number): number {
  return Math.min(50_000, Math.max(100, Math.round(value)))
}

function dashboardCacheKey(kind: "bracket" | "evaluation", mode: "auto" | "manual", simulations: number): string {
  return mode === "auto"
    ? `dashboard:${kind}:auto`
    : `dashboard:${kind}:manual:${simulations}`
}

function readStoredJson<T>(key: string): T | undefined {
  if (typeof window === "undefined") {
    return undefined
  }

  const rawValue = window.localStorage.getItem(key)
  if (!rawValue) {
    return undefined
  }

  try {
    return JSON.parse(rawValue) as T
  } catch {
    window.localStorage.removeItem(key)
    return undefined
  }
}

function writeStoredJson(key: string, value: unknown): void {
  if (typeof window === "undefined") {
    return
  }

  window.localStorage.setItem(key, JSON.stringify(value))
}

function removeStoredJson(key: string): void {
  if (typeof window === "undefined") {
    return
  }

  window.localStorage.removeItem(key)
}

function flattenBracket(bracket?: TournamentBracket): Matchup[] {
  if (!bracket) {
    return []
  }

  return [
    ...bracket.regions.flatMap((region) => region.rounds.flatMap((round) => round.matchups)),
    ...bracket.finals.flatMap((round) => round.matchups)
  ]
}

function hasLiveMatchups(bracket?: TournamentBracket): boolean {
  return flattenBracket(bracket).some((matchup) => matchup.state.status === "live")
}

function firstOfficialOrFirst(rounds: Round[]): Matchup | null {
  const roundMatchups = rounds.flatMap((round) => round.matchups)
  return roundMatchups.find((matchup) => matchup.state.is_official) ?? roundMatchups[0] ?? null
}

function roundsForRegion(bracket: TournamentBracket | undefined, region: string): Round[] {
  if (!bracket || !region) {
    return []
  }

  if (region === "Finals") {
    return bracket.finals
  }

  return bracket.regions.find((entry) => entry.name === region)?.rounds ?? []
}

function regionGameCount(bracket: TournamentBracket | undefined, region: string): number {
  return roundsForRegion(bracket, region).reduce((sum, round) => sum + round.matchups.length, 0)
}

function matchupConnections(
  bracket: TournamentBracket | undefined,
  matchup: Matchup | null
): MatchupConnections {
  if (!bracket || !matchup) {
    return { previous: [], next: [] }
  }

  const regionName = matchup.region === "FINALS"
    ? "Finals"
    : bracket.regions.find((region) => region.name.toLowerCase() === matchup.region.toLowerCase())?.name ?? matchup.region
  const rounds = roundsForRegion(bracket, regionName)
  if (rounds.length === 0) {
    return { previous: [], next: [] }
  }

  const roundIndex = rounds.findIndex((round) => round.matchups.some((entry) => entry.id === matchup.id))
  if (roundIndex < 0) {
    return { previous: [], next: [] }
  }

  const matchupIndex = rounds[roundIndex]?.matchups.findIndex((entry) => entry.id === matchup.id) ?? -1
  if (matchupIndex < 0) {
    return { previous: [], next: [] }
  }

  const previous = roundIndex > 0
    ? rounds[roundIndex - 1].matchups.slice(matchupIndex * 2, (matchupIndex * 2) + 2)
    : []

  const next: Matchup[] = []
  let nextIndex = matchupIndex

  for (let offset = 1; offset <= 2; offset += 1) {
    const futureRound = rounds[roundIndex + offset]
    if (!futureRound) {
      break
    }

    nextIndex = Math.floor(nextIndex / 2)
    const futureMatchup = futureRound.matchups[nextIndex]
    if (!futureMatchup) {
      break
    }

    next.push(futureMatchup)
  }

  return { previous, next }
}

function initialSelectionForRounds(rounds: Round[]): { matchupId: string | null, roundLabel: string } {
  const firstMatchup = firstOfficialOrFirst(rounds)
  return {
    matchupId: firstMatchup?.id ?? null,
    roundLabel: firstMatchup?.round_label ?? rounds[0]?.label ?? ""
  }
}

function liveMatchupsForBoard(matchups: Matchup[]): Matchup[] {
  return matchups.filter((matchup) => matchup.state.status === "live").slice(0, 2)
}

function DashboardPage() {
  const { queryClient } = Route.useRouteContext()
  const navigate = Route.useNavigate()
  const search = Route.useSearch()
  const isPhone = useMediaQuery("(max-width: 48em)") ?? false
  const usesDrawerMenu = useMediaQuery("(max-width: 62em)") ?? false
  const headerHeight = isPhone ? 74 : 82
  const [simulations, setSimulations] = useState(10000)
  const [useOptimalSimulations, setUseOptimalSimulations] = useState(true)
  const [autoRefresh, setAutoRefresh] = useState(true)
  const [activeRegion, setActiveRegion] = useState("")
  const [activeRound, setActiveRound] = useState("")
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [detailMatchupId, setDetailMatchupId] = useState<string | null>(null)
  const [mobileAlertsEnabled, setMobileAlertsEnabled] = useState(false)
  const [metricReportsEnabled, setMetricReportsEnabled] = useState(true)
  const [notificationPermission, setNotificationPermission] = useState<NotificationPermission | "unsupported">("unsupported")
  const [liveReports, setLiveReports] = useState<LiveReport[]>([])
  const [predictionQueue, setPredictionQueue] = useState<PredictionQueueItem[]>([])
  const previousMatchupsRef = useRef<Map<string, Matchup>>(new Map())
  const seenReportIdsRef = useRef<Set<string>>(new Set())
  const liveUpdateRevisionRef = useRef<string | null>(null)
  const previousDetailMatchupIdRef = useRef<string | null>(null)
  const queueTimeoutRef = useRef<number | null>(null)
  const detailPopupPanelRef = useRef<HTMLDivElement | null>(null)
  const boardRevisionRef = useRef<string | null | undefined>(undefined)
  const backendRevisionRef = useRef<string | null | undefined>(undefined)
  const frontendRevisionRef = useRef<string | null | undefined>(undefined)
  const reloadTriggeredRef = useRef(false)
  const queryMode: "auto" | "manual" = useOptimalSimulations ? "auto" : "manual"
  const mobileMenuActive = usesDrawerMenu && search.view === "menu"
  const bracketStorageKey = dashboardCacheKey("bracket", queryMode, simulations)
  const evaluationStorageKey = dashboardCacheKey("evaluation", queryMode, simulations)
  const cachedBracket = useMemo<TournamentBracket | undefined>(
    () => readStoredJson<TournamentBracket>(bracketStorageKey),
    [bracketStorageKey]
  )
  const cachedEvaluation = useMemo<BracketEvaluation | undefined>(
    () => readStoredJson<BracketEvaluation>(evaluationStorageKey),
    [evaluationStorageKey]
  )

  const bracketQuery = useQuery<TournamentBracket>({
    queryKey: ["bracket", useOptimalSimulations ? "auto" : simulations],
    queryFn: () => getBracket(useOptimalSimulations ? null : simulations),
    initialData: cachedBracket,
    initialDataUpdatedAt: 0,
    refetchOnWindowFocus: false
  })
  const evaluationQuery = useQuery<BracketEvaluation>({
    queryKey: ["bracket-evaluation", useOptimalSimulations ? "auto" : simulations],
    queryFn: () => getBracketEvaluation(useOptimalSimulations ? null : simulations),
    initialData: cachedEvaluation,
    initialDataUpdatedAt: 0,
    refetchOnWindowFocus: false,
    staleTime: 5 * 60 * 1000
  })
  const modelActivityQuery = useQuery<ModelActivity>({
    queryKey: ["model-activity"],
    queryFn: getModelActivity,
    refetchOnWindowFocus: false,
    staleTime: 5 * 60 * 1000
  })
  const streamQuery = useQuery({
    queryKey: ["stream-health"],
    queryFn: getStreamHealth,
    refetchOnWindowFocus: false,
    staleTime: 5 * 60 * 1000
  })
  const clientStateQuery = useQuery<ClientState>({
    queryKey: ["client-state"],
    queryFn: getClientState,
    refetchOnWindowFocus: false,
    staleTime: 5 * 60 * 1000
  })
  const operationsQuery = useQuery({
    queryKey: ["operations"],
    queryFn: getOperations,
    refetchOnWindowFocus: false,
    staleTime: 5 * 60 * 1000
  })
  const refreshMutation = useMutation({
    mutationFn: refreshStream,
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["stream-health"] }),
        queryClient.invalidateQueries({ queryKey: ["operations"] }),
        queryClient.invalidateQueries({ queryKey: ["bracket"] }),
        queryClient.invalidateQueries({ queryKey: ["bracket-evaluation"] }),
        queryClient.invalidateQueries({ queryKey: ["model-activity"] })
      ])
    }
  })
  const predictionSyncing = bracketQuery.isFetching || evaluationQuery.isFetching

  const bracket = bracketQuery.data
  const simulationSettings = bracket?.simulation_settings ?? evaluationQuery.data?.simulation_settings
  const allMatchups = useMemo(() => flattenBracket(bracket), [bracket])
  const regionTabs = useMemo(() => {
    if (!bracket) {
      return []
    }

    const tabs = bracket.regions.map((region) => region.name)
    if (bracket.finals.length > 0) {
      tabs.push("Finals")
    }
    return tabs
  }, [bracket])

  useEffect(() => {
    if (typeof window === "undefined") {
      return
    }

    setMobileAlertsEnabled(window.localStorage.getItem("dashboard-mobile-alerts") === "true")
    setMetricReportsEnabled(window.localStorage.getItem("dashboard-metric-reports") !== "false")
    setNotificationPermission("Notification" in window ? Notification.permission : "unsupported")
  }, [])

  useEffect(() => {
    if (typeof window === "undefined") {
      return
    }

    window.localStorage.setItem("dashboard-mobile-alerts", mobileAlertsEnabled ? "true" : "false")
  }, [mobileAlertsEnabled])

  useEffect(() => {
    if (typeof window === "undefined") {
      return
    }

    window.localStorage.setItem("dashboard-metric-reports", metricReportsEnabled ? "true" : "false")
  }, [metricReportsEnabled])

  useEffect(() => {
    if (!bracketQuery.data) {
      return
    }

    writeStoredJson(bracketStorageKey, bracketQuery.data)
  }, [bracketQuery.data, bracketStorageKey])

  useEffect(() => {
    if (!evaluationQuery.data) {
      return
    }

    writeStoredJson(evaluationStorageKey, evaluationQuery.data)
  }, [evaluationQuery.data, evaluationStorageKey])

  useEffect(() => {
    if (typeof window === "undefined" || !autoRefresh || typeof EventSource === "undefined") {
      return
    }

    const liveUpdates = new EventSource("/live-updates")
    const handleLiveUpdate = (event: MessageEvent<string>) => {
      let payload: { revision?: string } | undefined
      try {
        payload = JSON.parse(event.data) as { revision?: string }
      } catch {
        return
      }

      if (!payload?.revision || payload.revision === liveUpdateRevisionRef.current) {
        return
      }

      liveUpdateRevisionRef.current = payload.revision
      void Promise.all([
        queryClient.invalidateQueries({ queryKey: ["client-state"] }),
        queryClient.invalidateQueries({ queryKey: ["stream-health"] }),
        queryClient.invalidateQueries({ queryKey: ["operations"] })
      ])
    }

    liveUpdates.addEventListener("live-update", handleLiveUpdate as EventListener)

    return () => {
      liveUpdates.removeEventListener("live-update", handleLiveUpdate as EventListener)
      liveUpdates.close()
    }
  }, [autoRefresh, queryClient])

  useEffect(() => {
    const boardRevision = clientStateQuery.data?.board_revision ?? null
    if (boardRevisionRef.current === undefined) {
      boardRevisionRef.current = boardRevision
      return
    }
    if (!boardRevision || boardRevision === boardRevisionRef.current) {
      return
    }

    boardRevisionRef.current = boardRevision
    removeStoredJson(bracketStorageKey)
    removeStoredJson(evaluationStorageKey)
    void Promise.all([
      streamQuery.refetch(),
      operationsQuery.refetch(),
      bracketQuery.refetch(),
      evaluationQuery.refetch(),
      modelActivityQuery.refetch()
    ])
  }, [
    bracketQuery,
    bracketStorageKey,
    clientStateQuery.data?.board_revision,
    evaluationQuery,
    evaluationStorageKey,
    modelActivityQuery,
    operationsQuery,
    streamQuery
  ])

  useEffect(() => {
    if (typeof window === "undefined" || !clientStateQuery.data || reloadTriggeredRef.current) {
      return
    }

    const triggerReload = () => {
      reloadTriggeredRef.current = true
      removeStoredJson(bracketStorageKey)
      removeStoredJson(evaluationStorageKey)
      window.location.reload()
    }

    const backendRevision = clientStateQuery.data.backend_loaded_revision
    if (backendRevisionRef.current === undefined) {
      backendRevisionRef.current = backendRevision
    } else if (backendRevision !== backendRevisionRef.current) {
      triggerReload()
      return
    }

    const frontendRevision = clientStateQuery.data.frontend_revision ?? null
    if (frontendRevisionRef.current === undefined) {
      frontendRevisionRef.current = frontendRevision
      return
    }
    if (frontendRevision && frontendRevision !== frontendRevisionRef.current) {
      triggerReload()
    }
  }, [bracketStorageKey, clientStateQuery.data, evaluationStorageKey])

  useEffect(() => {
    if (!usesDrawerMenu && search.view === "menu") {
      void navigate({
        search: {}
      })
    }
  }, [navigate, search.view, usesDrawerMenu])

  useEffect(() => {
    if (!usesDrawerMenu || typeof window === "undefined") {
      return
    }

    window.scrollTo({
      top: 0,
      behavior: "auto"
    })
  }, [mobileMenuActive, usesDrawerMenu])

  useEffect(() => {
    return () => {
      if (typeof window !== "undefined" && queueTimeoutRef.current !== null) {
        window.clearTimeout(queueTimeoutRef.current)
      }
    }
  }, [])

  useEffect(() => {
    if (predictionSyncing) {
      setPredictionQueue((current) => current.map((item) => (
        item.status === "queued"
          ? { ...item, status: "running" }
          : item
      )))
      return
    }

    setPredictionQueue((current) => {
      const hasPendingItems = current.some((item) => item.status === "queued" || item.status === "running")
      if (!hasPendingItems) {
        return current
      }

      return current.map((item) => (
        item.status === "queued" || item.status === "running"
          ? { ...item, status: "synced" }
          : item
      ))
    })

    if (typeof window !== "undefined") {
      if (queueTimeoutRef.current !== null) {
        window.clearTimeout(queueTimeoutRef.current)
      }
      queueTimeoutRef.current = window.setTimeout(() => {
        setPredictionQueue((current) => current.filter((item) => item.status !== "synced"))
        queueTimeoutRef.current = null
      }, 2600)
    }
  }, [predictionSyncing])

  useEffect(() => {
    if (!activeRegion && regionTabs.length > 0) {
      setActiveRegion(regionTabs[0])
    }
  }, [activeRegion, regionTabs])

  const activeRounds = useMemo(() => roundsForRegion(bracket, activeRegion), [activeRegion, bracket])

  useEffect(() => {
    const roundLabels = activeRounds.map((round) => round.label)
    if (roundLabels.length > 0 && !roundLabels.includes(activeRound)) {
      setActiveRound(roundLabels[0])
    }
  }, [activeRound, activeRounds])

  useEffect(() => {
    if (allMatchups.length === 0) {
      return
    }

    const selectedStillExists = allMatchups.some((matchup) => matchup.id === selectedId)
    if (!selectedStillExists) {
      setSelectedId(allMatchups.find((matchup) => matchup.state.is_official)?.id ?? allMatchups[0].id)
    }
  }, [allMatchups, selectedId])

  useEffect(() => {
    if (activeRounds.length === 0) {
      return
    }

    const visibleMatchups = activeRounds.flatMap((round) => round.matchups)
    if (visibleMatchups.length === 0) {
      return
    }

    const selectedStillVisible = visibleMatchups.some((matchup) => matchup.id === selectedId)
    if (!selectedStillVisible) {
      setSelectedId(firstOfficialOrFirst(activeRounds)?.id ?? null)
    }
  }, [activeRounds, selectedId])

  useEffect(() => {
    if (!detailMatchupId) {
      return
    }

    const detailStillExists = allMatchups.some((matchup) => matchup.id === detailMatchupId)
    if (!detailStillExists) {
      setDetailMatchupId(null)
    }
  }, [allMatchups, detailMatchupId])

  const selected = useMemo(
    () => allMatchups.find((matchup) => matchup.id === selectedId) ?? null,
    [allMatchups, selectedId]
  )
  const detailMatchup = useMemo(
    () => allMatchups.find((matchup) => matchup.id === detailMatchupId) ?? null,
    [allMatchups, detailMatchupId]
  )

  useEffect(() => {
    if (!detailMatchup || typeof window === "undefined") {
      return
    }

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setDetailMatchupId(null)
      }
    }

    window.addEventListener("keydown", handleKeyDown)
    return () => {
      window.removeEventListener("keydown", handleKeyDown)
    }
  }, [detailMatchup])

  useEffect(() => {
    if (detailMatchupId === null) {
      previousDetailMatchupIdRef.current = null
      return
    }

    previousDetailMatchupIdRef.current = detailMatchupId
  }, [detailMatchupId])

  useEffect(() => {
    if (typeof window === "undefined" || typeof document === "undefined" || !detailMatchup) {
      return
    }

    const { body, documentElement } = document
    const previousBodyOverflow = body.style.overflow
    const previousBodyPaddingRight = body.style.paddingRight
    const previousHtmlOverflow = documentElement.style.overflow
    const scrollbarWidth = window.innerWidth - documentElement.clientWidth

    body.style.overflow = "hidden"
    documentElement.style.overflow = "hidden"
    if (scrollbarWidth > 0) {
      body.style.paddingRight = `${scrollbarWidth}px`
    }

    return () => {
      body.style.overflow = previousBodyOverflow
      body.style.paddingRight = previousBodyPaddingRight
      documentElement.style.overflow = previousHtmlOverflow
    }
  }, [detailMatchup])

  useEffect(() => {
    detailPopupPanelRef.current?.scrollTo({
      top: 0,
      behavior: "auto"
    })
  }, [detailMatchupId])

  const summarySeason = operationsQuery.data?.tournaments[0]
  const latestRun = operationsQuery.data?.watchRuns[0]
  const latestPulseAt = latestRun?.finished_at || latestRun?.started_at
  const streamTone = streamQuery.data?.status === "ok"
    || streamQuery.data?.status === "warn"
    || streamQuery.data?.status === "error"
    ? streamQuery.data.status
    : "scheduled"
  const requestIssues = [
    bracketQuery.error instanceof Error ? `Bracket data: ${bracketQuery.error.message}` : null,
    evaluationQuery.error instanceof Error ? `Bracket evaluation: ${evaluationQuery.error.message}` : null,
    modelActivityQuery.error instanceof Error ? `Model activity: ${modelActivityQuery.error.message}` : null,
    streamQuery.error instanceof Error ? `Stream health: ${streamQuery.error.message}` : null,
    clientStateQuery.error instanceof Error ? `Client state: ${clientStateQuery.error.message}` : null,
    operationsQuery.error instanceof Error ? `Operations feed: ${operationsQuery.error.message}` : null
  ].filter((message): message is string => Boolean(message))
  const restartWarning = clientStateQuery.data?.restart_required
    ? "Backend code changed on disk. Restart the API process to apply it. The dashboard will reload after the new process is live."
    : null
  const liveMatchups = useMemo(
    () => liveMatchupsForBoard(allMatchups),
    [allMatchups]
  )
  const liveGameCount = liveMatchups.length > 0
    ? allMatchups.filter((matchup) => matchup.state.status === "live").length
    : 0
  const selectedRoundLabel = selected?.round_label ?? activeRound
  const focusLabel = activeRegion === "Finals" ? "Final Four focus" : `${activeRegion || "Region"} board`
  const activeRoundIndex = activeRounds.findIndex((round) => round.label === activeRound)
  const activeRoundSummary = activeRoundIndex >= 0 ? activeRounds[activeRoundIndex] : activeRounds[0] ?? null
  const activeRoundMatchups = activeRoundSummary?.matchups ?? []
  const activeRoundCount = activeRoundMatchups.length
  const visibleRounds = useMemo(() => {
    if (!activeRoundSummary) {
      return []
    }

    if (isPhone) {
      return [activeRoundSummary]
    }

    if (activeRounds.length <= 3) {
      return activeRounds
    }

    const start = Math.max(0, Math.min(activeRoundIndex - 1, activeRounds.length - 3))
    return activeRounds.slice(start, start + 3)
  }, [activeRoundIndex, activeRoundSummary, activeRounds, isPhone])
  const visibleMatchupCount = visibleRounds.reduce((total, round) => total + round.matchups.length, 0)
  const visibleRoundLabel = visibleRounds.map((round) => round.label).join(" -> ")
  const boardSummaryCopy = activeRegion === "Finals"
    ? "Keep the last three games isolated so the closing path stays readable."
    : isPhone
      ? "Tap a round and stay locked on that slice of the bracket."
      : "Keep the selected round centered with the previous and next rounds in view."
  const regionMenuSummary = activeRegion
    ? `${regionGameCount(bracket, activeRegion)} games in view`
    : "Choose a region"
  const latestModelRun = modelActivityQuery.data?.recent_runs[0]
  const modelRecordLabel = evaluationQuery.data?.evaluated_games
    ? `${evaluationQuery.data.correct_picks}/${evaluationQuery.data.evaluated_games}`
    : modelActivityQuery.data?.run_count
      ? "Awaiting finals"
      : "--"
  const modelRecordMeta = evaluationQuery.data?.evaluated_games
    ? `${pct(evaluationQuery.data.pick_accuracy)} accuracy on settled games`
    : modelActivityQuery.data?.current_prediction_count
      ? `${modelActivityQuery.data.current_prediction_count} pending game predictions stored`
      : "No prediction history stored yet"
  const storedRunLabel = modelActivityQuery.data?.run_count
    ? `${modelActivityQuery.data.run_count} saved`
    : "--"
  const latestModelRunLabel = latestModelRun?.created_at
    ? formatRelativeTime(latestModelRun.created_at)
    : "No saved run"
  const latestModelRunMeta = latestModelRun
    ? `${latestModelRun.matchup_count} matchups at ${latestModelRun.simulations.toLocaleString()} sims`
    : "Run the model to publish predictions"
  const selectedVerdict = selected ? getModelVerdict(selected) : null
  const hasPredictionQueue = predictionQueue.length > 0
  const dataTransferActive = hasPredictionQueue && predictionSyncing
  const loaderTitle = predictionSyncing
    ? "Publishing fresh predictions"
    : "Prediction publish complete"
  const loaderCopy = predictionSyncing
    ? `${predictionQueue.length || 1} prediction ${predictionQueue.length === 1 ? "job" : "jobs"} moving through the frontend now.`
    : latestModelRun
      ? `Saved run #${latestModelRun.id} with ${latestModelRun.matchup_count} matchup forecasts ${formatRelativeTime(latestModelRun.created_at)}.`
      : `Latest prediction sync ${formatRelativeTime(latestPulseAt)}.`
  const effectiveSimulationCount = useOptimalSimulations
    ? simulationSettings?.optimal_simulations ?? simulations
    : simulations
  const simulationPlanSummary = useOptimalSimulations
    ? `Auto mode · ${effectiveSimulationCount.toLocaleString()} runs ready`
    : `Manual mode · ${simulations.toLocaleString()} runs ready`
  const simulationActivitySummary = latestModelRun
    ? `Latest saved run ${formatTime(latestModelRun.created_at)} - ${latestModelRun.matchup_count} matchup forecasts stored`
    : "Run a simulation to store the latest board forecast for unsettled games."
  const heroMonitorSummary = selected
    ? `${selected.round_label} focus with ${activeRoundCount} games in view.`
    : activeRegion
      ? `${activeRegion} board is ready.`
      : "Select a region to center the board."
  const heroStatusNote = selectedVerdict?.status === "correct"
    ? `${selected ? getModelPickName(selected) : "--"} was the right call in the selected game.`
    : selectedVerdict?.status === "wrong"
      ? `${selected ? getModelPickName(selected) : "--"} missed in the selected game, and the result is settled.`
      : selected
        ? `Follow ${matchupLabel(selected)} for the clearest read on the current board.`
        : "Choose a region and round to load the focused bracket path."
  const detailReports = useMemo(
    () => (detailMatchup ? liveReports.filter((report) => report.matchupId === detailMatchup.id) : liveReports).slice(0, 2),
    [detailMatchup, liveReports]
  )
  const detailConnections = useMemo(
    () => matchupConnections(bracket, detailMatchup),
    [bracket, detailMatchup]
  )
  const boardStageHint = activeRoundSummary
    ? isPhone
      ? `${activeRoundSummary.label} is in view. Pick another round to switch the mobile board.`
      : visibleRounds.length > 1
        ? `${visibleRoundLabel} are in view. Solid lines continue; dashed lines end.`
        : `${activeRoundSummary.label} is the end of the visible path.`
    : "Choose a round to load the focused game slate and detail sheet."

  function queuePredictionRun(label: string, detail: string) {
    const nextItem: PredictionQueueItem = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      label,
      detail,
      status: "queued"
    }

    if (typeof window !== "undefined" && queueTimeoutRef.current !== null) {
      window.clearTimeout(queueTimeoutRef.current)
      queueTimeoutRef.current = null
    }

    setPredictionQueue((current) => [nextItem, ...current].slice(0, PREDICTION_QUEUE_LIMIT))
  }

  function publishReports(nextReports: LiveReport[]) {
    const freshReports = nextReports.filter((report) => !seenReportIdsRef.current.has(report.id))
    if (freshReports.length === 0) {
      return
    }

    freshReports.forEach((report) => {
      seenReportIdsRef.current.add(report.id)
    })

    setLiveReports((current) => [...freshReports.reverse(), ...current].slice(0, 8))

    if (
      usesDrawerMenu
      && mobileAlertsEnabled
      && notificationPermission === "granted"
      && typeof Notification !== "undefined"
    ) {
      freshReports.slice(0, 3).forEach((report) => {
        new Notification(report.title, {
          body: report.message,
          tag: report.id
        })
      })
    }
  }

  useEffect(() => {
    if (allMatchups.length === 0) {
      previousMatchupsRef.current = new Map()
      return
    }

    const previousMatchups = previousMatchupsRef.current
    const nextMatchups = new Map(allMatchups.map((matchup) => [matchup.id, matchup]))

    if (previousMatchups.size === 0) {
      previousMatchupsRef.current = nextMatchups
      return
    }

    const nextReports: LiveReport[] = []
    allMatchups.forEach((matchup) => {
      const previous = previousMatchups.get(matchup.id)
      if (!previous) {
        return
      }

      const label = matchupLabel(matchup)
      const reportTime = new Date().toISOString()
      const scoreChanged = (
        matchup.state.team_a_score !== previous.state.team_a_score
        || matchup.state.team_b_score !== previous.state.team_b_score
      )

      if (previous.state.status !== matchup.state.status) {
        nextReports.push({
          id: `${matchup.id}:status:${matchup.state.status}:${matchup.state.label}`,
          matchupId: matchup.id,
          title: `${label} is now ${matchup.state.label}`,
          message: matchup.state.status === "live"
            ? `Live updates are flowing${matchup.state.current_period ? ` in ${matchup.state.current_period}` : matchup.state.label ? ` during ${matchup.state.label}` : ""}.`
            : `Game state changed to ${matchup.state.label}.`,
          createdAt: reportTime,
          tone: matchup.state.status === "live" ? "live" : "info"
        })
      }

      if (
        scoreChanged
        && matchup.state.team_a_score !== null
        && matchup.state.team_b_score !== null
      ) {
        nextReports.push({
          id: `${matchup.id}:score:${matchup.state.team_a_score}-${matchup.state.team_b_score}`,
          matchupId: matchup.id,
          title: `Score update: ${label}`,
          message: `${matchup.team_a.name} ${matchup.state.team_a_score}, ${matchup.team_b.name} ${matchup.state.team_b_score}${matchup.state.current_period ? ` in ${matchup.state.current_period}` : ""}.`,
          createdAt: reportTime,
          tone: "live"
        })
      }

      if (metricReportsEnabled) {
        const probabilityShift = Math.abs(matchup.win_probability - previous.win_probability)
        const simulationShift = Math.abs(matchup.simulated_win_pct - previous.simulated_win_pct)

        if (probabilityShift >= 0.08 || simulationShift >= 0.08) {
          nextReports.push({
            id: `${matchup.id}:model:${Math.round(matchup.win_probability * 1000)}:${Math.round(matchup.simulated_win_pct * 1000)}`,
            matchupId: matchup.id,
            title: `Model swing: ${label}`,
            message: `${matchup.predicted_winner.name} moved to ${pct(matchup.win_probability)} win probability and ${pct(matchup.simulated_win_pct)} simulated share.`,
            createdAt: reportTime,
            tone: "info"
          })
        }
      }

      const verdict = getModelVerdict(matchup)
      const previousVerdict = getModelVerdict(previous)

      if (verdict.status !== previousVerdict.status && verdict.status !== "pending") {
        nextReports.push({
          id: `${matchup.id}:verdict:${verdict.status}:${verdict.actualWinner ?? "unknown"}`,
          matchupId: matchup.id,
          title: `Final verdict: ${label}`,
          message: verdict.status === "correct"
            ? `Model backed ${matchup.predicted_winner.name}, and ${verdict.actualWinner} won.`
            : `Model backed ${matchup.predicted_winner.name}, but ${verdict.actualWinner} won.`,
          createdAt: reportTime,
          tone: verdict.status
        })
      }
    })

    publishReports(nextReports)
    previousMatchupsRef.current = nextMatchups
  }, [allMatchups, metricReportsEnabled, mobileAlertsEnabled, notificationPermission, queryClient, usesDrawerMenu])

  function closeDrawerIfNeeded() {
    if (usesDrawerMenu) {
      void navigate({
        search: {}
      })
    }
  }

  function openMobileMenuPage() {
    if (!usesDrawerMenu) {
      return
    }

    setDetailMatchupId(null)
    void navigate({
      search: { view: "menu" }
    })
  }

  async function handleMobileAlertsChange(event: ChangeEvent<HTMLInputElement>) {
    const nextValue = event.currentTarget.checked

    if (!nextValue) {
      setMobileAlertsEnabled(false)
      return
    }

    if (typeof window === "undefined" || !("Notification" in window)) {
      setNotificationPermission("unsupported")
      setMobileAlertsEnabled(false)
      return
    }

    const permission = await Notification.requestPermission()
    setNotificationPermission(permission)
    setMobileAlertsEnabled(permission === "granted")
  }

  function handleRegionSelect(region: string) {
    setActiveRegion(region)
    const nextRounds = roundsForRegion(bracket, region)
    const nextSelection = initialSelectionForRounds(nextRounds)
    setActiveRound(nextSelection.roundLabel)
    setSelectedId(nextSelection.matchupId)
    setDetailMatchupId(null)
    closeDrawerIfNeeded()
  }

  function handleRoundSelect(roundLabel: string) {
    setActiveRound(roundLabel)
    const nextRound = activeRounds.find((round) => round.label === roundLabel)
    const firstMatchup = nextRound ? firstOfficialOrFirst([nextRound]) : null
    if (firstMatchup) {
      setSelectedId(firstMatchup.id)
    }
    setDetailMatchupId(null)
    closeDrawerIfNeeded()
  }

  function handleMatchupInspect(matchup: Matchup, _anchorElement?: HTMLElement | null) {
    setActiveRound(matchup.round_label)
    setSelectedId(matchup.id)
    setDetailMatchupId(matchup.id)
    closeDrawerIfNeeded()
  }

  function handleDetailClose() {
    setDetailMatchupId(null)
  }

  async function handleSimulationRun() {
    queuePredictionRun(
      useOptimalSimulations ? "Optimal prediction run queued" : "Manual prediction run queued",
      useOptimalSimulations
        ? `Running the current auto-selected plan${simulationSettings ? ` at ${simulationSettings.optimal_simulations.toLocaleString()} simulations` : ""}.`
        : `Publishing a manual rerun at ${simulations.toLocaleString()} simulations.`
    )
    await runBracket(useOptimalSimulations ? null : simulations)
    await Promise.all([bracketQuery.refetch(), evaluationQuery.refetch()])
    await modelActivityQuery.refetch()
  }

  function handleOfficialRefresh() {
    refreshMutation.mutate()
  }

  function renderSidebarPanels(showMobileToggles: boolean, includeControls = true) {
    return (
      <Stack gap="md" className="board-sidebar">
        <Paper className="sidebar-panel" p="md">
          <Stack gap="xs">
            <Text className="section-kicker">Board menu</Text>
            <Title order={3} className="sidebar-panel__title">
              {summarySeason?.season ?? "Tournament"} control room
            </Title>
            <Text className="sidebar-panel__copy">
              Move regions and rounds without losing the current board path.
            </Text>
            <Text className="sidebar-empty-copy">
              {activeRegion
                ? `${activeRegion} · ${selectedRoundLabel || "Choose a round"}`
                : "Choose a region to start the board."}
            </Text>
          </Stack>
        </Paper>

        <Paper className="sidebar-panel" p="md">
          <Stack gap="sm">
            <div>
              <Text className="section-kicker">Regions</Text>
              <Text className="sidebar-panel__copy">{regionMenuSummary}</Text>
            </div>
            <Stack gap={8}>
              {regionTabs.map((region) => (
                <UnstyledButton
                  key={region}
                  className={`sidebar-nav-item${region === activeRegion ? " is-active" : ""}`}
                  onClick={() => handleRegionSelect(region)}
                >
                  <div>
                    <Text className="sidebar-nav-item__title">{region}</Text>
                    <Text className="sidebar-nav-item__copy">
                      {region === "Finals" ? "Final Four and championship path" : `${regionGameCount(bracket, region)} total games`}
                    </Text>
                  </div>
                </UnstyledButton>
              ))}
            </Stack>
          </Stack>
        </Paper>

        <Paper className="sidebar-panel" p="md">
          <Stack gap="sm">
            <div>
              <Text className="section-kicker">Rounds</Text>
              <Text className="sidebar-panel__copy">
                {activeRegion ? `Jump inside ${activeRegion}.` : "Rounds appear after a region is selected."}
              </Text>
            </div>
            <Stack gap={8}>
              {activeRounds.map((round) => (
                <UnstyledButton
                  key={round.slug}
                  className={`sidebar-nav-item sidebar-nav-item--round${round.label === activeRound ? " is-active" : ""}`}
                  onClick={() => handleRoundSelect(round.label)}
                >
                  <div>
                    <Text className="sidebar-nav-item__title">{round.label}</Text>
                    <Text className="sidebar-nav-item__copy">
                      {round.matchups.length} {round.matchups.length === 1 ? "game" : "games"}
                    </Text>
                  </div>
                </UnstyledButton>
              ))}
              {activeRounds.length === 0 && (
                <Text className="sidebar-empty-copy">No rounds available yet.</Text>
              )}
            </Stack>
          </Stack>
        </Paper>

        {includeControls && (
          <Paper className="sidebar-panel" p="md">
            <Stack gap="sm">
              <div>
                <Text className="section-kicker">Board controls</Text>
                <Text className="sidebar-panel__copy">
                  Keep the board current, then switch to manual only when you need a heavier run.
                </Text>
              </div>
              <Switch
                checked={useOptimalSimulations}
                onChange={(event: ChangeEvent<HTMLInputElement>) => setUseOptimalSimulations(event.currentTarget.checked)}
                label="Use optimal sim count"
              />
              <NumberInput
                label="Manual simulations"
                min={100}
                max={50000}
                step={100}
                value={simulations}
                disabled={useOptimalSimulations}
                onChange={(value: string | number) =>
                  setSimulations(typeof value === "number" ? clampSimulations(value) : 10000)
                }
                className="simulations-input"
              />
              <Text className="sidebar-empty-copy">
                {simulationPlanSummary}
              </Text>
              <Button
                onClick={handleSimulationRun}
                loading={bracketQuery.isFetching || evaluationQuery.isFetching}
              >
                Run simulation
              </Button>
              <Button
                variant="default"
                onClick={handleOfficialRefresh}
                loading={refreshMutation.isPending}
              >
                Refresh official data
              </Button>
              <Switch
                checked={autoRefresh}
                onChange={(event: ChangeEvent<HTMLInputElement>) => setAutoRefresh(event.currentTarget.checked)}
                label="Watch active games"
              />
              {showMobileToggles && (
                <>
                  <Divider color="rgba(255,255,255,0.08)" />
                  <Switch
                    checked={mobileAlertsEnabled}
                    onChange={handleMobileAlertsChange}
                    label="Phone alerts"
                  />
                  <Switch
                    checked={metricReportsEnabled}
                    onChange={(event: ChangeEvent<HTMLInputElement>) => setMetricReportsEnabled(event.currentTarget.checked)}
                    label="Metric reports"
                  />
                  <Text className="sidebar-empty-copy">
                    {notificationPermission === "unsupported"
                      ? "This browser does not support notifications."
                      : notificationPermission === "granted"
                        ? "Score changes, model swings, and final verdicts can trigger mobile alerts."
                        : "Turn on phone alerts to opt into score, model, and verdict messages."}
                  </Text>
                </>
              )}
            </Stack>
          </Paper>
        )}
      </Stack>
    )
  }

  return (
    <AppShell
      header={{ height: headerHeight }}
      padding="md"
      className="app-shell"
      style={{ "--header-height": `${headerHeight}px` } as CSSProperties}
    >
      <AppShell.Header className="app-header">
        <Container size={1720} h="100%">
          <Group h="100%" justify="space-between" wrap="nowrap" className="app-header__inner">
            <Group gap="sm" wrap="nowrap" className="app-header__brand">
              {usesDrawerMenu && (
                <Burger
                  opened={mobileMenuActive}
                  onClick={() => {
                    if (mobileMenuActive) {
                      closeDrawerIfNeeded()
                      return
                    }
                    openMobileMenuPage()
                  }}
                  size="sm"
                  aria-label="Toggle board menu"
                />
              )}
              <div>
                    <Text className="header-kicker">NCAA + ESPN simulator</Text>
                <Title order={3} className="header-title">Bracket board</Title>
              </div>
            </Group>

            <Group gap="sm" wrap="nowrap" className="app-header__actions">
              <Badge variant="light" radius="xl" className={`status-badge status-badge--${streamTone}`}>
                {streamQuery.data ? `Stream ${streamQuery.data.status.toUpperCase()}` : "Loading stream"}
              </Badge>
            </Group>
          </Group>
        </Container>
      </AppShell.Header>

      <AppShell.Main className="dashboard-main">
        <Container size={1720}>
          <div className="dashboard-layout">
            {!usesDrawerMenu && (
              <aside className="dashboard-sidebar-rail">
                {renderSidebarPanels(false, false)}
              </aside>
            )}

            <div className="dashboard-content">
              {mobileMenuActive ? (
                <div className="mobile-route-screen">
                  <div className="mobile-route-screen__head">
                    <div>
                      <Text className="section-kicker">Board menu</Text>
                      <Title order={2} className="board-title">Tournament navigation</Title>
                      <Text className="board-copy">
                        Open a dedicated menu screen for navigation and controls, then return straight to the board.
                      </Text>
                    </div>
                    <Button variant="default" onClick={closeDrawerIfNeeded}>
                      Return to board
                    </Button>
                  </div>
                  {renderSidebarPanels(true, true)}
                </div>
              ) : (
              <Stack gap="lg">
                <Paper className="hero-shell hero-shell--focused" p="lg">
                  <Stack gap="lg">
                <div className="hero-shell__grid">
                  <div className="hero-overview__content">
                    <Text className="section-kicker">Control room</Text>
                    <Title order={1} className="page-title page-title--wide">
                      Official tournament bracket
                    </Title>
                    <Text className="page-copy">
                      Stay on one part of the bracket at a time, then open a matchup when you need the full forecast.
                    </Text>

                    <Stack gap="xs" className="hero-signals hero-signals--aligned">
                      <Group gap="xs" wrap="wrap">
                        <Badge variant="light" radius="xl" className={`status-badge status-badge--${streamTone}`}>
                          Stream {streamQuery.data?.status?.toUpperCase() ?? (streamQuery.isPending ? "CHECKING" : "WAITING")}
                        </Badge>
                        <Badge variant="light" radius="xl" className="signal-pill">
                          {liveGameCount > 0 ? `${liveGameCount} live game${liveGameCount === 1 ? "" : "s"}` : (selectedRoundLabel || "Select a round")}
                        </Badge>
                      </Group>
                      <Text className="hero-note">{heroStatusNote}</Text>
                      {usesDrawerMenu && (
                        <Button variant="default" onClick={openMobileMenuPage}>
                          Open board menu
                        </Button>
                      )}
                    </Stack>
                  </div>

                  <Paper className="hero-monitor" p="md" radius="xl">
                    <Stack gap="md">
                      <div>
                        <Text className="section-kicker">Board pulse</Text>
                        <Title order={3} className="hero-monitor__title">
                          {activeRegion || "Bracket"} in focus
                        </Title>
                        <Text className="hero-monitor__copy">{heroMonitorSummary}</Text>
                      </div>

                        <div className="hero-monitor__grid">
                          <div className="hero-monitor__metric">
                            <Text className="hero-monitor__label">Current round</Text>
                            <Text className="hero-monitor__value">{selectedRoundLabel || "--"}</Text>
                          </div>
                          <div className="hero-monitor__metric">
                            <Text className="hero-monitor__label">Model record</Text>
                            <Text className="hero-monitor__value">{modelRecordLabel}</Text>
                            <Text className="hero-monitor__meta">{modelRecordMeta}</Text>
                          </div>
                          <div className="hero-monitor__metric">
                            <Text className="hero-monitor__label">Stored runs</Text>
                            <Text className="hero-monitor__value">{storedRunLabel}</Text>
                            <Text className="hero-monitor__meta">
                              {modelActivityQuery.data?.stored_matchup_count
                                ? `${modelActivityQuery.data.stored_matchup_count} matchup forecasts archived`
                                : "Prediction history will appear here"}
                            </Text>
                          </div>
                          <div className="hero-monitor__metric">
                            <Text className="hero-monitor__label">Last model run</Text>
                            <Text className="hero-monitor__value">{latestModelRunLabel}</Text>
                            <Text className="hero-monitor__meta">{latestModelRunMeta}</Text>
                          </div>
                        </div>

                      {liveMatchups.length > 0 && (
                        <div className="hero-live-strip">
                          <Text className="hero-monitor__label">Live now</Text>
                          <div className="hero-live-strip__list">
                            {liveMatchups.map((matchup) => (
                              <UnstyledButton
                                key={matchup.id}
                                className="hero-live-strip__item"
                                onClick={(event) => handleMatchupInspect(matchup, event.currentTarget)}
                                aria-label={`Inspect live game ${matchupLabel(matchup)}`}
                              >
                                <div className="hero-live-strip__body">
                                  <Text className="hero-live-strip__title">{matchupLabel(matchup)}</Text>
                                  <Text className="hero-live-strip__copy">{liveWindowLabel(matchup)}</Text>
                                </div>
                                <Text className="hero-live-strip__score">
                                  {matchup.state.team_a_score !== null && matchup.state.team_b_score !== null
                                    ? `${matchup.state.team_a_score}-${matchup.state.team_b_score}`
                                    : pct(matchup.win_probability)}
                                </Text>
                              </UnstyledButton>
                            ))}
                          </div>
                        </div>
                      )}
                    </Stack>
                  </Paper>
                </div>

                <Paper className="hero-command" p="md" radius="xl">
                  <div className="hero-command__summary">
                    <div>
                      <Text className="section-kicker">Simulation command</Text>
                      <Title order={3} className="hero-command__title">Update the board</Title>
                    </div>
                    <Text className="hero-command__copy">
                      Run the current plan or pull fresh official data from the board.
                    </Text>
                    <Text className="hero-command__meta">{simulationPlanSummary}</Text>
                    <Text className="hero-command__detail">{simulationActivitySummary}</Text>
                  </div>

                  <div className="hero-command__actions">
                    <NumberInput
                      label={useOptimalSimulations ? "Preview simulations" : "Manual simulations"}
                      min={100}
                      max={50000}
                      step={100}
                      value={effectiveSimulationCount}
                      disabled={useOptimalSimulations}
                      onChange={(value: string | number) =>
                        setSimulations(typeof value === "number" ? clampSimulations(value) : 10000)
                      }
                      className="simulations-input hero-command__input"
                    />
                    <Button
                      onClick={handleSimulationRun}
                      loading={bracketQuery.isFetching || evaluationQuery.isFetching}
                    >
                      Run simulation
                    </Button>
                    <Button
                      variant="default"
                      onClick={handleOfficialRefresh}
                      loading={refreshMutation.isPending}
                    >
                      Refresh official data
                    </Button>
                    <Switch
                      checked={autoRefresh}
                      onChange={(event: ChangeEvent<HTMLInputElement>) => setAutoRefresh(event.currentTarget.checked)}
                      label="Auto refresh"
                    />
                  </div>
                </Paper>
                  </Stack>
                </Paper>

                {requestIssues.map((issue) => (
                  <Alert key={issue} color="red" variant="light" title="Dashboard data issue">
                    {issue}
                  </Alert>
                ))}

                {restartWarning && (
                  <Alert color="yellow" variant="light" title="Backend restart needed">
                    {restartWarning}
                  </Alert>
                )}

                {hasPredictionQueue && (
                  <Paper className={`prediction-loader${dataTransferActive ? " is-active" : ""}`} p="md">
                    <div className="prediction-loader__main">
                      <div>
                        <Text className="section-kicker">Frontend transfer</Text>
                        <Title order={3} className="prediction-loader__title">{loaderTitle}</Title>
                        <Text className="prediction-loader__copy">{loaderCopy}</Text>
                      </div>
                      <div className="prediction-loader__rail" aria-hidden="true">
                        <span />
                      </div>
                    </div>

                    <div className="prediction-queue">
                      {predictionQueue.map((item) => (
                        <div key={item.id} className={`prediction-queue__item prediction-queue__item--${item.status}`}>
                          <div className="prediction-queue__dot" aria-hidden="true" />
                          <div className="prediction-queue__body">
                            <Text className="prediction-queue__label">{item.label}</Text>
                            <Text className="prediction-queue__detail">{item.detail}</Text>
                          </div>
                          <Text className="prediction-queue__status">
                            {item.status === "queued" ? "Queued" : item.status === "running" ? "Running" : "Synced"}
                          </Text>
                        </div>
                      ))}
                      {predictionQueue.length === 0 && (
                        <Text className="prediction-queue__empty">
                          Prediction jobs will queue here when the model republishes.
                        </Text>
                      )}
                    </div>
                  </Paper>
                )}

                <Paper className="stage-shell board-stage" p="lg">
                  <Stack gap="md">
                    <Group justify="space-between" align="end" wrap="wrap" gap="md">
                      <div>
                        <Text className="section-kicker">Bracket view</Text>
                        <Title order={2} className="board-title">{focusLabel}</Title>
                        <Text className="board-copy">{boardSummaryCopy}</Text>
                      </div>

                      <Stack gap={6} className="board-meta__aside board-stage__meta">
                        <Badge variant="light" radius="xl" className="board-pill">
                          {activeRoundSummary
                            ? visibleRoundLabel || activeRoundSummary.label
                            : "Awaiting official bracket rounds"}
                        </Badge>
                        <Badge variant="light" radius="xl" className="board-pill">
                          {visibleMatchupCount > 0
                            ? `${visibleMatchupCount} ${visibleMatchupCount === 1 ? "game" : "games"} shown`
                            : "Click a matchup for full detail"}
                        </Badge>
                      </Stack>
                    </Group>

                    {bracketQuery.isPending && !bracket && (
                      <div className="board-placeholder">
                        <Loader color="red" />
                        <div>
                          <Title order={3}>Loading official bracket</Title>
                          <Text className="board-copy">
                            Pulling the current field, official locks, and simulation output for the bracket board.
                          </Text>
                        </div>
                      </div>
                    )}

                    {!bracketQuery.isPending && !bracket && (
                      <Paper className="empty-state" p="lg">
                        <Text className="section-kicker">No bracket data</Text>
                        <Title order={3}>Official rounds have not populated yet</Title>
                        <Text className="board-copy">
                          Once the tournament sync lands, the board menu and matchup detail will populate automatically.
                        </Text>
                      </Paper>
                    )}

                    {bracket && activeRoundSummary && activeRoundMatchups.length > 0 && (
                      <div className="board-viewport">
                        <div className="board-stage__hint">
                          <Text className="board-copy">
                            {boardStageHint}
                          </Text>
                        </div>
                        <FocusedRoundTree
                          rounds={visibleRounds}
                          focusRoundLabel={activeRoundSummary.label}
                          selectedId={selectedId}
                          onSelect={handleMatchupInspect}
                          compactCards={isPhone}
                          stacked={isPhone}
                        />
                      </div>
                    )}

                    {bracket && activeRounds.length > 0 && activeRoundCount === 0 && (
                      <Paper className="empty-state" p="lg">
                        <Text className="section-kicker">No games in this round</Text>
                        <Title order={3}>This bracket window is clear right now</Title>
                        <Text className="board-copy">
                          Pick another round or region to keep moving through the tournament path without loading the full field at once.
                        </Text>
                      </Paper>
                    )}
                  </Stack>
                </Paper>

                {detailMatchup && (
                  <>
                    <button
                      type="button"
                      className="detail-popup__backdrop"
                      aria-label="Close matchup details"
                      onClick={handleDetailClose}
                    />
                    <div
                      className="detail-popup"
                      role="dialog"
                      aria-modal="true"
                      aria-label={`Matchup details for ${matchupLabel(detailMatchup)}`}
                    >
                      <div
                        ref={detailPopupPanelRef}
                        className="detail-popup__panel"
                        onClick={(event) => event.stopPropagation()}
                      >
                      <div className="detail-sheet__head detail-sheet__head--popup">
                        <div>
                          <Text className="section-kicker">Selected matchup</Text>
                          <Title order={3} className="detail-sheet__title">
                            {matchupLabel(detailMatchup)}
                          </Title>
                        </div>
                        <Button variant="default" onClick={handleDetailClose}>
                          Close details
                        </Button>
                      </div>

                      <DetailPanel
                        selected={detailMatchup}
                        connections={detailConnections}
                        onSelectRelatedMatchup={handleMatchupInspect}
                        stream={streamQuery.data}
                        streamLoading={streamQuery.isPending}
                        latestPulseAt={latestPulseAt}
                        evaluation={evaluationQuery.data}
                        liveGameCount={liveGameCount}
                        liveReports={detailReports}
                      />
                    </div>
                    </div>
                  </>
                )}
              </Stack>
              )}
            </div>
          </div>
        </Container>
      </AppShell.Main>
    </AppShell>
  )
}
