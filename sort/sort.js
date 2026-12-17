(() => {
  const levels = ['0', '1', '2', '3', '4', '5', '5+', '5++'];
  const names = new Intl.Collator('en', { sensitivity: 'base', numeric: true });

  for (const table of document.querySelectorAll('.table-sortable')) {
    const headers = [...table.tHead.rows[0].cells];
    const body = table.tBodies[0];
    const entries = [...body.rows].map(row => {
      const [id, name, danger, clearance] = [...row.cells].map(c => c.textContent.trim());
      const rank = value => levels.indexOf(value.replace(/\s+/g, ''));
      return { row, id: Number(id), name, ranks: [rank(danger), rank(clearance)] };
    });

    function sort(column) {
      const descending = headers[column].getAttribute('aria-sort') === 'ascending';
      const direction = descending ? -1 : 1;
      entries.sort((a, b) => {
        let diff;
        if (column === 0) diff = a.id - b.id;
        else if (column === 1) diff = names.compare(a.name, b.name);
        else {
          const x = a.ranks[column - 2], y = b.ranks[column - 2];
          // Keep missing or unrecognized levels at the bottom in either direction.
          if ((x < 0) !== (y < 0)) return x < 0 ? 1 : -1;
          diff = x - y;
        }
        return diff * direction || a.id - b.id;
      });
      body.append(...entries.map(entry => entry.row));
      headers.forEach(th => th.removeAttribute('aria-sort'));
      headers[column].setAttribute('aria-sort', descending ? 'descending' : 'ascending');
    }

    headers.forEach((th, column) => th.addEventListener('click', () => sort(column)));
  }
})();
