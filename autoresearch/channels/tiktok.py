# -*- coding: utf-8 -*-
"""TikTok — video metadata + subtitle text and a user's recent videos (yt-dlp).

Read-only: yt-dlp has no working TikTok keyword search (`tiktok:tag` is marked
broken upstream and there is no `ttsearch:` key), so there is no `search` action.

yt-dlp only fetches TikTok subtitles when asked to write them (its
``extract_subtitles`` is lazy), so `read` runs one yt-dlp call that prints the
metadata JSON and writes the subtitle file into a private temp directory.
"""

import json
import os
import re
import time
from urllib.parse import urlsplit

from autoresearch.runtime.result import (
    BAD_INPUT,
    NOT_FOUND,
    RATE_LIMITED,
    ReachError,
    make_item,
    unix_to_iso,
)
from autoresearch.runtime.run import CommandFailed, run_cmd
from autoresearch.utils.paths import private_temporary_directory

from .base import Action, Channel, Param
from .youtube import _iso_date, _ytdlp_argv, vtt_to_text

_DOMAINS = ("tiktok.com",)
_SHORT_HOSTS = ("vm.tiktok.com", "vt.tiktok.com")
_VIDEO_ID_RE = re.compile(r"^\d{15,22}$")
_HANDLE_RE = re.compile(r"^[\w.-]{1,64}$")
#: Video paths yt-dlp's TikTok extractor accepts on www.tiktok.com.
_VIDEO_PATH_RES = (
    re.compile(r"^/@[\w.-]*/video/\d+/?$"),
    re.compile(r"^/share/video/\d+/?$"),
    re.compile(r"^/embed/(?:v2/)?\d+/?$"),
    re.compile(r"^/t/\w+/?$"),
)
_MOBILE_VIDEO_RE = re.compile(r"^/v/(\d+)(?:\.html)?/?$")
_SHORT_PATH_RE = re.compile(r"^/\w+/?$")
_PROFILE_PATH_RE = re.compile(r"^/@([\w.-]{1,64})/?$")
_SRT_TIME_RE = re.compile(r"(\d{2}:\d{2}:\d{2}),(\d{3})")
_RAW_KEYS = (
    "id", "duration", "view_count", "like_count", "comment_count", "repost_count",
    "save_count", "track", "artists", "album", "channel", "channel_id", "uploader_id",
    "uploader_url",
)
_MAX_VIDEOS = 50
#: yt-dlp's error when a subtitle file fails to download (fatal unless --ignore-errors).
_SUBTITLE_FAILURE = "unable to download video subtitles"
_NOT_FOUND_HINT = (
    "TikTok did not return this content: it may be deleted, private, region-restricted, "
    "or refused for this network. Check the link; this channel has no login, do not retry in a loop."
)


def _https(target: str) -> str:
    t = str(target).strip()
    return t if "://" in t else f"https://{t}"


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().rstrip(".")


def video_url(target: str) -> str:
    """Canonical URL yt-dlp's TikTok extractors accept, or BAD_INPUT."""
    from autoresearch.utils.url import host_matches

    t = str(target).strip()
    if _VIDEO_ID_RE.match(t):
        return f"https://www.tiktok.com/@/video/{t}"
    url = _https(t)
    if not host_matches(url, *_DOMAINS):
        raise ReachError(BAD_INPUT, "target must be a TikTok video link (tiktok.com/@user/video/<id> or a vm./vt.tiktok.com short link)")
    parts = urlsplit(url)
    host, path = _host(url), parts.path or "/"
    if host in _SHORT_HOSTS:
        if _SHORT_PATH_RE.match(path):
            return f"https://{host}{path}"
    elif host in ("tiktok.com", "www.tiktok.com", "m.tiktok.com"):
        mobile = _MOBILE_VIDEO_RE.match(path)
        if mobile:
            return f"https://www.tiktok.com/@/video/{mobile.group(1)}"
        if any(r.match(path) for r in _VIDEO_PATH_RES):
            return f"https://www.tiktok.com{path}"
        if _PROFILE_PATH_RE.match(path):
            raise ReachError(BAD_INPUT, "this is a TikTok profile link; use `tiktok videos` for a user's videos")
    raise ReachError(BAD_INPUT, "target must be a TikTok video link (tiktok.com/@user/video/<id> or a vm./vt.tiktok.com short link)")


def profile_url(target: str) -> str:
    """https://www.tiktok.com/@handle from a profile link or @handle; else BAD_INPUT."""
    from autoresearch.utils.url import host_matches

    t = str(target).strip()
    if t.startswith("@") and _HANDLE_RE.match(t[1:]):
        return f"https://www.tiktok.com/{t}"
    url = _https(t)
    if host_matches(url, *_DOMAINS) and _host(url) in ("tiktok.com", "www.tiktok.com", "m.tiktok.com"):
        m = _PROFILE_PATH_RE.match(urlsplit(url).path or "/")
        if m:
            return f"https://www.tiktok.com/@{m.group(1)}"
    raise ReachError(BAD_INPUT, "target must be a TikTok profile link (tiktok.com/@user) or @handle")


def _run_ytdlp(args: list, timeout: float, *, cwd=None, short_link: bool = False) -> str:
    try:
        return run_cmd(_ytdlp_argv(*args), timeout=timeout, cwd=cwd, label="yt-dlp")
    except CommandFailed as exc:
        err = exc.stderr.lower()
        if _SUBTITLE_FAILURE in err:
            raise  # the caller retries without subtitles
        if "unsupported url" in err:
            if short_link:
                raise ReachError(NOT_FOUND, exc.message, hint="The short link did not lead to a TikTok video; it may be expired. Ask for the full video link.") from None
            raise ReachError(BAD_INPUT, exc.message) from None
        if "429" in err or "too many requests" in err:
            raise ReachError(RATE_LIMITED, exc.message) from None
        if any(s in err for s in (
            "video not available",
            "ip address is blocked from accessing this post",
            "you do not have permission to view this post",
            "account is private",
            "does not have any videos posted",
            "unable to extract secondary user id",
            "likely either private",
            "requiring login",
            "log in for access",
            "http error 404",
        )):
            raise ReachError(NOT_FOUND, exc.message, hint=_NOT_FOUND_HINT) from None
        raise


