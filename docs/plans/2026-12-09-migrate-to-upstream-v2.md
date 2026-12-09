# Migrate autoresearch onto upstream Agent Reach v2 (1.6.1)

Date: 2026-12-09 · Branch `feat/migrate-to-upstream-v2` (worktree `../autoresearch-v2`)
Revision 2, after design / readiness / zoom-out reviews.

## Goal

autoresearch forked Agent Reach at 1762426 (2026-04-13). Upstream has since shipped 289
commits and rewrote the product (v2 runtime, 1.6.1). We adopt upstream v2 as the base and
re-apply what is ours:

1. the autoresearch brand (distribution, CLI, package, state dir, repo URLs),
2. channels upstream never had: hackernews, arxiv, stackoverflow, wikipedia,
   semanticscholar, pubmed, tiktok,
3. the `research` fan-out and its eval harness.

Channels upstream removed (douyin, weibo, wechat, rss, exa_search) stay removed (owner
decision). Exa search survives as `web search`.

## Non-goals

- No change to upstream behaviour beyond the rebrand, a few small fixes listed below, and
  our additions. Upstream code is edited only where unavoidable, to keep syncs cheap.
- No compatibility shims for the 1.x CLI (`format`, `watch`, `check-update`,
  `doctor --fix`, `configure --from-browser`, mcporter MCP). 2.0.0 is breaking.
- Translating upstream's Chinese runtime strings (install report, hints). Deferred: every
  translated line would conflict on every sync. Follow-up: offer upstream an English
  variant via their existing `lang` switch.

## Git strategy and future syncs

1. Branch from `upstream/main` (8d9ecc1). Done: `git merge -s ours origin/main` (0e6d45e)
   records the fork history as a parent and keeps the upstream tree.
2. The rebrand is a script, `scripts/rebrand.py` (ordered rules + exclusions, idempotent),
   committed alone as "upstream, rebranded".
3. Future sync, documented in `scripts/sync-upstream.sh` (replaces the fork's unrelated
   x-reader diff script):
   `git checkout -B upstream-rebranded upstream/main && python scripts/rebrand.py && git commit -am "chore(sync): upstream <sha>, rebranded"`,
   then `git checkout -b sync/<date> main && git merge upstream-rebranded`. Merge base is
   the previous upstream tip; rebrand edits are identical on both sides, so conflicts
   appear only where our hand edits overlap new upstream changes. New upstream files
   arrive already rebranded.
4. The PR into `main` MUST be merged with "Create a merge commit" (no squash/rebase),
   otherwise the upstream parent link is lost and the next sync conflicts everywhere.
5. Keep hand edits to upstream files minimal and isolated: our channels are registered via
   one import block in `channels/__init__.py`, `research` via one branch + one HELP line
   in `runtime/cli.py`.

## Fork-only tracked files (decision per file)

`-s ours` drops every fork file upstream lacks. Restore from `origin/main` or drop:

| file | decision |
|---|---|
| `CLAUDE.md`, `AGENTS.md` | restore, then update CLAUDE.md (Phase 6). AGENTS.md restored unchanged (owner has local edits) |
| `.claude/settings.local.json` | restore unchanged (deleting it would clash with local edits on pull) |
| `CHANGELOG.md` (both exist) | ours: fork CHANGELOG + new 2.0.0 entry on top; upstream history linked, not copied |
| `uv.lock`, `docs/dependency-locking.md` | drop; follow upstream (uv.lock is gitignored there). Owner's local uv.lock edits survive as untracked |
| `docs/design/research-command.md`, `docs/research-program.md` | restore, update to v2 |
| `docs/design/hackernews-channel.md` | restore as is (history) |
| `docs/design/session-health-checks.md`, `docs/NEXT_SESSION.md`, `docs/cookie-export.md`, `config/mcporter.json`, `.env.example` | drop (superseded / 1.x only) |
| `scripts/eval_research.py`, `scripts/record_fixtures.py`, `tests/eval/**` | restore, port (Phase 4) |
| `scripts/sync-upstream.sh` | replace (see Git strategy) |
| 1.x tests (`test_cli`, `test_core`, `test_doctor`, `test_adapters`, `test_proc`, `test_session_health`, `test_skill_command`, `test_manual_channels`, `test_doc_consistency`, `test_xhs_format`, `test_xiaoyuzhou_install`, `test_twitter_channel`) | drop; they test removed 1.x code. `test_research.py`, `test_tiktok_channel.py` rewritten |
| `.gitignore` entries `results.tsv`, `.gstack/`, `.idea/` | add |

