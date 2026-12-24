# Live [backend]
## by Covalent Designs

**Live Backend is the high-performance Go application engine behind Live—combining standard typed application services, durable persistence, secure authentication, and realtime synchronization in one architecture.**

The backend is not merely a WebSocket or SSE server.

It is a general-purpose application platform capable of serving standard websites, SaaS products, APIs, business software, background work, desktop applications, and deeply collaborative realtime systems through the same application-service layer.

> **Build standard apps better. Build live apps best.**


## Table Of Contents

- [1. Backend Mission](#1-backend-mission)
- [2. Backend Technology Stack](#2-backend-technology-stack)
- [3. Canonical Backend Layout](#3-canonical-backend-layout)
- [4. Go Runtime](#4-go-runtime)
- [5. Chi and HTTP Compatibility](#5-chi-and-http-compatibility)
- [6. HTTP Security](#6-http-security)
- [7. Shared Protobuf Protocol](#7-shared-protobuf-protocol)
- [8. Connect-RPC](#8-connect-rpc)
- [9. Application Services](#9-application-services)
- [10. Ent Data Layer](#10-ent-data-layer)
- [11. Authentication Model](#11-authentication-model)
- [12. Gothic OAuth Session vs Live Application Session](#12-gothic-oauth-session-vs-live-application-session)
- [13. Application Session Security](#13-application-session-security)
- [14. Identity Resolver](#14-identity-resolver)
- [15. Stream Identity](#15-stream-identity)
- [16. Subscription Control Plane](#16-subscription-control-plane)
- [17. Live Event Hub](#17-live-event-hub)
- [18. Hub Publication Model](#18-hub-publication-model)
- [19. Durable Hub Publish](#19-durable-hub-publish)
- [20. Per-Subscriber Bounded Queues](#20-per-subscriber-bounded-queues)
- [21. Slow Subscriber Policy](#21-slow-subscriber-policy)
- [22. Backend Concurrency Rule](#22-backend-concurrency-rule)
- [23. Transactional Outbox](#23-transactional-outbox)
- [24. Delivery Semantics](#24-delivery-semantics)
- [25. Durable vs Ephemeral Backend State](#25-durable-vs-ephemeral-backend-state)
- [26. Native SSE Layer](#26-native-sse-layer)
- [27. SSE Lifecycle](#27-sse-lifecycle)
- [28. Heartbeats](#28-heartbeats)
- [29. Event ID vs Stream ID](#29-event-id-vs-stream-id)
- [30. Replay](#30-replay)
- [31. Snapshot Recovery](#31-snapshot-recovery)
- [32. Revision-Based Synchronization](#32-revision-based-synchronization)
- [33. Melody WebSocket Layer](#33-melody-websocket-layer)
- [34. Presence and Rooms](#34-presence-and-rooms)
- [35. Optimistic Command Support](#35-optimistic-command-support)
- [36. Sharded Hub Evolution](#36-sharded-hub-evolution)
- [37. Horizontal Scaling](#37-horizontal-scaling)
- [38. Wails Desktop Backend](#38-wails-desktop-backend)
- [39. Proven Components Philosophy](#39-proven-components-philosophy)
- [40. Backend Security Rules](#40-backend-security-rules)
- [41. Backend Architectural Rules](#41-backend-architectural-rules)
- [42. Backend Build Order](#42-backend-build-order)
- [43. Complete Backend Architecture](#43-complete-backend-architecture)
- [44. Commercial Positioning](#44-commercial-positioning)

---

# 1. Backend Mission

Live Backend provides one server architecture for:

```text
Standard Application
    Connect-RPC + Application Services + Ent

Synchronized Application
    + Outbox + Live Hub + SSE

Collaborative Application
    + Melody + Live Rooms / Presence

Desktop Application
    Wails IPC + Application Services + Ent + SQLite
```

The service/data/security foundation stays the same as the product becomes more live.

---

# 2. Backend Technology Stack

Live uses proven Go components for proven jobs:

```text
Runtime                  → Go
HTTP / Routing           → net/http + Chi
CORS                      → go-chi/cors
HTTP Security             → unrolled/secure
Typed RPC                 → Connect-RPC
Shared Contracts          → Protobuf
SSE                       → net/http + http.Flusher / ResponseController
WebSockets                → Melody
OAuth Providers           → Goth
OAuth Flow                → Gothic
Session Infrastructure    → Gorilla Sessions
ORM / Data Graph          → Ent
Cloud Database            → PostgreSQL
Desktop / Local Database  → SQLite
Desktop Runtime           → Wails
Realtime Coordination     → Live Hub / Dispatcher / Outbox
```

Live owns the integration and higher-level semantics.

---

# 3. Canonical Backend Layout

```text
backend/
├── app/                         # Application Services / business logic
├── auth/
│   ├── session.go              # Live application session
│   ├── middleware.go           # Request identity/context
│   ├── oauth.go                # Goth/Gothic flow
│   └── authorization.go        # permission / scope checks
│
├── ent/                         # Ent schema + generated ORM
│
├── hub/
│   ├── hub.go                  # PubSub fan-out
│   ├── subscriber.go
│   ├── replay.go
│   └── shard.go                # future scale path
│
├── outbox/
│   ├── outbox.go
│   └── dispatcher.go
│
├── realtime/
│   ├── sse/
│   │   └── stream.go
│   └── socket/
│       └── melody.go
│
└── server/
    ├── router.go
    ├── control.go
    ├── rpc.go
    └── middleware.go
```

Cloud executable:

```text
cmd/server/main.go
```

Desktop executable:

```text
main.go
```

---

# 4. Go Runtime

Go drives the backend.

Goroutines may handle:

- HTTP requests
- Connect-RPC calls
- SSE streams
- Melody sessions
- background jobs
- outbox dispatch
- event fan-out
- connection writers
- cleanup tasks

The goal is not "use as many goroutines as possible."

The goal is:

> **Keep request processing, business logic, persistence, event distribution, and network delivery isolated so one slow subsystem cannot unnecessarily stall the others.**

---

# 5. Chi and HTTP Compatibility

Chi is Live's routing foundation on top of `net/http`.

Chi routes may mount:

- Connect-RPC
- OAuth login
- OAuth callbacks
- SSE
- Melody WebSocket upgrades
- application session middleware
- health endpoints
- uploads/downloads
- ordinary HTTP endpoints

Live fully supports HTTP/1.1.

HTTP/2 and newer protocols are transport optimizations, not framework requirements.

No separate application architecture should exist for different HTTP versions.

---

# 6. HTTP Security

`go-chi/cors` manages CORS where cross-origin deployment actually requires it.

`unrolled/secure` can centralize HTTP security policy.

Production settings should explicitly consider:

- HTTPS
- HSTS
- Content Security Policy
- frame protection
- MIME sniffing
- Referrer Policy
- Permissions Policy
- secure cookies
- reverse proxy behavior

Security middleware does not replace:

- authentication
- authorization
- CSRF controls
- validation
- subscription authorization
- room authorization
- application permission checks

---

# 7. Shared Protobuf Protocol

Protobuf is the source of truth for shared contracts.

Backend generated code lives under:

```text
gen/go/
```

Protocol files live under:

```text
proto/live/v1/
```

Recommended core files:

```text
services.proto
events.proto
control.proto
```

The same contracts can describe:

- typed reads
- commands
- command responses
- Live events
- snapshots
- presence
- room messages
- synchronization metadata

Live framework event semantics should remain generic.

Examples:

```text
PATCH
SNAPSHOT
INVALIDATION
NOTIFICATION
PRESENCE
ROOM
```

Application-specific concepts remain application-defined.

---

# 8. Connect-RPC

Connect-RPC handles explicit typed web communication.

Use it for:

### Reads

- initial page data
- bootstrap
- search
- pagination
- details
- snapshot recovery
- data that does not need a persistent subscription

### Commands

- create
- update
- delete
- submit
- start job
- stop job
- change permissions
- change settings

Handler rule:

```text
Receive
    ↓
Authenticate
    ↓
Authorize
    ↓
Validate
    ↓
Application Service
```

Business logic does not belong inside the Connect handler.

---

# 9. Application Services

Application Services are the core of Live Backend.

They own:

- business rules
- domain logic
- validation
- authorization decisions
- transactions
- persistence orchestration
- query behavior
- command execution
- durable event creation
- background-work coordination

All transports converge here:

```text
Connect-RPC ─┐
Chi Route ───┤
Melody ──────┤
Wails IPC ───┤
Jobs ────────┤
             ▼
     Application Services
             │
             ▼
            Ent
```

A service does not publish a Live event merely because it ran.

It publishes/records an event when another client, cache, service, or job needs to learn about a successful authoritative change.

---

# 10. Ent Data Layer

Ent provides:

- generated type-safe access
- schemas
- queries
- mutations
- database abstraction

Deployment:

```text
Cloud
    ↓
PostgreSQL
```

Desktop/local:

```text
Wails
    ↓
SQLite
```

Application Services depend on Ent rather than scattering raw database access through transport handlers.

---

# 11. Authentication Model

Live uses:

```text
Goth
    = OAuth provider implementations

Gothic
    = OAuth flow management

Gorilla Sessions
    = session infrastructure

Live Application Session
    = long-lived authenticated login state
```

This distinction is mandatory.

---

# 12. Gothic OAuth Session vs Live Application Session

Live **does use Gothic's OAuth session**.

The correct lifecycle is:

```text
User
    ↓
Gothic BeginAuth
    ↓
Gothic OAuth Session
(Gorilla Sessions)
    ↓
OAuth Provider
    ↓
Callback
    ↓
Gothic CompleteUserAuth
    ↓
Verified goth.User
    ↓
Application User Lookup / Create
    ↓
Live Application Session
(Gorilla Sessions)
    ↓
Authenticated Live User
```

There are two session purposes.

### Gothic OAuth Session

Purpose:

- OAuth state
- provider redirect continuity
- temporary provider session data
- callback validation

Owned by Gothic.

It is temporary.

### Live Application Session

Purpose:

- authenticated application identity
- normal page/API requests
- Connect-RPC
- SSE stream ownership
- WebSocket authorization
- application logout
- revocation / expiration

Owned by Live.

It is long-lived relative to the OAuth handshake.

Both may use Gorilla Sessions infrastructure, but they should use distinct session names/lifecycles.

The framework should not fight Gothic by trying to turn its temporary OAuth session directly into the permanent app session.

---

# 13. Application Session Security

Live application sessions should support:

- strong signing keys
- encryption where appropriate
- `HttpOnly`
- `Secure` in production
- appropriate `SameSite`
- explicit lifetime
- rotation
- logout
- revocation
- CSRF controls where appropriate

For a simple single-instance application, a secure cookie-backed Gorilla session store may be enough.

For deployments needing:

- centralized revocation
- device/session management
- server-controlled expiry
- multi-instance synchronization

the same session abstraction can later use a persistent server-side store.

---

# 14. Identity Resolver

All authenticated backend surfaces should share one application identity abstraction.

Conceptually:

```go
type IdentityResolver interface {
    UserID(context.Context) (string, error)
}
```

The session middleware resolves the Live application session and places identity into request context.

Then:

```text
Live Application Session
        ↓
Session Middleware
        ↓
context.Context
    ┌──────┼─────────┐
    ▼      ▼         ▼
Connect   SSE      Melody
```

Gothic is involved in login.

It is not consulted for every normal authenticated request.

---

# 15. Stream Identity

A Live SSE stream is server-owned.

Canonical flow:

```text
Live Client
    ↓
Connect-RPC OpenStream()
    ↓
Authenticate Live Application Session
    ↓
server generates stream_id
    ↓
Hub registration bound to user/session
    ↓
stream_id returned
    ↓
EventSource attaches using stream_id
    ↓
server verifies owner again
```

`stream_id` is an identifier.

It is not authorization by itself.

---

# 16. Subscription Control Plane

Logical subscriptions are controlled through typed Connect-RPC.

On the frontend, TanStack Router owns route structure, route parameters, search
parameters, navigation, and route-level loading boundaries. Route lifecycle can
change the frontend's desired Live scopes, but the backend remains responsible
for authenticating the stream owner and authorizing every requested scope before
the Hub registration changes.

Example:

```text
OpenStream
UpdateSubscriptions
```

Flow:

```text
EventSource
    = receives events

Connect-RPC
    = changes stream scopes
```

Example:

```text
stream abc
    ├── user:42
    ├── workspace:17
    └── project:991
```

Every requested scope is authorized server-side before Hub registration changes.

No "accept all scopes" production default should exist.

This keeps TanStack Router, Connect-RPC, and the Live Hub aligned:

```text
TanStack Router route opens
    ↓
Live Client requests desired scopes
    ↓
Connect-RPC UpdateSubscriptions
    ↓
Backend authorizes scopes
    ↓
Live Hub updates registrations
```

---

# 17. Live Event Hub

The Live Hub is the in-process realtime fan-out core.

It owns:

- subscriber registration
- subscriber cleanup
- scopes
- publication routing
- bounded subscriber queues
- replay integration
- backpressure policy
- future sharding

A shared Go channel is **not** treated as a broadcast channel.

Correct model:

```text
Publication
    ↓
Live Hub
    ↓
Fan-Out
    ├── Subscriber A queue
    ├── Subscriber B queue
    └── Subscriber C queue
```

Each subscriber gets its own bounded delivery queue.

---

# 18. Hub Publication Model

Routing information should remain internal to Live.

Conceptually:

```go
type Publication struct {
    Event  *LiveEvent
    Scopes []string
}
```

This allows one event to target:

- exact resource
- workspace
- user
- room
- notification channel

without forcing routing semantics into application payloads.

---

# 19. Durable Hub Publish

Durable authoritative events must never silently disappear because the Hub ingress buffer is full.

Durable flow:

```text
Outbox Dispatcher
    ↓
Publish(ctx, event)
    ↓
wait until:
    accepted
    cancelled
    hub closed
```

A separate non-blocking path may exist for intentionally replaceable ephemeral messages.

Do not use it for durable outbox events.

---

# 20. Per-Subscriber Bounded Queues

Each physical subscriber uses a bounded queue.

```text
Live Hub
    ↓
Bounded Queue
    ↓
Connection Writer
    ↓
Network
```

This prevents one slow client from directly blocking:

- database transactions
- Application Services
- Hub ingress
- unrelated users

---

# 21. Slow Subscriber Policy

Do not blindly discard an arbitrary durable event from a full client queue.

Safe default:

```text
Client cannot keep up
    ↓
mark / count slow consumer
    ↓
disconnect subscriber
    ↓
client reconnects
    ↓
replay if possible
    ↓
otherwise snapshot
```

Later, event classes may support explicit coalescing when replacement is provably safe.

---

# 22. Backend Concurrency Rule

One of Live's strongest invariants:

> **Business logic and database goroutines must never wait directly on the speed of an individual user's network connection.**

Pipeline:

```text
Request / Command
    ↓
Application Service
    ↓
Database Transaction
    ↓
Commit
    ↓
Outbox
    ↓
Dispatcher
    ↓
Live Hub
    ↓
Subscriber Queue
    ↓
Connection Writer
    ↓
Network
```

---

# 23. Transactional Outbox

For durable state changes, Live uses a transactional outbox.

Without it:

```text
Database Commit
    ↓
Process Failure
    ↓
Live Event never published
```

With it:

```text
BEGIN

Update business state
+
Insert Live event into outbox

COMMIT
```

Then:

```text
Outbox
    ↓
Dispatcher
    ↓
Live Hub
```

This atomically commits the state change and the event record.

---

# 24. Delivery Semantics

Transactional outbox + retry naturally produces **at-least-once** delivery semantics.

Live should not claim exactly-once delivery.

Therefore:

- events have stable IDs
- consumers deduplicate
- state application is idempotent
- replayed events are safe
- dispatcher retries are safe

Correctness comes from explicit idempotency, not wishful transport guarantees.

---

# 25. Durable vs Ephemeral Backend State

### Durable

Examples:

- record updated
- task completed
- comment added
- document saved
- permission changed

Path:

```text
Command
    ↓
Application Service
    ↓
Ent / DB
    ↓
Transactional Outbox
    ↓
Live Event
```

### Ephemeral

Examples:

- cursor movement
- typing
- pointer position
- drag position
- presence heartbeat

Path:

```text
Client
    ↓
Melody WebSocket
    ↓
Live Room / Hub
    ↓
Other Clients
```

Do not force high-frequency ephemeral data through Ent/outbox unless the product actually requires persistence.

---

# 26. Native SSE Layer

SSE is Live's default server-to-client synchronization transport.

Use:

- Chi / net/http
- ResponseController or Flusher
- ProtoJSON
- request context
- heartbeat comments
- SSE event IDs
- Last-Event-ID
- replay / recovery

Do not manually force HTTP/1.1 headers such as:

```text
Transfer-Encoding: chunked
Connection: keep-alive
```

Let `net/http` manage negotiated transport framing.

---

# 27. SSE Lifecycle

Physical stream attach:

```text
EventSource /live/stream?stream_id=abc
    ↓
Live Application Session
    ↓
Identity Resolver
    ↓
Hub OwnedSubscriber(abc, user)
    ↓
stream accepted
```

Connection lifetime:

```text
Browser disconnects
    ↓
r.Context().Done()
    ↓
connection writer exits
    ↓
Hub subscription removed
    ↓
resources reclaimed
```

Long-lived connections must never leak goroutines or subscriber registrations.

---

# 28. Heartbeats

SSE heartbeat:

```text
: heartbeat
```

Purpose:

- keep intermediaries active
- surface broken paths
- prevent idle timeouts
- expose connection health

Heartbeats do not modify application state.

---

# 29. Event ID vs Stream ID

These must remain separate.

```text
stream_id
    = physical client stream identity

event_id
    = replay / ordering cursor
```

SSE `id:` contains the event ID.

Never put the stream ID in the SSE event cursor.

---

# 30. Replay

The Hub/recovery layer should maintain a bounded replay window.

Example:

```text
10421
10422
10423
10424
```

Client reconnects after `10422`:

```text
Last-Event-ID: 10422
    ↓
replay 10423
replay 10424
    ↓
resume tail
```

Replay is a short recovery system.

It is not an unlimited event archive.

---

# 31. Snapshot Recovery

If replay cannot bridge the gap:

```text
Replay unavailable
    ↓
Client marked stale
    ↓
Connect-RPC snapshot
    ↓
current revision restored
    ↓
Live stream resumes
```

The backend must always provide a path back to authoritative state.

---

# 32. Revision-Based Synchronization

State-bearing resources should expose revisions where practical.

Example:

```text
Project revision 41
    ↓
event revision 42
    ↓
event revision 43
```

If client reports 41 and receives 43:

```text
gap detected
    ↓
replay or snapshot
```

Revisions protect against imperfect networks and missed delivery.

---

# 33. Melody WebSocket Layer

Melody is Live's established WebSocket foundation.

Melody owns lower-level concerns such as:

- WebSocket connection lifecycle
- sessions
- concurrent writes
- broadcasts
- selective broadcasts
- ping/pong
- connected clients

Live wraps Melody with:

- rooms
- presence
- typed messages
- authorization
- scopes
- high-level publications

Application business logic should not become coupled to Melody APIs.

---

# 34. Presence and Rooms

Rooms may represent:

- workspace
- document
- project
- classroom
- multiplayer session
- shared canvas

Room responsibilities may include:

- authorization
- members
- presence
- socket fan-out
- subscriptions
- cleanup

Presence may expose:

- online
- offline
- idle
- typing
- active resource
- pointer/cursor metadata

These are first-class capabilities but optional for applications that do not need them.

---

# 35. Optimistic Command Support

Backend commands may accept:

```text
command_id
client_id
resource_id
expected_revision
```

After validation and commit, the authoritative event can include the originating `command_id`.

This allows the Live Client to:

- confirm optimistic state
- correct it
- roll it back
- resolve conflicts

The backend is always authoritative.

---

# 36. Sharded Hub Evolution

A single in-process Hub is the correct starting point.

The architecture should still allow future sharding by stable scope:

```text
hash(workspaceID)
hash(roomID)
hash(userID)
```

Conceptually:

```text
                 Live Hub
          ┌────────┼────────┐
          ▼        ▼        ▼
       Shard 1  Shard 2  Shard 3
          │        │        │
       topics   topics   topics
```

Do not introduce this complexity before load data justifies it.

---

# 37. Horizontal Scaling

Initial deployment:

```text
One Go Server
    ↓
Local Live Hub
    ↓
Clients
```

Later:

```text
Server A ─┐
Server B ─┼── Cross-Instance Broker
Server C ─┘
               ↓
         Local Live Hub
               ↓
            Clients
```

Application Services should publish through an abstraction.

Example:

```go
type EventPublisher interface {
    Publish(ctx context.Context, event Event) error
}
```

This allows distributed infrastructure later without rewriting business logic.

---

# 38. Wails Desktop Backend

Desktop:

```text
Wails
    ↓
Go Application Services
    ↓
Ent
    ↓
SQLite
```

Desktop commands may use Wails IPC directly.

Desktop backend events can bridge into Live Client through Wails events.

Web and desktop share:

- domain logic
- services
- Ent schemas
- authorization
- protocol models
- Live event concepts

---

# 39. Proven Components Philosophy

Live should not rebuild mature infrastructure simply to own more code.

Established components own:

```text
HTTP                Chi + net/http
RPC                 Connect-RPC
WebSocket           Melody
OAuth               Goth + Gothic
Sessions            Gorilla Sessions
ORM                 Ent
Database            PostgreSQL / SQLite
Desktop             Wails
Contracts           Protobuf
```

Live owns:

- Hub
- subscription multiplexing
- replay
- revisions
- snapshot recovery
- event envelope
- optimistic reconciliation semantics
- outbox integration
- transport coordination
- rooms
- presence
- connection health
- DevTools

Philosophy:

> **Proven foundations. Realtime by design.**

---

# 40. Backend Security Rules

**1. The Live application session is the normal authenticated application identity.**

**2. Gothic's session is used for the OAuth flow and is temporary.**

**3. Both may use Gorilla Sessions infrastructure, but their session names and lifecycles remain separate.**

**4. Every stream is bound to an authenticated owner.**

**5. Every subscription scope is authorized server-side.**

**6. Stream IDs are not secrets or permissions.**

**7. Connect handlers authenticate and authorize before calling services.**

**8. Melody rooms authorize membership before joining.**

**9. CSRF controls are applied where cookie-authenticated state-changing HTTP requests require them.**

**10. Production cookies are Secure and HttpOnly with deliberate SameSite policy.**

**11. OAuth/provider tokens are not exposed to the browser unless a product specifically requires it.**

**12. Network delivery never changes database authority.**

---

# 41. Backend Architectural Rules

**1. The backend is authoritative for persistent state.**

**2. Application Services contain business logic.**

**3. Transport handlers remain thin.**

**4. Ent owns normal persistence access.**

**5. Connect-RPC handles explicit typed reads and commands.**

**6. SSE is the default server-to-client synchronization transport.**

**7. Melody handles continuous bidirectional realtime interaction.**

**8. HTTP/1.1 is fully supported.**

**9. One physical SSE stream may own many logical scopes.**

**10. Logical scopes are server-authorized.**

**11. TanStack Router may drive desired frontend scopes, but Connect-RPC and the backend own subscription authorization.**

**12. The Hub uses true fan-out.**

**13. Each subscriber uses a bounded queue.**

**14. Slow clients never directly block database/application work.**

**15. Durable events are not silently dropped.**

**16. Transactional outbox records durable events atomically with business state.**

**17. Durable delivery is at-least-once and idempotent.**

**18. Event IDs, revisions, replay, and snapshots protect synchronization correctness.**

**19. Long-lived SSE and WebSocket resources are explicitly cleaned up.**

**20. Ephemeral collaboration traffic does not automatically go through the database.**

**21. The initial Hub stays in-process until real scaling requires more.**

**22. Gothic controls OAuth flow; Live controls the long-lived app login session.**

**23. Proven libraries remain underneath Live's higher-level orchestration.**

---

# 42. Backend Build Order

```text
1. Go + module structure
2. Chi server
3. Protobuf / Buf generation
4. Connect-RPC
5. Ent
6. Goth + Gothic OAuth
7. Gorilla Sessions
8. Live Application Session
9. Identity middleware / resolver
10. Application Service boundaries
11. Stream registration control
12. Live Hub
13. Transactional Outbox
14. Live Dispatcher
15. Native SSE
16. Subscription authorization
17. Replay
18. Snapshot recovery
19. Optimistic command metadata
20. Melody integration
21. Rooms / Presence
22. Sharded Hub path
23. Cross-instance publisher
24. Observability / DevTools hooks
25. Load testing
```

---

# 43. Complete Backend Architecture

```text
                               LIVE BACKEND

                                   Chi
                                    │
                ┌───────────────────┼────────────────────┐
                │                   │                    │
          Auth / Sessions       Connect-RPC          Realtime
                │                   │                    │
        Goth + Gothic               │             SSE + Melody
       Gorilla Sessions             │                    │
                │                   ▼                    │
                └──────────► Application Services ◄──────┘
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
                  Scopes    Replay    Shards
                    │
              ┌─────┴─────┐
              │           │
             SSE       Melody
              │           │
       Subscriber     Room / Queue
          Queue
              │           │
              └─────┬─────┘
                    ▼
                  Clients
```

---

# 44. Commercial Positioning

Live Backend allows a team to begin with a straightforward, typed Go application:

```text
Connect-RPC
    ↓
Application Services
    ↓
Ent
    ↓
Database
```

Then add automatic synchronization:

```text
Outbox
    ↓
Live Hub
    ↓
SSE
```

Then add collaboration:

```text
Melody
    ↓
Live Rooms / Presence
```

without creating a second backend platform.

That is Live's architectural advantage:

> **Standard application traffic, durable realtime synchronization, and high-frequency collaboration all grow from the same service and security foundation.**

# **Live**
### **by Covalent Designs**

**The full-stack framework for building better apps and websites—with realtime built in.**

# **Build standard apps better. Build live apps best.**

