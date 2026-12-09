# Install or update autoresearch

For the AI doing the work. This one guide covers a fresh install, an update, and an upgrade from autoresearch 1.x. Run every command yourself. Each `autoresearch` command (2.0 and later) prints one JSON object; read `ok`, `result` and `error.hint`.

> ⚠️ The PyPI package named `autoresearch` is NOT this project. Never install it from PyPI; only use the GitHub URL below.

## 0. Before you start

- You must be able to run terminal commands. If you can't, tell the user: "Please turn on command execution for me in my settings, then ask again."
- Is it already installed? Run `autoresearch version`:
  - it prints JSON (2.0 and later) → go to [Update](#update).
  - it prints a plain line like `autoresearch v1.0.2` → go to [Upgrade from 1.x](#upgrade-from-1x).
  - `autoresearch` is not found → continue below.
- `uv` missing (`uv --version` fails)? Tell the user: "I'm installing uv, a small tool that installs command-line programs. It needs no admin password." Then run:
  - macOS / Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`
  - Windows: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
  - Still `uv: command not found`? Open a new shell and try again.

## 1. Install and set up

```bash
uv tool install https://github.com/Code7unner/autoresearch/releases/latest/download/autoresearch.zip
autoresearch setup
```

`autoresearch` not found after install? Run `uv tool update-shell` and open a new shell.

`setup` turns on the default channels and installs the agent skill.

## 2. Report to the user

Show `result.installation_report.markdown` to the user as is. The program generates it; do not rewrite, reorder or add to it.

## Update

```bash
autoresearch update
```

It upgrades the program, every added channel's tools and the skill. Tell the user each line of `result.user_actions`, and show `result.installation_report.markdown` as is when it is present. If it fails, `error.hint` holds the exact command to run.

## Upgrade from 1.x

2.0 is installed with uv; 1.x was installed with pipx, or with pip into `~/.autoresearch-venv`. Tell the user: "This is a big upgrade. Your keys and settings are kept; I'm moving autoresearch to the new installer." Then:

1. Install uv if it is missing (see step 0).
2. Install 2.0:
   ```bash
   uv tool install --force https://github.com/Code7unner/autoresearch/releases/latest/download/autoresearch.zip
   ```
3. Open a new shell and check `autoresearch version` prints JSON. If it still prints the old line, run `uv tool update-shell`, open a new shell and check again.
4. Run `autoresearch setup`. It keeps `~/.autoresearch/config.yaml`, removes the old autoresearch program from pipx or `~/.autoresearch-venv` (only autoresearch itself, never the user's other tools) and refreshes the skill for every AI. If 1.x was installed some other way and `autoresearch version` still prints the old line, uninstall it the way it was installed (e.g. `pip uninstall autoresearch`).
5. Show `result.installation_report.markdown` to the user as is. It explains what changed: Douyin, Weibo, WeChat and RSS are gone, Exa search is now `autoresearch web search`, and logins move from Cookie-Editor exports to `autoresearch login <channel>`.

## Later

- The user just says what they want, e.g. "add Xiaohongshu" → `autoresearch add <channel>`; "remove V2EX" → `autoresearch remove <channel>`.
- Keys are entered by the user, e.g. a Groq key for Xiaoyuzhou transcription: `autoresearch configure groq-key`.
- Everything else (usage, login, browser) is covered by the installed skill.

Problems and rolling back: [troubleshooting.md](troubleshooting.md).
