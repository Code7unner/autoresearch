# -*- coding: utf-8 -*-
"""`research`: URL normalization, channel selection, fan-out, output contract, CLI."""

import json
import threading
import time

import pytest

from autoresearch import research as rs
from autoresearch.channels.base import Action, Channel, Param


def _env(items=None, *, ok=True, backend="api", error=None, access=None):
    meta = {"elapsed_ms": 5, "attempts": []}
    if access:
        meta["access"] = access
    return {"schema_version": 1, "ok": ok, "channel": "x", "action": "search",
            "backend": backend if ok else None, "items": items or [], "meta": meta,
            "error": error}


def _item(url, title="t"):
    return {"title": title, "url": url, "author": None, "published_at": None, "text": None, "raw": None}


# --------------------------------------------------------------------------- #
# normalize_url
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("a, b", [
    ("https://www.Example.com/a/", "http://example.com/a"),
    ("example.com/a#frag", "https://example.com/a"),
    ("https://example.com/a?utm_source=x&b=1", "https://example.com/a?b=1"),
    ("https://example.com/a?b=1&c=2", "https://example.com/a?c=2&b=1"),
    ("https://example.com/a?fbclid=zz", "https://example.com/a"),
])
def test_normalize_url_collapses_equivalent_forms(a, b):
    assert rs.normalize_url(a) == rs.normalize_url(b)


@pytest.mark.parametrize("a, b", [
    ("https://www.youtube.com/watch?v=aaa", "https://www.youtube.com/watch?v=bbb"),
    ("https://news.ycombinator.com/item?id=1", "https://news.ycombinator.com/item?id=2"),
])
def test_normalize_url_keeps_identifying_query(a, b):
    assert rs.normalize_url(a) != rs.normalize_url(b)


@pytest.mark.parametrize("bad", ["http://[::1", "https://example.com]/x", "//[oops/path"])
def test_normalize_url_never_raises_on_malformed_authority(bad):
    assert rs.normalize_url(bad) == bad.lower()


def test_malformed_url_does_not_sink_the_run():
    runners = {
        "a": lambda q, n, t: _env([_item("http://[::1"), _item("https://ok.com/1")]),
        "b": lambda q, n, t: _env([_item("https://ok.com/2")]),
    }
    out = rs.run_research("q", runners, timeout=5)
    assert out["ok"] is True
    assert out["meta"]["result_counts"] == {"a": 2, "b": 1}


def test_normalize_url_empty_and_double_slash_in_query():
    assert rs.normalize_url("") == ""
    assert rs.normalize_url("example.com/p?x=a//b").startswith("example.com/p?")


# --------------------------------------------------------------------------- #
# channel selection
# --------------------------------------------------------------------------- #

def _channel(name, params=(Param("query", "q"), Param("limit", "n", required=False, type=int, default=5)),
             action="search"):
    class C(Channel):
        description = "d"
        level = "default"

        def can_handle(self, url):
            return False

    C.name = name
    C.actions = (Action(action, "h", params, (("api", "_x"),)),)
    return C()


def test_plan_default_uses_default_list_and_offline_status():
    chans = [_channel("github"), _channel("arxiv"), _channel("web"), _channel("twitter"),
             _channel("xueqiu", params=(Param("query", "q"), Param("limit", "n", required=False, type=int)))]
    status = {"github": "unverified", "arxiv": "ready", "web": "cooldown"}
    run, skipped, unknown, unsupported = rs.plan_channels(None, chans, lambda ch: status.get(ch.name, "ready"))
    assert run == ["github", "arxiv"]          # DEFAULT_CHANNELS order
    assert skipped == {"web": "cooldown"}
    assert unknown == [] and unsupported == []  # twitter/xueqiu are opt-in only


def test_plan_explicit_runs_requested_and_splits_unknown_from_unsupported():
    chans = [_channel("github"), _channel("v2ex", action="hot"),
             _channel("linkedin", params=(Param("query", "q"), Param("location", "l")))]
    run, skipped, unknown, unsupported = rs.plan_channels(
        ["github", "v2ex", "linkedin", "nope", "github"], chans, lambda ch: "not_added")
    assert run == ["github"]
    assert skipped == {}
    assert unknown == ["nope"]                 # not a channel at all
    assert unsupported == ["v2ex", "linkedin"]  # real channels without a plain search


