package schema

import (
	"time"

	"entgo.io/ent"
	"entgo.io/ent/schema/field"
	"entgo.io/ent/schema/index"
)

// Job is the worker queue. Go inserts it, the Python worker claims it.
type Job struct {
	ent.Schema
}

func (Job) Fields() []ent.Field {
	return []ent.Field{
		field.String("kind"),
		field.String("payload_json").Default("{}"),
		field.String("status").Default("queued"),
		field.Int("attempts").Default(0),
		field.Time("run_after").Default(time.Now),
		field.Time("started_at").Optional().Nillable(),
		field.Time("finished_at").Optional().Nillable(),
		field.String("error").Default(""),
		field.Time("created_at").Default(time.Now),
	}
}

func (Job) Indexes() []ent.Index {
	return []ent.Index{index.Fields("status", "run_after")}
}

// Outbox holds durable events until the dispatcher publishes them.
type Outbox struct {
	ent.Schema
}

func (Outbox) Fields() []ent.Field {
	return []ent.Field{
		field.String("event_id").Unique(),
		field.String("resource_type"),
		field.String("resource_id"),
		field.Int64("revision").Default(0),
		field.String("payload_json").Default("{}"),
		field.Int("attempts").Default(0),
		field.Time("created_at").Default(time.Now),
		field.Time("published_at").Optional().Nillable(),
	}
}

func (Outbox) Indexes() []ent.Index {
	return []ent.Index{index.Fields("published_at")}
}

// IngestRun records one worker attempt against one source.
type IngestRun struct {
	ent.Schema
}

func (IngestRun) Fields() []ent.Field {
	return []ent.Field{
		field.Int64("job_id").Default(0),
		field.String("source"),
		field.String("started_at"),
		field.String("finished_at").Default(""),
		field.String("outcome").Default("pending"),
		field.Int("status_code").Default(0),
		field.String("error").Default(""),
		field.Int64("snapshot_id").Default(0),
		field.String("detail").Default(""),
	}
}

func (IngestRun) Indexes() []ent.Index {
	return []ent.Index{index.Fields("started_at")}
}

// ModelRun records one model computation.
type ModelRun struct {
	ent.Schema
}

func (ModelRun) Fields() []ent.Field {
	return []ent.Field{
		field.Int64("job_id").Default(0),
		field.Int("season"),
		field.String("started_at"),
		field.String("finished_at").Default(""),
		field.String("outcome").Default("pending"),
		field.String("model_version").Default(""),
		field.Int("predictions").Default(0),
		field.Int("evaluated_games").Default(0),
		field.Int("correct_picks").Default(0),
		field.Float("brier").Default(0),
		field.Float("log_loss").Default(0),
		field.Float("baseline_brier").Default(0),
		field.String("metrics_json").Default("{}"),
		field.String("error").Default(""),
	}
}

func (ModelRun) Indexes() []ent.Index {
	return []ent.Index{index.Fields("season", "started_at")}
}

// ModelOutput is the worker's versioned payload for one job.
type ModelOutput struct {
	ent.Schema
}

func (ModelOutput) Fields() []ent.Field {
	return []ent.Field{
		field.Int64("job_id").Default(0),
		field.String("kind"),
		field.Int("schema_version").Default(1),
		field.Int("season"),
		field.String("payload_json"),
		field.Time("created_at").Default(time.Now),
		field.Time("applied_at").Optional().Nillable(),
	}
}

func (ModelOutput) Indexes() []ent.Index {
	return []ent.Index{index.Fields("applied_at")}
}

// SourceSnapshot is one fetched document, kept for provenance.
type SourceSnapshot struct {
	ent.Schema
}

func (SourceSnapshot) Fields() []ent.Field {
	return []ent.Field{
		field.String("source"),
		field.String("url"),
		field.String("checksum"),
		field.String("storage_path").Default(""),
		field.String("fetched_at"),
		field.Int64("bytes").Default(0),
		field.String("etag").Default(""),
		field.Bool("changed").Default(true),
	}
}

func (SourceSnapshot) Indexes() []ent.Index {
	return []ent.Index{index.Fields("source", "fetched_at")}
}

// SourceState is the adaptive schedule for one source.
type SourceState struct {
	ent.Schema
}

func (SourceState) Fields() []ent.Field {
	return []ent.Field{
		field.String("source").Unique(),
		field.Time("next_check_at").Default(time.Now),
		field.String("last_checked_at").Default(""),
		field.String("last_outcome").Default(""),
		field.Int("interval_seconds").Default(600),
		field.String("reason").Default("idle"),
	}
}
