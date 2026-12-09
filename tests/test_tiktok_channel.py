# -*- coding: utf-8 -*-
"""Dedicated tests for the ``tiktok`` channel.

TikTok is read-only and rides yt-dlp: `read` prints the metadata JSON and writes
the subtitle file in one call, `videos` lists a profile with --flat-playlist.
These tests replace ``run_cmd`` so every path runs offline.
"""

import json
import os

import pytest

from autoresearch.channels import tiktok as tt
from autoresearch.channels.tiktok import TikTokChannel
from autoresearch.runtime.dispatch import run_action
from autoresearch.runtime.result import BAD_INPUT, NOT_FOUND, RATE_LIMITED, ReachError
from autoresearch.runtime.run import CommandFailed

VIDEO = "https://www.tiktok.com/@hankgreen1/video/7047596209028074758"

INFO = {
    "id": "7047596209028074758",
    "title": "TikTok video #7047596209028074758",
    "description": "bippity bottoms #fyp",
    "uploader": "hankgreen1",
    "channel": "Hank Green",
    "channel_id": "MS4wLjABAAAA",
    "uploader_id": "112538014098092032",
    "uploader_url": "https://www.tiktok.com/@hankgreen1",
    "timestamp": 1640896362,
    "upload_date": "20211230",
    "duration": 21,
    "view_count": 1400000,
    "like_count": 270400,
    "comment_count": 4396,
    "repost_count": 5149,
    "save_count": 4093,
    "track": "original sound",
    "artists": ["Hank Green"],
    "webpage_url": VIDEO,
    "formats": [{"url": "https://cdn.example/video.mp4"}],
    "requested_subtitles": {"eng-US": {"ext": "vtt"}},
    "playlist": None,
    "playlist_index": None,
}

VTT = """WEBVTT


00:00:00.044 --> 00:00:00.704
One of the things

00:00:00.704 --> 00:00:01.843
I don't love about our society
"""

SRT = """1
00:00:00,044 --> 00:00:00,704
Hola a todos

2
00:00:00,704 --> 00:00:01,843
Que tal
"""


class FakeYtdlp:
    """Records argv; optionally writes subtitle files into cwd, prints stdout or fails."""

    def __init__(self, stdout="", files=None, fail=None):
        self.stdout = stdout
        self.files = files or {}
        self.fail = list(fail or [])
        self.calls = []

    def __call__(self, argv, *, timeout, cwd=None, label=None, **_kw):
        self.calls.append({"argv": list(argv), "timeout": timeout, "cwd": cwd, "label": label})
        if self.fail:
            stderr = self.fail.pop(0)
            if stderr is not None:
                raise CommandFailed("UPSTREAM_BROKEN", f"yt-dlp exited 1: {stderr.splitlines()[-1]}", stderr=stderr)
        if cwd:
            for name, body in self.files.items():
                with open(os.path.join(cwd, name), "w", encoding="utf-8") as fh:
                    fh.write(body)
        return self.stdout


@pytest.fixture
def fake(monkeypatch):
    def install(**kw):
        f = FakeYtdlp(**kw)
        monkeypatch.setattr(tt, "run_cmd", f)
        return f

    return install


# --- can_handle ---

def test_can_handle_matches_tiktok_hosts():
    ch = TikTokChannel()
    for url in [VIDEO, "https://vm.tiktok.com/ZTR45GpSF/", "https://vt.tiktok.com/ZSe4FqkKd",
                "https://TIKTOK.COM/@x", "https://m.tiktok.com/v/1.html"]:
        assert ch.can_handle(url) is True, url
    for url in ["https://example.com", "https://tiktok.com.evil.test/@x/video/1",
                "https://www.douyin.com/video/1", "https://youtube.com/watch?v=x", ""]:
        assert ch.can_handle(url) is False, url


