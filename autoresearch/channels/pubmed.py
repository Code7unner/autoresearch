# -*- coding: utf-8 -*-
"""PubMed — biomedical literature search via NCBI E-utilities (no auth).

Two steps: esearch returns PMIDs, esummary returns their metadata. NCBI asks
keyless clients for at most 3 requests per second and a `tool` name.
"""

from __future__ import annotations

import html
import json
import re
import time
import urllib.error
from urllib.parse import urlencode

from autoresearch import __version__
from autoresearch.runtime.result import TIMEOUT, UPSTREAM_BROKEN, ReachError, make_item
from autoresearch.runtime.run import http_request
from autoresearch.utils.url import host_matches

from .base import Action, Channel, Param

_EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
_HEADERS = {"User-Agent": f"autoresearch/{__version__} (+https://github.com/Code7unner/autoresearch)"}
_TOOL = "autoresearch"
_MAX_LIMIT = 50
_TAG_RE = re.compile(r"<[^>]+>")


def _get_json(endpoint: str, params: dict, timeout: float) -> dict:
    url = f"{_EUTILS}/{endpoint}?{urlencode({**params, 'retmode': 'json', 'tool': _TOOL})}"
    try:
        body = http_request(url, timeout=timeout, headers=_HEADERS)
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raise ReachError(UPSTREAM_BROKEN, "NCBI E-utilities is throttling requests (HTTP 429)",
                             hint="NCBI allows about 3 requests per second without a key; retry shortly.") from None
        raise
    data = json.loads(body)
    if not isinstance(data, dict):
        return {}
    if data.get("error"):
        raise ReachError(UPSTREAM_BROKEN, f"NCBI E-utilities error: {data['error']}")
    return data


def _clean(text: object) -> str:
    return html.unescape(_TAG_RE.sub("", str(text or ""))).strip()


def _summary_item(uid: str, r: dict) -> dict:
    journal = r.get("fulljournalname") or r.get("source") or ""
    names: list[str] = [str(a["name"]) for a in (r.get("authors") or []) if isinstance(a, dict) and a.get("name")]
    authors = ", ".join(names[:3]) + (" et al." if len(names) > 3 else "")
    snippet = " · ".join(p for p in (journal, authors) if p)
    pubdate = (r.get("sortpubdate") or "")[:10].replace("/", "-")
    doi = next((a.get("value") for a in (r.get("articleids") or [])
                if isinstance(a, dict) and a.get("idtype") == "doi"), None)
    return make_item(
        title=_clean(r.get("title")),
        url=f"https://pubmed.ncbi.nlm.nih.gov/{uid}/",
        author=authors,
        published_at=pubdate,
        text=snippet[:280],
        raw={
            "pmid": uid,
            "journal": journal or None,
            "authors": names,
            "pubdate": r.get("pubdate") or None,
            "doi": doi,
            "volume": r.get("volume") or None,
            "issue": r.get("issue") or None,
            "pages": r.get("pages") or None,
            "pubtype": r.get("pubtype") or [],
        },
    )


class PubMedChannel(Channel):
    name = "pubmed"
    description = "PubMed biomedical literature"

    level = "default"
    actions = (
        Action(
            "search",
            "Search PubMed articles",
            (
                Param("query", "what to search for"),
                Param("limit", "max results", required=False, type=int, default=5),
            ),
            (("ncbi-eutils", "_search"),),
            live_test={"query": "crispr", "limit": 2},
            public_web=(),
        ),
    )

    def can_handle(self, url: str) -> bool:
        return host_matches(url, "pubmed.ncbi.nlm.nih.gov")

    def _search(self, *, query: str, limit: int, timeout: float) -> list:
        limit = min(limit, _MAX_LIMIT)
        deadline = time.monotonic() + timeout
        found = _get_json("esearch.fcgi", {"db": "pubmed", "term": query, "retmax": limit}, timeout)
        result = found.get("esearchresult") or {}
        if result.get("ERROR"):
            raise ReachError(UPSTREAM_BROKEN, f"NCBI esearch error: {result['ERROR']}")
        ids = [str(i) for i in (result.get("idlist") or [])][:limit]
        if not ids:
            return []
        left = deadline - time.monotonic()
        if left <= 0:
            raise ReachError(TIMEOUT, "no time left for the PubMed summary request")
        summary = _get_json("esummary.fcgi", {"db": "pubmed", "id": ",".join(ids)}, left).get("result") or {}
        # Keep esearch's relevance order.
        return [_summary_item(uid, summary[uid]) for uid in ids if isinstance(summary.get(uid), dict)]
