"""Read-only session discovery and explicit connection choices. Never logs a user in."""
import json
import urllib.request
from datetime import datetime
from urllib.parse import urlsplit

from autoresearch.utils.url import host_matches

from .result import BAD_INPUT, ReachError

# These describe public routes an agent can try, not authenticated Reach readiness.
# A successful sample depends on the tool, network exit, content and platform response.
_PUBLIC_ACCESS = {
    'web': "Use the agent's own web search and reading first; call Reach only for what is left.",
    'github': 'Public repos, READMEs, issues/PRs and public comments can come from the web or the public API first.',
    'youtube': 'Public search and descriptions can be read first; some native-tool samples returned comments, subtitles and timestamps.',
    'bilibili': 'Public search, descriptions and stats can be read first; some public APIs return comments with reply threading.',
    'xiaoyuzhou': 'Podcast transcription needs a Groq key; install does not require a login.',
    'v2ex': 'Public topic bodies and some replies can be read first; check completeness and pagination separately.',
    'reddit': 'Public search, post bodies and some comments can be read first; some public JSON samples include comments with parent_id.',
    'twitter': 'Public search snippets and some full single posts can be tried first; public embeds do not include replies.',
    'xiaohongshu': 'Public explore pages may give note IDs and authors; that does not mean bodies or comments are readable.',
    'instagram': 'Public search or profile info can be tried first; the HTML may be only an app shell, and captions and comments are not consistently verified.',
    'facebook': 'Public search snippets can be tried first; post bodies and comments depend on the page and the access path.',
    'linkedin': 'Public jobs can be searched and read first; a no-login job sample worked on 2026-10-21, but not every job is guaranteed readable.',
    'boss': 'Public job indexes and pages can be tried first; anonymous access was not checked in detail this round.',
    'xueqiu': 'Public stock quotes and name search can be tried first; community content depends on the chosen path.',
}

_CAPABILITY_LIMITS = {
    'youtube': ['read returns metadata and the description; there is no separate comments action.',
                'Subtitles depend on available tracks; transcription also needs a configured service and quota, and a login does not guarantee subtitles.'],
    'bilibili': ['read returns metadata and the description; there is no separate comments action.',
                 'subtitle reads existing subtitles of the first part (P1) only; it may require a login and does not cover the other parts of a multi-part video.'],
    'reddit': ['read only covers the posts and comments it returns; it does not guarantee a full comment tree and cannot post comments.'],
    'twitter': ['thread only covers the replies actually returned; it does not guarantee the full reply stream and cannot post.'],
    'xiaohongshu': ['Reports only the body, loaded comments and replies actually read; no complete export is promised.'],
    'instagram': ['search finds users; there is no read for arbitrary posts and no separate comments action.'],
    'facebook': ['Only search/profile are declared; reading single posts or exporting comments is not promised.'],
    'linkedin': ['Only job search and JD reading are declared; contacts and feed scraping are not promised.'],
    'boss': ['Only job search and JD reading are declared; a login does not guarantee the platform always allows access.'],
    'v2ex': ['Check pagination and the number of replies returned before treating replies as complete.'],
}


# Public web options and authenticated Reach actions; detailed limits stay in capability_summary.
_QUICK_ACCESS = {
    'xiaoyuzhou': ('🔑 transcription needs a key', '—'),
    'github': ('✅ find projects, read docs, discussions and comments', '—'),
    'youtube': ('✅ find videos, read descriptions and subtitles', '—'),
    'bilibili': ('✅ find videos, read descriptions', '❌ read subtitles'),
    'v2ex': ('✅ read posts and replies', '—'),
    'web': ('✅ search and read web pages', '—'),
    'reddit': ('✅ search posts, read posts and comments', '—'),
    'twitter': ('✅ search snippets, try reading posts', '❌ search posts, read timelines and replies'),
    'xiaohongshu': ('✅ search snippets, find links', '❌ on-site search, read notes and comments'),
    'instagram': ('✅ search bios', '❌ find users, view profiles and posts'),
    'facebook': ('✅ search snippets', '❌ on-site search, view pages'),
    'linkedin': ('✅ find jobs, read public details', '❌ on-site search'),
    'boss': ('✅ search titles, find links', '❌ on-site search, read details'),
    'xueqiu': ('✅ find stocks, check quotes', '❌ hot posts, hot stocks'),
}

_DISPLAY_NAMES = {
    'xiaoyuzhou': 'Xiaoyuzhou',
    'github': 'GitHub', 'youtube': 'YouTube', 'bilibili': 'Bilibili', 'v2ex': 'V2EX',
    'web': 'Web', 'reddit': 'Reddit', 'twitter': 'X / Twitter', 'facebook': 'Facebook',
    'instagram': 'Instagram', 'xiaohongshu': 'XiaoHongShu', 'linkedin': 'LinkedIn',
    'boss': 'BOSS Zhipin', 'xueqiu': 'Xueqiu',
}

