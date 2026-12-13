import { Badge, Paper, Text, UnstyledButton } from "@mantine/core"
import type { CSSProperties } from "react"

import { getModelVerdict } from "../lib/matchup-helpers"
import type { Matchup, MatchupState } from "../lib/types"

export type MatchupLayout = "compact" | "balanced" | "spotlight" | "feature"

function pct(value: number): string {
  return `${(value * 100).toFixed(1)}%`
}

function stateTone(state: MatchupState): "scheduled" | "live" | "final" {
  if (state.status === "final" && state.is_official) {
    return "final"
  }
  if (state.status === "live") {
    return "live"
  }
  return "scheduled"
}

function stateLabel(matchup: Matchup): string {
  if (matchup.state.status === "live") {
    const parts = [matchup.state.label]
    if (matchup.state.current_period) {
      parts.push(matchup.state.current_period)
    }
    if (matchup.state.contest_clock) {
      parts.push(matchup.state.contest_clock)
    }
    return parts.join(" | ")
  }

  return matchup.state.label
}

function compactTeamName(name: string): string {
  const shortened = name
    .replace(/\s*\([^)]*\)/g, "")
    .replace(/\bSaint\b/g, "St.")
    .replace(/\bState\b/g, "St.")
    .replace(/\bMount\b/g, "Mt.")
    .replace(/\bNorth\b/g, "N.")
    .replace(/\bSouth\b/g, "S.")
    .replace(/\bEast\b/g, "E.")
    .replace(/\bWest\b/g, "W.")
    .replace(/\bNorthern\b/g, "N.")
    .replace(/\bSouthern\b/g, "S.")
    .replace(/\bEastern\b/g, "E.")
    .replace(/\bWestern\b/g, "W.")
    .replace(/\s{2,}/g, " ")
    .trim()

  return shortened || name
}

function compactStateLabel(matchup: Matchup): string {
  if (matchup.state.status === "final" && matchup.state.is_official) {
    return "Final"
  }
  if (matchup.state.status === "live") {
    return matchup.state.current_period ?? matchup.state.label
  }
  return "Projected"
}

function summaryLabel(matchup: Matchup): string {
  if (matchup.state.status === "final" && matchup.state.is_official) {
    return "Official result"
  }
  if (matchup.state.status === "live") {
    return "Live state"
  }
  return "Model read"
}

