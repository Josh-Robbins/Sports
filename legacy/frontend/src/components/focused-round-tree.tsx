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
  id: string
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

function cardCenter(rect: DOMRect): number {
  return rect.top + (rect.height / 2)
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

function roundCenters(rounds: Round[], slotHeight: number): number[][] {
  return rounds.reduce<number[][]>((centers, round, roundIndex) => {
    if (roundIndex === 0) {
      centers.push(
        round.matchups.map((_matchup, matchupIndex) => slotCenter(slotHeight, 0, matchupIndex))
      )
      return centers
    }

    const previousCenters = centers[roundIndex - 1] ?? []
    centers.push(
      round.matchups.map((_matchup, matchupIndex) => {
        const topCenter = previousCenters[matchupIndex * 2]
        const bottomCenter = previousCenters[(matchupIndex * 2) + 1]

        if (typeof topCenter === "number" && typeof bottomCenter === "number") {
          return (topCenter + bottomCenter) / 2
        }

        return slotCenter(slotHeight, roundIndex, matchupIndex)
      })
    )
    return centers
  }, [])
}

function centersEqual(left: number[][], right: number[][]): boolean {
  if (left.length !== right.length) {
    return false
  }

  return left.every((column, columnIndex) => {
    const otherColumn = right[columnIndex]

    if (!otherColumn || column.length !== otherColumn.length) {
      return false
    }

    return column.every((value, valueIndex) => Math.abs(value - otherColumn[valueIndex]) < 0.5)
  })
}

function heightsEqual(left: number[][], right: number[][]): boolean {
  if (left.length !== right.length) {
    return false
  }

  return left.every((column, columnIndex) => {
    const otherColumn = right[columnIndex]

    if (!otherColumn || column.length !== otherColumn.length) {
      return false
    }

    return column.every((value, valueIndex) => Math.abs(value - otherColumn[valueIndex]) < 0.5)
  })
}

function columnKicker(position: number, focusIndex: number, total: number): string {
  if (total === 1) {
    return "Selected round"
  }

  const relative = position - focusIndex

  if (relative === 0) {
    return "Focus round"
  }

  if (relative === -1) {
    return "Previous round"
  }

  if (relative === 1) {
    return "Next round"
  }

  return relative < 0 ? `${Math.abs(relative)} rounds back` : `${relative} rounds ahead`
}

function useConnectorModel(
  boardRef: RefObject<HTMLDivElement | null>,
  rounds: Round[]
) {
  const [paths, setPaths] = useState<ConnectorPath[]>([])

  useLayoutEffect(() => {
    const board = boardRef.current
    if (!board || rounds.length < 2) {
      setPaths([])
      return
    }

    const update = () => {
      const boardRect = board.getBoundingClientRect()
      const nextPaths: ConnectorPath[] = []

      rounds.slice(0, -1).forEach((currentRound, roundIndex) => {
        const nextRound = rounds[roundIndex + 1]
        const leftCards = Array.from(board.querySelectorAll<HTMLElement>(`[data-tree-column='${roundIndex}'] .matchup-card`))
        const rightCards = Array.from(board.querySelectorAll<HTMLElement>(`[data-tree-column='${roundIndex + 1}'] .matchup-card`))

        rightCards.forEach((nextCard, nextIndex) => {
          const topCard = leftCards[nextIndex * 2]
          const bottomCard = leftCards[(nextIndex * 2) + 1]
          const topMatchup = currentRound.matchups[nextIndex * 2]
          const bottomMatchup = currentRound.matchups[(nextIndex * 2) + 1]
          const nextMatchup = nextRound.matchups[nextIndex]

          if (!topCard || !bottomCard || !topMatchup || !bottomMatchup || !nextMatchup) {
            return
          }

          const participants = new Set([
            nextMatchup.team_a.name,
            nextMatchup.team_b.name
          ])

          const topRect = topCard.getBoundingClientRect()
          const bottomRect = bottomCard.getBoundingClientRect()
          const nextRect = nextCard.getBoundingClientRect()

          const xLeftTop = topRect.right - boardRect.left
          const xLeftBottom = bottomRect.right - boardRect.left
          const xRight = nextRect.left - boardRect.left
          const xMid = xLeftTop + ((xRight - xLeftTop) / 2)
          const xEnded = xLeftTop + ((xRight - xLeftTop) * 0.34)
          const topCenterY = cardCenter(topRect) - boardRect.top
          const bottomCenterY = cardCenter(bottomRect) - boardRect.top
          const nextCenterY = cardCenter(nextRect) - boardRect.top

          if (participants.has(advancingName(topMatchup))) {
            nextPaths.push({
              id: `${currentRound.slug}-${nextRound.slug}-${nextMatchup.id}-top-continue`,
              d: `M ${xLeftTop} ${topCenterY} H ${xMid} V ${nextCenterY} H ${xRight}`,
              tone: "continue"
            })
          } else {
            nextPaths.push({
              id: `${currentRound.slug}-${nextRound.slug}-${nextMatchup.id}-top-ended`,
              d: `M ${xLeftTop} ${topCenterY} H ${xEnded}`,
              tone: "ended"
            })
          }

          if (participants.has(advancingName(bottomMatchup))) {
            nextPaths.push({
              id: `${currentRound.slug}-${nextRound.slug}-${nextMatchup.id}-bottom-continue`,
              d: `M ${xLeftBottom} ${bottomCenterY} H ${xMid} V ${nextCenterY} H ${xRight}`,
              tone: "continue"
            })
          } else {
            nextPaths.push({
              id: `${currentRound.slug}-${nextRound.slug}-${nextMatchup.id}-bottom-ended`,
              d: `M ${xLeftBottom} ${bottomCenterY} H ${xEnded}`,
              tone: "ended"
            })
          }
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
  }, [boardRef, rounds])

  return paths
}

export function FocusedRoundTree({
  rounds,
  focusRoundLabel,
  selectedId,
  compactCards,
  stacked,
  onSelect
}: {
  rounds: Round[]
  focusRoundLabel?: string | null
  selectedId: string | null
  compactCards: boolean
  stacked?: boolean
  onSelect: (matchup: Matchup, anchorElement?: HTMLElement | null) => void
}) {
  const boardRef = useRef<HTMLDivElement | null>(null)
  const visibleRounds = rounds
  const focusIndex = useMemo(() => {
    if (!focusRoundLabel) {
      return 0
    }

    const index = visibleRounds.findIndex((round) => round.label === focusRoundLabel)
    return index >= 0 ? index : 0
  }, [focusRoundLabel, visibleRounds])
  const roundLayouts = useMemo(
    () => visibleRounds.map((round) => roundLayout(round, stacked ? false : compactCards)),
    [compactCards, stacked, visibleRounds]
  )
  const roundHeights = useMemo(
    () => roundLayouts.map((layout) => layoutHeight(layout)),
    [roundLayouts]
  )
  const [measuredCenters, setMeasuredCenters] = useState<number[][]>([])
  const [measuredHeights, setMeasuredHeights] = useState<number[][]>([])
  const slotHeight = useMemo(() => {
    const tallestCard = Math.max(...roundHeights, 0)
    const hasCompact = roundLayouts.includes("compact")
    const hasBalanced = roundLayouts.includes("balanced")

    if (hasCompact) {
      return tallestCard + 64
    }

    if (hasBalanced) {
      return tallestCard + 76
    }

    return tallestCard + 88
  }, [roundHeights, roundLayouts])
  const centersByRound = useMemo(
    () => roundCenters(visibleRounds, slotHeight),
    [slotHeight, visibleRounds]
  )
  const effectiveCenters = measuredCenters.length === visibleRounds.length
    ? measuredCenters
    : centersByRound
  const effectiveHeights = measuredHeights.length === visibleRounds.length
    ? measuredHeights
    : visibleRounds.map((round, roundIndex) => round.matchups.map(() => roundHeights[roundIndex] ?? 0))
  const paths = useConnectorModel(boardRef, visibleRounds)

  useLayoutEffect(() => {
    const board = boardRef.current
    if (!board || stacked || visibleRounds.length === 0) {
      setMeasuredCenters([])
      setMeasuredHeights([])
      return
    }

    const update = () => {
      const boardRect = board.getBoundingClientRect()
      const nextCenters: number[][] = []
      const nextHeights: number[][] = []

      visibleRounds.forEach((round, roundIndex) => {
        const cards = Array.from(
          board.querySelectorAll<HTMLElement>(`[data-tree-column='${roundIndex}'] .matchup-card`)
        )
        const fallbackHeight = roundHeights[roundIndex] ?? 0

        nextHeights.push(round.matchups.map((_matchup, matchupIndex) => {
          const card = cards[matchupIndex]
          return card ? card.getBoundingClientRect().height : fallbackHeight
        }))

        if (roundIndex === 0) {
          nextCenters.push(round.matchups.map((_matchup, matchupIndex) => {
            const card = cards[matchupIndex]
            return card
              ? cardCenter(card.getBoundingClientRect()) - boardRect.top
              : centersByRound[0]?.[matchupIndex] ?? slotCenter(slotHeight, 0, matchupIndex)
          }))
          return
        }

        const previousCenters: number[] = nextCenters[roundIndex - 1] ?? []

        nextCenters.push(round.matchups.map((_matchup, matchupIndex) => {
          const topCenter = previousCenters[matchupIndex * 2]
          const bottomCenter = previousCenters[(matchupIndex * 2) + 1]

          if (typeof topCenter === "number" && typeof bottomCenter === "number") {
            return (topCenter + bottomCenter) / 2
          }

          const card = cards[matchupIndex]
          return card
            ? cardCenter(card.getBoundingClientRect()) - boardRect.top
            : centersByRound[roundIndex]?.[matchupIndex] ?? slotCenter(slotHeight, roundIndex, matchupIndex)
        }))
      })

      setMeasuredCenters((current) => centersEqual(current, nextCenters) ? current : nextCenters)
      setMeasuredHeights((current) => heightsEqual(current, nextHeights) ? current : nextHeights)
    }

    update()
    const observer = new ResizeObserver(update)
    observer.observe(board)
    window.addEventListener("resize", update)

    return () => {
      observer.disconnect()
      window.removeEventListener("resize", update)
    }
  }, [boardRef, centersByRound, roundHeights, slotHeight, stacked, visibleRounds])

  const treeHeight = useMemo(() => {
    const columnBottoms = visibleRounds.map((round, roundIndex) => {
      const centers = effectiveCenters[roundIndex] ?? []
      const heights = effectiveHeights[roundIndex] ?? []
      const fallbackHeight = roundHeights[roundIndex] ?? 0

      return round.matchups.reduce((highest, _matchup, matchupIndex) => {
        const center = centers[matchupIndex] ?? slotCenter(slotHeight, roundIndex, matchupIndex)
        const cardHeight = heights[matchupIndex] ?? fallbackHeight
        return Math.max(highest, center + (cardHeight / 2))
      }, COLUMN_HEADER_HEIGHT + fallbackHeight)
    })

    return Math.max(...columnBottoms, COLUMN_HEADER_HEIGHT) + 28
  }, [effectiveCenters, effectiveHeights, roundHeights, slotHeight, visibleRounds])

  if (visibleRounds.length === 0) {
    return null
  }

  if (stacked) {
    return (
      <div className="round-tree round-tree--stacked">
        {visibleRounds.map((round, roundIndex) => (
          <section
            key={round.slug}
            className={`round-tree__stack${roundIndex > 0 ? " round-tree__stack--next" : ""}`}
          >
            {roundIndex > 0 && (
              <div className="round-tree__stack-bridge">
                <span className="round-tree__stack-bridge-line" aria-hidden="true" />
                <Text className="round-tree__stack-bridge-copy">Advances into next round</Text>
                <span className="round-tree__stack-bridge-line" aria-hidden="true" />
              </div>
            )}
            <div className="round-tree__stack-header">
              <Text className="round-tree__column-kicker">
                {columnKicker(roundIndex, focusIndex, visibleRounds.length)}
              </Text>
              <Text className="round-tree__column-title">{round.label}</Text>
              <Text className="round-tree__column-copy">
                {round.matchups.length} {round.matchups.length === 1 ? "game" : "games"}
              </Text>
            </div>
            <div className="round-tree__stack-list">
              {round.matchups.map((matchup) => (
                <MatchupCard
                  key={matchup.id}
                  matchup={matchup}
                  selected={selectedId === matchup.id}
                  onSelect={onSelect}
                  compact={false}
                  layout={roundLayouts[roundIndex] ?? "balanced"}
                />
              ))}
            </div>
          </section>
        ))}
      </div>
    )
  }

  return (
    <div
      ref={boardRef}
      className={`round-tree${visibleRounds.length === 1 ? " round-tree--single" : ""}`}
      style={{
        ["--tree-height" as string]: `${treeHeight}px`,
        gridTemplateColumns: `repeat(${visibleRounds.length}, minmax(0, 1fr))`
      } as CSSProperties}
    >
      {visibleRounds.length > 1 && (
        <svg className="round-tree__connectors" aria-hidden="true">
          {paths.map((path) => (
            <path
              key={path.id}
              d={path.d}
              className={`round-tree__connector round-tree__connector--${path.tone}`}
            />
          ))}
        </svg>
      )}

      {visibleRounds.map((round, roundIndex) => {
        const roundHeight = roundHeights[roundIndex] ?? 0
        const roundLayoutName = roundLayouts[roundIndex] ?? "balanced"
        const heights = effectiveHeights[roundIndex] ?? []

        return (
          <div
            key={round.slug}
            className="round-tree__column"
            data-tree-column={roundIndex}
          >
          <div className="round-tree__column-header">
            <Text className="round-tree__column-kicker">
              {columnKicker(roundIndex, focusIndex, visibleRounds.length)}
            </Text>
            <Text className="round-tree__column-title">{round.label}</Text>
            <Text className="round-tree__column-copy">
              {round.matchups.length} {round.matchups.length === 1 ? "game" : "games"}
            </Text>
          </div>

            {round.matchups.map((matchup, matchupIndex) => {
              const center = effectiveCenters[roundIndex]?.[matchupIndex]
                ?? slotCenter(slotHeight, roundIndex, matchupIndex)
              const cardHeight = heights[matchupIndex] ?? roundHeight
              const top = center - (cardHeight / 2)

              return (
                <div
                  key={matchup.id}
                  className="round-tree__slot"
                  style={{ top, minHeight: roundHeight } as CSSProperties}
                >
                  <MatchupCard
                    matchup={matchup}
                    selected={selectedId === matchup.id}
                    onSelect={onSelect}
                    compact={compactCards}
                    layout={roundLayoutName}
                  />
                </div>
              )
            })}
          </div>
        )
      })}
    </div>
  )
}
