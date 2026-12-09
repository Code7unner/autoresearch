# CLAUDE.md

## Project
autoresearch: a Python CLI that gives AI agents search/read access to 21 internet platforms
plus a multi-channel `research` command. Every command prints one JSON object.
Fork of Agent Reach (github.com/Panniantong/Agent-Reach), rebased onto its v2 runtime in 2.0.0.
Positioning: one CLI that installs, manages and drives upstream tools (yt-dlp, gh, OpenCLI,
bili-cli, ...) behind unified `<channel> <action>` commands with backend fallback.
Repo: github.com/Code7unner/autoresearch | License: MIT | Version: 2.0.0

## Commands
- `uv venv && uv pip install -e '.[dev]'` — Dev install
- `pytest tests/ -q` — All tests (no network)
- `ruff check . && mypy autoresearch` — Lint and types (CI runs both)
- `python scripts/eval_research.py -v` — Offline research benchmark (`coverage_score`)
- `python -m autoresearch.cli channels` — List channels/actions
- `python -m autoresearch.cli <channel> <action> ...`, `... research "<query>"`, `... doctor --text`
- `bash test.sh` — Integration test

## Structure
- `autoresearch/cli.py` — console entry; all commands live in `runtime/cli.py`
- `autoresearch/runtime/` — dispatch (backend fallback, cooldowns), result (envelope, error codes),
  manage (setup/add/remove/update/doctor/skill), tools (private tool installs), browser/session code
- `autoresearch/channels/` — one file per platform; `__init__.py` registers `ALL_CHANNELS`
- `autoresearch/backends/` — shared OpenCLI / CloakBrowser / boss helpers
- `autoresearch/research.py` — `research` fan-out on top of `dispatch.run_action`
- `autoresearch/skill/` — agent skill (`SKILL.md` zh, `SKILL_en.md` en, `references/`)
- `scripts/rebrand.py`, `scripts/sync-upstream.sh` — upstream sync tooling
- `tests/eval/` — research benchmark questions + recorded fixtures

## Channel contract (v2)
- Subclass `channels.base.Channel`; set `name`, English `description`, `level`
  (`default`/`optional`/`experimental`), `actions`, and `can_handle(url)`.
- Each `Action(name, help, params, backends, live_test=..., public_web=...)`; `backends` is an
  ordered tuple of `(label, method_name)`. Methods take keyword params plus `timeout`.
- Return items built with `runtime.result.make_item`; raise `ReachError(<CODE>, message)`.
- `search` actions take `query` + `limit` so `research` can use them; `read` takes `target`.
- HTTP through `runtime.run.http_request`; subprocesses through `runtime.run.run_cmd`.

## Conventions
- Python 3.10+ with type hints; `loguru` for logs (stderr), JSON only on stdout
- Commit format: `type(scope): message` (one commit = one thing)
- All upstream tool calls go through public API/CLI, never hack internals

## Rules
- NEVER modify upstream open source projects' source code
- Keep edits to upstream-owned files (runtime/, existing channels, skill) small and isolated;
  each one is a conflict on every upstream sync. New code goes in new files.
- Upstream sync: `scripts/sync-upstream.sh`, then a PR. Merge sync PRs (and any PR carrying
  upstream history) with a merge commit, never squash/rebase.
- Version in TWO places must match: `pyproject.toml`, `autoresearch/__init__.py`.
  Releases need a `## [x.y.z]` CHANGELOG section and `.github/release-acceptance.json`.
- Always new branch for changes, PR to main, never push to main directly
- Run `pytest tests/ -q` before committing — all tests must pass
- Logins: `autoresearch login <channel>` (dedicated browser). Never ask the user for passwords.
