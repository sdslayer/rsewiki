"""Rebuild only the marked rows in sort/table.html. No dependencies or network calls."""
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
import re

ROOT = Path(__file__).resolve().parent
INDEX = ROOT / 'section01.html'
TABLE = ROOT / 'sort' / 'table.html'
BASE = 'https://rsewiki.netlify.app/section01.html'
START = '<!-- BEGIN GENERATED RSE ROWS -->'
END = '<!-- END GENERATED RSE ROWS -->'
LEVELS = {'0', '1', '2', '3', '4', '5', '5+', '5++'}


class Section(HTMLParser):
    """Use the same published links as the random button, excluding hidden 000."""
    def __init__(self):
        super().__init__()
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag != 'a' or 'data-random' in attr or not attr.get('href'):
            return
        url = urlsplit(urljoin(BASE, attr['href'].strip()))
        if url.hostname != urlsplit(BASE).hostname:
            return
        match = re.fullmatch(r'/section01/([0-9]{3})(?:\.html)?/?', url.path)
        if match and match[1] not in ('000', '404'):
            self.ids.add(match[1])


class Article(HTMLParser):
    """Read the first h2 and the level labels. Never execute page scripts."""
    blocks = {'div', 'p', 'br', 'h1', 'h2', 'h3', 'hr', 'li', 'tr', 'section', 'header'}

    def __init__(self):
        super().__init__()
        self.text = []
        self.title = []
        self.in_title = False
        self.ignore = False

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.ignore = True
        if tag in self.blocks:
            self.text.append('\n')
        if tag == 'h2' and not self.title:
            self.in_title = True

    def handle_endtag(self, tag):
        if tag in ('script', 'style'):
            self.ignore = False
        if tag == 'h2':
            self.in_title = False
        if tag in self.blocks:
            self.text.append('\n')

    def handle_data(self, data):
        if not self.ignore:
            self.text.append(data)
            if self.in_title:
                self.title.append(data)

    def level(self, label):
        text = ''.join(self.text).replace('\xa0', ' ')
        match = re.search(r'(?im)^\s*' + label + r'\s+(?:LEVEL|LVL)[ \t]*:?[ \t]*([^\n]+)', text)
        if not match:
            return '—'
        value = ' '.join(match[1].split()) or '—'
        compact = value.replace(' ', '')
        return compact if compact in LEVELS else value


def build():
    section = Section()
    section.feed(INDEX.read_text(encoding='utf-8-sig'))
    section.close()
    rows = []
    for number in sorted(section.ids):
        article_path = ROOT / 'section01' / (number + '.html')
        if not article_path.is_file():
            print(f'WARNING: linked file {article_path.name} missing, skipping.')
            continue
        article = Article()
        article.feed(article_path.read_text(encoding='utf-8-sig'))
        article.close()
        name = ' '.join(''.join(article.title).split())
        if not name:
            print(f'WARNING: {number} is missing its h2 title.')
            name = 'RSE-' + number
        # Match the existing table's alphabetical filing convention.
        if name.lower().startswith('the '):
            name = name[4:] + ', The'
        danger = article.level('DANGER')
        clearance = article.level('CLEARANCE')
        if danger not in LEVELS or clearance not in LEVELS:
            print(f'WARNING: check {number} levels, danger={danger!r}, clearance={clearance!r}')
        rows.append(
            f'      <tr><td>{number}</td>'
            f'<td><a href="../section01/{number}.html">{escape(name, quote=False)}</a></td>'
            f'<td>{escape(danger)}</td><td>{escape(clearance)}</td></tr>'
        )

    if not rows:
        raise SystemExit('No linked articles found. Check section01.html and the section01 folder.')
    template = TABLE.read_text(encoding='utf-8')
    if template.count(START) != 1 or template.count(END) != 1 or template.index(START) > template.index(END):
        raise SystemExit('Missing or invalid row markers in sort/table.html. Original file left intact.')
    output = (template.split(START)[0] + START + '\n' + '\n'.join(rows)
              + '\n      ' + END + template.split(END)[1])
    if output != template:
        TABLE.write_text(output, encoding='utf-8')
    print(f'Built sort/table.html with {len(rows)} Section 01 articles.')


if __name__ == '__main__':
    build()
