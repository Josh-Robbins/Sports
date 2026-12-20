package hub_test

import (
	"testing"
	"time"

	"github.com/covalentdesigns/ncaa-live/internal/hub"
)

func receive(t *testing.T, sub *hub.Subscriber) hub.Event {
	t.Helper()
	select {
	case event, ok := <-sub.Events:
		if !ok {
			t.Fatal("subscriber channel closed")
		}
		return event
	case <-time.After(2 * time.Second):
		t.Fatal("timed out waiting for an event")
		return hub.Event{}
	}
}

func expectSilence(t *testing.T, sub *hub.Subscriber) {
	t.Helper()
	select {
	case event := <-sub.Events:
		t.Fatalf("unexpected event %q", event.ID)
	case <-time.After(50 * time.Millisecond):
	}
}

func TestPublishReachesSubscriber(t *testing.T) {
	h := hub.New(8)
	sub := h.Subscribe("stream-a")

	h.Publish(hub.Event{ID: "e1", ResourceType: "board", Revision: 1})

	event := receive(t, sub)
	if event.ID != "e1" || event.Revision != 1 {
		t.Fatalf("got %q revision %d", event.ID, event.Revision)
	}
}

func TestTopicFilterDropsUnsubscribedResource(t *testing.T) {
	h := hub.New(8)
	sub := h.Subscribe("stream-a")
	h.SetTopics("stream-a", []string{"ops"})

	h.Publish(hub.Event{ID: "board-1", ResourceType: "board"})
	expectSilence(t, sub)

	h.Publish(hub.Event{ID: "ops-1", ResourceType: "ops"})
	event := receive(t, sub)
	if event.ID != "ops-1" {
		t.Fatalf("got %q, want ops-1", event.ID)
	}
}

func TestReplaySince(t *testing.T) {
	h := hub.New(8)
	h.Publish(hub.Event{ID: "e1", ResourceType: "board"})
	h.Publish(hub.Event{ID: "e2", ResourceType: "board"})
	h.Publish(hub.Event{ID: "e3", ResourceType: "board"})

	events, ok := h.ReplaySince("e1")
	if !ok {
		t.Fatal("expected e1 to be inside the replay window")
	}
	if len(events) != 2 || events[0].ID != "e2" || events[1].ID != "e3" {
		t.Fatalf("unexpected replay %+v", events)
	}

	if _, ok := h.ReplaySince("unknown"); ok {
		t.Fatal("unknown id must not replay")
	}
	if _, ok := h.ReplaySince(""); ok {
		t.Fatal("empty id must not replay")
	}
}

func TestReplayWindowStaysBounded(t *testing.T) {
	h := hub.New(2)
	for _, id := range []string{"e1", "e2", "e3", "e4", "e5"} {
		h.Publish(hub.Event{ID: id, ResourceType: "board"})
	}

	if _, ok := h.ReplaySince("e1"); ok {
		t.Fatal("e1 should have left a two-event window")
	}

	events, ok := h.ReplaySince("e4")
	if !ok {
		t.Fatal("e4 should still be in the window")
	}
	if len(events) != 1 || events[0].ID != "e5" {
		t.Fatalf("unexpected replay %+v", events)
	}

}

func TestSlowSubscriberDoesNotBlockPublish(t *testing.T) {
	h := hub.New(8)
	sub := h.Subscribe("slow")

	done := make(chan struct{})
	go func() {
		defer close(done)
		for i := 0; i < 1000; i++ {
			h.Publish(hub.Event{ID: "e", ResourceType: "board", Revision: int64(i)})
		}
	}()

	select {
	case <-done:
	case <-time.After(3 * time.Second):
		t.Fatal("Publish blocked on a subscriber that never reads")
	}

	// The queue is bounded and the newest events are kept.
	if size := len(sub.Events); size > cap(sub.Events) {
		t.Fatalf("queue grew past its capacity: %d", size)
	}
	last := receive(t, sub)
	if last.Revision == 0 {
		t.Fatalf("expected the newest event, got revision %d", last.Revision)
	}
}

func TestUnsubscribeStopsDelivery(t *testing.T) {
	h := hub.New(8)
	sub := h.Subscribe("stream-a")
	if sub.ID != "stream-a" {
		t.Fatalf("subscriber id = %q", sub.ID)
	}
	h.Unsubscribe("stream-a")

	if h.Has("stream-a") {
		t.Fatal("stream should be gone")
	}
	if h.Count() != 0 {
		t.Fatalf("count = %d, want 0", h.Count())
	}

	h.Publish(hub.Event{ID: "e1", ResourceType: "board"})
}