def test_channel_shape():
    ch = TikTokChannel()
    assert ch.name == "tiktok"
    assert ch.level == "default"
    assert not ch.session and not ch.login_url and not ch.tools
    names = [a.name for a in ch.actions]
    assert names == ["read", "videos"]
    read = ch.actions[0]
    assert [p.name for p in read.params] == ["target"]
    assert read.public_web == ()
    for action in ch.actions:
        assert action.live_test
        for _label, method in action.backends:
            assert callable(getattr(ch, method))


# --- target normalisation ---

@pytest.mark.parametrize("target, expected", [
    (VIDEO, VIDEO),
    ("tiktok.com/@hankgreen1/video/7047596209028074758", VIDEO),
    ("https://tiktok.com/@hankgreen1/video/7047596209028074758?lang=en", VIDEO),
    ("https://m.tiktok.com/v/7047596209028074758.html", "https://www.tiktok.com/@/video/7047596209028074758"),
    ("7047596209028074758", "https://www.tiktok.com/@/video/7047596209028074758"),
    ("https://vm.tiktok.com/ZTR45GpSF/", "https://vm.tiktok.com/ZTR45GpSF/"),
    ("https://vt.tiktok.com/ZSe4FqkKd", "https://vt.tiktok.com/ZSe4FqkKd"),
    ("https://www.tiktok.com/t/ZTRC5xgJp", "https://www.tiktok.com/t/ZTRC5xgJp"),
    ("https://www.tiktok.com/share/video/7668090902816017671/", "https://www.tiktok.com/share/video/7668090902816017671/"),
])
def test_video_url_accepts_tiktok_video_links(target, expected):
    assert tt.video_url(target) == expected


@pytest.mark.parametrize("target", [
    "https://example.com/@x/video/1",
    "https://tiktok.com.evil.test/@x/video/7047596209028074758",
    "https://www.tiktok.com/@hankgreen1",
    "https://www.tiktok.com/tag/fyp",
    "https://www.tiktok.com/music/Build-6956990112127585029",
    "ftp://www.tiktok.com/@x/video/1",
    "hello",
    "",
])
def test_video_url_rejects_non_video_targets(target):
    with pytest.raises(ReachError) as exc:
        tt.video_url(target)
    assert exc.value.code == BAD_INPUT


@pytest.mark.parametrize("target, expected", [
    ("@hankgreen1", "https://www.tiktok.com/@hankgreen1"),
    ("https://www.tiktok.com/@hank.green_1/", "https://www.tiktok.com/@hank.green_1"),
    ("tiktok.com/@hankgreen1?lang=en", "https://www.tiktok.com/@hankgreen1"),
])
def test_profile_url_accepts_profiles(target, expected):
    assert tt.profile_url(target) == expected


@pytest.mark.parametrize("target", [VIDEO, "https://example.com/@x", "@", "@bad/handle", "hankgreen1", ""])
def test_profile_url_rejects_others(target):
    with pytest.raises(ReachError) as exc:
        tt.profile_url(target)
    assert exc.value.code == BAD_INPUT


def test_run_action_rejects_non_tiktok_target_before_running_ytdlp(fake):
    f = fake(stdout=json.dumps(INFO))
    out = run_action(TikTokChannel(), "read", {"target": "https://youtube.com/watch?v=abc"})
    assert out["ok"] is False and out["error"]["code"] == BAD_INPUT
    out = run_action(TikTokChannel(), "videos", {"target": VIDEO})
    assert out["ok"] is False and out["error"]["code"] == BAD_INPUT
    assert f.calls == []


# --- read ---

