// RSE Wiki — direct random article links for Section 01.
// Put this file next to section01.html and load it with the defer attribute.
(() => {
  const links = [...document.querySelectorAll('a[data-random]')];
  if (!links.length) return;

  const index = new URL('./section01.html', document.currentScript.src);
  const folder = new URL('.', index);
  const path = url => url.pathname.replace(/\/$/, '').replace(/\.html$/i, '');
  const here = new URL(location.href);

  // RSE-000 always leads back to itself.
  if (path(here) === folder.pathname + '000') {
    for (const link of links) {
      link.href = here.href;
      link.addEventListener('click', event => {
        if (event.defaultPrevented || event.button !== 0 || event.ctrlKey ||
            event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        location.reload();
      });
    }
    return;
  }

  async function getArticles() {
    let root = document;
    if (path(here) !== path(index)) {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 8000);
      try {
        const res = await fetch(index, { signal: controller.signal });
        if (!res.ok) throw new Error('Section index returned HTTP ' + res.status);

        // The template keeps the index scripts and images inactive.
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
      throw new Error('No articles found in the section index');
    }

    // Preserve the unlisted article from the original random pool.
    if (!articles.has('000')) {
      articles.set('000', new URL('000.html', folder).href);
    }

    // Exclude the current article.
    const choices = [...articles.values()].filter(
      href => path(new URL(href)) !== path(here)
    );

    if (!choices.length) {
      throw new Error('No other articles available');
    }

    return choices;
  }

  // Prepare a normal link in advance so the browser can open it in a new tab.
  let choices;

  function shuffle() {
    for (const link of links) {
      link.href = choices[Math.floor(Math.random() * choices.length)];
    }
  }

  const ready = getArticles().then(list => {
    choices = list;
    shuffle();
  }).catch(error => {
    console.warn('Random article unavailable. Opening Section 01 instead.', error);
  });

  for (const link of links) {
    link.addEventListener('click', async event => {
      if (event.defaultPrevented || event.button !== 0 || event.ctrlKey ||
          event.metaKey || event.shiftKey || event.altKey) return;

      if (choices) return;

      // Wait for the index if someone clicks while it is still loading.
      event.preventDefault();
      await ready;
      location.assign(link.href);
    });
  }

  // Pick again after Back, or after opening the link in a separate tab.
  window.addEventListener('pageshow', event => {
    if (event.persisted && choices) shuffle();
  });

  window.addEventListener('focus', () => {
    if (choices) shuffle();
  });
})();