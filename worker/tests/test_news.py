import pytest

from live_worker.sources import SourceError, parse_news


def article(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "id": "a1",
        "headline": "Duke storms past Kentucky in a thrilling win",
        "description": "Duke controlled the second half and closed out a strong win.",
        "published": "2026-03-20T12:00:00Z",
        "links": {"web": {"href": "https://www.espn.com/story/a1"}},
        "categories": [{"description": "Duke", "team": {"description": "Duke"}}],
    }
    base.update(overrides)
    return base


def test_parse_news_scores_headlines_and_finds_teams() -> None:
    payload = {
        "articles": [
            article(),
            article(
                id="a2",
                headline="Kentucky falls apart in an ugly loss",
                description="A difficult night for Kentucky ends in a double-digit defeat.",
                categories=[],
            ),
            article(),
        ]
    }

    items = parse_news(payload, ["Duke", "Kentucky"])

    assert len(items) == 2
    assert items[0].id == "a1"
    assert items[0].sentiment > 0
    assert items[0].sentiment_label == "positive"
    assert "Duke" in items[0].teams
    assert items[0].url == "https://www.espn.com/story/a1"
    assert items[1].sentiment < 0
    assert items[1].sentiment_label == "negative"
    assert "Kentucky" in items[1].teams


def test_parse_news_rejects_an_empty_feed() -> None:
    with pytest.raises(SourceError, match="no articles"):
        parse_news({"articles": []}, ["Duke"])
