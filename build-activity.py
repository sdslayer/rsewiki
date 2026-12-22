"""Build the Recent Activity page from the checked-out Git history."""
from datetime import datetime, timezone
from functools import lru_cache
from http.client import HTTPException
from io import BytesIO
from typing import NamedTuple
from urllib.parse import urljoin
from urllib.request import Request, urlopen
from html import escape
from pathlib import Path
import json
import os
import re
import runpy
import subprocess

BULK_THRESHOLD = 5  # Skip commits touching this many numbered articles or more.
MAX_EVENTS = 50
REPO = 'https://github.com/sdslayer/rsewiki'
ROOT = Path(__file__).resolve().parent
PAGE = ROOT / 'recent.html'
START = '<!-- BEGIN ACTIVITY -->'
END = '<!-- END ACTIVITY -->'
ARTICLE = re.compile(r'section01/[0-9]{3}\.html')
LOGIN = r'[a-zA-Z0-9][a-zA-Z0-9-]{0,38}(?:\[bot\])?'


# Reuse the public-link and heading rules from the sortable table.
PARSERS = runpy.run_path(str(ROOT / 'build-table.py'))
INDEXES = ('section01.html', 'section01/section01.html')


class OldSection(PARSERS['Section']):
    """Before the index moved to the root, its links were relative to section01/."""
    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            attrs = [(k, urljoin('/section01/', v) if k == 'href' and v else v)
                     for k, v in attrs]
        super().handle_starttag(tag, attrs)


@lru_cache(maxsize=128)
def published(source, old=False):
    section = OldSection() if old else PARSERS['Section']()
    section.feed(source)
    section.close()
    return {f'section01/{n}.html' for n in section.ids}


@lru_cache(maxsize=256)
def title(source):
    article = PARSERS['Article']()
    article.feed(source)
    article.close()
    return ' '.join(''.join(article.title).split())


@lru_cache(maxsize=32)
def index_titles(source):
    """Include unlinked placeholders such as <p>RSE-023: Old title</p>."""
    page = PARSERS['Article']()
    page.feed(source)
    page.close()
    titles = {}
    for line in ''.join(page.text).splitlines():
        match = re.fullmatch(r'RSE-([0-9]{3})\s*:\s*(.+)', ' '.join(line.split()), re.I)
        if match:
            titles[match[1]] = match[2].strip()
    return titles


def catalog():
    paths = published((ROOT / INDEXES[0]).read_text(encoding='utf-8-sig'))
    return {p: title((ROOT / p).read_text(encoding='utf-8-sig'))
            for p in paths if (ROOT / p).is_file()}


def git(*args, requests=None):
    result = subprocess.run(
        ['git', *args], cwd=ROOT, check=True, capture_output=True,
        input=requests, timeout=90, env={**os.environ, 'GIT_TERMINAL_PROMPT': '0'}
    )
    return result.stdout if requests is not None else result.stdout.decode('utf-8', 'replace')


def snapshots(specs):
    """Read exact historical files in one Git process, without changing the checkout."""
    keys = sorted(specs)
    if not keys:
        return {}
    data = BytesIO(git('cat-file', '--batch', requests=('\n'.join(keys) + '\n').encode()))
    files = {}
    for key in keys:
        header = data.readline().split()
        if header[-1:] == [b'missing']:
            continue
        if len(header) != 3 or header[1] != b'blob':
            raise ValueError(f'Unexpected Git response for {key}')
        files[key] = data.read(int(header[2])).decode('utf-8-sig', 'replace')
        if data.read(1) != b'\n':
            raise ValueError('Incomplete Git file')
    return files


class Change(NamedTuple):
    stamp: int
    sha: str
    parent: str
    old: str
    new: str
    rewrite: bool
    current: bool
    author: str
    title_hint: tuple = ()


def local_author(name, email):
    """Never publish an email address, even if used as the Git display name."""
    match = re.fullmatch(rf'(?:[0-9]+\+)?({LOGIN})@users\.noreply\.github\.com',
                         email.strip(), re.I)
    if match:
        return match[1]
    name = name.strip().lstrip('@').strip()
    return name if name and '@' not in name and name != email.strip() else 'Unknown'


def github_authors(events):
    """Match public GitHub accounts by exact commit SHA during the Netlify build."""
    missing = {event[1] for event in events}
    logins = {}
    if os.getenv('NETLIFY') != 'true' or not missing:
        return logins
    repo = REPO.split('github.com/')[-1]
    # Only read the public repository. No author details are sent to GitHub.
    for page in range(1, 4):
        url = f'https://api.github.com/repos/{repo}/commits?per_page=100&page={page}'
        request = Request(url, headers={'Accept': 'application/vnd.github+json',
                                        'User-Agent': 'RSE-Wiki-Activity'})
        try:
            with urlopen(request, timeout=4) as response:
                commits = json.load(response)
            if not isinstance(commits, list):
                raise ValueError('Expected a list of commits')
        except (OSError, HTTPException, ValueError):
            print('GitHub login lookup unavailable. Using local commit authors.')
            break
        for entry in commits:
            if not isinstance(entry, dict):
                continue
            sha = entry.get('sha')
            if not isinstance(sha, str) or sha not in missing:
                continue
            missing.remove(sha)
            author = entry.get('author')
            login = author.get('login') if isinstance(author, dict) else None
            if isinstance(login, str) and re.fullmatch(LOGIN, login):
                logins[sha] = login
        if not missing or len(commits) < 100:
            break
    return logins


