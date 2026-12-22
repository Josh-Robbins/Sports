package streams

import (
	"crypto/rand"
	"encoding/base64"
	"sync"
	"time"
)

type entry struct {
	expires time.Time
	ttl     time.Duration
}

// Registry maps an opaque stream id to a short attach window. The id is not an
// authorization token; it only names a physical stream.
type Registry struct {
	mu   sync.Mutex
	rows map[string]entry
}

// New builds an empty registry.
func New() *Registry {
	return &Registry{rows: make(map[string]entry)}
}

// Open creates a stream id that must attach within the window.
func (r *Registry) Open(ttl time.Duration) string {
	buf := make([]byte, 24)
	_, _ = rand.Read(buf)
	id := base64.RawURLEncoding.EncodeToString(buf)

	r.mu.Lock()
	defer r.mu.Unlock()
	r.rows[id] = entry{expires: time.Now().Add(ttl), ttl: ttl}
	return id
}

// Valid reports whether the id may attach, and extends its window when it may.
// Every valid attach or subscription update gives the id a full window again.
func (r *Registry) Valid(id string) bool {
	r.mu.Lock()
	defer r.mu.Unlock()
	row, ok := r.rows[id]
	if !ok {
		return false
	}
	now := time.Now()
	if now.After(row.expires) {
		delete(r.rows, id)
		return false
	}
	row.expires = now.Add(row.ttl)
	r.rows[id] = row
	return true
}

// Close removes an id once the stream handler takes it over.
func (r *Registry) Close(id string) {
	r.mu.Lock()
	defer r.mu.Unlock()
	delete(r.rows, id)
}
