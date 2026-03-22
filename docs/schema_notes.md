# Schema Notes

## Design Priorities

- small
- efficient
- auditable
- easy to query
- safe for partial data

## Core Principle

We store both:

- what the official source said
- what we extracted from it

That gives us provenance and makes re-parsing possible later.

## Table Overview

### `source_registry`

Registered authoritative sources. A source must exist here before we ingest from it.

### `document_snapshots`

Metadata for fetched or imported official documents. The raw content itself is stored on disk in a compressed snapshot file.

### `teams`, `players`, `team_seasons`, `roster_memberships`

Canonical school, player, and roster structure.

### `games`, `team_game_stats`, `player_game_stats`

Normalized game and box-score facts.

### `availability_reports`

Only for public availability or status notes. This table is intentionally conservative and should not be treated as a nationwide injury feed.

### `derived_feature_snapshots`

Flexible storage for ratings, fatigue, matchup scores, inferred lineup context, and other model-ready features without bloating the core schema.
