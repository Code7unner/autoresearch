# -*- coding: utf-8 -*-
"""arXiv channel: Atom parsing, limit clamp, error mapping (no network)."""

import urllib.error
from urllib.parse import parse_qs, urlsplit

import pytest

from autoresearch.channels import arxiv
from autoresearch.channels.arxiv import ArxivChannel
from autoresearch.runtime.dispatch import cooldown, run_action


def _entry(n, authors=("Ada Lovelace",)):
    names = "".join(f"<author><name>{a}</name></author>" for a in authors)
    return f"""
  <entry>
    <id>http://arxiv.org/abs/2401.0000{n}v1</id>
    <updated>2024-01-02T00:00:00Z</updated>
    <published>2024-01-01T12:00:00Z</published>
    <title>Paper   {n}
      on diffusion</title>
    <summary>  An abstract
      about &amp; things.  </summary>
    {names}
    <arxiv:doi>10.1234/x{n}</arxiv:doi>
    <link href="http://arxiv.org/abs/2401.0000{n}v1" rel="alternate" type="text/html"/>
    <link title="pdf" href="http://arxiv.org/pdf/2401.0000{n}v1" rel="related" type="application/pdf"/>
    <arxiv:primary_category term="cs.LG" scheme="http://arxiv.org/schemas/atom"/>
    <category term="cs.LG" scheme="http://arxiv.org/schemas/atom"/>
    <category term="stat.ML" scheme="http://arxiv.org/schemas/atom"/>
  </entry>"""


def _feed(entries):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">'
        "<title>arXiv Query</title>" + "".join(entries) + "</feed>"
    ).encode()


@pytest.fixture
def respond(monkeypatch):
    seen = []

    def install(body=None, error=None):
        def fake(url, *, timeout, headers=None, **kw):
            seen.append({"url": url, "headers": headers})
            if error is not None:
                raise error
            return body
        monkeypatch.setattr(arxiv, "http_request", fake)
        return seen
    return install


def test_search_parses_atom_entries(respond):
    seen = respond(_feed([_entry(1, ("A One", "B Two", "C Three", "D Four")), _entry(2)]))
    out = run_action(ArxivChannel(), "search", {"query": "diffusion", "limit": 2})
    assert out["ok"] is True and out["backend"] == "arxiv-api"
    first = out["items"][0]
    assert first["title"] == "Paper 1 on diffusion"
    assert first["url"] == "https://arxiv.org/abs/2401.00001v1"
    assert first["author"] == "A One, B Two, C Three et al."
    assert first["published_at"] == "2024-01-01T12:00:00Z"
    assert first["text"] == "An abstract about & things."
    raw = first["raw"]
    assert raw["arxiv_id"] == "2401.00001v1"
    assert raw["authors"] == ["A One", "B Two", "C Three", "D Four"]
    assert raw["pdf_url"] == "https://arxiv.org/pdf/2401.00001v1"
    assert raw["primary_category"] == "cs.LG" and raw["categories"] == ["cs.LG", "stat.ML"]
    assert raw["doi"] == "10.1234/x1"
    assert out["items"][1]["author"] == "Ada Lovelace"
    url = seen[0]["url"]
    assert url.startswith("https://export.arxiv.org/api/query?")
    assert parse_qs(urlsplit(url).query) == {"search_query": ["all:diffusion"], "start": ["0"], "max_results": ["2"]}
    assert "github.com/Code7unner/autoresearch" in seen[0]["headers"]["User-Agent"]


def test_search_clamps_limit(respond):
    seen = respond(_feed([_entry(i % 10) for i in range(80)]))
    out = run_action(ArxivChannel(), "search", {"query": "x", "limit": 1000})
    assert len(out["items"]) == arxiv._MAX_LIMIT
    assert parse_qs(urlsplit(seen[0]["url"]).query)["max_results"] == [str(arxiv._MAX_LIMIT)]


def test_empty_feed_is_ok_and_empty(respond):
    respond(_feed([]))
    out = run_action(ArxivChannel(), "search", {"query": "zzzz"})
    assert out["ok"] is True and out["items"] == []


def test_api_error_entry_is_bad_input(respond):
    err = """<entry><id>http://arxiv.org/api/errors#incorrect_id_format</id>
      <title>Error</title><summary>incorrect id format</summary></entry>"""
    respond(_feed([err]))
    out = run_action(ArxivChannel(), "search", {"query": "x"})
    assert out["error"]["code"] == "BAD_INPUT"
    assert "incorrect id format" in out["error"]["message"]


def test_doctype_is_refused(respond):
    respond(b'<?xml version="1.0"?><!DOCTYPE lol [<!ENTITY a "aaaa">]><feed xmlns="http://www.w3.org/2005/Atom"/>')
    out = run_action(ArxivChannel(), "search", {"query": "x"})
    assert out["error"]["code"] == "UPSTREAM_BROKEN"


@pytest.mark.parametrize("code,expected", [(429, "UPSTREAM_BROKEN"), (404, "NOT_FOUND"), (500, "UPSTREAM_BROKEN")])
def test_http_errors_map(respond, code, expected):
    respond(error=urllib.error.HTTPError("https://export.arxiv.org/api/query", code, "err", {}, None))
    out = run_action(ArxivChannel(), "search", {"query": "x"})
    assert out["error"]["code"] == expected
    assert cooldown("arxiv") is None
