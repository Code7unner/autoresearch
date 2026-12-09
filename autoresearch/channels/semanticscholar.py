# -*- coding: utf-8 -*-
"""Semantic Scholar — academic paper search via the public Graph API (no auth).

Covers all fields (broader than arXiv). The keyless endpoint shares one per-IP
pool, so HTTP 429 is common; a short Retry-After gets one in-channel retry.
"""

from __future__ import annotations

import json
import time
import urllib.error
from typing import Optional
from urllib.parse import urlencode

from autoresearch import __version__
from autoresearch.runtime.result import UPSTREAM_BROKEN, ReachError, make_item
from autoresearch.runtime.run import http_request
from autoresearch.utils.url import host_matches

from .base import Action, Channel, Param

_API = "https://api.semanticscholar.org/graph/v1/paper/search"
_FIELDS = "title,url,abstract,year,authors,venue,publicationDate,citationCount,externalIds,openAccessPdf"
_HEADERS = {"User-Agent": f"autoresearch/{__version__} (+https://github.com/Code7unner/autoresearch)"}
_MAX_LIMIT = 50
#: Longest Retry-After (seconds) worth waiting for inside one call.
_MAX_RETRY_WAIT = 5.0
#: Wait used when a 429 carries no Retry-After (the 1.x fixed backoff).
_DEFAULT_RETRY_WAIT = 1.0
#: Time the retried request needs at minimum to be worth sending.
_MIN_REQUEST_SECONDS = 2.0

_sleep = time.sleep
_monotonic = time.monotonic


def _retry_after(exc: urllib.error.HTTPError) -> Optional[float]:
    value = (exc.headers.get("Retry-After") if exc.headers is not None else None) or ""
    value = str(value).strip()
    if not value:
        return _DEFAULT_RETRY_WAIT
    try:
        seconds = float(value)
    except ValueError:
        return None  # HTTP-date form: treat as a long wait
    return max(0.0, seconds)


def _throttled() -> ReachError:
    return ReachError(UPSTREAM_BROKEN, "Semantic Scholar API is throttling requests (HTTP 429)",
                      hint="The keyless API shares a small per-IP quota; retry in a minute or two.")


def _get_json(url: str, timeout: float) -> dict:
    deadline = _monotonic() + timeout
    try:
        body = http_request(url, timeout=timeout, headers=_HEADERS)
    except urllib.error.HTTPError as exc:
        if exc.code != 429:
            raise
        wait = _retry_after(exc)
        if wait is None or wait > _MAX_RETRY_WAIT or deadline - _monotonic() - wait < _MIN_REQUEST_SECONDS:
            raise _throttled() from None
        _sleep(wait)
        try:
            body = http_request(url, timeout=deadline - _monotonic(), headers=_HEADERS)
        except urllib.error.HTTPError as again:
            if again.code == 429:
                raise _throttled() from None
            raise
    data = json.loads(body)
    return data if isinstance(data, dict) else {}


def _paper_item(p: dict) -> dict:
    names: list[str] = [str(a["name"]) for a in (p.get("authors") or []) if isinstance(a, dict) and a.get("name")]
    year = p.get("year")
    pdf = p.get("openAccessPdf") or {}
    return make_item(
        title=p.get("title"),
        url=p.get("url"),
        author=(", ".join(names[:3]) + (" et al." if len(names) > 3 else "")) if names else None,
        published_at=p.get("publicationDate") or (str(year) if year else None),
        text=(p.get("abstract") or "").strip(),
        raw={
            "paper_id": p.get("paperId"),
            "authors": names,
            "year": year,
            "venue": p.get("venue") or None,
            "citation_count": p.get("citationCount"),
            "external_ids": p.get("externalIds") or {},
            "open_access_pdf": pdf.get("url") if isinstance(pdf, dict) else None,
        },
    )


class SemanticScholarChannel(Channel):
    name = "semanticscholar"
    description = "Semantic Scholar academic papers (all fields)"

    level = "default"
    actions = (
        Action(
            "search",
            "Search Semantic Scholar papers",
            (
                Param("query", "what to search for"),
                Param("limit", "max results", required=False, type=int, default=5),
            ),
            (("semanticscholar-api", "_search"),),
            live_test={"query": "graph neural networks", "limit": 2},
            public_web=(),
        ),
    )

    def can_handle(self, url: str) -> bool:
        return host_matches(url, "semanticscholar.org")

    def _search(self, *, query: str, limit: int, timeout: float) -> list:
        limit = min(limit, _MAX_LIMIT)
        params = urlencode({"query": query, "limit": limit, "fields": _FIELDS})
        data = _get_json(f"{_API}?{params}", timeout)
        return [_paper_item(p) for p in (data.get("data") or [])[:limit] if isinstance(p, dict)]
