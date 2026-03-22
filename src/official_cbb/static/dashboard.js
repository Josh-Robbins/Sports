const pageShell = document.getElementById("page-shell")
const stageRail = document.getElementById("stage-rail")
const bracketGrid = document.getElementById("bracket-grid")
const detailTitle = document.getElementById("detail-title")
const detailSummary = document.getElementById("detail-summary")
const detailProbability = document.getElementById("detail-probability")
const detailSimRate = document.getElementById("detail-sim-rate")
const teamAName = document.getElementById("team-a-name")
const teamAProfile = document.getElementById("team-a-profile")
const teamBName = document.getElementById("team-b-name")
const teamBProfile = document.getElementById("team-b-profile")
const detailFactors = document.getElementById("detail-factors")
const detailFreshnessBadge = document.getElementById("detail-freshness-badge")
const detailFreshnessTime = document.getElementById("detail-freshness-time")
const dashboardStatus = document.getElementById("dashboard-status")
const statusNote = document.getElementById("status-note")
const simulationCount = document.getElementById("simulation-count")
const reloadButton = document.getElementById("reload-button")
const refreshDataButton = document.getElementById("refresh-data-button")
const autoRefreshToggle = document.getElementById("auto-refresh-toggle")
const streamPill = document.getElementById("stream-pill")
const streamMeta = document.getElementById("stream-meta")
const heroSummary = document.getElementById("hero-summary")
const overviewWatchCount = document.getElementById("overview-watch-count")
const overviewWatchDetail = document.getElementById("overview-watch-detail")
const overviewRunTime = document.getElementById("overview-run-time")
const overviewRunDetail = document.getElementById("overview-run-detail")
const overviewCheckpointLabel = document.getElementById("overview-checkpoint-label")
const overviewCheckpointDetail = document.getElementById("overview-checkpoint-detail")
const overviewTournamentSeason = document.getElementById("overview-tournament-season")
const overviewTournamentDetail = document.getElementById("overview-tournament-detail")
const opsWatchRuns = document.getElementById("ops-watch-runs")
const opsCheckpoints = document.getElementById("ops-checkpoints")
const opsTournament = document.getElementById("ops-tournament")
const navLinks = [...document.querySelectorAll(".network-nav .network-link[href^='#']")]

const AUTO_REFRESH_MS = 5 * 60 * 1000
const REQUEST_TIMEOUT_MS = 15000
const RETRY_DELAYS_MS = [0, 400, 1200]
const CACHE_KEYS = {
  streamHealth: "official-cbb:stream-health",
  bracketPrefix: "official-cbb:bracket:",
  operations: "official-cbb:operations"
}

let activeCard = null
let selectedMatchupId = null
let autoRefreshHandle = null
let stageLabels = []
let activeStageIndex = 0
let freshnessState = {
  state: "loading",
  label: "Checking data",
  detail: "Waiting for first update..."
}

function cssNumber(variableName) {
  const value = getComputedStyle(document.documentElement).getPropertyValue(variableName).trim()
  const parsed = Number.parseFloat(value)
  return Number.isFinite(parsed) ? parsed : 0
}

class DashboardError extends Error {
  constructor(message, options = {}) {
    super(message)
    this.name = "DashboardError"
    this.status = options.status ?? null
    this.requestId = options.requestId ?? null
  }
}

function pct(value) {
  return `${(value * 100).toFixed(1)}%`
}

function wait(ms) {
  return new Promise((resolve) => window.setTimeout(resolve, ms))
}

function cacheKeyForBracket(simulations) {
  return `${CACHE_KEYS.bracketPrefix}${simulations}`
}

function readCache(key) {
  try {
    const raw = window.localStorage.getItem(key)
    if (!raw) {
      return null
    }
    return JSON.parse(raw)
  } catch {
    return null
  }
}

function writeCache(key, payload) {
  try {
    window.localStorage.setItem(
      key,
      JSON.stringify({
        savedAt: new Date().toISOString(),
        payload
      })
    )
  } catch {
    return
  }
}

function formatSavedAt(value) {
  if (!value) {
    return "an earlier session"
  }
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) {
    return "an earlier session"
  }
  return parsed.toLocaleTimeString([], {hour: "numeric", minute: "2-digit"})
}

