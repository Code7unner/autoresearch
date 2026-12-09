# -*- coding: utf-8 -*-
"""Skill language: English by default, Chinese for Chinese locales, AUTORESEARCH_LANG wins."""

import pytest

from autoresearch.runtime.manage import _skill_lang

_VARS = ("AUTORESEARCH_LANG", "LC_ALL", "LC_MESSAGES", "LANG")


@pytest.mark.parametrize("env, expected", [
    ({}, "en"),
    ({"LANG": "zh_CN.UTF-8"}, "zh"),
    ({"LANG": "en_US.UTF-8"}, "en"),
    ({"LANG": "ru_RU.UTF-8"}, "en"),
    ({"AUTORESEARCH_LANG": "en", "LANG": "zh_CN.UTF-8"}, "en"),
    ({"AUTORESEARCH_LANG": "zh", "LANG": "en_US.UTF-8"}, "zh"),
    ({"LC_ALL": "zh_TW.UTF-8", "LANG": "en_US.UTF-8"}, "zh"),
])
def test_skill_lang(monkeypatch, env, expected):
    for var in _VARS:
        monkeypatch.delenv(var, raising=False)
    for var, value in env.items():
        monkeypatch.setenv(var, value)
    assert _skill_lang() == expected
