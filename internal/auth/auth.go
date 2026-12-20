package auth

import (
	"context"
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"net/http"
	"strings"
	"time"

	"golang.org/x/crypto/bcrypt"
)

const (
	// CookieName holds the signed operator session.
	CookieName = "live_session"
	// HeaderName must be present on state-changing calls. A cross-site form
	// cannot set a custom header, so it doubles as a CSRF guard.
	HeaderName = "X-Live-Request"
)

type claims struct {
	Operator bool  `json:"op"`
	Expires  int64 `json:"exp"`
}

// Manager issues and verifies operator sessions.
type Manager struct {
	key      []byte
	password string
	secure   bool
	ttl      time.Duration
}

// New builds a session manager.
func New(key, password string, secure bool) *Manager {
	if key == "" {
		raw := make([]byte, 32)
		_, _ = rand.Read(raw)
		key = base64.RawURLEncoding.EncodeToString(raw)
	}
	return &Manager{
		key:      []byte(key),
		password: password,
		secure:   secure,
		ttl:      12 * time.Hour,
	}
}

// Enabled reports whether a password is configured.
func (m *Manager) Enabled() bool { return strings.TrimSpace(m.password) != "" }

// CheckPassword compares the submitted password. A bcrypt hash is accepted,
// otherwise the value is compared in constant time.
func (m *Manager) CheckPassword(candidate string) bool {
	if !m.Enabled() {
		return false
	}
	if strings.HasPrefix(m.password, "$2") {
		return bcrypt.CompareHashAndPassword([]byte(m.password), []byte(candidate)) == nil
	}
	return subtle.ConstantTimeCompare([]byte(m.password), []byte(candidate)) == 1
}

// Issue returns a signed token and its expiry.
func (m *Manager) Issue() (string, time.Time) {
	expires := time.Now().Add(m.ttl)
	payload, _ := json.Marshal(claims{Operator: true, Expires: expires.Unix()})
	encoded := base64.RawURLEncoding.EncodeToString(payload)
	return encoded + "." + m.sign(encoded), expires
}

// Verify checks the token and returns the session expiry when it is valid.
func (m *Manager) Verify(token string) (time.Time, bool) {
	parts := strings.Split(token, ".")
	if len(parts) != 2 {
		return time.Time{}, false
	}
	expected := m.sign(parts[0])
	if subtle.ConstantTimeCompare([]byte(expected), []byte(parts[1])) != 1 {
		return time.Time{}, false
	}
	raw, err := base64.RawURLEncoding.DecodeString(parts[0])
	if err != nil {
		return time.Time{}, false
	}
	var c claims
	if err := json.Unmarshal(raw, &c); err != nil {
		return time.Time{}, false
	}
	if !c.Operator || time.Now().Unix() >= c.Expires {
		return time.Time{}, false
	}
	return time.Unix(c.Expires, 0).UTC(), true
}

// Cookie builds the session cookie.
func (m *Manager) Cookie(token string, expires time.Time) *http.Cookie {
	return &http.Cookie{
		Name:     CookieName,
		Value:    token,
		Path:     "/",
		HttpOnly: true,
		Secure:   m.secure,
		SameSite: http.SameSiteLaxMode,
		Expires:  expires,
		MaxAge:   int(time.Until(expires).Seconds()),
	}
}

// ClearCookie expires the session cookie.
func (m *Manager) ClearCookie() *http.Cookie {
	return &http.Cookie{
		Name:     CookieName,
		Value:    "",
		Path:     "/",
		HttpOnly: true,
		Secure:   m.secure,
		SameSite: http.SameSiteLaxMode,
		MaxAge:   -1,
	}
}

func (m *Manager) sign(payload string) string {
	mac := hmac.New(sha256.New, m.key)
	mac.Write([]byte(payload))
	return base64.RawURLEncoding.EncodeToString(mac.Sum(nil))
}

type contextKey struct{}

type session struct {
	Operator bool
	Expires  string
}

// Middleware reads the session cookie into the request context.
func (m *Manager) Middleware(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		ctx := r.Context()
		if cookie, err := r.Cookie(CookieName); err == nil {
			// The browser sends only name=value, so the expiry comes from the
			// signed claims, not from cookie.Expires.
			if expires, ok := m.Verify(cookie.Value); ok {
				ctx = context.WithValue(ctx, contextKey{}, session{Operator: true, Expires: expires.Format(time.RFC3339)})
			}
		}
		next.ServeHTTP(w, r.WithContext(ctx))
	})
}

// IsOperator reports whether the request carries a valid operator session.
func IsOperator(ctx context.Context) bool {
	s, ok := ctx.Value(contextKey{}).(session)
	return ok && s.Operator
}

// Expiry returns the session expiry for display.
func Expiry(ctx context.Context) string {
	if s, ok := ctx.Value(contextKey{}).(session); ok {
		return s.Expires
	}
	return ""
}

// RequireCSRF checks the custom header on state-changing calls.
func RequireCSRF(r *http.Request) error {
	if r.Header.Get(HeaderName) != "1" {
		return fmt.Errorf("missing %s header", HeaderName)
	}
	return nil
}
