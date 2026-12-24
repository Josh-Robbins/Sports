import { fromJson } from "@bufbuild/protobuf"
import { EventEnvelopeSchema, EventKind } from "../gen/live/v1/events_pb"
import { BoardSchema } from "../gen/live/v1/domain_pb"
import { boardClient, controlClient } from "./client"
import { reportUnauthorized } from "./unauthorized"

export type LiveStatus = "connecting" | "live" | "recovering" | "offline"

type Listener = (board: ReturnType<typeof fromJson<typeof BoardSchema>>) => void
type StatusListener = (status: LiveStatus) => void

const RETRY_MIN_MS = 1000
const RETRY_MAX_MS = 15000

/**
 * One physical stream per browser runtime. The server sends a full board
 * snapshot only when state changes, so the client never polls and never
 * refetches on a timer.
 *
 * A stream id is valid for a short time only. When the connection drops, the
 * browser must not retry the same URL: it asks for a new stream id and opens a
 * new EventSource. After a reconnect, the client reads the board once because
 * the new stream does not replay events sent while the client was away.
 */
class LiveClient {
  private source: EventSource | null = null
  private starting = false
  private stopped = true
  private retryTimer: number | null = null
  private retryAttempt = 0
  private wasLive = false
  private boardListeners = new Set<Listener>()
  private statusListeners = new Set<StatusListener>()
  private status: LiveStatus = "connecting"

  getStatus(): LiveStatus {
    return this.status
  }

  onBoard(listener: Listener): () => void {
    this.boardListeners.add(listener)
    return () => this.boardListeners.delete(listener)
  }

  onStatus(listener: StatusListener): () => void {
    this.statusListeners.add(listener)
    listener(this.status)
    return () => this.statusListeners.delete(listener)
  }

  async start(): Promise<void> {
    if (!this.stopped) {
      return
    }
    this.stopped = false
    this.retryAttempt = 0
    await this.connect()
  }

  stop(): void {
    this.stopped = true
    this.clearRetry()
    this.source?.close()
    this.source = null
    this.setStatus("offline")
  }

  private async connect(): Promise<void> {
    if (this.stopped || this.starting || this.source) {
      return
    }
    this.starting = true
    try {
      const opened = await controlClient.openStream({})
      if (this.stopped) {
        return
      }
      const source = new EventSource(`/live?stream_id=${encodeURIComponent(opened.streamId)}`)
      this.source = source
      const current = () => this.source === source && !this.stopped

      source.addEventListener("open", () => {
        if (!current()) {
          return
        }
        this.setStatus("live")
        this.retryAttempt = 0
        if (this.wasLive) {
          // The new stream starts at the live tail. Read the board once to
          // pick up whatever changed while the old stream was down.
          this.resync()
        }
        this.wasLive = true
      })
      source.addEventListener("error", () => {
        if (!current()) {
          return
        }
        this.reconnect()
      })
      source.addEventListener("live", (event) => {
        if (!current()) {
          return
        }
        this.setStatus("live")
        this.retryAttempt = 0
        this.wasLive = true
        this.handle(event as MessageEvent<string>)
      })
    } catch (error) {
      if (!this.stopped) {
        if (reportUnauthorized(error)) {
          this.stop()
        } else {
          this.setStatus("recovering")
          this.scheduleReconnect()
        }
      }
    } finally {
      this.starting = false
    }
  }

  private reconnect(): void {
    // Close the failed source so the browser stops retrying the dead URL.
    this.source?.close()
    this.source = null
    this.setStatus("recovering")
    this.scheduleReconnect()
  }

  private scheduleReconnect(): void {
    if (this.stopped || this.retryTimer !== null) {
      return
    }
    const delay = Math.min(RETRY_MIN_MS * 2 ** this.retryAttempt, RETRY_MAX_MS)
    this.retryAttempt += 1
    this.retryTimer = window.setTimeout(() => {
      this.retryTimer = null
      void this.connect()
    }, delay)
  }

  private clearRetry(): void {
    if (this.retryTimer !== null) {
      window.clearTimeout(this.retryTimer)
      this.retryTimer = null
    }
  }

  private resync(): void {
    void boardClient
      .getBoard({})
      .then((response) => {
        if (response.board) {
          this.emit(response.board)
        }
      })
      .catch((error) => {
        reportUnauthorized(error)
      })
  }

  private handle(event: MessageEvent<string>): void {
    let envelope
    try {
      envelope = fromJson(EventEnvelopeSchema, JSON.parse(event.data))
    } catch {
      return
    }

    if (envelope.eventType === EventKind.INVALIDATION) {
      // The replay window missed us. The next snapshot read fixes it.
      this.resync()
      return
    }

    if (!envelope.payloadJson) {
      return
    }

    try {
      const board = fromJson(BoardSchema, JSON.parse(envelope.payloadJson))
      this.emit(board)
    } catch {
      // A payload from a newer server is ignored; the next event will arrive.
    }
  }

  private emit(board: ReturnType<typeof fromJson<typeof BoardSchema>>): void {
    for (const listener of this.boardListeners) {
      listener(board)
    }
  }

  private setStatus(status: LiveStatus): void {
    if (status === this.status) {
      return
    }
    this.status = status
    for (const listener of this.statusListeners) {
      listener(status)
    }
  }
}

export const liveClient = new LiveClient()
