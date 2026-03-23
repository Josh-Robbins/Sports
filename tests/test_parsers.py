import unittest

from official_cbb.parsers import merge_espn_scoreboard_into_ncaa_bracket_payload


class ESPNScoreboardMergeTests(unittest.TestCase):
    def test_espn_final_state_overrides_stale_live_bracket_state(self) -> None:
        bracket_payload = {
            "data": {
                "mmlContests": [
                    {
                        "startDate": "03/22/2026",
                        "bracketId": 50,
                        "gameState": "I",
                        "gameStateCode": 3,
                        "gamestateDisplay": "2nd",
                        "statusCodeDisplay": "live",
                        "currentPeriod": "2nd",
                        "contestClock": "08:52",
                        "period": 2,
                        "teams": [
                            {
                                "nameShort": "Texas Tech",
                                "nickname": "Red Raiders",
                                "score": 49,
                                "isWinner": False,
                            },
                            {
                                "nameShort": "Alabama",
                                "nickname": "Crimson Tide",
                                "score": 74,
                                "isWinner": False,
                            },
                        ],
                    }
                ]
            }
        }
        espn_payload = {
            "events": [
                {
                    "date": "2026-03-23T02:08:00Z",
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
                                    "winner": True,
                                    "score": "90",
                                    "team": {
                                        "displayName": "Alabama Crimson Tide",
                                        "shortDisplayName": "Alabama",
                                        "location": "Alabama",
                                        "name": "Crimson Tide",
                                    },
                                },
                                {
                                    "homeAway": "away",
                                    "winner": False,
                                    "score": "65",
                                    "team": {
                                        "displayName": "Texas Tech Red Raiders",
                                        "shortDisplayName": "Texas Tech",
                                        "location": "Texas Tech",
                                        "name": "Red Raiders",
                                    },
                                },
                            ]
                        }
                    ],
                }
            ]
        }

        merged = merge_espn_scoreboard_into_ncaa_bracket_payload(bracket_payload, espn_payload)
        contest = merged["data"]["mmlContests"][0]

        self.assertEqual(contest["gameState"], "F")
        self.assertEqual(contest["gameStateCode"], 4)
        self.assertEqual(contest["statusCodeDisplay"], "final")
        self.assertEqual(contest["gamestateDisplay"], "Final")
        self.assertEqual(contest["currentPeriod"], "FINAL")
        self.assertEqual(contest["contestClock"], "")
        self.assertEqual(contest["teams"][0]["score"], 65)
        self.assertFalse(contest["teams"][0]["isWinner"])
        self.assertEqual(contest["teams"][1]["score"], 90)
        self.assertTrue(contest["teams"][1]["isWinner"])


if __name__ == "__main__":
    unittest.main()