function formatFreshnessTime(value) {
  if (!value) {
    return "Waiting for first update..."
  }
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) {
    return "Waiting for first update..."
  }
  return `Updated ${parsed.toLocaleTimeString([], {hour: "numeric", minute: "2-digit"})}`
}

function formatStamp(value) {
  if (!value) {
    return "No timestamp yet"
  }
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) {
    return "No timestamp yet"
  }
  return parsed.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit"
  })
}

function setStatusNote(message = "", tone = "muted") {
  statusNote.textContent = message
  statusNote.dataset.tone = tone
}

function setFreshness(state, label, detail) {
  freshnessState = {state, label, detail}
  detailFreshnessBadge.dataset.state = state
  detailFreshnessBadge.textContent = label
  detailFreshnessTime.textContent = detail
}

function setActiveNavLink(targetId) {
  navLinks.forEach((link) => {
    const href = link.getAttribute("href")
    const isActive = href === `#${targetId}`
    link.classList.toggle("is-active", isActive)
    if (isActive) {
      link.setAttribute("aria-current", "page")
    } else {
      link.removeAttribute("aria-current")
    }
  })
}

function profileText(team) {
  const profile = team.profile
  return `Seed ${team.seed} · Rating ${profile.rating.toFixed(1)} · Off ${profile.offense.toFixed(1)} · Def ${profile.defense.toFixed(1)} · Exp ${profile.experience}`
}

function matchupStateText(matchup) {
  if (matchup.state.status !== "live") {
    return matchup.state.label
  }
  const liveBits = [matchup.state.label]
  if (matchup.state.current_period) {
    liveBits.push(matchup.state.current_period)
  }
  if (matchup.state.contest_clock) {
    liveBits.push(matchup.state.contest_clock)
  }
  return liveBits.join(" · ")
}

function setDetail(matchup) {
  selectedMatchupId = matchup.id
  const loser = matchup.team_a.name === matchup.predicted_winner.name
    ? matchup.team_b.name
    : matchup.team_a.name
  detailTitle.textContent = matchup.state.status === "final" && matchup.state.is_official
    ? `${matchup.predicted_winner.name} officially advanced`
    : `${matchup.predicted_winner.name} over ${loser}`
  detailSummary.textContent = matchup.explanation.summary
  detailProbability.textContent = pct(matchup.win_probability)
  detailSimRate.textContent = pct(matchup.simulated_win_pct)
  teamAName.textContent = matchup.team_a.name
  teamAProfile.textContent = profileText(matchup.team_a)
  teamBName.textContent = matchup.team_b.name
  teamBProfile.textContent = profileText(matchup.team_b)
  detailFactors.innerHTML = ""
  matchup.explanation.factors.forEach((factor) => {
    const item = document.createElement("li")
    item.textContent = factor
    detailFactors.appendChild(item)
  })
  setActiveNavLink("insight-jump")
}

function activateCard(card, matchup) {
  if (activeCard) {
    activeCard.classList.remove("is-active")
  }
  activeCard = card
  activeCard.classList.add("is-active")
  setDetail(matchup)
}

function stageLabelIndex(label) {
  return stageLabels.findIndex((value) => value === label)
}

function setStageIndex(index) {
  activeStageIndex = Math.max(0, Math.min(index, Math.max(stageLabels.length - 1, 0)))
  pageShell.dataset.stageIndex = String(activeStageIndex)
  stageRail.querySelectorAll(".stage-button").forEach((button) => {
    button.classList.toggle("is-active", Number(button.dataset.stageIndex) === activeStageIndex)
  })
}

function renderStageRail(payload) {
  const labels = []
  payload.regions.forEach((region) => {
    region.rounds.forEach((round) => {
      if (!labels.includes(round.label)) {
        labels.push(round.label)
      }
    })
  })
  payload.finals.forEach((round) => {
    if (!labels.includes(round.label)) {
      labels.push(round.label)
    }
  })
  stageLabels = labels
  stageRail.innerHTML = ""
  stageLabels.forEach((label, index) => {
    const button = document.createElement("button")
    button.type = "button"
    button.className = "stage-button"
    button.dataset.stageIndex = String(index)
    button.textContent = label
    button.addEventListener("click", () => setStageIndex(index))
    stageRail.appendChild(button)
  })
  setStageIndex(Math.min(activeStageIndex, Math.max(stageLabels.length - 1, 0)))
}

