# -*- coding: utf-8 -*-
"""`autoresearch research <query>`: one query, many channels, one JSON object.

Fans a query out to every selected channel's `search` action through the normal
dispatcher (`runtime.dispatch.run_action`, so backend fallback, cooldowns and error
classification all apply), runs them concurrently under one deadline, dedups by
normalized URL across channels, and returns grouped results. autoresearch does no
synthesis and needs no LLM; the calling agent synthesizes.

`run_research` takes injectable runners so tests and the eval harness work offline;
`build_runners` wraps the real dispatcher.
"""

from __future__ import annotations

import threading
import time
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit

from autoresearch.channels import get_all_channels
from autoresearch.channels.base import Channel

from .runtime.result import BAD_INPUT, DEFAULT_HINTS, NOT_FOUND, SCHEMA_VERSION, TIMEOUT

#: (query, limit, timeout) -> v2 envelope dict
Runner = Callable[[str, int, float], dict]

#: Searched when no --channels is given: public channels that need no login and no
#: browser, so a default run never queues for the shared browser and makes a single
#: Exa call (`web`). Filtered further by offline channel status.
DEFAULT_CHANNELS: Tuple[str, ...] = (
    "web", "github", "youtube", "hackernews", "arxiv", "stackoverflow",
    "wikipedia", "semanticscholar", "pubmed",
)

#: Offline statuses (manage.channel_status) that keep a channel out of a default run.
_UNUSABLE = frozenset({"not_added", "needs_setup", "needs_login", "cooldown", "needs_user_action", "broken"})

#: Extra seconds to wait for runners after the outer deadline before reporting TIMEOUT.
_GRACE_SECONDS = 2.0

_TRACKING_PARAMS = frozenset({"ref", "ref_src", "fbclid", "gclid", "igshid", "si", "spm"})


# --------------------------------------------------------------------------- #
# URL normalization (cross-channel dedup)
# --------------------------------------------------------------------------- #

def normalize_url(url: str) -> str:
    """Key for cross-channel dedup.

    Lowercased host without `www.`, path without trailing slash, and the query string
    minus tracking parameters (sorted). The query is kept because it often IS the
    identity (`youtube.com/watch?v=…`, `news.ycombinator.com/item?id=…`). Scheme and
    fragment are dropped.
    """
    if not url:
        return ""
    url = url.strip()
    has_authority = "://" in url.split("?", 1)[0] or url.startswith("//")
    try:
        parts = urlsplit(url if has_authority else "//" + url)
        host = (parts.hostname or "").lower()
    except ValueError:
        # Malformed authority (e.g. an unbalanced "[" from a user-submitted link):
        # dedup on the raw string rather than failing the whole run.
        return url.lower()
    if host.startswith("www."):
        host = host[4:]
    path = (parts.path or "").rstrip("/")
    query = sorted(
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_PARAMS
    )
    return f"{host}{path}" + (f"?{urlencode(query)}" if query else "")


# --------------------------------------------------------------------------- #
# Channel selection
# --------------------------------------------------------------------------- #

def _search_action(ch: Channel):
    return next((a for a in ch.actions if a.name == "search"), None)


def is_searchable(ch: Channel) -> bool:
    """A `search` action taking exactly `query` (+ optional `limit`)."""
    action = _search_action(ch)
    if action is None:
        return False
    names = [p.name for p in action.params]
    required = [p.name for p in action.params if p.required]
    return required == ["query"] and set(names) <= {"query", "limit"}


def plan_channels(
    requested: Optional[Sequence[str]],
    channels: Iterable[Channel],
    status_of: Callable[[Channel], str],
) -> Tuple[List[str], Dict[str, str], List[str], List[str]]:
    """Decide which channels run. Returns (run, skipped {name: status}, unknown, unsupported).

    `unknown` = requested names that are not channels; `unsupported` = registered
    channels without a plain `query` (+ `limit`) search action (e.g. tiktok).

    Pure apart from `status_of`, so it is unit-testable offline.
    - No request: DEFAULT_CHANNELS that are searchable and whose offline status is usable.
    - Explicit request: run every searchable channel asked for, whatever its status
      (the user asked by name; a real failure surfaces as that channel's error).
    """
    by_name = {ch.name: ch for ch in channels}
    searchable = {name for name, ch in by_name.items() if is_searchable(ch)}
    run: List[str] = []
    if requested is None:
        skipped: Dict[str, str] = {}
        for name in DEFAULT_CHANNELS:
            if name not in searchable:
                continue
            status = status_of(by_name[name])
            if status in _UNUSABLE:
                skipped[name] = status
            else:
                run.append(name)
        return run, skipped, [], []
    unknown: List[str] = []
    unsupported: List[str] = []
    for name in dict.fromkeys(requested):
        if name in searchable:
            run.append(name)
        elif name in by_name:
            unsupported.append(name)
        else:
            unknown.append(name)
    return run, {}, unknown, unsupported