def rewrite_overrides():
    """Read optional, retroactive labels without changing the original commits."""
    path = ROOT / 'rewrites.txt'
    overrides = set()
    hints = {}
    if not path.is_file():
        return overrides, hints
    for line_no, raw in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        line, _, note = raw.partition('#')
        line = line.strip()
        if not line:
            continue
        match = re.fullmatch(
            r'(?:https://github\.com/sdslayer(?:100)?/rsewiki/commit/)?'
            r'([0-9a-f]{7,40})/?(?:\?[^\s]*)?(?:\s+(?:RSE-)?([0-9]{1,3}))?',
            line, re.I)
        if not match:
            print(f'WARNING: Invalid entry in rewrites.txt on line {line_no}. Skipping.')
            continue
        sha, number = match.groups()
        sha = sha.lower()
        if len(sha) < 40:
            results = git('rev-parse', '--disambiguate=' + sha).splitlines()
            if len(results) != 1:
                print(f'WARNING: Unknown or ambiguous SHA on rewrites.txt line {line_no}.')
                continue
            sha = results[0]
        target = f'section01/{number.zfill(3)}.html' if number else None
        overrides.add((sha, target))
        # Optional fallback for a missing historical title. Ignore ordinary comments.
        pair = re.fullmatch(r'RSE-(\d{3}):\s*(.+?)\s*(?:->|→)\s*RSE-\1:\s*(.+)',
                            note.strip(), re.I)
        if pair:
            path_hint = f'section01/{pair[1]}.html'
            if not target or target == path_hint:
                hints[sha, path_hint] = (pair[2].strip(), pair[3].strip())
    return overrides, hints


def candidates():
    if Path(git('rev-parse', '--show-toplevel').strip()).resolve() != ROOT:
        raise ValueError('The wiki is not at the root of a Git checkout.')
    boundary = ROOT / git('rev-parse', '--git-path', 'shallow').strip()
    if boundary.exists() and os.getenv('NETLIFY') == 'true':
        try:
            git('fetch', '--no-tags', '--deepen=500', 'origin', git('rev-parse', 'HEAD').strip())
        except subprocess.SubprocessError:
            print('WARNING: Could not fetch older commits. Using local history.')
    skip = set(boundary.read_text().split()) if boundary.exists() else set()
    overrides, hints = rewrite_overrides()
    log = git('log', '--root', '--no-merges', '--topo-order', '--find-renames=50%',
              '--format=@@%H %at %P%x00%an%x00%ae%x00%s', '--name-status', 'HEAD', '--',
              'section01/[0-9][0-9][0-9].html')
    # Walk from newest to oldest. Never link an old article to a reused number,
    # even when the commit which replaced it is hidden from the feed.
    retired = set()
    changes = []
    for block in re.split(r'^@@', log, flags=re.M)[1:]:
        header, *files = block.split('\n')
        metadata, name, email, subject = header.split('\0', 3)
        sha, seconds, parent = metadata.split(' ', 2)
        if sha in skip:
            continue
        subject = subject.lower()
        pairs = []
        for line in files:
            status, *paths = line.split('\t')
            if not paths or not all(ARTICLE.fullmatch(p) for p in paths):
                continue
            if status in ('A', 'M', 'D') or status.startswith('R'):
                pairs.append(('' if status == 'A' else paths[0],
                              '' if status == 'D' else paths[-1]))
        hide = len(pairs) >= BULK_THRESHOLD or '[skip activity]' in subject
        for old, new in pairs:
            tagged = ('[rewrite]' in subject or (sha, None) in overrides
                      or (sha, new) in overrides)
            # A first HTML file can replace a story previously listed by title only.
            rewrite = bool(new and tagged)
            if not hide:
                changes.append(Change(int(seconds), sha, parent, old, new,
                                      rewrite, bool(new and new not in retired),
                                      local_author(name, email), hints.get((sha, new), ())))
            if old != new or rewrite:
                retired.update((old, new))
    return sorted(changes, key=lambda c: c.stamp, reverse=True)


def label(path, name):
    return 'RSE-' + Path(path).stem + (': ' + name if name else '')


def visible(files, rev, path):
    if not path or Path(path).stem in ('000', '404'):
        return False
    for index in INDEXES:
        source = files.get(f'{rev}:{index}')
        if source is not None:
            return path in published(source, index == INDEXES[1])
    return False


