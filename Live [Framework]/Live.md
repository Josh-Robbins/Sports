# Live
## by Covalent Designs

**Live is a general-purpose, type-safe full-stack framework for building high-performance web and desktop applications—with realtime built directly into the architecture.**

Live is not limited to chat, collaboration, dashboards, or other applications that are "realtime-first." A standard website, CMS, CRM, admin panel, form-heavy application, e-commerce experience, internal tool, or desktop application can use the same frontend, service, data, authentication, and transport architecture. Realtime capabilities are added only where they improve the product.

The key advantage is an **incremental realtime path**: a feature can begin as a normal typed request-driven screen, become automatically synchronized later, and eventually add high-frequency collaboration without replacing its state model or service layer.

This avoids the common **architecture fragmentation trap** where standard application features and realtime features require separate networking, state-management, and backend designs.

The central design principles are:

**Typed reads and commands travel from the client to the backend through Connect-RPC or Wails IPC.**

**The backend remains authoritative for persistent state. When interested clients should stay current automatically, authoritative changes are distributed through Live's realtime synchronization layer.**

**TanStack Query is the common server-state cache whether data arrived from a normal query, a realtime event, a replay, or a recovery snapshot.**

**Realtime is built in, but never forced.**

A Live application can therefore grow incrementally:

```text
Standard Page / Website
    Connect-RPC + TanStack Query

Synchronized Application
    Connect-RPC + TanStack Query + SSE

Collaborative / High-Frequency Application
    Connect-RPC + SSE + Melody WebSockets

Desktop Application
    Wails IPC + Live Desktop Events + Ent + SQLite
```

The React components and core application services do not have to be redesigned as a feature moves from one level to another.

**Build standard apps better. Build live apps best.**

## Table Of Contents