def test_unsupported_channel_error_names_the_reason():
    out = rs.run_research("q", {}, unsupported=["tiktok"])
    assert out["ok"] is False and out["error"]["code"] == "BAD_INPUT"
    assert "no search action: tiktok" in out["error"]["message"]
    assert "unknown" not in out["error"]["message"]
    assert out["meta"]["channels_unsupported"] == ["tiktok"]


# --------------------------------------------------------------------------- #
# search_status: readiness of the search action alone
# --------------------------------------------------------------------------- #

def _data(**checks):
    return {"channels": {}, "removed_defaults": [], "checks": checks}


@pytest.fixture
def offline(monkeypatch):
    from autoresearch.runtime import dispatch, manage, tools

    fresh = {}
    monkeypatch.setattr(tools, "present", lambda name: name != "ffmpeg")
    monkeypatch.setattr(dispatch, "cooldown", lambda name: None)
    monkeypatch.setattr(manage, "fresh_actions", lambda name, check: fresh.get(name, {}))
    return fresh


def test_search_status_ignores_prereqs_search_does_not_use(offline):
    from autoresearch.channels.youtube import YouTubeChannel

    assert "ffmpeg" in YouTubeChannel().prereqs
    assert rs.search_status(YouTubeChannel(), _data()) == "ready"


def test_search_status_ignores_other_failed_actions(offline):
    from autoresearch.channels.hackernews import HackerNewsChannel

    offline["hackernews"] = {"read": False, "search": True}
    assert rs.search_status(HackerNewsChannel(), _data(hackernews={"codes": {"read": "TIMEOUT"}})) == "ready"


def test_search_status_reports_failed_search(offline):
    from autoresearch.channels.hackernews import HackerNewsChannel

    offline["hackernews"] = {"search": False}
    broken = _data(hackernews={"codes": {"search": "UPSTREAM_BROKEN"}})
    login = _data(hackernews={"codes": {"search": "NEED_LOGIN"}})
    assert rs.search_status(HackerNewsChannel(), broken) == "broken"
    assert rs.search_status(HackerNewsChannel(), login) == "needs_login"


def test_search_status_respects_removed_defaults_and_cooldown(offline, monkeypatch):
    from autoresearch.channels.arxiv import ArxivChannel
    from autoresearch.runtime import dispatch

    removed = {"channels": {}, "removed_defaults": ["arxiv"], "checks": {}}
    assert rs.search_status(ArxivChannel(), removed) == "not_added"
    monkeypatch.setattr(dispatch, "cooldown", lambda name: {"code": "RATE_LIMITED"})
    assert rs.search_status(ArxivChannel(), _data()) == "cooldown"


def test_every_default_channel_is_registered_and_searchable():
    from autoresearch.channels import get_all_channels

    by_name = {ch.name: ch for ch in get_all_channels()}
    missing = [n for n in rs.DEFAULT_CHANNELS if n not in by_name or not rs.is_searchable(by_name[n])]
    assert missing == []


# --------------------------------------------------------------------------- #
# run_research
# --------------------------------------------------------------------------- #

def test_dedups_across_channels_in_request_order():
    runners = {
        "a": lambda q, n, t: _env([_item("https://x.com/1"), _item("https://x.com/2")]),
        "b": lambda q, n, t: _env([_item("http://www.x.com/1/"), _item("https://x.com/3")]),
    }
    out = rs.run_research("q", runners, limit=5, timeout=5)
    assert [i["url"] for i in out["results"]["a"]] == ["https://x.com/1", "https://x.com/2"]
    assert [i["url"] for i in out["results"]["b"]] == ["https://x.com/3"]
    assert out["meta"]["result_counts"] == {"a": 2, "b": 1}


def test_limit_truncates_each_channel():
    runners = {"a": lambda q, n, t: _env([_item(f"https://x.com/{i}") for i in range(9)])}
    out = rs.run_research("q", runners, limit=3, timeout=5)
    assert len(out["results"]["a"]) == 3


