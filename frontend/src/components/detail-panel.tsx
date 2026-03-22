import { Badge, Divider, Group, Paper, SimpleGrid, Stack, Tabs, Text, Title, UnstyledButton } from "@mantine/core"

import { getModelVerdict } from "../lib/matchup-helpers"
import type {
  BracketEvaluation,
  LiveReport,
  Matchup,
  MatchupConnections,
  StreamHealth
} from "../lib/types"

function pct(value: number): string {
  return `${(value * 100).toFixed(1)}%`
}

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

function profileText(matchupTeam: Matchup["team_a"]): string {
  return `Seed ${matchupTeam.seed}, rating ${matchupTeam.profile.rating.toFixed(1)}, tempo ${matchupTeam.profile.tempo.toFixed(1)}`
}

function scoreOrProbability(matchup: Matchup): string {
  if (matchup.state.team_a_score !== null && matchup.state.team_b_score !== null) {
    return `${matchup.state.team_a_score}-${matchup.state.team_b_score}`
  }

  return pct(matchup.win_probability)
}

function connectionTone(from: Matchup, to: Matchup): "continue" | "ended" {
  const participants = new Set([to.team_a.name, to.team_b.name])
  return participants.has(from.predicted_winner.name) ? "continue" : "ended"
}

function ContextTile({
  matchup,
  highlight,
  onSelect
}: {
  matchup: Matchup
  highlight?: boolean
  onSelect?: (matchup: Matchup) => void
}) {
  const verdict = getModelVerdict(matchup)

  return (
    <UnstyledButton
      className={`matchup-context__tile-hitbox${onSelect ? " is-interactive" : ""}`}
      onClick={onSelect ? () => onSelect(matchup) : undefined}
      disabled={!onSelect}
      aria-label={onSelect ? `Inspect ${matchup.team_a.name} versus ${matchup.team_b.name}` : undefined}
    >
      <Paper className={`matchup-context__tile${highlight ? " is-highlighted" : ""}`} radius="lg" p="md">
        <Group justify="space-between" gap="xs" wrap="nowrap">
          <Text className="matchup-context__tile-kicker">{matchup.round_label}</Text>
          {verdict.status !== "pending" && (
            <span className={`matchup-card__verdict matchup-card__verdict--${verdict.status}`}>
              {verdict.status === "correct" ? "Right" : "Wrong"}
            </span>
          )}
        </Group>
        <div className="matchup-context__tile-body">
          <Text className="matchup-context__tile-team">{matchup.team_a.seed} {matchup.team_a.name}</Text>
          <Text className="matchup-context__tile-team">{matchup.team_b.seed} {matchup.team_b.name}</Text>
        </div>
        <Group justify="space-between" gap="xs" wrap="nowrap">
          <Text className="matchup-context__tile-copy">
            {matchup.state.current_period ?? matchup.state.label}
          </Text>
          <Text className="matchup-context__tile-value">{scoreOrProbability(matchup)}</Text>
        </Group>
      </Paper>
    </UnstyledButton>
  )
}

