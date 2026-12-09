# -*- coding: utf-8 -*-
"""Wikipedia channel: MediaWiki search parsing, limit clamp, error mapping (no network)."""

import json
import urllib.error
from urllib.parse import parse_qs, urlsplit

import pytest

from autoresearch.channels import wikipedia as wp
from autoresearch.channels.wikipedia import WikipediaChannel
from autoresearch.runtime.dispatch import cooldown, run_action

HIT = {
    "ns": 0, "title": "Transformer (deep learning)", "pageid": 61603971, "size": 102840, "wordcount": 10640,
    "snippet": 'In deep learning, the <span class="searchmatch">transformer</span> is a family &amp; more',
    "timestamp": "2026-12-05T18:25:00Z",
}
PAYLOAD = {"batchcomplete": "", "query": {"searchinfo": {"totalhits": 9000}, "search": [HIT]}}


@pytest.fixture
def respond(monkeypatch):
    seen = []

    def install(payload=None, error=None):
        def fake(url, *, timeout, headers=None, **kw):
            seen.append({"url": url, "headers": headers})
            if error is not None:
                raise error
            return json.dumps(payload).encode()
        monkeypatch.setattr(wp, "http_request", fake)
        return seen
    return install


def test_search_shapes_items(respond):
    seen = respond(PAYLOAD)
    out = run_action(WikipediaChannel(), "search", {"query": "transformer", "limit": 2})
    assert out["ok"] is True and out["backend"] == "mediawiki-api"
    [item] = out["items"]
    assert item["title"] == "Transformer (deep learning)"
    assert item["url"] == "https://en.wikipedia.org/wiki/Transformer_(deep_learning)"
    assert item["text"] == "In deep learning, the transformer is a family & more"
    assert item["published_at"] == "2026-12-05T18:25:00Z"
    assert item["raw"]["pageid"] == 61603971 and item["raw"]["wordcount"] == 10640
    url = seen[0]["url"]
    assert url.startswith("https://en.wikipedia.org/w/api.php?")
    query = parse_qs(urlsplit(url).query)
    assert query["srsearch"] == ["transformer"] and query["srlimit"] == ["2"] and query["list"] == ["search"]
    ua = seen[0]["headers"]["User-Agent"]
    assert ua.startswith("autoresearch/") and "github.com/Code7unner/autoresearch" in ua


def test_titles_are_url_escaped():
    assert wp._article_url("C++ & Rust?") == "https://en.wikipedia.org/wiki/C%2B%2B_%26_Rust%3F"


def test_search_clamps_limit(respond):
    seen = respond({"query": {"search": [HIT] * 80}})
    out = run_action(WikipediaChannel(), "search", {"query": "x", "limit": 600})
    assert len(out["items"]) == wp._MAX_LIMIT
    assert parse_qs(urlsplit(seen[0]["url"]).query)["srlimit"] == [str(wp._MAX_LIMIT)]


def test_no_hits_is_ok_and_empty(respond):
    respond({"query": {"search": []}})
    out = run_action(WikipediaChannel(), "search", {"query": "zzzzqqq"})
    assert out["ok"] is True and out["items"] == []


def test_api_error_body_is_upstream_broken(respond):
    respond({"error": {"code": "internal_api_error", "info": "boom"}})
    out = run_action(WikipediaChannel(), "search", {"query": "x"})
    assert out["error"]["code"] == "UPSTREAM_BROKEN" and "boom" in out["error"]["message"]


def test_429_is_upstream_broken_without_channel_cooldown(respond):
    respond(error=urllib.error.HTTPError("https://en.wikipedia.org/w/api.php", 429, "err", {}, None))
    out = run_action(WikipediaChannel(), "search", {"query": "x"})
    assert out["error"]["code"] == "UPSTREAM_BROKEN"
    assert cooldown("wikipedia") is None


def test_404_is_not_found(respond):
    respond(error=urllib.error.HTTPError("https://en.wikipedia.org/w/api.php", 404, "err", {}, None))
    assert run_action(WikipediaChannel(), "search", {"query": "x"})["error"]["code"] == "NOT_FOUND"