function buildTeamMarkup(team, probability, picked) {
  return `
    <span class="team-meta">
      <span class="seed-pill">${team.seed}</span>
      <span class="team-name">${team.name}</span>
    </span>
    <strong class="team-value">${pct(probability)}</strong>
  `
}

function renderMatchup(matchup) {
  const template = document.getElementById("matchup-template")
  const card = template.content.firstElementChild.cloneNode(true)
  const teamAWinPct = matchup.predicted_winner.name === matchup.team_a.name
    ? matchup.win_probability
    : 1 - matchup.win_probability
  const teamBWinPct = 1 - teamAWinPct
  const isLocked = matchup.state.status === "final" && matchup.state.is_official
  const isLive = matchup.state.status === "live"

  card.dataset.matchupId = matchup.id
  if (isLocked) {
    card.classList.add("is-locked")
  }
  if (isLive) {
    card.classList.add("is-live")
  }

  const chip = card.querySelector(".matchup-chip")
  chip.textContent = `${matchupStateText(matchup)} • ${matchup.region}`

  const teamARow = card.querySelector(".team-a")
  teamARow.innerHTML = buildTeamMarkup(matchup.team_a, teamAWinPct, matchup.predicted_winner.name === matchup.team_a.name)
  teamARow.classList.toggle("is-picked", matchup.predicted_winner.name === matchup.team_a.name)
  teamARow.classList.toggle("is-faded", matchup.predicted_winner.name !== matchup.team_a.name)

  const teamBRow = card.querySelector(".team-b")
  teamBRow.innerHTML = buildTeamMarkup(matchup.team_b, teamBWinPct, matchup.predicted_winner.name === matchup.team_b.name)
  teamBRow.classList.toggle("is-picked", matchup.predicted_winner.name === matchup.team_b.name)
  teamBRow.classList.toggle("is-faded", matchup.predicted_winner.name !== matchup.team_b.name)

  if (matchup.state.team_a_score !== null) {
    teamARow.querySelector(".team-value").textContent = String(matchup.state.team_a_score)
    teamARow.querySelector(".team-value").classList.add("is-score")
  }
  if (matchup.state.team_b_score !== null) {
    teamBRow.querySelector(".team-value").textContent = String(matchup.state.team_b_score)
    teamBRow.querySelector(".team-value").classList.add("is-score")
  }

  const winnerRow = card.querySelector(".winner-row")
  if (isLocked) {
    winnerRow.innerHTML = `
      <span>Official final: ${matchup.predicted_winner.name}</span>
      <span>${matchup.state.team_a_score ?? "-"}-${matchup.state.team_b_score ?? "-"}</span>
    `
  } else if (isLive) {
    winnerRow.innerHTML = `
      <span>Live game • model edge ${matchup.predicted_winner.name}</span>
      <span>${pct(matchup.simulated_win_pct)}</span>
    `
  } else {
    winnerRow.innerHTML = `
      <span>Model pick: ${matchup.predicted_winner.name}</span>
      <span>${pct(matchup.simulated_win_pct)}</span>
    `
  }

  card.addEventListener("click", () => activateCard(card, matchup))
  return card
}

function createRoundRail(rounds) {
  const rail = document.createElement("div")
  rail.className = "round-rail"
  rail.style.setProperty("--column-count", String(rounds.length))

  rounds.forEach((round) => {
    const item = document.createElement("div")
    item.className = "round-rail-item"
    item.innerHTML = `
      <h3 class="round-rail-title">${round.label}</h3>
      <span class="round-rail-meta">${round.matchups.length} matchups</span>
    `
    rail.appendChild(item)
  })

  return rail
}

function createRoundColumn(round, maxGames, localIndex) {
  const column = document.createElement("section")
  column.className = "round-column"
  const stageIndex = stageLabelIndex(round.label)
  column.dataset.stageIndex = String(stageIndex)
  column.dataset.roundIndex = String(localIndex)

  const stack = document.createElement("div")
  stack.className = "matchup-stack"
  const baseCardHeight = cssNumber("--card-height")
  const baseGap = cssNumber("--card-gap")
  const block = baseCardHeight + baseGap
  const totalHeight = ((maxGames - 1) * block) + baseCardHeight
  stack.style.setProperty("--stack-height", `${totalHeight}px`)
  round.matchups.forEach((matchup, matchupIndex) => {
    const card = renderMatchup(matchup)
    const top = (((2 ** localIndex) - 1) * block / 2) + (matchupIndex * ((2 ** localIndex) * block))
    card.style.top = `${top}px`
    if (window.innerWidth > 900) {
      card.style.position = "absolute"
      card.style.left = "0"
      card.style.right = "0"
    }
    stack.appendChild(card)
  })
  column.appendChild(stack)
  return column
}

