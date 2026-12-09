#!/usr/bin/env python3
"""Rebrand an upstream Agent Reach tree as autoresearch.

Idempotent: run it on a fresh `upstream/main` checkout (see scripts/sync-upstream.sh)
and on an already-rebranded tree alike. Text rules apply to every tracked text file
outside EXCLUDE; then paths containing `agent_reach` are moved with `git mv`.

Usage: python scripts/rebrand.py [--check]
  --check  only report files that would change (exit 1 if any)
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Ordered: earlier rules must not be shadowed by later, broader ones.
RULES = [
    (re.compile(r"[Pp]anniantong/[Aa]gent-[Rr]each"), "Code7unner/autoresearch"),
    (re.compile(r"YOUR_USERNAME/Agent-Reach"), "YOUR_USERNAME/autoresearch"),
    (re.compile(r"AGENT_REACH"), "AUTORESEARCH"),
    (re.compile(r"agent_reach"), "autoresearch"),
    (re.compile(r"agent-reach"), "autoresearch"),
    (re.compile(r"Agent-Reach"), "autoresearch"),
    (re.compile(r"Agent Reach"), "autoresearch"),
    (re.compile(r"agent reach"), "autoresearch"),
]

# Upstream history and files we own or regenerate keep their original wording.
EXCLUDE_PREFIXES = (
    "CHANGELOG.md",
    "LICENSE",
    "README.md",  # ours; it credits upstream by name
    "CLAUDE.md",
    "AGENTS.md",
    "docs/plans/",
    "docs/design/",
    "docs/research-program.md",
    ".github/release-acceptance.json",
    "scripts/rebrand.py",
    "scripts/sync-upstream.sh",
    "tests/eval/",
)


def tracked_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True)
    return [p for p in out.stdout.decode().split("\0") if p]


def rebrand_text(text: str) -> str:
    for pattern, repl in RULES:
        text = pattern.sub(repl, text)
    return text


def main(argv: list[str]) -> int:
    check = "--check" in argv
    changed: list[str] = []
    for rel in tracked_files():
        if rel.startswith(EXCLUDE_PREFIXES):
            continue
        path = ROOT / rel
        if not path.is_file() or path.is_symlink():
            continue
        raw = path.read_bytes()
        if b"\0" in raw:
            continue  # binary
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        new = rebrand_text(text)
        if new != text:
            changed.append(rel)
            if not check:
                path.write_bytes(new.encode("utf-8"))

    moves = sorted({rel for rel in tracked_files() if "agent_reach" in rel})
    if check:
        for rel in changed + moves:
            print(rel)
        return 1 if changed or moves else 0
    # File by file: `git mv agent_reach autoresearch` would nest the package inside an
    # existing autoresearch/ (e.g. one left holding untracked __pycache__ after a checkout).
    for rel in moves:
        dest = rel.replace("agent_reach", "autoresearch")
        (ROOT / dest).parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "mv", "-f", rel, dest], cwd=ROOT, check=True)
    print(f"rebranded {len(changed)} files, moved {len(moves)} paths")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
