DEFAULT_SOURCES = [
    {
        "slug": "ncaa",
        "authority_level": "ncaa",
        "name": "NCAA Official",
        "base_url": "https://www.ncaa.com",
        "allowed_hosts": [
            "ncaa.com",
            "stats.ncaa.org",
            "mmldata.ncaa.com",
            "data.ncaa.com",
            "sdataprod.ncaa.com",
        ],
        "notes": (
            "Official NCAA statistics, bracket, championship pages, and public NCAA "
            "tournament data feeds."
        ),
    },
    {
        "slug": "espn",
        "authority_level": "media",
        "name": "ESPN Public API",
        "base_url": "https://site.api.espn.com",
        "allowed_hosts": [
            "site.api.espn.com",
            "espn.com",
        ],
        "notes": (
            "Public no-key ESPN site APIs for year-round team directory, scoreboard, "
            "rankings, event summary, and news coverage."
        ),
    },
]


DEFAULT_YEAR_ROUND_WATCHES = [
    {
        "source_slug": "ncaa",
        "url": "https://www.ncaa.com/scoreboard/basketball-men/d1",
        "label": "Official NCAA DI men's scoreboard",
        "watch_type": "scoreboard",
        "parser_hint": "ncaa_scoreboard_html",
        "poll_interval_minutes": 15,
    },
    {
        "source_slug": "ncaa",
        "url": "https://www.ncaa.com/stats/basketball-men/d1",
        "label": "Official NCAA DI men's stats index",
        "watch_type": "stats",
        "parser_hint": "ncaa_stats_index_html",
        "poll_interval_minutes": 240,
    },
    {
        "source_slug": "ncaa",
        "url": "https://www.ncaa.com/standings/basketball-men/d1",
        "label": "Official NCAA DI men's standings",
        "watch_type": "standings",
        "parser_hint": "ncaa_standings_html",
        "poll_interval_minutes": 240,
    },
    {
        "source_slug": "ncaa",
        "url": "https://www.ncaa.com/rankings/basketball-men/d1/ncaa-mens-basketball-net-rankings",
        "label": "Official NCAA men's NET rankings",
        "watch_type": "rankings",
        "parser_hint": "ncaa_rankings_html",
        "poll_interval_minutes": 240,
    },
    {
        "source_slug": "espn",
        "url": "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard",
        "label": "ESPN men's college basketball scoreboard API",
        "watch_type": "scoreboard_api",
        "parser_hint": "espn_scoreboard_json",
        "poll_interval_minutes": 15,
    },
    {
        "source_slug": "espn",
        "url": "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/teams",
        "label": "ESPN men's college basketball teams API",
        "watch_type": "teams_api",
        "parser_hint": "espn_teams_json",
        "poll_interval_minutes": 720,
    },
    {
        "source_slug": "espn",
        "url": "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/rankings",
        "label": "ESPN men's college basketball rankings API",
        "watch_type": "rankings_api",
        "parser_hint": "espn_rankings_json",
        "poll_interval_minutes": 240,
    },
    {
        "source_slug": "espn",
        "url": "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/news",
        "label": "ESPN men's college basketball news API",
        "watch_type": "news_api",
        "parser_hint": "espn_news_json",
        "poll_interval_minutes": 120,
    },
]