function createSectionHeader(title, meta) {
  const header = document.createElement("div")
  header.className = "board-section-header"
  header.innerHTML = `
    <h2 class="region-name">${title}</h2>
    <span class="board-section-meta">${meta}</span>
  `
  return header
}

function renderRegion(region) {
  const section = document.createElement("section")
  section.className = "region-board"
  const openingRound = region.rounds[0]
  const teamCount = openingRound ? openingRound.matchups.length * 2 : 0
  section.appendChild(createSectionHeader(region.name, `${teamCount} teams`))
  section.appendChild(createRoundRail(region.rounds))

  const roundBoard = document.createElement("div")
  roundBoard.className = "round-board"
  const grid = document.createElement("div")
  grid.className = "round-board-grid"
  grid.style.setProperty("--column-count", String(region.rounds.length))

  const maxGames = Math.max(...region.rounds.map((round) => round.matchups.length))
  region.rounds.forEach((round, index) => {
    grid.appendChild(createRoundColumn(round, maxGames, index))
  })
  roundBoard.appendChild(grid)
  roundBoard.appendChild(document.createElementNS("http://www.w3.org/2000/svg", "svg")).classList.add("connector-svg")
  section.appendChild(roundBoard)
  return section
}

function renderFinals(rounds) {
  const section = document.createElement("section")
  section.className = "finals-board"
  section.appendChild(createSectionHeader("Finals", "National title path"))
  section.appendChild(createRoundRail(rounds))

  const roundBoard = document.createElement("div")
  roundBoard.className = "round-board"
  const grid = document.createElement("div")
  grid.className = "round-board-grid"
  grid.style.setProperty("--column-count", String(rounds.length))

  const maxGames = Math.max(1, ...rounds.map((round) => round.matchups.length))
  rounds.forEach((round, index) => {
    grid.appendChild(createRoundColumn(round, maxGames, index))
  })
  roundBoard.appendChild(grid)
  roundBoard.appendChild(document.createElementNS("http://www.w3.org/2000/svg", "svg")).classList.add("connector-svg")
  section.appendChild(roundBoard)
  return section
}

function appendConnectorLine(svg, x1, y1, x2, y2) {
  const line = document.createElementNS("http://www.w3.org/2000/svg", "line")
  line.setAttribute("x1", x1.toFixed(1))
  line.setAttribute("y1", y1.toFixed(1))
  line.setAttribute("x2", x2.toFixed(1))
  line.setAttribute("y2", y2.toFixed(1))
  line.setAttribute("class", "connector-line")
  svg.appendChild(line)
}

function drawBoardConnectors(board) {
  const svg = board.querySelector(".connector-svg")
  const columns = [...board.querySelectorAll(".round-column")]
  if (!svg || columns.length < 2 || window.innerWidth <= 900) {
    if (svg) {
      svg.innerHTML = ""
    }
    return
  }

  const boardRect = board.getBoundingClientRect()
  svg.setAttribute("viewBox", `0 0 ${boardRect.width} ${boardRect.height}`)
  svg.innerHTML = ""

  for (let index = 0; index < columns.length - 1; index += 1) {
    const previousCards = [...columns[index].querySelectorAll(".matchup-card")]
    const nextCards = [...columns[index + 1].querySelectorAll(".matchup-card")]
    nextCards.forEach((nextCard, nextIndex) => {
      const topCard = previousCards[nextIndex * 2]
      const bottomCard = previousCards[(nextIndex * 2) + 1]
      if (!topCard || !bottomCard) {
        return
      }

      const topRect = topCard.getBoundingClientRect()
      const bottomRect = bottomCard.getBoundingClientRect()
      const nextRect = nextCard.getBoundingClientRect()

      const xLeft = topRect.right - boardRect.left
      const xRight = nextRect.left - boardRect.left
      const xMid = xLeft + ((xRight - xLeft) / 2)
      const yTop = (topRect.top + topRect.height / 2) - boardRect.top
      const yBottom = (bottomRect.top + bottomRect.height / 2) - boardRect.top
      const yMid = (nextRect.top + nextRect.height / 2) - boardRect.top

      appendConnectorLine(svg, xLeft, yTop, xMid, yTop)
      appendConnectorLine(svg, xLeft, yBottom, xMid, yBottom)
      appendConnectorLine(svg, xMid, yTop, xMid, yBottom)
      appendConnectorLine(svg, xMid, yMid, xRight, yMid)
    })
  }
}