export function DetailPanel({
  selected,
  connections,
  onSelectRelatedMatchup,
  stream,
  streamLoading,
  latestPulseAt,
  evaluation,
  liveGameCount,
  liveReports
}: {
  selected: Matchup | null
  connections: MatchupConnections
  onSelectRelatedMatchup: (matchup: Matchup) => void
  stream?: StreamHealth
  streamLoading: boolean
  latestPulseAt?: string | null
  evaluation?: BracketEvaluation
  liveGameCount: number
  liveReports: LiveReport[]
}) {
  const tone = selected?.state.status === "final" && selected.state.is_official
    ? "final"
    : selected?.state.status === "live"
      ? "live"
      : "scheduled"
  const verdict = selected ? getModelVerdict(selected) : null
  const liveOrOfficialValue = selected
    ? selected.state.team_a_score !== null && selected.state.team_b_score !== null
      ? `${selected.state.team_a_score}-${selected.state.team_b_score}`
      : selected.state.label
    : "--"
  const winningTeam = selected?.predicted_winner.name
  const selectedGameWindow = selected
    ? selected.state.current_period
      ? `${selected.state.current_period}${selected.state.contest_clock ? ` | ${selected.state.contest_clock}` : ""}`
      : selected.state.label
    : "--"
  const stateDetailLabel = selected?.state.status === "live"
    ? "Live window"
    : selected?.state.status === "final" && selected.state.is_official
      ? "Final result"
      : "Board status"
  const previousConnections = selected
    ? connections.previous.map((matchup) => ({
      matchup,
      tone: connectionTone(matchup, selected)
    }))
    : []
  const nextConnections = selected
    ? connections.next.map((matchup, index) => ({
      matchup,
      tone: index === 0
        ? connectionTone(selected, matchup)
        : connectionTone(connections.next[index - 1], matchup)
    }))
    : []
  const contextClassName = [
    "matchup-context",
    previousConnections.length > 0 ? "matchup-context--has-previous" : "",
    nextConnections.length > 0 ? "matchup-context--has-next" : ""
  ].filter(Boolean).join(" ")

  return (
    <div className="detail-overlay">
      <Paper className="detail-panel detail-panel--featured detail-panel--modal" radius="xl" p="lg">
        <Group justify="space-between" align="start" mb="md">
          <div>
            <Text className="section-kicker">Matchup insight</Text>
            <Title order={2} className="detail-panel__title">
              {selected
                ? selected.state.status === "final" && selected.state.is_official
                  ? `${selected.predicted_winner.name} officially advanced`
                  : `${selected.predicted_winner.name} over ${selected.predicted_winner.name === selected.team_a.name ? selected.team_b.name : selected.team_a.name}`
                : "Select a game"}
            </Title>
          </div>
          <Group gap="xs">
            <Badge variant="light" radius="xl" className={`status-badge status-badge--${tone}`}>
              {selected?.state.label ?? "Waiting"}
            </Badge>
            {verdict?.status !== "pending" && (
              <Badge variant="light" radius="xl" className={`verdict-pill verdict-pill--${verdict?.status}`}>
                {verdict?.label}
              </Badge>
            )}
          </Group>
        </Group>

        <Text className="detail-panel__summary">
          {selected?.explanation.summary ?? "Choose a matchup to inspect the prediction logic and current NCAA plus ESPN source state."}
        </Text>

        {selected && (previousConnections.length > 0 || nextConnections.length > 0) && (
          <div className={contextClassName}>
            {previousConnections.length > 0 && (
              <>
                <div className="matchup-context__lane matchup-context__lane--previous">
                  <Text className="mini-panel__label">Previous two feeders</Text>
                  <div className="matchup-context__stack matchup-context__stack--previous">
                    {previousConnections.map((item, index) => (
                      <ContextTile
                        key={`${item.matchup.id}-previous-${index}`}
                        matchup={item.matchup}
                        onSelect={onSelectRelatedMatchup}
                      />
                    ))}
                  </div>
                </div>
                <div className="matchup-context__branch matchup-context__branch--previous" aria-hidden="true">
                  <span className={`matchup-context__line matchup-context__line--previous-top matchup-context__line--${previousConnections[0]?.tone ?? "ended"}`} />
                  <span className={`matchup-context__line matchup-context__line--previous-bottom matchup-context__line--${previousConnections[1]?.tone ?? "ended"}`} />
                  <span className="matchup-context__line matchup-context__line--previous-spine matchup-context__line--continue" />
                  <span className="matchup-context__line matchup-context__line--previous-trunk matchup-context__line--continue" />
                </div>
              </>
            )}

            <div className="matchup-context__focus">
              <Text className="mini-panel__label">Current game</Text>
              <ContextTile matchup={selected} highlight onSelect={onSelectRelatedMatchup} />
            </div>

            {nextConnections.length > 0 && (
              <>
                <div className="matchup-context__branch matchup-context__branch--next" aria-hidden="true">
                  <span className={`matchup-context__line matchup-context__line--next-primary matchup-context__line--${nextConnections[0]?.tone ?? "ended"}`} />
                  {nextConnections[1] && (
                    <>
                      <span className={`matchup-context__line matchup-context__line--next-secondary matchup-context__line--${nextConnections[1].tone}`} />
                      <span className={`matchup-context__line matchup-context__line--next-spine matchup-context__line--${nextConnections[1].tone}`} />
                    </>
                  )}
                </div>
                <div className="matchup-context__lane matchup-context__lane--next">
                  <Text className="mini-panel__label">Next two linked games</Text>
                  <div className="matchup-context__stack matchup-context__stack--next">
                    {nextConnections.map((item, index) => (
                      <ContextTile
                        key={`${item.matchup.id}-next-${index}`}
                        matchup={item.matchup}
                        onSelect={onSelectRelatedMatchup}
                      />
                    ))}
                  </div>
                </div>
              </>
            )}
          </div>
        )}

        <Tabs defaultValue="forecast" className="detail-tabs" mt="md">
          <Tabs.List grow>
            <Tabs.Tab value="forecast">Forecast</Tabs.Tab>
            <Tabs.Tab value="telemetry">Telemetry</Tabs.Tab>
          </Tabs.List>

          <Tabs.Panel value="forecast" pt="md">
            <SimpleGrid cols={{ base: 1, xs: 3 }} spacing="md">
              <Paper className="stat-tile" radius="lg" p="md">
                <Text className="stat-tile__label">Win probability</Text>
                <Text className="stat-tile__value">{selected ? pct(selected.win_probability) : "--"}</Text>
                <Text className="stat-tile__copy">Model edge</Text>
              </Paper>
              <Paper className="stat-tile" radius="lg" p="md">
                <Text className="stat-tile__label">Simulated share</Text>
                <Text className="stat-tile__value">{selected ? pct(selected.simulated_win_pct) : "--"}</Text>
                <Text className="stat-tile__copy">Simulation result</Text>
              </Paper>
              <Paper className="stat-tile" radius="lg" p="md">
                <Text className="stat-tile__label">Game state</Text>
                <Text className="stat-tile__value stat-tile__value--compact">{liveOrOfficialValue}</Text>
                <Text className="stat-tile__copy">{stateDetailLabel}</Text>
              </Paper>
            </SimpleGrid>

            <div className="detail-panel__team-grid detail-panel__team-grid--modal">
              <Paper
                className={`detail-team-card${winningTeam === selected?.team_a.name ? " is-picked" : ""}`}
                radius="lg"
                p="md"
              >
                <Text className="mini-panel__label">Team A</Text>
                <Text fw={700}>{selected?.team_a.name ?? "--"}</Text>
                <Text className="mini-panel__copy">{selected ? profileText(selected.team_a) : "--"}</Text>
              </Paper>
              <Paper
                className={`detail-team-card${winningTeam === selected?.team_b.name ? " is-picked" : ""}`}
                radius="lg"
                p="md"
              >
                <Text className="mini-panel__label">Team B</Text>
                <Text fw={700}>{selected?.team_b.name ?? "--"}</Text>
                <Text className="mini-panel__copy">{selected ? profileText(selected.team_b) : "--"}</Text>
              </Paper>
            </div>

            <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="md" className="detail-meta-grid" mt="md">
              <Paper className="detail-meta-card" radius="lg" p="md">
                <Text className="mini-panel__label">Round</Text>
                <Text fw={700}>{selected?.round_label ?? "--"}</Text>
              </Paper>
              <Paper className="detail-meta-card" radius="lg" p="md">
                <Text className="mini-panel__label">Region</Text>
                <Text fw={700}>{selected?.region ?? "--"}</Text>
              </Paper>
              <Paper className="detail-meta-card" radius="lg" p="md">
                <Text className="mini-panel__label">{stateDetailLabel}</Text>
                <Text fw={700}>{selectedGameWindow}</Text>
              </Paper>
            </SimpleGrid>

            <Divider my="md" color="rgba(255,255,255,0.08)" />

            <Stack gap="xs">
              <Text className="mini-panel__label">Model factors</Text>
              {(selected?.explanation.factors ?? []).length > 0
                ? (selected?.explanation.factors ?? []).slice(0, 3).map((factor) => (
                  <Paper key={factor} className="factor-pill" radius="lg" p="sm">
                    <Text className="detail-panel__factor">{factor}</Text>
                  </Paper>
                ))
                : (
                  <Text className="detail-panel__empty-copy">
                    Model factors will appear here once a matchup is selected.
                  </Text>
                )}
              <Text className="detail-panel__empty-copy">
                Lineup effects are inferred from public participation trends unless the model explicitly cites official championship reporting.
              </Text>
            </Stack>
          </Tabs.Panel>

          <Tabs.Panel value="telemetry" pt="md">
            <SimpleGrid cols={{ base: 2, sm: 4 }} spacing="md" className="detail-metrics-grid">
              <Paper className="detail-meta-card" radius="lg" p="md">
                <Text className="mini-panel__label">Stream</Text>
                <Text fw={700}>{streamLoading ? "Checking..." : stream?.status?.toUpperCase() ?? "--"}</Text>
              </Paper>
              <Paper className="detail-meta-card" radius="lg" p="md">
                <Text className="mini-panel__label">Live games</Text>
                <Text fw={700}>{liveGameCount}</Text>
              </Paper>
              <Paper className="detail-meta-card" radius="lg" p="md">
                <Text className="mini-panel__label">Model record</Text>
                <Text fw={700}>{evaluation?.evaluated_games ? `${evaluation.correct_picks}/${evaluation.evaluated_games}` : "--"}</Text>
              </Paper>
              <Paper className="detail-meta-card" radius="lg" p="md">
                <Text className="mini-panel__label">Latest sync</Text>
                <Text fw={700}>{formatTime(latestPulseAt)}</Text>
              </Paper>
            </SimpleGrid>

            <Divider my="md" color="rgba(255,255,255,0.08)" />

            <Stack gap="sm">
              <Text className="mini-panel__label">Latest matchup report</Text>
              {liveReports.length === 0 && (
                <Text className="detail-panel__empty-copy">
                  Matchup-specific reports will appear here as scores, model swings, and final verdicts change.
                </Text>
              )}
              {liveReports.slice(0, 1).map((report) => (
                <Paper key={report.id} className={`pulse-row pulse-row--${report.tone}`} radius="lg" p="sm">
                  <Text fw={700}>{report.title}</Text>
                  <Text className="pulse-row__copy">{report.message}</Text>
                  <Text className="pulse-row__copy">{formatTime(report.createdAt)}</Text>
                </Paper>
              ))}
            </Stack>
          </Tabs.Panel>
        </Tabs>
      </Paper>
    </div>
  )
}
