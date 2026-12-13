from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .http_client import OfficialHTTPClient
from .parsers import (
    merge_espn_scoreboard_into_ncaa_bracket_payload,
    merge_ncaa_bracket_payloads,
    parse_document_summary,
    parse_json_document,
    parse_official_availability_html,
    parse_team_roster_html,
    summarize_ncaa_scores_bracket,
    summarize_ncaa_team_stats,
)
from .store import OfficialCBBStore, SnapshotRecord, utc_now_iso


@dataclass(slots=True)
class StoredSnapshotResult:
    snapshot: SnapshotRecord
    parsed_summary: dict[str, Any]


class SnapshotIngestionService:
    def __init__(self, store: OfficialCBBStore, http_client: OfficialHTTPClient) -> None:
        self.store = store
        self.http_client = http_client

    def fetch_and_store_snapshot(
        self,
        source_slug: str,
        url: str,
        title: str | None = None,
        season: int | None = None,
        team_id: int | None = None,
        conference_code: str | None = None,
        parser_hint: str | None = None,
        published_at: str | None = None,
    ) -> StoredSnapshotResult:
        fetched = self.http_client.fetch(url)
        parsed_summary = parse_document_summary(fetched.content, fetched.content_type)
        snapshot = self.store.store_snapshot_content(
            source_slug=source_slug,
            url=fetched.url,
            content=fetched.content,
            content_type=fetched.content_type,
            title=title or parsed_summary.get("title"),
            season=season,
            team_id=team_id,
            conference_code=conference_code,
            parser_hint=parser_hint,
            published_at=published_at,
        )
        if parser_hint in {"team_roster_html", "official_notes_html", "ncaa_stats_html"}:
            TeamContextService(self.store).process_snapshot(snapshot.id)
        return StoredSnapshotResult(snapshot=snapshot, parsed_summary=parsed_summary)


