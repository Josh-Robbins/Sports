package events

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"time"

	livev1 "github.com/covalentdesigns/ncaa-live/gen/go/live/v1"
)

// Event is one durable or live notification.
type Event struct {
	ID           string
	Kind         livev1.EventKind
	ResourceType string
	ResourceID   string
	Revision     int64
	Payload      []byte
	Timestamp    time.Time
}

// NewID returns a sortable, unique event id.
func NewID() string {
	buf := make([]byte, 6)
	_, _ = rand.Read(buf)
	return fmt.Sprintf("%013d-%s", time.Now().UnixMilli(), hex.EncodeToString(buf))
}

// New builds a snapshot event for the given resource.
func New(resourceType, resourceID string, revision int64, payload any) (Event, error) {
	encoded, err := json.Marshal(payload)
	if err != nil {
		return Event{}, fmt.Errorf("encode event payload: %w", err)
	}
	return Event{
		ID:           NewID(),
		Kind:         livev1.EventKind_EVENT_KIND_SNAPSHOT,
		ResourceType: resourceType,
		ResourceID:   resourceID,
		Revision:     revision,
		Payload:      encoded,
		Timestamp:    time.Now().UTC(),
	}, nil
}

// Envelope converts the event to the shared Protobuf frame.
func (e Event) Envelope() *livev1.EventEnvelope {
	return &livev1.EventEnvelope{
		EventId:        e.ID,
		EventType:      e.Kind,
		ResourceType:   e.ResourceType,
		ResourceId:     e.ResourceID,
		Revision:       e.Revision,
		Timestamp:      e.Timestamp.Format(time.RFC3339Nano),
		PayloadJson:    string(e.Payload),
		OriginClientId: "",
	}
}
