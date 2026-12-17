"""Build the Recent Activity page from the checked-out Git history."""
from datetime import datetime, timezone
from html import escape
from pathlib import Path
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


def catalog():
    # Reuse the sortable table's rules for public links and article titles.
    parsers = runpy.run_path(str(ROOT / 'build-table.py'))
    section = parsers['Section']()
    section.feed((ROOT / 'section01.html').read_text(encoding='utf-8-sig'))
    section.close()
    articles = {}
    for number in sorted(section.ids):
        path = f'section01/{number}.html'
        if not (ROOT / path).is_file():
            continue
        article = parsers['Article']()
        article.feed((ROOT / path).read_text(encoding='utf-8-sig'))
        article.close()
        title = ' '.join(''.join(article.title).split())
        articles[path] = f'RSE-{number}' + (f': {title}' if title else '')
    return articles


def git(*args):
    return subprocess.run(
        ['git', *args], cwd=ROOT, check=True, capture_output=True,
        encoding='utf-8', errors='replace', timeout=60,
        env={**os.environ, 'GIT_TERMINAL_PROMPT': '0'}
    ).stdout


def history(articles):
    # Only read this project's history, even if the ZIP is inside another repo.
    if Path(git('rev-parse', '--show-toplevel').strip()).resolve() != ROOT:
        raise ValueError('The wiki is not at the root of a Git checkout.')

    boundary = ROOT / git('rev-parse', '--git-path', 'shallow').strip()
    if boundary.exists() and os.getenv('NETLIFY') == 'true':
        try:
            git('fetch', '--no-tags', '--deepen=500', 'origin', git('rev-parse', 'HEAD').strip())
        except subprocess.SubprocessError:
            print('WARNING: Could not fetch older commits. Using local history.')
    # Git can report every file at a shallow boundary as newly created.
    skip = set(boundary.read_text().split()) if boundary.exists() else set()
    log = git('log', '--root', '--no-merges', '--find-renames=100%',
              '--format=@@%H %at %s', '--name-status', 'HEAD', '--')
    events = []
    for block in re.split(r'^@@', log, flags=re.M)[1:]:
        header, *files = block.split('\n')
        sha, seconds, subject = header.split(' ', 2)
        if sha in skip or '[skip activity]' in subject.lower():
            continue
        changes = {}
        for line in files:
            status, *paths = line.split('\t')
            for path in paths:
                if ARTICLE.fullmatch(path):
                    changes[path] = status
        if len(changes) >= BULK_THRESHOLD:
            continue
        for path, status in sorted(changes.items()):
            if path in articles and status in ('A', 'M'):
                action = 'Created' if status == 'A' else 'Edited'
                events.append((int(seconds), sha, action, path))
    events.sort(key=lambda event: event[0], reverse=True)
    return events[:MAX_EVENTS]


def row(event, articles):
    stamp, sha, action, path = event
    dt = datetime.fromtimestamp(stamp, timezone.utc)
    iso = dt.strftime('%Y-%m-%dT%H:%M:%SZ')
    utc = dt.strftime('%m/%d/%Y, %I:%M:%S %p UTC')
    return (
        f'      <tr data-action="{action}">\n'
        f'        <td><time datetime="{iso}">{utc}</time></td>\n'
        f'        <td class="action">{action}</td>\n'
        f'        <td><a href="./{path}">{escape(articles[path])}</a></td>\n'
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
    rows = '\n'.join(row(event, articles) for event in events)
    if not rows:
        rows = '      <tr><td colspan="4">No matching article activity found.</td></tr>'
    template = PAGE.read_text(encoding='utf-8')
    if template.count(START) != 1 or template.count(END) != 1 or template.index(START) > template.index(END):
        raise SystemExit('Invalid activity markers in recent.html.')
    output = template.split(START)[0] + START + '\n' + rows + '\n      ' + END + template.split(END)[1]
    if output != template:
        PAGE.write_text(output, encoding='utf-8')
    print(f'Built recent.html with {len(events)} changes across {len(articles)} eligible articles.')


if __name__ == '__main__':
    build()
