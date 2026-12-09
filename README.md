<h1 align="center">👁️ autoresearch</h1>

<p align="center">
  <strong>Internet access and multi-source research for AI agents</strong>
</p>

<p align="center">
  One CLI, JSON output: search and read the web, GitHub, YouTube, Hacker News, arXiv, Reddit, X, XiaoHongShu and more.
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg?style=for-the-badge" alt="MIT License"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.10+-green.svg?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.10+"></a>
  <a href="https://github.com/Code7unner/autoresearch/stargazers"><img src="https://img.shields.io/github/stars/Code7unner/autoresearch?style=for-the-badge" alt="GitHub Stars"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick Start</a> · <a href="#supported-platforms">Platforms</a> · <a href="#research-many-sources-in-one-call">Research</a> · <a href="#design">Design</a>
</p>

---

## Why autoresearch?

Claude Code, Codex, Cursor, OpenClaw and other CLI agents already have web search and page
fetching. What they can't do well on their own:

- **Sites behind a login**: searching XiaoHongShu notes, reading an X account's posts, job details.
- **What's inside video and audio**: YouTube and Bilibili subtitles, speech-to-text for YouTube and Xiaoyuzhou podcasts.
- **Structured sources**: GitHub repos and issues, Hacker News threads, arXiv / Semantic Scholar / PubMed papers, Stack Overflow answers, Wikipedia, stock quotes.
- **Asking many sources at once** and getting back one deduplicated set of results.

autoresearch installs and tests the tools behind these platforms, keeps them up to date, and
gives your agent one command per job. Every command prints a single JSON object:

```bash
autoresearch channels                            # what exists and what each channel can do
autoresearch hackernews search "rust async"      # autoresearch <channel> <action> [args]
autoresearch read https://news.ycombinator.com/item?id=1
autoresearch research "postgres vector database" # many channels, one call
```

### Before you start

