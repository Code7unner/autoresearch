# -*- coding: utf-8 -*-
"""Hacker News — story search and comment threads via the public Algolia HN API."""

from __future__ import annotations

import html
import json
import re
import urllib.error
from typing import Optional
from urllib.parse import parse_qs, urlencode, urlsplit

from autoresearch import __version__
from autoresearch.runtime.result import BAD_INPUT, NOT_FOUND, UPSTREAM_BROKEN, ReachError, make_item
from autoresearch.runtime.run import http_request
from autoresearch.utils.url import host_matches

from .base import Action, Channel, Param

_API = "https://hn.algolia.com/api/v1"
_HEADERS = {"User-Agent": f"autoresearch/{__version__} (+https://github.com/Code7unner/autoresearch)"}
_ITEM_URL = "https://news.ycombinator.com/item?id={}"
_MAX_LIMIT = 50

# Truncation limits for the comment tree (read), unchanged from 1.x.
HN_MAX_DEPTH = 3          # nesting depth of the comment tree
HN_MAX_TOP_LEVEL = 30     # top-level comments kept
HN_MAX_CHILDREN = 5       # children kept per comment node
HN_TEXT_LIMIT = 1000      # characters kept per comment / story text

_TAG_RE = re.compile(r"<[^>]+>")
_ITEMS_PATH_RE = re.compile(r"^/api/v1/items/(\d+)/?$")


def _strip_html(text: Optional[str]) -> str:
    """Strip HTML tags and unescape entities from Algolia text fields."""
    if not text:
        return ""
    return html.unescape(_TAG_RE.sub("", text)).strip()


def _get_json(path: str, timeout: float):
    try:
        body = http_request(f"{_API}{path}", timeout=timeout, headers=_HEADERS)
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            # A short backend pause, not the one-hour channel cooldown RATE_LIMITED triggers.
            raise ReachError(UPSTREAM_BROKEN, "Algolia HN API is throttling requests (HTTP 429)",
                             hint="Retry in a minute or two.") from None
        raise
    return json.loads(body)


def parse_item_id(target: str) -> int:
    """A bare id, a news.ycombinator.com/item?id=N link, or an Algolia items link → N."""
    t = str(target).strip()
    if t.isdigit():
        return int(t)
    if host_matches(t, "news.ycombinator.com"):
        ids = parse_qs(urlsplit(t).query).get("id") or []
        if len(ids) == 1 and ids[0].isdigit():
            return int(ids[0])
    elif host_matches(t, "hn.algolia.com"):
        m = _ITEMS_PATH_RE.match(urlsplit(t).path)
        if m:
            return int(m.group(1))
    raise ReachError(
        BAD_INPUT,
        "target must be a Hacker News item id or a https://news.ycombinator.com/item?id=N link",
    )


def _clean_comment(node: dict, depth: int) -> dict:
    """One comment node, recursing up to HN_MAX_DEPTH."""
    cleaned = {
        "author": node.get("author") or "",
        "text": _strip_html(node.get("text"))[:HN_TEXT_LIMIT],
        "created_at": node.get("created_at") or "",
    }
    children = [c for c in (node.get("children") or []) if isinstance(c, dict)]
    if not children:
        return cleaned
    if depth >= HN_MAX_DEPTH:
        cleaned["_truncated"] = len(children)
        return cleaned
    cleaned["children"] = [_clean_comment(c, depth + 1) for c in children[:HN_MAX_CHILDREN]]
    if len(children) > HN_MAX_CHILDREN:
        cleaned["_truncated"] = len(children) - HN_MAX_CHILDREN
    return cleaned


def _story_item(item: dict) -> dict:
    """Story head + depth/width-truncated comment tree."""
    item_id = item.get("id")
    children = [c for c in (item.get("children") or []) if isinstance(c, dict)]
    raw = {
        "id": item_id,
        "type": item.get("type"),
        "link": item.get("url"),
        "points": item.get("points"),
        "parent_id": item.get("parent_id"),
        "story_id": item.get("story_id"),
        "comments": [_clean_comment(c, 1) for c in children[:HN_MAX_TOP_LEVEL]],
    }
    if len(children) > HN_MAX_TOP_LEVEL:
        raw["_truncated"] = len(children) - HN_MAX_TOP_LEVEL
    return make_item(
        title=item.get("title"),
        url=_ITEM_URL.format(item_id) if item_id is not None else None,
        author=item.get("author"),
        published_at=item.get("created_at"),
        text=_strip_html(item.get("text"))[:HN_TEXT_LIMIT],
        raw=raw,
    )


def _hit_item(hit: dict) -> dict:
    object_id = hit.get("objectID")
    hn_url = _ITEM_URL.format(object_id) if object_id else None
    return make_item(
        title=hit.get("title"),
        url=hit.get("url") or hn_url,
        author=hit.get("author"),
        published_at=hit.get("created_at"),
        text=_strip_html(hit.get("story_text"))[:HN_TEXT_LIMIT],
        raw={
            "objectID": object_id,
            "hn_url": hn_url,
            "points": hit.get("points"),
            "num_comments": hit.get("num_comments"),
        },
    )


class HackerNewsChannel(Channel):
    name = "hackernews"
    description = "Hacker News stories and comment threads"

    level = "default"
    actions = (
        Action(
            "search",
            "Search Hacker News stories",
            (
                Param("query", "what to search for"),
                Param("limit", "max results", required=False, type=int, default=5),
            ),
            (("algolia-hn", "_search"),),
            live_test={"query": "rust", "limit": 2},
            public_web=(),
        ),
        Action(
            "read",
            "Read a story with its (trimmed) comment tree",
            (Param("target", "an HN item link (news.ycombinator.com/item?id=N) or item id"),),
            (("algolia-hn", "_read"),),
            live_test={"target": "https://news.ycombinator.com/item?id=1"},
        ),
    )

    def can_handle(self, url: str) -> bool:
        return host_matches(url, "news.ycombinator.com")

    def _search(self, *, query: str, limit: int, timeout: float) -> list:
        limit = min(limit, _MAX_LIMIT)
        params = urlencode({"query": query, "tags": "story", "hitsPerPage": limit})
        data = _get_json(f"/search?{params}", timeout)
        hits = data.get("hits") if isinstance(data, dict) else None
        return [_hit_item(h) for h in (hits or [])[:limit] if isinstance(h, dict)]

    def _read(self, *, target: str, timeout: float) -> list:
        item_id = parse_item_id(target)
        data = _get_json(f"/items/{item_id}", timeout)
        if not isinstance(data, dict) or data.get("id") is None:
            raise ReachError(NOT_FOUND, f"Hacker News item {item_id} not found")
        return [_story_item(data)]
