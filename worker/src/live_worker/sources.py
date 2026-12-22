from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

from .contract import BracketGame, BracketPayload, BracketSide, NewsArticle, TeamStat

NCAA_BRACKET_URL = "https://sdataprod.ncaa.com/"
NCAA_STATS_URL = "https://data.ncaa.com/prod/mml/{season}/mobile/bracket_iq/ncaa_team_stats.json"
ESPN_NEWS_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/news"

_ANALYZER = SentimentIntensityAnalyzer()

# Persisted NCAA queries. They are undocumented and can rotate; the worker fails
# loudly when a hash stops working instead of serving stale data.
OFFICIAL_BRACKET_SHA = "58cd1e8be6f2902dd6d7fed23392b885c7349ea6ff04b740f95cfe8f8c226595"
SCORES_BRACKET_SHA = "e5746c1f7317fbbb07928dee293eb92e7fa30cc349e5ed0c20e45fa94aacc22e"

WEB_HEADERS = {
    "Accept": "*/*",
    "Origin": "https://www.ncaa.com",
    "Referer": "https://www.ncaa.com/",
    "User-Agent": "live-sports-board/0.1 (+https://covalentdesigns.com)",
}

# ESPN's API sits behind a WAF that rejects the NCAA Origin/Referer pair and
# some non-browser clients. These are the headers a normal ESPN web request sends.
NEWS_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Referer": "https://www.espn.com/",
    "Origin": "https://www.espn.com",
}

ROUND_LABELS = [
    "Round of 64",
    "Round of 32",
    "Sweet 16",
    "Elite Eight",
    "Final Four",
    "Championship",
]

REGIONS = {"E": "East", "W": "West", "S": "South", "M": "Midwest"}


class SourceError(RuntimeError):
    """A source returned a shape the worker cannot trust."""


@dataclass(slots=True)
class Fetched:
    url: str
    body: bytes
    status_code: int
    etag: str

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.body).hexdigest()


def fetch(client: httpx.Client, url: str, *, params: dict[str, str] | None = None,
          etag: str = "", headers: dict[str, str] | None = None) -> Fetched:
    headers = dict(headers or WEB_HEADERS)
    if etag:
        headers["If-None-Match"] = etag
    response = client.get(url, params=params, headers=headers, follow_redirects=False)
    if response.status_code == 304:
        return Fetched(url=str(response.url), body=b"", status_code=304, etag=etag)
    response.raise_for_status()
    return Fetched(
        url=str(response.url),
        body=response.content,
        status_code=response.status_code,
        etag=response.headers.get("etag", ""),
    )


def save_snapshot(root: str, source: str, fetched: Fetched) -> str:
    directory = Path(root) / source
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{fetched.checksum}.json"
    if not target.exists():
        target.write_bytes(fetched.body)
    return str(target)


def _clean(value: Any) -> str:
    if value is None:
        return ""
    return " ".join(str(value).replace("&amp;", "&").split())


