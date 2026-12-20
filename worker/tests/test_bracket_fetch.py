import json

import httpx
import pytest

from live_worker.sources import SourceError, fetch_bracket


def bracket_payload(games: int) -> dict[str, object]:
    return {
        "data": {
            "mmlContests": [
                {"bracketId": index, "round": {"roundNumber": 1}, "teams": []}
                for index in range(1, games + 1)
            ]
        }
    }


def client_for(
    calls: list[dict[str, str]], etag_by_name: dict[str, str], scores: int
) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        name = request.url.params.get("operationName", "")
        conditional = request.headers.get("if-none-match", "")
        calls.append({"name": name, "if_none_match": conditional})
        if conditional and conditional == etag_by_name.get(name):
            return httpx.Response(304, headers={"etag": conditional})
        payload = bracket_payload(scores if name == "scores_bracket_web" else 1)
        return httpx.Response(
            200,
            content=json.dumps(payload).encode(),
            headers={"etag": etag_by_name.get(name, "")},
        )

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_fetch_bracket_sends_both_etags_and_returns_304_when_nothing_changed() -> None:
    etag = json.dumps(
        {"official_bracket_web": '"off-1"', "scores_bracket_web": '"scores-1"'}
    )
    calls: list[dict[str, str]] = []
    etags = {"official_bracket_web": '"off-1"', "scores_bracket_web": '"scores-1"'}
    with client_for(calls, etags, 3) as client:
        fetched = fetch_bracket(client, 2026, 2025, etag=etag)

    assert fetched.status_code == 304
    assert fetched.body == b""
    assert fetched.etag == etag
    assert [call["if_none_match"] for call in calls] == ['"off-1"', '"scores-1"']


def test_fetch_bracket_refetches_a_304_query_when_the_other_changed() -> None:
    old = json.dumps({"official_bracket_web": '"off-1"', "scores_bracket_web": '"scores-1"'})
    calls: list[dict[str, str]] = []
    etags = {"official_bracket_web": '"off-1"', "scores_bracket_web": '"scores-2"'}
    with client_for(calls, etags, 4) as client:
        fetched = fetch_bracket(client, 2026, 2025, etag=old)

    assert fetched.status_code == 200
    payload = json.loads(fetched.body)
    assert len(payload["data"]["mmlContests"]) == 4
    assert json.loads(fetched.etag) == {
        "official_bracket_web": '"off-1"',
        "scores_bracket_web": '"scores-2"',
    }
    # Official answered 304 first, then fetched again with no condition.
    assert calls[0] == {"name": "official_bracket_web", "if_none_match": '"off-1"'}
    assert calls[1] == {"name": "scores_bracket_web", "if_none_match": '"scores-1"'}
    assert calls[2] == {"name": "official_bracket_web", "if_none_match": ""}


def test_fetch_bracket_rejects_an_error_payload() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, content=b'{"errors":[{"message":"bad hash"}]}')

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(SourceError, match="error payload"):
            fetch_bracket(client, 2026, 2025, etag="")
