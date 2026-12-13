# Feature Source Map

This map intentionally uses shared, no-key sources that can cover the full field year after year.

## Observed From Shared Sources

| Feature | Level | Source | Reliability Rule |
| --- | --- | --- | --- |
| Official tournament bracket | tournament | NCAA.com | NCAA is source of truth |
| Tournament schedules and final results | game | NCAA.com / stats.ncaa.org | NCAA is source of truth |
| Tournament team stats | team | NCAA.com / stats.ncaa.org | NCAA is source of truth |
| Player participation from tournament box scores | game/player | NCAA.com / stats.ncaa.org | NCAA is source of truth |
| Play-by-play | game/event | NCAA live stats pages when available | NCAA is source of truth |
| Year-round team directory | team | ESPN public site APIs | shared no-key directory coverage |
| Year-round scoreboard checks | game | ESPN public site APIs | shared no-key coverage |
| Rankings and poll context | team | ESPN public site APIs | shared no-key coverage |
| News and status breadcrumbs | team/player | ESPN public site APIs | signal only, not official injury truth |

## Derived Internally

| Feature | Level | Derivation |
| --- | --- | --- |
| Team power rating | team | derived from official box scores and season stats |
| Recent form | team | rolling windows over official game results |
| Fatigue score | team/player | rest days, recent minutes, overtime, travel inputs |
| Expected minutes | player | recent participation and any captured public status notes |
| Availability probability | player | recent participation plus any captured public status notes |
| Style profile | team | shot mix, pace, turnover, rebound, foul patterns from official stats |
| Matchup advantage score | game | compare derived team style profiles |

## Officially Unavailable Or Often Missing

These should remain null or unknown until a stable, shared source exists.

- NCAA-wide official injury feed
- public NCAA-wide roster feed for every team
- probable / questionable / doubtful at nationwide scale
- expected starting lineup for every game
- player minute cap
- player pain / health severity
- private practice participation

## Current Reference URLs

- NCAA official bracket: <https://www.ncaa.com/march-madness-live/bracket>
- NCAA DI men's basketball stats landing page: <https://www.ncaa.com/stats/basketball-men/d1>
- ESPN men's college basketball scoreboard API: <https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard>
- ESPN men's college basketball teams API: <https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/teams>
- NCAA media/stats manual: <https://www.ncaa.com/_flysystem/public-s3/files/MC_Stats_Manual.pdf>