def test_partial_failure_keeps_v2_error_and_access_label():
    err = {"code": "RATE_LIMITED", "message": "429", "hint": "wait", "retry_after_seconds": 60}
    runners = {
        "ok": lambda q, n, t: _env([_item("https://a.com")], access={"completeness_verified": False}),
        "bad": lambda q, n, t: _env(ok=False, error=err),
    }
    out = rs.run_research("q", runners, timeout=5)
    assert out["ok"] is True and out["error"] is None
    assert out["meta"]["channels"]["bad"]["error"] == err
    assert out["meta"]["channels"]["ok"]["access"] == {"completeness_verified": False}
    assert out["meta"]["channels_failed"] == ["bad"]


def test_empty_channel_is_reported_not_dropped():
    out = rs.run_research("q", {"a": lambda q, n, t: _env([])}, timeout=5)
    assert out["ok"] is True
    assert out["meta"]["channels_empty"] == ["a"]
    assert "a" not in out["results"]


def test_runner_exception_becomes_channel_error():
    def boom(q, n, t):
        raise RuntimeError("kaput")

    out = rs.run_research("q", {"a": boom}, timeout=5)
    assert out["ok"] is False
    assert out["error"]["code"] == "UPSTREAM_BROKEN"
    assert "kaput" in out["meta"]["channels"]["a"]["error"]["message"]


def test_slow_channel_times_out_without_blocking_others(monkeypatch):
    monkeypatch.setattr(rs, "_GRACE_SECONDS", 0.05)
    release = threading.Event()

    def slow(q, n, t):
        release.wait(5)
        return _env([_item("https://slow.com")])

    started = time.monotonic()
    out = rs.run_research("q", {"fast": lambda q, n, t: _env([_item("https://f.com")]), "slow": slow},
                          timeout=0.2)
    release.set()
    assert time.monotonic() - started < 2
    assert out["meta"]["channels"]["slow"]["error"]["code"] == "TIMEOUT"
    assert out["results"]["fast"][0]["url"] == "https://f.com"


def test_runners_receive_query_limit_and_timeout():
    seen = []
    rs.run_research("hello", {"a": lambda q, n, t: seen.append((q, n, t)) or _env()}, limit=7, timeout=9)
    assert seen == [("hello", 7, 9)]


def test_nothing_selected_is_an_error():
    out = rs.run_research("q", {}, unknown=["nope"])
    assert out["ok"] is False
    assert out["error"]["code"] == "BAD_INPUT"
    assert out["meta"]["channels_unknown"] == ["nope"]


# --------------------------------------------------------------------------- #
# dispatcher runners
# --------------------------------------------------------------------------- #

def test_build_runners_keeps_unadded_public_web_channels_on_public_route(monkeypatch):
    from autoresearch.channels import get_all_channels
    from autoresearch.runtime import dispatch, manage

    calls = []
    monkeypatch.setattr(dispatch, "run_action",
                        lambda ch, action, params, timeout, only_backend: calls.append((ch.name, only_backend)) or _env())
    monkeypatch.setattr(manage, "is_added", lambda ch, data=None: ch.name != "twitter")
    names = [n for n in ("twitter", "github") if n in {c.name for c in get_all_channels()}]
    runners = rs.build_runners(names)
    for name in names:
        runners[name]("q", 2, 5)
    assert ("twitter", "public-web") in calls
    assert ("github", None) in calls


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def test_cli_research_prints_one_json_object(monkeypatch, capsys):
    from autoresearch.runtime import cli

    seen = {}

    def fake(query, channels, *, limit, timeout):
        seen.update(query=query, channels=channels, limit=limit, timeout=timeout)
        return {"schema_version": 1, "ok": True, "action": "research", "query": query,
                "results": {}, "meta": {}, "error": None}

    monkeypatch.setattr(rs, "research", fake)
    code = cli.main(["research", "rust", "async", "--channels", "github, arxiv", "--limit", "3"])
    out = json.loads(capsys.readouterr().out)
    assert code == 0 and out["ok"] is True
    assert seen == {"query": "rust async", "channels": ["github", "arxiv"], "limit": 3, "timeout": 45.0}


@pytest.mark.parametrize("args", [["research"], ["research", "q", "--limit", "0"],
                                  ["research", "q", "--timeout", "nan"], ["research", "q", "--bogus"]])
def test_cli_research_bad_input(capsys, args):
    from autoresearch.runtime import cli

    assert cli.main(args) == 1
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "BAD_INPUT"
