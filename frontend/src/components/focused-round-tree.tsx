import { Text } from "@mantine/core"
import {
  type CSSProperties,
  type RefObject,
  useLayoutEffect,
  useMemo,
  useRef,
  useState
} from "react"

import type { Matchup, Round } from "../lib/types"
import { MatchupCard, type MatchupLayout } from "./matchup-card"

const COLUMN_HEADER_HEIGHT = 72

type ConnectorPath = {
  d: string
  tone: "continue" | "ended"
}

function roundLayout(round: Round, compactCards: boolean): MatchupLayout {
  if (compactCards) {
    return round.matchups.length <= 2 ? "balanced" : "compact"
  }
  if (round.matchups.length <= 1) {
    return "feature"
  }
  if (round.matchups.length <= 2) {
    return "spotlight"
  }
  if (round.matchups.length === 3) {
    return "balanced"
  }
  return "compact"
}

function layoutHeight(layout: MatchupLayout): number {
  switch (layout) {
    case "compact":
      return 182
    case "balanced":
      return 206
    case "spotlight":
      return 228
    case "feature":
      return 260
    default:
      return 182
  }
}

function slotCenter(slotHeight: number, roundIndex: number, matchupIndex: number): number {
  return COLUMN_HEADER_HEIGHT
    + ((((2 ** roundIndex) - 1) * slotHeight) / 2)
    + (matchupIndex * ((2 ** roundIndex) * slotHeight))
    + (slotHeight / 2)
}

function advancingName(matchup: Matchup): string {
  return matchup.predicted_winner.name
}

function rowCenter(card: HTMLElement, index: number): number {
  const rows = Array.from(card.querySelectorAll<HTMLElement>(".matchup-team"))
  const targetRow = rows[index]

  if (!targetRow) {
    const rect = card.getBoundingClientRect()
    return rect.top + (rect.height / 2)
  }

  const rowRect = targetRow.getBoundingClientRect()
  return rowRect.top + (rowRect.height / 2)
}

function useConnectorModel(
  boardRef: RefObject<HTMLDivElement | null>,
  currentRound: Round,
  nextRound: Round | null
) {
  const [paths, setPaths] = useState<ConnectorPath[]>([])

  useLayoutEffect(() => {
    const board = boardRef.current
    if (!board || !nextRound) {
      setPaths([])
      return
    }

    const update = () => {
      const leftCards = Array.from(board.querySelectorAll<HTMLElement>("[data-tree-column='left'] .matchup-card"))
      const rightCards = Array.from(board.querySelectorAll<HTMLElement>("[data-tree-column='right'] .matchup-card"))
      const boardRect = board.getBoundingClientRect()
      const nextPaths: ConnectorPath[] = []

      rightCards.forEach((nextCard, nextIndex) => {
        const topCard = leftCards[nextIndex * 2]
        const bottomCard = leftCards[(nextIndex * 2) + 1]
        const topMatchup = currentRound.matchups[nextIndex * 2]
        const bottomMatchup = currentRound.matchups[(nextIndex * 2) + 1]
        const nextMatchup = nextRound.matchups[nextIndex]

        if (!topCard || !bottomCard || !nextMatchup) {
          return
        }

        const participants = new Set([
          nextMatchup.team_a.name,
          nextMatchup.team_b.name
        ])
        const topWinnerIsTeamA = advancingName(topMatchup) === topMatchup.team_a.name
        const bottomWinnerIsTeamA = advancingName(bottomMatchup) === bottomMatchup.team_a.name

        const topRect = topCard.getBoundingClientRect()
        const bottomRect = bottomCard.getBoundingClientRect()
        const nextRect = nextCard.getBoundingClientRect()

        const xLeftTop = topRect.right - boardRect.left
        const xLeftBottom = bottomRect.right - boardRect.left
        const xRight = nextRect.left - boardRect.left
        const xMid = xLeftTop + ((xRight - xLeftTop) * 0.58)
        const xEnded = xLeftTop + ((xRight - xLeftTop) * 0.28)
        const topWinnerY = rowCenter(topCard, topWinnerIsTeamA ? 0 : 1) - boardRect.top
        const topLoserY = rowCenter(topCard, topWinnerIsTeamA ? 1 : 0) - boardRect.top
        const bottomWinnerY = rowCenter(bottomCard, bottomWinnerIsTeamA ? 0 : 1) - boardRect.top
        const bottomLoserY = rowCenter(bottomCard, bottomWinnerIsTeamA ? 1 : 0) - boardRect.top
        const nextTopEntry = (nextRect.top + (nextRect.height * 0.36)) - boardRect.top
        const nextBottomEntry = (nextRect.top + (nextRect.height * 0.64)) - boardRect.top

        if (participants.has(advancingName(topMatchup))) {
          nextPaths.push({
            d: `M ${xLeftTop} ${topWinnerY} H ${xMid} V ${nextTopEntry} H ${xRight}`,
            tone: "continue"
          })
        } else {
          nextPaths.push({
            d: `M ${xLeftTop} ${topWinnerY} H ${xEnded}`,
            tone: "ended"
          })
        }

        nextPaths.push({
          d: `M ${xLeftTop} ${topLoserY} H ${xEnded}`,
          tone: "ended"
        })

        if (participants.has(advancingName(bottomMatchup))) {
          nextPaths.push({
            d: `M ${xLeftBottom} ${bottomWinnerY} H ${xMid} V ${nextBottomEntry} H ${xRight}`,
            tone: "continue"
          })
        } else {
          nextPaths.push({
            d: `M ${xLeftBottom} ${bottomWinnerY} H ${xEnded}`,
            tone: "ended"
          })
        }

        nextPaths.push({
          d: `M ${xLeftBottom} ${bottomLoserY} H ${xEnded}`,
          tone: "ended"
        })
      })

      setPaths(nextPaths)
    }

    update()
    const observer = new ResizeObserver(update)
    observer.observe(board)
    window.addEventListener("resize", update)

    return () => {
      observer.disconnect()
      window.removeEventListener("resize", update)
    }
  }, [boardRef, currentRound, nextRound])

  return paths
}