- **Which agents?** Any agent that can run shell commands.
- **Does it touch my browser or accounts?** Channels that need a login use autoresearch's own
  headless browser. The first time a site is used, that site's login is copied from your
  Chrome; your browser is not changed and passwords are never read. See
  [session setup](autoresearch/skill/references/sessions.md) and [Security](#security).
- **Does it cost anything?** No. The upstream tools are open source and the default channels need no keys.

---

## Supported platforms

| Channel | Level | What it does | Needs |
|---|---|---|---|
| web | default | web search (Exa), read any page (Jina Reader, Exa fallback) | nothing |
| github | default | search repos, read a repo/README, issues and PRs with comments | nothing (`gh` login raises limits) |
| youtube | default | search, video info, subtitles, speech-to-text | nothing; speech-to-text needs a Groq or OpenAI key |
| hackernews | default | search stories, read a story with its comment tree | nothing |
| arxiv | default | search papers | nothing |
| semanticscholar | default | search papers with citation counts | nothing |
| pubmed | default | search biomedical literature | nothing |
| stackoverflow | default | search questions | nothing |
| wikipedia | default | search articles | nothing |
| tiktok | default | read a video: metadata and subtitles | nothing |
| v2ex | default | hot topics, nodes, topics with replies, users | nothing |
| bilibili | default | search, video info, trending, subtitles | nothing; subtitles need a login (QR scan) |
| reddit | optional | search posts, read posts with comments, browse a subreddit | login |
| linkedin | optional | search jobs, read job details | public jobs need nothing; in-site search needs a login |
| xiaohongshu | optional | search notes, read notes, comments | login |
| xueqiu | optional | real-time quotes, stock search, hot posts and stocks | quotes need nothing; the rest needs a login |
| boss | optional | job and JD search (BOSS Zhipin) | login |
| xiaoyuzhou | optional | podcast transcription | Groq key |
| twitter | experimental | search tweets, profiles, user tweets, threads | login |
| facebook | experimental | search, profiles | login |
| instagram | experimental | user search, profiles, user posts | login |

- **default**: works right after install. You can remove one; updates won't add it back.
- **optional**: tell your agent "add reddit"; whatever it needs is installed for you.
- **experimental**: works, but the platform fights automation harder and it can break at any time.

---

## Research: many sources in one call

```bash
autoresearch research "model context protocol"
autoresearch research "llm evaluation framework" --channels hackernews,github,arxiv,reddit --limit 8
```

`research` runs the `search` action of several channels in parallel under one deadline,
drops duplicate links across channels, and returns results grouped by channel. It does no
summarizing and needs no LLM: your agent reads the results and writes the answer.

- Without `--channels` it asks the public channels that need no login: web, github,
  youtube, hackernews, arxiv, stackoverflow, wikipedia, semanticscholar, pubmed. Channels
  you removed, or that are broken or rate-limited, are skipped and listed in
  `meta.channels_skipped`.
- `--channels` picks any channel with a plain search, including login channels you have
  added (reddit, twitter, xiaohongshu, ...).
- One failing channel never sinks the run. Its error, with the usual `code` and `hint`, is
  in `meta.channels.<name>.error`, and the other channels' results still come back.

Design notes: [docs/design/research-command.md](docs/design/research-command.md). The
offline benchmark used to improve research: [docs/research-program.md](docs/research-program.md)
(`python scripts/eval_research.py`).

---

## Quick start

Send this to your agent:

```
Install autoresearch: https://raw.githubusercontent.com/Code7unner/autoresearch/main/docs/install.md
```

The same line installs, updates, and upgrades from autoresearch 1.x. Along the way you may be
asked to:

- **Let it run commands**: if the agent says it can't, turn on command execution in its settings.
- **Allow installing uv**: a small tool that installs command-line programs. It doesn't need an admin password.
- **Pick optional channels**: the agent tells you what works now and what you can add later.

The agent never logs in for you and never asks for your password.

> ⚠️ Install from the GitHub URL in install.md, not from PyPI: the PyPI package named
> `autoresearch` is a different project.

---

## After install

Everything autoresearch installs (channel tools, logins, settings) lives in `~/.autoresearch/`.
Tell your agent in plain words:

| You say | What happens |
|---|---|
| "How is autoresearch doing?" | which channels work now, and which worked before but broke since (`autoresearch doctor`) |
| "Add Reddit" / "Remove Reddit" | installs what it needs / turns it off and clears its login and private tools |
| "My XiaoHongShu login expired" / "Log out of X" | opens a login window where you sign in yourself / clears that site's login |
| "Update autoresearch" | updates the program, every channel's tools and the skill (`autoresearch update`) |
| "Uninstall autoresearch" | lists what would be removed, removes it after you confirm |
| "Let my other AI use it too" | links the skill for that AI (`autoresearch skill link <dir>`) |

Common problems: [docs/troubleshooting.md](docs/troubleshooting.md).

---

## Design

Each action of each channel has an ordered list of backends. The dispatcher tries them in
order, falls back on transient errors, pauses a backend that keeps failing, and respects a
platform's rate limit across every entry point. Search and read can try a public web route
first and use the site tool only when needed.

```mermaid
flowchart LR
    A[Agent] -->|autoresearch channel action| B[autoresearch]
    B --> C{try in order}
    C -->|preferred| D[upstream tool 1]
    C -->|fallback| E[upstream tool 2]
    D --> F[one JSON envelope]
    E --> F
    F --> A
```

Platforms change and tools break. Swapping a tool means editing that list; the command your
agent runs stays the same. Errors come back as stable codes (`NEED_LOGIN`, `RATE_LIMITED`,
`UPSTREAM_BROKEN`, ...) with a hint that tells the agent what to do next.

---

## Security

- It only searches and reads. It never posts, comments, likes or sends messages.
- It never asks for a password. Some sites reuse a login already on your computer (that site
  only, and your browser is left as it was). A login window opens only when you really need
  to sign in, and you sign in yourself.
- The dedicated browser accepts connections from this computer only.
- Platforms may restrict accounts used for automation, so a secondary account is safer.
- Don't paste keys into a chat. Run `autoresearch configure groq-key` in your own terminal.

Uninstall: tell your agent "Uninstall autoresearch". Only what autoresearch installed is
removed.

---

## Credits

autoresearch is a fork of [Agent Reach](https://github.com/Panniantong/Agent-Reach) by
Panniantong. The v2 runtime, most channels and the browser login flow come from there, and
upstream changes are merged regularly (`scripts/sync-upstream.sh`). Added here: the
`research` command and its benchmark; the Hacker News, arXiv, Semantic Scholar, PubMed,
Stack Overflow, Wikipedia and TikTok channels; English-first docs.

Upstream tools: [OpenCLI](https://github.com/jackwener/opencli) ·
[bili-cli](https://github.com/public-clis/bilibili-cli) ·
[boss-agent-cli](https://github.com/can4hou6joeng4/boss-agent-cli) ·
[yt-dlp](https://github.com/yt-dlp/yt-dlp) · [Jina Reader](https://github.com/jina-ai/reader) ·
[Exa](https://exa.ai) · [Algolia HN API](https://hn.algolia.com/api)

Bugs and feature requests: [GitHub Issues](https://github.com/Code7unner/autoresearch/issues).

## License

[MIT](LICENSE)