def test_read_returns_metadata_and_subtitle_text(fake):
    f = fake(stdout=json.dumps(INFO) + "\n", files={"7047596209028074758.eng-US.vtt": VTT})
    out = run_action(TikTokChannel(), "read", {"target": VIDEO})

    assert out["ok"] is True, out
    assert out["backend"] == "yt-dlp"
    [item] = out["items"]
    assert item["title"] == INFO["title"]
    assert item["url"] == VIDEO
    assert item["author"] == "hankgreen1"
    assert item["published_at"] == "2021-12-30T20:32:42Z"
    assert item["text"] == "bippity bottoms #fyp\n\nOne of the things\nI don't love about our society"
    raw = item["raw"]
    assert raw["view_count"] == 1400000 and raw["like_count"] == 270400
    assert raw["comment_count"] == 4396 and raw["duration"] == 21
    assert raw["track"] == "original sound" and raw["artists"] == ["Hank Green"]
    assert raw["subtitle_lang"] == "eng-US"
    assert "formats" not in raw

    [call] = f.calls
    argv = call["argv"]
    assert call["label"] == "yt-dlp"
    assert argv[-1] == VIDEO
    for flag in ("--dump-json", "--no-simulate", "--skip-download", "--write-subs", "--no-playlist"):
        assert flag in argv
    assert argv[argv.index("--sub-format") + 1] == "vtt/srt"
    assert call["cwd"] and not os.path.exists(call["cwd"])  # private temp dir cleaned up


def test_read_without_subtitles_uses_description_only(fake):
    info = dict(INFO, requested_subtitles=None, timestamp=None)
    fake(stdout=json.dumps(info))
    [item] = TikTokChannel()._ytdlp_read(target=VIDEO, timeout=30)
    assert item["text"] == "bippity bottoms #fyp"
    assert item["raw"]["subtitle_lang"] is None
    assert item["published_at"] == "2021-12-30"  # upload_date fallback


def test_read_converts_srt_and_prefers_listing_order(fake):
    info = dict(INFO, description="", requested_subtitles={"spa-ES": {}, "eng-US": {}})
    fake(stdout=json.dumps(info), files={
        "7047596209028074758.eng-US.vtt": VTT,
        "7047596209028074758.spa-ES.srt": SRT,
    })
    [item] = TikTokChannel()._ytdlp_read(target=VIDEO, timeout=30)
    assert item["text"] == "Hola a todos\nQue tal"
    assert item["raw"]["subtitle_lang"] == "spa-ES"


def test_read_retries_without_subtitles_when_caption_download_fails(fake):
    f = fake(
        stdout=json.dumps(dict(INFO, requested_subtitles=None)),
        fail=["ERROR: Unable to download video subtitles for 'eng-US': HTTP Error 404: Not Found", None],
    )
    [item] = TikTokChannel()._ytdlp_read(target=VIDEO, timeout=30)
    assert item["text"] == "bippity bottoms #fyp"
    assert len(f.calls) == 2
    assert "--write-subs" in f.calls[0]["argv"]
    assert "--write-subs" not in f.calls[1]["argv"]
    assert 0 < f.calls[1]["timeout"] <= 30


def test_read_rejects_link_that_expands_to_a_list(fake):
    fake(stdout=json.dumps(dict(INFO, playlist_id="MS4w", playlist="hankgreen1")))
    with pytest.raises(ReachError) as exc:
        TikTokChannel()._ytdlp_read(target="https://vm.tiktok.com/ZTR45GpSF/", timeout=30)
    assert exc.value.code == BAD_INPUT


def test_read_empty_output_is_not_found(fake):
    fake(stdout="")
    with pytest.raises(ReachError) as exc:
        TikTokChannel()._ytdlp_read(target=VIDEO, timeout=30)
    assert exc.value.code == NOT_FOUND


# --- error mapping ---

@pytest.mark.parametrize("stderr, code", [
    ("ERROR: [TikTok] 6748451240264420610: Your IP address is blocked from accessing this post", NOT_FOUND),
    ("ERROR: [TikTok] 1: Video not available, status code 10231", NOT_FOUND),
    ("ERROR: [TikTok] 1: You do not have permission to view this post. Log into an account that has access", NOT_FOUND),
    ("ERROR: [tiktok:user] x: Unable to extract secondary user ID. If you are able", NOT_FOUND),
    ("ERROR: [tiktok:user] x: This user's account is private. Log into an account that has access", NOT_FOUND),
    ("ERROR: [TikTok] 1: HTTP Error 429: Too Many Requests", RATE_LIMITED),
    ("ERROR: Unsupported URL: https://www.tiktok.com/foo", BAD_INPUT),
])
def test_ytdlp_errors_map_to_unified_codes(fake, stderr, code):
    fake(fail=[stderr])
    with pytest.raises(ReachError) as exc:
        tt._run_ytdlp(["--dump-json", VIDEO], 30)
    assert exc.value.code == code


