# Design: `autoresearch research "<question>"`

Status: **implemented** in 1.0.1 (2026-06); **rebuilt on the v2 dispatcher** in 2.0.0 (2026-12).

## 2.0.0 revision (current)

The v1 design below is kept for history. What changed when autoresearch moved onto the
Agent Reach v2 runtime:

- **Adapters are channel actions.** Every channel with a `search` action taking `query` (+
  optional `limit`) can join. Each call goes through `runtime.dispatch.run_action`, so
  backend fallback, backend pauses, platform cooldowns and error classification are shared
  with the rest of the CLI. `research` adds no retry layer of its own.
- **Default set is fixed and offline-filtered:** web, github, youtube, hackernews, arxiv,
  stackoverflow, wikipedia, semanticscholar, pubmed, minus any whose offline
  `manage.channel_status` is not_added / needs_setup / needs_login / cooldown /
  needs_user_action / broken. No network probe on the hot path, no browser-backed channel
  (so no shared-browser queue or pacing) and one Exa call per run.
- **Explicit `--channels`** runs whatever was asked. A channel the user has not added but
  that has a public-web route runs on that route only, so research never starts the browser
  or copies cookies as a side effect.
- **Dedup keeps identifying query strings** (`youtube.com/watch?v=`, `item?id=`) and drops
  tracking parameters; v1 dropped the whole query and collapsed distinct videos.
- **Output follows v2 conventions:**
  `{schema_version, ok, action: "research", query, results: {channel: [items]}, meta, error}`.
  Items are v2 items (`title, url, author, published_at, text, raw`). `meta.channels.<name>`
  keeps each channel's backend, elapsed time, public-web access label and v2 error
  (`code`, `message`, `hint`, `retry_after_seconds`). `ok` is true when at least one channel
  succeeded; otherwise the top-level `error` is the first channel error.
- **Free academic APIs map HTTP 429 to UPSTREAM_BROKEN** (two-minute backend pause) rather
  than RATE_LIMITED (one-hour channel cooldown), so a burst does not silence a channel for
  an hour.
- **Testing seam:** `run_research(query, runners, ...)` takes `(query, limit, timeout) ->
  envelope` callables; `build_runners` wraps the dispatcher. Unit tests and the eval
  harness inject fixture runners.

## v1 design (2026-06, historical)

## Understanding summary
- **What:** a new CLI command `autoresearch research "<question>"` that fans a query
  out across the active platform channels, dedupes, and returns a **structured,
  grouped JSON** payload of cited results. The calling **agent** synthesizes the
  final prose answer — `autoresearch` does not.
- **Why:** the product's differentiator is breadth (17 platforms). No competitor
  (Firecrawl = web scrape, Exa = web search) does cross-platform research. This is
  the highest-leverage feature and aligns with the product name.
- **Who:** AI agents (Claude, etc.) calling autoresearch via skill/CLI; and humans at
  the CLI.
- **Key constraint:** autoresearch stays **LLM-free** — no API keys, no cost, no
  synthesis inside the tool.
- **Non-goals (v1):** no synthesis, no cross-source ranking/scoring, no caching, no LLM.

## Decision log
1. **Synthesis = caller/agent (glue-only).** `research` gathers + dedupes and emits
   structured cited data; the agent writes the prose. _Alternatives:_ built-in LLM
   (rejected: adds key/cost/dependency), skill-only (rejected: no reusable command).
   _Why:_ preserves the LLM-free glue-layer philosophy.
2. **Default scope = all active channels** (per `doctor`), with `--channels` to narrow.
   _Alternatives:_ curated text-first set; explicit-only. _Why:_ user wants maximum
   breadth; noise is acceptable, the agent filters.
3. **Output = grouped JSON**: `{channel: [{source, title, url, snippet, date}]}`.
   _Alternatives:_ Markdown digest; both via `--format`. _Why:_ machine-parseable,
   token-efficient, consistent with existing `format hn/xhs`.

## Assumptions (confirmed)
1. **Only searchable channels participate.** "All active" = active **and** capable of a
   query-based search. Read-only / parse-only channels (web, douyin, xiaoyuzhou,
   wechat-read) are excluded from the fan-out even when active.
2. **Depth:** top **5** results per channel by default; `-n/--limit` overrides.
3. **Parallel + timeout:** channels are queried concurrently, each with a per-channel
   timeout (~20s); a slow/failed channel is skipped with an error note and **never
   blocks** the others (partial results).
4. **Dedup** by normalized URL across channels.
5. v1 non-goals as above.

## Final design (v1)
- New subcommand `research` in `autoresearch/cli.py`, dispatched like `doctor`/`format`.
- A **per-channel search-adapter layer** (new module, e.g. `autoresearch/research.py`)
  that maps each searchable channel to its existing upstream invocation (the same ones
  documented in SKILL.md): `twitter search`, `gh search`, Exa via `mcporter`, HN Algolia
  via `curl`, Reddit, V2EX, Xueqiu, YouTube/Bilibili search, etc. Each adapter returns a
  normalized list of `{source, title, url, snippet, date}`.
- An **orchestrator** that: resolves active∩searchable channels (reuse
  `doctor.check_all`), runs adapters concurrently with timeouts, collects partial
  results, dedupes by URL, and prints grouped JSON (plus a `_meta` block listing
  channels queried / skipped / errored).
- **Output schema** (stable contract for the agent):
  ```json
  {
    "query": "...",
    "results": { "hackernews": [ {"source":"hackernews","title":"...","url":"...","snippet":"...","date":"..."} ] },
    "_meta": { "channels_queried": [...], "channels_skipped": [...], "channels_unknown": [...], "errors": {"reddit":"timeout"} }
  }
  ```
- **Testing:** TDD. Unit tests for each adapter's normalization (against recorded
  fixtures), dedup, partial-failure handling, and JSON schema. A deterministic eval
  harness (see `docs/research-program.md`) measures coverage over a fixed benchmark.
- **SKILL.md:** add a `research` section + triggers ("research", "look across",
  "what are people saying about").

## Risks
- Live results are non-deterministic → the optimization/eval loop must use **recorded
  fixtures** for a stable metric; a separate optional live smoke test checks real
  connectivity.
- Search invocations currently live only as shell snippets in SKILL.md → encoding them
  in Python is the real implementation work; keep adapters thin and uniform.