#: Live-check error code of the search action → status reported in channels_skipped.
_CHECK_CODE_STATUS = {"NEED_LOGIN": "needs_login", "RATE_LIMITED": "cooldown",
                      "PLATFORM_BLOCKED": "needs_user_action"}


def search_status(ch: Channel, data: dict) -> str:
    """Offline readiness of the channel's `search` action alone.

    Unlike `manage.channel_status`, this ignores prerequisites search does not use
    (youtube's ffmpeg is for transcription) and live-check results of other actions
    (a failed `hackernews read` says nothing about search).
    """
    from .runtime import dispatch, manage, tools

    if not manage.is_added(ch, data):
        return "not_added"
    needed = list(ch.tools) + (["node", "opencli", "chrome"] if ch.login_url else [])
    if any(not tools.present(t) for t in needed) or ch.setup_problems():
        return "needs_setup"
    if dispatch.cooldown(ch.name):
        return "cooldown"
    check = data["checks"].get(ch.name)
    if manage.fresh_actions(ch.name, check).get("search") is False:
        code = (check or {}).get("codes", {}).get("search")
        return _CHECK_CODE_STATUS.get(code, "broken")
    return "ready"


def _offline_status_fn() -> Callable[[Channel], str]:
    from .runtime import state

    data = state.load()

    def status_of(ch: Channel) -> str:
        try:
            return search_status(ch, data)
        except Exception:  # noqa: BLE001 - an unreadable ledger must not block research
            return "unverified"

    return status_of


def build_runners(names: Sequence[str]) -> Dict[str, Runner]:
    """Runners backed by the real dispatcher.

    A channel the user has not added but that declares a public-web route runs on
    that route only, so research never starts the shared browser or copies local
    browser cookies as a side effect.
    """
    from .runtime import manage, public_web, state
    from .runtime.dispatch import run_action

    by_name = {ch.name: ch for ch in get_all_channels()}
    data = state.load()
    runners: Dict[str, Runner] = {}
    for name in names:
        ch = by_name[name]
        action = _search_action(ch)
        public_only = bool(action and action.public_web) and not manage.is_added(ch, data)
        only = public_web.BACKEND if public_only else None

        def runner(query: str, limit: int, timeout: float, _ch=ch, _only=only) -> dict:
            return run_action(_ch, "search", {"query": query, "limit": limit},
                              timeout=timeout, only_backend=_only)

        runners[name] = runner
    return runners


# --------------------------------------------------------------------------- #
# Execution
# --------------------------------------------------------------------------- #

def _error(code: str, message: str) -> dict:
    return {"code": code, "message": message, "hint": DEFAULT_HINTS.get(code, "")}