function drawBracketConnectors() {
  bracketGrid.querySelectorAll(".round-board").forEach((board) => {
    drawBoardConnectors(board)
  })
}

function renderEmptyBracket() {
  bracketGrid.innerHTML = `
    <section class="region-board">
      <div class="board-section-header">
        <h2 class="region-name">Waiting for bracket data</h2>
        <span class="board-section-meta">The board will populate after the next successful sync.</span>
      </div>
    </section>
  `
}

function renderBracketPayload(payload) {
  bracketGrid.innerHTML = ""
  activeCard = null
  renderStageRail(payload)

  if ((!payload.regions || payload.regions.length === 0) && (!payload.finals || payload.finals.length === 0)) {
    renderEmptyBracket()
    return
  }

  payload.regions.forEach((region) => bracketGrid.appendChild(renderRegion(region)))
  if (payload.finals && payload.finals.length > 0) {
    bracketGrid.appendChild(renderFinals(payload.finals))
  }
  window.requestAnimationFrame(drawBracketConnectors)
  applySelectedMatchup()
}

function applySelectedMatchup() {
  const preferredCard = selectedMatchupId
    ? bracketGrid.querySelector(`[data-matchup-id="${selectedMatchupId}"]`)
    : null
  if (preferredCard) {
    preferredCard.click()
    return
  }
  const firstCard = bracketGrid.querySelector(".matchup-card")
  if (firstCard) {
    firstCard.click()
  }
}

function renderStreamHealth(health, options = {}) {
  const pillStatus = options.forceStatus ?? health.status
  streamPill.textContent = `Stream ${pillStatus.toUpperCase()}`
  streamPill.dataset.status = pillStatus
  let meta = `${health.active_watch_count} watches · healthy ${health.healthy_watch_count} · overdue ${health.overdue_watch_count} · errors ${health.error_watch_count} · pending ${health.pending_watch_count}`
  if (options.cachedAt) {
    meta += ` · saved ${formatSavedAt(options.cachedAt)}`
  }
  streamMeta.textContent = meta
}

function dataItemMarkup(title, meta, subtle) {
  return `
    <article class="data-item">
      <div class="data-item-top">
        <span class="data-item-title">${title}</span>
        <span class="data-item-meta">${meta}</span>
      </div>
      <p class="data-item-subtle">${subtle}</p>
    </article>
  `
}

