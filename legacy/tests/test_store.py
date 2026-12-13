import gc
import json
import shutil
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

from official_cbb.services import TeamContextService
from official_cbb.store import OfficialCBBStore
from official_cbb.tournament import TournamentService


def _team_stats_payload() -> dict:
    return {
        "lastUpdated": "2026-03-18 17:43",
        "tournamentTeams": [
            {
                "team_id": 150,
                "market": "Duke",
                "seed": 1,
                "netranking": 2,
                "awp": 0.91,
                "sos": 0.87,
                "overall_efficiency": "121.5",
                "last_ten_games_record": "9-1",
            },
            {
                "team_id": 900,
                "market": "Siena",
                "seed": 16,
                "netranking": 199,
                "awp": 0.61,
                "sos": 0.22,
                "overall_efficiency": "104.1",
                "last_ten_games_record": "7-3",
            },
            {
                "team_id": 901,
                "market": "Ohio St.",
                "seed": 8,
                "netranking": 37,
                "awp": 0.74,
                "sos": 0.69,
                "overall_efficiency": "113.2",
                "last_ten_games_record": "6-4",
            },
            {
                "team_id": 902,
                "market": "TCU",
                "seed": 9,
                "netranking": 31,
                "awp": 0.77,
                "sos": 0.71,
                "overall_efficiency": "114.0",
                "last_ten_games_record": "8-2",
            },
        ],
    }


def _bracket_payload(first_round_final: bool) -> dict:
    return {
        "data": {
            "mmlContests": [
                {
                    "startDate": "03/20/2026",
                    "contestId": 1,
                    "championshipId": 6393,
                    "startTimeEpoch": 1774000000,
                    "hasStartTime": True,
                    "bracketId": 201,
                    "gameState": "F" if first_round_final else "P",
                    "gameStateCode": 3 if first_round_final else 1,
                    "gamestateDisplay": "Final" if first_round_final else "",
                    "statusCodeDisplay": "final" if first_round_final else "pre",
                    "victorGamePosition": "Top",
                    "victorBracketPositionId": 301,
                    "currentPeriod": "",
                    "contestClock": "",
                    "period": None,
                    "broadcaster": {"id": "1", "name": "CBS"},
                    "location": {"id": "10", "venue": "Arena"},
                    "round": {
                        "roundNumber": 2,
                        "title": "First Round",
                        "subtitle": "3/20-3/21",
                        "label": "Round of 64",
                    },
                    "region": {
                        "sectionId": 2,
                        "position": "TL",
                        "title": " EAST",
                        "abbreviation": "E",
                    },
                    "teams": [
                        {
                            "isTop": True,
                            "isHome": False,
                            "score": 78 if first_round_final else None,
                            "color": "#001A57",
                            "nickname": "Blue Devils",
                            "wins": 30,
                            "losses": 3,
                            "ncaaOrgId": 150,
                            "seed": 1,
                            "name6Char": "DUKE",
                            "seoname": "duke",
                            "nameShort": "Duke",
                            "isWinner": first_round_final,
                        },
                        {
                            "isTop": False,
                            "isHome": True,
                            "score": 67 if first_round_final else None,
                            "color": "#8A1538",
                            "nickname": "Saints",
                            "wins": 27,
                            "losses": 7,
                            "ncaaOrgId": 900,
                            "seed": 16,
                            "name6Char": "SIENA",
                            "seoname": "siena",
                            "nameShort": "Siena",
                            "isWinner": False,
                        },
                    ],
                    "winnerOf": [],
                },
                {
                    "startDate": "03/20/2026",
                    "contestId": 2,
                    "championshipId": 6393,
                    "startTimeEpoch": 1774003600,
                    "hasStartTime": True,
                    "bracketId": 202,
                    "gameState": "F" if first_round_final else "P",
                    "gameStateCode": 3 if first_round_final else 1,
                    "gamestateDisplay": "Final" if first_round_final else "",
                    "statusCodeDisplay": "final" if first_round_final else "pre",
                    "victorGamePosition": "Bottom",
                    "victorBracketPositionId": 301,
                    "currentPeriod": "",
                    "contestClock": "",
                    "period": None,
                    "broadcaster": {"id": "1", "name": "CBS"},
                    "location": {"id": "10", "venue": "Arena"},
                    "round": {
                        "roundNumber": 2,
                        "title": "First Round",
                        "subtitle": "3/20-3/21",
                        "label": "Round of 64",
                    },
                    "region": {
                        "sectionId": 2,
                        "position": "TL",
                        "title": " EAST",
                        "abbreviation": "E",
                    },
                    "teams": [
                        {
                            "isTop": True,
                            "isHome": False,
                            "score": 64 if first_round_final else None,
                            "color": "#BB0000",
                            "nickname": "Buckeyes",
                            "wins": 23,
                            "losses": 10,
                            "ncaaOrgId": 901,
                            "seed": 8,
                            "name6Char": "OHIOST",
                            "seoname": "ohio-state",
                            "nameShort": "Ohio St.",
                            "isWinner": False,
                        },
                        {
                            "isTop": False,
                            "isHome": True,
                            "score": 66 if first_round_final else None,
                            "color": "#4D1979",
                            "nickname": "Horned Frogs",
                            "wins": 22,
                            "losses": 11,
                            "ncaaOrgId": 902,
                            "seed": 9,
                            "name6Char": "TCU",
                            "seoname": "tcu",
                            "nameShort": "TCU",
                            "isWinner": first_round_final,
                        },
                    ],
                    "winnerOf": [],
                },
                {
                    "startDate": "03/22/2026",
                    "contestId": 3,
                    "championshipId": 6393,
                    "startTimeEpoch": 1774176400,
                    "hasStartTime": True,
                    "bracketId": 301,
                    "gameState": "P",
                    "gameStateCode": 1,
                    "gamestateDisplay": "",
                    "statusCodeDisplay": "pre",
                    "victorGamePosition": "Top",
                    "victorBracketPositionId": 401,
                    "currentPeriod": "",
                    "contestClock": "",
                    "period": None,
                    "broadcaster": {"id": "1", "name": "CBS"},
                    "location": {"id": "10", "venue": "Arena"},
                    "round": {
                        "roundNumber": 3,
                        "title": "Second Round",
                        "subtitle": "3/22-3/23",
                        "label": "Round of 32",
                    },
                    "region": {
                        "sectionId": 2,
                        "position": "TL",
                        "title": " EAST",
                        "abbreviation": "E",
                    },
                    "teams": [],
                    "winnerOf": [],
                },
            ],
            "mmlTournament": {
                "regions": [
                    {
                        "sectionId": 2,
                        "position": "TL",
                        "title": " EAST",
                        "abbreviation": "E",
                    }
                ],
                "rounds": [
                    {
                        "roundNumber": 2,
                        "title": "First Round",
                        "subtitle": "3/20-3/21",
                        "label": "Round of 64",
                    },
                    {
                        "roundNumber": 3,
                        "title": "Second Round",
                        "subtitle": "3/22-3/23",
                        "label": "Round of 32",
                    },
                ],
            },
        }
    }


