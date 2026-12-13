# Live
## Commercial Implementation Blueprint
### by Covalent Designs

**Live is a high-performance full-stack platform for building standard applications better—and live applications best.**

This implementation blueprint defines the first production foundation of the Live runtime: the **Live Hub**, multiplexed **SSE streaming**, typed **Connect-RPC control**, the **Live Client**, and the **Vite-powered React development layer**.

Live is designed to give developers one architecture that can grow with the product:

```text
Standard App
    ↓
Typed Queries + Commands

Synchronized App
    ↓
Add Live SSE

Collaborative App
    ↓
Add Melody WebSockets

Desktop App
    ↓
Use Wails + Live Desktop Events
```

The application does not need to be rebuilt as its realtime needs grow.

The same:

- React components
- TanStack Query cache
- Connect-RPC services
- Go Application Services
- Ent data layer
- authorization model
- Protobuf contracts

remain in place.

What changes is simply how much of Live's realtime capability the product chooses to use.

## Table Of Contents

- [What this foundation delivers](#what-this-foundation-delivers)
- [Step 1: Build the Live Hub Fan-Out Core](#step-1-build-the-live-hub-fan-out-core)
  - [Why the Live Hub matters](#why-the-live-hub-matters)
- [Step 2: Establish Secure Stream Identity](#step-2-establish-secure-stream-identity)
- [Step 3: Build the Subscription Control Plane](#step-3-build-the-subscription-control-plane)
  - [Security requirement](#security-requirement)
- [Step 4: Build the Native Live SSE Endpoint](#step-4-build-the-native-live-sse-endpoint)
  - [What this gives Live](#what-this-gives-live)
- [Step 5: Separate Stream Identity from Replay Identity](#step-5-separate-stream-identity-from-replay-identity)
- [Step 6: Build the Typed Frontend Event Decoder](#step-6-build-the-typed-frontend-event-decoder)
- [Step 7: Build the Frontend Stream Lifecycle](#step-7-build-the-frontend-stream-lifecycle)
  - [Live Client lifecycle](#live-client-lifecycle)
- [Step 8: Build the Live Client Orchestrator](#step-8-build-the-live-client-orchestrator)
- [Step 9: Make Vite the Frontend Development Engine](#step-9-make-vite-the-frontend-development-engine)
- [Step 10: The Live Runtime Flow](#step-10-the-live-runtime-flow)
- [Recommended Delivery Roadmap](#recommended-delivery-roadmap)
- [Commercial Platform Positioning](#commercial-platform-positioning)

---

## What this foundation delivers

This first Live implementation is designed around several commercial-quality platform guarantees:

- **One efficient Live stream per frontend runtime** instead of one connection per component.
- **Server-owned, authenticated stream identity** so subscriptions cannot be hijacked by client-supplied identifiers.
- **Durable event protection** so authoritative changes are not silently discarded under load.
- **Bounded client delivery queues** so slow users cannot stall unrelated application traffic.
- **Replay and resynchronization readiness** so temporary connection loss does not require a full application restart.
- **Readable ProtoJSON over SSE** while retaining typed Protobuf contracts across the stack.
- **Vite-first frontend development** with React, TanStack Router, and TanStack Query.
- **A clean path to Melody-backed collaboration** without forcing WebSockets onto ordinary application features.
- **HTTP/1.1-friendly multiplexing** with automatic benefits from newer HTTP versions when available.
- **A shared architecture for web and desktop products.**

The engineering rules underneath these benefits are strict:

- **Connect-RPC creates the Live stream registration.**
- **EventSource attaches to that exact server-generated stream ID.**
- **The authenticated application session owns the stream.**
- **Subscription changes are authorized server-side.**
- **Durable events are never silently dropped by the Live Hub.**
- **Slow durable subscribers recover through replay or resynchronization rather than losing arbitrary authoritative events.**
- **SSE uses canonical ProtoJSON.**
- **Protobuf-ES v2 uses schema-based decoding.**
- **Vite remains the explicit frontend development and build engine.**

> **Build standard apps better. Build live apps best.**


---

# Step 1: Build the Live Hub Fan-Out Core

The **Live Hub** is the realtime distribution core of the platform. It turns application events into scoped, isolated client updates while protecting the rest of the system from slow consumers.

Create:

```text
backend/hub/hub.go
```

```go
package hub

import (
	"context"
	"errors"
	"sync"
	"sync/atomic"

	v1 "github.com/covalentdesigns/live/gen/go/live/v1"
)

var (
	ErrHubClosed      = errors.New("live hub closed")
	ErrStreamExists   = errors.New("live stream already exists")
	ErrStreamNotFound = errors.New("live stream not found")
	ErrWrongOwner     = errors.New("live stream belongs to another session")
)

// Publication keeps routing information internal to Live rather than trying
// to infer every delivery scope from the public LiveEvent envelope.
type Publication struct {
	Event  *v1.LiveEvent
	Scopes []string
}

// Subscriber represents one physical client delivery stream.
//
// Events is intentionally not closed during normal Unsubscribe(). Closing a
// delivery channel while a copied fan-out target is still being processed can
// create a send-on-closed-channel panic. Done owns lifecycle instead.
type Subscriber struct {
	ID      string
	OwnerID string
	Events  chan *v1.LiveEvent
	Done    chan struct{}

	closed    atomic.Bool
	slowCount atomic.Uint64

	// scopes is mutated only while the Hub registry lock is held.
	scopes map[string]struct{}
}

func (s *Subscriber) SlowCount() uint64 {
	return s.slowCount.Load()
}

func (s *Subscriber) isClosed() bool {
	return s.closed.Load()
}

func (s *Subscriber) close() {
	if s.closed.CompareAndSwap(false, true) {
		close(s.Done)
	}
}

// LiveHub coordinates scoped, thread-safe PubSub fan-out.
type LiveHub struct {
	mu sync.RWMutex

	subscribers map[string]*Subscriber
	scopes      map[string]map[string]*Subscriber

	ingress chan Publication

	ctx    context.Context
	cancel context.CancelFunc
	wg     sync.WaitGroup
}

func NewLiveHub() *LiveHub {
	ctx, cancel := context.WithCancel(context.Background())

	h := &LiveHub{
		subscribers: make(map[string]*Subscriber),
		scopes:      make(map[string]map[string]*Subscriber),
		ingress:     make(chan Publication, 1024),
		ctx:         ctx,
		cancel:      cancel,
	}

	h.wg.Add(1)
	go h.run()

	return h
}

// Subscribe creates the server-owned stream registration.
//
// id must be generated by trusted server code, not supplied by the browser.
func (h *LiveHub) Subscribe(id, ownerID string) (*Subscriber, error) {
	h.mu.Lock()
	defer h.mu.Unlock()

	if _, exists := h.subscribers[id]; exists {
		return nil, ErrStreamExists
	}

	sub := &Subscriber{
		ID:      id,
		OwnerID: ownerID,
		Events:  make(chan *v1.LiveEvent, 128),
		Done:    make(chan struct{}),
		scopes:  make(map[string]struct{}),
	}

	h.subscribers[id] = sub
	return sub, nil
}

// OwnedSubscriber returns a stream only if the authenticated owner matches.
func (h *LiveHub) OwnedSubscriber(id, ownerID string) (*Subscriber, error) {
	h.mu.RLock()
	defer h.mu.RUnlock()

	sub, ok := h.subscribers[id]
	if !ok {
		return nil, ErrStreamNotFound
	}
	if sub.OwnerID != ownerID {
		return nil, ErrWrongOwner
	}
	return sub, nil
}

// UpdateSubscriptions changes logical scopes on an existing physical stream.
// Authorization must already have happened before this method is called.
func (h *LiveHub) UpdateSubscriptions(
	subID string,
	ownerID string,
	subscribe []string,
	unsubscribe []string,
) ([]string, error) {
	h.mu.Lock()
	defer h.mu.Unlock()

	sub, ok := h.subscribers[subID]
	if !ok {
		return nil, ErrStreamNotFound
	}
	if sub.OwnerID != ownerID {
		return nil, ErrWrongOwner
	}

	for _, scope := range unsubscribe {
		delete(sub.scopes, scope)

		if clients, ok := h.scopes[scope]; ok {
			delete(clients, subID)
			if len(clients) == 0 {
				delete(h.scopes, scope)
			}
		}
	}

	for _, scope := range subscribe {
		if scope == "" {
			continue
		}

		sub.scopes[scope] = struct{}{}

		if h.scopes[scope] == nil {
			h.scopes[scope] = make(map[string]*Subscriber)
		}
		h.scopes[scope][subID] = sub
	}

	active := make([]string, 0, len(sub.scopes))
	for scope := range sub.scopes {
		active = append(active, scope)
	}

	return active, nil
}

// Publish is the durable publication path.
//
// It never silently discards an authoritative event. If the Hub is saturated,
// the caller waits until the Hub accepts the publication, the caller's context
// is cancelled, or the Hub is shutting down.
//
// The transactional-outbox dispatcher should use this path.
func (h *LiveHub) Publish(ctx context.Context, publication Publication) error {
	if publication.Event == nil {
		return errors.New("nil live event")
	}

	select {
	case <-h.ctx.Done():
		return ErrHubClosed
	case <-ctx.Done():
		return ctx.Err()
	case h.ingress <- publication:
		return nil
	}
}

// TryPublish is reserved for explicitly replaceable/ephemeral traffic where
// dropping is an intentional product policy.
//
// Durable outbox events must not use this method.
func (h *LiveHub) TryPublish(publication Publication) bool {
	if publication.Event == nil {
		return false
	}

	select {
	case <-h.ctx.Done():
		return false
	case h.ingress <- publication:
		return true
	default:
		return false
	}
}

func (h *LiveHub) run() {
	defer h.wg.Done()

	for {
		select {
		case <-h.ctx.Done():
			return

		case publication := <-h.ingress:
			h.fanOut(publication)
		}
	}
}

func (h *LiveHub) fanOut(publication Publication) {
	// Deduplicate subscribers that match more than one scope.
	h.mu.RLock()

	targetMap := make(map[string]*Subscriber)

	for _, scope := range publication.Scopes {
		for id, sub := range h.scopes[scope] {
			targetMap[id] = sub
		}
	}

	targets := make([]*Subscriber, 0, len(targetMap))
	for _, sub := range targetMap {
		targets = append(targets, sub)
	}

	h.mu.RUnlock()

	// Do not hold the registry lock while touching client delivery queues.
	//
	// The sends are intentionally bounded and non-blocking. We do NOT spawn one
	// goroutine per subscriber for every event.
	var stale []string

	for _, sub := range targets {
		if sub.isClosed() {
			continue
		}

		select {
		case sub.Events <- publication.Event:
			// Queued successfully.

		default:
			// Durable safety policy:
			// do not discard an arbitrary authoritative event and pretend that
			// this client is still synchronized.
			sub.slowCount.Add(1)
			stale = append(stale, sub.ID)
		}
	}

	// Disconnect slow consumers outside the fan-out iteration.
	// Their next connection can recover through replay or a fresh snapshot.
	for _, subID := range stale {
		h.Unsubscribe(subID)
	}
}

func (h *LiveHub) Unsubscribe(subID string) {
	h.mu.Lock()

	sub, ok := h.subscribers[subID]
	if !ok {
		h.mu.Unlock()
		return
	}

	delete(h.subscribers, subID)

	for scope := range sub.scopes {
		if clients, ok := h.scopes[scope]; ok {
			delete(clients, subID)

			if len(clients) == 0 {
				delete(h.scopes, scope)
			}
		}
	}

	h.mu.Unlock()

	// Lifecycle is signalled through Done.
	// Events is deliberately not closed.
	sub.close()
}

func (h *LiveHub) Close() {
	h.cancel()

	h.mu.RLock()
	ids := make([]string, 0, len(h.subscribers))
	for id := range h.subscribers {
		ids = append(ids, id)
	}
	h.mu.RUnlock()

	for _, id := range ids {
		h.Unsubscribe(id)
	}

	h.wg.Wait()
}
```

## Why the Live Hub matters

The Hub is where Live earns much of its realtime reliability. This design protects three things that matter commercially: **data correctness, predictable performance, and client isolation**.

Three failure modes must be avoided:

1. Its durable `Publish()` path silently dropped events when the ingress queue filled.
2. Its slow-client policy discarded the oldest event without knowing whether that event was safely replaceable.
3. Fan-out held the Hub registry read lock while delivering to every target, which can delay subscription changes at large fan-out sizes.

The corrected baseline instead uses:

```text
Transactional Outbox
      ↓
blocking/cancellable Publish()
      ↓
Live Hub
      ↓
bounded subscriber queue
      ↓
slow subscriber?
      ↓
disconnect
      ↓
replay / snapshot recovery
```

This preserves correctness first. Coalescing can be added later for event classes that are explicitly safe to replace.

---

# Step 2: Establish Secure Stream Identity

Live should make stream ownership invisible to application developers while keeping the security model strict underneath.

A physical stream must have one trusted identity across:

- Connect-RPC control
- EventSource
- Hub registration
- subscription updates
- reconnects
- replay

Do **not** let the SSE endpoint invent a second unrelated stream ID.

The canonical flow is:

```text
Live Client
    ↓
Connect-RPC OpenStream()
    ↓
server generates stream UUID
    ↓
Hub registration bound to authenticated application user/session
    ↓
stream_id returned
    ↓
EventSource /live/stream?stream_id=<uuid>
    ↓
SSE server verifies current session owns stream_id
```

No separate bearer token is required for the baseline design because the EventSource already carries the application's authenticated cookie.

The `stream_id` is an identifier, not an authentication secret.

The server must still verify ownership on every attach and subscription update.

---

# Step 3: Build the Subscription Control Plane

The control plane gives Live its **one-stream / many-subscriptions** model. Application routes can subscribe to new resources without opening additional SSE connections.

Create:

```text
backend/server/control.go
```

```go
package server

import (
	"context"
	"errors"

	"connectrpc.com/connect"
	"github.com/google/uuid"

	"github.com/covalentdesigns/live/backend/hub"
	v1 "github.com/covalentdesigns/live/gen/go/live/v1"
	livev1connect "github.com/covalentdesigns/live/gen/go/live/v1/livev1connect"
)

// IdentityResolver returns the authenticated application-user/session owner.
// The concrete implementation should read Live's long-lived application
// session from request context.
type IdentityResolver interface {
	UserID(context.Context) (string, error)
}

// ScopeAuthorizer decides whether a user may subscribe to a logical Live scope.
type ScopeAuthorizer interface {
	CanSubscribe(ctx context.Context, userID, scope string) (bool, error)
}

type ControlServer struct {
	Hub        *hub.LiveHub
	Identity   IdentityResolver
	Authorizer ScopeAuthorizer
}

func NewControlServer(
	h *hub.LiveHub,
	identity IdentityResolver,
	authorizer ScopeAuthorizer,
) *ControlServer {
	return &ControlServer{
		Hub:        h,
		Identity:   identity,
		Authorizer: authorizer,
	}
}

func (s *ControlServer) OpenStream(
	ctx context.Context,
	req *connect.Request[v1.OpenStreamRequest],
) (*connect.Response[v1.OpenStreamResponse], error) {
	userID, err := s.Identity.UserID(ctx)
	if err != nil {
		return nil, connect.NewError(connect.CodeUnauthenticated, err)
	}

	streamID := uuid.NewString()

	if _, err := s.Hub.Subscribe(streamID, userID); err != nil {
		return nil, connect.NewError(connect.CodeInternal, err)
	}

	// client_id remains useful as a frontend/runtime identity for optimistic
	// reconciliation, telemetry, or future cross-tab coordination, but it is
	// never trusted as the server stream ID.
	_ = req.Msg.ClientId

	return connect.NewResponse(&v1.OpenStreamResponse{
		StreamId: streamID,
	}), nil
}

func (s *ControlServer) UpdateSubscriptions(
	ctx context.Context,
	req *connect.Request[v1.UpdateSubscriptionsRequest],
) (*connect.Response[v1.UpdateSubscriptionsResponse], error) {
	userID, err := s.Identity.UserID(ctx)
	if err != nil {
		return nil, connect.NewError(connect.CodeUnauthenticated, err)
	}

	if req.Msg.StreamId == "" {
		return nil, connect.NewError(
			connect.CodeInvalidArgument,
			errors.New("missing stream_id"),
		)
	}

	if _, err := s.Hub.OwnedSubscriber(req.Msg.StreamId, userID); err != nil {
		switch {
		case errors.Is(err, hub.ErrStreamNotFound):
			return nil, connect.NewError(connect.CodeNotFound, err)
		case errors.Is(err, hub.ErrWrongOwner):
			return nil, connect.NewError(connect.CodePermissionDenied, err)
		default:
			return nil, connect.NewError(connect.CodeInternal, err)
		}
	}

	authorized := make([]string, 0, len(req.Msg.Subscribe))
	rejected := make([]string, 0)

	for _, scope := range req.Msg.Subscribe {
		ok, err := s.Authorizer.CanSubscribe(ctx, userID, scope)
		if err != nil {
			return nil, connect.NewError(connect.CodeInternal, err)
		}

		if ok {
			authorized = append(authorized, scope)
		} else {
			rejected = append(rejected, scope)
		}
	}

	active, err := s.Hub.UpdateSubscriptions(
		req.Msg.StreamId,
		userID,
		authorized,
		req.Msg.Unsubscribe,
	)
	if err != nil {
		return nil, connect.NewError(connect.CodeInternal, err)
	}

	return connect.NewResponse(&v1.UpdateSubscriptionsResponse{
		ActiveScopes:   active,
		RejectedScopes: rejected,
	}), nil
}

var _ livev1connect.LiveControlServiceHandler = (*ControlServer)(nil)
```

## Security requirement

Do not keep an "accept every scope" placeholder in canonical framework code.

Live should require an authorization implementation explicitly. That makes an accidentally unsecured production build much harder.

Also add:

- rate limiting for `OpenStream`
- expiration of stream registrations that are created but never attached
- cleanup of abandoned stream registrations
- CSRF protection for cookie-authenticated control calls where required

---

# Step 4: Build the Native Live SSE Endpoint

The SSE endpoint is Live's default **server-to-client synchronization transport**. It should be lightweight, standards-based, HTTP/1.1 compatible, and capable of recovering cleanly after interrupted connections.

Create:

```text
backend/realtime/sse/stream.go
```

```go
package sse

import (
	"errors"
	"fmt"
	"net/http"

	"google.golang.org/protobuf/encoding/protojson"

	"github.com/covalentdesigns/live/backend/hub"
)

// IdentityResolver should be the same application-session identity abstraction
// used by the Connect-RPC control server.
type IdentityResolver interface {
	UserID(ctx interface{ Done() <-chan struct{} }) (string, error)
}
```

For the real implementation, use the same concrete identity service used by the control plane. A simple, compile-clean version with `context.Context` is preferred:

```go
package sse

import (
	"context"
	"errors"
	"fmt"
	"net/http"

	"google.golang.org/protobuf/encoding/protojson"

	"github.com/covalentdesigns/live/backend/hub"
)

type IdentityResolver interface {
	UserID(context.Context) (string, error)
}

type StreamServer struct {
	Hub      *hub.LiveHub
	Identity IdentityResolver
}

func NewStreamServer(
	h *hub.LiveHub,
	identity IdentityResolver,
) *StreamServer {
	return &StreamServer{
		Hub:      h,
		Identity: identity,
	}
}

func (s *StreamServer) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	userID, err := s.Identity.UserID(r.Context())
	if err != nil {
		http.Error(w, "unauthenticated", http.StatusUnauthorized)
		return
	}

	streamID := r.URL.Query().Get("stream_id")
	if streamID == "" {
		http.Error(w, "missing stream_id", http.StatusBadRequest)
		return
	}

	subscriber, err := s.Hub.OwnedSubscriber(streamID, userID)
	if err != nil {
		switch {
		case errors.Is(err, hub.ErrStreamNotFound):
			http.Error(w, "unknown stream", http.StatusNotFound)
		case errors.Is(err, hub.ErrWrongOwner):
			http.Error(w, "forbidden", http.StatusForbidden)
		default:
			http.Error(w, "stream unavailable", http.StatusInternalServerError)
		}
		return
	}

	w.Header().Set("Content-Type", "text/event-stream; charset=utf-8")
	w.Header().Set("Cache-Control", "no-cache, no-transform")

	// Useful when deployed behind nginx. Other reverse proxies may have their
	// own streaming/buffering configuration.
	w.Header().Set("X-Accel-Buffering", "no")

	// Do not manually set:
	//   Connection: keep-alive
	//   Transfer-Encoding: chunked
	//
	// net/http and the negotiated HTTP version manage those details.

	rc := http.NewResponseController(w)

	// Read the browser's resume cursor. Native EventSource sends this value
	// automatically after receiving SSE frames with an id: field.
	lastEventID := r.Header.Get("Last-Event-ID")

	// TODO: before joining the live tail, ask Live Replay to deliver events
	// after lastEventID. If replay is unavailable, transition the client into
	// snapshot recovery instead.
	_ = lastEventID

	// A ready event does not carry an SSE id because stream IDs are not event
	// cursor IDs.
	if _, err := fmt.Fprint(w, "event: ready\ndata: {}\n\n"); err != nil {
		return
	}
	if err := rc.Flush(); err != nil {
		return
	}

	heartbeat := makeHeartbeatTicker()
	defer heartbeat.Stop()

	for {
		select {
		case <-r.Context().Done():
			// The browser disconnected or the request was cancelled.
			// Unsubscribe may also happen through explicit Live Client teardown.
			s.Hub.Unsubscribe(streamID)
			return

		case <-subscriber.Done:
			// Hub intentionally removed this stream, for example because its
			// bounded queue could not keep up.
			return

		case <-heartbeat.C:
			if _, err := fmt.Fprint(w, ": heartbeat\n\n"); err != nil {
				return
			}
			if err := rc.Flush(); err != nil {
				return
			}

		case event := <-subscriber.Events:
			// Generated protobuf messages must use protojson. The standard
			// encoding/json package does not implement canonical ProtoJSON.
			payload, err := protojson.Marshal(event)
			if err != nil {
				// Treat serialization failure as an internal defect; production
				// code should record a structured error metric/log.
				continue
			}

			if _, err := fmt.Fprintf(
				w,
				"id: %s\nevent: sync\ndata: %s\n\n",
				event.EventId,
				payload,
			); err != nil {
				return
			}

			if err := rc.Flush(); err != nil {
				return
			}
		}
	}
}
```

With a small helper:

```go
package sse

import "time"

func makeHeartbeatTicker() *time.Ticker {
	return time.NewTicker(15 * time.Second)
}
```

## What this gives Live

The previous endpoint:

- generated a new stream ID itself
- used `encoding/json` for protobuf messages
- manually set HTTP/1.1 transport headers
- used the stream ID as an SSE event ID
- did not consume the browser's `Last-Event-ID`
- ignored write/flush failures

The corrected endpoint makes the physical stream attach to the already-created server registration and leaves HTTP framing to `net/http`.

---

# Step 5: Separate Stream Identity from Replay Identity

Reliable reconnect behavior depends on keeping two concepts intentionally separate.

These are two different IDs:

```text
stream_id
    = identity of one Live physical client stream

event_id
    = ordered/replayable event cursor
```

Never use `stream_id` in the SSE `id:` field.

The browser automatically remembers SSE event IDs and sends the most recent value back through:

```text
Last-Event-ID
```

on reconnect.

That becomes Live Resume's cursor.

---

# Step 6: Build the Typed Frontend Event Decoder

The Live Client should decode events through the generated Protobuf schema rather than treating incoming JSON as an untyped object.

The scaffold should define the Live event envelope in `proto/live/v1/events.proto` with the same baseline metadata used everywhere else in Live:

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

Generated frontend code should live under `frontend/src/gen/`. Generated Go code should live under `gen/go/`.

Stream registration and subscription control messages should live in `proto/live/v1/control.proto`.

Generated TypeScript code may expose camelCase property accessors, such as `resourceId`, but the shared Protobuf schema names and protocol vocabulary stay snake_case.

The older frontend pattern uses:

```ts
LiveEvent.fromJson(rawJson)
```

That is not the Protobuf-ES v2 API.

The v2 runtime is schema-based.

Use:

```ts
import {
  createRegistry,
  fromJson,
} from '@bufbuild/protobuf'

import {
  LiveEventSchema,
} from '../gen/live/v1/events_pb'
```

For `google.protobuf.Any` payloads, Live Client should maintain a type registry containing the application event schemas it is allowed to decode.

Conceptually:

```ts
const registry = createRegistry(
  ProjectUpdatedSchema,
  TaskUpdatedSchema,
  WorkspaceUpdatedSchema,
)
```

Then:

```ts
const liveEvent = fromJson(
  LiveEventSchema,
  rawJson,
  { registry },
)
```

Live should eventually expose registration through a framework API rather than requiring applications to manually build this registry everywhere.

For example:

```ts
const live = createLiveClient({
  eventSchemas: [
    ProjectUpdatedSchema,
    TaskUpdatedSchema,
    WorkspaceUpdatedSchema,
  ],
})
```

---

# Step 7: Build the Frontend Stream Lifecycle

The frontend stream layer should remain small and focused: own EventSource, report connection health, decode typed Live events, and pass them upward to the rest of the Live Client.

Create:

```text
frontend/src/live/stream.ts
```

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
    if (this.source) {
      return
    }

    this.onStateChange('CONNECTING')

    const url = new URL('/live/stream', baseUrl)
    url.searchParams.set('stream_id', streamId)

    this.source = new EventSource(url, {
      // This sends the application's authenticated cookie for cross-origin
      // development/deployments where credentialed CORS is intentionally used.
      //
      // It is NOT the temporary Gothic OAuth-flow session.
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

      // Native EventSource normally reconnects automatically.
      this.onStateChange('RECOVERING')
    }
  }

  setResyncing(): void {
    this.onStateChange('RESYNCING')
  }

  disconnect(): void {
    this.source?.close()
    this.source = null
    this.onStateChange('OFFLINE')
  }
}
```

## Live Client lifecycle

The Live Client should perform:

```text
OpenStream()
    ↓
receive server-generated stream_id
    ↓
LiveStreamListener.connect(baseUrl, stream_id)
    ↓
UpdateSubscriptions(...)
```

The EventSource no longer creates its own stream identity.

---

# Step 8: Build the Live Client Orchestrator

The **Live Client** is the commercial-facing runtime abstraction developers should ultimately interact with.

The low-level stream listener should not call Connect-RPC itself.

Create a higher-level:

```text
frontend/src/live/client.ts
```

that owns:

- `OpenStream()`
- the physical EventSource
- `UpdateSubscriptions()`
- desired logical scopes
- reconnect state
- revision tracking
- replay/recovery
- TanStack Query integration
- eventual Melody socket lifecycle

Conceptually:

```text
LiveClient
   │
   ├── ControlClient (Connect-RPC)
   ├── LiveStreamListener (EventSource)
   ├── SubscriptionRegistry
   ├── RevisionTracker
   ├── RecoveryManager
   └── QueryAdapter
```

This prevents `stream.ts` from turning into the entire framework.

---

# Step 9: Make Vite the Frontend Development Engine

Vite is a first-class part of Live's developer experience, not an incidental bundler.

The implementation work above does not replace Vite.

Live's frontend still starts with:

```text
Vite
  ↓
React
  ↓
TanStack Router
  ↓
TanStack Query
  ↓
Live Client
```

A useful development configuration is:

```ts
// frontend/vite.config.ts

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
    port: 5173,
    strictPort: true,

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

This keeps local development close to a same-origin production deployment while still using Vite's HMR and development server.

The exact route prefixes should be locked when the Chi/Connect mount points are finalized.

---

# Step 10: The Live Runtime Flow

```text
                         VITE FRONTEND

                           React
                             │
                     TanStack Router
                             │
                      TanStack Query
                             ▲
                             │
                         Live Client
                ┌────────────┼────────────┐
                │            │            │
          Connect-RPC       SSE       WebSocket
                │            │            │
                │            │          Melody
                │            │            │
                └────────────┼────────────┘
                             │


                         GO BACKEND

                            Chi
                             │
            ┌────────────────┼────────────────┐
            │                │                │
      Connect-RPC           SSE            Melody
            │                │                │
            └────────► Application Services ◄─┘
                             │
                            Ent
                             │
                   PostgreSQL / SQLite
                             │
                    Transactional Outbox
                             │
                       Live Dispatcher
                             │
                          Live Hub
                             │
                 bounded subscriber queues
                             │
                          Clients
```

---

# Recommended Delivery Roadmap

The recommended implementation sequence prioritizes **correctness first, developer experience second, and advanced collaboration third**. This lets Live become useful for standard application work before every realtime feature is complete.

Recommended order:

```text
1. Lock the authenticated stream-registration model
2. Replace the current Hub with the safe durable fan-out baseline
3. Wire OpenStream() to server-generated stream IDs
4. Make SSE attach to the registered stream
5. Wire UpdateSubscriptions() with real authorization
6. Replace encoding/json with protojson
7. Replace LiveEvent.fromJson() with Protobuf-ES v2 fromJson()
8. Add the LiveClient orchestrator
9. Add TanStack Query event application
10. Add replay / Last-Event-ID recovery
11. Add snapshot fallback
12. Add Melody rooms / ephemeral traffic
```

This keeps the current work, but fixes the foundational pieces before they spread into the rest of Live.

---

# Commercial Platform Positioning

This foundation makes Live more than a collection of realtime transports.

It gives developers a single application architecture that can serve:

- standard websites
- SaaS applications
- dashboards
- CMS and CRM products
- internal business software
- admin tools
- desktop applications
- collaborative workspaces
- live classroom tools
- shared canvases
- multiplayer-style interfaces
- high-frequency realtime products

A standard product can begin with:

```text
React
  ↓
TanStack Query
  ↓
Connect-RPC
  ↓
Go Application Services
```

and become synchronized simply by adding:

```text
Live Hub
   ↓
SSE
   ↓
Live Client
```

A collaborative feature can then add:

```text
Melody WebSocket
   ↓
Live Rooms / Presence
```

without replacing the original application foundation.

That incremental path is the product advantage:

> **Live does not force developers to choose between a standard application architecture and a realtime application architecture. It gives them one architecture that can do both.**

# **Live**
### **by Covalent Designs**

**The full-stack framework for building better apps and websites—with realtime built in.**

# **Build standard apps better. Build live apps best.**