def test_expired_short_link_is_not_found(fake):
    fake(fail=["ERROR: Unsupported URL: https://www.tiktok.com/?_r=1"])
    out = run_action(TikTokChannel(), "read", {"target": "https://vm.tiktok.com/ZTR45GpSF/"})
    assert out["ok"] is False
    assert out["error"]["code"] == NOT_FOUND
    assert "short link" in out["error"]["hint"]


def test_unknown_ytdlp_failure_stays_upstream_broken(fake):
    fake(fail=["ERROR: [TikTok] 1: Unable to extract universal data for rehydration"])
    out = run_action(TikTokChannel(), "read", {"target": VIDEO})
    assert out["ok"] is False
    assert out["error"]["code"] == "UPSTREAM_BROKEN"


# --- videos ---

def _flat(vid, title, ts):
    return json.dumps({
        "_type": "url", "id": vid, "title": title, "description": title + " #tag",
        "uploader": "hankgreen1", "timestamp": ts, "view_count": 10, "like_count": 2,
        "comment_count": 1, "duration": 30, "subtitles": None,
        "url": f"https://www.tiktok.com/@hankgreen1/video/{vid}",
        "webpage_url": f"https://www.tiktok.com/@hankgreen1/video/{vid}",
    })


def test_videos_lists_recent_videos(fake):
    f = fake(stdout="\n".join([_flat("1", "first", 1796504063), _flat("2", "second", 1796000000)]) + "\n")
    out = run_action(TikTokChannel(), "videos", {"target": "@hankgreen1", "limit": 2})

    assert out["ok"] is True, out
    assert [i["title"] for i in out["items"]] == ["first", "second"]
    first = out["items"][0]
    assert first["url"] == "https://www.tiktok.com/@hankgreen1/video/1"
    assert first["author"] == "hankgreen1"
    assert first["text"] == "first #tag"
    assert first["published_at"].endswith("Z")
    assert first["raw"]["view_count"] == 10
    argv = f.calls[0]["argv"]
    assert argv[-1] == "https://www.tiktok.com/@hankgreen1"
    assert "--flat-playlist" in argv
    assert argv[argv.index("--playlist-end") + 1] == "2"


@pytest.mark.parametrize("limit, expected", [(0, "1"), (500, str(tt._MAX_VIDEOS))])
def test_videos_clamps_limit(fake, limit, expected):
    f = fake(stdout=_flat("1", "first", 1796504063))
    TikTokChannel()._ytdlp_videos(target="@hankgreen1", limit=limit, timeout=30)
    argv = f.calls[0]["argv"]
    assert argv[argv.index("--playlist-end") + 1] == expected


def test_videos_unknown_user_is_not_found(fake):
    fake(fail=["ERROR: [tiktok:user] nosuchuser: Unable to extract secondary user ID. If you are able"])
    out = run_action(TikTokChannel(), "videos", {"target": "@nosuchuser"})
    assert out["ok"] is False and out["error"]["code"] == NOT_FOUND


# --- shared yt-dlp launcher ---

def test_uses_shared_ytdlp_launcher_with_system_trust_store(fake, monkeypatch):
    monkeypatch.setenv("SSL_CERT_FILE", "/etc/ssl/corp-bundle.pem")
    f = fake(stdout=json.dumps(INFO))
    TikTokChannel()._ytdlp_read(target=VIDEO, timeout=30)
    argv = f.calls[0]["argv"]
    assert argv[1:3] == ["-m", "yt_dlp"]
    assert argv[argv.index("--compat-options") + 1] == "no-certifi"
