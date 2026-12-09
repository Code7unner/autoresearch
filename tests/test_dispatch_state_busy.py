# -*- coding: utf-8 -*-
"""A contended state ledger must not turn a successful backend call into an error."""

from autoresearch.channels.base import Action, Channel, Param
from autoresearch.runtime.result import ReachError


def _item(url):
    return {"title": "t", "url": url, "author": None, "published_at": None, "text": None, "raw": None}


def test_run_action_keeps_items_when_health_write_is_busy(monkeypatch):
    from autoresearch.runtime import dispatch

    class Ok(Channel):
        name = "okchan"
        description = "d"
        level = "default"
        actions = (Action("search", "h", (Param("query", "q"),), (("api", "_s"),)),)

        def can_handle(self, url):
            return False

        def _s(self, *, query, timeout):
            return [_item("https://a.com")]

    real = dispatch._remember

    def busy(channel, action, backend, error):
        if error is None:
            raise ReachError("BUSY", "state locked")
        return real(channel, action, backend, error)

    monkeypatch.setattr(dispatch, "_remember", busy)
    env = dispatch.run_action(Ok(), "search", {"query": "x"}, timeout=5)
    assert env["ok"] is True
    assert env["items"][0]["url"] == "https://a.com"


def test_busy_health_write_after_a_failure_still_tries_the_next_backend(monkeypatch):
    from autoresearch.runtime import dispatch

    class TwoBackends(Channel):
        name = "twobackends"
        description = "d"
        level = "default"
        actions = (Action("search", "h", (Param("query", "q"),), (("first", "_first"), ("second", "_second"))),)

        def can_handle(self, url):
            return False

        def _first(self, *, query, timeout):
            raise ReachError("UPSTREAM_BROKEN", "first backend down")

        def _second(self, *, query, timeout):
            return [_item("https://b.com")]

    def busy(channel, action, backend, error):
        raise ReachError("BUSY", "state locked")

    monkeypatch.setattr(dispatch, "_remember", busy)
    env = dispatch.run_action(TwoBackends(), "search", {"query": "x"}, timeout=5)
    assert env["ok"] is True and env["backend"] == "second"
    assert [a["backend"] for a in env["meta"]["attempts"]] == ["first", "second"]
