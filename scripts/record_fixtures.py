#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Record real per-channel search items into tests/eval/fixtures/ (run on demand).

For each benchmark question and channel, runs the channel's real `search` action
through the dispatcher and saves the returned items (raw upstream data dropped) as
a fixture. The deterministic eval then reflects *real* coverage while the build loop
optimizes code against frozen-but-real data.

Usage:
    python scripts/record_fixtures.py [--limit 5] [--channels hackernews,github,web]
"""

import json
import os
import sys

import yaml

from autoresearch.research import DEFAULT_CHANNELS, build_runners

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_EVAL = os.path.join(_ROOT, "tests", "eval")
_FIXTURES = os.path.join(_EVAL, "fixtures")
_QUESTIONS = os.path.join(_EVAL, "research_questions.yaml")


def _arg(flag, default):
    if flag in sys.argv:
        return sys.argv[sys.argv.index(flag) + 1]
    return default


def main():
    limit = int(_arg("--limit", "5"))
    only = _arg("--channels", "")
    channels = [c.strip() for c in only.split(",") if c.strip()] or list(DEFAULT_CHANNELS)
    runners = build_runners(channels)

    with open(_QUESTIONS, encoding="utf-8") as fh:
        questions = yaml.safe_load(fh)

    for q in questions:
        qid, query = q["id"], q["query"]
        for channel, run in runners.items():
            env = run(query, limit, 45.0)
            if not env.get("ok"):
                err = env.get("error") or {}
                # Keep the existing fixture: a transient failure is not real coverage.
                print(f"  {qid:16} {channel:16} -> ERROR {err.get('code')}: {err.get('message')} (fixture kept)")
                continue
            items = [{**item, "raw": None} for item in env.get("items") or []]
            status = f"{len(items)} items via {env.get('backend')}"
            outdir = os.path.join(_FIXTURES, channel)
            os.makedirs(outdir, exist_ok=True)
            with open(os.path.join(outdir, f"{qid}.json"), "w", encoding="utf-8") as fh:
                json.dump(items, fh, ensure_ascii=False, indent=2)
                fh.write("\n")
            print(f"  {qid:16} {channel:16} -> {status}")


if __name__ == "__main__":
    main()
