const form = document.querySelector('#search-form');
const section = document.querySelector('#results-section');
const empty = document.querySelector('#empty');
const results = document.querySelector('#results');
const count = document.querySelector('#result-count');
const title = document.querySelector('#result-title');
const toast = document.querySelector('#toast');

const esc = value => String(value ?? '').replace(/[&<>'"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));
const number = value => new Intl.NumberFormat('en', {notation:'compact'}).format(value || 0);

function notify(message) {
  toast.textContent = message;
  toast.classList.add('show');
  setTimeout(() => toast.classList.remove('show'), 2300);
}

async function copyMagnet(uri) {
  try { await navigator.clipboard.writeText(uri); notify('MAGNET LINK COPIED'); }
  catch { location.href = uri; }
}

function sourceColor(source) {
  const colors = {
    '1337x': '#f60', 'The Pirate Bay': '#b5b5b5', 'YTS': '#6ac045',
    'TorrentGalaxy': '#e84d3c', 'Nyaa': '#0a9',
    'BT4G': '#3498db', 'BTDigg': '#e67e22', 'Torlock': '#2ecc71',
  };
  for (const [key, color] of Object.entries(colors)) {
    if (source && source.toLowerCase().includes(key.toLowerCase())) return color;
  }
  return '#647084';
}

function render(items) {
  if (!items.length) {
    results.innerHTML = '<div class="empty"><h2>No results found</h2><p>Try a broader search, different keywords, or check your spelling.</p></div>';
    return;
  }
  results.innerHTML = items.map((item, i) => {
    const seeders = item.seeders ?? 0;
    const leechers = item.leechers ?? 0;
    const ratio = seeders > 0 ? Math.min(seeders / Math.max(leechers, 1), 20) : 0;
    const healthPct = Math.round((ratio / 20) * 100);
    const healthLabel = seeders === 0 && leechers === 0 ? 'UNKNOWN'
      : ratio >= 3 ? 'EXCELLENT' : ratio >= 1 ? 'GOOD' : ratio >= 0.3 ? 'FAIR' : 'POOR';
    const healthClass = ratio >= 3 ? 'excellent' : ratio >= 1 ? 'good' : ratio >= 0.3 ? 'fair' : 'poor';

    return `
    <article class="card">
      <div class="index">${String(i + 1).padStart(2, '0')}</div>
      <div class="card-main">
        <div class="card-header">
          <h3>${esc(item.title)}</h3>
          <span class="source-badge" style="--src-color:${sourceColor(item.source)}">${esc(item.source)}</span>
        </div>
        <div class="meta">
          ${item.year ? `<span class="meta-year">${esc(item.year)}</span>` : ''}
          <span class="meta-size">${esc(item.size || '?')}</span>
        </div>
        <p class="description">${esc((item.title || '').length > 180 ? '' : '')}</p>
      </div>
      <div class="stats">
        <div class="stat">
          <b>${number(seeders)}</b><span>SEEDS</span>
        </div>
        <div class="stat">
          <b>${number(leechers)}</b><span>LEECHES</span>
        </div>
        <div class="stat health ${healthClass}">
          <b class="health-dot"></b><span>${healthLabel}</span>
        </div>
      </div>
      <div class="actions">
        <button class="action primary magnet" data-magnet="${esc(item.magnet)}">COPY MAGNET</button>
        ${item.torrent ? `<a class="action" href="${esc(item.torrent)}" title="Download .torrent file">&darr;</a>` : ''}
        <a class="action" href="${esc(item.details)}" target="_blank" rel="noopener">SOURCE</a>
        <span class="action dim" title="Live swarm metrics">SWARM &bull;</span>
      </div>
    </article>`;
  }).join('');
  document.querySelectorAll('.magnet').forEach(btn =>
    btn.addEventListener('click', () => copyMagnet(btn.dataset.magnet)));
}

form.addEventListener('submit', async event => {
  event.preventDefault();
  const query = document.querySelector('#query').value.trim();
  const year = document.querySelector('#year').value.trim();
  const button = form.querySelector('button');
  if (!query) return;
  button.disabled = true;
  button.querySelector('span').textContent = 'SCANNING...';
  empty.hidden = true;
  section.hidden = false;
  title.textContent = `Results for \u201C${query}\u201D`;
  count.textContent = 'QUERYING MULTIPLE INDEXES';
  results.innerHTML = '<div class="skeleton"></div><div class="skeleton"></div><div class="skeleton"></div>';
  section.scrollIntoView({behavior:'smooth', block:'start'});
  try {
    const resp = await fetch(`/api/search?q=${encodeURIComponent(query)}&year=${encodeURIComponent(year)}`);
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || 'Search failed');
    render(data.results);
    count.textContent = `${data.count} TORRENTS FOUND`;
  } catch (error) {
    results.innerHTML = `<div class="empty"><h2>Signal interrupted</h2><p>${esc(error.message)} Please try again.</p></div>`;
    count.textContent = 'SCAN FAILED';
  } finally {
    button.disabled = false;
    button.querySelector('span').textContent = 'SEARCH';
  }
});
