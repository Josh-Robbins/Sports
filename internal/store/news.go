package store

import (
	"context"
	"encoding/json"
	"fmt"
	"time"

	"github.com/covalentdesigns/ncaa-live/internal/ent"
	"github.com/covalentdesigns/ncaa-live/internal/ent/newsitem"

	livev1 "github.com/covalentdesigns/ncaa-live/gen/go/live/v1"
)

// newsPayload is the worker contract for one news snapshot.
type newsPayload struct {
	SchemaVersion int         `json:"schema_version"`
	Kind          string      `json:"kind"`
	Season        int         `json:"season"`
	GeneratedAt   string      `json:"generated_at"`
	Items         []newsEntry `json:"items"`
}

type newsEntry struct {
	ID             string   `json:"id"`
	Headline       string   `json:"headline"`
	Summary        string   `json:"summary"`
	URL            string   `json:"url"`
	Source         string   `json:"source"`
	PublishedAt    string   `json:"published_at"`
	Teams          []string `json:"teams"`
	Sentiment      float64  `json:"sentiment"`
	SentimentLabel string   `json:"sentiment_label"`
}

// applyNews replaces the season's news list with the worker snapshot. The feed
// is a snapshot, so a replace is simpler than a per-item merge and cannot leave
// stale headlines behind.
func (s *Store) applyNews(ctx context.Context, out *ent.ModelOutput) error {
	var payload newsPayload
	if err := json.Unmarshal([]byte(out.PayloadJSON), &payload); err != nil {
		return s.failOutput(ctx, out, fmt.Errorf("decode news payload: %w", err))
	}
	if payload.Season <= 0 {
		return s.failOutput(ctx, out, fmt.Errorf("news payload has no season"))
	}
	if len(payload.Items) == 0 {
		return s.failOutput(ctx, out, fmt.Errorf("news payload has no items"))
	}
	if len(payload.Items) > 100 {
		payload.Items = payload.Items[:100]
	}

	seen := map[string]bool{}
	for _, item := range payload.Items {
		if item.ID == "" || item.Headline == "" {
			return s.failOutput(ctx, out, fmt.Errorf("news item needs an id and a headline"))
		}
		if seen[item.ID] {
			return s.failOutput(ctx, out, fmt.Errorf("duplicate news id %q", item.ID))
		}
		seen[item.ID] = true
		if item.Sentiment < -1 || item.Sentiment > 1 {
			return s.failOutput(ctx, out, fmt.Errorf("news item %q sentiment is outside -1..1", item.ID))
		}
	}

	tx, err := s.Client.Tx(ctx)
	if err != nil {
		return err
	}

	if _, err := tx.NewsItem.Delete().
		Where(newsitem.SeasonEQ(payload.Season)).
		Exec(ctx); err != nil {
		_ = tx.Rollback()
		return err
	}

	now := time.Now().UTC()
	for _, item := range payload.Items {
		if item.Source == "" {
			item.Source = "espn"
		}
		if item.SentimentLabel == "" {
			item.SentimentLabel = "neutral"
		}
		teams := item.Teams
		if teams == nil {
			teams = []string{}
		}
		encodedTeams, _ := json.Marshal(teams)
		if _, err := tx.NewsItem.Create().
			SetSeason(payload.Season).
			SetExternalID(item.ID).
			SetHeadline(item.Headline).
			SetSummary(item.Summary).
			SetURL(item.URL).
			SetSource(item.Source).
			SetPublishedAt(item.PublishedAt).
			SetTeamsJSON(string(encodedTeams)).
			SetSentiment(item.Sentiment).
			SetSentimentLabel(item.SentimentLabel).
			SetFetchedAt(now).
			Save(ctx); err != nil {
			_ = tx.Rollback()
			return err
		}
	}

	if err := tx.Commit(); err != nil {
		return err
	}

	if _, err := s.Client.ModelOutput.UpdateOneID(out.ID).
		SetAppliedAt(time.Now()).
		Save(ctx); err != nil {
		return err
	}
	return nil
}

// News returns the newest headlines for the season.
func (s *Store) News(ctx context.Context, requested, limit int) (*livev1.GetNewsResponse, error) {
	season, err := s.resolveSeason(ctx, requested)
	if err != nil {
		return nil, err
	}
	if limit <= 0 {
		limit = 40
	}
	if limit > 100 {
		limit = 100
	}

	rows, err := s.Client.NewsItem.Query().
		Where(newsitem.SeasonEQ(season)).
		Order(ent.Desc(newsitem.FieldPublishedAt), ent.Desc(newsitem.FieldID)).
		Limit(limit).
		All(ctx)
	if err != nil {
		return nil, err
	}

	out := &livev1.GetNewsResponse{Season: int32(season)}
	for _, row := range rows {
		item := &livev1.NewsItem{
			Id:             row.ExternalID,
			Headline:       row.Headline,
			Summary:        row.Summary,
			Url:            row.URL,
			Source:         row.Source,
			PublishedAt:    row.PublishedAt,
			Sentiment:      row.Sentiment,
			SentimentLabel: row.SentimentLabel,
		}
		_ = json.Unmarshal([]byte(row.TeamsJSON), &item.Teams)
		if item.Teams == nil {
			item.Teams = []string{}
		}
		out.Items = append(out.Items, item)
		if out.LastUpdated == "" {
			out.LastUpdated = row.FetchedAt.UTC().Format(time.RFC3339)
		}
	}
	return out, nil
}
