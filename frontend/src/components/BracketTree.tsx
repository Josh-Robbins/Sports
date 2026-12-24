import { type ReactNode, useLayoutEffect, useMemo, useRef, useState } from "react"

import type { Game, Round } from "../gen/live/v1/domain_pb"
import { number } from "../lib/format"

type ConnectorPath = {
  id: string
  d: string
  tone: "continue" | "ended"
}

function predictedName(game: Game): string {
  if (!game.hasPrediction || game.winProbability <= 0) {
    return ""
  }
  const winnerId = number(game.predictedWinnerTeamId)
  if (winnerId === 0) {
    return ""
  }
  if (winnerId === number(game.teamA?.teamId)) {
    return game.teamA?.name ?? ""
  }
  if (winnerId === number(game.teamB?.teamId)) {
    return game.teamB?.name ?? ""
  }
  return ""
}

function participantNames(game: Game): Set<string> {
  return new Set(
    [game.teamA?.name, game.teamB?.name].filter((name): name is string => Boolean(name))
  )
}

export function BracketTree({
  rounds,
  renderGame,
  winnerOf,
  teamsOf
}: {
  rounds: Round[]
  renderGame: (game: Game) => ReactNode
  winnerOf?: (game: Game) => string
  teamsOf?: (game: Game) => Array<string | undefined>
}) {
  const treeRef = useRef<HTMLDivElement | null>(null)
  const [paths, setPaths] = useState<ConnectorPath[]>([])
  const baseSlots = useMemo(
    () => Math.max(1, ...rounds.map((round) => round.games.length)),
    [rounds]
  )

  useLayoutEffect(() => {
    const tree = treeRef.current
    if (!tree || rounds.length < 2) {
      setPaths([])
      return
    }

    const update = () => {
      const treeRect = tree.getBoundingClientRect()
      // The tree stacks rounds top to bottom on small screens. The lines follow
      // the same feeder order, drawn from the bottom of a card to the top of
      // the next card.
      const vertical = getComputedStyle(tree).flexDirection === "column"
      const nextPaths: ConnectorPath[] = []

      rounds.slice(0, -1).forEach((round, roundIndex) => {
        const nextRound = rounds[roundIndex + 1]
        const leftCards = Array.from(
          tree.querySelectorAll<HTMLElement>(`[data-col='${roundIndex}'] [data-game]`)
        )
        const rightCards = Array.from(
          tree.querySelectorAll<HTMLElement>(`[data-col='${roundIndex + 1}'] [data-game]`)
        )

        rightCards.forEach((nextCard, nextIndex) => {
          const nextGame = nextRound.games[nextIndex]
          if (!nextGame) {
            return
          }
          const nextRect = nextCard.getBoundingClientRect()
          const xRight = nextRect.left - treeRect.left
          const yRight = nextRect.top + nextRect.height / 2 - treeRect.top
          const participants = teamsOf
            ? new Set(teamsOf(nextGame).filter((name): name is string => Boolean(name)))
            : participantNames(nextGame)

          for (const offset of [0, 1]) {
            const sourceIndex = nextIndex * 2 + offset
            const sourceCard = leftCards[sourceIndex]
            const sourceGame = round.games[sourceIndex]
            if (!sourceCard || !sourceGame) {
              continue
            }

            const sourceRect = sourceCard.getBoundingClientRect()
            const advancing = winnerOf ? winnerOf(sourceGame) : predictedName(sourceGame)
            const continues = advancing !== "" && participants.has(advancing)
            const id = `${round.slug}-${nextGame.bracketId}-${sourceGame.bracketId}`

            if (vertical) {
              // Stacked rounds: route each line through the left gutter so it
              // stays visible next to the cards instead of hiding behind them.
              const xSource = sourceRect.left - treeRect.left
              const ySource = sourceRect.top + sourceRect.height / 2 - treeRect.top
              const xTarget = nextRect.left - treeRect.left
              const yTarget = nextRect.top + nextRect.height / 2 - treeRect.top
              const lane = 6 + nextIndex * 4
              nextPaths.push({
                id,
                d: continues
                  ? `M ${xSource} ${ySource} H ${lane} V ${yTarget} H ${xTarget}`
                  : `M ${xSource} ${ySource} H ${Math.max(2, xSource - 10)}`,
                tone: continues ? "continue" : "ended"
              })
              continue
            }

            const xLeft = sourceRect.right - treeRect.left
            const yLeft = sourceRect.top + sourceRect.height / 2 - treeRect.top
            const xMid = xLeft + Math.max(12, (xRight - xLeft) / 2)

            nextPaths.push({
              id,
              d: continues
                ? `M ${xLeft} ${yLeft} H ${xMid} V ${yRight} H ${xRight}`
                : `M ${xLeft} ${yLeft} H ${xLeft + Math.max(10, (xRight - xLeft) * 0.34)}`,
              tone: continues ? "continue" : "ended"
            })
          }
        })
      })

      setPaths(nextPaths)
    }

    update()
    const observer = new ResizeObserver(update)
    observer.observe(tree)
    window.addEventListener("resize", update)

    return () => {
      observer.disconnect()
      window.removeEventListener("resize", update)
    }
  }, [rounds, teamsOf, winnerOf])

  return (
    <div className="bracket-tree" ref={treeRef}>
      {rounds.map((round, roundIndex) => {
        const span = Math.max(1, Math.floor(baseSlots / Math.max(round.games.length, 1)))
        return (
          <section
            key={round.slug}
            className="bracket-col"
            data-col={roundIndex}
            aria-label={round.label}
          >
            <header className="bracket-col__head">
              <span className="bracket-col__kicker">
                {roundIndex === rounds.length - 1 ? "Last round in this region" : "Bracket round"}
              </span>
              <h2>{round.label}</h2>
              <span className="bracket-col__count">
                {round.games.length} {round.games.length === 1 ? "game" : "games"}
              </span>
            </header>

            <div
              className="bracket-col__body"
              style={{ gridTemplateRows: `repeat(${baseSlots}, var(--bracket-row))` }}
            >
              {round.games.map((game, gameIndex) => (
                <div
                  key={game.bracketId}
                  className="bracket-slot"
                  data-game={game.bracketId}
                  style={{
                    gridRow: `${gameIndex * span + 1} / span ${span}`
                  }}
                >
                  {renderGame(game)}
                </div>
              ))}
            </div>
          </section>
        )
      })}

      <svg className="bracket-connectors" aria-hidden="true">
        {paths.map((path) => (
          <path
            key={path.id}
            d={path.d}
            className={`bracket-connector bracket-connector--${path.tone}`}
          />
        ))}
      </svg>
    </div>
  )
}