def _roster_html() -> str:
    return """
    <html>
      <body>
        <h1>2026-27 Duke Men's Basketball Roster</h1>
        <p>Head Coach: Jon Scheyer</p>
        <table>
          <tr><th>#</th><th>Name</th><th>Pos</th><th>Class</th><th>Hometown</th></tr>
          <tr><td>1</td><td>Cooper Flagg</td><td>G/F</td><td>FR</td><td>Newport, ME</td></tr>
          <tr><td>5</td><td>Tyrese Proctor</td><td>G</td><td>SR</td><td>Sydney, AUS</td></tr>
          <tr><td>21</td><td>Maliq Brown</td><td>F</td><td>SR</td><td>Culpeper, VA</td></tr>
        </table>
      </body>
    </html>
    """


def _notes_html() -> str:
    return """
    <html>
      <body>
        <h1>Game Notes</h1>
        <ul>
          <li>Tyrese Proctor - out with ankle injury.</li>
          <li>Maliq Brown - limited to 18 minutes as he returns from a shoulder issue.</li>
        </ul>
      </body>
    </html>
    """


class OfficialCBBStoreTests(unittest.TestCase):
    def test_initialize_and_seed_sources(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "store.sqlite3"
            store = OfficialCBBStore(db_path)
            store.initialize()
            store.seed_default_sources()

            sources = store.list_sources()
            self.assertEqual(len(sources), 2)
            self.assertEqual({row["slug"] for row in sources}, {"ncaa", "espn"})

    def test_initialize_repairs_legacy_source_registry_foreign_keys(self) -> None:
        tmp = tempfile.mkdtemp()
        try:
            db_path = Path(tmp) / "store.sqlite3"
            with sqlite3.connect(db_path) as conn:
                conn.executescript(
                    """
                    CREATE TABLE source_registry (
                        id INTEGER PRIMARY KEY,
                        slug TEXT NOT NULL UNIQUE,
                        authority_level TEXT NOT NULL CHECK (
                            authority_level IN ('ncaa', 'school', 'conference')
                        ),
                        name TEXT NOT NULL,
                        base_url TEXT,
                        allowed_hosts_json TEXT NOT NULL DEFAULT '[]',
                        notes TEXT,
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                    );

                    CREATE TABLE document_snapshots (
                        id INTEGER PRIMARY KEY,
                        source_id INTEGER NOT NULL REFERENCES source_registry(id),
                        team_id INTEGER REFERENCES teams(id),
                        season INTEGER,
                        conference_code TEXT,
                        url TEXT NOT NULL,
                        title TEXT,
                        published_at TEXT,
                        fetched_at TEXT NOT NULL,
                        content_type TEXT,
                        checksum_sha256 TEXT NOT NULL,
                        storage_path TEXT NOT NULL UNIQUE,
                        parser_hint TEXT,
                        is_official INTEGER NOT NULL DEFAULT 1 CHECK (is_official IN (0, 1)),
                        UNIQUE (source_id, url, checksum_sha256)
                    );

                    CREATE TABLE source_watches (
                        id INTEGER PRIMARY KEY,
                        source_id INTEGER NOT NULL REFERENCES source_registry(id),
                        team_id INTEGER REFERENCES teams(id),
                        season INTEGER,
                        conference_code TEXT,
                        label TEXT NOT NULL,
                        url TEXT NOT NULL,
                        watch_type TEXT NOT NULL DEFAULT 'document',
                        parser_hint TEXT,
                        poll_interval_minutes INTEGER NOT NULL DEFAULT 60
                            CHECK (poll_interval_minutes >= 5 AND poll_interval_minutes <= 10080),
                        active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
                        last_snapshot_id INTEGER REFERENCES document_snapshots(id),
                        last_checked_at TEXT,
                        last_changed_at TEXT,
                        last_status_code INTEGER,
                        last_error TEXT,
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE (source_id, url)
                    );

                    CREATE TABLE source_watch_runs (
                        id INTEGER PRIMARY KEY,
                        watch_id INTEGER NOT NULL REFERENCES source_watches(id) ON DELETE CASCADE,
                        started_at TEXT NOT NULL,
                        finished_at TEXT,
                        outcome TEXT NOT NULL CHECK (outcome IN ('updated', 'unchanged', 'error')),
                        status_code INTEGER,
                        snapshot_id INTEGER REFERENCES document_snapshots(id),
                        checksum_sha256 TEXT,
                        error_text TEXT
                    );

                    CREATE TABLE data_checkpoints (
                        id INTEGER PRIMARY KEY,
                        label TEXT NOT NULL,
                        note TEXT,
                        active_watch_count INTEGER NOT NULL DEFAULT 0,
                        captured_watch_count INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                    );

                    CREATE TABLE data_checkpoint_entries (
                        id INTEGER PRIMARY KEY,
                        checkpoint_id INTEGER NOT NULL
                            REFERENCES data_checkpoints(id) ON DELETE CASCADE,
                        watch_id INTEGER NOT NULL REFERENCES source_watches(id) ON DELETE CASCADE,
                        snapshot_id INTEGER REFERENCES document_snapshots(id),
                        status_code INTEGER,
                        error_text TEXT,
                        captured_at TEXT NOT NULL,
                        UNIQUE (checkpoint_id, watch_id)
                    );
                    """
                )
                conn.execute(
                    """
                    INSERT INTO source_registry (
                        id,
                        slug,
                        authority_level,
                        name,
                        base_url,
                        allowed_hosts_json,
                        notes,
                        created_at
                    )
                    VALUES (
                        1,
                        'ncaa',
                        'ncaa',
                        'NCAA Official',
                        'https://www.ncaa.com',
                        '[]',
                        NULL,
                        CURRENT_TIMESTAMP
                    )
                    """
                )
                conn.execute(
                    """
                    INSERT INTO source_watches (
                        id, source_id, label, url, watch_type, poll_interval_minutes, active
                    )
                    VALUES (
                        1,
                        1,
                        'Legacy NCAA scoreboard',
                        'https://www.ncaa.com/scoreboard/basketball-men/d1',
                        'scoreboard',
                        15,
                        1
                    )
                    """
                )
                conn.execute(
                    """
                    INSERT INTO data_checkpoints (
                        id, label, active_watch_count, captured_watch_count, created_at
                    )
                    VALUES (1, 'legacy checkpoint', 1, 1, '2026-03-22T18:00:00+00:00')
                    """
                )
                conn.execute(
                    """
                    INSERT INTO data_checkpoint_entries (
                        id,
                        checkpoint_id,
                        watch_id,
                        snapshot_id,
                        status_code,
                        error_text,
                        captured_at
                    )
                    VALUES (1, 1, 1, NULL, 200, NULL, '2026-03-22T18:00:05+00:00')
                    """
                )

            store = OfficialCBBStore(db_path)
            store.initialize()
            store.seed_default_sources()

            watch_id = store.create_source_watch(
                source_slug="espn",
                url="https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/teams",
                label="ESPN teams API",
                watch_type="teams_api",
                parser_hint="espn_teams_json",
                poll_interval_minutes=720,
            )
            self.assertGreater(watch_id, 0)
            watch_run_id = store.record_source_watch_run(
                watch_id=watch_id,
                outcome="error",
                started_at="2026-03-22T19:00:00+00:00",
                finished_at="2026-03-22T19:00:05+00:00",
                error_text="test failure",
            )
            self.assertGreater(watch_run_id, 0)
            checkpoint_id = store.create_data_checkpoint(label="legacy repair")
            self.assertGreater(checkpoint_id, 0)

            fk_tables = {}
            with sqlite3.connect(db_path) as conn:
                for table_name in (
                    "document_snapshots",
                    "source_watches",
                    "source_watch_runs",
                    "data_checkpoint_entries",
                ):
                    fk_tables[table_name] = {
                        row[2]
                        for row in conn.execute(f"PRAGMA foreign_key_list({table_name})").fetchall()
                    }
            del store
            gc.collect()
            self.assertEqual(fk_tables["document_snapshots"], {"source_registry", "teams"})
            self.assertEqual(
                fk_tables["source_watches"],
                {"document_snapshots", "source_registry", "teams"},
            )
            self.assertEqual(
                fk_tables["source_watch_runs"],
                {"document_snapshots", "source_watches"},
            )
            self.assertEqual(
                fk_tables["data_checkpoint_entries"],
                {"data_checkpoints", "document_snapshots", "source_watches"},
            )
        finally:
            gc.collect()
            time.sleep(0.05)
            shutil.rmtree(tmp, ignore_errors=True)

    def test_ingest_snapshot_enforces_allowed_host(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "store.sqlite3"
            file_path = Path(tmp) / "note.txt"
            file_path.write_text("official note", encoding="utf-8")

            store = OfficialCBBStore(db_path)
            store.initialize()
            store.register_source(
                slug="school-site",
                authority_level="school",
                name="Example School",
                base_url="https://example.edu",
                allowed_hosts=["example.edu"],
            )

            snapshot = store.ingest_file_snapshot(
                source_slug="school-site",
                path=file_path,
                url="https://example.edu/news/game-notes",
                title="Game Notes",
            )
            self.assertTrue(snapshot.storage_path.endswith(".gz"))

            with self.assertRaises(ValueError):
                store.ingest_file_snapshot(
                    source_slug="school-site",
                    path=file_path,
                    url="https://not-official.example/news/game-notes",
                    title="Bad Host",
                )

    def test_core_entities_can_be_stored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "store.sqlite3"
            store = OfficialCBBStore(db_path)
            store.initialize()

            team_id = store.upsert_team(
                display_name="Duke",
                school_slug="duke",
                conference="ACC",
            )
            player_id = store.upsert_player(
                full_name="Sample Player",
                position="G",
                class_year="SR",
            )
            team_season_id = store.upsert_team_season(team_id=team_id, season=2026)
            roster_id = store.add_roster_member(
                team_season_id=team_season_id,
                player_id=player_id,
                jersey_number="1",
                position="G",
            )
            game_id = store.upsert_game(
                season=2026,
                ncaa_game_id="game-001",
                status="final",
                home_team_id=team_id,
                away_team_id=team_id,
            )
            team_stats_id = store.record_team_game_stats(
                game_id=game_id,
                team_id=team_id,
                stats={"points": 75, "efg_pct": 0.55, "turnover_pct": 0.12},
            )
            player_stats_id = store.record_player_game_stats(
                game_id=game_id,
                team_id=team_id,
                player_id=player_id,
                stats={"minutes": "32", "points": 18, "rebounds": 4, "assists": 6},
            )
            availability_id = store.record_availability(
                player_id=player_id,
                team_id=team_id,
                report_date="2026-03-17",
                status="available",
            )

            self.assertGreater(team_id, 0)
            self.assertGreater(player_id, 0)
            self.assertGreater(team_season_id, 0)
            self.assertGreater(roster_id, 0)
            self.assertGreater(game_id, 0)
            self.assertGreater(team_stats_id, 0)
            self.assertGreater(player_stats_id, 0)
            self.assertGreater(availability_id, 0)

    def test_tournament_data_can_be_normalized(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "store.sqlite3"
            store = OfficialCBBStore(db_path)
            store.initialize()

            tournament_id = store.replace_tournament_bracket(
                season=2026,
                ncaa_season_year=2025,
                payload={
                    "data": {
                        "mmlContests": [
                            {
                                "startDate": "03/20/2026",
                                "contestId": 1,
                                "championshipId": 6393,
                                "startTimeEpoch": 1774000000,
                                "hasStartTime": True,
                                "bracketId": 201,
                                "gameState": "P",
                                "gameStateCode": 1,
                                "gamestateDisplay": "",
                                "statusCodeDisplay": "pre",
                                "victorGamePosition": "Top",
                                "victorBracketPositionId": 301,
                                "currentPeriod": "",
                                "contestClock": "",
                                "period": None,
                                "broadcaster": {"id": "1", "name": "CBS"},
                                "location": {"id": "10", "venue": "Arena"},
                                "round": {
                                    "roundNumber": 2,
                                    "title": "First Round",
                                    "subtitle": "3/20-3/21",
                                    "label": "Round of 64",
                                },
                                "region": {
                                    "sectionId": 2,
                                    "position": "TL",
                                    "title": " EAST",
                                    "abbreviation": "E",
                                },
                                "teams": [
                                    {
                                        "isTop": True,
                                        "isHome": False,
                                        "score": None,
                                        "color": "#001A57",
                                        "nickname": "Blue Devils",
                                        "wins": 30,
                                        "losses": 3,
                                        "ncaaOrgId": 150,
                                        "seed": 1,
                                        "name6Char": "DUKE",
                                        "seoname": "duke",
                                        "nameShort": "Duke",
                                        "isWinner": False,
                                    },
                                    {
                                        "isTop": False,
                                        "isHome": True,
                                        "score": None,
                                        "color": "#8A1538",
                                        "nickname": "Saints",
                                        "wins": 27,
                                        "losses": 7,
                                        "ncaaOrgId": 900,
                                        "seed": 16,
                                        "name6Char": "SIENA",
                                        "seoname": "siena",
                                        "nameShort": "Siena",
                                        "isWinner": False,
                                    },
                                ],
                                "winnerOf": [],
                            }
                        ],
                        "mmlTournament": {
                            "regions": [
                                {
                                    "sectionId": 2,
                                    "position": "TL",
                                    "title": " EAST",
                                    "abbreviation": "E",
                                }
                            ],
                            "rounds": [
                                {
                                    "roundNumber": 2,
                                    "title": "First Round",
                                    "subtitle": "3/20-3/21",
                                    "label": "Round of 64",
                                }
                            ],
                        },
                    }
                },
                official_bracket_url="https://sdataprod.ncaa.com/",
            )
            store.replace_tournament_team_stats(
                season=2026,
                payload={
                    "lastUpdated": "2026-03-18 17:43",
                    "tournamentTeams": [
                        {
                            "team_id": 150,
                            "market": "Duke",
                            "seed": 1,
                            "netranking": 2,
                            "awp": 0.91,
                            "sos": 0.87,
                        }
                    ],
                },
                team_stats_url="https://data.ncaa.com/prod/mml/2026/mobile/bracket_iq/ncaa_team_stats.json",
            )

            self.assertGreater(tournament_id, 0)
            tournament = store.get_tournament(2026)
            self.assertIsNotNone(tournament)
            self.assertEqual(tournament["game_count"], 1)
            self.assertEqual(tournament["team_stat_count"], 1)
            self.assertEqual(store.list_tournament_games(2026)[0]["round_title"], "First Round")
            self.assertEqual(store.list_tournament_game_teams(2026)[0]["display_name"], "Duke")
            self.assertEqual(store.list_team_stat_snapshots(2026)[0]["display_name"], "Duke")

    def test_tournament_feed_titles_decode_html_entities(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "store.sqlite3"
            store = OfficialCBBStore(db_path)
            store.initialize()

            payload = _bracket_payload(first_round_final=False)
            payload["data"]["mmlContests"][0]["round"]["title"] = "Sweet 16&#174;"
            payload["data"]["mmlTournament"]["rounds"][0]["title"] = "Sweet 16&#174;"

            store.replace_tournament_bracket(
                season=2026,
                ncaa_season_year=2025,
                payload=payload,
                official_bracket_url="https://sdataprod.ncaa.com/",
            )

            self.assertEqual(store.list_tournament_games(2026)[0]["round_title"], "Sweet 16®")

    def test_initialize_normalizes_existing_encoded_tournament_titles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "store.sqlite3"
            store = OfficialCBBStore(db_path)
            store.initialize()
            store.replace_tournament_bracket(
                season=2026,
                ncaa_season_year=2025,
                payload=_bracket_payload(first_round_final=False),
                official_bracket_url="https://sdataprod.ncaa.com/",
            )

            with store.session() as conn:
                conn.execute(
                    "UPDATE tournament_rounds SET title = 'Sweet 16&#174;' WHERE round_number = 2"
                )

            store.initialize()
            self.assertEqual(store.list_tournament_games(2026)[0]["round_title"], "Sweet 16®")

    def test_source_watches_can_be_created_and_recorded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "store.sqlite3"
            store = OfficialCBBStore(db_path)
            store.initialize()
            store.seed_default_sources()

            watch_id = store.create_source_watch(
                source_slug="ncaa",
                url="https://www.ncaa.com/test-page",
                label="Official Test Watch",
                poll_interval_minutes=5,
            )
            run_id = store.record_source_watch_run(
                watch_id=watch_id,
                outcome="updated",
                started_at="2026-03-18T12:00:00+00:00",
                finished_at="2026-03-18T12:00:05+00:00",
                status_code=200,
                checksum_sha256="abc123",
            )

            self.assertGreater(watch_id, 0)
            self.assertGreater(run_id, 0)
            self.assertEqual(len(store.list_source_watches()), 1)
            self.assertEqual(store.list_source_watch_runs()[0]["watch_id"], watch_id)

    def test_pregame_predictions_can_be_scored_after_results_arrive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "store.sqlite3"
            store = OfficialCBBStore(db_path)
            store.initialize()

            store.replace_tournament_team_stats(
                season=2026,
                payload=_team_stats_payload(),
                team_stats_url="https://data.ncaa.com/prod/mml/2026/mobile/bracket_iq/ncaa_team_stats.json",
            )
            store.replace_tournament_bracket(
                season=2026,
                ncaa_season_year=2025,
                payload=_bracket_payload(first_round_final=False),
                official_bracket_url="https://sdataprod.ncaa.com/",
            )

            pregame_service = TournamentService(simulations=500, store=store, season=2026)
            pregame_bracket = pregame_service.build_bracket()
            self.assertIsNotNone(pregame_bracket)
            self.assertEqual(len(store.list_latest_pregame_predictions(2026)), 3)
            self.assertEqual(store.count_latest_pregame_predictions(2026), 3)
            self.assertEqual(len(store.list_bracket_prediction_evaluations(2026)), 0)

            store.replace_tournament_bracket(
                season=2026,
                ncaa_season_year=2025,
                payload=_bracket_payload(first_round_final=True),
                official_bracket_url="https://sdataprod.ncaa.com/",
            )

            settled_service = TournamentService(simulations=500, store=store, season=2026)
            evaluation = settled_service.evaluate_bracket()
            self.assertIsNotNone(evaluation)
            self.assertEqual(evaluation["evaluated_games"], 2)
            self.assertIn("simulation_settings", evaluation)
            self.assertLessEqual(evaluation["simulation_settings"]["optimal_simulations"], 10000)

            evaluation_rows = store.list_bracket_prediction_evaluations(2026)
            self.assertEqual(len(evaluation_rows), 2)
            self.assertTrue(all(row["predicted_at"] for row in evaluation_rows))

            monitor_rows = store.list_latest_derived_feature_snapshots(
                2026,
                "tournament_model_monitor",
                entity_type="game",
            )
            self.assertEqual(len(monitor_rows), 1)
            self.assertEqual(int(monitor_rows[0]["entity_id"]), 2026)
            self.assertIn('"target_pregame_accuracy": 0.75', monitor_rows[0]["values_json"])
            self.assertIn('"weights"', monitor_rows[0]["values_json"])
            self.assertIn('"simulation_settings"', monitor_rows[0]["values_json"])

            updated_bracket = settled_service.build_bracket()
            self.assertIsNotNone(updated_bracket)
            self.assertIn("simulation_settings", updated_bracket)
            second_round = updated_bracket["regions"][0]["rounds"][1]["matchups"][0]
            self.assertFalse(
                any(
                    "calibration check" in factor.lower()
                    for factor in second_round["explanation"]["factors"]
                )
            )

    def test_team_context_snapshots_feed_lineup_adjustments(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "store.sqlite3"
            store = OfficialCBBStore(db_path)
            store.initialize()
            store.register_source(
                slug="school-site",
                authority_level="school",
                name="Duke Athletics",
                base_url="https://goduke.com",
                allowed_hosts=["goduke.com"],
            )
            store.replace_tournament_team_stats(
                season=2026,
                payload=_team_stats_payload(),
                team_stats_url="https://data.ncaa.com/prod/mml/2026/mobile/bracket_iq/ncaa_team_stats.json",
            )
            duke_row = next(
                row for row in store.list_teams(limit=20) if row["display_name"] == "Duke"
            )

            roster_path = Path(tmp) / "duke-roster.html"
            roster_path.write_text(_roster_html(), encoding="utf-8")
            notes_path = Path(tmp) / "duke-notes.html"
            notes_path.write_text(_notes_html(), encoding="utf-8")

            store.ingest_file_snapshot(
                source_slug="school-site",
                path=roster_path,
                url="https://goduke.com/sports/mens-basketball/roster",
                title="Duke roster",
                season=2026,
                team_id=int(duke_row["id"]),
                parser_hint="team_roster_html",
            )
            store.ingest_file_snapshot(
                source_slug="school-site",
                path=notes_path,
                url="https://goduke.com/news/2026/03/20/game-notes.aspx",
                title="Duke notes",
                season=2026,
                team_id=int(duke_row["id"]),
                parser_hint="official_notes_html",
            )

            TeamContextService(store).refresh_for_season(2026)

            roster_rows = store.list_team_roster_members(int(duke_row["id"]), 2026)
            self.assertEqual(len([row for row in roster_rows if row["active_on_roster"]]), 3)

            availability_rows = store.list_team_availability_reports(int(duke_row["id"]), 2026)
            self.assertEqual(len(availability_rows), 2)
            self.assertEqual(availability_rows[0]["status"], "limited")
            self.assertEqual(availability_rows[1]["status"], "out")

            derived_rows = store.list_latest_derived_feature_snapshots(
                2026,
                TeamContextService.LINEUP_FEATURE_SET,
            )
            duke_feature = next(
                row for row in derived_rows if int(row["entity_id"]) == int(duke_row["id"])
            )
            duke_values = json.loads(duke_feature["values_json"])
            self.assertEqual(duke_values["signal_mode"], "official")
            self.assertEqual(duke_values["unavailable_players"], 1)
            self.assertEqual(duke_values["limited_players"], 1)

            store.replace_tournament_bracket(
                season=2026,
                ncaa_season_year=2025,
                payload=_bracket_payload(first_round_final=False),
                official_bracket_url="https://sdataprod.ncaa.com/",
            )
            bracket = TournamentService(simulations=500, store=store, season=2026).build_bracket()
            self.assertIsNotNone(bracket)
            first_matchup = bracket["regions"][0]["rounds"][0]["matchups"][0]
            self.assertTrue(
                any(
                    "lineup signal" in factor.lower()
                    and "official championship reporting" in factor.lower()
                    for factor in first_matchup["explanation"]["factors"]
                )
            )

    def test_team_context_infers_lineup_from_recent_player_usage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "store.sqlite3"
            store = OfficialCBBStore(db_path)
            store.initialize()
            store.replace_tournament_team_stats(
                season=2026,
                payload=_team_stats_payload(),
                team_stats_url="https://data.ncaa.com/prod/mml/2026/mobile/bracket_iq/ncaa_team_stats.json",
            )
            duke_row = next(
                row for row in store.list_teams(limit=20) if row["display_name"] == "Duke"
            )
            opponent_id = store.upsert_team(display_name="Wake Forest", school_slug="wake-forest")
            team_season_id = store.upsert_team_season(team_id=int(duke_row["id"]), season=2026)
            cooper_id = store.upsert_player(
                full_name="Cooper Flagg",
                position="G/F",
                class_year="FR",
            )
            tyrese_id = store.upsert_player(
                full_name="Tyrese Proctor",
                position="G",
                class_year="SR",
            )
            maliq_id = store.upsert_player(full_name="Maliq Brown", position="F", class_year="SR")
            for player_id, jersey_number, position in [
                (cooper_id, "1", "G/F"),
                (tyrese_id, "5", "G"),
                (maliq_id, "21", "F"),
            ]:
                store.add_roster_member(
                    team_season_id=team_season_id,
                    player_id=player_id,
                    jersey_number=jersey_number,
                    position=position,
                )

            for index, date in enumerate(
                [
                    "2026-02-20T19:00:00",
                    "2026-02-24T19:00:00",
                    "2026-02-28T19:00:00",
                    "2026-03-04T19:00:00",
                    "2026-03-08T19:00:00",
                ],
                start=1,
            ):
                game_id = store.upsert_game(
                    season=2026,
                    ncaa_game_id=f"duke-usage-{index}",
                    scheduled_at=date,
                    status="final",
                    home_team_id=int(duke_row["id"]),
                    away_team_id=opponent_id,
                    winning_team_id=int(duke_row["id"]),
                )
                store.record_player_game_stats(
                    game_id=game_id,
                    team_id=int(duke_row["id"]),
                    player_id=cooper_id,
                    stats={"started": 1, "minutes": "34", "points": 19 + index},
                )
                if index <= 3:
                    store.record_player_game_stats(
                        game_id=game_id,
                        team_id=int(duke_row["id"]),
                        player_id=tyrese_id,
                        stats={"started": 1, "minutes": str(31 - index), "points": 13},
                    )
                    maliq_minutes = ["27", "26", "25"][index - 1]
                else:
                    maliq_minutes = ["12", "8"][index - 4]
                store.record_player_game_stats(
                    game_id=game_id,
                    team_id=int(duke_row["id"]),
                    player_id=maliq_id,
                    stats={"started": 1, "minutes": maliq_minutes, "points": 8},
                )

            TeamContextService(store).refresh_for_season(2026)

            derived_rows = store.list_latest_derived_feature_snapshots(
                2026,
                TeamContextService.LINEUP_FEATURE_SET,
            )
            duke_feature = next(
                row for row in derived_rows if int(row["entity_id"]) == int(duke_row["id"])
            )
            duke_values = json.loads(duke_feature["values_json"])
            self.assertEqual(duke_values["signal_mode"], "inferred")
            self.assertGreater(duke_values["signal_confidence"], 0.0)
            self.assertGreaterEqual(duke_values["inferred_unavailable_players"], 1)
            self.assertGreaterEqual(duke_values["inferred_limited_players"], 1)
            self.assertLess(duke_values["rating_delta"], 0.0)

            store.replace_tournament_bracket(
                season=2026,
                ncaa_season_year=2025,
                payload=_bracket_payload(first_round_final=False),
                official_bracket_url="https://sdataprod.ncaa.com/",
            )
            bracket = TournamentService(simulations=500, store=store, season=2026).build_bracket()
            self.assertIsNotNone(bracket)
            first_matchup = bracket["regions"][0]["rounds"][0]["matchups"][0]
            self.assertTrue(
                any(
                    "lineup signal" in factor.lower()
                    and "inferred public participation data" in factor.lower()
                    for factor in first_matchup["explanation"]["factors"]
                )
            )


if __name__ == "__main__":
    unittest.main()