def previously_listed(rev, path):
    """The link and file can be removed in separate commits. Stop at number reuse."""
    if not rev or Path(path).stem in ('000', '404'):
        return False
    start = git('log', '--first-parent', '--no-renames', '--diff-filter=A',
                '-1', '--format=%H', rev, '--', path).strip()
    span = f'{start}..{rev}' if start else rev
    revisions = git('log', '--first-parent', '--format=%H', span, '--', *INDEXES).split()
    if start:
        revisions.append(start)
    files = snapshots({f'{sha}:{index}' for sha in revisions for index in INDEXES})
    return any(visible(files, sha, path) for sha in revisions)


def describe(c, files, articles):
    # A file may have been added before its link was put in the current index.
    live = c.current and c.new in articles
    before = visible(files, c.parent, c.old) or (live and c.old == c.new)
    after = live or visible(files, c.sha, c.new)
    if not c.new:
        if not before and not previously_listed(c.parent, c.old):
            return None
    elif not after:
        return None

    old = title(files.get(f'{c.parent}:{c.old}', '')) if c.old else ''
    new = title(files.get(f'{c.sha}:{c.new}', '')) if c.new else ''
    prior_path = c.old or c.new
    if not c.new:
        action = 'Deleted'
    elif c.rewrite:
        action = 'Rewritten'
        if c.old and not before and c.old != c.new:
            # A hidden source should never appear in a public rename.
            prior_path, old = c.new, ''
        if not old:
            for index in INDEXES:
                source = files.get(f'{c.parent}:{index}', '')
                old = index_titles(source).get(Path(prior_path).stem, '')
                if old:
                    break
        if (not old or old == new) and c.title_hint and c.title_hint[1] == new:
            old = c.title_hint[0]
    elif not c.old or (not before and c.old != c.new):
        action = 'Created'
    elif before and (c.old != c.new or (old and new and old != new)):
        action = 'Renamed'
    else:
        action = 'Edited'

    if action == 'Deleted':
        description = escape(label(c.old, old))
    else:
        description = escape(label(c.new, new))
        if live and new == articles[c.new]:
            description = f'<a href="./{c.new}">{description}</a>'
        if action in ('Renamed', 'Rewritten') and (prior_path != c.new or (old and old != new)):
            prior = escape(label(prior_path, old))
            description = f'<span class="prior">{prior}</span> → ' + description
    return c.stamp, c.sha, action, description, c.author


def history(articles):
    events = []
    changes = candidates()
    for start in range(0, len(changes), MAX_EVENTS):
        group = changes[start:start + MAX_EVENTS]
        specs = set()
        for c in group:
            if c.rewrite and c.parent and not c.old:
                specs.update(f'{c.parent}:{index}' for index in INDEXES)
            for rev, path in ((c.parent, c.old), (c.sha, c.new)):
                if rev and path:
                    specs.update(f'{rev}:{p}' for p in (*INDEXES, path))
        files = snapshots(specs)
        for c in group:
            event = describe(c, files, articles)
            if event:
                events.append(event)
            if len(events) == MAX_EVENTS:
                return events
    return events


def row(event, logins):
    stamp, sha, action, description, author = event
    login = logins.get(sha)
    credit = escape(author)
    if login:
        credit = escape(login)
        if not login.endswith('[bot]'):
            credit = f'<a href="https://github.com/{escape(login)}">{credit}</a>'
    dt = datetime.fromtimestamp(stamp, timezone.utc)
    iso = dt.strftime('%Y-%m-%dT%H:%M:%SZ')
    utc = dt.strftime('%m/%d/%Y, %I:%M:%S %p UTC')
    return (
        f'      <tr data-action="{action}">\n'
        f'        <td><time datetime="{iso}">{utc}</time></td>\n'
        f'        <td class="action">{action}</td>\n'
        f'        <td>{description}</td>\n'
        f'        <td class="author">{credit}</td>\n'
        f'        <td><a href="{REPO}/commit/{sha}" '
        f'aria-label="View GitHub commit {sha[:7]}">[DIFF]</a></td>\n'
        '      </tr>'
    )


def build():
    articles = catalog()
    try:
        events = history(articles)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        print(f'WARNING: Cannot read Git history ({exc}). Leaving recent.html intact.')
        return
    logins = github_authors(events)
    rows = '\n'.join(row(event, logins) for event in events)
    if not rows:
        rows = '      <tr><td colspan="5">No matching article activity found.</td></tr>'
    template = PAGE.read_text(encoding='utf-8')
    if template.count(START) != 1 or template.count(END) != 1 or template.index(START) > template.index(END):
        raise SystemExit('Invalid activity markers in recent.html.')
    output = template.split(START)[0] + START + '\n' + rows + '\n      ' + END + template.split(END)[1]
    if output != template:
        PAGE.write_text(output, encoding='utf-8')
    print(f'Built recent.html with {len(events)} changes ({len(articles)} articles currently listed).')


if __name__ == '__main__':
    build()
