package store

import (
	"context"
	"errors"

	"github.com/covalentdesigns/ncaa-live/internal/ent"
	"github.com/covalentdesigns/ncaa-live/internal/ent/user"
)

var (
	// ErrEmailTaken means an account already uses the email address.
	ErrEmailTaken = errors.New("email is already registered")
	// ErrUserNotFound means no account matches the email address.
	ErrUserNotFound = errors.New("user not found")
)

// CreateUser stores a new visitor account. The caller hashes the password.
func (s *Store) CreateUser(ctx context.Context, email, name, passwordHash string) (*ent.User, error) {
	exists, err := s.Client.User.Query().Where(user.EmailEQ(email)).Exist(ctx)
	if err != nil {
		return nil, err
	}
	if exists {
		return nil, ErrEmailTaken
	}
	row, err := s.Client.User.Create().
		SetEmail(email).
		SetName(name).
		SetPasswordHash(passwordHash).
		Save(ctx)
	if err != nil {
		if ent.IsConstraintError(err) {
			return nil, ErrEmailTaken
		}
		return nil, err
	}
	return row, nil
}

// UserByEmail finds a visitor account by its normalized email.
func (s *Store) UserByEmail(ctx context.Context, email string) (*ent.User, error) {
	row, err := s.Client.User.Query().Where(user.EmailEQ(email)).Only(ctx)
	if err != nil {
		if ent.IsNotFound(err) {
			return nil, ErrUserNotFound
		}
		return nil, err
	}
	return row, nil
}
