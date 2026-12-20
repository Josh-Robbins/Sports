package hub

import (
	"sync"
)

// Event mirrors events.Event without importing the Protobuf package, so the
// hub stays a small, testable component.
type Event struct {
	ID           string
	Kind         int32
	ResourceType string
	ResourceID   string
	Revision     int64
	Data         []byte
	Timestamp    string
}

// Subscriber is one physical stream with its own bounded queue.
type Subscriber struct {
	ID     string
	Events chan Event
	Topics map[string]bool
}

// Hub fans events out to every matching subscriber.
type Hub struct {
	mu       sync.RWMutex
	subs     map[string]*Subscriber
	replay   []Event
	replayN  int
	capacity int
}

// New builds a hub with a bounded replay window.
func New(replayCapacity int) *Hub {
	if replayCapacity <= 0 {
		replayCapacity = 256
	}
	return &Hub{
		subs:     make(map[string]*Subscriber),
		replay:   make([]Event, 0, replayCapacity),
		replayN:  replayCapacity,
		capacity: 64,
	}
}

// Subscribe registers a stream with its own queue.
func (h *Hub) Subscribe(id string) *Subscriber {
	h.mu.Lock()
	defer h.mu.Unlock()

	sub := &Subscriber{
		ID:     id,
		Events: make(chan Event, h.capacity),
		Topics: map[string]bool{"board": true},
	}
	h.subs[id] = sub
	return sub
}

// Unsubscribe removes a stream and closes its queue.
func (h *Hub) Unsubscribe(id string) {
	h.mu.Lock()
	defer h.mu.Unlock()

	sub, ok := h.subs[id]
	if !ok {
		return
	}
	delete(h.subs, id)
	close(sub.Events)
}

// SetTopics replaces the logical scope set for a stream.
func (h *Hub) SetTopics(id string, topics []string) {
	h.mu.Lock()
	defer h.mu.Unlock()

	sub, ok := h.subs[id]
	if !ok {
		return
	}
	next := make(map[string]bool, len(topics))
	for _, topic := range topics {
		next[topic] = true
	}
	sub.Topics = next
}

// Has reports whether a stream is registered.
func (h *Hub) Has(id string) bool {
	h.mu.RLock()
	defer h.mu.RUnlock()
	_, ok := h.subs[id]
	return ok
}

// Count returns the number of live streams.
func (h *Hub) Count() int {
	h.mu.RLock()
	defer h.mu.RUnlock()
	return len(h.subs)
}

// Publish copies the event to every interested subscriber. A slow subscriber
// loses the event instead of blocking the publisher; the client detects the
// gap and resynchronizes.
func (h *Hub) Publish(event Event) {
	h.mu.Lock()
	defer h.mu.Unlock()

	h.replay = append(h.replay, event)
	if len(h.replay) > h.replayN {
		h.replay = h.replay[len(h.replay)-h.replayN:]
	}

	for _, sub := range h.subs {
		if !sub.Topics[event.ResourceType] {
			continue
		}
		select {
		case sub.Events <- event:
		default:
			// Drop and mark the stream stale. The client sees a revision gap.
			select {
			case <-sub.Events:
			default:
			}
			select {
			case sub.Events <- event:
			default:
			}
		}
	}
}

// ReplaySince returns events after the given id when it is still in the window.
func (h *Hub) ReplaySince(lastID string) ([]Event, bool) {
	h.mu.RLock()
	defer h.mu.RUnlock()

	if lastID == "" {
		return nil, false
	}

	for i, event := range h.replay {
		if event.ID == lastID {
			out := make([]Event, len(h.replay)-i-1)
			copy(out, h.replay[i+1:])
			return out, true
		}
	}
	return nil, false
}

// LastRevision returns the most recent revision, or zero.
func (h *Hub) LastRevision() int64 {
	h.mu.RLock()
	defer h.mu.RUnlock()

	if len(h.replay) == 0 {
		return 0
	}
	return h.replay[len(h.replay)-1].Revision
}
