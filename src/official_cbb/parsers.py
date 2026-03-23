from __future__ import annotations

import copy
import json
import re
from datetime import datetime
from typing import Any

from selectolax.parser import HTMLParser


def parse_document_summary(content: bytes, content_type: str) -> dict[str, Any]:
    if content_type != "text/html":
        return {}

    html = content.decode("utf-8", errors="ignore")
    parser = HTMLParser(html)

    title_node = parser.css_first("title")
    heading_nodes = parser.css("h1, h2")
    title = title_node.text(strip=True) if title_node else None
    headings = [node.text(strip=True) for node in heading_nodes[:5] if node.text(strip=True)]

    return {
        "title": title,
        "headings": headings,
        "heading_count": len(headings),
    }


def parse_json_document(content: bytes) -> dict[str, Any]:
    payload = json.loads(content.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Expected a JSON object at the document root.")
    return payload


def summarize_ncaa_scores_bracket(payload: dict[str, Any]) -> dict[str, Any]:
    data = payload.get("data", {})
    contests = data.get("mmlContests", [])
    tournament = data.get("mmlTournament", {})
    if not isinstance(contests, list):
        raise ValueError("Expected 'data.mmlContests' to be a list.")
    if isinstance(tournament, list):
        tournament = tournament[0] if tournament else {}
    if tournament and not isinstance(tournament, dict):
        raise ValueError("Expected 'data.mmlTournament' to be an object or a one-item list.")

    rounds = tournament.get("rounds", []) if isinstance(tournament, dict) else []
    regions = tournament.get("regions", []) if isinstance(tournament, dict) else []
    region_count = len(regions) if isinstance(regions, list) else 0
    if not region_count:
        region_positions = {
            str((contest.get("region") or {}).get("position", "")).strip()
            for contest in contests
            if contest.get("region")
        }
        region_count = len({position for position in region_positions if position})
    return {
        "contest_count": len(contests),
        "round_count": len(rounds) if isinstance(rounds, list) else 0,
        "region_count": region_count,
    }


def summarize_ncaa_team_stats(payload: dict[str, Any]) -> dict[str, Any]:
    teams = payload.get("tournamentTeams", [])
    if not isinstance(teams, list):
        raise ValueError("Expected 'tournamentTeams' to be a list.")
    return {
        "team_count": len(teams),
        "last_updated": payload.get("lastUpdated"),
    }


def merge_ncaa_bracket_payloads(
    scores_payload: dict[str, Any],
    official_payload: dict[str, Any],
) -> dict[str, Any]:
    merged = copy.deepcopy(scores_payload)
    merged_data = merged.setdefault("data", {})
    merged_contests = merged_data.get("mmlContests", [])
    official_contests = official_payload.get("data", {}).get("mmlContests", [])
    if not isinstance(merged_contests, list):
        raise ValueError("Expected 'data.mmlContests' in scores payload to be a list.")
    if not isinstance(official_contests, list):
        raise ValueError("Expected 'data.mmlContests' in official payload to be a list.")

    official_by_bracket_id = {
        contest.get("bracketId"): contest
        for contest in official_contests
        if contest.get("bracketId") is not None
    }
    for contest in merged_contests:
        bracket_id = contest.get("bracketId")
        official_contest = official_by_bracket_id.get(bracket_id)
        if not official_contest:
            continue
        if not contest.get("region") and official_contest.get("region"):
            contest["region"] = official_contest["region"]
        if not contest.get("round") and official_contest.get("round"):
            contest["round"] = official_contest["round"]
        if not contest.get("broadcaster") and official_contest.get("broadcaster"):
            contest["broadcaster"] = official_contest["broadcaster"]
        if not contest.get("teams") and official_contest.get("teams"):
            contest["teams"] = official_contest["teams"]
    return merged


def merge_espn_scoreboard_into_ncaa_bracket_payload(
    bracket_payload: dict[str, Any],
    espn_payload: dict[str, Any],
) -> dict[str, Any]:
    merged = copy.deepcopy(bracket_payload)
    contests = merged.get("data", {}).get("mmlContests", [])
    events = espn_payload.get("events", [])
    if not isinstance(contests, list):
        raise ValueError("Expected 'data.mmlContests' in bracket payload to be a list.")
    if not isinstance(events, list):
        raise ValueError("Expected 'events' in ESPN payload to be a list.")

    unmatched_events = list(events)
    for contest in contests:
        matched_event: dict[str, Any] | None = None
        mapped_competitors: list[dict[str, Any]] | None = None

        for event in unmatched_events:
            competitors = _aligned_espn_competitors(contest, event)
            if competitors is None:
                continue
            matched_event = event
            mapped_competitors = competitors
            break

        if matched_event is None or mapped_competitors is None:
            continue

        _overlay_espn_event_on_contest(contest, matched_event, mapped_competitors)
        unmatched_events.remove(matched_event)

    return merged


def parse_team_roster_html(content: bytes) -> dict[str, Any]:
    html = content.decode("utf-8", errors="ignore")
    parser = HTMLParser(html)
    coach = None
    body_text = parser.body.text(separator=" ", strip=True) if parser.body else ""
    coach_match = re.search(
        r"head coach[:\s]+([A-Z][A-Za-z.\-']+(?:\s+[A-Z][A-Za-z.\-']+){0,3})",
        body_text,
        re.IGNORECASE,
    )
    if coach_match:
        coach = coach_match.group(1).strip()

    players: list[dict[str, Any]] = []
    for table in parser.css("table"):
        rows = table.css("tr")
        if len(rows) < 2:
            continue
        header_cells = rows[0].css("th, td")
        headers = [_normalize_header(cell.text(strip=True)) for cell in header_cells]
        if "name" not in headers:
            continue
        name_index = headers.index("name")
        jersey_index = _header_index(headers, {"#", "no", "jersey", "number"})
        position_index = _header_index(headers, {"pos", "position"})
        class_index = _header_index(headers, {"cl", "class", "year"})
        hometown_index = _header_index(headers, {"hometown", "home"})

        for row in rows[1:]:
            cells = row.css("td")
            if len(cells) <= name_index:
                continue
            texts = [cell.text(strip=True) for cell in cells]
            name = texts[name_index].strip()
            if not _looks_like_player_name(name):
                continue
            players.append(
                {
                    "name": name,
                    "jersey_number": (
                        texts[jersey_index].strip()
                        if jersey_index is not None and jersey_index < len(texts)
                        else None
                    ),
                    "position": (
                        texts[position_index].strip()
                        if position_index is not None and position_index < len(texts)
                        else None
                    ),
                    "class_year": (
                        texts[class_index].strip()
                        if class_index is not None and class_index < len(texts)
                        else None
                    ),
                    "hometown": (
                        texts[hometown_index].strip()
                        if hometown_index is not None and hometown_index < len(texts)
                        else None
                    ),
                }
            )
        if players:
            break

    return {
        "head_coach": coach,
        "players": players,
    }


def parse_official_availability_html(
    content: bytes,
    known_players: list[str],
) -> dict[str, Any]:
    html = content.decode("utf-8", errors="ignore")
    parser = HTMLParser(html)
    lines = _extract_availability_lines(parser)
    normalized_players = [(player, _normalize_name(player)) for player in known_players]
    reports: list[dict[str, Any]] = []

    for raw_line in lines:
        normalized_line = _normalize_name(raw_line)
        status = _status_from_line(normalized_line)
        if status is None:
            continue
        matched_player = None
        for player_name, normalized_player in normalized_players:
            if normalized_player and normalized_player in normalized_line:
                matched_player = player_name
                break
        if matched_player is None:
            continue
        reports.append(
            {
                "player_name": matched_player,
                "status": status,
                "detail": raw_line.strip(),
                "expected_minutes": _extract_expected_minutes(raw_line),
                "confidence": _confidence_for_status(status, raw_line),
            }
        )

    return {"reports": reports}


def _aligned_espn_competitors(
    contest: dict[str, Any],
    event: dict[str, Any],
) -> list[dict[str, Any]] | None:
    contest_teams = contest.get("teams", [])
    competitions = event.get("competitions", [])
    if not isinstance(contest_teams, list) or len(contest_teams) < 2:
        return None
    if not isinstance(competitions, list) or not competitions:
        return None

    competitors = competitions[0].get("competitors", [])
    if not isinstance(competitors, list) or len(competitors) < 2:
        return None

    contest_team_keys = [_team_name_keys(team) for team in contest_teams[:2]]
    competitor_keys = [
        _team_name_keys(competitor.get("team", {}))
        for competitor in competitors[:2]
    ]

    if _team_sets_match(contest_team_keys, competitor_keys):
        return competitors[:2]
    if _team_sets_match(contest_team_keys, [competitor_keys[1], competitor_keys[0]]):
        return [competitors[1], competitors[0]]
    return None


def _overlay_espn_event_on_contest(
    contest: dict[str, Any],
    event: dict[str, Any],
    competitors: list[dict[str, Any]],
) -> None:
    status = event.get("status", {})
    status_type = status.get("type", {}) if isinstance(status, dict) else {}
    state = str(status_type.get("state") or "").strip().lower()

    contest["gameState"] = _espn_game_state(state, contest.get("gameState"))
    contest["gameStateCode"] = _espn_game_state_code(state, contest.get("gameStateCode"))
    contest["gamestateDisplay"] = _espn_gamestate_display(status, status_type, contest)
    contest["statusCodeDisplay"] = _espn_status_display(state, contest.get("statusCodeDisplay"))

    if state == "post":
        contest["currentPeriod"] = "FINAL"
        contest["contestClock"] = ""
    else:
        display_clock = (
            str(status.get("displayClock") or "").strip()
            if isinstance(status, dict)
            else ""
        )
        contest["currentPeriod"] = contest.get("currentPeriod")
        contest["contestClock"] = display_clock or contest.get("contestClock")
    contest["period"] = status.get("period") if isinstance(status, dict) else contest.get("period")

    if not contest.get("startTimeEpoch"):
        event_date = event.get("date")
        if isinstance(event_date, str):
            epoch = _iso_datetime_to_epoch(event_date)
            if epoch is not None:
                contest["startTimeEpoch"] = epoch
                contest["hasStartTime"] = True

    contest_teams = contest.get("teams", [])
    for contest_team, competitor in zip(contest_teams[:2], competitors, strict=False):
        score = competitor.get("score")
        contest_team["score"] = _coerce_int(score)
        contest_team["isWinner"] = bool(competitor.get("winner"))
        home_away = str(competitor.get("homeAway") or "").strip().lower()
        if home_away:
            contest_team["isHome"] = home_away == "home"
        color = (competitor.get("team") or {}).get("color")
        if color:
            contest_team["color"] = f"#{color}" if not str(color).startswith("#") else color


def _team_sets_match(
    left: list[set[str]],
    right: list[set[str]],
) -> bool:
    return bool(left[0] & right[0]) and bool(left[1] & right[1])


def _team_name_keys(team: dict[str, Any]) -> set[str]:
    values = [
        team.get("nameShort"),
        team.get("shortDisplayName"),
        team.get("displayName"),
        team.get("location"),
        team.get("name"),
        team.get("nickname"),
        team.get("seoname"),
    ]
    normalized: set[str] = set()
    for value in values:
        if not value:
            continue
        normalized_value = _normalize_team_name(str(value))
        if normalized_value:
            normalized.add(normalized_value)
    return normalized


def _normalize_team_name(value: str) -> str:
    lowered = value.strip().lower().replace("&", "and")
    return re.sub(r"[^a-z0-9]+", "", lowered)


def _espn_game_state(state: str, current_value: Any) -> Any:
    return {
        "pre": "P",
        "in": "I",
        "post": "F",
    }.get(state, current_value)


def _espn_game_state_code(state: str, current_value: Any) -> Any:
    return {
        "pre": 1,
        "in": 3,
        "post": 4,
    }.get(state, current_value)


def _espn_status_display(state: str, current_value: Any) -> Any:
    return {
        "pre": "pre",
        "in": "live",
        "post": "final",
    }.get(state, current_value)


def _espn_gamestate_display(
    status: dict[str, Any],
    status_type: dict[str, Any],
    contest: dict[str, Any],
) -> str | Any:
    if not isinstance(status, dict):
        return contest.get("gamestateDisplay")
    detail = str(
        status_type.get("detail")
        or status_type.get("shortDetail")
        or status_type.get("description")
        or ""
    ).strip()
    if detail:
        return detail
    if str(status_type.get("state") or "").strip().lower() == "in":
        return "Live"
    return contest.get("gamestateDisplay")


def _coerce_int(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _iso_datetime_to_epoch(value: str) -> int | None:
    normalized = value.strip()
    if not normalized:
        return None
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        return int(datetime.fromisoformat(normalized).timestamp())
    except ValueError:
        return None


def _normalize_header(value: str) -> str:
    lowered = value.strip().lower().replace(".", "")
    return re.sub(r"\s+", " ", lowered)


def _header_index(headers: list[str], candidates: set[str]) -> int | None:
    for index, header in enumerate(headers):
        if header in candidates:
            return index
    return None


def _looks_like_player_name(value: str) -> bool:
    cleaned = value.strip()
    if len(cleaned) < 4:
        return False
    if any(char.isdigit() for char in cleaned):
        return False
    return len(cleaned.split()) >= 2


def _extract_availability_lines(parser: HTMLParser) -> list[str]:
    nodes = parser.css("li, p, td")
    lines: list[str] = []
    for node in nodes:
        text = " ".join(node.text(separator=" ", strip=True).split())
        if 8 <= len(text) <= 240:
            lines.append(text)
    if not lines and parser.body:
        lines = [" ".join(parser.body.text(separator=" ", strip=True).split())]
    return lines


def _normalize_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def _status_from_line(normalized_line: str) -> str | None:
    line = f" {normalized_line} "
    if any(token in line for token in (" suspended ", " suspension ")):
        return "suspended"
    if any(token in line for token in (" ineligible ", " not cleared ")):
        return "ineligible"
    if any(token in line for token in (" out ", " unavailable ", " ruled out ", " will miss ")):
        return "out"
    limited_tokens = (
        " questionable ",
        " probable ",
        " limited ",
        " game time ",
        " day to day ",
        " doubtful ",
    )
    if any(token in line for token in limited_tokens):
        return "limited"
    if any(token in line for token in (" available ", " cleared ", " active ")):
        return "available"
    return None


def _extract_expected_minutes(line: str) -> int | None:
    match = re.search(r"(\d{1,2})\s*(?:minutes|minute|mins|min)\b", line, re.IGNORECASE)
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


def _confidence_for_status(status: str, line: str) -> float:
    lowered = line.lower()
    if status in {"suspended", "ineligible"}:
        return 0.98
    if status == "out":
        return 0.94 if "official" in lowered or "coach" in lowered else 0.88
    if status == "limited":
        return 0.72
    if status == "available":
        return 0.8
    return 0.55