_STATUS_LABELS = {
    'not_added': 'not added, add when needed', 'needs_setup': 'needs setup', 'unverified': 'added, not tested yet',
    'ready': 'verified', 'search_ready': 'only search verified',
    'needs_login': 'tested action needs a login', 'cooldown': 'cooling down',
    'needs_user_action': 'waiting for manual verification', 'broken': 'current path broken',
}


def _local_greeting():
    """Use the installing computer's clock and timezone, without a network lookup."""
    hour = datetime.now().hour
    if 5 <= hour < 12:
        return 'Good morning. What do you want to look up? ☀️'
    if 12 <= hour < 18:
        return 'Good afternoon. What do you want to look up?'
    if 18 <= hour < 22:
        return 'Good evening. What do you want to look up?'
    return "It's late. What do you want to look up? 🌙"

def _upgrade_lines(result):
    """Only for users coming from 1.x: what was kept, what changed, what is left to do."""
    migration = result.get('migration')
    if not migration:
        return []
    lines = ['**Upgraded from autoresearch 1.x:**', '',
             '- Your keys and settings were kept.',
             '- RSS, Douyin, Weibo and WeChat are gone; Exa search is now `autoresearch web search`.',
             '- Sites that need a login (X, XiaoHongShu, ...) now use the autoresearch browser; the first use tries to reuse your Chrome login.',
             '- Command-line tools you installed yourself (twitter-cli, bili, ...) were left in place.']
    suggested = [_DISPLAY_NAMES.get(n, n) for n in migration.get('suggested_channels') or []]
    if suggested:
        lines.append('- You used ' + ', '.join(suggested) + ' before; say "add <channel>" to keep using them.')
    old = result.get('old_copies') or {}
    if old.get('removed'):
        lines.append('- The old 1.x program was removed so it cannot shadow the new one.')
    for item in old.get('failed') or []:
        from .legacy import manual_command
        lines.append(f"- The old 1.x program could not be removed; run `{manual_command(item)}`")
    return lines + ['']



def installation_report(result):
    """Render one short receipt; keep detailed evidence in the structured summary."""
    def cell(value):
        return str(value).replace('|', r'\|').replace('\n', ' ')

    entries = result['capability_summary']['channels']
    installs = {row['channel']: row for row in result['default_channels']}
    installed = sum(bool(row['ok']) for row in installs.values())
    completed = all(row['ok'] for row in installs.values())
    lines = [
        _local_greeting(), '',
        f"**autoresearch {result['version']} {'is installed' if completed else 'needs one more step'}.** "
        f'Default channels ready: {installed}/{len(installs)}.', '',
        *_upgrade_lines(result),
        '✅ no login needed; ❌ try after logging in; 🔑 needs a key; — no extra login needed.', '',
        '| Platform | What works without login | Try after logging in |', '|---|---|---|',
    ]
    for entry in sorted(entries, key=lambda item: item['level'] != 'default'):
        name = entry['channel']
        label = _DISPLAY_NAMES.get(name, name)
        item = installs.get(name)
        if entry['level'] == 'default':
            if item and not item['ok']:
                label += ' (install failed: ' + item.get('error', {}).get('code', 'UNKNOWN') + ')'
            elif not item:
                label += ' (removed by user, left removed)'
        elif entry['reach_status'] in {'needs_setup', 'needs_login', 'cooldown', 'needs_user_action', 'broken'}:
            label += ' (' + _STATUS_LABELS[entry['reach_status']] + ')'
        public, login = _QUICK_ACCESS.get(name, (entry['public_access'], '—'))
        lines.append('| ' + ' | '.join(cell(value) for value in (label, public, login)) + ' |')
    verified = [entry for entry in entries if entry['verified_actions']]
    if verified:
        names = '; '.join(_DISPLAY_NAMES.get(entry['channel'], entry['channel']) + ': ' +
                         '/'.join(entry['verified_actions']) for entry in verified)
        lines += ['', 'Live-tested: ' + names + '. The rest are not live-tested yet.']
    else:
        lines += ['', 'Nothing is live-tested yet.']
    lines += ['Snippets, titles and links come from search engines first; comments cover only what was read, '
              'and subtitles must already exist on the video.', '',
              '**Just say what you want to look up.** Existing logins are reused first; '
              'a login window opens only when you really need to sign in.']
    return '\n'.join(lines) + '\n'



