# -*- coding: utf-8 -*-
"""Stack Overflow channel: gzip handling, parsing, limit clamp, error mapping (no network)."""

import gzip
import io
import json
import urllib.error
from urllib.parse import parse_qs, urlsplit

import pytest

from autoresearch.channels import stackoverflow as so
from autoresearch.channels.stackoverflow import StackOverflowChannel
from autoresearch.runtime.dispatch import cooldown, run_action
from autoresearch.runtime.result import ReachError

QUESTION = {
    "tags": ["python", "python-asyncio"],
    "owner": {"display_name": "J&ouml;rg", "user_id": 1},
    "is_answered": True, "view_count": 221605, "accepted_answer_id": 27436735, "answer_count": 13,
    "score": 400, "last_activity_date": 1731220227, "creation_date": 1418346237,
    "question_id": 27435284, "link": "https://stackoverflow.com/questions/27435284/multiprocessing-vs-asyncio",
    "title": "multiprocessing vs &quot;asyncio&quot;",
}
PAYLOAD = {"items": [QUESTION], "has_more": True, "quota_max": 300, "quota_remaining": 290}


@pytest.fixture
def respond(monkeypatch):
    seen = []

    def install(body=None, error=None):
        def fake(url, *, timeout, headers=None, **kw):
            seen.append({"url": url, "headers": headers})
            if error is not None:
                raise error
            return body
        monkeypatch.setattr(so, "http_request", fake)
        return seen
    return install


def _gz(obj):
    return gzip.compress(json.dumps(obj).encode())


def test_search_decodes_gzip_and_shapes_items(respond):
    seen = respond(_gz(PAYLOAD))
    out = run_action(StackOverflowChannel(), "search", {"query": "python asyncio", "limit": 3})
    assert out["ok"] is True and out["backend"] == "stackexchange-api"
    [item] = out["items"]
    assert item["title"] == 'multiprocessing vs "asyncio"'
    assert item["author"] == "Jörg"
    assert item["url"] == QUESTION["link"]
    assert item["published_at"] == "2014-12-12T01:03:57Z"
    assert item["text"] == "score 400 · 13 answers · tags: python, python-asyncio"
    assert item["raw"]["question_id"] == 27435284 and item["raw"]["is_answered"] is True
    assert item["raw"]["tags"] == ["python", "python-asyncio"]
    query = parse_qs(urlsplit(seen[0]["url"]).query)
    assert query["q"] == ["python asyncio"] and query["site"] == ["stackoverflow"]
    assert query["pagesize"] == ["3"]
    assert "github.com/Code7unner/autoresearch" in seen[0]["headers"]["User-Agent"]


def test_plain_json_body_is_accepted(respond):
    respond(json.dumps(PAYLOAD).encode())
    out = run_action(StackOverflowChannel(), "search", {"query": "x"})
    assert out["ok"] is True and len(out["items"]) == 1


def test_search_clamps_limit(respond):
    seen = respond(_gz({"items": [QUESTION] * 100}))
    out = run_action(StackOverflowChannel(), "search", {"query": "x", "limit": 999})
    assert len(out["items"]) == so._MAX_LIMIT
    assert parse_qs(urlsplit(seen[0]["url"]).query)["pagesize"] == [str(so._MAX_LIMIT)]


def test_gzip_bomb_is_capped(monkeypatch):
    monkeypatch.setattr(so, "_MAX_DECODED_BYTES", 1000)
    with pytest.raises(ReachError) as exc:
        so._gunzip(gzip.compress(b"0" * 5000))
    assert exc.value.code == "UPSTREAM_BROKEN"


def _http_error(code, body=None):
    fp = io.BytesIO(_gz(body)) if body is not None else None
    return urllib.error.HTTPError("https://api.stackexchange.com/2.3/search/advanced", code, "err", {}, fp)


def test_429_is_upstream_broken_without_channel_cooldown(respond):
    respond(error=_http_error(429))
    out = run_action(StackOverflowChannel(), "search", {"query": "x"})
    assert out["error"]["code"] == "UPSTREAM_BROKEN"
    assert cooldown("stackoverflow") is None


def test_404_is_not_found(respond):
    respond(error=_http_error(404))
    assert run_action(StackOverflowChannel(), "search", {"query": "x"})["error"]["code"] == "NOT_FOUND"


@pytest.mark.parametrize("name,expected", [("bad_parameter", "BAD_INPUT"), ("throttle_violation", "UPSTREAM_BROKEN")])
def test_400_error_body_is_mapped(respond, name, expected):
    respond(error=_http_error(400, {"error_id": 400, "error_name": name, "error_message": "detail"}))
    out = run_action(StackOverflowChannel(), "search", {"query": "x"})
    assert out["error"]["code"] == expected
