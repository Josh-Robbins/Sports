package store

import (
	"context"
	"time"

	"github.com/lib/pq"
)

// ListenOutputs attaches before scanning so commits during startup are not lost.
// A reconnect triggers a fresh scan of durable pending outputs right away, and
// the recovery ticker retries materialization failures.
func (s *Store) ListenOutputs(ctx context.Context, dsn string, onApply func()) error {
	reconnected := make(chan struct{}, 1)
	listener := pq.NewListener(dsn, time.Second, time.Minute, func(event pq.ListenerEventType, err error) {
		if err != nil {
			s.Log.Warn("output listener", "error", err)
		}
		if event == pq.ListenerEventReconnected {
			select {
			case reconnected <- struct{}{}:
			default:
			}
		}
	})
	defer listener.Close()
	if err := listener.Listen("live_outputs"); err != nil {
		return err
	}
	apply := func() {
		if count, err := s.ApplyPendingOutputs(ctx); err != nil {
			s.Log.Error("apply pending outputs", "error", err)
		} else if count > 0 {
			s.Log.Info("applied worker outputs", "count", count)
			if onApply != nil {
				onApply()
			}
		}
	}
	apply()
	// Retry transient materialization failures using the existing recovery cadence.
	recovery := time.NewTicker(time.Minute)
	defer recovery.Stop()
	for {
		select {
		case <-ctx.Done():
			return nil
		case <-reconnected:
			apply()
		case _, ok := <-listener.Notify:
			if !ok {
				return nil
			}
			apply()
		case <-recovery.C:
			apply()
		}
	}
}
