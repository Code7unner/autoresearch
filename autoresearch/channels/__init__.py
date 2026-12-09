# -*- coding: utf-8 -*-
"""
Channel registry — every platform exposed by `autoresearch <channel> <action>`.
"""

from typing import List, Optional

from .arxiv import ArxivChannel
from .base import Channel
from .bilibili import BilibiliChannel
from .boss import BossChannel
from .facebook import FacebookChannel
from .github import GitHubChannel
from .hackernews import HackerNewsChannel
from .instagram import InstagramChannel
from .linkedin import LinkedInChannel
from .pubmed import PubMedChannel
from .reddit import RedditChannel
from .semanticscholar import SemanticScholarChannel
from .stackoverflow import StackOverflowChannel
from .tiktok import TikTokChannel
from .twitter import TwitterChannel
from .v2ex import V2EXChannel
from .web import WebChannel
from .wikipedia import WikipediaChannel
from .xiaohongshu import XiaoHongShuChannel
from .xiaoyuzhou import XiaoyuzhouChannel
from .xueqiu import XueqiuChannel
from .youtube import YouTubeChannel

ALL_CHANNELS: List[Channel] = [
    GitHubChannel(),
    TwitterChannel(),
    YouTubeChannel(),
    RedditChannel(),
    FacebookChannel(),
    InstagramChannel(),
    BilibiliChannel(),
    XiaoHongShuChannel(),
    LinkedInChannel(),
    BossChannel(),
    V2EXChannel(),
    XueqiuChannel(),
    XiaoyuzhouChannel(),
    WebChannel(),
]

# autoresearch channels (not in upstream Agent Reach). Kept in their own list so
# upstream syncs touch as little of this file as possible.
ALL_CHANNELS += [
    HackerNewsChannel(),
    ArxivChannel(),
    SemanticScholarChannel(),
    PubMedChannel(),
    StackOverflowChannel(),
    WikipediaChannel(),
    TikTokChannel(),
]


def get_channel(name: str) -> Optional[Channel]:
    """Get a channel by name."""
    for ch in ALL_CHANNELS:
        if ch.name == name:
            return ch
    return None


def get_all_channels() -> List[Channel]:
    """Get all registered channels."""
    return ALL_CHANNELS


__all__ = [
    "Channel",
    "ALL_CHANNELS",
    "get_channel",
    "get_all_channels",
]
