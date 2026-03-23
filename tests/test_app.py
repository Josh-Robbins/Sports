import json
import tempfile
import unittest
import urllib.parse
from pathlib import Path

from fastapi.testclient import TestClient

from official_cbb.app import create_app
from official_cbb.http_client import FetchedDocument
from official_cbb.settings import AppSettings
from official_cbb.store import OfficialCBBStore


class FakeHTTPClient:
    def __init__(self) -> None:
        self.second_round_result: str | None = None

    def fetch(
        self,
        url: str,
        *,
        params=None,
        headers=None,
        follow_redirects=None,
    ) -> FetchedDocument:
        if "sdataprod.ncaa.com" in url:
            query_url = url
            if params:
                query_url = f"{url}?{urllib.parse.urlencode(params)}"
            bracket_payload = {
                "data": {
                    "mmlContests": [
                        {
                            "startDate": "03/20/2026",
                            "contestId": 1,
                            "championshipId": 6393,
                            "startTimeEpoch": 1774000000,
                            "hasStartTime": True,
                            "bracketId": 201,
                            "gameState": "F",
                            "gameStateCode": 3,
                            "gamestateDisplay": "Final",
                            "statusCodeDisplay": "final",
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
                                    "score": 78,
                                    "color": "#001A57",
                                    "nickname": "Blue Devils",
                                    "wins": 30,
                                    "losses": 3,
                                    "ncaaOrgId": 150,
                                    "seed": 1,
                                    "name6Char": "DUKE",
                                    "seoname": "duke",
                                    "nameShort": "Duke",
                                    "isWinner": True,
                                },
                                {
                                    "isTop": False,
                                    "isHome": True,
                                    "score": 67,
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
                            "gameState": "F",
                            "gameStateCode": 3,
                            "gamestateDisplay": "Final",
                            "statusCodeDisplay": "final",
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
                                    "score": 64,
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
                                    "score": 66,
                                    "color": "#4D1979",
                                    "nickname": "Horned Frogs",
                                    "wins": 22,
                                    "losses": 11,
                                    "ncaaOrgId": 902,
                                    "seed": 9,
                                    "name6Char": "TCU",
                                    "seoname": "tcu",
                                    "nameShort": "TCU",
                                    "isWinner": True,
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
                            "gameState": "F" if self.second_round_result else "P",
                            "gameStateCode": 3 if self.second_round_result else 1,
                            "gamestateDisplay": "Final" if self.second_round_result else "",
                            "statusCodeDisplay": "final" if self.second_round_result else "pre",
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
                            "teams": (
                                [
                                    {
                                        "isTop": True,
                                        "isHome": False,
                                        "score": 72 if self.second_round_result == "Duke" else 68,
                                        "color": "#001A57",
                                        "nickname": "Blue Devils",
                                        "wins": 31,
                                        "losses": 3,
                                        "ncaaOrgId": 150,
                                        "seed": 1,
                                        "name6Char": "DUKE",
                                        "seoname": "duke",
                                        "nameShort": "Duke",
                                        "isWinner": self.second_round_result == "Duke",
                                    },
                                    {
                                        "isTop": False,
                                        "isHome": True,
                                        "score": 74 if self.second_round_result == "TCU" else 67,
                                        "color": "#4D1979",
                                        "nickname": "Horned Frogs",
                                        "wins": 23,
                                        "losses": 11,
                                        "ncaaOrgId": 902,
                                        "seed": 9,
                                        "name6Char": "TCU",
                                        "seoname": "tcu",
                                        "nameShort": "TCU",
                                        "isWinner": self.second_round_result == "TCU",
                                    },
                                ]
                                if self.second_round_result
                                else []
                            ),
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
            return FetchedDocument(
                url=query_url,
                content=json.dumps(bracket_payload).encode("utf-8"),
                content_type="application/json",
                status_code=200,
            )
        if "ncaa_team_stats.json" in url:
            team_stats_payload = {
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
            return FetchedDocument(
                url=url,
                content=json.dumps(team_stats_payload).encode("utf-8"),
                content_type="application/json",
                status_code=200,
            )
        if "site.api.espn.com" in url and "scoreboard" in url:
            scoreboard_payload = {"events": []}
            if self.second_round_result:
                scoreboard_payload["events"].append(
                    {
                        "date": "2026-03-22T23:00:00Z",
                        "status": {
                            "period": 2,
                            "displayClock": "0:00",
                            "type": {
                                "state": "post",
                                "detail": "Final",
                                "shortDetail": "Final",
                            },
                        },
                        "competitions": [
                            {
                                "competitors": [
                                    {
                                        "homeAway": "home",
                                        "winner": self.second_round_result == "TCU",
                                        "score": (
                                            "74" if self.second_round_result == "TCU" else "67"
                                        ),
                                        "team": {
                                            "displayName": "TCU Horned Frogs",
                                            "shortDisplayName": "TCU",
                                            "location": "TCU",
                                            "name": "Horned Frogs",
                                            "color": "4D1979",
                                        },
                                    },
                                    {
                                        "homeAway": "away",
                                        "winner": self.second_round_result == "Duke",
                                        "score": (
                                            "72" if self.second_round_result == "Duke" else "68"
                                        ),
                                        "team": {
                                            "displayName": "Duke Blue Devils",
                                            "shortDisplayName": "Duke",
                                            "location": "Duke",
                                            "name": "Blue Devils",
                                            "color": "001A57",
                                        },
                                    },
                                ]
                            }
                        ],
                    }
                )
            return FetchedDocument(
                url=url,
                content=json.dumps(scoreboard_payload).encode("utf-8"),
                content_type="application/json",
                status_code=200,
            )
        return FetchedDocument(
            url=url,
            content=(
                b"<html><head><title>Official Test Page</title></head>"
                b"<body><h1>Bracket</h1><h2>Round 1</h2></body></html>"
            ),
            content_type="text/html",
            status_code=200,
        )

    def close(self) -> None:
        return None


class FastAPITests(unittest.TestCase):
    def test_startup_backfills_lineup_context_for_existing_tournament_data(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "api.sqlite3"
            snapshots_dir = Path(tmp) / "snapshots"
            store = OfficialCBBStore(db_path=db_path, snapshots_dir=snapshots_dir)
            store.initialize()
            store.seed_default_sources()
            store.replace_tournament_team_stats(
                season=2026,
                payload=json.loads(
                    FakeHTTPClient()
                    .fetch(
                        "https://data.ncaa.com/prod/mml/2026/mobile/bracket_iq/ncaa_team_stats.json"
                    )
                    .content
                    .decode("utf-8")
                ),
                team_stats_url="https://data.ncaa.com/prod/mml/2026/mobile/bracket_iq/ncaa_team_stats.json",
            )
            self.assertEqual(
                len(
                    store.list_latest_derived_feature_snapshots(
                        2026,
                        "team_lineup_context",
                        entity_type="team",
                    )
                ),
                0,
            )

            settings = AppSettings(
                db_path=str(db_path),
                snapshots_dir=str(snapshots_dir),
                watch_scheduler_enabled=False,
            )
            app = create_app(settings)

            with TestClient(app) as client:
                seeded = client.post("/watches/seed-year-round")
                self.assertEqual(seeded.status_code, 200)
                self.assertEqual(len(seeded.json()), 8)

                readiness = client.get("/source-coverage/readiness?season=2026")
                self.assertEqual(readiness.status_code, 200)
                readiness_body = readiness.json()
                self.assertEqual(readiness_body["teams_with_team_stats"], 4)
                self.assertEqual(readiness_body["teams_with_lineup_context"], 4)
                self.assertTrue(readiness_body["ready"])
                self.assertEqual(readiness_body["missing_teams"], [])

    def test_health_sources_teams_and_snapshot_ingest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = AppSettings(
                db_path=str(Path(tmp) / "api.sqlite3"),
                snapshots_dir=str(Path(tmp) / "snapshots"),
                watch_scheduler_enabled=False,
            )
            app = create_app(settings)

            with TestClient(app) as client:
                fake_http_client = FakeHTTPClient()
                app.state.http_client = fake_http_client

                health = client.get("/healthz")
                self.assertEqual(health.status_code, 200)
                self.assertEqual(health.json()["status"], "ok")
                self.assertEqual(health.json()["source_count"], 2)
                self.assertEqual(health.headers["x-content-type-options"], "nosniff")
                self.assertEqual(health.headers["x-frame-options"], "DENY")
                self.assertTrue(health.headers["x-request-id"])

                root = client.get("/", follow_redirects=False)
                self.assertEqual(root.status_code, 307)
                self.assertEqual(root.headers["location"], "/dashboard")

                root_head = client.head("/", follow_redirects=False)
                self.assertEqual(root_head.status_code, 307)
                self.assertEqual(root_head.headers["location"], "/dashboard")

                sources = client.get("/sources")
                self.assertEqual(sources.status_code, 200)
                self.assertEqual(
                    {row["slug"] for row in sources.json()},
                    {"ncaa", "espn"},
                )

                team = client.post(
                    "/teams",
                    json={
                        "display_name": "Duke",
                        "school_slug": "duke",
                        "conference": "ACC",
                    },
                )
                self.assertEqual(team.status_code, 200)
                self.assertEqual(team.json()["display_name"], "Duke")

                teams = client.get("/teams")
                self.assertEqual(teams.status_code, 200)
                self.assertEqual(len(teams.json()), 1)

                snapshot = client.post(
                    "/snapshots/fetch",
                    json={
                        "source_slug": "ncaa",
                        "url": "https://www.ncaa.com/test-page",
                    },
                )
                self.assertEqual(snapshot.status_code, 200)
                body = snapshot.json()
                self.assertEqual(body["snapshot"]["source_slug"], "ncaa")
                self.assertEqual(body["parsed_summary"]["title"], "Official Test Page")

                snapshots = client.get("/snapshots")
                self.assertEqual(snapshots.status_code, 200)
                self.assertEqual(len(snapshots.json()), 1)

                watch = client.post(
                    "/watches",
                    json={
                        "source_slug": "ncaa",
                        "url": "https://www.ncaa.com/test-page",
                        "label": "Official test watch",
                        "poll_interval_minutes": 5,
                    },
                )
                self.assertEqual(watch.status_code, 200)
                watch_id = watch.json()["id"]

                watches = client.get("/watches")
                self.assertEqual(watches.status_code, 200)
                self.assertEqual(len(watches.json()), 1)

                watch_run = client.post(f"/watches/{watch_id}/run")
                self.assertEqual(watch_run.status_code, 200)
                self.assertEqual(watch_run.json()["outcome"], "updated")

                watch_runs = client.get("/watch-runs")
                self.assertEqual(watch_runs.status_code, 200)
                self.assertEqual(len(watch_runs.json()), 1)

                stream_health = client.get("/stream-health")
                self.assertEqual(stream_health.status_code, 200)
                self.assertEqual(stream_health.json()["status"], "ok")
                self.assertEqual(stream_health.json()["healthy_watch_count"], 1)

                refresh = client.post(
                    "/stream/refresh",
                    json={
                        "force_all_watches": True,
                        "include_tournament_sync": False,
                        "create_checkpoint": True,
                        "checkpoint_label": "UI refresh",
                    },
                )
                self.assertEqual(refresh.status_code, 200)
                self.assertEqual(refresh.json()["status"], "ok")
                self.assertEqual(refresh.json()["refreshed_watch_count"], 1)
                self.assertEqual(refresh.json()["checkpoint"]["label"], "UI refresh")

                checkpoint = client.post(
                    "/checkpoints",
                    json={"label": "Current official state"},
                )
                self.assertEqual(checkpoint.status_code, 200)
                checkpoint_id = checkpoint.json()["id"]

                checkpoints = client.get("/checkpoints")
                self.assertEqual(checkpoints.status_code, 200)
                self.assertEqual(len(checkpoints.json()), 2)

                checkpoint_detail = client.get(f"/checkpoints/{checkpoint_id}")
                self.assertEqual(checkpoint_detail.status_code, 200)
                self.assertEqual(len(checkpoint_detail.json()["entries"]), 1)

                seeded = client.post("/watches/seed-year-round")
                self.assertEqual(seeded.status_code, 200)
                self.assertEqual(len(seeded.json()), 8)

                sync = client.post(
                    "/tournaments/sync",
                    json={"season": 2026, "ncaa_season_year": 2025},
                )
                self.assertEqual(sync.status_code, 200)
                sync_body = sync.json()
                self.assertEqual(sync_body["season"], 2026)
                self.assertEqual(sync_body["bracket_summary"]["contest_count"], 3)
                self.assertEqual(sync_body["team_stats_summary"]["team_count"], 4)

                tournaments = client.get("/tournaments")
                self.assertEqual(tournaments.status_code, 200)
                self.assertEqual(len(tournaments.json()), 1)
                self.assertEqual(tournaments.json()[0]["season"], 2026)

                client_state = client.get("/client-state")
                self.assertEqual(client_state.status_code, 200)
                client_state_body = client_state.json()
                self.assertEqual(client_state_body["season"], 2026)
                self.assertTrue(client_state_body["board_revision"])
                self.assertEqual(
                    client_state_body["backend_loaded_revision"],
                    client_state_body["backend_source_revision"],
                )
                self.assertTrue(client_state_body["frontend_revision"])
                self.assertFalse(client_state_body["restart_required"])
                initial_board_revision = client_state_body["board_revision"]

                games = client.get("/tournaments/2026/games")
                self.assertEqual(games.status_code, 200)
                self.assertEqual(len(games.json()), 3)
                self.assertEqual(games.json()[0]["teams"][0]["display_name"], "Duke")

                team_stats = client.get("/tournaments/2026/team-stats")
                self.assertEqual(team_stats.status_code, 200)
                self.assertEqual(len(team_stats.json()), 4)
                self.assertEqual(team_stats.json()[0]["metric_set"], "ncaa_tournament_team_stats")

                source_coverage = client.get("/source-coverage/readiness?season=2026")
                self.assertEqual(source_coverage.status_code, 200)
                source_coverage_body = source_coverage.json()
                self.assertEqual(source_coverage_body["season"], 2026)
                self.assertEqual(source_coverage_body["total_teams"], 4)
                self.assertTrue(source_coverage_body["ready"])
                self.assertEqual(source_coverage_body["registered_sources"], ["espn", "ncaa"])
                self.assertEqual(source_coverage_body["missing_sources"], [])
                self.assertEqual(source_coverage_body["configured_watch_count"], 8)
                self.assertEqual(source_coverage_body["required_watch_count"], 8)
                self.assertEqual(source_coverage_body["missing_watch_labels"], [])
                self.assertEqual(source_coverage_body["teams_with_team_stats"], 4)
                self.assertEqual(source_coverage_body["teams_with_lineup_context"], 4)
                self.assertEqual(len(source_coverage_body["missing_teams"]), 0)

                bracket = client.get("/bracket?simulations=1000")
                self.assertEqual(bracket.status_code, 200)
                bracket_body = bracket.json()
                self.assertEqual(bracket_body["simulations"], 1000)
                self.assertEqual(
                    bracket_body["simulation_settings"]["selected_simulations"], 1000
                )
                self.assertEqual(
                    bracket_body["simulation_settings"]["requested_simulations"], 1000
                )
                self.assertFalse(bracket_body["simulation_settings"]["auto_mode"])
                self.assertTrue(bracket_body["regions"])
                first_matchup = bracket_body["regions"][0]["rounds"][0]["matchups"][0]
                self.assertEqual(first_matchup["team_a"]["name"], "Duke")
                self.assertEqual(first_matchup["team_b"]["name"], "Siena")
                self.assertEqual(first_matchup["state"]["status"], "final")
                self.assertTrue(first_matchup["state"]["is_official"])
                self.assertEqual(first_matchup["state"]["team_a_score"], 78)
                self.assertEqual(first_matchup["state"]["team_b_score"], 67)
                self.assertEqual(first_matchup["predicted_winner"]["name"], "Duke")
                second_round_matchup = bracket_body["regions"][0]["rounds"][1]["matchups"][0]
                self.assertEqual(second_round_matchup["team_a"]["name"], "Duke")
                self.assertEqual(second_round_matchup["team_b"]["name"], "TCU")
                self.assertGreater(
                    second_round_matchup["team_a"]["profile"]["rating"],
                    first_matchup["team_a"]["profile"]["rating"],
                )
                self.assertTrue(
                    any(
                        "completed games" in factor.lower()
                        for factor in second_round_matchup["explanation"]["factors"]
                    )
                )
                self.assertIsNone(second_round_matchup["prediction_result"])

                evaluation = client.get("/bracket/evaluation?simulations=1000")
                self.assertEqual(evaluation.status_code, 200)
                evaluation_body = evaluation.json()
                self.assertEqual(evaluation_body["season"], 2026)
                self.assertEqual(evaluation_body["evaluated_games"], 0)
                self.assertEqual(
                    evaluation_body["simulation_settings"]["selected_simulations"], 1000
                )
                self.assertEqual(evaluation_body["pick_accuracy"], 0.0)
                self.assertFalse(evaluation_body["round_metrics"])
                self.assertFalse(evaluation_body["seed_gap_metrics"])
                self.assertIn("overall_bias", evaluation_body["calibration"])
                self.assertNotIn("tuning", evaluation_body)

                model_activity = client.get("/model-activity")
                self.assertEqual(model_activity.status_code, 200)
                model_activity_body = model_activity.json()
                self.assertEqual(model_activity_body["season"], 2026)
                self.assertEqual(model_activity_body["run_count"], 0)
                self.assertEqual(model_activity_body["current_prediction_count"], 0)
                self.assertEqual(model_activity_body["evaluated_prediction_count"], 0)
                self.assertFalse(model_activity_body["recent_runs"])
                self.assertEqual(
                    model_activity_body["latest_monitor"]["evaluated_games"],
                    0,
                )
                self.assertEqual(
                    model_activity_body["latest_monitor"]["simulation_settings"][
                        "selected_simulations"
                    ],
                    1000,
                )

                published_bracket = client.post("/bracket/run?simulations=1000")
                self.assertEqual(published_bracket.status_code, 200)

                model_activity = client.get("/model-activity")
                self.assertEqual(model_activity.status_code, 200)
                model_activity_body = model_activity.json()
                self.assertEqual(model_activity_body["season"], 2026)
                self.assertEqual(model_activity_body["run_count"], 1)
                self.assertEqual(model_activity_body["current_prediction_count"], 1)
                self.assertEqual(model_activity_body["evaluated_prediction_count"], 0)
                self.assertTrue(model_activity_body["recent_runs"])
                self.assertEqual(
                    model_activity_body["recent_runs"][0]["matchup_count"],
                    1,
                )
                self.assertEqual(
                    model_activity_body["latest_monitor"]["evaluated_games"],
                    0,
                )
                self.assertEqual(
                    model_activity_body["latest_monitor"]["simulation_settings"][
                        "selected_simulations"
                    ],
                    1000,
                )

                predicted_winner_name = second_round_matchup["predicted_winner"]["name"]
                fake_http_client.second_round_result = (
                    "TCU" if predicted_winner_name == "Duke" else "Duke"
                )

                resync = client.post(
                    "/tournaments/sync",
                    json={"season": 2026, "ncaa_season_year": 2025},
                )
                self.assertEqual(resync.status_code, 200)

                updated_client_state = client.get("/client-state")
                self.assertEqual(updated_client_state.status_code, 200)
                updated_client_state_body = updated_client_state.json()
                self.assertNotEqual(
                    updated_client_state_body["board_revision"], initial_board_revision
                )

                resolved_bracket = client.get("/bracket?simulations=1000")
                self.assertEqual(resolved_bracket.status_code, 200)
                resolved_second_round = (
                    resolved_bracket.json()["regions"][0]["rounds"][1]["matchups"][0]
                )
                self.assertEqual(resolved_second_round["state"]["status"], "final")
                self.assertTrue(resolved_second_round["state"]["is_official"])
                self.assertIsNotNone(resolved_second_round["prediction_result"])
                self.assertEqual(
                    resolved_second_round["prediction_result"]["predicted_winner_name"],
                    predicted_winner_name,
                )
                self.assertFalse(resolved_second_round["prediction_result"]["was_correct"])
                self.assertEqual(
                    resolved_second_round["prediction_result"]["official_winner_name"],
                    fake_http_client.second_round_result,
                )

                evaluated_after_result = client.get("/bracket/evaluation?simulations=1000")
                self.assertEqual(evaluated_after_result.status_code, 200)
                evaluated_after_result_body = evaluated_after_result.json()
                self.assertEqual(evaluated_after_result_body["evaluated_games"], 1)
                self.assertEqual(evaluated_after_result_body["correct_picks"], 0)

                persisted_evaluation = client.get("/bracket/evaluation?simulations=1000")
                self.assertEqual(persisted_evaluation.status_code, 200)
                persisted_evaluation_body = persisted_evaluation.json()
                self.assertEqual(persisted_evaluation_body["evaluated_games"], 1)
                self.assertEqual(persisted_evaluation_body["correct_picks"], 0)

                post_result_model_activity = client.get("/model-activity")
                self.assertEqual(post_result_model_activity.status_code, 200)
                post_result_model_activity_body = post_result_model_activity.json()
                self.assertEqual(
                    post_result_model_activity_body["evaluated_prediction_count"],
                    1,
                )
                self.assertEqual(
                    post_result_model_activity_body["latest_monitor"]["evaluated_games"],
                    1,
                )
                self.assertEqual(
                    post_result_model_activity_body["latest_monitor"]["correct_picks"],
                    0,
                )

                app.state.backend_loaded_revision = "stale-process"
                stale_client_state = client.get("/client-state")
                self.assertEqual(stale_client_state.status_code, 200)
                stale_client_state_body = stale_client_state.json()
                self.assertEqual(
                    stale_client_state_body["backend_loaded_revision"], "stale-process"
                )
                self.assertTrue(stale_client_state_body["restart_required"])
                self.assertNotEqual(
                    stale_client_state_body["backend_loaded_revision"],
                    stale_client_state_body["backend_source_revision"],
                )

                auto_bracket = client.get("/bracket")
                self.assertEqual(auto_bracket.status_code, 200)
                auto_bracket_body = auto_bracket.json()
                self.assertTrue(auto_bracket_body["simulation_settings"]["auto_mode"])
                self.assertLessEqual(
                    auto_bracket_body["simulation_settings"]["optimal_simulations"], 10000
                )

                manual_override = client.get("/bracket?simulations=15000")
                self.assertEqual(manual_override.status_code, 200)
                manual_override_body = manual_override.json()
                self.assertEqual(manual_override_body["simulations"], 15000)
                self.assertEqual(
                    manual_override_body["simulation_settings"]["selected_simulations"],
                    15000,
                )

                dashboard = client.get("/dashboard")
                self.assertEqual(dashboard.status_code, 200)
                self.assertIn("Bracket Dashboard", dashboard.text)


if __name__ == "__main__":
    unittest.main()
