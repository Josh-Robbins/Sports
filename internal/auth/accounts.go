package auth

import (
	"errors"
	"net/mail"
	"strings"
	"unicode"
	"unicode/utf8"

	"golang.org/x/crypto/bcrypt"
)

const (
	// MinPasswordLength is the smallest accepted visitor password.
	MinPasswordLength = 8
	// MaxPasswordBytes is the bcrypt input limit.
	MaxPasswordBytes = 72
	// MaxEmailLength is the practical email limit.
	MaxEmailLength = 254
	// MaxNameLength is the display name limit.
	MaxNameLength = 80
)

// dummyHash spends one bcrypt comparison so a missing account and a wrong
// password take similar time. This makes email enumeration harder.
var dummyHash = func() []byte {
	hash, _ := bcrypt.GenerateFromPassword([]byte("not-a-real-password"), bcrypt.DefaultCost)
	return hash
}()

// NormalizeEmail trims, lowercases and validates an email address.
func NormalizeEmail(raw string) (string, error) {
	email := strings.ToLower(strings.TrimSpace(raw))
	if email == "" || len(email) > MaxEmailLength || strings.ContainsAny(email, " \t\r\n") {
		return "", errors.New("enter a valid email address")
	}
	parsed, err := mail.ParseAddress(email)
	if err != nil || parsed.Address != email {
		return "", errors.New("enter a valid email address")
	}
	local, domain, ok := strings.Cut(email, "@")
	if !ok || local == "" || len(local) > 64 || strings.HasPrefix(local, ".") || strings.HasSuffix(local, ".") || strings.Contains(local, "..") {
		return "", errors.New("enter a valid email address")
	}
	if domain == "" || !strings.Contains(domain, ".") || strings.HasPrefix(domain, ".") || strings.HasSuffix(domain, ".") || strings.Contains(domain, "..") {
		return "", errors.New("enter a valid email address")
	}
	for _, r := range domain {
		if !(unicode.IsLetter(r) || unicode.IsDigit(r) || r == '.' || r == '-') {
			return "", errors.New("enter a valid email address")
		}
	}
	return email, nil
}

// CleanDisplayName trims and validates a display name. An empty name falls
// back to the email local part so registration stays short.
func CleanDisplayName(raw, email string) (string, error) {
	name := strings.Join(strings.Fields(raw), " ")
	if name == "" {
		if local, _, ok := strings.Cut(email, "@"); ok {
			name = local
		}
	}
	if name == "" {
		name = "Player"
	}
	if utf8.RuneCountInString(name) > MaxNameLength {
		return "", errors.New("name must be 80 characters or fewer")
	}
	for _, r := range name {
		if unicode.IsControl(r) {
			return "", errors.New("name contains invalid characters")
		}
	}
	return name, nil
}

// ValidatePassword applies the password policy.
func ValidatePassword(password string) error {
	if utf8.RuneCountInString(password) < MinPasswordLength {
		return errors.New("password must be at least 8 characters")
	}
	if len(password) > MaxPasswordBytes {
		return errors.New("password must be 72 bytes or fewer")
	}
	return nil
}

// HashPassword returns a bcrypt hash for storage.
func HashPassword(password string) (string, error) {
	hash, err := bcrypt.GenerateFromPassword([]byte(password), bcrypt.DefaultCost)
	if err != nil {
		return "", err
	}
	return string(hash), nil
}

// CheckPasswordHash compares a password with a stored bcrypt hash.
func CheckPasswordHash(hash, password string) bool {
	return bcrypt.CompareHashAndPassword([]byte(hash), []byte(password)) == nil
}

// DummyPasswordCheck burns one bcrypt comparison for unknown accounts.
func DummyPasswordCheck(password string) {
	_ = bcrypt.CompareHashAndPassword(dummyHash, []byte(password))
}
