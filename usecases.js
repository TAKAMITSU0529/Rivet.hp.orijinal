(() => {
  const filters = { service: 'all', industry: 'all' };
  const buttons = document.querySelectorAll('button[data-axis][data-value]');
  const groups = document.querySelectorAll('section[data-group]');

  const query = document.getElementById('case-query');
  query.addEventListener('input', render);

  function render() {
    const term = query.value.trim().normalize('NFKC').toLowerCase();
    buttons.forEach(button => {
      button.setAttribute('aria-pressed', filters[button.dataset.axis] === button.dataset.value);
    });

    let count = 0;
    groups.forEach(group => {
      const matchesService = filters.service === 'all' || filters.service === group.dataset.group;
      let visible = 0;
      group.querySelectorAll('article[data-industries]').forEach(article => {
        const industries = article.dataset.industries.split(/\s+/);
        const matchesIndustry = filters.industry === 'all' || industries.includes(filters.industry);
        const matchesText = article.textContent.normalize('NFKC').toLowerCase().includes(term);
        article.hidden = !matchesService || !matchesIndustry || !matchesText;
        if (!article.hidden) visible++;
      });
      group.hidden = visible === 0;
      count += visible;
    });
    document.getElementById('result-count').textContent = count;
    document.getElementById('empty-results').hidden = count !== 0;
  }

  function reset() {
    query.value = '';
    filters.service = filters.industry = 'all';
    render();
  }

  function openLinkedCase() {
    const article = document.getElementById(location.hash.slice(1));
    if (!article?.matches('article[data-industries]')) return;
    if (article.hidden) reset();
    const details = article.querySelector('details');
    if (details) details.open = true;
    article.scrollIntoView({ block: 'start' });
  }

  buttons.forEach(button => {
    button.addEventListener('click', () => {
      filters[button.dataset.axis] = button.dataset.value;
      render();
    });
  });
  document.getElementById('reset-filters').addEventListener('click', reset);
  window.addEventListener('hashchange', openLinkedCase);
  render();
  openLinkedCase();
})();