export function MatchupCard({
  matchup,
  selected,
  onSelect,
  compact = false,
  layout = "balanced"
}: {
  matchup: Matchup
  selected: boolean
  onSelect: (matchup: Matchup, anchorElement?: HTMLElement | null) => void
  compact?: boolean
  layout?: MatchupLayout
}) {
  const winnerName = matchup.predicted_winner.name
  const teamAProbability = winnerName === matchup.team_a.name
    ? matchup.win_probability
    : 1 - matchup.win_probability
  const teamAValue = matchup.state.team_a_score ?? pct(teamAProbability)
  const teamBValue = matchup.state.team_b_score ?? pct(1 - teamAProbability)
  const tone = stateTone(matchup.state)
  const teamADisplayName = compact ? compactTeamName(matchup.team_a.name) : matchup.team_a.name
  const teamBDisplayName = compact ? compactTeamName(matchup.team_b.name) : matchup.team_b.name
  const badgeCopy = compact ? compactStateLabel(matchup) : stateLabel(matchup)
  const winningProbability = Math.max(teamAProbability, 1 - teamAProbability)
  const ratingGap = Math.abs(matchup.team_a.profile.rating - matchup.team_b.profile.rating)
  const paceValue = ((matchup.team_a.profile.tempo + matchup.team_b.profile.tempo) / 2).toFixed(1)
  const projectedEdgeCopy = matchup.state.team_a_score !== null && matchup.state.team_b_score !== null
    ? `${teamAValue}-${teamBValue}`
    : pct(winningProbability)
  const summaryClamp = layout === "feature" ? 3 : 2
  const footerCopy = compact
    ? matchup.state.status === "final" && matchup.state.is_official
      ? "Official"
      : matchup.state.status === "live"
        ? "Live"
        : "Projection"
    : matchup.state.status === "final" && matchup.state.is_official
      ? `Official: ${winnerName} advanced`
      : matchup.state.status === "live"
        ? `Live edge: ${winnerName}`
        : `Projection: ${winnerName}`
  const layoutClassName = `matchup-card--${layout}`
  const sharedFacts = [
    {
      label: layout === "feature" ? "Projected winner" : "Inside edge",
      value: winnerName,
      copy: layout === "feature"
        ? `${pct(winningProbability)} to advance`
        : `${pct(winningProbability)} model lean`
    },
    {
      label: "Rating gap",
      value: ratingGap.toFixed(1),
      copy: "Net strength"
    },
    {
      label: "Avg tempo",
      value: paceValue,
      copy: "Possessions"
    }
  ]
  const visibleFacts = layout === "feature"
    ? sharedFacts
    : layout === "spotlight"
      ? sharedFacts.slice(0, 2)
      : layout === "balanced"
        ? sharedFacts.slice(0, 1)
      : []
  const showSummary = layout === "spotlight" || layout === "feature"
  const verdict = getModelVerdict(matchup)

  return (
    <UnstyledButton
      className="matchup-card-hitbox"
      onClick={(event) => onSelect(matchup, event.currentTarget)}
      aria-pressed={selected}
      aria-label={`Inspect ${matchup.team_a.name} versus ${matchup.team_b.name}`}
    >
      <Paper
        className={`matchup-card matchup-card--${tone}${selected ? " is-selected" : ""}${compact ? " matchup-card--compact" : ""} ${layoutClassName}`}
        radius="xl"
      >
        <div className="matchup-card__header">
          <Badge variant="light" radius="xl" className={`matchup-card__badge matchup-card__badge--${tone}`}>
            {badgeCopy}
          </Badge>
          <div className="matchup-card__header-meta">
            {verdict.status !== "pending" && (
              <span className={`matchup-card__verdict matchup-card__verdict--${verdict.status}`}>
                {verdict.status === "correct" ? "Right" : "Wrong"}
              </span>
            )}
          </div>
        </div>

        <div className="matchup-card__body">
          <div className={`matchup-team${winnerName === matchup.team_a.name ? " is-picked" : ""}`}>
            <div className="matchup-team__identity">
              <span className="matchup-team__seed">{matchup.team_a.seed}</span>
              <Text truncate={compact ? false : "end"} className="matchup-team__name">{teamADisplayName}</Text>
            </div>
            <Text className={`matchup-team__value${matchup.state.team_a_score !== null ? " is-score" : ""}`}>{teamAValue}</Text>
          </div>

          <div className={`matchup-team${winnerName === matchup.team_b.name ? " is-picked" : ""}`}>
            <div className="matchup-team__identity">
              <span className="matchup-team__seed">{matchup.team_b.seed}</span>
              <Text truncate={compact ? false : "end"} className="matchup-team__name">{teamBDisplayName}</Text>
            </div>
            <Text className={`matchup-team__value${matchup.state.team_b_score !== null ? " is-score" : ""}`}>{teamBValue}</Text>
          </div>
        </div>

        {visibleFacts.length > 0 && (
          <div className="matchup-card__insight">
            {visibleFacts.map((fact) => (
            <div
              key={`${matchup.id}-${fact.label}`}
              className={`matchup-card__stat${fact.label === "Inside edge" || fact.label === "Projected winner" ? "" : " matchup-card__stat--meta"}`}
            >
              <Text className="matchup-card__stat-label">{fact.label}</Text>
              <Text className="matchup-card__stat-value">{fact.value}</Text>
              <Text className="matchup-card__stat-copy">{fact.copy}</Text>
            </div>
            ))}
          </div>
        )}

        <div
          className="matchup-card__meter"
          aria-hidden="true"
          style={{
            gridTemplateColumns: `${teamAProbability * 100}% ${(1 - teamAProbability) * 100}%`
          } as CSSProperties}
        >
          <div className={`matchup-card__meter-fill matchup-card__meter-fill--team-a${winnerName === matchup.team_a.name ? " is-picked" : ""}`} />
          <div className={`matchup-card__meter-fill matchup-card__meter-fill--team-b${winnerName === matchup.team_b.name ? " is-picked" : ""}`} />
        </div>

        <div className="matchup-card__footer">
          <div className="matchup-card__footer-main">
            <Text truncate={compact || layout === "compact" ? false : "end"} className="matchup-card__footer-copy">
              {footerCopy}
            </Text>
            {showSummary && (
              <div className="matchup-card__summary">
                <Text className="matchup-card__summary-label">{summaryLabel(matchup)}</Text>
                <Text lineClamp={summaryClamp} className="matchup-card__summary-copy">
                  {matchup.explanation.summary}
                </Text>
              </div>
            )}
          </div>
          <div className="matchup-card__footer-side">
            <Text className="matchup-card__footer-side-label">
              {matchup.state.team_a_score !== null && matchup.state.team_b_score !== null ? "Score" : "Sim win rate"}
            </Text>
            <Text className="matchup-card__footer-value">
              {matchup.state.team_a_score !== null && matchup.state.team_b_score !== null
                ? `${matchup.state.team_a_score}-${matchup.state.team_b_score}`
                : pct(matchup.simulated_win_pct)}
            </Text>
            {layout === "feature" && (
              <Text className="matchup-card__footer-side-copy">{projectedEdgeCopy}</Text>
            )}
          </div>
        </div>
      </Paper>
    </UnstyledButton>
  )
}