function renderOperationalData(data, options = {}) {
  const watches = data.watches ?? []
  const watchRuns = data.watchRuns ?? []
  const checkpoints = data.checkpoints ?? []
  const tournaments = data.tournaments ?? []
  const cachedSuffix = options.cachedAt ? ` Saved ${formatSavedAt(options.cachedAt)}.` : ""

  overviewWatchCount.textContent = String(watches.length)
  const watchTypes = [...new Set(watches.map((watch) => watch.watch_type))].slice(0, 4)
  overviewWatchDetail.textContent = watchTypes.length > 0
    ? `${watchTypes.join(" · ")} coverage.${cachedSuffix}`
    : `No active watch types yet.${cachedSuffix}`

  if (watchRuns.length > 0) {
    const latestRun = watchRuns[0]
    overviewRunTime.textContent = formatSavedAt(latestRun.finished_at || latestRun.started_at)
    overviewRunDetail.textContent = `${latestRun.watch_label} finished ${latestRun.outcome}.${cachedSuffix}`
    opsWatchRuns.innerHTML = watchRuns.slice(0, 4).map((run) => (
      dataItemMarkup(
        run.watch_label,
        formatStamp(run.finished_at || run.started_at),
        `${run.outcome.toUpperCase()} · snapshot ${run.snapshot_id ?? "none"}`
      )
    )).join("")
  } else {
    overviewRunTime.textContent = "--"
    overviewRunDetail.textContent = `Waiting for recent watch activity.${cachedSuffix}`
    opsWatchRuns.innerHTML = `<p class="data-empty">No watch runs recorded yet.${cachedSuffix}</p>`
  }

  if (checkpoints.length > 0) {
    const latestCheckpoint = checkpoints[0]
    overviewCheckpointLabel.textContent = latestCheckpoint.label
    overviewCheckpointDetail.textContent = `${latestCheckpoint.captured_watch_count} watches captured · ${formatStamp(latestCheckpoint.created_at)}.${cachedSuffix}`
    opsCheckpoints.innerHTML = checkpoints.slice(0, 3).map((checkpoint) => (
      dataItemMarkup(
        checkpoint.label,
        formatStamp(checkpoint.created_at),
        `${checkpoint.captured_watch_count} captured watches`
      )
    )).join("")
  } else {
    overviewCheckpointLabel.textContent = "--"
    overviewCheckpointDetail.textContent = `No checkpoints yet.${cachedSuffix}`
    opsCheckpoints.innerHTML = `<p class="data-empty">Create a refresh checkpoint to build a replay trail.${cachedSuffix}</p>`
  }

  if (tournaments.length > 0) {
    const latestTournament = tournaments[0]
    overviewTournamentSeason.textContent = String(latestTournament.season)
    overviewTournamentDetail.textContent = `${latestTournament.game_count} games · ${latestTournament.team_stat_count} team snapshots.${cachedSuffix}`
    opsTournament.innerHTML = dataItemMarkup(
      `${latestTournament.title}`,
      `Season ${latestTournament.season}`,
      `${latestTournament.game_count} games stored · ${latestTournament.team_stat_count} team-stat rows`
    )
  } else {
    overviewTournamentSeason.textContent = "--"
    overviewTournamentDetail.textContent = `No tournament dataset synced yet.${cachedSuffix}`
    opsTournament.innerHTML = `<p class="data-empty">Sync a tournament feed to populate this summary.${cachedSuffix}</p>`
  }

  heroSummary.textContent = `Tracking ${watches.length} official watches, ${checkpoints.length} recent checkpoints, and ${tournaments.length > 0 ? `season ${tournaments[0].season}` : "no synced tournament"} inside one live bracket board.`
}

async function fetchJson(url, options = {}) {
  const {
    method = "GET",
    headers = {},
    body = undefined,
    retries = 2,
    timeoutMs = REQUEST_TIMEOUT_MS
  } = options

  for (let attempt = 0; attempt <= retries; attempt += 1) {
    if (attempt > 0) {
      await wait(RETRY_DELAYS_MS[Math.min(attempt, RETRY_DELAYS_MS.length - 1)])
    }

    const controller = new AbortController()
    const timeoutHandle = window.setTimeout(() => controller.abort(), timeoutMs)

    try {
      const response = await fetch(url, {
        method,
        headers,
        body,
        signal: controller.signal
      })
      window.clearTimeout(timeoutHandle)

      const contentType = response.headers.get("content-type") || ""
      const requestId = response.headers.get("x-request-id")
      let parsed = null
      if (contentType.includes("application/json")) {
        parsed = await response.json()
      } else if (!response.ok) {
        parsed = await response.text()
      }

      if (!response.ok) {
        const detail = typeof parsed === "object" && parsed
          ? parsed.detail || "Request failed."
          : "Request failed."
        const error = new DashboardError(detail, {
          status: response.status,
          requestId: typeof parsed === "object" && parsed ? parsed.request_id || requestId : requestId
        })
        if (response.status >= 500 && attempt < retries) {
          continue
        }
        throw error
      }

      return {
        payload: parsed,
        requestId
      }
    } catch (error) {
      window.clearTimeout(timeoutHandle)
      const isAbort = error.name === "AbortError"
      const normalizedError = error instanceof DashboardError
        ? error
        : new DashboardError(
          isAbort ? "The request timed out." : "The request could not reach the server."
        )
      if ((isAbort || !normalizedError.status || normalizedError.status >= 500) && attempt < retries) {
        continue
      }
      throw normalizedError
    }
  }

  throw new DashboardError("The request could not be completed.")
}