## Fork commit audit (1762426..origin/main, 41 non-merge commits)

Each is ported, superseded by v2, or dropped; the table goes into the PR description.
Ported: hackernews, research + connectors (arxiv, stackoverflow, wikipedia,
semanticscholar, pubmed, reddit/youtube/twitter/exa via their v2 search actions), tiktok,
translate-to-English (README/skill default only), rebrand. Superseded by v2: doctor
`--fix`, session liveness probe, configure from stdin, reddit install hint fix, offline
public-API checks (v2 doctor is offline), proc retry (dispatch fallback), installer
consistency fixes. Dropped: mcporter config, cookie extraction, NEXT_SESSION docs.

## Phases

### Phase 1 — Rebrand via script (one commit)

`scripts/rebrand.py`, applied to all tracked text files except the exclusion list, then
`git mv agent_reach autoresearch`. Ordered rules (case-sensitive, first match wins):

1. `Panniantong/Agent-Reach`, `Panniantong/agent-reach` → `Code7unner/autoresearch`
2. `AGENT_REACH_` → `AUTORESEARCH_` (env vars)
3. `agent_reach` → `autoresearch`
4. `agent-reach` → `autoresearch` (CLI, PyPI name, `~/.agent-reach`, OURS marker,
   User-Agent, skill name, legacy pipx/venv names)
5. `Agent Reach` → `autoresearch`

Exclusions: `CHANGELOG.md`, `LICENSE`, `docs/plans/2026-1*` (upstream records),
`.github/release-acceptance.json` (regenerated in Phase 8), `scripts/rebrand.py`,
`scripts/sync-upstream.sh`, this plan. Third-party names with "agent" (`boss-agent-cli`)
are unaffected by these rules; verify with a diff review.

Hand edits after the script (separate commit): `pyproject.toml` version `2.0.0`,
authors, description; `autoresearch/__init__.py` version; README credit line "based on
Agent Reach by Panniantong". Reinstall the worktree venv. Gate: 619 tests green, mypy,
ruff.

### Phase 2 — English by default (small)

- `runtime/manage.py:_skill_lang` fallback `zh` → `en` (one line); keep both SKILL files.
- README: English, from `docs/README_en.md`, rebranded, our channels and `research`,
  upstream credit, no upstream sponsors. Chinese README dropped; `docs/README_en.md`
  dropped (README is the English one).
- Our new channels: English descriptions and English `onboarding.py` table entries
  (`_PUBLIC_ACCESS`, `_DISPLAY_NAMES`, `_CAPABILITY_LIMITS`) so they don't fall back to the
  Chinese default.

### Phase 3 — Port fork-only channels to v2 Channel/Action

Common contract:
- One file per channel in `autoresearch/channels/`, appended to `ALL_CHANNELS` in one
  block. `level = "default"`, no tools, no session, no login.
- HTTP via `runtime.run.http_request` (bounded, timeout) with an explicit
  `User-Agent: autoresearch/<ver> (+https://github.com/Code7unner/autoresearch)` (Wikimedia
  UA policy); NCBI gets `tool=autoresearch` (no email). https everywhere.
- Rows via `make_item`; the upstream payload subset kept in `raw`.
- `search` actions: params `query` (str) + `limit` (int, default 5, clamped per API max),
  `live_test={"query": ..., "limit": 2}`, `public_web=()`.
