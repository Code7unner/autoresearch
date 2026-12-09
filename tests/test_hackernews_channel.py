# -*- coding: utf-8 -*-
"""Hacker News channel: Algolia search/read shaping, target parsing, error mapping (no network)."""

import json
import urllib.error
from urllib.parse import parse_qs, urlsplit

import pytest

from autoresearch.channels import hackernews as hn
from autoresearch.channels.hackernews import HackerNewsChannel, parse_item_id
from autoresearch.runtime.dispatch import run_action
from autoresearch.runtime.result import ReachError

SEARCH = {
    "hits": [
        {"objectID": "22238335", "title": "Why Discord is switching from Go to Rust",
         "url": "https://blog.discordapp.com/why-discord", "author": "Sikul", "points": 1582,
         "num_comments": 642, "created_at": "2020-02-04T17:30:40Z", "story_text": None},
        {"objectID": "100", "title": "Ask HN: Rust or Go?", "url": None, "author": "asker",
         "points": 10, "num_comments": 3, "created_at": "2021-01-01T00:00:00Z",
         "story_text": "<p>Which one &amp; why?</p>"},
    ]
}


def _comment(n, children=()):
    return {"id": n, "author": f"u{n}", "text": f"<p>c{n} &gt; x</p>", "created_at": "2006-10-09T19:51:01.000Z",
            "children": list(children)}


ITEM = {
    "id": 1, "type": "story", "title": "Y Combinator", "url": "http://ycombinator.com", "author": "pg",
    "points": 57, "created_at": "2006-10-09T18:21:51.000Z", "text": None, "parent_id": None, "story_id": 1,
    "children": [_comment(2, [_comment(3, [_comment(4, [_comment(5)])])])],
}


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def install(payload=None, error=None):
        def fake(url, *, timeout, headers=None, **kw):
            seen.append({"url": url, "timeout": timeout, "headers": headers})
            if error is not None:
                raise error
            return json.dumps(payload).encode()
        monkeypatch.setattr(hn, "http_request", fake)
        return seen
    return install


def _http_error(code):
    return urllib.error.HTTPError("https://hn.algolia.com/api/v1/x", code, "err", {}, None)


def test_can_handle_matches_only_hn():
    ch = HackerNewsChannel()
    assert ch.can_handle("https://news.ycombinator.com/item?id=1")
    assert not ch.can_handle("https://news.ycombinator.com.evil.test/item?id=1")
    assert not ch.can_handle("https://example.com")


def test_search_shapes_items(calls):
    seen = calls(SEARCH)
    out = run_action(HackerNewsChannel(), "search", {"query": "rust", "limit": 5})
    assert out["ok"] is True and out["backend"] == "algolia-hn"
    first, second = out["items"]
    assert first["url"] == "https://blog.discordapp.com/why-discord"
    assert first["raw"]["hn_url"] == "https://news.ycombinator.com/item?id=22238335"
    assert first["raw"]["points"] == 1582 and first["published_at"] == "2020-02-04T17:30:40Z"
    # Ask HN posts without a link fall back to the discussion and carry their text.
    assert second["url"] == "https://news.ycombinator.com/item?id=100"
    assert second["text"] == "Which one & why?"
    url = seen[0]["url"]
    assert url.startswith("https://hn.algolia.com/api/v1/search?")
    assert parse_qs(urlsplit(url).query) == {"query": ["rust"], "tags": ["story"], "hitsPerPage": ["5"]}
    assert seen[0]["headers"]["User-Agent"].startswith("autoresearch/")
    assert "github.com/Code7unner/autoresearch" in seen[0]["headers"]["User-Agent"]


def test_search_clamps_limit(calls):
    seen = calls({"hits": SEARCH["hits"] * 40})
    out = run_action(HackerNewsChannel(), "search", {"query": "rust", "limit": 500})
    assert len(out["items"]) == hn._MAX_LIMIT
    assert parse_qs(urlsplit(seen[0]["url"]).query)["hitsPerPage"] == [str(hn._MAX_LIMIT)]


@pytest.mark.parametrize("target,expected", [
    ("1", 1),
    ("  42 ", 42),
    ("https://news.ycombinator.com/item?id=8863", 8863),
    ("http://news.ycombinator.com/item?id=8863&p=2", 8863),
    ("https://hn.algolia.com/api/v1/items/123", 123),
])
def test_parse_item_id_accepts_ids_and_links(target, expected):
    assert parse_item_id(target) == expected


@pytest.mark.parametrize("target", [
    "abc", "https://news.ycombinator.com/item?id=x", "https://news.ycombinator.com/news",
    "https://evil.test/item?id=1", "https://news.ycombinator.com.evil.test/item?id=1", "-5",
])
def test_parse_item_id_rejects_bad_targets(target):
    with pytest.raises(ReachError) as exc:
        parse_item_id(target)
    assert exc.value.code == "BAD_INPUT"


def test_read_bad_target_never_calls_network(calls):
    seen = calls(ITEM)
    out = run_action(HackerNewsChannel(), "read", {"target": "https://example.com/item?id=1"})
    assert out["ok"] is False and out["error"]["code"] == "BAD_INPUT"
    assert seen == []


def test_read_returns_story_with_trimmed_tree(calls):
    seen = calls(ITEM)
    out = run_action(HackerNewsChannel(), "read", {"target": "https://news.ycombinator.com/item?id=1"})
    assert out["ok"] is True
    assert seen[0]["url"] == "https://hn.algolia.com/api/v1/items/1"
    [item] = out["items"]
    assert item["title"] == "Y Combinator" and item["author"] == "pg"
    assert item["url"] == "https://news.ycombinator.com/item?id=1"
    assert item["raw"]["link"] == "http://ycombinator.com"
    top = item["raw"]["comments"][0]
    assert top["text"] == "c2 > x"
    depth3 = top["children"][0]["children"][0]
    assert depth3["author"] == "u4"
    assert "children" not in depth3 and depth3["_truncated"] == 1  # HN_MAX_DEPTH


def test_read_trims_width_and_text(calls):
    long_text = "y" * (hn.HN_TEXT_LIMIT + 50)
    kids = [_comment(100 + i) for i in range(hn.HN_MAX_CHILDREN + 2)]
    top = [_comment(10, kids)] + [_comment(20 + i) for i in range(hn.HN_MAX_TOP_LEVEL + 3)]
    calls(dict(ITEM, text=long_text, children=top))
    [item] = run_action(HackerNewsChannel(), "read", {"target": "1"})["items"]
    assert len(item["text"]) == hn.HN_TEXT_LIMIT
    assert len(item["raw"]["comments"]) == hn.HN_MAX_TOP_LEVEL
    assert item["raw"]["_truncated"] == 4
    first = item["raw"]["comments"][0]
    assert len(first["children"]) == hn.HN_MAX_CHILDREN and first["_truncated"] == 2


def test_read_404_is_not_found(calls):
    calls(error=_http_error(404))
    out = run_action(HackerNewsChannel(), "read", {"target": "999999999"})
    assert out["error"]["code"] == "NOT_FOUND"


def test_search_upstream_error_is_upstream_broken(calls):
    calls(error=_http_error(503))
    out = run_action(HackerNewsChannel(), "search", {"query": "rust"})
    assert out["error"]["code"] == "UPSTREAM_BROKEN"


def test_429_pauses_the_backend_instead_of_a_channel_cooldown(calls):
    calls(error=_http_error(429))
    out = run_action(HackerNewsChannel(), "search", {"query": "rust"})
    assert out["error"]["code"] == "UPSTREAM_BROKEN"  # not RATE_LIMITED (one-hour cooldown)