async function loadOperationalData() {
  try {
    const [watchesResponse, watchRunsResponse, checkpointsResponse, tournamentsResponse] = await Promise.all([
      fetchJson("/watches?active_only=true&limit=50"),
      fetchJson("/watch-runs?limit=6"),
      fetchJson("/checkpoints?limit=3"),
      fetchJson("/tournaments")
    ])

    const payload = {
      watches: watchesResponse.payload,
      watchRuns: watchRunsResponse.payload,
      checkpoints: checkpointsResponse.payload,
      tournaments: tournamentsResponse.payload
    }
    renderOperationalData(payload)
    writeCache(CACHE_KEYS.operations, payload)
    return {source: "live"}
  } catch {
    const cached = readCache(CACHE_KEYS.operations)
    if (cached) {
      renderOperationalData(cached.payload, {cachedAt: cached.savedAt})
      return {
        source: "cache",
        notice: `Operational summaries are showing saved data from ${formatSavedAt(cached.savedAt)}.`
      }
    }
    return {
      source: "empty",
      notice: "Operational summaries are still waiting for their first successful load."
    }
  }
}

async function loadBracket() {
  const simulations = Number(simulationCount.value || 10000)
  const hadRenderedBracket = bracketGrid.children.length > 0
  if (!hadRenderedBracket) {
    dashboardStatus.textContent = "Running simulation..."
  }

  try {
    const {payload} = await fetchJson(`/bracket?simulations=${simulations}`)
    renderBracketPayload(payload)
    writeCache(cacheKeyForBracket(simulations), payload)
    dashboardStatus.textContent = `Loaded ${payload.simulations.toLocaleString()} simulations.`
    setFreshness("live", "Live", formatFreshnessTime(new Date().toISOString()))
    return {source: "live"}
  } catch (error) {
    const cached = readCache(cacheKeyForBracket(simulations))
    if (cached) {
      if (!hadRenderedBracket) {
        renderBracketPayload(cached.payload)
      }
      dashboardStatus.textContent = `Showing ${simulations.toLocaleString()} saved simulations while live data catches up.`
      setFreshness("cached", "Cached", `Saved ${formatSavedAt(cached.savedAt)}`)
      return {
        source: hadRenderedBracket ? "current" : "cache",
        notice: `Live bracket update delayed. Showing the last good bracket from ${formatSavedAt(cached.savedAt)}.`
      }
    }
    if (hadRenderedBracket) {
      dashboardStatus.textContent = `Keeping the last rendered ${simulations.toLocaleString()}-simulation bracket on screen.`
      setFreshness("delayed", "Delayed", freshnessState.detail)
      return {
        source: "current",
        notice: "Live bracket update delayed. Keeping the last rendered bracket on screen."
      }
    }
    throw error
  }
}

async function loadStreamHealth() {
  try {
    const {payload} = await fetchJson("/stream-health")
    renderStreamHealth(payload)
    writeCache(CACHE_KEYS.streamHealth, payload)
    return {source: "live"}
  } catch (error) {
    const cached = readCache(CACHE_KEYS.streamHealth)
    if (cached) {
      renderStreamHealth(cached.payload, {
        forceStatus: cached.payload.status === "error" ? "error" : "warn",
        cachedAt: cached.savedAt
      })
      if (freshnessState.state === "loading") {
        setFreshness("cached", "Cached", `Saved ${formatSavedAt(cached.savedAt)}`)
      }
      return {
        source: "cache",
        notice: `Live stream checks are delayed. Showing saved health from ${formatSavedAt(cached.savedAt)}.`
      }
    }
    if (streamMeta.textContent && !streamMeta.textContent.includes("Loading")) {
      streamPill.textContent = "Stream delayed"
      streamPill.dataset.status = "warn"
      if (freshnessState.state === "loading") {
        setFreshness("delayed", "Delayed", "Keeping the last visible dashboard state.")
      }
      return {
        source: "current",
        notice: "Live stream checks are delayed. Keeping the last visible stream state."
      }
    }
    throw error
  }
}

