// "Logs" navbar dropdown: lists the signed-in user's Warcraft Logs reports and
// imports one on click.
(function () {
  const toggle = document.getElementById('wclLogsToggle');
  if (!toggle) return;
  const body = document.getElementById('wclLogsBody');
  const header = document.getElementById('wclLogsHeader');
  const refreshBtn = document.getElementById('wclRefresh');
  const signOutBtn = document.getElementById('wclSignOut');
  let busy = false;

  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function setMessage(html) {
    body.innerHTML = `<div class="px-3 py-3 small">${html}</div>`;
  }

  function renderSignedOut() {
    header.textContent = 'Warcraft Logs';
    refreshBtn.hidden = signOutBtn.hidden = true;
    setMessage(`<p class="text-muted mb-2">Sign in to see the logs you have access to on Warcraft Logs,
      including unlisted and private guild logs.</p>
      <a class="btn btn-primary btn-sm" href="/auth/wcl/login">Sign in with Warcraft Logs</a>`);
  }

  function renderReports(data) {
    header.textContent = data.guild ? `${data.guild} logs` : `Logs for ${data.user}`;
    refreshBtn.hidden = signOutBtn.hidden = false;
    if (data.guild_missing) {
      setMessage(`<span class="text-muted">Your Warcraft Logs account (${esc(data.user)}) isn't in a guild named
        “${esc(data.guild_missing)}”.</span>`);
      return;
    }
    if (!data.reports.length) { setMessage('<span class="text-muted">No logs found.</span>'); return; }
    body.innerHTML = '<div class="list-group list-group-flush">' + data.reports.map((r) => {
      const date = new Date(r.start_time).toLocaleString(undefined,
        { weekday: 'short', year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
      // With a guild filter the guild name is redundant — show who uploaded it instead.
      const meta = [r.zone, data.guild ? r.owner : (r.guild || r.owner)].filter(Boolean).map(esc).join(' · ');
      return `<button type="button" class="list-group-item list-group-item-action py-2" data-code="${esc(r.code)}"
                 data-imported="${r.imported ? 1 : 0}" title="${r.imported ? 'Already imported - click to re-import' : 'Click to import'}">
        <div class="d-flex justify-content-between align-items-start gap-2">
          <span class="fw-semibold text-truncate">${esc(r.title)}</span>
          <span class="wcl-status flex-shrink-0">${r.imported ? '<span class="badge text-bg-success">Imported</span>' : ''}</span>
        </div>
        <div class="small text-muted">${esc(date)}${meta ? ' · ' + meta : ''}</div>
      </button>`;
    }).join('') + '</div>';
  }

  async function load(refresh) {
    setMessage('<span class="spinner-border spinner-border-sm me-2"></span>Loading logs…');
    try {
      const resp = await fetch('/wcl/reports' + (refresh ? '?refresh=true' : ''));
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      data.signed_in ? renderReports(data) : renderSignedOut();
    } catch (err) {
      setMessage(`<span class="text-danger">Could not load logs: ${esc(err.message)}</span>`);
    }
  }

  async function importReport(item) {
    const reimport = item.dataset.imported === '1';
    if (busy) return;
    if (reimport && !confirm('This log is already imported. Re-import it (replaces its existing data)?')) return;
    busy = true;
    const status = item.querySelector('.wcl-status');
    status.innerHTML = '<span class="spinner-border spinner-border-sm text-primary"></span>';
    body.querySelectorAll('button[data-code]').forEach((b) => { b.disabled = true; });
    try {
      const resp = await fetch(`/wcl/import/${encodeURIComponent(item.dataset.code)}?force=${reimport}`, { method: 'POST' });
      const data = await resp.json();
      if (!data.ok) throw new Error(data.message);
      location.reload();   // flash message + fresh data on the current page
    } catch (err) {
      status.innerHTML = `<span class="badge text-bg-danger" title="${esc(err.message)}">Failed</span>`;
      item.insertAdjacentHTML('beforeend', `<div class="small text-danger mt-1">${esc(err.message)}</div>`);
      body.querySelectorAll('button[data-code]').forEach((b) => { b.disabled = false; });
      busy = false;
    }
  }

  toggle.addEventListener('show.bs.dropdown', () => { if (!busy) load(false); });
  refreshBtn.addEventListener('click', () => load(true));
  signOutBtn.addEventListener('click', async () => {
    await fetch('/auth/wcl/logout', { method: 'POST' });
    renderSignedOut();
  });
  body.addEventListener('click', (e) => {
    const item = e.target.closest('button[data-code]');
    if (item) importReport(item);
  });
})();