- [Frontend](#frontend)
  - [1. The Structure Layer (Vite & React)](#1-the-structure-layer-vite-react)
  - [2. The Navigation Layer (TanStack Router)](#2-the-navigation-layer-tanstack-router)
  - [3. The Server-State Cache Layer (TanStack Query)](#3-the-server-state-cache-layer-tanstack-query)
  - [4. The Shared Protocol Layer (Protobuf)](#4-the-shared-protocol-layer-protobuf)
  - [5. The Live Client / Realtime Manager](#5-the-live-client-realtime-manager)
  - [6. The SSE / Live Stream](#6-the-sse-live-stream)
  - [7. HTTP/1.1, HTTP/2, and Transport Compatibility](#7-http11-http2-and-transport-compatibility)
  - [8. The WebSocket Layer (Melody Client Connection)](#8-the-websocket-layer-melody-client-connection)
  - [9. The Typed Query & Command Layer (Connect-RPC)](#9-the-typed-query-command-layer-connect-rpc)
  - [10. Optimistic Interaction & Reconciliation](#10-optimistic-interaction-reconciliation)
  - [11. Delta Synchronization](#11-delta-synchronization)
  - [12. The Desktop Transport Layer (Wails)](#12-the-desktop-transport-layer-wails)
- [Frontend Stack](#frontend-stack)
- [Backend](#backend)
  - [1. The Core Infrastructure Layer (Go & Wails)](#1-the-core-infrastructure-layer-go-wails)
  - [2. The HTTP Routing & Compatibility Layer (Chi)](#2-the-http-routing-compatibility-layer-chi)
  - [3. The HTTP Security Layer](#3-the-http-security-layer)
  - [4. The Shared Protocol Layer (Protobuf)](#4-the-shared-protocol-layer-protobuf-1)
  - [5. The Query, Command & Service Interface (Connect-RPC)](#5-the-query-command-service-interface-connect-rpc)
  - [6. The Application Service Layer](#6-the-application-service-layer)
  - [7. The Data Layer (Ent)](#7-the-data-layer-ent)
  - [8. The Authentication & Session Layer (Goth, Gothic & Gorilla Sessions)](#8-the-authentication-session-layer-goth-gothic-gorilla-sessions)
  - [9. The Event Distribution Layer (Live Go Channel PubSub Hub)](#9-the-event-distribution-layer-live-go-channel-pubsub-hub)
  - [10. The Event Hub Fan-Out Pattern](#10-the-event-hub-fan-out-pattern)
  - [11. Scoped & Multiplexed Subscriptions](#11-scoped-multiplexed-subscriptions)
  - [12. Per-Subscriber Buffered Channels](#12-per-subscriber-buffered-channels)
  - [13. Slow Subscriber & Backpressure Policy](#13-slow-subscriber-backpressure-policy)
  - [14. Revision-Based Synchronization](#14-revision-based-synchronization)
  - [15. Event IDs, Resume & Replay](#15-event-ids-resume-replay)
  - [16. Snapshot Recovery](#16-snapshot-recovery)
  - [17. The Native SSE Layer](#17-the-native-sse-layer)
  - [18. Context-Driven Stream Cleanup](#18-context-driven-stream-cleanup)
  - [19. SSE Heartbeats & Connection Health](#19-sse-heartbeats-connection-health)
  - [20. Melody WebSocket Layer](#20-melody-websocket-layer)
  - [21. Durable vs Ephemeral Live State](#21-durable-vs-ephemeral-live-state)
  - [22. Presence & Rooms](#22-presence-rooms)
  - [23. The Common Live Transport Architecture](#23-the-common-live-transport-architecture)
  - [24. The Transport Selection Rule](#24-the-transport-selection-rule)
  - [25. Backend Support for Optimistic Commands](#25-backend-support-for-optimistic-commands)
  - [26. Backend Concurrency Rule](#26-backend-concurrency-rule)
  - [27. Transactional Outbox & Durable Event Publication](#27-transactional-outbox-durable-event-publication)
  - [28. Sharded Event Hub Design](#28-sharded-event-hub-design)
  - [29. Horizontal Scaling](#29-horizontal-scaling)
  - [30. Desktop Runtime Layer (Wails)](#30-desktop-runtime-layer-wails)
  - [31. Proven Components Philosophy](#31-proven-components-philosophy)
- [Backend Stack](#backend-stack)
- [Complete Web Architecture](#complete-web-architecture)
- [Complete Desktop Architecture](#complete-desktop-architecture)
- [Core Architectural Rules](#core-architectural-rules)
- [How Live Improves All Apps and Websites](#how-live-improves-all-apps-and-websites)
- [Scalability Design Goal](#scalability-design-goal)
- [Live Positioning](#live-positioning)

---

## Frontend

### 1. The Structure Layer (Vite & React)

- **Vite** serves as the frontend build engine.
- It compiles TypeScript and React assets, provides fast Hot Module Replacement during development, and creates optimized production bundles.
- When compiling for desktop through **Wails**, Vite generates static frontend assets that Wails embeds directly into the Go application.
- **React** handles rendering and UI composition.
- React local state is reserved for temporary client-only interface behavior such as:
  - dialogs
  - menus
  - tabs
  - hover/focus state
  - temporary selections
  - unsaved UI interactions
  - transient form state

Persistent server-owned data should not be duplicated unnecessarily in React component state.

Live does not require every React screen to be realtime. Static pages, public content, forms, and ordinary request-driven screens can remain simple. The Live Client only needs to establish realtime subscriptions when the current application scope benefits from them.

---

### 2. The Navigation Layer (TanStack Router)

- **TanStack Router** manages client-side application routing with strong TypeScript inference.
- It handles:
  - routes
  - nested layouts
  - route parameters
  - search parameters
  - navigation
  - route-level context
  - loading boundaries where appropriate
- Navigation occurs without full page reloads.
- Route definitions become part of the frontend type system, reducing mismatches between URLs, parameters, and components.
- Route-level data requirements can determine which Live subscriptions are active so resources are not streamed when a route no longer needs them.

---

### 3. The Server-State Cache Layer (TanStack Query)

**TanStack Query** is Live's common in-memory cache for authoritative backend state.

The important design choice is that **request-loaded and realtime-updated data live in the same cache**. A resource can be loaded normally through Connect-RPC and later kept current by SSE, WebSockets, Wails IPC, replayed events, or a recovery snapshot without requiring a second state system.

Data can enter the Query cache from:

- Connect-RPC reads
- SSE
- WebSockets
- Wails IPC
- Live Desktop events
- initial application bootstrap
- replayed events
- resynchronization snapshots

Incoming Live events update existing cache entries with APIs such as:

```ts
queryClient.setQueryData(...)
```

This lets Live use realtime as an **update and invalidation layer over the same server-state cache** rather than creating separate "normal" and "live" application architectures.

React components simply subscribe to TanStack Query and re-render when the cached state changes. A screen that begins as request-driven can later become synchronized without rewriting the component around a different data store.

Realtime-owned resources may use long-lived Query settings where appropriate:

- long or infinite `staleTime`
- long or infinite `gcTime`
- disabled refetch-on-focus when Live synchronization is authoritative
- disabled redundant refetch behavior when the client is already current

Non-Live resources continue to use ordinary TanStack Query freshness, invalidation, pagination, and refetch rules.

Query cache updates must remain immutable.

TanStack Query is therefore the:

**Server-State Cache Layer**

It is not a replacement for local React UI state.

---

### 4. The Shared Protocol Layer (Protobuf)

- **Protobuf** defines the shared message contracts used by both Go and TypeScript.
- Application messages are defined once in `.proto` files.
- Those definitions generate:
  - Go message types
  - TypeScript message types
- The same protocol definitions can be used for:
  - Connect-RPC queries
  - Connect-RPC commands
  - command responses
  - SSE event payloads
  - WebSocket messages
  - background jobs
  - service communication
  - synchronization snapshots
  - presence messages
  - room messages

This creates a single shared protocol instead of manually maintaining separate Go and TypeScript interfaces.

Every significant Live state event should contain synchronization metadata such as:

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

These are the canonical Protobuf field names and wire names. Generated TypeScript code may expose camelCase property accessors, but the shared schema and protocol vocabulary stay snake_case.

Use baseline Live event types consistently:

```text
PATCH
SNAPSHOT
INVALIDATION
NOTIFICATION
PRESENCE
ROOM
```

This allows the frontend to:

- detect duplicate events
- detect stale events
- detect out-of-order events
- detect missing revisions
- reconcile optimistic commands
- resume after reconnects
- safely request or trigger resynchronization

#### Transport Encoding

Protobuf remains the **schema source of truth**, while the wire representation can match the transport:

```text
Connect-RPC  → generated Protobuf messages
WebSocket    → binary Protobuf where appropriate
SSE          → Protobuf-defined JSON event payloads
```

Because SSE is a UTF-8 text stream, using schema-defined JSON keeps EventSource traffic efficient, standards-friendly, and easy to inspect in browser developer tools without unnecessary Base64 encoding.

---

### 5. The Live Client / Realtime Manager

The frontend should use a centralized **Live Client** rather than allowing arbitrary React components to create their own network streams.

Conceptually:

```text
Application
    │
    ▼
Live Client
    │
    ├── Connection Manager
    ├── Subscription Registry
    ├── User / Workspace / Resource Scopes
    ├── Revision Tracker
    ├── Replay / Resume Manager
    ├── Snapshot Recovery
    ├── Optimistic Reconciliation
    ├── Presence / Rooms
    ├── SSE Stream
    └── WebSocket Connections
```

The Live Client is responsible for:

- opening connections only when needed
- closing connections when scopes are no longer active
- multiplexing logical subscriptions
- decoding typed events
- validating message types
- tracking revisions
- deduplicating events
- detecting stale state
- handling reconnects
- resuming from the last known event
- replaying missed events when available
- requesting snapshots when replay is unavailable
- routing updates into TanStack Query
- preventing duplicate connections
- exposing connection health to the UI

Individual leaf components should normally consume Query data rather than directly owning network streams.

A developer-facing status API can eventually expose states such as:

```text
LIVE
CONNECTING
RECOVERING
RESYNCING
OFFLINE
```

---

### 6. The SSE / Live Stream

**SSE is the default Live transport for one-way server-to-client synchronization.**

The React application uses native browser `EventSource` connections to the Chi backend.

SSE is appropriate for:

- database-driven state changes
- application events
- notifications
- job progress
- workflow status
- resource changes
- server-generated updates
- workspace changes
- user-specific events
- system status changes
- cache synchronization
- live invalidation or patch delivery

The data flow becomes:

```text
Chi SSE
   ↓
EventSource
   ↓
Live Client
   ↓
Decode Typed Event
   ↓
Event ID / Revision Check
   ↓
Replay or Resync if needed
   ↓
queryClient.setQueryData()
   ↓
React Updates
```

#### One Physical Stream, Many Logical Subscriptions

Live should normally use **one physical SSE connection per frontend runtime**, with many logical resource subscriptions multiplexed through it.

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
   ├── jobs
   └── system
```

The physical stream and the logical subscription set are separate concepts.

When routes or features need different resources, Live Client updates the desired subscription scopes through a small **typed subscription-control path** rather than opening another EventSource for every resource.

Conceptually:

```text
Live Client
   │
   ├── SSE connection ───────────────► receives events
   │
   └── Connect-RPC subscription control
            │
            ├── subscribe workspace:17
            ├── subscribe project:991
            └── unsubscribe project:552
```

The server associates those authorized scopes with the existing Live stream and updates the Hub registrations behind it.

This gives Live:

- one physical server-to-client stream
- dynamic route/resource subscriptions
- server-side authorization for every scope
- fewer persistent browser connections
- clean HTTP/1.1 behavior
- no need to reconnect the SSE transport simply because a page's logical subscriptions changed

When no active route or feature requires realtime synchronization, Live Client may close the stream entirely.

When a stream is no longer needed, Live Client deliberately closes it rather than relying only on eventual browser cleanup.

---

### 7. HTTP/1.1, HTTP/2, and Transport Compatibility

**HTTP/1.1 is a first-class compatibility baseline for Live.**

Live must work correctly and efficiently on:

- HTTP/1.1
- HTTP/2
- newer HTTP transports when supported by the deployment environment

HTTP/2 is an optimization, not a requirement.

The application programming model should not change based on the negotiated HTTP version:

```text
                    Live
                     │
                  net/http
                     │
         ┌───────────┼───────────┐
         ▼           ▼           ▼
      HTTP/1.1     HTTP/2     newer HTTP
```

A typical HTTP/1.1 Live application should normally need only:

```text
1 multiplexed SSE connection
+
normal Connect-RPC requests
+
optional WebSocket connection
```

This leaves connection capacity available for authentication, assets, uploads, downloads, and other normal web traffic.

HTTP/2 and newer transports can improve multiplexing and connection efficiency automatically without creating a separate Live architecture.

#### Optional Cross-Tab Coordination

A future Live optimization may allow multiple tabs from the same application to coordinate through browser primitives such as `BroadcastChannel` or `SharedWorker` so that several tabs can share or coordinate a smaller number of server connections.

```text
Tab A ─┐
Tab B ─┤
Tab C ─┼── Shared Live Coordination ── Server
Tab D ─┤
Tab E ─┘
```

This is an optimization rather than a requirement for the first implementation.

---

### 8. The WebSocket Layer (Melody Client Connection)

Raw browser **WebSocket** connections are used when continuous bidirectional communication is required.

Live uses **Melody** on the Go backend as the established WebSocket foundation rather than rebuilding low-level WebSocket session and broadcast machinery.

WebSockets are appropriate for:

- collaborative editing
- shared drawing
- cursor/pointer movement
- multiplayer-style interaction
- rapid client-generated events
- control handoff
- live shared workspaces
- room communication
- typing indicators
- high-frequency presence interactions

Incoming WebSocket events follow the same Live synchronization path where they affect cached application state:

```text
Melody
   ↓
WebSocket
   ↓
Live Client
   ↓
Protobuf Decode
   ↓
Revision / Event Check
   ↓
TanStack Query
   ↓
React
```

SSE and WebSockets therefore differ primarily in transport direction and interaction pattern, not in the surrounding state architecture.

---

### 9. The Typed Query & Command Layer (Connect-RPC)

**Connect-RPC** handles explicit strongly typed communication between the web frontend and backend.

It can be used for both **reads** and **commands**.

Typed reads include:

- initial page data
- bootstrap state
- search results
- paginated data
- on-demand details
- resynchronization snapshots
- data that does not benefit from a persistent subscription

Typed commands include:

- create
- save
- update
- delete
- submit
- start job
- stop job
- change settings
- change permissions
- perform administrative actions

The normal request path becomes:

```text
React
  ↓
Connect-RPC
  ↓
Go Application Service
```

For a state-changing command:

```text
React
  ↓
Connect-RPC
  ↓
Application Service
  ↓
Ent Transaction
  ↓
Commit
  ↓
Live Event
  ↓
SSE / Melody
  ↓
TanStack Query
```

This preserves two clear rules:

**Queries request authoritative state when the client needs it.**

**Commands request change; Live events communicate authoritative change to interested clients.**

This is what lets Live remain excellent for ordinary request-driven applications while also eliminating repeated refetch loops where realtime synchronization is beneficial.

---

### 10. Optimistic Interaction & Reconciliation

Live should support optimistic updates for interactions where immediate UI feedback improves the experience.

```text
User Action
    ↓
Optimistic Local Update
    ↓
Typed Command
    ↓
Server Validation + Commit
    ↓
Authoritative Live Event
    ↓
Reconcile
```

Commands can include metadata such as:

```text
command_id
client_id
resource_id
expected_revision
```

The resulting event can include the associated `command_id` so Live Client can automatically determine whether to:

- confirm the optimistic result
- merge a server correction
- roll back a rejected command
- resolve a revision conflict

Ordinary applications benefit from this just as much as collaboration-heavy applications because forms, toggles, drag-and-drop interfaces, admin screens, and CRUD workflows all feel faster when the network round trip does not block immediate feedback.

---

### 11. Delta Synchronization

Live should prefer sending the **smallest useful authoritative change** rather than replacing an entire resource whenever practical.

Instead of:

```text
Send entire 250 KB project
```

for one changed field, Live can send:

```text
project:123
revision 78 → 79

tasks.913.status = "complete"
```

The Live Client applies the change to TanStack Query and only React components depending on the changed state need to update.

Full snapshots remain available when:

- the resource is small
- a complete replacement is simpler
- the client is stale
- replay is unavailable
- the server intentionally resets the resource state

---

### 12. The Desktop Transport Layer (Wails)

For desktop builds, **Wails** embeds the Vite frontend into the Go application.

The desktop frontend can use Wails IPC to communicate directly with Go.

The web and desktop versions should hide their transport differences behind common Live interfaces.

For example:

```ts
interface CommandTransport {
  updateProject(input: UpdateProject): Promise<void>
}
```

Web:

```text
React
  ↓
Connect-RPC
  ↓
Go Application Services
```

Desktop:

```text
React
  ↓
Wails IPC
  ↓
Go Application Services
```

Where desktop state changes must be pushed back to the frontend independently of a command response, Live Desktop can bridge Go application events through Wails' event/IPC mechanisms into the same Live Client and TanStack Query synchronization layer.

The frontend UI and backend application services should not care which transport is being used.

---

# Frontend Stack

- **TypeScript**
- **Vite**
- **React**
- **TanStack Router**
- **TanStack Query**
- **Protobuf**
- **Connect-RPC**
- **Native EventSource**
- **Native WebSocket**
- **Live Client / Centralized Realtime Manager**
- **Revision Tracking**
- **Replay / Resume**
- **Snapshot Recovery**
- **Optimistic Reconciliation**
- **Wails IPC / Live Desktop Bridge**

---

# Backend

The backend is **a highly concurrent, general-purpose Go application platform built around Chi, Melody, Connect-RPC, Protobuf, Ent, Goth, Gothic, Gorilla Sessions, PostgreSQL, SQLite, Wails, and the Live Publish-Subscribe Event Hub**.

Live's backend is not a realtime sidecar attached to an otherwise conventional application. The same Go application-service layer handles standard reads, commands, background work, desktop IPC, persistence, and realtime publication.

A feature that never needs a live connection still benefits from:

- typed Connect-RPC services
- Go concurrency
- clear application-service boundaries
- Ent-backed persistence
- shared Protobuf contracts
- the same authentication and authorization model

When a state change should propagate automatically, the same service layer records and publishes a Live event without introducing a second backend architecture.

The backend therefore:

- serves typed reads
- receives typed commands
- authenticates and authorizes users
- runs business logic
- manages transactions
- persists state
- coordinates background work
- records durable application events when required
- distributes state changes to interested clients
- supports high-frequency collaborative traffic without forcing it through the database

This is the backend half of Live's incremental realtime model: **standard request-driven behavior and realtime behavior share the same services, data model, and security boundaries.**

---

### 1. The Core Infrastructure Layer (Go & Wails)

- **Go** drives the backend.
- Goroutines are used for:
  - concurrent HTTP requests
  - Connect-RPC services
  - SSE streams
  - WebSocket sessions
  - background jobs
  - event distribution
  - service operations
  - outbox dispatch
  - connection writers
- Go's scheduler distributes runnable goroutines across available OS threads and CPU cores.
- **Wails** provides the desktop runtime.
- Wails embeds the Vite frontend and exposes Go functionality through IPC.
- Desktop and web deployments share the same core application services wherever practical.

The performance goal is not simply to create many goroutines. The architecture keeps request handling, database work, event fan-out, and network writing separated so slow clients do not unnecessarily slow ordinary application traffic.

---

### 2. The HTTP Routing & Compatibility Layer (Chi)

- **Chi** provides the web server and routing foundation.
- Chi routes handle:
  - Connect-RPC
  - OAuth login routes
  - OAuth callback routes
  - SSE endpoints
  - Melody WebSocket upgrade routes
  - session middleware
  - health endpoints
  - ordinary HTTP endpoints where appropriate
  - uploads/downloads where appropriate
  - application middleware
- Chi is built around Go's standard `net/http` interfaces, allowing native integration with the rest of the Go ecosystem.

Live treats **HTTP/1.1 as a fully supported baseline**. HTTP/2 and newer protocols improve transport efficiency when available but do not define a different framework model.

The same server code should operate behind normal HTTP infrastructure without forcing application developers to manage protocol-specific branches.

---

### 3. The HTTP Security Layer

**`go-chi/cors`** manages cross-origin policy when required.

**`unrolled/secure`** centralizes HTTP security policy configuration.

Production security settings should be explicitly configured rather than assumed.

These may include:

- HTTPS enforcement
- HSTS
- Content Security Policy
- frame protection
- MIME sniffing protection
- Referrer Policy
- Permissions Policy
- secure cookie behavior
- proxy-aware configuration where required

Security middleware complements, but does not replace:

- authentication
- authorization
- CSRF protection
- input validation
- session management
- application-level permission checks
- subscription authorization
- room authorization

---

### 4. The Shared Protocol Layer (Protobuf)

Protobuf defines the shared message model for the entire application.

The same `.proto` definitions generate:

```text
.proto
  ├── Go Types
  └── TypeScript Types
```

These types are used by:

- Connect-RPC queries
- Connect-RPC commands
- SSE event payloads
- WebSockets
- internal events
- service messages
- background jobs
- snapshots
- presence messages
- synchronization payloads

All Live state events should include revision or ordering information where appropriate.

For example:

```text
WorkspaceUpdated
    event_id
    workspace_id
    revision
    command_id
    timestamp
    payload
```

This allows reliable synchronization without assuming perfect network delivery.

---

### 5. The Query, Command & Service Interface (Connect-RPC)

Connect-RPC provides strongly typed service handlers for both reads and commands.

It can be used for:

- frontend data queries
- initial bootstrap data
- snapshots and resynchronization
- frontend commands
- administrative APIs
- server-to-server communication
- external service integrations
- internal service APIs
- gRPC-compatible consumers

Connect handlers should remain thin.

They should:

```text
Receive Request
      ↓
Authenticate
      ↓
Authorize
      ↓
Validate
      ↓
Invoke Application Service
```

Business logic should not live directly inside the transport handler.

This makes Connect-RPC useful even when a feature does not need realtime behavior, which is one reason Live can serve as a general application framework rather than only a collaboration framework.

---

### 6. The Application Service Layer

Application Services contain the core business logic.

They handle:

- validation
- authorization decisions
- transactions
- domain logic
- persistence
- queries
- command execution
- event creation
- background-work coordination

All transports call the same service layer:

```text
Connect-RPC
Chi
Melody
Wails IPC
Background Jobs
      │
      ▼
Application Services
      │
      ▼
Ent
```

This prevents transport-specific business logic.

A service is not required to publish a Live event merely because it ran. Events are published when a successful change is relevant to other subscribers, caches, jobs, or clients.

---

### 7. The Data Layer (Ent)

**Ent** provides the generated, strongly typed ORM and data graph.

Ent manages persistent application entities and queries.

Deployment targets are:

```text
Cloud
  ↓
PostgreSQL
```

and:

```text
Desktop / Local
  ↓
SQLite
```

The application service layer talks to Ent rather than directly depending on a particular database engine.

The resulting structure is:

```text
Application Services
        ↓
       Ent
     ↙     ↘
SQLite   PostgreSQL
```

This data layer works equally well for ordinary request-driven applications and Live synchronized resources.

---

### 8. The Authentication & Session Layer (Goth, Gothic & Gorilla Sessions)

**Goth** provides OAuth2/OIDC provider implementations and normalized authenticated user identity information.

**Gothic** manages the HTTP-facing OAuth workflow.

Gothic handles:

- beginning OAuth authentication
- OAuth state
- provider redirects
- provider callbacks
- temporary OAuth session state
- retrieving the authenticated Goth user

Gothic uses **Gorilla Sessions** through its configurable session store.

The architecture explicitly separates:

```text
Goth
    = OAuth provider implementations

Gothic
    = OAuth flow management

Gorilla Sessions
    = Session infrastructure

Application Session
    = Long-lived authenticated login state
```

The Gothic OAuth session is used during the authentication process.

After authentication succeeds, the application creates its normal authenticated application session.

That application session may use the same Gorilla Sessions infrastructure while remaining a separate session from Gothic's temporary OAuth state.

The login flow becomes:

```text
User
  ↓
Gothic
  ↓
Goth Provider
  ↓
OAuth Provider
  ↓
Callback
  ↓
Gothic Validates OAuth State
  ↓
Authenticated Goth User
  ↓
Application User Lookup/Create
  ↓
Application Session Created
  ↓
Authenticated Cookie
```

Application sessions should use:

- strong signing/encryption keys
- `HttpOnly`
- `Secure` in production
- appropriate `SameSite`
- explicit expiration
- session rotation
- logout/revocation
- CSRF protection where required

For a simple single-instance deployment, a properly configured Gorilla cookie session store may be sufficient.

For cloud deployments requiring:

- centralized logout
- session revocation
- device tracking
- server-controlled expiration
- multi-instance synchronization

the same application session abstraction can use a server-side persistent session store.

The architectural rule is:

**Goth identifies providers. Gothic controls the OAuth flow. Gorilla Sessions provides session infrastructure. The application controls the long-lived authenticated login session.**

---

### 9. The Event Distribution Layer (Live Go Channel PubSub Hub)

The backend uses an in-process **Publish-Subscribe Live Event Hub** built around Go channels and goroutines.

This hub is the central realtime fan-out mechanism, but ordinary application requests do not have to pass through it.

Application Services do not send network messages directly.

For state changes that should propagate, the conceptual flow is:

```text
Application Service
        ↓
Database Transaction
        ↓
Transactional Outbox Record
        ↓
Commit
        ↓
Live Dispatcher
        ↓
Live Event Hub
```

This separates business logic and database correctness from network delivery.

---

### 10. The Event Hub Fan-Out Pattern

The Live Event Hub uses a **true fan-out architecture**.

A single channel must not simply be read by every client goroutine because competing receivers would divide events between themselves instead of broadcasting every relevant event to every subscriber.

Instead:

```text
Application / Outbox Dispatcher
        │
        ▼
   Hub Ingress Channel
        │
        ▼
┌────────────────────────┐
│       Live Hub         │
│                        │
│ Subscriber Registry    │
└───────────┬────────────┘
            │
       Fan-Out Copies
            │
   ┌────────┼────────┬────────┐
   ▼        ▼        ▼        ▼
Sub A      Sub B    Sub C    Sub D
Channel   Channel  Channel  Channel
   │        │        │        │
  SSE      SSE    Melody     SSE
```

Each subscriber receives its own channel or delivery queue.

The Hub owns:

- subscriber registration
- subscriber removal
- subscription scopes
- publication
- event filtering
- replay buffers
- connection-independent delivery metadata

This prevents arbitrary goroutines from directly mutating the subscriber registry.

---

### 11. Scoped & Multiplexed Subscriptions

Not every subscriber should receive every event.

The Live Event Hub supports scoped subscriptions such as:

- user
- organization
- workspace
- project
- session
- room
- document
- resource
- event type

Example:

```text
workspace:123
   │
   ├── Client A
   ├── Client B
   └── Client C

workspace:456
   │
   ├── Client D
   └── Client E
```

An event for `workspace:123` only reaches subscribers authorized for that scope.

For SSE clients, many scopes can belong to one physical Live stream. The Live Client changes that logical scope set through typed subscription-control requests, and the server updates the Hub registrations associated with the existing stream.

```text
Physical Stream: client-abc
   │
   ├── user:42
   ├── workspace:123
   └── project:991
```

Every subscribe/unsubscribe operation is authorized server-side. A client cannot gain access to an event scope merely by naming it.

This multiplexed model keeps Live efficient under HTTP/1.1 while preserving resource-level authorization and routing.

---

### 12. Per-Subscriber Buffered Channels

Each subscriber receives a **bounded buffered channel** or equivalent bounded delivery queue.

This isolates the main Live Hub from temporarily slow clients.

```text
Live Hub
    ↓
Buffered Subscriber Channel
    ↓
Connection Writer Goroutine
    ↓
Network
```

The database transaction, application service, and central Hub must never block indefinitely because one user's network connection is slow.

---

### 13. Slow Subscriber & Backpressure Policy

Every subscriber buffer must have a defined limit.

When a subscriber cannot keep up, the system follows an explicit policy rather than allowing unbounded memory growth.

Depending on the event type, Live may:

- coalesce superseded state updates
- discard replaceable intermediate events
- preserve non-replaceable durable events within the replay policy
- mark the client stale
- trigger resynchronization
- disconnect a chronically slow subscriber
- force the client to reconnect from a fresh snapshot

For state synchronization, the safe general strategy is:

```text
Client Falls Behind
       ↓
Revision Gap Detected
       ↓
Replay Missing Events if Available
       ↓
Otherwise Mark Client Stale
       ↓
Receive Fresh Snapshot
       ↓
Resume Live Stream
```

The system should not try to preserve unlimited event history in every subscriber buffer.

---

### 14. Revision-Based Synchronization

State-bearing resources should have revision or version identifiers where practical.

Example:

```text
Project Revision 41
       ↓
ProjectUpdated → Revision 42
       ↓
ProjectUpdated → Revision 43
```

If the frontend has revision `41` but receives revision `43`, it knows revision `42` may have been missed.

The Live Client can then attempt replay or resynchronization.

This allows the architecture to remain fast without pretending the network is perfectly reliable.

---

### 15. Event IDs, Resume & Replay

Each significant Live event should have a stable event identifier.

Example:

```text
10421
10422
10423
```

If the connection is lost after `10423`, the client can reconnect and resume from the last known event.

```text
Last known event: 10423
          ↓
Reconnect
          ↓
Replay 10424, 10425, 10426
```

The Live Hub should maintain a **bounded replay window** appropriate to the deployment and event type.

Replay is especially useful for:

- temporary Wi-Fi loss
- mobile network changes
- laptop sleep/wake
- short proxy interruptions
- brief server reconnects

Replay is not an unlimited event store. It is a short recovery mechanism.

---

### 16. Snapshot Recovery

If the required event is no longer available in the replay window, Live falls back to an authoritative snapshot.

```text
Replay unavailable
       ↓
Request / Receive Snapshot
       ↓
Set Current Revision
       ↓
Resume Live Events
```

Snapshots can be delivered through Connect-RPC or another typed Live recovery path.

This guarantees that a client can recover even when it has been offline longer than the replay window.

---

### 17. The Native SSE Layer

SSE is implemented through Chi using Go's standard HTTP streaming support and `http.Flusher`.

Each physical SSE connection owns a connection writer that receives events for all logical scopes attached to that client stream.

Conceptually:

```go
func stream(w http.ResponseWriter, r *http.Request) {
    ctx := r.Context()

    subscriber := hub.Subscribe(...)
    defer hub.Unsubscribe(subscriber)

    flusher, ok := w.(http.Flusher)
    if !ok {
        http.Error(w, "streaming unsupported", http.StatusInternalServerError)
        return
    }

    for {
        select {
        case <-ctx.Done():
            return

        case event, ok := <-subscriber.Events:
            if !ok {
                return
            }

            // Encode typed SSE event
            // Include SSE id / event metadata
            // Write event frame
            // Flush response
            flusher.Flush()
        }
    }
}
```

Live's actual implementation should centralize repeated framing, heartbeat, authorization, resume, replay, and cleanup behavior so application developers do not write this boilerplate themselves.

---

### 18. Context-Driven Stream Cleanup

Every SSE handler must listen to:

```go
r.Context().Done()
```

The request context represents the lifetime of the client connection.

When the client disconnects:

```text
Browser / Live Client
      ↓
EventSource closes
      ↓
HTTP Connection Ends
      ↓
r.Context().Done()
      ↓
SSE Goroutine Returns
      ↓
defer hub.Unsubscribe()
      ↓
Subscriber Removed
      ↓
Resources Reclaimed
```

This cleanup pattern prevents accumulation of:

- abandoned goroutines
- stale subscription entries
- abandoned channels
- unnecessary buffers
- stale network writers
- retained resource references

This behavior should be built into Live Core rather than left to each application.

---

### 19. SSE Heartbeats & Connection Health

The backend should periodically send lightweight SSE heartbeat comments.

For example:

```text
: heartbeat
```

Heartbeats help:

- keep idle streams alive through reverse proxies
- expose broken connections
- prevent intermediary idle timeouts
- provide operational health visibility

Heartbeats do not update TanStack Query.

The Live Client can combine heartbeats, browser connection events, replay state, and reconnect status into a simple application-facing Live status.

---

### 20. Melody WebSocket Layer

**Melody** remains the established bidirectional WebSocket foundation for Live.

Melody handles lower-level WebSocket concerns such as:

- connection lifecycle
- sessions
- concurrent writes
- broadcasts
- selective broadcasts
- connected clients
- ping/pong behavior
- WebSocket message handling

Live wraps Melody rather than exposing Melody as the application's high-level state architecture.

Conceptually:

```text
Live API / Live Room
      ↓
Live Hub
      ↓
Melody Integration
      ↓
WebSocket
      ↓
Client
```

Application code should normally use Live concepts such as rooms, scopes, publications, presence, and events rather than directly coupling domain logic to Melody APIs.

This lets Live benefit from established WebSocket infrastructure without unnecessarily reinventing it.

---

### 21. Durable vs Ephemeral Live State

Live distinguishes persistent business state from high-frequency ephemeral interaction state.

#### Durable State

Examples:

- document saved
- task completed
- comment added
- record updated
- permission changed

Flow:

```text
Command
   ↓
Application Service
   ↓
Ent / Database
   ↓
Transactional Outbox
   ↓
Live Event
```

#### Ephemeral State

Examples:

- cursor movement
- pointer position
- user typing
- transient drag operation
- live presence heartbeat
- temporary selection

Flow:

```text
Client
   ↓
Melody WebSocket
   ↓
Live Room / Hub
   ↓
Other Clients
```

Ephemeral interaction should not be forced through the database unless the product actually needs it persisted.

---

### 22. Presence & Rooms

Presence and rooms should be first-class Live capabilities for applications that need them, without becoming mandatory dependencies for applications that do not.

A room can represent:

- workspace
- project
- document
- multiplayer session
- classroom
- collaborative canvas
- control session

Room behavior can coordinate:

- authorization
- subscriptions
- presence
- SSE events
- WebSocket events
- replay scopes
- cleanup

Presence can expose information such as:

- online / offline
- idle
- typing
- active resource
- cursor or pointer metadata
- active client instance

These features make Live well-suited for collaborative software while remaining optional for ordinary sites and applications.

---

### 23. The Common Live Transport Architecture

SSE and Melody share the same application event concepts where appropriate.

```text
                    Live Hub
                       │
           ┌───────────┴───────────┐
           │                       │
          SSE                    Melody
           │                       │
 Request Context             Socket Lifetime
           │                       │
 Subscriber Channel        Room / Subscriber
           │                       │
           ▼                       ▼
         Client                  Client
```

Both transports can share:

- Protobuf-defined event contracts
- subscriber scopes
- authorization rules
- event IDs
- revision tracking
- Live Hub infrastructure
- slow-client policies
- resource cleanup principles

Only the transport behavior differs.

---

### 24. The Transport Selection Rule

Live uses the simplest appropriate transport.

```text
Need an explicit typed read?
        ↓
   Connect-RPC

Need a discrete typed command?
        ↓
   Connect-RPC

Need Server → Client synchronization?
        ↓
       SSE

Need continuous Client ↔ Server interaction?
        ↓
  Melody WebSocket

Need direct local desktop command?
        ↓
    Wails IPC

Need desktop backend → frontend live update?
        ↓
 Live Desktop Event Bridge
```

This prevents overusing WebSockets or streaming when a normal typed request is the better tool.

---

### 25. Backend Support for Optimistic Commands

Application Services should understand command metadata when a frontend performs an optimistic interaction.

Conceptually:

```text
command_id
client_id
resource_id
expected_revision
```

After validation and commit, the authoritative Live event can carry the originating `command_id`.

That allows the frontend to confirm, correct, or roll back optimistic state without custom reconciliation logic for every feature.

The server remains authoritative even though the UI responds immediately.

---

### 26. Backend Concurrency Rule

The most important concurrency rule in the backend is:

**Business logic and database goroutines must never wait on the speed of an individual user's network connection.**

The pipeline should remain:

```text
Application Request / Command
        ↓
Application Service
        ↓
Database Transaction
        ↓
      Commit
        ↓
Transactional Outbox
        ↓
Live Dispatcher
        ↓
Live Hub
        ↓
Per-Subscriber Buffered Channel
        ↓
Connection Writer Goroutine
        ↓
      Network
```

This isolates:

- request processing
- database work
- application logic
- event distribution
- network delivery

from one another.

Ordinary non-Live requests benefit from this separation because realtime fan-out cannot directly hold up the database transaction or request path.

---

### 27. Transactional Outbox & Durable Event Publication

For persistent state that must stay synchronized reliably, Live should use a **transactional outbox**.

The outbox closes the failure window between a successful database commit and event publication. Without it:

```text
Database Commit
      ↓
Process / Server Failure
      ↓
Realtime Event Never Published
```

With the outbox, the business change and the event record are written in the **same database transaction**:

```text
BEGIN TRANSACTION

Update Application State
        +
Insert Live Event into Outbox

COMMIT
```

After commit:

```text
Outbox
   ↓
Live Dispatcher
   ↓
Live Hub
```

The outbox guarantees that the event record is committed atomically with the business state. A reliable dispatcher can then retry publication until the event is accepted for delivery.

Live should treat durable event delivery as **at-least-once**, not exactly-once. Consumers therefore use stable `eventId` values and idempotent handling so retries or replayed events cannot corrupt client state.

The outbox is for **durable authoritative changes**. High-frequency ephemeral traffic such as cursor movement, typing indicators, transient drag state, or presence heartbeats should normally bypass it and travel through Melody-backed realtime paths instead.

---

### 28. Sharded Event Hub Design

A single in-process Hub is the simplest starting implementation, but Live should avoid permanently designing all fan-out around one global serialization point.

The Hub architecture should be capable of sharding by a stable scope such as:

```text
hash(workspaceID)
hash(roomID)
hash(userID)
```

Conceptually:

```text
                    Live Hub

          ┌──────────┼──────────┐
          ▼          ▼          ▼
       Shard 1    Shard 2    Shard 3
          │          │          │
        Topics     Topics     Topics
          │          │          │
     Subscribers Subscribers Subscribers
```

This allows independent fan-out work to be distributed across available CPU cores at high scale.

The first implementation can remain simple while preserving this internal evolution path.

---

### 29. Horizontal Scaling

The initial Live Hub is an **in-process Go PubSub broker**.

This is fast, simple, and appropriate for a single Go server instance.

If cloud deployment later requires several application servers:

```text
Server A ─┐
Server B ─┼── Cross-Instance Broker
Server C ─┘
                ↓
         Local Live Hub
                ↓
        Connected Clients
```

The Application Service layer should publish through an abstraction such as:

```go
type EventPublisher interface {
    Publish(ctx context.Context, event Event) error
}
```

The initial implementation can use the in-memory Live Hub and transactional outbox dispatcher.

A future implementation can add a distributed broker without forcing business logic or frontend code to change.

---

### 30. Desktop Runtime Layer (Wails)

For desktop deployment:

```text
┌─────────────────────────────────────────┐
│                  Wails                  │
│                                         │
│   React + Vite                          │
│        │                                │
│        ▼                                │
│     Live Client                         │
│        │                                │
│        ├── Wails IPC Commands           │
│        └── Live Desktop Events          │
│                 │                       │
│                 ▼                       │
│       Go Application Services           │
│                 │                       │
│                 ▼                       │
│                Ent                      │
│                 │                       │
│                 ▼                       │
│              SQLite                     │
│                                         │
└─────────────────────────────────────────┘
```

The desktop application reuses:

- application services
- business logic
- Ent schemas
- Protobuf models where appropriate
- authorization rules
- domain rules
- Live event concepts
- TanStack Query synchronization

without requiring the local application to unnecessarily route every command through HTTP.

---

### 31. Proven Components Philosophy

Live should **orchestrate proven components rather than unnecessarily replace them**.

Live relies on established parts for the jobs they already perform well:

```text
HTTP / Routing       → Go net/http + Chi
Typed RPC            → Connect-RPC
WebSockets           → Melody
OAuth                → Goth + Gothic
Sessions             → Gorilla Sessions
ORM / Data Graph     → Ent
Frontend Routing     → TanStack Router
Server-State Cache   → TanStack Query
Build Tooling        → Vite
UI Runtime           → React
Desktop Runtime      → Wails
Shared Contracts     → Protobuf
```

Live itself should own the integration and higher-level application behavior that turns these pieces into one cohesive framework:

- Live Client
- Live Hub
- subscription multiplexing
- event envelope
- revision tracking
- replay and resume
- snapshot recovery
- delta synchronization
- optimistic reconciliation
- presence
- rooms
- slow-client handling
- backpressure policy
- transactional outbox integration
- transport coordination
- Live Desktop bridge
- connection health
- developer tooling

Live should **not** create its own HTTP server, WebSocket wire implementation, ORM, OAuth provider library, frontend router, or desktop shell merely for the sake of owning more code.

---

# Backend Stack

- **Go**
- **Chi**
- **`net/http`**
- **HTTP/1.1 first-class support**
- **HTTP/2+ optimization when available**
- **`go-chi/cors`**
- **`unrolled/secure`**
- **Protobuf**
- **Connect-RPC**
- **Native Go SSE**
- **`http.Flusher`**
- **Melody**
- **Go Channels**
- **Go Goroutines**
- **Live In-Process PubSub Event Hub**
- **Scoped / Multiplexed Subscriptions**
- **Per-Subscriber Buffered Channels**
- **Context-Driven Stream Cleanup**
- **SSE Heartbeats**
- **Revision-Based Synchronization**
- **Event Replay / Resume**
- **Snapshot Recovery**
- **Transactional Outbox**
- **Live Dispatcher**
- **Sharded Hub Evolution Path**
- **Ent**
- **PostgreSQL**
- **SQLite**
- **Goth**
- **Gothic**
- **Gorilla Sessions**
- **Wails**

---

# Complete Web Architecture

```text
                              FRONTEND

                         Vite + TypeScript
                                │
                              React
                                │
                        TanStack Router
                                │
                 ┌──────────────┴──────────────┐
                 │                             │
          Local React State             TanStack Query
                                                ▲
                                                │
                                            Live Client
                         ┌──────────────────────┼──────────────────────┐
                         │                      │                      │
                    Typed Queries          Live Stream          Live Socket
                    & Commands                 SSE                WebSocket
                         │                      │                      │
                    Connect-RPC                │                    Melody
                         │                      │                      │
                         └──────────────────────┼──────────────────────┘
                                                │
                                   Protobuf-Defined Contracts
                                                │
                                                ▼

                               BACKEND

                                  Chi
                                   │
              ┌────────────────────┼────────────────────┐
              │                    │                    │
        Auth / Sessions       Connect-RPC          Live Realtime
              │                    │                    │
       Goth + Gothic               │             SSE + Melody
     Gorilla Sessions              │                    │
              │                    ▼                    │
              └──────────► Application Services ◄───────┘
                                   │
                                   ▼
                                  Ent
                              ↙          ↘
                        PostgreSQL      SQLite
                              │
                    Durable State Change
                              │
                              ▼
                    Transactional Outbox
                              │
                              ▼
                       Live Dispatcher
                              │
                              ▼
                           Live Hub
                    ┌─────────┼─────────┐
                    │         │         │
                  Shards    Replay    Scopes
                    │                   │
                    ├──────────┬────────┤
                    │          │        │
                   SSE      Melody   Other
                    │          │     Subscribers
             Subscriber   Room / Subscriber
               Buffer         Buffer
                    │          │
                    └────┬─────┘
                         │
                         ▼
                       Clients
```

For a standard non-Live page, the path can remain as simple as:

```text
React → TanStack Query → Connect-RPC → Application Service → Ent
```

For a synchronized page, Live adds:

```text
Ent Change → Outbox → Live Hub → SSE → Live Client → TanStack Query
```

For a collaborative feature, Live additionally adds:

```text
Client ↔ Melody WebSocket ↔ Live Room / Hub ↔ Other Clients
```

The application therefore gains realtime behavior **incrementally**, rather than having to be designed as a special kind of application from the beginning.

---

# Complete Desktop Architecture

```text
┌───────────────────────────────────────────────┐
│                    Wails                      │
│                                               │
│              Vite + React                     │
│                    │                          │
│           TanStack Router                     │
│                    │                          │
│           TanStack Query                      │
│                    │                          │
│               Live Client                     │
│              ↙          ↘                     │
│       Wails IPC       Live Events             │
│              ↘          ↙                     │
│          Go Application Services              │
│                    │                          │
│                    ▼                          │
│                   Ent                         │
│                    │                          │
│                    ▼                          │
│                 SQLite                        │
│                                               │
└───────────────────────────────────────────────┘
```

---

# Core Architectural Rules

**1. Live is a general full-stack application framework with realtime synchronization built in, not a framework limited to realtime-first products.**

**2. Realtime features are used where they improve the application; they are not forced onto every route or resource.**

**3. The backend is the authoritative source of persistent application state.**

**4. React local state is used only for local UI concerns.**

**5. TanStack Query holds server state whether it was loaded through Connect-RPC, synchronized through Live events, or restored from a snapshot.**

**6. Explicit reads and commands travel through Connect-RPC on the web or Wails IPC on desktop.**

**7. Authoritative state changes can travel downward through SSE or Melody WebSockets when interested clients should be updated automatically.**

**8. SSE is the default server-to-client synchronization transport.**

**9. Melody WebSockets are used for continuous bidirectional interaction rather than replacing normal typed requests.**

**10. HTTP/1.1 is fully supported; HTTP/2 and newer protocols are performance improvements, not requirements.**

**11. Live normally multiplexes many logical subscriptions over one physical SSE stream per frontend runtime.**

**12. Protobuf defines the shared Go/TypeScript application protocol while each transport uses an appropriate wire encoding.**

**13. Application Services contain business logic; transports remain thin.**

**14. Ent owns persistence access for PostgreSQL and SQLite.**

**15. Goth provides OAuth providers, Gothic manages the OAuth flow, Gorilla Sessions provides session infrastructure, and the application controls the persistent authenticated login session.**

**16. The Live Hub uses true PubSub fan-out with one bounded delivery channel or queue per subscriber.**

**17. A shared Go channel is never treated as an automatic broadcast channel.**

**18. Slow clients must never block application services, database transactions, or unrelated clients.**

**19. Durable Live events include event IDs and revision/version metadata so stale, duplicated, or missing state can be detected.**

**20. Clients reconnect automatically and resume from the last known event when replay is available.**

**21. Clients that cannot replay missing events resynchronize from authoritative snapshots instead of accumulating unlimited backlogs.**

**22. Delta updates should be preferred when they are materially smaller and simpler than full snapshots.**

**23. Optimistic UI is reconciled against authoritative server events rather than treated as final state.**

**24. Every SSE stream is tied to `r.Context()` and immediately cleans itself up when the connection ends.**

**25. Melody connections unregister Live Hub subscriptions and room state when their socket closes.**

**26. SSE connections use heartbeats to maintain and verify long-lived streams.**

**27. Individual React leaf components do not create duplicate realtime streams; Live Client owns connection lifecycles.**

**28. Database and business-logic goroutines never wait directly on a user's network connection.**

**29. Durable state changes and their Live event records are committed through a transactional outbox where delivery correctness matters.**

**30. Ephemeral collaboration state such as cursors and typing indicators does not need to pass through the database.**

**31. The initial Event Hub remains an in-process Go implementation while preserving a path to sharding and distributed brokers when scale requires them.**

**32. Live uses proven libraries such as Chi, Connect-RPC, Melody, Ent, Goth/Gothic, Gorilla Sessions, TanStack, Vite, React, Protobuf, and Wails rather than rebuilding mature infrastructure unnecessarily.**

**33. Live owns the synchronization semantics and developer experience that connect those proven components into one coherent framework.**

---

# How Live Improves All Apps and Websites

Live's realtime system is a major differentiator, but the framework is designed to improve applications **before they become live** as well.

Standard applications benefit from:

- **End-to-end typed contracts** through Protobuf and Connect-RPC.
- **Fast concurrent backend execution** through Go.
- **Clear service boundaries** that keep business logic independent of HTTP, SSE, WebSockets, or desktop IPC.
- **Type-safe persistence** through Ent with PostgreSQL or SQLite.
- **A single server-state model** through TanStack Query.
- **Optimistic interactions** for faster-feeling forms, CRUD workflows, toggles, and drag-and-drop interfaces.
- **Smaller updates and fewer unnecessary refetches** when Live synchronization is enabled.
- **Reliable recovery** through revision tracking, replay, and snapshots.
- **Shared web and desktop application services** through Wails.
- **An incremental path to synchronization and collaboration without an architectural rewrite.**

A standard feature can begin with:

```text
React
  ↓
TanStack Query
  ↓
Connect-RPC
  ↓
Go Application Service
  ↓
Ent
  ↓
Database
```

If that feature later needs automatic freshness:

```text
Existing Query Cache
        ▲
        │
       SSE
        │
     Live Hub
```

If it later needs high-frequency collaboration:

```text
Existing Application
        +
Melody-backed Live Room
```

The underlying React components, TanStack Query cache, application services, Ent data model, authentication, and authorization remain part of the same architecture.

This is Live's central advantage:

**Developers do not have to choose between a standard application architecture and a realtime application architecture. Live lets the same application move incrementally from request-driven to synchronized to collaborative.**

---

# Scalability Design Goal

The backend should be deliberately designed for **very high concurrent request and connection counts**, not just a high number of WebSocket or SSE connections.

Its scalability comes from:

- Go goroutines
- Go's runtime scheduler
- efficient normal HTTP request handling
- HTTP/1.1-compatible multiplexed SSE usage
- HTTP/2 improvements when available
- Melody WebSockets
- scoped subscriptions
- true PubSub fan-out
- bounded per-subscriber channels
- sharded Hub evolution
- independent connection writer goroutines
- context-driven cleanup
- revision-based synchronization
- replay and snapshot recovery
- lightweight heartbeat traffic
- transactional outbox dispatch
- isolation between database work and network delivery
- delta updates that reduce payload volume

The system should be designed so that **100,000+ simultaneous realtime connections can be a realistic deployment target**, while treating that number as something that must be verified through production-style load testing rather than assumed automatically.

At very high concurrency, deployment tuning must also consider:

- OS file descriptor limits
- TCP/socket limits
- kernel networking settings
- reverse proxy limits
- load balancer limits
- TLS CPU cost
- TLS memory usage
- HTTP protocol mix
- heartbeat interval
- event frequency
- replay-window size
- payload size
- subscriber buffer size
- memory per connection
- network bandwidth
- database throughput
- outbox throughput
- number of active subscriptions
- event fan-out volume
- Hub shard count
- horizontal server scaling

The objective is not merely to create many goroutines.

The objective is to ensure that ordinary requests remain fast, realtime connections remain cheap, every connection is correctly cleaned up, slow clients are isolated, and realtime features cannot unnecessarily degrade the rest of the application.

The resulting architecture is therefore a **type-safe, high-performance Go and React full-stack application platform with realtime synchronization built directly into the architecture rather than bolted on afterward**.

---

# Live Positioning

# **Live**
### **by Covalent Designs**

**The full-stack framework for building better apps and websites—with realtime built in.**

Live is a general-purpose Go and React application framework with an incremental realtime architecture.

Developers can start with straightforward typed queries and commands, keep selected resources synchronized automatically with SSE, and add Melody-backed presence, rooms, or high-frequency collaboration only where those capabilities are useful.

The application does not have to split into separate "standard" and "realtime" architectures as it grows. The same TanStack Query cache, Connect-RPC services, Go application services, Ent data layer, authentication model, and shared Protobuf contracts remain in place.

That is the core distinction:

> **Other frameworks let you add realtime. Live lets standard and realtime features grow from the same architecture.**

And the product promise is simple:

# **Build standard apps better. Build live apps best.**