def run_research(
    query: str,
    runners: Dict[str, Runner],
    *,
    limit: int = 5,
    timeout: float = 45.0,
    skipped: Optional[Dict[str, str]] = None,
    unknown: Optional[List[str]] = None,
    unsupported: Optional[List[str]] = None,
) -> dict:
    """Run `query` on every runner concurrently and return the grouped payload.

    Each runner gets the whole `timeout` as its own budget; the outer wait shares one
    deadline (plus a short grace) so total time is bounded by the slowest channel, not
    the sum. A runner still going after that is reported as TIMEOUT; its daemon thread
    never blocks interpreter exit.
    """
    started = time.monotonic()
    names = list(runners)
    envelopes: Dict[str, dict] = {}
    crashes: Dict[str, BaseException] = {}
    lock = threading.Lock()

    def work(name: str) -> None:
        try:
            env = runners[name](query, limit, timeout)
            with lock:
                envelopes[name] = env
        except BaseException as exc:  # noqa: BLE001 - reported per channel
            with lock:
                crashes[name] = exc

    threads = [threading.Thread(target=work, args=(n,), daemon=True, name=f"research-{n}") for n in names]
    for t in threads:
        t.start()
    deadline = started + timeout + _GRACE_SECONDS
    for t in threads:
        t.join(max(0.0, deadline - time.monotonic()))

    with lock:
        envelopes, crashes = dict(envelopes), dict(crashes)

    per_channel: Dict[str, dict] = {}
    for name in names:
        env = envelopes.get(name)
        if env is None:
            exc = crashes.get(name)
            err = _error("UPSTREAM_BROKEN", f"{type(exc).__name__}: {exc}") if exc else \
                _error(TIMEOUT, f"no answer within {timeout:g}s")
            per_channel[name] = {"ok": False, "backend": None, "elapsed_ms": None, "error": err}
            continue
        meta = env.get("meta") or {}
        info = {"ok": bool(env.get("ok")), "backend": env.get("backend"), "elapsed_ms": meta.get("elapsed_ms")}
        if meta.get("access"):
            info["access"] = meta["access"]
        if not env.get("ok"):
            info["error"] = env.get("error") or _error("UPSTREAM_BROKEN", "channel failed without an error")
        per_channel[name] = info

    # Dedup across channels (not within one), in the order channels were requested.
    seen: set = set()
    results: Dict[str, List[dict]] = {}
    counts: Dict[str, int] = {}
    for name in names:
        if not per_channel[name]["ok"]:
            continue
        kept = []
        local: set = set()
        for item in list(envelopes[name].get("items") or [])[:limit]:
            key = normalize_url(str(item.get("url") or ""))
            if key and key in seen:
                continue
            if key:
                local.add(key)
            kept.append(item)
        seen |= local
        counts[name] = len(kept)
        if kept:
            results[name] = kept

    queried = [n for n in names if per_channel[n]["ok"]]
    ok = bool(queried)
    error = None
    if not ok:
        failures = [per_channel[n]["error"] for n in names if per_channel[n].get("error")]
        notes = ([f"unknown channel(s): {', '.join(unknown)}"] if unknown else []) + \
            ([f"no search action: {', '.join(unsupported)}"] if unsupported else [])
        error = failures[0] if failures else _error(
            BAD_INPUT if notes else NOT_FOUND,
            "no searchable channel was selected" + "".join(f"; {n}" for n in notes),
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "ok": ok,
        "action": "research",
        "query": query,
        "results": results,
        "meta": {
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "channels_queried": queried,
            "channels_failed": [n for n in names if not per_channel[n]["ok"]],
            "channels_skipped": dict(skipped or {}),
            "channels_unknown": list(unknown or []),
            "channels_unsupported": list(unsupported or []),
            "channels_empty": [n for n in queried if counts.get(n, 0) == 0],
            "result_counts": counts,
            "channels": per_channel,
        },
        "error": error,
    }


def research(query: str, channels: Optional[Sequence[str]] = None, *, limit: int = 5,
             timeout: float = 45.0) -> dict:
    """Resolve channels, build dispatcher runners, run. Entry point for the CLI."""
    status_of = _offline_status_fn() if channels is None else (lambda ch: "requested")
    run, skipped, unknown, unsupported = plan_channels(channels, get_all_channels(), status_of)
    return run_research(query, build_runners(run), limit=limit, timeout=timeout,
                        skipped=skipped, unknown=unknown, unsupported=unsupported)


_USAGE = "usage: autoresearch research <query> [--channels a,b] [--limit N] [--timeout SECONDS]"


def cmd_research(args: Sequence[str]) -> dict:
    """Parse `research` arguments and return the payload (the CLI prints it).

    `--timeout` bounds each channel's own call. Browser-backed channels requested with
    --channels may additionally wait in the shared-browser queue, which the dispatcher
    does not count against the timeout.
    """
    import argparse
    import math

    class _Parser(argparse.ArgumentParser):
        def error(self, message):  # raise instead of printing usage and exiting
            raise ValueError(message)

    parser = _Parser(prog="research", add_help=False)
    parser.add_argument("query", nargs="+")
    parser.add_argument("--channels", default=None)
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--timeout", type=float, default=45.0)
    try:
        ns = parser.parse_args(list(args))
        if ns.limit < 1:
            raise ValueError("--limit must be a positive integer")
        if not math.isfinite(ns.timeout) or ns.timeout <= 0:
            raise ValueError("--timeout must be finite and positive")
    except ValueError as exc:
        return {"schema_version": SCHEMA_VERSION, "ok": False, "action": "research", "query": None,
                "results": {}, "meta": {}, "error": _error(BAD_INPUT, f"{exc}; {_USAGE}")}
    channels = [c.strip() for c in ns.channels.split(",") if c.strip()] if ns.channels else None
    return research(" ".join(ns.query), channels, limit=ns.limit, timeout=ns.timeout)
