# -*- coding: utf-8 -*-
"""Wikipedia — English article search via the public MediaWiki API (no auth)."""

from __future__ import annotations

import html
import json
import re
import urllib.error
from urllib.parse import quote, urlencode

from autoresearch import __version__
from autoresearch.runtime.result import UPSTREAM_BROKEN, ReachError, make_item
from autoresearch.runtime.run import http_request
from autoresearch.utils.url import host_matches

from .base import Action, Channel, Param

_API = "https://en.wikipedia.org/w/api.php"
_ARTICLE_URL = "https://en.wikipedia.org/wiki/{}"
# Wikimedia's User-Agent policy asks for a client name plus contact URL.
_HEADERS = {"User-Agent": f"autoresearch/{__version__} (+https://github.com/Code7unner/autoresearch)"}
_MAX_LIMIT = 50
_TAG_RE = re.compile(r"<[^>]+>")


def _get_json(url: str, timeout: float) -> dict:
    try:
        body = http_request(url, timeout=timeout, headers=_HEADERS)
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raise ReachError(UPSTREAM_BROKEN, "Wikipedia API is throttling requests (HTTP 429)",
                             hint="Wikimedia rate-limits bursts; retry in a minute or two.") from None
        raise
    data = json.loads(body)
    if not isinstance(data, dict):
        return {}
    error = data.get("error")
    if isinstance(error, dict):
        raise ReachError(UPSTREAM_BROKEN,
                         f"MediaWiki API error {error.get('code', '')}: {error.get('info', '')}".strip())
    return data


def _article_url(title: str) -> str:
    return _ARTICLE_URL.format(quote(title.replace(" ", "_"), safe="()_,'-.:/"))


def _hit_item(hit: dict) -> dict:
    title = hit.get("title") or ""
    snippet = html.unescape(_TAG_RE.sub("", hit.get("snippet") or "")).strip()
    return make_item(
        title=title,
        url=_article_url(title) if title else None,
        published_at=hit.get("timestamp"),
        text=snippet,
        raw={
            "pageid": hit.get("pageid"),
            "wordcount": hit.get("wordcount"),
            "size": hit.get("size"),
            "last_edited": hit.get("timestamp"),
        },
    )


class WikipediaChannel(Channel):
    name = "wikipedia"
    description = "Wikipedia articles (English)"

    level = "default"
    actions = (
        Action(
            "search",
            "Search English Wikipedia articles",
            (
                Param("query", "what to search for"),
                Param("limit", "max results", required=False, type=int, default=5),
            ),
            (("mediawiki-api", "_search"),),
            live_test={"query": "transformer neural network", "limit": 2},
            public_web=(),
        ),
    )

    def can_handle(self, url: str) -> bool:
        return host_matches(url, "wikipedia.org")

    def _search(self, *, query: str, limit: int, timeout: float) -> list:
        limit = min(limit, _MAX_LIMIT)
        params = urlencode({
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srlimit": limit,
            "format": "json",
        })
        data = _get_json(f"{_API}?{params}", timeout)
        hits = (data.get("query") or {}).get("search") or []
        return [_hit_item(h) for h in hits[:limit] if isinstance(h, dict)]
