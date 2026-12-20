package schema

import (
	"time"

	"entgo.io/ent"
	"entgo.io/ent/schema/field"
	"entgo.io/ent/schema/index"
)

// NewsItem is one headline. The worker writes a snapshot feed; Go owns the
// table and replaces the season's list on each accepted payload.
type NewsItem struct {
	ent.Schema
}

func (NewsItem) Fields() []ent.Field {
	return []ent.Field{
		field.Int("season"),
		field.String("external_id"),
		field.String("headline"),
		field.String("summary").Default(""),
		field.String("url").Default(""),
		field.String("source").Default("espn"),
		field.String("published_at").Default(""),
		field.String("teams_json").Default("[]"),
		field.Float("sentiment").Default(0),
		field.String("sentiment_label").Default("neutral"),
		field.Time("fetched_at").Default(time.Now),
	}
}

func (NewsItem) Indexes() []ent.Index {
	return []ent.Index{
		index.Fields("season", "external_id").Unique(),
		index.Fields("season", "published_at"),
	}
}