def capability_summary(channels, statuses):
    """Describe public options, declared actions and local evidence without any I/O.

    Management supplies status records so this summary cannot initiate discovery,
    installation, login or a live request. Actions always come from the registry.
    """
    by_name = {entry['channel']: entry for entry in statuses}
    entries = []
    for ch in channels:
        current = by_name.get(ch.name, {})
        names = [action.name for action in ch.actions]
        can_login = bool(ch.login_url or ch.login_argv)
        auth_actions = {'bilibili': ['subtitle'], 'xueqiu': ['hot_posts', 'hot_stocks']}.get(
            ch.name, names if can_login else [])
        entries.append({
            'channel': ch.name,
            'level': ch.level,
            'reach_status': current.get('status', 'unverified'),
            'verified_actions': current.get('verified_actions', []),
            'actions': [{'action': action.name, 'detail': action.help} for action in ch.actions],
            'public_access': _PUBLIC_ACCESS.get(ch.name, "Try the agent's own public search and reading first."),
            'authentication': {
                'when': 'only_if_required',
                'may_enable_actions': [name for name in auth_actions if name in names],
                'note': ('When the chosen path for the remaining task really requires auth, reuse an authorized '
                         'session first, then ask the user to log in; still verify the action after login.'),
            },
            'limits': _CAPABILITY_LIMITS.get(ch.name, []),
        })
    message = ["Use the agent's own public search and reading first; Reach fills gaps as needed, "
               'and install does not require logging in to each platform.']
    for entry in entries:
        actions = '/'.join(action['action'] for action in entry['actions'])
        status_label = _STATUS_LABELS.get(entry['reach_status'], entry['reach_status'])
        limits = ' '.join(entry['limits'])
        message.append(f"{entry['channel']}: {entry['public_access']} Reach {actions} ({status_label}). {limits}".rstrip())
    return {
        'policy': 'public_first; login_only_for_remaining_task_when_required',
        'evidence_note': ('Public-path notes come from samples and access conditions and do not replace a local '
                          'Reach check; a network error, 403, timeout or captcha alone does not prove a login is needed.'),
        'channels': entries,
        'message': '\n'.join(message),
    }


def cdp_url():
    from .browser import CDP_URL
    return validate_cdp(CDP_URL)


def validate_cdp(value):
    try:
        u = urlsplit(value)
        valid = (u.scheme == 'http' and u.hostname in {'localhost', '127.0.0.1', '::1'}
                 and u.port and not u.username and not u.password and not u.query
                 and not u.fragment and u.path in ('', '/'))
    except (TypeError, ValueError):
        valid = False
    if not valid:
        raise ReachError(BAD_INPUT, 'CDP must be a loopback HTTP address with an explicit port')
    return value.rstrip('/')


def cdp_status():
    url = cdp_url()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url + '/json/list', timeout=2) as resp:
            tabs = json.loads(resp.read(1024 * 1024))
        found = isinstance(tabs, list) and any(
            isinstance(t, dict) and t.get('type') == 'page'
            and host_matches(t.get('url', ''), 'zhipin.com') for t in tabs)
        return {'endpoint': url, 'connected': isinstance(tabs, list), 'boss_tab_present': bool(found)}
    except (OSError, ValueError):
        return {'endpoint': url, 'connected': False, 'boss_tab_present': False}


def require_boss_cdp():
    from . import browser, session_reuse
    session_reuse.prepare("boss")
    if not cdp_status()['boss_tab_present']:
        browser.open_url('https://www.zhipin.com/web/geek/jobs')
    browser.touch()
    return browser.CDP_URL


# autoresearch channels (not in upstream); kept at the end of the file so
# upstream syncs rarely conflict here.
_PUBLIC_ACCESS.update({
    'hackernews': 'Public Algolia HN API: search stories, read a story with its comment tree. No login.',
    'arxiv': 'Public arXiv API: paper search with abstracts. No login.',
    'semanticscholar': 'Public Semantic Scholar API: paper search with citation counts; the keyless quota is shared and often busy.',
    'pubmed': 'Public NCBI E-utilities: biomedical literature search (titles, journals, authors). No login.',
    'stackoverflow': 'Public Stack Exchange API: question search; about 300 requests per day per IP.',
    'wikipedia': 'Public MediaWiki API: article search with snippets. No login.',
    'tiktok': 'Public video pages via yt-dlp: metadata and subtitles; no search, no login.',
})
_CAPABILITY_LIMITS.update({
    'hackernews': ['read trims the comment tree (depth 3, 30 top-level comments, 5 replies each).'],
    'pubmed': ['search returns citations, not abstracts.'],
    'tiktok': ['No keyword search; read needs a video link. Private or region-blocked videos are not readable.'],
})
_QUICK_ACCESS.update({
    'hackernews': ('✅ search stories, read threads', '—'),
    'arxiv': ('✅ search papers', '—'),
    'semanticscholar': ('✅ search papers', '—'),
    'pubmed': ('✅ search papers', '—'),
    'stackoverflow': ('✅ search questions', '—'),
    'wikipedia': ('✅ search articles', '—'),
    'tiktok': ('✅ read videos and subtitles', '—'),
})
_DISPLAY_NAMES.update({
    'hackernews': 'Hacker News', 'arxiv': 'arXiv', 'semanticscholar': 'Semantic Scholar',
    'pubmed': 'PubMed', 'stackoverflow': 'Stack Overflow', 'wikipedia': 'Wikipedia', 'tiktok': 'TikTok',
})
