package schema

import (
	"time"

	"entgo.io/ent"
	"entgo.io/ent/schema/edge"
	"entgo.io/ent/schema/field"
	"entgo.io/ent/schema/index"
)

// Tournament is one season of the bracket.
type Tournament struct {
	ent.Schema
}

func (Tournament) Fields() []ent.Field {
	return []ent.Field{
		field.Int("season").Unique(),
		field.String("title"),
		field.Int("ncaa_season_year").Optional().Nillable(),
		field.String("bracket_url").Optional(),
		field.String("stats_url").Optional(),
		field.String("published_at").Optional(),
		field.Int64("revision").Default(0),
		field.Time("updated_at").Default(time.Now).UpdateDefault(time.Now),
	}
}

func (Tournament) Edges() []ent.Edge {
	return []ent.Edge{
		edge.To("regions", Region.Type),
		edge.To("games", Game.Type),
	}
}

// Region is a bracket quadrant.
type Region struct {
	ent.Schema
}

func (Region) Fields() []ent.Field {
	return []ent.Field{
		field.String("name"),
		field.Int("position").Default(0),
	}
}

func (Region) Edges() []ent.Edge {
	return []ent.Edge{
		edge.From("tournament", Tournament.Type).Ref("regions").Unique().Required(),
	}
}

func (Region) Indexes() []ent.Index {
	return []ent.Index{index.Fields("name", "position")}
}

// Team is a school identity. Seed and score live on the game slot.
type Team struct {
	ent.Schema
}

func (Team) Fields() []ent.Field {
	return []ent.Field{
		field.String("name").Unique(),
		field.String("short_name").Optional(),
		field.String("conference").Optional(),
	}
}

// TeamStat is a season-scoped stats snapshot for one team.
type TeamStat struct {
	ent.Schema
}

func (TeamStat) Fields() []ent.Field {
	return []ent.Field{
		field.Int("season"),
		field.String("team_name"),
		field.String("values_json").Default("{}"),
		field.String("as_of"),
	}
}

func (TeamStat) Indexes() []ent.Index {
	return []ent.Index{index.Fields("season", "team_name").Unique()}
}

// Game is one bracket slot with its projection.
type Game struct {
	ent.Schema
}

func (Game) Fields() []ent.Field {
	return []ent.Field{
		field.Int("season"),
		field.Int("bracket_id"),
		field.Int("next_bracket_id").Default(0),
		field.Int("slot_in_next").Default(0),
		field.Bool("projected").Default(false),
		field.Int("round_number"),
		field.String("round_label"),
		field.String("region"),
		field.String("status").Default("scheduled"),
		field.String("state_label").Default(""),
		field.Bool("state_is_official").Default(false),
		field.String("starts_at").Default(""),
		field.String("venue").Default(""),
		field.Int64("team_a_team_id").Default(0),
		field.String("team_a_name").Default(""),
		field.Int("team_a_seed").Default(16),
		field.Int("team_a_score").Default(0),
		field.Int64("team_b_team_id").Default(0),
		field.String("team_b_name").Default(""),
		field.Int("team_b_seed").Default(16),
		field.Int("team_b_score").Default(0),
		field.Int64("predicted_winner_team_id").Default(0),
		field.Int64("official_winner_team_id").Default(0),
		field.Float("win_probability").Default(0),
		field.String("factors_json").Default("[]"),
		field.String("summary").Default(""),
		field.Bool("has_prediction").Default(false),
		field.Int64("revision").Default(1),
		field.Time("updated_at").Default(time.Now).UpdateDefault(time.Now),
	}
}

func (Game) Edges() []ent.Edge {
	return []ent.Edge{
		edge.From("tournament", Tournament.Type).Ref("games").Unique().Required(),
	}
}

func (Game) Indexes() []ent.Index {
	return []ent.Index{index.Fields("season", "bracket_id").Unique()}
}

// Prediction is the model's pregame call for one game in one run.
type Prediction struct {
	ent.Schema
}

func (Prediction) Fields() []ent.Field {
	return []ent.Field{
		field.Int("season"),
		field.Int("bracket_id"),
		field.Int64("run_id").Default(0),
		field.Int64("winner_team_id").Default(0),
		field.String("winner_name"),
		field.Float("win_probability"),
		field.String("model_version").Default(""),
		field.Time("created_at").Default(time.Now),
		field.Int64("official_winner_team_id").Default(0),
		field.Bool("correct").Optional().Nillable(),
		field.Float("brier").Default(0),
		field.Float("log_loss").Default(0),
	}
}

func (Prediction) Indexes() []ent.Index {
	return []ent.Index{index.Fields("season", "bracket_id")}
}
