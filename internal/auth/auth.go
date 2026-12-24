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
	// CookieName holds the signed session.
	CookieName = "live_session"
	// HeaderName must be present on state-changing calls. A cross-site form
	// cannot set a custom header, so it doubles as a CSRF guard.
	HeaderName = "X-Live-Request"
)

type claims struct {
	Operator bool   `json:"op,omitempty"`
	UserID   int64  `json:"uid,omitempty"`
	Email    string `json:"email,omitempty"`
	Name     string `json:"name,omitempty"`
	Expires  int64  `json:"exp"`
}

// Session is the authenticated caller read from the signed cookie.
type Session struct {
	Operator bool
	UserID   int64
	Email    string
	Name     string
	Expires  time.Time
}

// Manager issues and verifies signed operator and visitor sessions.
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

// Enabled reports whether an operator password is configured.
func (m *Manager) Enabled() bool { return strings.TrimSpace(m.password) != "" }

// CheckPassword compares the submitted operator password. A bcrypt hash is
// accepted, otherwise the value is compared in constant time.
func (m *Manager) CheckPassword(candidate string) bool {
	if !m.Enabled() {
		return false
	}
	if strings.HasPrefix(m.password, "$2") {
		return bcrypt.CompareHashAndPassword([]byte(m.password), []byte(candidate)) == nil
	}
	return subtle.ConstantTimeCompare([]byte(m.password), []byte(candidate)) == 1
}

// IssueOperator returns a signed token for the operator session.
func (m *Manager) IssueOperator() (string, time.Time) {
	return m.signClaims(claims{Operator: true, Name: "operator"})
}

// Issue returns a signed operator token. It is kept for existing callers.
func (m *Manager) Issue() (string, time.Time) {
	return m.IssueOperator()
}

// IssueUser returns a signed token for a registered visitor account.
func (m *Manager) IssueUser(userID int64, email, name string) (string, time.Time) {
	return m.signClaims(claims{UserID: userID, Email: email, Name: name})
}

func (m *Manager) signClaims(c claims) (string, time.Time) {
	expires := time.Now().Add(m.ttl)
	c.Expires = expires.Unix()
	payload, _ := json.Marshal(c)
	encoded := base64.RawURLEncoding.EncodeToString(payload)
	return encoded + "." + m.sign(encoded), expires
}

func (m *Manager) parse(token string) (Session, bool) {
	parts := strings.Split(token, ".")
	if len(parts) != 2 {
		return Session{}, false
	}
	expected := m.sign(parts[0])
	if subtle.ConstantTimeCompare([]byte(expected), []byte(parts[1])) != 1 {
		return Session{}, false
	}
	raw, err := base64.RawURLEncoding.DecodeString(parts[0])
	if err != nil {
		return Session{}, false
	}
	var c claims
	if err := json.Unmarshal(raw, &c); err != nil {
		return Session{}, false
	}
	if time.Now().Unix() >= c.Expires {
		return Session{}, false
	}
	if !c.Operator && c.UserID <= 0 {
		return Session{}, false
	}
	return Session{
		Operator: c.Operator,
		UserID:   c.UserID,
		Email:    c.Email,
		Name:     c.Name,
		Expires:  time.Unix(c.Expires, 0).UTC(),
	}, true
}

// Verify checks the token and returns the session expiry when it is valid.
func (m *Manager) Verify(token string) (time.Time, bool) {
	session, ok := m.parse(token)
	if !ok {
		return time.Time{}, false
	}
	return session.Expires, true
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

// Middleware reads the session cookie into the request context.
func (m *Manager) Middleware(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		ctx := r.Context()
		if cookie, err := r.Cookie(CookieName); err == nil {
			// The browser sends only name=value, so the expiry comes from the
			// signed claims, not from cookie.Expires.
			if session, ok := m.parse(cookie.Value); ok {
				ctx = context.WithValue(ctx, contextKey{}, session)
			}
		}
		next.ServeHTTP(w, r.WithContext(ctx))
	})
}

// CurrentSession returns the signed-in caller, if any.
func CurrentSession(ctx context.Context) (Session, bool) {
	session, ok := ctx.Value(contextKey{}).(Session)
	return session, ok
}

// IsOperator reports whether the request carries a valid operator session.
func IsOperator(ctx context.Context) bool {
	session, ok := CurrentSession(ctx)
	return ok && session.Operator
}

// IsAuthenticated reports whether the request carries an operator or visitor session.
func IsAuthenticated(ctx context.Context) bool {
	_, ok := CurrentSession(ctx)
	return ok
}

// Expiry returns the session expiry for display.
func Expiry(ctx context.Context) string {
	if session, ok := CurrentSession(ctx); ok {
		return session.Expires.UTC().Format(time.RFC3339)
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
