# Maintenance

Read this when an update fails, the browser will not start, a channel reports an error, or the user wants to uninstall.

- Update: `autoresearch update` upgrades autoresearch, the tools of added channels and the skill; `autoresearch update --check` only checks whether a new version exists. Run either only after the user agrees.
- Status: `autoresearch doctor --text` reads local state and does not go online; `autoresearch check <channel> --text` runs one live test online (`--search` tests only search/jobs). A successful install does not mean the live test passes.
- Browser: `autoresearch browser status` shows the state, `browser setup` prepares the engine and extension, `browser stop` closes it. After a CloakBrowser download failure, fix the network and then run `browser setup --retry-cloak`.
- Tell the failing stage apart: dependency download, browser connection, login, page load and platform rate limiting are separate stages. Never report a network timeout as an expired login.
- Upstream tool errors: note the error and the version, then run `autoresearch update` once after the user agrees. Never modify the installed files of upstream tools, and never retry in a loop.
- On `PLATFORM_BLOCKED`, `RATE_LIMITED`, `NEED_LOGIN` or `BUSY`, stop this attempt and continue only after the user has dealt with it. Do not open windows again and again.
- Keys and proxy: `autoresearch configure groq-key | openai-key | proxy | github-token`. The user provides the values themselves.
- Port conflict (`Port <n> belongs to an unmanaged browser`): another program holds the dedicated browser's port (9222 by default). Do not close that program of the user's; after the user agrees, run `autoresearch configure browser-port <free port>`.
- Uninstall: first show the user what will be removed with `autoresearch uninstall --dry-run`, then run `autoresearch uninstall` after they confirm. It deletes only what Reach installed itself; the user's other files and browsers are kept.
