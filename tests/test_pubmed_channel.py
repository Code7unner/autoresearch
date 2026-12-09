# -*- coding: utf-8 -*-
"""PubMed channel: esearch + esummary parsing, limit clamp, error mapping (no network)."""

import json
import urllib.error
from urllib.parse import parse_qs, urlsplit

import pytest

from autoresearch.channels import pubmed
from autoresearch.channels.pubmed import PubMedChannel
from autoresearch.runtime.dispatch import cooldown, run_action

ESEARCH = {"header": {"type": "esearch"}, "esearchresult": {"count": "2", "retmax": "2", "idlist": ["222", "111"]}}


def _summary(uid, **extra):
    base = {
        "uid": uid, "pubdate": "2026 Dec 9", "source": "Angew Chem",
        "fulljournalname": "Angewandte Chemie", "title": f"Paper <i>{uid}</i> &amp; CRISPR.",
        "authors": [{"name": n, "authtype": "Author"} for n in ("Yu P", "Xiong Z", "Li M", "Bao Y")],
        "volume": "65", "issue": "2", "pages": "e1",
        "articleids": [{"idtype": "pubmed", "value": uid}, {"idtype": "doi", "value": f"10.1/{uid}"}],
        "sortpubdate": "2026/12/09 00:00", "pubtype": ["Journal Article"],
    }
    base.update(extra)
    return base


ESUMMARY = {"result": {"uids": ["111", "222"], "111": _summary("111"), "222": _summary("222")}}


@pytest.fixture
def respond(monkeypatch):
    seen = []

    def install(*responses):
        queue = list(responses)

        def fake(url, *, timeout, headers=None, **kw):
            seen.append({"url": url, "headers": headers})
            nxt = queue.pop(0)
            if isinstance(nxt, BaseException):
                raise nxt
            return json.dumps(nxt).encode()
        monkeypatch.setattr(pubmed, "http_request", fake)
        return seen
    return install


def test_search_runs_esearch_then_esummary_in_relevance_order(respond):
    seen = respond(ESEARCH, ESUMMARY)
    out = run_action(PubMedChannel(), "search", {"query": "crispr", "limit": 2})
    assert out["ok"] is True and out["backend"] == "ncbi-eutils"
    assert [i["raw"]["pmid"] for i in out["items"]] == ["222", "111"]
    item = out["items"][0]
    assert item["title"] == "Paper 222 & CRISPR."
    assert item["url"] == "https://pubmed.ncbi.nlm.nih.gov/222/"
    assert item["author"] == "Yu P, Xiong Z, Li M et al."
    assert item["published_at"] == "2026-12-09"
    assert item["text"] == "Angewandte Chemie · Yu P, Xiong Z, Li M et al."
    assert item["raw"]["doi"] == "10.1/222" and item["raw"]["journal"] == "Angewandte Chemie"
    first, second = (parse_qs(urlsplit(s["url"]).query) for s in seen)
    assert seen[0]["url"].startswith("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?")
    assert seen[1]["url"].startswith("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?")
    assert first["term"] == ["crispr"] and first["retmax"] == ["2"] and first["db"] == ["pubmed"]
    assert second["id"] == ["222,111"]
    for q in (first, second):
        assert q["tool"] == ["autoresearch"] and "email" not in q
    assert "github.com/Code7unner/autoresearch" in seen[0]["headers"]["User-Agent"]


def test_no_ids_skips_esummary(respond):
    seen = respond({"esearchresult": {"idlist": []}})
    out = run_action(PubMedChannel(), "search", {"query": "zzzz"})
    assert out["ok"] is True and out["items"] == [] and len(seen) == 1


def test_search_clamps_limit(respond):
    ids = [str(i) for i in range(100)]
    seen = respond({"esearchresult": {"idlist": ids}},
                   {"result": {uid: _summary(uid) for uid in ids}})
    out = run_action(PubMedChannel(), "search", {"query": "x", "limit": 1000})
    assert len(out["items"]) == pubmed._MAX_LIMIT
    assert parse_qs(urlsplit(seen[0]["url"]).query)["retmax"] == [str(pubmed._MAX_LIMIT)]
    assert len(parse_qs(urlsplit(seen[1]["url"]).query)["id"][0].split(",")) == pubmed._MAX_LIMIT


def test_esearch_error_is_upstream_broken(respond):
    respond({"esearchresult": {"ERROR": "Invalid query"}})
    out = run_action(PubMedChannel(), "search", {"query": "x"})
    assert out["error"]["code"] == "UPSTREAM_BROKEN"


def test_429_is_upstream_broken_without_channel_cooldown(respond):
    respond(urllib.error.HTTPError("https://eutils.ncbi.nlm.nih.gov/x", 429, "err", {}, None))
    out = run_action(PubMedChannel(), "search", {"query": "x"})
    assert out["error"]["code"] == "UPSTREAM_BROKEN"
    assert cooldown("pubmed") is None


def test_404_is_not_found(respond):
    respond(urllib.error.HTTPError("https://eutils.ncbi.nlm.nih.gov/x", 404, "err", {}, None))
    assert run_action(PubMedChannel(), "search", {"query": "x"})["error"]["code"] == "NOT_FOUND"