export function FocusedRoundTree({
  currentRound,
  nextRound,
  selectedId,
  compactCards,
  stacked,
  onSelect
}: {
  currentRound: Round
  nextRound: Round | null
  selectedId: string | null
  compactCards: boolean
  stacked?: boolean
  onSelect: (matchup: Matchup) => void
}) {
  const boardRef = useRef<HTMLDivElement | null>(null)
  const currentLayout = useMemo(
    () => roundLayout(currentRound, stacked ? false : compactCards),
    [compactCards, currentRound, stacked]
  )
  const nextLayout = useMemo(
    () => (nextRound ? roundLayout(nextRound, stacked ? false : compactCards) : "balanced"),
    [compactCards, nextRound, stacked]
  )
  const currentHeight = layoutHeight(currentLayout)
  const nextHeight = layoutHeight(nextLayout)
  const slotHeight = useMemo(() => {
    const tallestCard = Math.max(currentHeight, nextHeight)

    if (currentLayout === "compact" || nextLayout === "compact") {
      return tallestCard + 46
    }

    if (currentLayout === "balanced" || nextLayout === "balanced") {
      return tallestCard + 54
    }

    return tallestCard + 62
  }, [currentHeight, currentLayout, nextHeight, nextLayout])
  const paths = useConnectorModel(boardRef, currentRound, nextRound)

  const treeHeight = useMemo(() => {
    const currentBottom = currentRound.matchups.reduce((highest, _matchup, matchupIndex) => {
      const center = slotCenter(slotHeight, 0, matchupIndex)
      return Math.max(highest, center + (currentHeight / 2))
    }, COLUMN_HEADER_HEIGHT + currentHeight)

    const nextBottom = nextRound
      ? nextRound.matchups.reduce((highest, _matchup, matchupIndex) => {
        const center = slotCenter(slotHeight, 1, matchupIndex)
        return Math.max(highest, center + (nextHeight / 2))
      }, COLUMN_HEADER_HEIGHT + nextHeight)
      : 0

    return Math.max(currentBottom, nextBottom) + 28
  }, [currentHeight, currentRound.matchups, nextHeight, nextRound, slotHeight])

  if (stacked) {
    return (
      <div className="round-tree round-tree--stacked">
        <section className="round-tree__stack">
          <div className="round-tree__stack-header">
            <Text className="round-tree__column-kicker">Active round</Text>
            <Text className="round-tree__column-title">{currentRound.label}</Text>
            <Text className="round-tree__column-copy">
              {currentRound.matchups.length} {currentRound.matchups.length === 1 ? "game" : "games"}
            </Text>
          </div>
          <div className="round-tree__stack-list">
            {currentRound.matchups.map((matchup) => (
              <MatchupCard
                key={matchup.id}
                matchup={matchup}
                selected={selectedId === matchup.id}
                onSelect={onSelect}
                compact={false}
                layout={currentLayout}
              />
            ))}
          </div>
        </section>

        {nextRound && (
          <section className="round-tree__stack round-tree__stack--next">
            <div className="round-tree__stack-bridge">
              <span className="round-tree__stack-bridge-line" aria-hidden="true" />
              <Text className="round-tree__stack-bridge-copy">Advances into next round</Text>
              <span className="round-tree__stack-bridge-line" aria-hidden="true" />
            </div>
            <div className="round-tree__stack-header">
              <Text className="round-tree__column-kicker">Next round</Text>
              <Text className="round-tree__column-title">{nextRound.label}</Text>
              <Text className="round-tree__column-copy">
                Full-width cards keep padding clean when the screen gets tight.
              </Text>
            </div>
            <div className="round-tree__stack-list">
              {nextRound.matchups.map((matchup) => (
                <MatchupCard
                  key={matchup.id}
                  matchup={matchup}
                  selected={selectedId === matchup.id}
                  onSelect={onSelect}
                  compact={false}
                  layout={nextLayout}
                />
              ))}
            </div>
          </section>
        )}
      </div>
    )
  }

  return (
    <div
      ref={boardRef}
      className={`round-tree${nextRound ? "" : " round-tree--single"}`}
      style={{ ["--tree-height" as string]: `${treeHeight}px` } as CSSProperties}
    >
      {nextRound && (
        <svg className="round-tree__connectors" aria-hidden="true">
          {paths.map((path, index) => (
            <path
              key={`${currentRound.slug}-${nextRound.slug}-connector-${index}`}
              d={path.d}
              className={`round-tree__connector round-tree__connector--${path.tone}`}
            />
          ))}
        </svg>
      )}

      <div className="round-tree__column" data-tree-column="left">
        <div className="round-tree__column-header">
          <Text className="round-tree__column-kicker">Active round</Text>
          <Text className="round-tree__column-title">{currentRound.label}</Text>
          <Text className="round-tree__column-copy">
            {currentRound.matchups.length} {currentRound.matchups.length === 1 ? "game" : "games"}
          </Text>
        </div>

        {currentRound.matchups.map((matchup, matchupIndex) => {
          const center = slotCenter(slotHeight, 0, matchupIndex)
          const top = center - (currentHeight / 2)

          return (
            <div
              key={matchup.id}
              className="round-tree__slot"
              style={{ top, minHeight: currentHeight } as CSSProperties}
            >
              <MatchupCard
                matchup={matchup}
                selected={selectedId === matchup.id}
                onSelect={onSelect}
                compact={compactCards}
                layout={currentLayout}
              />
            </div>
          )
        })}
      </div>

      {nextRound && (
        <div className="round-tree__column round-tree__column--next" data-tree-column="right">
          <div className="round-tree__column-header">
            <Text className="round-tree__column-kicker">Next round</Text>
            <Text className="round-tree__column-title">{nextRound.label}</Text>
            <Text className="round-tree__column-copy">
              Solid branches advance. Dashed branches end here.
            </Text>
          </div>

          {nextRound.matchups.map((matchup, matchupIndex) => {
            const center = slotCenter(slotHeight, 1, matchupIndex)
            const top = center - (nextHeight / 2)

            return (
              <div
                key={matchup.id}
                className="round-tree__slot"
                style={{ top, minHeight: nextHeight } as CSSProperties}
              >
                <MatchupCard
                  matchup={matchup}
                  selected={selectedId === matchup.id}
                  onSelect={onSelect}
                  compact={compactCards}
                  layout={nextLayout}
                />
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
