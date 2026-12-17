(() => {
  const links = document.querySelectorAll('a[data-random]');
  if (!links.length) return;

  const index = new URL('/section01.html', location.href);
  const folder = new URL('/section01/', location.href);
  const here = new URL(location.href);
  const path = url => url.pathname.replace(/\/$/, '').replace(/\.html$/i, '');
  const is000 = path(here) === folder.pathname + '000';

  // Automatically generate previous and next article links.
const current = path(here).split('/').pop();
const rows = [];

if (!is000 && /^\d{3}$/.test(current)) {
  for (const link of links) {
    const siblings = [...link.parentElement.querySelectorAll(':scope > a')];

    const prev = siblings.find(a =>
      a.hasAttribute('data-prev') || a.textContent.includes('←')
    );

    const next = siblings.find(a =>
      a.hasAttribute('data-next') || a.textContent.includes('→')
    );

    if (!prev && !next) continue;

    // Hide the original links until valid destinations are found.
    for (const arrow of [prev, next]) {
      if (!arrow) continue;
      arrow.removeAttribute('href');
      arrow.hidden = true;
    }

    rows.push({ link, prev, next });
  }
}

function updateArrows(articles) {
  // Sort published articles and exclude RSE-000.
  const ids = [...articles.keys()]
    .filter(id => id !== '000')
    .sort();

  const before = ids.filter(id => id < current).pop();
  const after = ids.find(id => id > current);

  for (const row of rows) {
    if (before) {
      const prev = row.prev || document.createElement('a');

      prev.href = articles.get(before);
      prev.textContent = `[← RSE-${before}]`;
      prev.hidden = false;

      if (!row.prev) row.link.before(prev, ' ');
    }

    if (after) {
      const next = row.next || document.createElement('a');

      next.href = articles.get(after);
      next.textContent = `[RSE-${after} →]`;
      next.hidden = false;

      if (!row.next) row.link.after(' ', next);
    }
  }
}

  async function getArticles() {
    let root = document;

    if (path(here) !== path(index)) {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 8000);

      try {
        const res = await fetch(index, {
          signal: controller.signal
        });

        if (!res.ok) {
          throw new Error('Section index returned HTTP ' + res.status);
        }

        const template = document.createElement('template');
        template.innerHTML = await res.text();
        root = template.content;

      } finally {
        clearTimeout(timer);
      }
    }

    const articles = new Map();

    for (const a of root.querySelectorAll('a[href]:not([data-random])')) {
      const url = new URL(a.getAttribute('href'), index);

      if (url.origin !== index.origin ||
          !url.pathname.startsWith(folder.pathname)) continue;

      const match = url.pathname
        .slice(folder.pathname.length)
        .match(/^(\d{3})(?:\.html)?\/?$/i);

      if (!match || match[1] === '404') continue;

      articles.set(match[1], url.href);
    }

    if (!articles.size) {
      throw new Error('No articles found');
    }

    // Include the unlisted article.
    // Update previous and next navigation.
    updateArrows(articles);

    // Include the unlisted article for random selection only.
    articles.set('000', new URL('000.html', folder).href);

    // Exclude the current article.
    return [...articles.values()].filter(
      href => path(new URL(href)) !== path(here)
    );
  }

  // Load the article list without choosing a destination.
  const ready = is000 ? null : getArticles().catch(error => {
    console.warn('Random article unavailable', error);
    return [];
  });

  // Only choose an article when requested.
  async function pick() {
    const choices = await ready;

    if (!choices.length) return index.href;

    return choices[Math.floor(Math.random() * choices.length)];
  }

  // Handle opening the random button in a new tab.
  if (here.search === '?random') {
    if (!is000) {
      pick().then(url => location.replace(url));
      return;
    }

    history.replaceState(history.state, '', here.pathname);
  }

  for (const link of links) {

    // Conceal the destination from the browser's URL preview.
    link.href = '?random';

    link.addEventListener('click', async event => {
      if (event.defaultPrevented || event.button !== 0 ||
          event.ctrlKey || event.metaKey ||
          event.shiftKey || event.altKey) return;

      event.preventDefault();

      // RSE-000 always leads back to itself.
      if (is000) {
        location.reload();
        return;
      }

      location.assign(await pick());
    });
  }
})();