def _subtitle_text(path: str) -> str:
    with open(path, encoding="utf-8", errors="replace") as fh:
        body = fh.read()
    if path.endswith(".srt"):
        body = _SRT_TIME_RE.sub(r"\1.\2", body)
    return vtt_to_text(body)


def _pick_subtitle(tmp: str, info: dict) -> tuple:
    """(lang, text) of the first subtitle yt-dlp wrote, in TikTok's listing order."""
    files = sorted(f for f in os.listdir(tmp) if f.endswith((".vtt", ".srt")))
    by_lang = {f.rsplit(".", 2)[-2]: f for f in files if f.count(".") >= 2}
    order = list((info.get("requested_subtitles") or {}).keys()) + sorted(by_lang)
    for lang in order:
        name = by_lang.get(lang)
        if name:
            text = _subtitle_text(os.path.join(tmp, name))
            if text:
                return lang, text
    return None, ""


def _item(info: dict, *, subtitle_lang=None, subtitle: str = "") -> dict:
    description = (info.get("description") or "").strip()
    text = "\n\n".join(p for p in (description, subtitle) if p)
    raw = {k: info.get(k) for k in _RAW_KEYS}
    raw["subtitle_lang"] = subtitle_lang
    vid = info.get("id")
    return make_item(
        title=info.get("title") or description or None,
        url=info.get("webpage_url") or info.get("url") or (f"https://www.tiktok.com/@/video/{vid}" if vid else None),
        author=info.get("uploader") or info.get("channel"),
        published_at=unix_to_iso(info.get("timestamp")) or _iso_date(info.get("upload_date")) or None,
        text=text,
        raw=raw,
    )


def _single_info(out: str) -> dict:
    lines = [ln for ln in out.splitlines() if ln.strip()]
    if not lines:
        raise ReachError(NOT_FOUND, "yt-dlp returned no video data", hint=_NOT_FOUND_HINT)
    info = json.loads(lines[-1])
    if len(lines) > 1 or info.get("playlist_id") or info.get("_type") == "playlist":
        raise ReachError(BAD_INPUT, "this link points to a list, not one video; use `tiktok videos` for a user's videos")
    return info


class TikTokChannel(Channel):
    name = "tiktok"
    description = "TikTok short videos: metadata, subtitles and a user's recent videos (read-only)"

    level = "default"
    actions = (
        Action(
            "read",
            "Video caption, author, date, stats and subtitle text",
            (Param("target", "TikTok video link (tiktok.com/@user/video/<id>, vm./vt.tiktok.com short link) or numeric video id"),),
            (("yt-dlp", "_ytdlp_read"),),
            live_test={"target": "https://www.tiktok.com/@hankgreen1/video/7047596209028074758"},
        ),
        Action(
            "videos",
            "A user's most recent videos (metadata only, no subtitles)",
            (
                Param("target", "TikTok profile link (tiktok.com/@user) or @handle"),
                Param("limit", "max videos", required=False, type=int, default=5),
            ),
            (("yt-dlp", "_ytdlp_videos"),),
            live_test={"target": "@hankgreen1", "limit": 2},
        ),
    )

    def can_handle(self, url: str) -> bool:
        from autoresearch.utils.url import host_matches

        return host_matches(url, *_DOMAINS)

    def validate_params(self, action: str, params: dict) -> None:
        if action == "read":
            video_url(params.get("target", ""))
        elif action == "videos":
            profile_url(params.get("target", ""))

    # ── unified entry backends ──

    def _ytdlp_read(self, *, target: str, timeout: float) -> list:
        url = video_url(target)
        short_link = _host(url) in _SHORT_HOSTS or urlsplit(url).path.startswith("/t/")
        deadline = time.monotonic() + timeout
        base = ["--no-playlist", "--playlist-items", "1", "--dump-json"]
        with private_temporary_directory(prefix="autoresearch-tiktok-") as tmp:
            try:
                out = _run_ytdlp(
                    [*base, "--no-simulate", "--skip-download",
                     "--write-subs", "--sub-langs", "all", "--sub-format", "vtt/srt",
                     "-o", "%(id)s.%(ext)s", url],
                    timeout, cwd=tmp, short_link=short_link,
                )
            except CommandFailed as exc:
                # Subtitles are optional: a failed caption download must not lose the metadata.
                if _SUBTITLE_FAILURE not in exc.stderr.lower():
                    raise
                out = _run_ytdlp([*base, "--skip-download", url], max(deadline - time.monotonic(), 1.0),
                                 short_link=short_link)
            info = _single_info(out)
            lang, subtitle = _pick_subtitle(tmp, info)
        return [_item(info, subtitle_lang=lang, subtitle=subtitle)]

    def _ytdlp_videos(self, *, target: str, limit: int, timeout: float) -> list:
        url = profile_url(target)
        n = max(1, min(int(limit), _MAX_VIDEOS))
        out = _run_ytdlp(["--flat-playlist", "--playlist-end", str(n), "--dump-json", url], timeout)
        items = []
        for line in out.splitlines():
            if line.strip():
                items.append(_item(json.loads(line)))
        return items[:n]
