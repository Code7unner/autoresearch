# Sessions and the dedicated browser

Read this when the user wants to log in, log out or switch accounts, or when a result returns `NEED_LOGIN`.

## Dedicated browser

- All browser channels share one dedicated browser profile, separate from the user's everyday Chrome. The program never closes or modifies the user's everyday browser.
- CloakBrowser is the preferred engine. If its download or install fails, the installed Chrome on this machine is used and that fallback is remembered, so it does not re-download every time. Once the network is fixed, `autoresearch browser setup --retry-cloak` retries.
- `autoresearch add <channel>` prepares Node, OpenCLI, the browser engine and the extension automatically. Tools are installed at the versions tested for this release. On Windows with the Chrome fallback, the user may need to click "Add to Chrome" once.
- Headless by default, no window. Only `autoresearch login <channel>` shows a window. While that window is open, queries use it and do not close it; while the user is logging in, wait until they say they are logged in before querying. After the window closes, later queries go back to headless.
- It closes automatically after 10 idle minutes and reopens on the next call; real page activity and Reach calls reset the timer. Login state is saved periodically while the user logs in, so they do not need to close the window.
- Calls can run in parallel: up to 2 at once per platform and 4 in total across all platforms. The rest wait in line for up to 2 minutes and return `BUSY` only if no slot frees up. Two searches on the same platform start at least 10 seconds apart. Opening a login window, logging out and reinstalling the browser wait for running queries to finish first.
- `autoresearch browser status` shows the state, `browser setup` prepares the engine and extension, `browser stop` closes the browser the program manages.

## Reusing an existing login automatically

1. The first time a site is used, if the user's Chrome is connected to the OpenCLI extension, the program copies that site's login (that site's cookies only) once into the dedicated browser. It does not copy the whole browser directory, other sites or the password store, and it does not change the source browser.
2. After a successful copy, the saved session is reused from then on; it is not re-copied on a timer. Cookies being present does not mean the login is valid; the result of a real action decides.
3. When the user's Chrome is not connected to the extension, do not promise automatic reuse, and do not conclude from this that the user is not logged in; use the session Reach has already saved.
4. When several browsers on this machine are logged in to the site: `autoresearch browser profiles` lists the sources and `autoresearch browser use <ID>` picks one. The source is never switched at random.
5. `autoresearch login <channel> --import-existing` copies that site's login again on demand, without opening a window. If no login to copy is found, or the OpenCLI Bridge is not running, it returns `NEED_SETUP` and the saved session is left unchanged.
6. Once the user has logged in themselves in the dedicated window, or has run `logout` / `remove`, that site's login is no longer copied automatically, so a login the user ended does not come back.

## When the user must log in themselves

- Ask the user to log in only when a call actually returned `NEED_LOGIN` and the rest of the task really needs that path. A login button next to the body text does not count as a login requirement.
- `autoresearch login <channel>` opens the dedicated browser on the site's login page, and the user completes the login themselves. You never log in for them, never ask for a password and never print cookies.
- If the result's `next` lists follow-up steps, follow them. Some native-tool channels (such as xueqiu) need `autoresearch login <channel> --sync` after login.
- When the user is done, rerun the original action to verify.

## Platform differences

- BOSS Zhipin on-site search goes through OpenCLI and shares the dedicated browser. If a job detail asks for login because of an upstream false report, do not make the user log in again and again.
- Bilibili hands the existing login to the official Bilibili command-line tool only when reading subtitles; ordinary search does not prepare the browser.
- Xueqiu community actions need login. The session expires within a few hours; after it expires, repeat the login steps.

## Logout and removal

- `autoresearch logout <channel>`: clears that site's login and the channel's own state in the dedicated browser. Other sites are kept.
- `autoresearch remove <channel>`: removes the channel and also clears that site's login and storage. Other sites are kept. If cleanup fails, the channel record is kept and an error is returned; the user can retry.
- After either one, that site's login is no longer copied automatically.
