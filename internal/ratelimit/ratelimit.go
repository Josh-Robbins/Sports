package ratelimit

import (
	"sync"
	"time"
)

// Policy controls failed-attempt limits for one key.
type Policy struct {
	// Failures is the number of failures inside Window that starts a block.
	Failures int
	// Window is how long a failure stays counted.
	Window time.Duration
	// Block is how long a key stays blocked after hitting Failures.
	Block time.Duration
	// MaxKeys bounds the in-memory map so random keys cannot grow it forever.
	MaxKeys int
}

type entry struct {
	failures     []time.Time
	blockedUntil time.Time
	lastSeen     time.Time
}

// Limiter tracks failed attempts by key in process memory.
type Limiter struct {
	mu      sync.Mutex
	policy  Policy
	entries map[string]*entry
	now     func() time.Time
}

// New builds a limiter with safe defaults for zero fields.
func New(policy Policy) *Limiter {
	if policy.Failures <= 0 {
		policy.Failures = 5
	}
	if policy.Window <= 0 {
		policy.Window = 15 * time.Minute
	}
	if policy.Block <= 0 {
		policy.Block = 5 * time.Minute
	}
	if policy.MaxKeys <= 0 {
		policy.MaxKeys = 10000
	}
	return &Limiter{
		policy:  policy,
		entries: make(map[string]*entry),
		now:     time.Now,
	}
}

// Blocked reports whether key is blocked and how long remains.
func (l *Limiter) Blocked(key string) (time.Duration, bool) {
	l.mu.Lock()
	defer l.mu.Unlock()
	now := l.now()
	e, ok := l.entries[key]
	if !ok {
		return 0, false
	}
	e.lastSeen = now
	if now.Before(e.blockedUntil) {
		return e.blockedUntil.Sub(now), true
	}
	if len(e.failures) == 0 {
		delete(l.entries, key)
	}
	return 0, false
}

// Failure records one failed attempt. It returns the block duration when this
// failure reaches the limit, or the remaining block when key is already blocked.
func (l *Limiter) Failure(key string) (time.Duration, bool) {
	l.mu.Lock()
	defer l.mu.Unlock()
	now := l.now()
	e, ok := l.entries[key]
	if !ok {
		l.evictLocked(now)
		e = &entry{}
		l.entries[key] = e
	}
	e.lastSeen = now
	if now.Before(e.blockedUntil) {
		return e.blockedUntil.Sub(now), true
	}

	cutoff := now.Add(-l.policy.Window)
	kept := e.failures[:0]
	for _, at := range e.failures {
		if at.After(cutoff) {
			kept = append(kept, at)
		}
	}
	kept = append(kept, now)
	e.failures = kept

	if len(e.failures) >= l.policy.Failures {
		e.failures = nil
		e.blockedUntil = now.Add(l.policy.Block)
		return l.policy.Block, true
	}
	return 0, false
}

// Reset clears the record for key after a successful attempt.
func (l *Limiter) Reset(key string) {
	l.mu.Lock()
	defer l.mu.Unlock()
	delete(l.entries, key)
}

func (l *Limiter) evictLocked(now time.Time) {
	if len(l.entries) < l.policy.MaxKeys {
		return
	}
	staleBefore := now.Add(-l.policy.Window)
	for key, e := range l.entries {
		if !now.Before(e.blockedUntil) && e.lastSeen.Before(staleBefore) {
			delete(l.entries, key)
		}
	}
	if len(l.entries) < l.policy.MaxKeys {
		return
	}
	var oldestKey string
	var oldest time.Time
	for key, e := range l.entries {
		if oldestKey == "" || e.lastSeen.Before(oldest) {
			oldestKey = key
			oldest = e.lastSeen
		}
	}
	if oldestKey != "" {
		delete(l.entries, oldestKey)
	}
}
