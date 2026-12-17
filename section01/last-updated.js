(async () => {
  const output = document.getElementById('demo');
  if (!output) return;

  // Automatically determine the current HTML file.
  const parts = location.pathname.split('/').filter(Boolean);
  const page = decodeURIComponent(parts.pop() || 'index.html');
  const folder = parts.pop();

  const filename = /\.html$/i.test(page) ? page : page + '.html';
  const targetFile = /^(?:section\d+|info)$/i.test(folder)
    ? folder + '/' + filename
    : filename;

  const url = new URL('https://api.github.com/repos/sdslayer/rsewiki/commits');
  url.searchParams.set('path', targetFile);
  url.searchParams.set('per_page', '10');

  // EXCLUDED TIME PERIODS (Unix seconds, inclusive)
  const excludedRanges = [
    [1797478440, 1797482520],
  ];

  output.textContent = 'Loading...';

  try {
    let stamp;

    for (let pageNumber = 1; !stamp; pageNumber++) {
      url.searchParams.set('page', pageNumber);

      const response = await fetch(url);

      if (!response.ok) {
        throw new Error('GitHub returned HTTP ' + response.status);
      }

      const commits = await response.json();

      for (const entry of commits) {
        const date = entry.commit?.author?.date;
        const seconds = Date.parse(date) / 1000;

        if (!Number.isFinite(seconds)) continue;

        // Skip commits within excluded time periods.
        if (excludedRanges.some(([start, end]) =>
          seconds >= start && seconds <= end
        )) continue;

        stamp = date;
        break;
      }

      // Check older commits if necessary.
      if (!response.headers.get('Link')?.includes('rel="next"')) break;
    }

    if (!stamp) {
      throw new Error('No commit date outside the excluded ranges');
    }

    output.textContent = new Intl.DateTimeFormat('en-US', {
      year: 'numeric',
      month: 'numeric',
      day: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
      second: '2-digit',
      hour12: true,
      timeZoneName: 'short'
    }).format(new Date(stamp));

  } catch (error) {
    output.textContent = 'Unknown';
    console.error('Last updated lookup failed for ' + targetFile, error);
  }
})();