class TeamContextService:
    LINEUP_FEATURE_SET = "team_lineup_context"
    RECENT_GAME_WINDOW = 8
    MIN_ROTATION_SAMPLE = 3

    def __init__(self, store: OfficialCBBStore) -> None:
        self.store = store

    def refresh_for_season(self, season: int) -> None:
        snapshots = self.store.list_team_context_snapshots(
            season,
            ["team_roster_html", "official_notes_html", "ncaa_stats_html"],
            limit=1000,
        )
        for row in sorted(snapshots, key=lambda item: int(item["id"])):
            self.process_snapshot(int(row["id"]))
        latest_team_stats: dict[int, dict[str, Any]] = {}
        for row in self.store.list_team_stat_snapshots(season, limit=500):
            team_id = int(row["team_id"])
            current = latest_team_stats.get(team_id)
            as_of_date = str(row["as_of_date"] or utc_now_iso())
            source_basis = (
                [int(row["source_document_id"])]
                if row["source_document_id"] is not None
                else []
            )
            if current is None or as_of_date >= str(current["as_of_date"]):
                latest_team_stats[team_id] = {
                    "as_of_date": as_of_date,
                    "source_basis": source_basis,
                }
        for team_id, payload in sorted(latest_team_stats.items()):
            self._refresh_lineup_context(
                team_id=team_id,
                season=season,
                as_of_date=str(payload["as_of_date"]),
                source_basis=list(payload["source_basis"]),
            )

    def process_snapshot(self, snapshot_id: int) -> None:
        snapshot = self.store.get_document_snapshot(snapshot_id)
        if snapshot is None:
            raise ValueError(f"Snapshot {snapshot_id} was not found.")
        team_id = snapshot["team_id"]
        season = snapshot["season"]
        parser_hint = snapshot["parser_hint"]
        if team_id is None or season is None or parser_hint is None:
            return

        if parser_hint == "team_roster_html":
            self._process_roster_snapshot(snapshot)
        elif parser_hint == "official_notes_html":
            self._process_notes_snapshot(snapshot)
        elif parser_hint == "ncaa_stats_html":
            self.store.upsert_team_season(
                team_id=int(team_id),
                season=int(season),
                ncaa_stats_url=str(snapshot["url"]),
            )
            self._refresh_lineup_context(
                team_id=int(team_id),
                season=int(season),
                as_of_date=str(snapshot["fetched_at"]),
                source_basis=[int(snapshot["id"])],
            )

    def _process_roster_snapshot(self, snapshot: Any) -> None:
        content = self.store.read_document_snapshot_content(int(snapshot["id"]))
        parsed = parse_team_roster_html(content)
        team_id = int(snapshot["team_id"])
        season = int(snapshot["season"])
        team_season_id = self.store.upsert_team_season(
            team_id=team_id,
            season=season,
            head_coach=parsed.get("head_coach"),
            roster_url=str(snapshot["url"]),
        )

        active_player_ids: list[int] = []
        for player in parsed.get("players", []):
            name = str(player.get("name") or "").strip()
            if not name:
                continue
            first_name, last_name = self._split_name(name)
            player_id = self.store.upsert_player(
                full_name=name,
                first_name=first_name,
                last_name=last_name,
                position=player.get("position"),
                class_year=player.get("class_year"),
                hometown=player.get("hometown"),
                active=True,
            )
            self.store.add_roster_member(
                team_season_id=team_season_id,
                player_id=player_id,
                jersey_number=player.get("jersey_number"),
                position=player.get("position"),
                active_on_roster=True,
                ended_on=None,
                source_document_id=int(snapshot["id"]),
            )
            active_player_ids.append(player_id)

        self.store.mark_missing_roster_members_inactive(
            team_season_id,
            active_player_ids,
            source_document_id=int(snapshot["id"]),
        )
        self._refresh_lineup_context(
            team_id=team_id,
            season=season,
            as_of_date=str(snapshot["fetched_at"]),
            source_basis=[int(snapshot["id"])],
        )

    def _process_notes_snapshot(self, snapshot: Any) -> None:
        team_id = int(snapshot["team_id"])
        season = int(snapshot["season"])
        roster_rows = self.store.list_team_roster_members(team_id, season)
        roster_by_name = {
            self._normalize_name(str(row["full_name"])): row
            for row in roster_rows
        }
        if not roster_by_name:
            return

        content = self.store.read_document_snapshot_content(int(snapshot["id"]))
        parsed = parse_official_availability_html(
            content,
            [str(row["full_name"]) for row in roster_rows],
        )
        for report in parsed.get("reports", []):
            player_row = roster_by_name.get(self._normalize_name(str(report["player_name"])))
            if player_row is None:
                continue
            self.store.record_availability(
                player_id=int(player_row["player_id"]),
                team_id=team_id,
                report_date=self._snapshot_report_date(snapshot),
                status=str(report["status"]),
                detail=report.get("detail"),
                expected_minutes=report.get("expected_minutes"),
                confidence=float(report.get("confidence", 0.6)),
                source_document_id=int(snapshot["id"]),
                is_official=True,
            )

        self.store.upsert_team_season(
            team_id=team_id,
            season=season,
            official_notes_url=str(snapshot["url"]),
        )
        self._refresh_lineup_context(
            team_id=team_id,
            season=season,
            as_of_date=str(snapshot["fetched_at"]),
            source_basis=[int(snapshot["id"])],
        )

    def _refresh_lineup_context(
        self,
        *,
        team_id: int,
        season: int,
        as_of_date: str,
        source_basis: list[int] | None = None,
    ) -> None:
        roster_rows = [
            dict(row)
            for row in self.store.list_team_roster_members(team_id, season)
            if bool(row["active_on_roster"])
        ]
        latest_availability = self._latest_availability_by_player(team_id, season)
        recent_games = [
            dict(row)
            for row in self.store.list_recent_team_games(
                team_id,
                season,
                limit=self.RECENT_GAME_WINDOW,
            )
        ]
        recent_game_ids = [int(row["id"]) for row in recent_games]
        recent_player_rows = [
            dict(row)
            for row in self.store.list_player_game_stats_for_team_games(team_id, recent_game_ids)
        ]
        tracked_players = self._tracked_players(
            roster_rows=roster_rows,
            recent_player_rows=recent_player_rows,
            availability_rows=list(latest_availability.values()),
        )
        source_ids = list(source_basis or [])
        for report in latest_availability.values():
            source_document_id = report["source_document_id"]
            if source_document_id is not None:
                source_ids.append(int(source_document_id))

        player_pool_size = len(roster_rows) or len(tracked_players)
        upperclass_base = roster_rows if roster_rows else list(tracked_players.values())
        upperclass_count = sum(
            1
            for row in upperclass_base
            if self._is_upperclass(str(row.get("class_year") or ""))
        )
        upperclass_share = upperclass_count / max(1, player_pool_size)

        recent_game_index = {
            int(row["id"]): index
            for index, row in enumerate(recent_games)
        }
        player_samples_by_id = self._player_samples_by_id(recent_player_rows, recent_game_index)

        unavailable_count = 0
        limited_count = 0
        official_unavailable_count = 0
        official_limited_count = 0
        inferred_unavailable_count = 0
        inferred_limited_count = 0
        official_signal_count = 0
        inferred_signal_count = 0
        players_with_recent_samples = 0
        rotation_players_tracked = 0
        signal_confidence_numerator = 0.0
        signal_confidence_denominator = 0.0
        rating_delta = 0.0
        offense_delta = 0.0
        defense_delta = 0.0
        tempo_delta = 0.0
        experience_penalty = 0.0

        for player_id, row in tracked_players.items():
            samples = player_samples_by_id.get(player_id, [])
            baseline = self._player_baseline(row, samples)
            if samples:
                players_with_recent_samples += 1
            if baseline["rotation_player"]:
                rotation_players_tracked += 1
            signal = self._resolve_player_signal(
                player_row=row,
                samples=samples,
                baseline=baseline,
                recent_game_ids=recent_game_ids,
                recent_game_index=recent_game_index,
                official_report=latest_availability.get(player_id),
            )
            if signal is None:
                continue

            signal_confidence_numerator += signal["confidence"] * signal["weight_base"]
            signal_confidence_denominator += signal["weight_base"]
            if signal["source"] == "official":
                official_signal_count += 1
            else:
                inferred_signal_count += 1

            if signal["status"] == "out":
                unavailable_count += 1
                if signal["source"] == "official":
                    official_unavailable_count += 1
                else:
                    inferred_unavailable_count += 1
            elif signal["status"] == "limited":
                limited_count += 1
                if signal["source"] == "official":
                    official_limited_count += 1
                else:
                    inferred_limited_count += 1
            else:
                continue

            impact_weight = signal["impact_weight"]
            rating_delta -= impact_weight * (0.72 if signal["status"] == "out" else 0.38)
            if self._is_guard(row):
                offense_delta -= impact_weight * (0.48 if signal["status"] == "out" else 0.25)
            else:
                defense_delta -= impact_weight * (0.46 if signal["status"] == "out" else 0.24)
            tempo_delta -= impact_weight * (0.12 if signal["status"] == "out" else 0.07)
            if signal["rotation_player"]:
                experience_penalty += 0.6 * signal["confidence"]

        signal_confidence = (
            signal_confidence_numerator / signal_confidence_denominator
            if signal_confidence_denominator
            else 0.0
        )
        signal_mode = self._signal_mode(
            official_signal_count=official_signal_count,
            inferred_signal_count=inferred_signal_count,
        )
        rating_delta = max(-1.8, min(0.0, rating_delta))
        offense_delta = max(-1.15, min(0.0, offense_delta))
        defense_delta = max(-1.1, min(0.0, defense_delta))
        tempo_delta = max(-0.85, min(0.0, tempo_delta))
        experience_delta = -1 if experience_penalty >= 0.9 else 0

        self.store.record_derived_snapshot(
            entity_type="team",
            entity_id=team_id,
            season=season,
            as_of_date=as_of_date or utc_now_iso(),
            feature_set=self.LINEUP_FEATURE_SET,
            values={
                "roster_size": player_pool_size,
                "available_players": max(player_pool_size - unavailable_count, 0),
                "unavailable_players": unavailable_count,
                "limited_players": limited_count,
                "upperclass_share": round(upperclass_share, 4),
                "rating_delta": round(rating_delta, 4),
                "offense_delta": round(offense_delta, 4),
                "defense_delta": round(defense_delta, 4),
                "tempo_delta": round(tempo_delta, 4),
                "experience_delta": experience_delta,
                "signal_mode": signal_mode,
                "signal_confidence": round(signal_confidence, 4),
                "recent_games_considered": len(recent_games),
                "players_with_recent_samples": players_with_recent_samples,
                "rotation_players_tracked": rotation_players_tracked,
                "official_signal_count": official_signal_count,
                "inferred_signal_count": inferred_signal_count,
                "official_unavailable_players": official_unavailable_count,
                "official_limited_players": official_limited_count,
                "inferred_unavailable_players": inferred_unavailable_count,
                "inferred_limited_players": inferred_limited_count,
            },
            source_basis=sorted(set(source_ids)),
        )

    def _latest_availability_by_player(self, team_id: int, season: int) -> dict[int, Any]:
        latest_availability: dict[int, Any] = {}
        for row in self.store.list_team_availability_reports(team_id, season):
            player_id = int(row["player_id"])
            if player_id not in latest_availability:
                latest_availability[player_id] = row
        return latest_availability

    def _tracked_players(
        self,
        *,
        roster_rows: list[dict[str, Any]],
        recent_player_rows: list[dict[str, Any]],
        availability_rows: list[Any],
    ) -> dict[int, dict[str, Any]]:
        tracked: dict[int, dict[str, Any]] = {
            int(row["player_id"]): dict(row)
            for row in roster_rows
        }
        for row in recent_player_rows:
            player_id = int(row["player_id"])
            tracked.setdefault(
                player_id,
                {
                    "player_id": player_id,
                    "full_name": str(row.get("full_name") or ""),
                    "position": row.get("position"),
                    "player_position": row.get("position"),
                    "class_year": row.get("class_year"),
                    "active_on_roster": True,
                },
            )
        for row in availability_rows:
            player_id = int(row["player_id"])
            tracked.setdefault(
                player_id,
                {
                    "player_id": player_id,
                    "full_name": str(row["full_name"]),
                    "position": row["position"],
                    "player_position": row["position"],
                    "class_year": row["class_year"],
                    "active_on_roster": True,
                },
            )
        return tracked

    def _player_samples_by_id(
        self,
        recent_player_rows: list[dict[str, Any]],
        recent_game_index: dict[int, int],
    ) -> dict[int, list[dict[str, Any]]]:
        samples_by_id: dict[int, list[dict[str, Any]]] = {}
        for row in recent_player_rows:
            samples_by_id.setdefault(int(row["player_id"]), []).append(row)
        for rows in samples_by_id.values():
            rows.sort(key=lambda item: recent_game_index.get(int(item["game_id"]), 999))
        return samples_by_id

    def _player_baseline(
        self,
        row: dict[str, Any],
        samples: list[dict[str, Any]],
    ) -> dict[str, Any]:
        minute_samples = [
            self._minutes_played(sample)
            for sample in samples
            if self._minutes_played(sample) > 0 or bool(sample.get("started"))
        ]
        reference_samples = minute_samples[1:5] if len(minute_samples) > 1 else minute_samples[:]
        baseline_minutes = (
            sum(reference_samples) / len(reference_samples)
            if reference_samples
            else (sum(minute_samples) / len(minute_samples) if minute_samples else 0.0)
        )
        starter_count = sum(1 for sample in samples[:4] if bool(sample.get("started")))
        rotation_player = (
            len(samples) >= self.MIN_ROTATION_SAMPLE
            and (baseline_minutes >= 12.0 or starter_count >= 2)
        )
        weight_base = self._player_weight(row)
        weight_base += min(0.9, baseline_minutes / 26.0) if baseline_minutes > 0 else 0.0
        weight_base += min(0.24, starter_count * 0.06)
        return {
            "baseline_minutes": baseline_minutes,
            "rotation_player": rotation_player,
            "starter_count": starter_count,
            "sample_size": len(samples),
            "weight_base": weight_base,
        }

    def _resolve_player_signal(
        self,
        *,
        player_row: dict[str, Any],
        samples: list[dict[str, Any]],
        baseline: dict[str, Any],
        recent_game_ids: list[int],
        recent_game_index: dict[int, int],
        official_report: Any | None,
    ) -> dict[str, Any] | None:
        if official_report is not None:
            status = self._signal_status(str(official_report["status"]))
            if status is not None:
                confidence = self._safe_float(
                    official_report["confidence"],
                    0.82 if bool(official_report["is_official"]) else 0.65,
                )
                confidence = max(
                    0.78 if bool(official_report["is_official"]) else 0.55,
                    min(1.0, confidence),
                )
                source_scale = 1.0 if bool(official_report["is_official"]) else 0.75
                return {
                    "status": status,
                    "source": "official" if bool(official_report["is_official"]) else "inferred",
                    "confidence": confidence,
                    "rotation_player": bool(baseline["rotation_player"]),
                    "weight_base": float(baseline["weight_base"]),
                    "impact_weight": float(baseline["weight_base"]) * confidence * source_scale,
                }

        if not recent_game_ids or not samples or not baseline["rotation_player"]:
            return None

        sample_by_game = {int(sample["game_id"]): sample for sample in samples}
        latest_game_id = recent_game_ids[0]
        latest_sample = sample_by_game.get(latest_game_id)
        latest_minutes = self._minutes_played(latest_sample)
        latest_status = self._signal_status(
            str(latest_sample.get("availability_status") or "")
        ) if latest_sample is not None else None
        baseline_minutes = float(baseline["baseline_minutes"])
        weight_base = float(baseline["weight_base"])
        starter_count = int(baseline["starter_count"])

        if latest_status is not None:
            confidence = 0.58 if latest_status == "out" else 0.5
            source_scale = 0.7 if latest_status == "out" else 0.55
            return {
                "status": latest_status,
                "source": "inferred",
                "confidence": confidence,
                "rotation_player": True,
                "weight_base": weight_base,
                "impact_weight": weight_base * confidence * source_scale,
            }

        most_recent_sample = samples[0]
        missed_recent_games = recent_game_index.get(
            int(most_recent_sample["game_id"]),
            len(recent_game_ids),
        )
        recent_minutes = [
            self._minutes_played(sample_by_game[game_id])
            for game_id in recent_game_ids[:2]
            if game_id in sample_by_game
        ]
        recent_average = (
            sum(recent_minutes) / len(recent_minutes)
            if recent_minutes
            else 0.0
        )

        if missed_recent_games >= 2 and baseline_minutes >= 16.0:
            confidence = min(
                0.68,
                0.32 + (missed_recent_games * 0.09) + min(0.15, baseline_minutes / 80.0),
            )
            return {
                "status": "out",
                "source": "inferred",
                "confidence": confidence,
                "rotation_player": True,
                "weight_base": weight_base,
                "impact_weight": weight_base * confidence * 0.72,
            }

        if latest_sample is None:
            if starter_count >= 2 and baseline_minutes >= 22.0:
                confidence = 0.38
                return {
                    "status": "limited",
                    "source": "inferred",
                    "confidence": confidence,
                    "rotation_player": True,
                    "weight_base": weight_base,
                    "impact_weight": weight_base * confidence * 0.55,
                }
            return None

        if latest_minutes <= 2.0 and baseline_minutes >= 20.0:
            confidence = min(
                0.6,
                0.34 + min(0.18, max(baseline_minutes - latest_minutes, 0.0) / 60.0),
            )
            return {
                "status": "out",
                "source": "inferred",
                "confidence": confidence,
                "rotation_player": True,
                "weight_base": weight_base,
                "impact_weight": weight_base * confidence * 0.68,
            }

        if latest_minutes <= max(8.0, baseline_minutes * 0.45):
            confidence = min(
                0.58,
                0.26 + min(0.18, max(baseline_minutes - latest_minutes, 0.0) / 45.0),
            )
            if recent_average and recent_average <= baseline_minutes * 0.5:
                confidence = min(0.62, confidence + 0.06)
            return {
                "status": "limited",
                "source": "inferred",
                "confidence": confidence,
                "rotation_player": True,
                "weight_base": weight_base,
                "impact_weight": weight_base * confidence * 0.55,
            }

        return None

    def _signal_mode(
        self,
        *,
        official_signal_count: int,
        inferred_signal_count: int,
    ) -> str:
        if official_signal_count and inferred_signal_count:
            return "mixed"
        if official_signal_count:
            return "official"
        if inferred_signal_count:
            return "inferred"
        return "neutral"

    def _split_name(self, full_name: str) -> tuple[str | None, str | None]:
        parts = [part for part in full_name.strip().split() if part]
        if not parts:
            return None, None
        if len(parts) == 1:
            return parts[0], None
        return parts[0], " ".join(parts[1:])

    def _snapshot_report_date(self, snapshot: Any) -> str:
        value = snapshot["published_at"] or snapshot["fetched_at"]
        text = str(value)
        return text.split("T", 1)[0].split(" ", 1)[0]

    def _normalize_name(self, value: str) -> str:
        return " ".join(
            "".join(char.lower() if char.isalnum() else " " for char in value).split()
        )

    def _safe_float(self, value: Any, default: float) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    def _minutes_played(self, row: dict[str, Any] | None) -> float:
        if row is None:
            return 0.0
        value = row.get("minutes")
        if value in (None, ""):
            return 0.0
        text = str(value).strip()
        if not text:
            return 0.0
        if ":" in text:
            minutes_text, seconds_text = text.split(":", 1)
            try:
                return float(minutes_text) + (float(seconds_text) / 60.0)
            except ValueError:
                return 0.0
        try:
            return float(text)
        except ValueError:
            return 0.0

    def _signal_status(self, status: str) -> str | None:
        normalized = status.strip().lower()
        if normalized in {"out", "suspended", "ineligible"}:
            return "out"
        if normalized == "limited":
            return "limited"
        return None

    def _is_guard(self, row: Any) -> bool:
        if isinstance(row, dict):
            position = str(row.get("position") or row.get("player_position") or "").upper()
        else:
            position = str(row["position"] or row["player_position"] or "").upper()
        return "G" in position

    def _is_upperclass(self, class_year: str) -> bool:
        normalized = class_year.strip().upper()
        return normalized in {"JR", "SR", "GR", "GRAD", "GRADUATE", "SENIOR", "JUNIOR"}

    def _player_weight(self, row: Any) -> float:
        if isinstance(row, dict):
            class_year = str(row.get("class_year") or "").upper()
            position = str(row.get("position") or row.get("player_position") or "").upper()
        else:
            class_year = str(row["class_year"] or "").upper()
            position = str(row["position"] or row["player_position"] or "").upper()
        weight = 1.0
        if class_year in {"JR", "JUNIOR"}:
            weight += 0.15
        elif class_year in {"SR", "SENIOR", "GR", "GRAD", "GRADUATE"}:
            weight += 0.3
        if "G" in position:
            weight += 0.08
        elif any(token in position for token in ("F", "C")):
            weight += 0.05
        return weight


