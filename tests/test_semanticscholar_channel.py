# -*- coding: utf-8 -*-
"""Semantic Scholar channel: parsing, limit clamp, 429 retry policy, error mapping (no network)."""

import json
import urllib.error
from urllib.parse import parse_qs, urlsplit

import pytest

from autoresearch.channels import semanticscholar as s2
from autoresearch.channels.semanticscholar import SemanticScholarChannel
from autoresearch.runtime.dispatch import cooldown, run_action

PAPER = {
    "paperId": "abc123", "url": "https://www.semanticscholar.org/paper/abc123",
    "title": "Graph Attention Networks", "abstract": "  We present GATs.  ", "year": 2017,
    "venue": "ICLR", "publicationDate": "2017-10-30", "citationCount": 20000,
    "externalIds": {"ArXiv": "1710.10903", "DOI": "10.1/x"},
    "openAccessPdf": {"url": "https://arxiv.org/pdf/1710.10903"},
    "authors": [{"authorId": "1", "name": "Petar"}, {"authorId": "2", "name": "Guillem"},
                {"authorId": "3", "name": "Arantxa"}, {"authorId": "4", "name": "Adriana"}],
}
PAYLOAD = {"total": 1, "offset": 0, "data": [PAPER]}


def _429(retry_after=None):
    headers = {"Retry-After": retry_after} if retry_after is not None else {}
    return urllib.error.HTTPError("https://api.semanticscholar.org/graph/v1/paper/search", 429, "err", headers, None)


@pytest.fixture
def respond(monkeypatch):
    seen = {"urls": [], "timeouts": [], "headers": [], "sleeps": []}
    monkeypatch.setattr(s2, "_sleep", lambda s: seen["sleeps"].append(s))

    def install(*responses):
        queue = list(responses)

        def fake(url, *, timeout, headers=None, **kw):
            seen["urls"].append(url)
            seen["timeouts"].append(timeout)
            seen["headers"].append(headers)
            nxt = queue.pop(0)
            if isinstance(nxt, BaseException):
                raise nxt
            return json.dumps(nxt).encode()
        monkeypatch.setattr(s2, "http_request", fake)
        return seen
    return install


def test_search_shapes_items(respond):
    seen = respond(PAYLOAD)
    out = run_action(SemanticScholarChannel(), "search", {"query": "graph attention", "limit": 3})
    assert out["ok"] is True and out["backend"] == "semanticscholar-api"
    [item] = out["items"]
    assert item["title"] == "Graph Attention Networks"
    assert item["url"] == PAPER["url"]
    assert item["author"] == "Petar, Guillem, Arantxa et al."
    assert item["published_at"] == "2017-10-30"
    assert item["text"] == "We present GATs."
    raw = item["raw"]
    assert raw["paper_id"] == "abc123" and raw["citation_count"] == 20000 and raw["venue"] == "ICLR"
    assert raw["external_ids"]["ArXiv"] == "1710.10903"
    assert raw["open_access_pdf"] == "https://arxiv.org/pdf/1710.10903"
    query = parse_qs(urlsplit(seen["urls"][0]).query)
    assert query["query"] == ["graph attention"] and query["limit"] == ["3"]
    assert "abstract" in query["fields"][0]
    assert "github.com/Code7unner/autoresearch" in seen["headers"][0]["User-Agent"]


def test_year_fallback_and_missing_abstract(respond):
    respond({"data": [dict(PAPER, publicationDate=None, abstract=None, authors=[])]})
    [item] = run_action(SemanticScholarChannel(), "search", {"query": "x"})["items"]
    assert item["published_at"] == "2017" and item["text"] is None and item["author"] is None


def test_search_clamps_limit(respond):
    seen = respond({"data": [PAPER] * 80})
    out = run_action(SemanticScholarChannel(), "search", {"query": "x", "limit": 100})
    assert len(out["items"]) == s2._MAX_LIMIT
    assert parse_qs(urlsplit(seen["urls"][0]).query)["limit"] == [str(s2._MAX_LIMIT)]


def test_short_retry_after_retries_once(respond):
    seen = respond(_429("2"), PAYLOAD)
    out = run_action(SemanticScholarChannel(), "search", {"query": "x"}, timeout=20)
    assert out["ok"] is True and len(out["items"]) == 1
    assert seen["sleeps"] == [2.0] and len(seen["urls"]) == 2
    assert seen["timeouts"][1] <= seen["timeouts"][0]


def test_missing_retry_after_uses_short_default(respond):
    seen = respond(_429(), PAYLOAD)
    assert run_action(SemanticScholarChannel(), "search", {"query": "x"})["ok"] is True
    assert seen["sleeps"] == [s2._DEFAULT_RETRY_WAIT]


@pytest.mark.parametrize("retry_after", ["30", "Wed, 21 Oct 2026 07:28:00 GMT"])
def test_long_or_dated_retry_after_fails_fast(respond, retry_after):
    seen = respond(_429(retry_after))
    out = run_action(SemanticScholarChannel(), "search", {"query": "x"})
    assert out["error"]["code"] == "UPSTREAM_BROKEN"
    assert seen["sleeps"] == [] and len(seen["urls"]) == 1
    assert cooldown("semanticscholar") is None


def test_retry_respects_timeout_budget(respond):
    seen = respond(_429("4"))
    out = run_action(SemanticScholarChannel(), "search", {"query": "x"}, timeout=5)
    assert out["error"]["code"] == "UPSTREAM_BROKEN"
    assert seen["sleeps"] == []


def test_second_429_is_upstream_broken(respond):
    seen = respond(_429("1"), _429("1"))
    out = run_action(SemanticScholarChannel(), "search", {"query": "x"})
    assert out["error"]["code"] == "UPSTREAM_BROKEN"
    assert len(seen["urls"]) == 2
    assert cooldown("semanticscholar") is None


def test_404_is_not_found(respond):
    respond(urllib.error.HTTPError("https://api.semanticscholar.org/x", 404, "err", {}, None))
    assert run_action(SemanticScholarChannel(), "search", {"query": "x"})["error"]["code"] == "NOT_FOUND"
