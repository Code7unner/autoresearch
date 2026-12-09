# -*- coding: utf-8 -*-
"""arXiv — scientific paper search via the public arXiv API (Atom feed, no auth).

arXiv asks clients to keep the request rate modest (about one request every 3 s).
"""

from __future__ import annotations

import urllib.error
import xml.etree.ElementTree as ET
from typing import Optional
from urllib.parse import urlencode

from autoresearch import __version__
from autoresearch.runtime.result import BAD_INPUT, UPSTREAM_BROKEN, ReachError, make_item
from autoresearch.runtime.run import http_request
from autoresearch.utils.url import host_matches

from .base import Action, Channel, Param

_API = "https://export.arxiv.org/api/query"
_HEADERS = {"User-Agent": f"autoresearch/{__version__} (+https://github.com/Code7unner/autoresearch)"}
_NS = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
_MAX_LIMIT = 50


def _get(url: str, timeout: float) -> bytes:
    try:
        return http_request(url, timeout=timeout, headers=_HEADERS)
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            raise ReachError(UPSTREAM_BROKEN, "arXiv API is throttling requests (HTTP 429)",
                             hint="arXiv rate-limits bursts; retry in a minute or two.") from None
        raise


def _https(url: str) -> str:
    return "https://" + url[len("http://"):] if url.startswith("http://") else url


def _authors_label(names: list) -> Optional[str]:
    if not names:
        return None
    return ", ".join(names[:3]) + (" et al." if len(names) > 3 else "")


def _entry_item(entry: ET.Element) -> dict:
    def text(tag: str) -> str:
        el = entry.find(tag, _NS)
        return " ".join((el.text or "").split()) if el is not None else ""

    authors = [" ".join((n.text or "").split()) for n in entry.findall("a:author/a:name", _NS)]
    authors = [a for a in authors if a]
    abs_url = _https(text("a:id"))
    pdf = next((_https(link.get("href", "")) for link in entry.findall("a:link", _NS)
                if link.get("title") == "pdf"), None)
    primary = entry.find("arxiv:primary_category", _NS)
    return make_item(
        title=text("a:title"),
        url=abs_url,
        author=_authors_label(authors),
        published_at=text("a:published"),
        text=text("a:summary"),
        raw={
            "arxiv_id": abs_url.rsplit("/abs/", 1)[-1] if "/abs/" in abs_url else None,
            "authors": authors,
            "updated": text("a:updated") or None,
            "primary_category": primary.get("term") if primary is not None else None,
            "categories": [c.get("term") for c in entry.findall("a:category", _NS) if c.get("term")],
            "pdf_url": pdf,
            "doi": text("arxiv:doi") or None,
            "journal_ref": text("arxiv:journal_ref") or None,
        },
    )


class ArxivChannel(Channel):
    name = "arxiv"
    description = "arXiv scientific papers"

    level = "default"
    actions = (
        Action(
            "search",
            "Search arXiv papers",
            (
                Param("query", "what to search for"),
                Param("limit", "max results", required=False, type=int, default=5),
            ),
            (("arxiv-api", "_search"),),
            live_test={"query": "diffusion models", "limit": 2},
            public_web=(),
        ),
    )

    def can_handle(self, url: str) -> bool:
        return host_matches(url, "arxiv.org")

    def _search(self, *, query: str, limit: int, timeout: float) -> list:
        limit = min(limit, _MAX_LIMIT)
        params = urlencode({"search_query": f"all:{query}", "start": 0, "max_results": limit})
        body = _get(f"{_API}?{params}", timeout)
        # The Atom feed never declares a DTD; refusing one rules out entity-expansion tricks.
        if b"<!DOCTYPE" in body.upper():
            raise ReachError(UPSTREAM_BROKEN, "arXiv API returned an unexpected XML document")
        root = ET.fromstring(body)
        entries = root.findall("a:entry", _NS)
        # Malformed queries come back as a single entry whose id points at /api/errors.
        if len(entries) == 1 and "/api/errors" in (entries[0].findtext("a:id", "", _NS) or ""):
            message = " ".join((entries[0].findtext("a:summary", "", _NS) or "").split())
            raise ReachError(BAD_INPUT, f"arXiv rejected the query: {message or 'unknown error'}")
        return [_entry_item(e) for e in entries[:limit]]