def _int(value: Any, fallback: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return fallback


def parse_stats(season: int, payload: dict[str, Any]) -> list[TeamStat]:
    teams = payload.get("tournamentTeams")
    if not isinstance(teams, list) or not teams:
        raise SourceError("stats feed has no tournamentTeams list")

    as_of = _clean(payload.get("lastUpdated")) or datetime.now(UTC).date().isoformat()
    out: list[TeamStat] = []
    for entry in teams:
        if not isinstance(entry, dict):
            continue
        name = _clean(entry.get("market")) or _clean(entry.get("name"))
        if not name:
            continue
        out.append(
            TeamStat(
                team_name=name,
                values={
                    "overall_efficiency": entry.get("overall_efficiency"),
                    "opponent_efficiency": entry.get("opponent_efficiency"),
                    "last_ten_games_record": entry.get("last_ten_games_record"),
                    "sos": entry.get("sos"),
                    "awp": entry.get("awp"),
                    "seed": entry.get("seed"),
                    "netranking": entry.get("netranking"),
                },
                as_of=as_of,
            )
        )
    if not out:
        raise SourceError("stats feed produced no usable teams")
    return out


def sentiment_label(score: float) -> str:
    if score >= 0.05:
        return "positive"
    if score <= -0.05:
        return "negative"
    return "neutral"


def parse_news(payload: dict[str, Any], team_names: list[str]) -> list[NewsArticle]:
    articles = payload.get("articles")
    if not isinstance(articles, list) or not articles:
        raise SourceError("news feed has no articles list")

    known = {name.lower(): name for name in team_names if name}
    patterns = {
        name: re.compile(rf"(?<![a-z]){re.escape(name)}(?![a-z])", re.I)
        for name in known
    }

    out: list[NewsArticle] = []
    seen: set[str] = set()
    for entry in articles:
        if not isinstance(entry, dict):
            continue
        headline = _clean(entry.get("headline"))
        if not headline:
            continue
        summary = _clean(entry.get("description"))
        article_id = _clean(entry.get("id") or entry.get("contentKey"))
        if not article_id:
            article_id = hashlib.sha1(f"{headline}|{summary}".encode()).hexdigest()[:16]
        if article_id in seen:
            continue
        seen.add(article_id)

        link = entry.get("links") or {}
        web = link.get("web") if isinstance(link, dict) else None
        url = _clean(web.get("href")) if isinstance(web, dict) else ""

        mentioned: set[str] = set()
        for category in entry.get("categories") or []:
            if not isinstance(category, dict):
                continue
            name = _clean(category.get("description"))
            team = category.get("team")
            if isinstance(team, dict):
                name = _clean(team.get("description")) or name
            canonical = known.get(name.lower())
            if canonical:
                mentioned.add(canonical)

        text = f"{headline}. {summary}"
        for name, pattern in patterns.items():
            if pattern.search(text):
                mentioned.add(known[name])

        score = round(_ANALYZER.polarity_scores(text)["compound"], 4)
        out.append(
            NewsArticle(
                id=article_id,
                headline=headline,
                summary=summary,
                url=url,
                published_at=_clean(entry.get("published")),
                teams=sorted(mentioned),
                sentiment=score,
                sentiment_label=sentiment_label(score),
            )
        )

    if not out:
        raise SourceError("news feed produced no usable headlines")
    return out[:40]


def _etag_pair(etag: str) -> dict[str, str]:
    """Read the per-query ETags stored as one JSON string on the last snapshot."""
    if not etag:
        return {}
    try:
        parsed = json.loads(etag)
    except ValueError:
        return {}
    if not isinstance(parsed, dict):
        return {}
    return {str(key): str(value) for key, value in parsed.items() if value}


def fetch_bracket(client: httpx.Client, season: int, ncaa_year: int, etag: str = "") -> Fetched:
    # The NCAA query only takes the season year; `season` keeps the call site clear.
    del season
    variables = json.dumps({"seasonYear": ncaa_year}, separators=(",", ":"))
    queries = (
        ("official_bracket_web", OFFICIAL_BRACKET_SHA),
        ("scores_bracket_web", SCORES_BRACKET_SHA),
    )
    known = _etag_pair(etag)

    def query(name: str, sha: str, known_etag: str) -> Fetched:
        return fetch(
            client,
            NCAA_BRACKET_URL,
            params={
                "operationName": name,
                "variables": variables,
                "extensions": json.dumps(
                    {"persistedQuery": {"version": 1, "sha256Hash": sha}},
                    separators=(",", ":"),
                ),
            },
            etag=known_etag,
        )

    results = {name: query(name, sha, known.get(name, "")) for name, sha in queries}
    if all(result.status_code == 304 for result in results.values()):
        return Fetched(url=NCAA_BRACKET_URL, body=b"", status_code=304, etag=etag)

    # One query changed. If the other answered 304, get its body without the condition.
    for name, sha in queries:
        if results[name].status_code == 304:
            results[name] = query(name, sha, "")

    payloads: dict[str, dict[str, Any]] = {}
    for name, _ in queries:
        fetched = results[name]
        try:
            payload = json.loads(fetched.body)
        except ValueError as error:
            raise SourceError(f"{name} did not return JSON") from error
        if not isinstance(payload, dict) or payload.get("errors"):
            raise SourceError(f"{name} returned an error payload: {payload.get('errors')}")
        payloads[name] = payload

    merged = merge_bracket(payloads["scores_bracket_web"], payloads["official_bracket_web"])
    body = json.dumps(merged, sort_keys=True, separators=(",", ":")).encode()
    combined = json.dumps(
        {
            "official_bracket_web": results["official_bracket_web"].etag,
            "scores_bracket_web": results["scores_bracket_web"].etag,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return Fetched(url=NCAA_BRACKET_URL, body=body, status_code=200, etag=combined)


def merge_bracket(scores: dict[str, Any], official: dict[str, Any]) -> dict[str, Any]:
    """Keep the scores feed, but let official rows win when both exist."""
    merged = json.loads(json.dumps(scores))
    data = merged.setdefault("data", {})
    contests = data.get("mmlContests")
    official_contests = official.get("data", {}).get("mmlContests") or []
    if not isinstance(contests, list):
        raise SourceError("scores feed has no mmlContests list")
    official_by_id = {
        contest.get("bracketId"): contest
        for contest in official_contests
        if isinstance(contest, dict) and contest.get("bracketId") is not None
    }
    for contest in contests:
        if not isinstance(contest, dict):
            continue
        match = official_by_id.get(contest.get("bracketId"))
        if match is None:
            continue
        for key, value in match.items():
            if key in {"teams", "gameState", "gameStateCode", "statusCodeDisplay"}:
                contest[key] = value
    return merged


def _start_time(contest: dict[str, Any]) -> str:
    """Return the tip-off time as RFC3339, or an empty string when unknown."""
    epoch = _int(contest.get("startTimeEpoch"))
    if epoch > 0 and contest.get("hasStartTime", True):
        return datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    raw = _clean(contest.get("startDate"))
    if not raw:
        return ""
    for pattern in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            parsed = datetime.strptime(raw, pattern).replace(tzinfo=UTC)
        except ValueError:
            continue
        return parsed.strftime("%Y-%m-%dT%H:%M:%SZ")
    return raw


def _team_id(entry: dict[str, Any]) -> int:
    return _int(entry.get("ncaaOrgId") or entry.get("teamId"))


def _team_name(entry: dict[str, Any]) -> str:
    return (
        _clean(entry.get("nameShort"))
        or _clean(entry.get("name"))
        or _clean(entry.get("seoname"))
        or _clean(entry.get("seoName"))
        or _clean(entry.get("name6Char"))
    )


# The live feed has no region field. The four regional blocks are named in the
# same order the board shows them, from the bracket id order in each round.
REGION_NAMES = ["East", "West", "South", "Midwest"]


def parse_bracket(season: int, ncaa_year: int, payload: dict[str, Any]) -> BracketPayload:
    data = payload.get("data", {})
    contests = data.get("mmlContests")
    if not isinstance(contests, list) or not contests:
        raise SourceError("bracket feed has no mmlContests list")

    rounds = sorted(
        {
            _int(contest.get("round", {}).get("roundNumber"))
            for contest in contests
            if isinstance(contest, dict)
        }
    )
    rounds = [value for value in rounds if value > 0]
    if len(rounds) == 7:
        # The first round in the live feed is the First Four play-in. The board
        # bracket holds the 63 games from the round of 64 on.
        rounds = rounds[1:]
    if len(rounds) != 6:
        raise SourceError(f"expected 6 rounds in the bracket feed, found {rounds}")

    by_feed_round: dict[int, list[dict[str, Any]]] = {value: [] for value in rounds}
    for contest in contests:
        if not isinstance(contest, dict):
            continue
        round_number = _int(contest.get("round", {}).get("roundNumber"))
        if round_number in by_feed_round:
            by_feed_round[round_number].append(contest)

    region_by_bracket: dict[int, str] = {}
    for feed_round in rounds[:4]:
        group = sorted(by_feed_round[feed_round], key=lambda item: _int(item.get("bracketId")))
        block = max(1, len(group) // 4)
        for position, contest in enumerate(group):
            region = REGION_NAMES[min(position // block, 3)]
            region_by_bracket[_int(contest.get("bracketId"))] = region

    games: list[dict[str, Any]] = []
    for contest in contests:
        if not isinstance(contest, dict):
            continue
        round_number = _int(contest.get("round", {}).get("roundNumber"))
        if round_number not in rounds:
            continue
        index = rounds.index(round_number) + 1
        bracket_id = _int(contest.get("bracketId"))
        region_raw = contest.get("region") or {}
        region_code = str(region_raw.get("position") or "").strip().upper()
        region = REGIONS.get(region_code) or _clean(region_raw.get("title"))
        if not region:
            region = region_by_bracket.get(bracket_id, "")
        if index >= 5:
            region = "National"

        slots = contest.get("teams") or []
        if not isinstance(slots, list):
            slots = []
        sides = []
        for position in (0, 1):
            entry = {}
            if position < len(slots) and isinstance(slots[position], dict):
                entry = slots[position]
            sides.append(
                BracketSide(
                    team_id=_team_id(entry),
                    name=_team_name(entry),
                    seed=_int(entry.get("seed"), 16),
                    score=_int(entry.get("score")),
                )
            )

        winner_id = 0
        for position, entry in enumerate(slots[:2]):
            if isinstance(entry, dict) and entry.get("isWinner"):
                winner_id = sides[position].team_id
        if not winner_id and sides[0].score and sides[1].score and sides[0].score != sides[1].score:
            winner_id = sides[0].team_id if sides[0].score > sides[1].score else sides[1].team_id

        state = _clean(contest.get("gameState")).upper()
        if winner_id or state == "F":
            status = "final"
        elif state in {"LIVE", "IN PROGRESS", "I"} or _clean(contest.get("contestClock")):
            status = "live"
        else:
            status = "scheduled"

        if status == "final":
            state_label = "Final"
        elif status == "live":
            state_label = _clean(contest.get("gamestateDisplay")) or "Live"
        else:
            state_label = "Scheduled"

        games.append(
            {
                "bracket_id": bracket_id,
                "round_number": index,
                "round_label": ROUND_LABELS[index - 1],
                "region": region,
                "status": status,
                "state_label": state_label,
                "starts_at": _start_time(contest),
                "venue": _clean((contest.get("location") or {}).get("venue"))
                or _clean((contest.get("venue") or {}).get("name")),
                "team_a": sides[0],
                "team_b": sides[1],
                "official_winner_team_id": winner_id,
                "state_is_official": bool(winner_id),
            }
        )

    if len(games) < 60:
        raise SourceError(f"bracket feed produced only {len(games)} games")
    link_bracket(games)
    return BracketPayload(
        season=season,
        ncaa_season_year=ncaa_year,
        title="NCAA Division I Men's Basketball Tournament",
        generated_at=datetime.now(UTC).isoformat(timespec="seconds"),
        games=[BracketGame(**game) for game in games],
    )


def link_bracket(games: list[dict[str, Any]]) -> None:
    """Connect each game to its next slot by round and bracket order."""
    by_round: dict[int, list[dict[str, Any]]] = {}
    for game in games:
        by_round.setdefault(game["round_number"], []).append(game)

    for round_number in sorted(by_round):
        group = sorted(by_round[round_number], key=lambda item: item["bracket_id"])
        next_round = by_round.get(round_number + 1)
        if not next_round:
            continue
        next_sorted = sorted(next_round, key=lambda item: item["bracket_id"])

        if round_number < 4:
            # Pair inside each region.
            for region in {game["region"] for game in group}:
                region_games = [game for game in group if game["region"] == region]
                region_next = [game for game in next_sorted if game["region"] == region]
                _pair(region_games, region_next)
        elif round_number == 4:
            # Four regional finals feed the two semifinals.
            _pair(group, next_sorted)
        else:
            _pair(group, next_sorted)


def _pair(children: list[dict[str, Any]], parents: list[dict[str, Any]]) -> None:
    for index, child in enumerate(children):
        parent_index = index // 2
        if parent_index >= len(parents):
            continue
        child["next_bracket_id"] = parents[parent_index]["bracket_id"]
        child["slot_in_next"] = (index % 2) + 1


def payload_to_dict(payload: BracketPayload) -> dict[str, Any]:
    """Flatten the bracket games to the flat fields the Go contract reads."""
    body = payload.model_dump(mode="json")
    games: list[dict[str, Any]] = []
    for game in body.get("games", []):
        side_a = game.pop("team_a", {}) or {}
        side_b = game.pop("team_b", {}) or {}
        game.update(
            {
                "team_a_team_id": side_a.get("team_id", 0),
                "team_a_name": side_a.get("name", ""),
                "team_a_seed": side_a.get("seed", 16),
                "team_a_score": side_a.get("score", 0),
                "team_b_team_id": side_b.get("team_id", 0),
                "team_b_name": side_b.get("name", ""),
                "team_b_seed": side_b.get("seed", 16),
                "team_b_score": side_b.get("score", 0),
            }
        )
        games.append(game)
    body["games"] = games
    return body
