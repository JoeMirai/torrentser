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

function render(items) {
  if (!items.length) {
    results.innerHTML = '<div class="empty"><h2>No open-media matches</h2><p>Try a broader title, omit the year, or search for a public-domain classic.</p></div>';
    return;
  }
  results.innerHTML = items.map((item, i) => `
    <article class="card">
      <div class="index">${String(i + 1).padStart(2, '0')}</div>
      <div>
        <h3>${esc(item.title)}</h3>
        <div class="meta"><b>${esc(item.year)}</b> · ${esc(item.source)} · ${esc(item.creator)}</div>
        <p class="description">${esc(item.description)}</p>
      </div>
      <div class="stats">
        <div class="stat popularity"><b>${number(item.downloads)}</b><span>ARCHIVE DL</span></div>
        <div class="stat"><b>${item.seeders ?? '—'}</b><span>SEEDERS*</span></div>
      </div>
      <div class="actions">
        <button class="action primary magnet" data-magnet="${esc(item.magnet)}">COPY MAGNET</button>
        <a class="action" href="${esc(item.torrent)}" title="Download .torrent file">↓</a>
        <a class="action" href="${esc(item.details)}" target="_blank" rel="noopener">SOURCE</a>
        <span class="action" title="Live tracker peer counts are not exposed by this source">PEERS —*</span>
      </div>
    </article>`).join('');
  document.querySelectorAll('.magnet').forEach(button => button.addEventListener('click', () => copyMagnet(button.dataset.magnet)));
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
  title.textContent = `Results for “${query}”`;
  count.textContent = 'QUERYING OPEN INDEX';
  results.innerHTML = '<div class="skeleton"></div><div class="skeleton"></div><div class="skeleton"></div>';
  section.scrollIntoView({behavior:'smooth', block:'start'});
  try {
    const response = await fetch(`/api/search?q=${encodeURIComponent(query)}&year=${encodeURIComponent(year)}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Search failed');
    render(data.results);
    count.textContent = `${data.count} VERIFIED TORRENTS`;
  } catch (error) {
    results.innerHTML = `<div class="empty"><h2>Signal interrupted</h2><p>${esc(error.message)} Please try again.</p></div>`;
    count.textContent = 'SOURCE OFFLINE';
  } finally {
    button.disabled = false;
    button.querySelector('span').textContent = 'SCAN INDEX';
  }
});