@dataclass(slots=True)
class TournamentSyncResult:
    season: int
    ncaa_season_year: int
    tournament_id: int
    bracket_snapshot: SnapshotRecord
    team_stats_snapshot: SnapshotRecord
    bracket_summary: dict[str, Any]
    team_stats_summary: dict[str, Any]


@dataclass(slots=True)
class SourceCoverageTeamReadiness:
    team_id: int
    display_name: str
    team_stats_present: bool
    lineup_context_present: bool


@dataclass(slots=True)
class SourceCoverageReadinessSummary:
    season: int
    total_teams: int
    registered_sources: list[str]
    missing_sources: list[str]
    configured_watch_count: int
    required_watch_count: int
    missing_watch_labels: list[str]
    teams_with_team_stats: int
    teams_with_lineup_context: int
    ready: bool
    missing_teams: list[SourceCoverageTeamReadiness]


class SourceCoverageReadinessService:
    REQUIRED_SOURCE_SLUGS = ("ncaa", "espn")
    REQUIRED_WATCHES = (
        ("ncaa", "scoreboard", "ncaa:scoreboard"),
        ("ncaa", "stats", "ncaa:stats"),
        ("ncaa", "standings", "ncaa:standings"),
        ("ncaa", "rankings", "ncaa:rankings"),
        ("espn", "scoreboard_api", "espn:scoreboard_api"),
        ("espn", "teams_api", "espn:teams_api"),
        ("espn", "rankings_api", "espn:rankings_api"),
        ("espn", "news_api", "espn:news_api"),
    )

    def __init__(self, store: OfficialCBBStore) -> None:
        self.store = store

    def summarize(self, season: int) -> SourceCoverageReadinessSummary:
        registered_sources = sorted(
            str(row["slug"])
            for row in self.store.list_sources()
        )
        registered_source_set = set(registered_sources)
        missing_sources = [
            slug for slug in self.REQUIRED_SOURCE_SLUGS if slug not in registered_source_set
        ]

        active_watches = self.store.list_source_watches(active_only=True, limit=2000)
        configured_watch_keys = {
            (str(row["source_slug"]), str(row["watch_type"]))
            for row in active_watches
        }
        missing_watch_labels = [
            label
            for source_slug, watch_type, label in self.REQUIRED_WATCHES
            if (source_slug, watch_type) not in configured_watch_keys
        ]

        team_rows: dict[int, dict[str, Any]] = {}
        team_stat_team_ids = set()
        for row in self.store.list_team_stat_snapshots(season, limit=500):
            team_id = int(row["team_id"])
            team_stat_team_ids.add(team_id)
            team_rows[team_id] = {
                "team_id": team_id,
                "display_name": str(row["display_name"]),
            }

        for row in self.store.list_team_seasons(season=season, limit=1000):
            team_id = int(row["team_id"])
            team_rows.setdefault(
                team_id,
                {
                    "team_id": team_id,
                    "display_name": str(row["display_name"]),
                },
            )

        lineup_context_team_ids = {
            int(row["entity_id"])
            for row in self.store.list_latest_derived_feature_snapshots(
                season,
                TeamContextService.LINEUP_FEATURE_SET,
                entity_type="team",
            )
        }

        readiness_rows: list[SourceCoverageTeamReadiness] = []
        for team_id, team_row in sorted(
            team_rows.items(),
            key=lambda item: str(item[1]["display_name"]),
        ):
            readiness_rows.append(
                SourceCoverageTeamReadiness(
                    team_id=team_id,
                    display_name=str(team_row["display_name"]),
                    team_stats_present=team_id in team_stat_team_ids,
                    lineup_context_present=team_id in lineup_context_team_ids,
                )
            )

        missing_teams = [
            row
            for row in readiness_rows
            if not (row.team_stats_present and row.lineup_context_present)
        ]
        return SourceCoverageReadinessSummary(
            season=season,
            total_teams=len(readiness_rows),
            registered_sources=registered_sources,
            missing_sources=missing_sources,
            configured_watch_count=len(self.REQUIRED_WATCHES) - len(missing_watch_labels),
            required_watch_count=len(self.REQUIRED_WATCHES),
            missing_watch_labels=missing_watch_labels,
            teams_with_team_stats=sum(1 for row in readiness_rows if row.team_stats_present),
            teams_with_lineup_context=sum(
                1 for row in readiness_rows if row.lineup_context_present
            ),
            ready=(
                bool(readiness_rows)
                and not missing_sources
                and not missing_watch_labels
                and not missing_teams
            ),
            missing_teams=missing_teams,
        )


