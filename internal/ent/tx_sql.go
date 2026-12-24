package ent

import (
	"context"
	"database/sql"
)

// ExecContext executes SQL on the same transaction as the Ent mutations.
// This extension is kept separate from generated code.
func (tx *Tx) ExecContext(ctx context.Context, query string, args ...any) (sql.Result, error) {
	var result sql.Result
	err := tx.config.driver.Exec(ctx, query, args, &result)
	return result, err
}