- `read` actions: single param named `target` (required by `cli._cmd_read`), with a
  `live_test` URL.
- Errors: `BAD_INPUT` (bad target), `NOT_FOUND`. HTTP 429 from the free academic APIs maps
  to `UPSTREAM_BROKEN` (120 s backend pause) instead of `RATE_LIMITED` (1 h channel-wide
  cooldown); semanticscholar keeps its one in-channel retry when `Retry-After` ≤ 5 s.

| channel | actions | API |
|---|---|---|
| hackernews | search, read (story + trimmed comment tree, 1.x limits) | Algolia HN |
| arxiv | search | export.arxiv.org Atom |
| stackoverflow | search | api.stackexchange.com |
| wikipedia | search | MediaWiki API |
| semanticscholar | search | api.semanticscholar.org graph |
| pubmed | search | NCBI E-utilities (esearch + esummary) |
| tiktok | read (metadata + subtitle text) | yt-dlp, reusing youtube channel helpers; new code (1.x had only `check`) |

Tests: one test file per channel with inline fixtures, no network, modelled on
`tests/test_v2ex_channel.py`; `test_channel_contracts.py` covers registration.

### Phase 4 — `research` on top of dispatch

`autoresearch/research.py` (new module, not inside upstream `runtime/`), wired by one
branch in `runtime/cli.py` plus a HELP line and a `channels` command entry.

```
run_research(query, runners: Dict[str, Runner], *, limit, timeout) -> dict
Runner = Callable[[str, int, float], dict]   # (query, limit, timeout) -> v2 envelope
build_runners(names) -> Dict[str, Runner]    # wraps dispatch.run_action
```

The injection seam serves unit tests and the eval harness.

Channel selection:
- Selectable: channels with a `search` action whose params are exactly `query` + optional
  `limit`. Other requested names → `channels_unknown`.
- Default (no `--channels`): `DEFAULT_CHANNELS = (web, github, youtube, hackernews,
  arxiv, stackoverflow, wikipedia, semanticscholar, pubmed)` filtered by offline
  `manage.channel_status` — drop `not_added`, `needs_setup`, `needs_login`, `cooldown`,
  `needs_user_action`, `broken`. Dropped ones → `channels_skipped` with their status. No
  browser-backed channel, so no queue/pacing waits and one Exa call (`web`) per run.
- Explicit `--channels`: run what was asked. Channels not added that declare
  `public_web` run with `only_backend="public-web"`, so research never starts the browser
  or copies cookies as a side effect. Help text states that browser channels may wait in
  the browser queue beyond `--timeout`.

Execution: one daemon thread per channel; each runner gets `timeout = outer budget`; join
on one deadline + 2 s grace; late channels reported as `TIMEOUT`.

Dedup: normalized URL = host without `www.` + path without trailing slash + query string
minus tracking params (`utm_*`, `ref`, `fbclid`, `gclid`), sorted. Across channels only, in
deterministic channel order. Regression tests: YouTube `watch?v=` and HN `item?id=` stay
distinct.

Output (one JSON object, v2 conventions):
```
{schema_version, ok, action: "research", query,
 results: {channel: [items]},
 meta: {elapsed_ms, channels_queried, channels_skipped, channels_unknown, channels_empty,
        result_counts, channels: {channel: {ok, backend, elapsed_ms, access?, error?}}},
 error}
```
Per-channel `error` keeps the v2 shape (`code`, `message`, `hint`, `retry_after_seconds`
when present). `ok` = at least one channel succeeded; otherwise top-level `error` =
`NOT_FOUND` "no channel selected" or the most useful per-channel error.

Small upstream fix (separate commit, also offered upstream): in `dispatch.run_action`, a
`ReachError` from `_remember` after a backend already succeeded must not discard the
items. Test with parallel `run_action` calls.

