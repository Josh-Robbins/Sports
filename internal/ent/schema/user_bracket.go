package schema

import (
	"time"

	"entgo.io/ent"
	"entgo.io/ent/schema/field"
	"entgo.io/ent/schema/index"
)

// UserBracket is one visitor account's saved picks for one season. Picks are
// stored as JSON so the shape matches the browser's StoredBracket map.
type UserBracket struct {
	ent.Schema
}

func (UserBracket) Fields() []ent.Field {
	return []ent.Field{
		field.Int64("user_id"),
		field.Int("season"),
		field.String("picks_json").Default("{}"),
		field.Time("created_at").Default(time.Now).Immutable(),
		field.Time("updated_at").Default(time.Now).UpdateDefault(time.Now),
	}
}

func (UserBracket) Indexes() []ent.Index {
	return []ent.Index{index.Fields("user_id", "season").Unique()}
}