class NCAATournamentIngestionService:
    SCORES_BRACKET_URL = "https://sdataprod.ncaa.com/"
    TEAM_STATS_URL_TEMPLATE = "https://data.ncaa.com/prod/mml/{season}/mobile/bracket_iq/ncaa_team_stats.json"
    ESPN_SCOREBOARD_URL = (
        "https://site.api.espn.com/apis/site/v2/sports/basketball/"
        "mens-college-basketball/scoreboard"
    )
    SCORES_BRACKET_SHA = "e5746c1f7317fbbb07928dee293eb92e7fa30cc349e5ed0c20e45fa94aacc22e"
    OFFICIAL_BRACKET_SHA = "58cd1e8be6f2902dd6d7fed23392b885c7349ea6ff04b740f95cfe8f8c226595"
    WEB_HEADERS = {
        "Accept": "*/*",
        "Origin": "https://www.ncaa.com",
        "Referer": "https://www.ncaa.com/",
    }

    def __init__(self, store: OfficialCBBStore, http_client: OfficialHTTPClient) -> None:
        self.store = store
        self.http_client = http_client

    def sync_tournament(
        self,
        season: int,
        ncaa_season_year: int | None = None,
    ) -> TournamentSyncResult:
        resolved_ncaa_season_year = ncaa_season_year or season - 1
        official_bracket_fetch = self.http_client.fetch(
            self.SCORES_BRACKET_URL,
            params={
                "operationName": "official_bracket_web",
                "variables": json.dumps(
                    {"seasonYear": resolved_ncaa_season_year},
                    separators=(",", ":"),
                ),
                "extensions": json.dumps(
                    {
                        "persistedQuery": {
                            "version": 1,
                            "sha256Hash": self.OFFICIAL_BRACKET_SHA,
                        }
                    },
                    separators=(",", ":"),
                ),
            },
            headers=self.WEB_HEADERS,
            follow_redirects=False,
        )
        official_bracket_payload = parse_json_document(official_bracket_fetch.content)
        self.store.store_snapshot_content(
            source_slug="ncaa",
            url=official_bracket_fetch.url,
            content=official_bracket_fetch.content,
            content_type=official_bracket_fetch.content_type,
            title=f"Official NCAA bracket structure feed ({season})",
            season=season,
            parser_hint="ncaa_official_bracket_json",
        )

        bracket_fetch = self.http_client.fetch(
            self.SCORES_BRACKET_URL,
            params={
                "operationName": "scores_bracket_web",
                "variables": json.dumps(
                    {"seasonYear": resolved_ncaa_season_year},
                    separators=(",", ":"),
                ),
                "extensions": json.dumps(
                    {
                        "persistedQuery": {
                            "version": 1,
                            "sha256Hash": self.SCORES_BRACKET_SHA,
                        }
                    },
                    separators=(",", ":"),
                ),
            },
            headers=self.WEB_HEADERS,
            follow_redirects=False,
        )
        bracket_payload = merge_ncaa_bracket_payloads(
            parse_json_document(bracket_fetch.content),
            official_bracket_payload,
        )
        espn_payloads: list[dict[str, Any]] = []
        for params in self._espn_scoreboard_requests(bracket_payload):
            try:
                espn_scoreboard_fetch = self.http_client.fetch(
                    self.ESPN_SCOREBOARD_URL,
                    params=params,
                    follow_redirects=False,
                )
                espn_payloads.append(parse_json_document(espn_scoreboard_fetch.content))
            except Exception:
                # Keep the official NCAA bracket sync resilient if ESPN is unavailable.
                continue
        for espn_payload in espn_payloads:
            bracket_payload = merge_espn_scoreboard_into_ncaa_bracket_payload(
                bracket_payload,
                espn_payload,
            )
        bracket_summary = summarize_ncaa_scores_bracket(bracket_payload)
        bracket_snapshot = self.store.store_snapshot_content(
            source_slug="ncaa",
            url=bracket_fetch.url,
            content=bracket_fetch.content,
            content_type=bracket_fetch.content_type,
            title=f"Official NCAA scores bracket feed ({season})",
            season=season,
            parser_hint="ncaa_scores_bracket_json",
        )
        tournament_id = self.store.replace_tournament_bracket(
            season=season,
            ncaa_season_year=resolved_ncaa_season_year,
            payload=bracket_payload,
            source_document_id=bracket_snapshot.id,
            official_bracket_url=bracket_fetch.url,
        )

        team_stats_fetch = self.http_client.fetch(
            self.TEAM_STATS_URL_TEMPLATE.format(season=season),
            follow_redirects=False,
        )
        team_stats_payload = parse_json_document(team_stats_fetch.content)
        team_stats_summary = summarize_ncaa_team_stats(team_stats_payload)
        team_stats_snapshot = self.store.store_snapshot_content(
            source_slug="ncaa",
            url=team_stats_fetch.url,
            content=team_stats_fetch.content,
            content_type=team_stats_fetch.content_type,
            title=f"Official NCAA tournament team stats ({season})",
            season=season,
            parser_hint="ncaa_tournament_team_stats_json",
        )
        self.store.replace_tournament_team_stats(
            season=season,
            payload=team_stats_payload,
            source_document_id=team_stats_snapshot.id,
            team_stats_url=team_stats_fetch.url,
        )
        TeamContextService(self.store).refresh_for_season(season)

        return TournamentSyncResult(
            season=season,
            ncaa_season_year=resolved_ncaa_season_year,
            tournament_id=tournament_id,
            bracket_snapshot=bracket_snapshot,
            team_stats_snapshot=team_stats_snapshot,
            bracket_summary=bracket_summary,
            team_stats_summary=team_stats_summary,
        )

    def _espn_scoreboard_requests(
        self,
        bracket_payload: dict[str, Any],
    ) -> list[dict[str, str] | None]:
        requests: list[dict[str, str] | None] = [None]
        seen_dates: set[str] = set()
        contests = bracket_payload.get("data", {}).get("mmlContests", [])
        if not isinstance(contests, list):
            return requests
        for contest in contests:
            start_date = contest.get("startDate")
            if not isinstance(start_date, str):
                continue
            date_key = self._espn_scoreboard_date_key(start_date)
            if date_key is None or date_key in seen_dates:
                continue
            seen_dates.add(date_key)
            requests.append({"dates": date_key})
        return requests

    @staticmethod
    def _espn_scoreboard_date_key(value: str) -> str | None:
        try:
            parsed = datetime.strptime(value.strip(), "%m/%d/%Y")
        except ValueError:
            return None
        return parsed.strftime("%Y%m%d")
