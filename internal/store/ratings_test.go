package store

import (
	"encoding/json"
	"math"
	"testing"
)

func TestStrengthFromValues(t *testing.T) {
	values := map[string]any{
		"overall_efficiency":    28.4,
		"opponent_efficiency":   -2.0,
		"sos":                   0.5,
		"last_ten_games_record": "8-2",
	}
	got, ok := strengthFromValues(values)
	if !ok {
		t.Fatal("strengthFromValues returned ok=false")
	}
	want := 30.4 + 3*1.2
	if math.Abs(got-want) > 1e-9 {
		t.Fatalf("strength = %v, want %v", got, want)
	}
}

func TestStrengthFromValuesUsesSOSAndClampsForm(t *testing.T) {
	values := map[string]any{
		"overall_efficiency":    "20",
		"opponent_efficiency":   json.Number("5"),
		"sos":                   1.5,
		"last_ten_games_record": "12-0",
	}
	got, ok := strengthFromValues(values)
	if !ok {
		t.Fatal("strengthFromValues returned ok=false")
	}
	want := 15 + 12 + 5*1.2
	if math.Abs(got-want) > 1e-9 {
		t.Fatalf("strength = %v, want %v", got, want)
	}
}

func TestStrengthFromValuesNeedsBothEfficiencies(t *testing.T) {
	if _, ok := strengthFromValues(map[string]any{"overall_efficiency": 12.0}); ok {
		t.Fatal("missing opponent_efficiency should fail")
	}
	if _, ok := strengthFromValues(map[string]any{"opponent_efficiency": 12.0}); ok {
		t.Fatal("missing overall_efficiency should fail")
	}
}
