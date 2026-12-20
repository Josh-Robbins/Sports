package sse

import (
	"encoding/json"
	"fmt"
	"log/slog"
	"net/http"
	"time"

	"github.com/covalentdesigns/ncaa-live/internal/hub"
	"github.com/covalentdesigns/ncaa-live/internal/streams"

	livev1 "github.com/covalentdesigns/ncaa-live/gen/go/live/v1"
	"google.golang.org/protobuf/encoding/protojson"
)

// Handler serves one physical SSE stream per client runtime.
type Handler struct {
	Hub       *hub.Hub
	Streams   *streams.Registry
	Log       *slog.Logger
	Heartbeat time.Duration
}

// New builds the handler.
func New(h *hub.Hub, registry *streams.Registry, log *slog.Logger) *Handler {
	return &Handler{Hub: h, Streams: registry, Log: log, Heartbeat: 60 * time.Second}
}

func (h *Handler) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	streamID := r.URL.Query().Get("stream_id")
	if streamID == "" || !h.Streams.Valid(streamID) {
		http.Error(w, "unknown stream", http.StatusNotFound)
		return
	}

	flusher, ok := w.(http.Flusher)
	if !ok {
		http.Error(w, "streaming unsupported", http.StatusInternalServerError)
		return
	}

	w.Header().Set("Content-Type", "text/event-stream; charset=utf-8")
	w.Header().Set("Cache-Control", "no-cache, no-transform")
	w.Header().Set("X-Accel-Buffering", "no")
	w.WriteHeader(http.StatusOK)

	// Replay before joining the live tail.
	if lastID := r.Header.Get("Last-Event-ID"); lastID != "" {
		replayed, found := h.Hub.ReplaySince(lastID)
		if found {
			for _, event := range replayed {
				if err := writeEvent(w, event); err != nil {
					return
				}
			}
		} else if err := writeResync(w); err != nil {
			return
		}
	}
	flusher.Flush()

	sub := h.Hub.Subscribe(streamID)
	defer h.Hub.Unsubscribe(streamID)

	heartbeat := time.NewTicker(h.Heartbeat)
	defer heartbeat.Stop()

	for {
		select {
		case <-r.Context().Done():
			return
		case event, ok := <-sub.Events:
			if !ok {
				return
			}
			if err := writeEvent(w, event); err != nil {
				return
			}
			flusher.Flush()
		case <-heartbeat.C:
			if _, err := fmt.Fprint(w, ": keep-alive\n\n"); err != nil {
				return
			}
			flusher.Flush()
		}
	}
}

func writeEvent(w http.ResponseWriter, event hub.Event) error {
	envelope := &livev1.EventEnvelope{
		EventId:      event.ID,
		EventType:    livev1.EventKind(event.Kind),
		ResourceType: event.ResourceType,
		ResourceId:   event.ResourceID,
		Revision:     event.Revision,
		Timestamp:    event.Timestamp,
		PayloadJson:  string(event.Data),
	}
	raw, err := protojson.Marshal(envelope)
	if err != nil {
		return err
	}
	_, err = fmt.Fprintf(w, "id: %s\nevent: live\ndata: %s\n\n", event.ID, raw)
	return err
}

func writeResync(w http.ResponseWriter) error {
	envelope := &livev1.EventEnvelope{
		EventId:      "resync",
		EventType:    livev1.EventKind_EVENT_KIND_INVALIDATION,
		ResourceType: "board",
		Timestamp:    time.Now().UTC().Format(time.RFC3339Nano),
		PayloadJson:  `{"reason":"replay-window-missed"}`,
	}
	raw, err := protojson.Marshal(envelope)
	if err != nil {
		return err
	}
	_, err = fmt.Fprintf(w, "event: live\ndata: %s\n\n", raw)
	return err
}

var _ = json.Marshal
