# -*- coding: utf-8 -*-
"""Stack Overflow — question search via the public Stack Exchange API (no auth).

The anonymous quota is about 300 requests per day per IP. Responses are always
gzip-encoded, even without an Accept-Encoding header.
"""

from __future__ import annotations

import html
import json
import urllib.error
import zlib
from urllib.parse import urlencode

from autoresearch import __version__
from autoresearch.runtime.result import (
    BAD_INPUT,
    UPSTREAM_BROKEN,
    ReachError,
    make_item,
    unix_to_iso,
)
from autoresearch.runtime.run import http_request
from autoresearch.utils.url import host_matches

from .base import Action, Channel, Param

_API = "https://api.stackexchange.com/2.3/search/advanced"
_HEADERS = {
    "User-Agent": f"autoresearch/{__version__} (+https://github.com/Code7unner/autoresearch)",
    "Accept-Encoding": "gzip",
}
_MAX_LIMIT = 50
_MAX_DECODED_BYTES = 8 * 1024 * 1024
_GZIP_MAGIC = b"\x1f\x8b"


def _gunzip(body: bytes) -> bytes:
    """Decompress a gzip body with a cap on the decoded size; pass plain bodies through."""
    if not body.startswith(_GZIP_MAGIC):
        return body
    decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
    out = decoder.decompress(body, _MAX_DECODED_BYTES + 1)
    if len(out) > _MAX_DECODED_BYTES or decoder.unconsumed_tail:
        raise ReachError(UPSTREAM_BROKEN, f"Stack Exchange response exceeds {_MAX_DECODED_BYTES} bytes")
    return out


def _error_payload(exc: urllib.error.HTTPError) -> dict:
    try:
        data = json.loads(_gunzip(exc.read(64 * 1024)))
    except Exception:  # noqa: BLE001 - an unreadable error body is just "no detail"
        return {}
    return data if isinstance(data, dict) else {}


def _get_json(url: str, timeout: float) -> dict:
    try:
        body = http_request(url, timeout=timeout, headers=_HEADERS)
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raise ReachError(UPSTREAM_BROKEN, "Stack Exchange API is throttling requests (HTTP 429)",
                             hint="The anonymous quota is per IP; retry later.") from None
        if exc.code == 400:
            err = _error_payload(exc)
            name, message = err.get("error_name") or "", err.get("error_message") or "HTTP 400"
            if name == "bad_parameter":
                raise ReachError(BAD_INPUT, f"Stack Exchange rejected the query: {message}") from None
            # throttle_violation (quota exhausted) and anything else: temporary upstream trouble.
            raise ReachError(UPSTREAM_BROKEN, f"Stack Exchange API error: {name or message}") from None
        raise
    data = json.loads(_gunzip(body))
    return data if isinstance(data, dict) else {}


def _question_item(q: dict) -> dict:
    tags = [t for t in (q.get("tags") or []) if isinstance(t, str)]
    owner = q.get("owner") or {}
    return make_item(
        title=html.unescape(q.get("title") or ""),
        url=q.get("link"),
        author=html.unescape(owner.get("display_name") or ""),
        published_at=unix_to_iso(q.get("creation_date")),
        text=f"score {q.get('score', 0)} · {q.get('answer_count', 0)} answers · tags: {', '.join(tags)}",
        raw={
            "question_id": q.get("question_id"),
            "score": q.get("score"),
            "answer_count": q.get("answer_count"),
            "is_answered": q.get("is_answered"),
            "accepted_answer_id": q.get("accepted_answer_id"),
            "view_count": q.get("view_count"),
            "tags": tags,
            "last_activity_at": unix_to_iso(q.get("last_activity_date")),
        },
    )


class StackOverflowChannel(Channel):
    name = "stackoverflow"
    description = "Stack Overflow technical Q&A"

    level = "default"
    actions = (
        Action(
            "search",
            "Search Stack Overflow questions",
            (
                Param("query", "what to search for"),
                Param("limit", "max results", required=False, type=int, default=5),
            ),
            (("stackexchange-api", "_search"),),
            live_test={"query": "python asyncio", "limit": 2},
            public_web=(),
        ),
    )

    def can_handle(self, url: str) -> bool:
        return host_matches(url, "stackoverflow.com")

    def _search(self, *, query: str, limit: int, timeout: float) -> list:
        limit = min(limit, _MAX_LIMIT)
        params = urlencode({
            "order": "desc",
            "sort": "relevance",
            "q": query,
            "site": "stackoverflow",
            "pagesize": limit,
        })
        data = _get_json(f"{_API}?{params}", timeout)
        return [_question_item(q) for q in (data.get("items") or [])[:limit] if isinstance(q, dict)]
