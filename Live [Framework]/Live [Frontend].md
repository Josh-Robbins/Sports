# Live [frontend]
## by Covalent Designs

**Live Frontend is the Vite-powered, type-safe client runtime for building standard applications better—and live applications best.**

The frontend is designed so a feature can begin as an ordinary request-driven screen, become automatically synchronized through SSE, and later add high-frequency collaboration through WebSockets without replacing its React components, TanStack Query cache, routing model, or generated protocol contracts.

> **Build standard apps better. Build live apps best.**


## Table Of Contents

- [1. Frontend Mission](#1-frontend-mission)
- [2. Frontend Technology Stack](#2-frontend-technology-stack)
- [3. Canonical Frontend Layout](#3-canonical-frontend-layout)
- [4. Vite Is a First-Class Live Component](#4-vite-is-a-first-class-live-component)
- [5. React Responsibility](#5-react-responsibility)
- [6. TanStack Router Responsibility](#6-tanstack-router-responsibility)
- [7. TanStack Query Is the Common Server-State Cache](#7-tanstack-query-is-the-common-server-state-cache)
- [8. Shared Protocol Contracts](#8-shared-protocol-contracts)
- [9. Transport Encoding](#9-transport-encoding)
- [10. Live Client](#10-live-client)
- [11. Live Client Lifecycle](#11-live-client-lifecycle)
- [12. One Physical SSE Stream, Many Logical Subscriptions](#12-one-physical-sse-stream-many-logical-subscriptions)
- [13. Live Stream (`stream.ts`)](#13-live-stream-streamts)
- [14. Subscription Registry](#14-subscription-registry)
- [15. Revision Tracking](#15-revision-tracking)
- [16. Replay and Resume](#16-replay-and-resume)
- [17. Snapshot Recovery](#17-snapshot-recovery)
- [18. Query Adapter](#18-query-adapter)
- [19. Delta Synchronization](#19-delta-synchronization)
- [20. Optimistic Interaction](#20-optimistic-interaction)
- [21. Live Status](#21-live-status)
- [22. WebSocket / Live Socket](#22-websocket-live-socket)
- [23. Durable vs Ephemeral Client State](#23-durable-vs-ephemeral-client-state)
- [24. Presence and Rooms](#24-presence-and-rooms)
- [25. HTTP/1.1 Compatibility](#25-http11-compatibility)
- [26. Optional Cross-Tab Coordination](#26-optional-cross-tab-coordination)
- [27. Desktop Frontend](#27-desktop-frontend)
- [28. Frontend Security Rules](#28-frontend-security-rules)
- [29. Live Frontend DevTools](#29-live-frontend-devtools)
- [30. Frontend Architectural Rules](#30-frontend-architectural-rules)
- [31. Frontend Build Order](#31-frontend-build-order)
- [32. Complete Frontend Architecture](#32-complete-frontend-architecture)
- [33. Commercial Positioning](#33-commercial-positioning)

---

# 1. Frontend Mission

Live Frontend provides one client architecture for:

- standard websites
- SaaS applications
- dashboards
- admin panels
- CMS and CRM products
- form-heavy business applications
- e-commerce interfaces
- internal tools
- collaborative workspaces
- shared canvases
- classroom tools
- multiplayer-style interfaces
- desktop applications through Wails

The frontend does **not** force every feature to maintain a realtime connection.

Instead, features can operate at the level they actually need:

```text
Standard Feature
    Connect-RPC + TanStack Query

Synchronized Feature
    Connect-RPC + TanStack Query + Live SSE

Collaborative Feature
    Connect-RPC + SSE + Melody WebSocket

Desktop Feature
    Wails IPC + Live Desktop Events
```

The state architecture remains the same as the product becomes more live.

---

# 2. Frontend Technology Stack

Live Frontend uses proven components for the jobs they already perform well:

```text
Build / Dev Server       → Vite
Language                 → TypeScript
UI Runtime               → React
Routing                  → TanStack Router
Server-State Cache       → TanStack Query
Shared Contracts         → Protobuf
Typed Web RPC            → Connect-RPC
Server → Client Stream   → Native EventSource
Bidirectional Realtime   → Native WebSocket
Desktop Transport        → Wails IPC / Events
Realtime Orchestration   → Live Client
```

Live owns the coordination layer between them.

---

# 3. Canonical Frontend Layout

```text
frontend/
├── index.html
├── package.json
├── tsconfig.json
├── vite.config.ts
│
└── src/
    ├── gen/                        # Generated Protobuf + Connect code
    │
    ├── live/
    │   ├── client.ts              # Top-level Live Client
    │   ├── stream.ts              # SSE / EventSource
    │   ├── socket.ts              # WebSocket transport
    │   ├── subscriptions.ts       # Logical scope registry
    │   ├── revisions.ts           # Revision tracking + dedupe
    │   ├── recovery.ts            # Replay / resync / snapshots
    │   ├── query.ts               # TanStack Query integration
    │   ├── optimistic.ts          # Command reconciliation
    │   ├── status.ts              # Connection health
    │   └── desktop.ts             # Wails event bridge
    │
    ├── routes/                    # TanStack Router file routes
    ├── routeTree.gen.ts           # Router-generated tree
    └── main.tsx                   # App root
```

Generated code lives outside handwritten runtime code.

---

# 4. Vite Is a First-Class Live Component

Vite is Live's frontend development and production build engine.

It owns:

- development server
- Hot Module Replacement
- TypeScript / React development workflow
- TanStack Router integration
- optimized production bundles
- web build output
- Wails frontend build output

Canonical configuration:

```ts
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { tanstackRouter } from '@tanstack/router-plugin/vite'

export default defineConfig({
  plugins: [
    tanstackRouter({
      target: 'react',
      autoCodeSplitting: true,
    }),

    react(),
  ],

  server: {
    proxy: {
      '/rpc': {
        target: 'http://localhost:8080',
        changeOrigin: true,
      },

      '/live': {
        target: 'http://localhost:8080',
        changeOrigin: true,
        ws: true,
      },

      '/auth': {
        target: 'http://localhost:8080',
        changeOrigin: true,
      },
    },
  },

  build: {
    outDir: 'dist',
    emptyOutDir: true,
  },
})
```

Development flow:

```text
TypeScript
    ↓
Vite
    ├── React
    ├── TanStack Router
    ├── Generated Protobuf / Connect
    └── Live Client
    ↓
frontend/dist
    ├── Web deployment
    └── Wails desktop embedding
```

---

# 5. React Responsibility

React owns rendering and temporary UI state.

Appropriate React-local state includes:

- open dialogs
- menu state
- tabs
- hover/focus state
- temporary selection
- drag state that is not authoritative
- unsaved UI interactions
- transient form state

Persistent backend-owned state should not be copied into component state unnecessarily.

Rule:

> **React owns local UI state. TanStack Query owns server state.**

---

# 6. TanStack Router Responsibility

TanStack Router provides the client-side navigation model.

It handles:

- routes
- nested layouts
- route parameters
- search parameters
- navigation
- route-level context
- loading boundaries
- route-generated type safety

Route lifecycle can also drive Live subscription lifecycle.

Example:

```text
/project/123 opens
    ↓
Route requires project:123
    ↓
Subscription Registry adds project:123

User leaves route
    ↓
Subscription Registry removes project:123
```

The physical Live SSE connection does not need to be recreated.

---

# 7. TanStack Query Is the Common Server-State Cache

TanStack Query is one of Live's most important architectural choices.

A resource may be loaded through:

```text
Connect-RPC
```

and later updated through:

```text
SSE
WebSocket
Wails Event
Replay
Snapshot
```

without creating another state system.

Conceptually:

```text
Connect-RPC Read ──────────────┐
SSE Live Event ────────────────┤
WebSocket Event ───────────────┤
Wails Desktop Event ───────────┤
Replay Event ──────────────────┤
Snapshot Recovery ─────────────┤
                               ▼
                       TanStack Query
                               ↓
                             React
```

Incoming authoritative updates use APIs such as:

```ts
queryClient.setQueryData(...)
```

Realtime-owned resources may use long-lived settings where appropriate:

```ts
{
  staleTime: Infinity,
  gcTime: Infinity,
  refetchOnMount: false,
  refetchOnWindowFocus: false,
  refetchOnReconnect: false,
}
```

Non-Live resources continue to use ordinary TanStack Query:

- stale-time behavior
- refetching
- pagination
- invalidation
- retries

This is Live's incremental realtime advantage:

> **A feature can become live without replacing its cache or React components.**

---

# 8. Shared Protocol Contracts

Protobuf is the shared source of truth for frontend/backend contracts.

Generated frontend code lives in:

```text
frontend/src/gen/
```

The frontend consumes generated definitions for:

- Connect-RPC reads
- Connect-RPC commands
- Live event envelopes
- application event payloads
- snapshot messages
- presence messages
- room messages
- command metadata

The Live event envelope conceptually contains:

```text
event_id
event_type
resource_type
resource_id
revision
command_id
origin_client_id
timestamp
payload
```

These are the canonical Protobuf field names and wire names. Generated TypeScript code may expose camelCase property accessors, such as `resourceId`, but the shared schema vocabulary stays snake_case.

The frontend should never maintain handwritten duplicates of Go protocol structures.

---

# 9. Transport Encoding

Live uses transport-appropriate encoding while keeping Protobuf as the schema source.

```text
Connect-RPC
    → generated Protobuf messages

SSE
    → ProtoJSON

WebSocket
    → binary Protobuf where useful

Wails
    → generated / typed application structures where practical
```

SSE remains readable in browser developer tools.

---

# 10. Live Client

The **Live Client** is the commercial-facing frontend runtime.

Application code should not need to manually coordinate:

- EventSource creation
- stream IDs
- reconnects
- logical subscriptions
- revision checks
- duplicate events
- replay
- snapshots
- TanStack Query updates
- optimistic command reconciliation
- WebSocket room lifecycles

Conceptually:

```text
Application
    │
    ▼
Live Client
    │
    ├── Control Client
    ├── Live Stream
    ├── Live Socket
    ├── Subscription Registry
    ├── Revision Tracker
    ├── Recovery Manager
    ├── Query Adapter
    ├── Optimistic Manager
    └── Status Manager
```

A future developer-facing API should be able to approach:

```ts
const project = useLiveQuery(['project', projectId])
```

while the framework handles the synchronization machinery underneath.

---

# 11. Live Client Lifecycle

Canonical startup:

```text
Application starts
    ↓
LiveClient initializes
    ↓
Connect-RPC OpenStream()
    ↓
server-generated stream_id
    ↓
EventSource attaches to stream_id
    ↓
server confirms ready
    ↓
Live status = LIVE
```

Subscription lifecycle:

```text
Route needs project:123
    ↓
LiveClient.subscribe('project:123')
    ↓
Connect-RPC UpdateSubscriptions()
    ↓
same EventSource stays open
```

Cleanup:

```text
Route no longer needs project:123
    ↓
LiveClient.unsubscribe('project:123')
```

Application teardown:

```text
LiveClient.close()
    ↓
EventSource.close()
    ↓
WebSocket.close()
    ↓
local registries cleared
```

---

# 12. One Physical SSE Stream, Many Logical Subscriptions

A normal Live web runtime should use one physical SSE stream.

```text
Browser
   │
   │ ONE LIVE STREAM
   ▼
Live Server
   │
   ├── user:42
   ├── workspace:17
   ├── project:991
   ├── notifications
   └── jobs
```

Logical subscriptions are controlled through typed Connect-RPC requests.

```text
Live Client
   │
   ├── EventSource
   │      receives events
   │
   └── Connect-RPC
          adds / removes scopes
```

Benefits:

- HTTP/1.1-friendly
- low persistent connection count
- no connection-per-component behavior
- route-aware subscriptions
- server-side authorization
- easier observability
- easier reconnect/recovery

If nothing needs realtime synchronization, Live may keep the stream closed.

---

# 13. Live Stream (`stream.ts`)

The stream layer should stay deliberately small.

Responsibilities:

- open native EventSource
- attach to server-generated stream ID
- expose connection state
- decode Live events
- cooperate with native EventSource reconnect
- report recovery state
- close explicitly

Canonical shape:

```ts
import {
  fromJson,
  type Registry,
} from '@bufbuild/protobuf'

import {
  LiveEventSchema,
  type LiveEvent,
} from '../gen/live/v1/events_pb'

export type StreamState =
  | 'CONNECTING'
  | 'LIVE'
  | 'RECOVERING'
  | 'RESYNCING'
  | 'OFFLINE'

export class LiveStreamListener {
  private source: EventSource | null = null

  constructor(
    private readonly registry: Registry,
    private readonly onStateChange: (state: StreamState) => void,
    private readonly onEventReceived: (event: LiveEvent) => void,
  ) {}

  connect(baseUrl: string, streamId: string): void {
    if (this.source) return

    this.onStateChange('CONNECTING')

    const url = new URL('/live/stream', baseUrl)
    url.searchParams.set('stream_id', streamId)

    this.source = new EventSource(url, {
      withCredentials: true,
    })

    this.source.addEventListener('ready', () => {
      this.onStateChange('LIVE')
    })

    this.source.addEventListener('sync', (event: MessageEvent<string>) => {
      try {
        const json = JSON.parse(event.data)

        const liveEvent = fromJson(
          LiveEventSchema,
          json,
          { registry: this.registry },
        )

        this.onEventReceived(liveEvent)
      } catch (error) {
        console.error('Failed to decode Live event', error)
      }
    })

    this.source.onerror = () => {
      if (!navigator.onLine) {
        this.onStateChange('OFFLINE')
        return
      }

      this.onStateChange('RECOVERING')
    }
  }

  disconnect(): void {
    this.source?.close()
    this.source = null
    this.onStateChange('OFFLINE')
  }
}
```

---

# 14. Subscription Registry

`subscriptions.ts` owns desired logical scopes.

It should:

- reference-count repeated component/route interest
- prevent duplicate subscribe requests
- batch changes when practical
- add scopes through Connect-RPC
- remove scopes through Connect-RPC
- remember desired subscriptions across reconnect
- distinguish desired scopes from server-confirmed active scopes

Conceptual state:

```text
Desired
    project:123
    workspace:17

Active
    project:123
    workspace:17

Rejected
    admin:global
```

The client should never assume that requesting a scope means it was authorized.

---

# 15. Revision Tracking

`revisions.ts` maintains resource synchronization state.

Example:

```text
Local revision: 41
Incoming revision: 42
    → apply

Local revision: 42
Incoming revision: 42
    → duplicate / ignore

Local revision: 42
Incoming revision: 44
    → gap / recover
```

The tracker should maintain:

- last event ID
- per-resource revision
- recently seen event IDs
- stale markers
- recovery state

---

# 16. Replay and Resume

SSE event IDs are replay cursors.

```text
stream_id
    = identity of physical Live stream

event_id
    = replay / resume cursor
```

They are never the same concept.

When EventSource reconnects, the browser may provide the last event cursor through `Last-Event-ID`.

Live recovery flow:

```text
connection lost
    ↓
RECOVERING
    ↓
server receives last event ID
    ↓
replay window available?
    ├── yes → replay missed events
    └── no  → snapshot recovery
    ↓
LIVE
```

---

# 17. Snapshot Recovery

If the client cannot safely replay all missing events:

```text
Revision Gap
    ↓
Replay unavailable
    ↓
RESYNCING
    ↓
Connect-RPC snapshot
    ↓
replace authoritative Query state
    ↓
set current revision
    ↓
resume events
    ↓
LIVE
```

Snapshots are not a failure.

They are the correctness fallback that lets Live keep replay windows bounded.

---

# 18. Query Adapter

`query.ts` connects typed Live events to TanStack Query.

Responsibilities:

- apply snapshots
- apply patches
- invalidate resources
- merge authoritative values
- preserve immutable cache updates
- route events by resource type
- cooperate with optimistic reconciliation

Conceptually:

```ts
queryClient.setQueryData(
  ['project', event.resourceId],
  old => applyLivePatch(old, event),
)
```

The Query Adapter should be the only framework layer that knows how Live event semantics map into TanStack Query behavior.

---

# 19. Delta Synchronization

Live should prefer the smallest useful authoritative update.

Instead of:

```text
250 KB Project Snapshot
```

for one changed field:

```text
project:123
revision 78 → 79

tasks.913.status = "complete"
```

Use full snapshots when:

- resource is small
- replacement is simpler
- replay is unavailable
- client is stale
- server intentionally resets state

Do not force patches where snapshots are clearer.

---

# 20. Optimistic Interaction

Live should make standard CRUD interfaces feel fast too.

Flow:

```text
User Action
    ↓
Optimistic Query Update
    ↓
Connect-RPC Command
    ↓
Server Commit
    ↓
Authoritative Live Event
    ↓
Reconcile
```

Useful command metadata:

```text
command_id
client_id
resource_id
expected_revision
```

The returning event can confirm the originating `command_id`.

The frontend can then:

- confirm optimistic state
- merge corrected server values
- roll back rejected changes
- resolve revision conflicts

The backend remains authoritative.

---

# 21. Live Status

Applications should have a simple status API.

Possible values:

```text
CONNECTING
LIVE
RECOVERING
RESYNCING
OFFLINE
```

Potential API:

```ts
const status = useLiveStatus()
```

This allows UI features such as:

- offline banners
- reconnect indicators
- resync indicators
- collaboration health
- developer diagnostics

without exposing raw EventSource objects.

---

# 22. WebSocket / Live Socket

WebSockets are optional.

Use them when the product needs continuous bidirectional interaction:

- cursor movement
- typing indicators
- collaborative drawing
- live control handoff
- multiplayer-style state
- high-frequency room messages
- presence interactions

Do not use WebSockets merely because Live supports them.

Frontend flow:

```text
Live Client
    ↓
Live Socket
    ↓
Native WebSocket
    ↓
Melody Backend
```

Persistent business state still normally becomes authoritative through the backend service/database/event path.

---

# 23. Durable vs Ephemeral Client State

### Durable

Examples:

- task completed
- record changed
- comment added
- document saved

Source:

```text
Backend Database
    ↓
Live Event
    ↓
TanStack Query
```

### Ephemeral

Examples:

- cursor movement
- typing
- transient drag
- pointer location
- temporary selection
- presence heartbeat

Source:

```text
Client
    ↕
WebSocket / Live Room
```

Ephemeral interaction should not automatically become persisted server state.

---

# 24. Presence and Rooms

Optional high-level APIs may include:

```ts
useLiveRoom(`project:${projectId}`)
usePresence(`document:${documentId}`)
useTyping(...)
useCursor(...)
```

Rooms may coordinate:

- authorization
- members
- presence
- SSE scopes
- WebSocket messages
- room cleanup
- replay boundaries

These features should remain absent from bundles/runtime behavior unless the application uses them.

---

# 25. HTTP/1.1 Compatibility

Live Frontend must remain effective on HTTP/1.1.

The normal browser footprint should be:

```text
1 multiplexed SSE connection
+
normal Connect-RPC requests
+
optional WebSocket
```

HTTP/2 and newer transports may improve efficiency automatically.

The application API does not change based on the negotiated HTTP version.

---

# 26. Optional Cross-Tab Coordination

A later optimization may coordinate multiple tabs through:

- BroadcastChannel
- SharedWorker

Conceptually:

```text
Tab A ─┐
Tab B ─┤
Tab C ─┼── Shared Live Coordination ── Server
Tab D ─┘
```

This is an optimization, not a v1 dependency.

---

# 27. Desktop Frontend

Wails reuses the Vite + React frontend.

Desktop command path:

```text
React
    ↓
Live Client
    ↓
Wails IPC
    ↓
Go Application Services
```

Desktop backend-to-frontend update path:

```text
Go Application Event
    ↓
Live Desktop Bridge
    ↓
Live Client
    ↓
TanStack Query
```

Web and desktop should hide transport differences behind common Live interfaces where practical.

---

# 28. Frontend Security Rules

Frontend security is not authorization.

The browser may request a scope, but the server decides whether it is allowed.

Rules:

1. Never treat `stream_id` as a secret.
2. Never treat a requested subscription as authorized.
3. Never trust client revision metadata as authoritative.
4. Never store provider secrets in the frontend.
5. Use the long-lived Live application session cookie for authenticated application traffic.
6. Gothic's temporary OAuth session belongs to the backend OAuth flow, not to frontend state management.
7. Sensitive permission enforcement always happens on the backend.

---

# 29. Live Frontend DevTools

A future Live DevTools panel should expose:

```text
● LIVE

Transport
  SSE

HTTP
  HTTP/1.1

Stream
  7a3...

Subscriptions
  user:42
  workspace:17
  project:991

Revision
  project:991 = 928

Recent Events
  #12891 project.updated
  #12892 task.updated

Replay
  3 events

Reconnects
  1

Queue / Recovery
  healthy
```

DevTools should make realtime behavior easier to reason about than hand-built WebSocket/SSE applications.

---

# 30. Frontend Architectural Rules

**1. Vite is the frontend build and development engine.**

**2. React owns rendering and local UI state.**

**3. TanStack Router owns client navigation.**

**4. TanStack Query is the common server-state cache.**

**5. A feature may use ordinary Query freshness or Live synchronization without changing cache architecture.**

**6. Protobuf defines shared contracts.**

**7. Connect-RPC handles explicit typed web reads and commands.**

**8. One physical SSE connection carries many logical subscriptions.**

**9. Logical subscriptions are changed through typed control calls.**

**10. Native EventSource owns standard SSE reconnect behavior.**

**11. Live Client owns connection lifecycle, not leaf components.**

**12. Event IDs and resource revisions are tracked separately.**

**13. Replay is preferred when possible; snapshots restore correctness when replay is insufficient.**

**14. Optimistic state is temporary until reconciled with an authoritative server result/event.**

**15. WebSockets are reserved for genuinely continuous bidirectional interaction.**

**16. Wails reuses the same React, Query, service, and Live concepts on desktop.**

**17. HTTP/1.1 remains a first-class target.**

**18. Realtime is available everywhere but forced nowhere.**

---

# 31. Frontend Build Order

```text
1. Vite + React + TypeScript
2. TanStack Router
3. TanStack Query
4. Generated Protobuf / Connect contracts
5. Connect-RPC query/command client
6. LiveClient orchestrator
7. Stream registration
8. EventSource Live Stream
9. Subscription Registry
10. ProtoJSON event decoding
11. Query Adapter
12. Revision Tracker
13. Replay / Recovery Manager
14. Snapshot recovery
15. Optimistic reconciliation
16. WebSocket / Live Socket
17. Presence / Rooms
18. Wails Desktop Bridge
19. Live DevTools
```

---

# 32. Complete Frontend Architecture

```text
                              LIVE FRONTEND

                           Vite + TypeScript
                                  │
                                React
                                  │
                           TanStack Router
                                  │
                  ┌───────────────┴───────────────┐
                  │                               │
           Local React State              TanStack Query
                                                   ▲
                                                   │
                                              Live Client
                          ┌────────────────────────┼────────────────────────┐
                          │                        │                        │
                     Typed RPC                Live Stream              Live Socket
                          │                        │                        │
                    Connect-RPC                   SSE                  WebSocket
                          │                        │                        │
                          └────────────────────────┼────────────────────────┘
                                                   │
                                      Generated Protobuf Contracts
                                                   │
                                          Backend / Wails
```

---

# 33. Commercial Positioning

Live Frontend is not a second frontend architecture reserved for realtime products.

It is one frontend architecture that can scale from:

```text
Request-driven
    ↓
Synchronized
    ↓
Collaborative
```

without changing the fundamental application model.

That means teams can build standard product features quickly, then make specific resources live when the product requires it.

# **Live**
### **by Covalent Designs**

**The full-stack framework for building better apps and websites—with realtime built in.**

# **Build standard apps better. Build live apps best.**