async function refreshOfficialData(options = {}) {
  const quiet = options.quiet ?? false
  refreshDataButton.disabled = true
  if (!quiet) {
  dashboardStatus.textContent = "Refreshing NCAA and ESPN source data..."
  }

  try {
    const {payload} = await fetchJson("/stream/refresh", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({
        force_all_watches: true,
        include_tournament_sync: true,
        create_checkpoint: true,
        checkpoint_label: "Dashboard refresh"
      }),
      retries: 1,
      timeoutMs: 30000
    })

    renderStreamHealth(payload.stream_health)
    writeCache(CACHE_KEYS.streamHealth, payload.stream_health)
    const checkpointText = payload.checkpoint ? ` · checkpoint ${payload.checkpoint.id}` : ""
    dashboardStatus.textContent = `Official data refreshed across ${payload.refreshed_watch_count} watches${checkpointText}.`
    setFreshness("live", "Live", formatFreshnessTime(new Date().toISOString()))
    return {source: "live"}
  } catch (error) {
    if (error.status === 409) {
      setFreshness("delayed", "Delayed", "Another refresh is already running.")
      return {
        source: "busy",
        notice: "Another refresh is already running. Keeping the current dashboard warm."
      }
    }
    if (freshnessState.state === "live") {
      setFreshness("delayed", "Delayed", freshnessState.detail)
    }
    return {
      source: "degraded",
      notice: "Live refresh hit a delay. Keeping the last good data on screen."
    }
  } finally {
    refreshDataButton.disabled = false
  }
}

async function syncDashboard(options = {}) {
  const refreshData = options.refreshData ?? false
  const quietRefresh = options.quietRefresh ?? false
  const notices = []
  setStatusNote()

  if (refreshData) {
    const refreshResult = await refreshOfficialData({quiet: quietRefresh})
    if (refreshResult.notice) {
      notices.push(refreshResult.notice)
    }
  }

  const results = await Promise.allSettled([
    loadStreamHealth(),
    loadOperationalData(),
    loadBracket()
  ])

  results.forEach((result) => {
    if (result.status === "fulfilled" && result.value.notice) {
      notices.push(result.value.notice)
    }
    if (result.status === "rejected") {
      const message = result.reason instanceof Error
        ? result.reason.message
        : "The dashboard could not reach live data."
      notices.push(message)
    }
  })

  if (results.every((result) => result.status === "rejected")) {
    setStatusNote("Live services are temporarily unavailable. The dashboard will recover automatically when the stream responds again.", "error")
    streamPill.textContent = "Stream unavailable"
    streamPill.dataset.status = "error"
    setFreshness("delayed", "Delayed", freshnessState.detail)
    if (!bracketGrid.children.length) {
      dashboardStatus.textContent = "Waiting for the first successful data load..."
      renderEmptyBracket()
    }
    return
  }

  if (notices.length > 0) {
    setStatusNote(notices[0], "warn")
    return
  }

  setStatusNote("Live data is flowing normally.", "muted")
}

function configureAutoRefresh() {
  if (autoRefreshHandle) {
    window.clearInterval(autoRefreshHandle)
    autoRefreshHandle = null
  }
  if (autoRefreshToggle.checked) {
    autoRefreshHandle = window.setInterval(() => {
      syncDashboard({refreshData: true, quietRefresh: true}).catch(() => {
        setStatusNote("Auto refresh is behind schedule. The dashboard will keep retrying quietly.", "warn")
      })
    }, AUTO_REFRESH_MS)
  }
}

reloadButton.addEventListener("click", () => {
  syncDashboard({refreshData: false}).catch(() => {
    setStatusNote("The bracket could not be refreshed just now. Keeping the current view on screen.", "warn")
  })
})

refreshDataButton.addEventListener("click", () => {
  syncDashboard({refreshData: true}).catch(() => {
    setStatusNote("The live refresh could not complete just now. Keeping the current dashboard on screen.", "warn")
  })
})

autoRefreshToggle.addEventListener("change", configureAutoRefresh)
navLinks.forEach((link) => {
  link.addEventListener("click", () => {
    const href = link.getAttribute("href")
    if (href) {
      setActiveNavLink(href.slice(1))
    }
  })
})

const observer = new IntersectionObserver((entries) => {
  const visible = entries
    .filter((entry) => entry.isIntersecting)
    .sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0]
  if (visible?.target?.id) {
    setActiveNavLink(visible.target.id)
  }
}, {
  rootMargin: "-18% 0px -58% 0px",
  threshold: [0.2, 0.45, 0.7]
})

;["top", "board-panel", "stream-jump", "tournament-jump", "insight-jump"].forEach((id) => {
  const target = document.getElementById(id)
  if (target) {
    observer.observe(target)
  }
})

window.addEventListener("resize", () => {
  window.requestAnimationFrame(drawBracketConnectors)
})

configureAutoRefresh()
setActiveNavLink("top")
syncDashboard({refreshData: true, quietRefresh: true}).catch(() => {
  setStatusNote("The dashboard is waiting for its first successful refresh.", "warn")
})
