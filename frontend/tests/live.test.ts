import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

const mocks = vi.hoisted(() => ({
  getBoard: vi.fn(),
  openStream: vi.fn()
}))

// live.ts imports ./client, which builds a transport from window.location at
// module load. The mock keeps the DOM out of the test.
vi.mock("../src/lib/client", () => ({
  boardClient: { getBoard: mocks.getBoard },
  controlClient: { openStream: mocks.openStream }
}))

import { liveClient } from "../src/lib/live"

type Listener = (event: MessageEvent<string>) => void

class FakeEventSource {
  static instances: FakeEventSource[] = []

  readonly url: string
  closed = false
  private listeners = new Map<string, Set<Listener>>()

  constructor(url: string) {
    this.url = url
    FakeEventSource.instances.push(this)
  }

  addEventListener(type: string, listener: Listener): void {
    const set = this.listeners.get(type) ?? new Set<Listener>()
    set.add(listener)
    this.listeners.set(type, set)
  }

  removeEventListener(type: string, listener: Listener): void {
    this.listeners.get(type)?.delete(listener)
  }

  close(): void {
    this.closed = true
  }

  fire(type: string, data = ""): void {
    for (const listener of this.listeners.get(type) ?? []) {
      listener({ data } as MessageEvent<string>)
    }
  }
}

function frame(overrides: Record<string, unknown> = {}): string {
  return JSON.stringify({
    eventId: "evt-1",
    eventType: "EVENT_KIND_SNAPSHOT",
    resourceType: "board",
    resourceId: "2026",
    revision: "3",
    timestamp: "2026-03-20T12:00:00Z",
    payloadJson: JSON.stringify({ season: 2026, revision: "3", title: "Test board" }),
    ...overrides
  })
}

function lastSource(): FakeEventSource {
  const source = FakeEventSource.instances.at(-1)
  if (!source) {
    throw new Error("no EventSource was opened")
  }
  return source
}

const unsubscribers: Array<() => void> = []
function collect(): unknown[] {
  const boards: unknown[] = []
  unsubscribers.push(liveClient.onBoard((board) => boards.push(board)))
  return boards
}

beforeEach(() => {
  FakeEventSource.instances = []
  vi.stubGlobal("EventSource", FakeEventSource)
  vi.stubGlobal("window", {
    setTimeout: (fn: () => void, ms: number) => setTimeout(fn, ms),
    clearTimeout: (id: ReturnType<typeof setTimeout>) => clearTimeout(id)
  })
  mocks.openStream.mockResolvedValue({ streamId: "stream-1" })
  mocks.getBoard.mockReset()
})

afterEach(() => {
  liveClient.stop()
  for (const off of unsubscribers.splice(0)) {
    off()
  }
  vi.unstubAllGlobals()
  vi.clearAllMocks()
})

describe("LiveClient", () => {
  it("applies a board snapshot from an event frame", async () => {
    const boards = collect()
    await liveClient.start()

    expect(FakeEventSource.instances).toHaveLength(1)
    lastSource().fire("live", frame())

    expect(boards).toHaveLength(1)
    const board = boards[0] as { season: number; title: string; revision: bigint }
    expect(board.season).toBe(2026)
    expect(board.title).toBe("Test board")
    expect(board.revision).toBe(3n)
  })

  it("asks for a full board once when the replay window is missed", async () => {
    mocks.getBoard.mockResolvedValue({
      board: { season: 2026, revision: 9n, title: "Resynced board" }
    })
    const boards = collect()
    await liveClient.start()

    lastSource().fire(
      "live",
      frame({
        eventId: "resync",
        eventType: "EVENT_KIND_INVALIDATION",
        payloadJson: '{"reason":"replay-window-missed"}'
      })
    )

    await vi.waitFor(() => expect(mocks.getBoard).toHaveBeenCalledTimes(1))
    await vi.waitFor(() => expect(boards).toHaveLength(1))
    expect((boards[0] as { title: string }).title).toBe("Resynced board")
  })

  it("opens a new stream id after an error so a dead stream does not stick", async () => {
    vi.useFakeTimers()
    try {
      mocks.openStream
        .mockResolvedValueOnce({ streamId: "stream-1" })
        .mockResolvedValueOnce({ streamId: "stream-2" })
      mocks.getBoard.mockResolvedValue({
        board: { season: 2026, revision: 4n, title: "After reconnect" }
      })
      const boards = collect()
      await liveClient.start()

      const first = lastSource()
      expect(first.url).toBe("/live?stream_id=stream-1")
      first.fire("error")
      expect(first.closed).toBe(true)
      expect(liveClient.getStatus()).toBe("recovering")

      await vi.advanceTimersByTimeAsync(1000)
      expect(FakeEventSource.instances).toHaveLength(2)
      expect(lastSource().url).toBe("/live?stream_id=stream-2")

      lastSource().fire("open")
      expect(liveClient.getStatus()).toBe("live")
      await vi.advanceTimersByTimeAsync(0)
      expect(mocks.getBoard).toHaveBeenCalledTimes(1)
      expect(boards).toHaveLength(1)
      expect((boards[0] as { title: string }).title).toBe("After reconnect")
    } finally {
      vi.useRealTimers()
    }
  })

  it("ignores a malformed frame without throwing", async () => {
    const boards = collect()
    await liveClient.start()

    const source = lastSource()
    expect(() => source.fire("live", "{not json")).not.toThrow()
    expect(() => source.fire("live", frame({ payloadJson: '{"revision":"oops"}' }))).not.toThrow()
    expect(() => source.fire("live", frame({ payloadJson: "null" }))).not.toThrow()

    expect(boards).toHaveLength(0)
    expect(mocks.getBoard).not.toHaveBeenCalled()
  })
})