Eval harness: port `scripts/eval_research.py` to `run_research` with fixture runners that
wrap 1.x fixture rows into envelopes (`snippet→text`, `date→published_at`);
`tests/eval/fixtures/exa/` → `web/`; `record_fixtures.py` uses `build_runners`. Keep
`docs/research-program.md` and `docs/design/research-command.md`, updated.

Skill: a `research` section in both SKILL files and `references/capabilities.md`.

### Phase 5 — 1.x → 2.0 upgrade path

- `manage.migrate()`: `RETIRED_CHANNELS += douyin, weibo, wechat`; report says "from 1.x"
  instead of "1.5"; `_LEGACY_KEYS` gains `bilibili_sessdata`/`bilibili_csrf` → bilibili.
  Update `tests/test_manage.py` accordingly.
- Skill copy cleanup: when `_write_copy` updates an existing `autoresearch` skill folder,
  remove known 1.x reference files (`references/{career,dev,search,social,video,web}.md`).
- Test: a 1.x-shaped `~/.autoresearch/config.yaml` (exa_api_key, twitter cookies,
  bilibili_proxy, youtube_cookies_from...) loads, `doctor` works, `setup` migrates.
- CI `upgrade-from-1-5` job: rewrite to install fork `v1.0.2` and upgrade to the working
  tree; if that proves flaky across OSes, delete it and rely on the unit tests.
- CHANGELOG 2.0.0 lists removed 1.x commands with v2 replacements and config keys no longer
  used (`exa_api_key`, `bilibili_proxy`, `youtube_cookies_from`).

| 1.x | v2 |
|---|---|
| `doctor --fix`, session liveness | `doctor`, `check` (regression detection), `login` |
| `configure --from-browser`, cookie extraction | `login <channel>` (dedicated browser) |
| `configure` from stdin | `configure <key> --stdin` |
| `format` | unified JSON items |
| `watch`, `check-update` | `update --check`, `meta.update` |
| mcporter MCP | removed upstream |

### Phase 6 — Docs and meta

- CHANGELOG 2.0.0: "From upstream" (facebook, instagram, boss, linkedin jobs, dedicated
  browser login, CloakBrowser, dispatch with fallback/cooldowns, public-web-first, unified
  JSON, transcription, update notices, Windows support, security hardening), "Ours"
  (7 channels, research on v2), "Breaking" (Phase 5 tables).
- CLAUDE.md: positioning (one CLI, JSON output, installs and drives upstream tools),
  commands, structure (`runtime/`, `backends/`, `research.py`), channel contract
  (`Action`/`Param`/`make_item`/`ReachError`), version locations, sync procedure,
  merge-commit rule. Remove stale 1.x rules.
- `llms.txt`, `docs/install.md` (+ "Upgrading from autoresearch 1.x"), `docs/update.md`,
  `docs/troubleshooting.md`, `CONTRIBUTING.md`, `SECURITY.md`: rebrand covers URLs; hand
  edits only where content is wrong for us.
- Run user-facing prose (README, CHANGELOG, install/update docs) through humanizer.

### Phase 7 — Verification

- `pytest`, `ruff check`, `mypy autoresearch`.
- Wheel build + CI duplicate-entry check + clean-venv install (`autoresearch version`,
  `autoresearch channels`).
- Live smoke, no login: `hackernews search`, `arxiv search`, `wikipedia search`,
  `stackoverflow search`, `semanticscholar search`, `pubmed search`, `web search`,
  `read https://news.ycombinator.com/item?id=1`, a tiktok `read`,
  `research "rust async runtime"`, `doctor --text`.
- `git grep -n -i "agent.reach"` shows only intended attribution and excluded files.

### Phase 8 — Release (needs owner go-ahead; outward-facing)

- `release.yml` rebranded by the script; check the smoke step and zip name.
- Regenerate `.github/release-acceptance.json` with `scripts/record_release_acceptance.py`:
  real passes for every no-login action, written waivers for login-gated channels the
  owner cannot test.
- Push branch, open PR (merge commit), after merge tag `v2.0.0` so `update`, the update
  notice and the install URLs resolve.
