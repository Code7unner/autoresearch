# Capability scope

Read this when the user asks what can be fetched or whether results are complete, or when you need to judge how complete a result is. The table lists declared capabilities, not guaranteed results: it does not mean every network, account and piece of content has been tested live.

## Three tiers

- **Public, worth trying**: the agent's own web tools, native tools or public APIs may already cover the task; no browser install or login is required. Answer from the evidence actually obtained.
- **Reach adds**: the actions the current release declares; see `autoresearch channels`. When setup is needed, first reuse the session already saved in the dedicated browser; the user logs in themselves only when the chosen path actually requires login.
- **Verified on this machine**: lists only specific actions that recently passed a live acceptance check on this machine. An install, a saved session or a reachable network does not count as a passed acceptance check.

## Channels in this release

| Channel | Public path worth trying | What Reach adds, and its limits |
|---|---|---|
| GitHub | Public repos, READMEs, issues/PRs | Repo search; reading repos, issues and PRs with the comments returned; access to private repos is judged separately |
| YouTube | Search, titles, descriptions; native tools may get some comments and subtitle text | search/read/subtitle/transcribe; no unified comments action yet; a track list is not subtitle text; without subtitles, transcription depends on the corresponding tool |
| Bilibili | Search, descriptions; some public APIs return comments with parent/child IDs | search/read/hot/subtitle; no unified comments action yet; subtitles vary by video and access path |
| Reddit | Search, body text, some comments; some public JSON includes parent/child IDs | Browser search/read/subreddit; whether login is needed depends on the chosen path; the full comment tree and all replies are not guaranteed; no posting comments |
| X/Twitter | Public single posts that a search hits; some official public embeds return the full text | search/profile/tweets/thread; a readable single post does not mean the reply stream is readable; the full comment tree is not guaranteed |
| XiaoHongShu | Public lists or indexes may have the note ID, author and title; never guess empty fields | search/read/comments; text descriptions, top-level comments and replies already loaded; all comments are not guaranteed; never claim to understand images/video |
| Instagram | Some indexes and shallow profile info; the HTML app shell does not count as a post | search finds users, profile reads a profile page, posts gets a given user's post descriptions; no unified comments action; never claim to understand images/video |
| Facebook | Some indexes or HTML summaries; summaries may be truncated | search/profile; no unified detail or comments action; never treat a search snippet as the full text |
| LinkedIn | Search public jobs, read public job descriptions | jobs/read try the public web first; only an explicitly chosen opencli backend goes straight to the site; not every job is guaranteed to be readable |
| BOSS Zhipin | Search indexes may have job summaries | search/read job lists and job descriptions; never guess digits from an encoded salary; detail fallbacks depend on what the channel declares |
| V2EX | Topics, body text and public replies | hot/node/read/user; the scope is whatever this response returns; hidden or missing replies are not guaranteed |
| Xueqiu | Some public quotes and index info | quote/search/hot_posts/hot_stocks; the quote path and the community path are verified separately |
| Web | The agent's own search/read | Reach web search/read is the anonymous fallback; snippets, page shells and verification pages are not full body text |
| Xiaoyuzhou | Episode page title and description | transcribe turns a whole episode into text; needs a Groq key from the user (`autoresearch configure groq-key`) |
| Hacker News | Stories and comments are public | search stories; read returns the story and a trimmed comment tree (depth 3, 30 top-level, 5 replies each) |
| arXiv | Abstract pages are public | search returns titles, authors and full abstracts; no PDF full text |
| Semantic Scholar | Paper pages are public | search with citation counts and abstracts when available; the keyless quota is shared and often busy (UPSTREAM_BROKEN) |
| PubMed | Abstract pages are public | search returns citations (journal, authors, date), not abstracts; read the link for the abstract |
| Stack Overflow | Questions and answers are public | search questions (score, answer count, tags); about 300 requests per day per IP |
| Wikipedia | Articles are public | search returns titles and snippets; read the article with `autoresearch read <url>` |
| TikTok | Video pages are public | read returns metadata plus subtitle text; videos lists a profile's recent posts; no keyword search |

When describing what login adds, say it "enables, or lets you try, the browser actions above"; never say "login supports all comments". If the user skips login, deliver the public evidence already gathered.
