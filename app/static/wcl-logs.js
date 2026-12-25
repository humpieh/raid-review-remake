// "Ingest" navbar dropdown: lists the signed-in user's Warcraft Logs reports.
// Tick one or more and press "Import selected" — they're queued and imported in the
// background (app/services/import_queue.py). Progress shows per log and on the
// Ingest tab itself, also after closing the dropdown or changing page; when the
// queue is done the page reloads with a summary. "Update" on an imported log imports only
// the pulls added since (a log still being written to during the raid). "Live mode" does that
// Update every 20 seconds while a page is open (app/services/live_import.py); the page reloads on each new pull.
// "Import Mythic logs" and "Import Heroic logs" queue the logs by what they hold, and a waiting log can be taken
// back out of the queue, as on the app's Ingest page (owner, 2026-12-24).
(function () {
  const toggle = document.getElementById('wclLogsToggle');
  if (!toggle) return;
  const body = document.getElementById('wclLogsBody');
  const menu = document.getElementById('wclLogsMenu');
  const footer = document.getElementById('wclLogsFooter');
  const header = document.getElementById('wclLogsHeader');
  const refreshBtn = document.getElementById('wclRefresh');
  const signOutBtn = document.getElementById('wclSignOut');
  const importBtn = document.getElementById('wclImportSelected');
  const selectNewBtn = document.getElementById('wclSelectNew');
  const progress = document.getElementById('wclLogsProgress');
  const importMythicBtn = document.getElementById('wclImportMythic');
  const importHeroicBtn = document.getElementById('wclImportHeroic');
  const cancelAllBtn = document.getElementById('wclCancelAll');
  const queueNote = document.getElementById('wclQueueNote');
  const pointsLine = document.getElementById('wclPoints');
  let pollTimer = null;      // the next poll, asked for when the last one answered
  let polling = false;       // a poll's request is in flight
  let reports = [];          // the listed logs as the server sent them
  let queueJobs = [];        // the queue as it was last heard of, every guild's
  const shownJobs = new Set();   // listed logs whose row shows a job

  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  // Times the European way, whatever the browser's settings (owner, 2026-12-23): a 24-hour clock, the day
  // before the month. "18:30", never "06:30 PM".
  const pad2 = (n) => String(n).padStart(2, '0');
  const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const timeOfDay = (date) => `${pad2(date.getHours())}:${pad2(date.getMinutes())}`;
  const dayAndTime = (ms) => {
    const d = new Date(ms);
    return `${DAYS[d.getDay()]} ${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}, ${timeOfDay(d)}`;
  };

  function setMessage(html) {
    reports = [];
    shownJobs.clear();
    pointsLine.hidden = true;
    body.innerHTML = `<div class="px-3 py-3 small">${html}</div>`;
    footer.hidden = true;
    updateMenu();
  }

  // The menu's height changes after the logs arrive (and when a status line wraps): Popper placed it while
  // it was still short, so move it into the viewport again instead of leaving its footer below the screen.
  function updateMenu() {
    if (!menu || !menu.classList.contains('show')) return;
    const dropdown = window.bootstrap && window.bootstrap.Dropdown && window.bootstrap.Dropdown.getInstance(toggle);
    if (dropdown && typeof dropdown.update === 'function') dropdown.update();
    else window.dispatchEvent(new Event('resize'));
  }
  if (menu && typeof ResizeObserver !== 'undefined') {
    new ResizeObserver(updateMenu).observe(menu);
  }

  function renderSignedOut() {
    header.textContent = 'Warcraft Logs';
    refreshBtn.hidden = signOutBtn.hidden = true;
    setMessage(`<p class="text-muted mb-2">Sign in to see the logs you have access to on Warcraft Logs,
      including unlisted and private guild logs.</p>
      <a class="btn btn-primary btn-sm" href="/auth/wcl/login?next=${encodeURIComponent(location.pathname + location.search)}">Sign in with Warcraft Logs</a>`);
  }

  function statusHtml(imported, job) {
    if (job) {
      if (job.status === 'queued') return '<span class="badge text-bg-secondary">Queued</span>' +
        '<button type="button" class="btn btn-link btn-sm p-0 ms-2 align-baseline wcl-cancel" title="Take this log out of the queue">Cancel</button>';
      if (job.status === 'running') return '<span class="spinner-border spinner-border-sm text-primary" title="Importing…"></span>';
      if (job.status === 'done') return `<span class="badge text-bg-success" title="${esc(job.message)}">${job.update ? 'Updated ✓' : 'Imported ✓'}</span>`;
      if (job.status === 'failed') return `<span class="badge text-bg-danger" title="${esc(job.message)}">Failed</span>`;
    }
    return imported
      ? '<button type="button" class="btn btn-link btn-sm p-0 me-2 align-baseline wcl-update" title="Import the pulls added since">Update</button>' +
        '<span class="badge text-bg-success">Imported</span>'
      : '';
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
    reports = data.reports;
    shownJobs.clear();
    body.innerHTML = '<div class="list-group list-group-flush">' + data.reports.map((r) => {
      const date = dayAndTime(r.start_time);
      // With a guild filter the guild name is redundant — show who uploaded it instead.
      const meta = [r.zone, data.guild ? r.owner : (r.guild || r.owner)].filter(Boolean).map(esc).join(' · ');
      const inQueue = queued(r);
      if (r.job) shownJobs.add(r.code);
      return `<label class="list-group-item list-group-item-action d-flex gap-2 py-2" data-code="${esc(r.code)}"
                     data-title="${esc(r.title)}" data-imported="${r.imported ? 1 : 0}">
        <input class="form-check-input flex-shrink-0 mt-1" type="checkbox" ${inQueue ? 'disabled' : ''}>
        <span class="flex-grow-1 overflow-hidden">
          <span class="d-flex justify-content-between align-items-start gap-2">
            <span class="fw-semibold text-truncate">${esc(r.title)}</span>
            <span class="wcl-status flex-shrink-0">${statusHtml(r.imported, r.job)}</span>
          </span>
          <span class="d-block small text-muted">${esc(date)}${meta ? ' · ' + meta : ''}</span>
          <span class="wcl-kind d-block small text-muted">${esc(kindLabel(r))}</span>
          <span class="wcl-error d-block small text-danger">${r.job && r.job.status === 'failed' ? esc(r.job.message) : ''}</span>
        </span>
      </label>`;
    }).join('') + '</div>';
    footer.hidden = false;
    updateImportButton();
    updateKindButtons();
    updateCancelAll();
    updateMenu();
    checkKinds();
  }

  function checkboxes() { return [...body.querySelectorAll('label[data-code] input[type=checkbox]')]; }
  function selectedItems() { return checkboxes().filter((c) => c.checked && !c.disabled).map((c) => c.closest('label')); }
  const reportOf = (item) => reports.find((r) => r.code === item.dataset.code);
  const rowOf = (code) => body.querySelector(`label[data-code="${CSS.escape(code)}"]`);

  function updateImportButton() {
    const n = selectedItems().length;
    importBtn.disabled = n === 0;
    importBtn.textContent = n ? `Import selected (${n})` : 'Import selected';
  }

  // --- What the logs hold, and the two buttons (owner, 2026-12-24) ---
  // "Import Mythic logs" takes every log with a Mythic pull, "Import Heroic logs" every log with a Heroic pull
  // or one below it. A log with pulls of both kinds belongs to both: it is imported whole, and on the site
  // every pull is stored and counted under its own difficulty, so a Heroic fail is never a Mythic fail.
  const known = (kinds) => !!kinds && !kinds.missing;
  const queued = (r) => !!r.job && (r.job.status === 'queued' || r.job.status === 'running');
  const free = (r) => !r.imported && !queued(r);
  const needsMythic = (r) => free(r) && known(r.kinds) && r.kinds.mythic === true;
  const needsHeroic = (r) => free(r) && known(r.kinds) && (r.kinds.heroic || r.kinds.lower);

  function kindText(kinds) {
    if (!known(kinds)) return '';
    const m = kinds.mythic, h = kinds.heroic, lower = kinds.lower;
    if (m && h) return lower ? 'Mythic, Heroic and lower pulls' : 'Mythic and Heroic pulls';
    if (m) return lower ? 'Mythic and lower pulls' : 'Mythic pulls';
    if (h) return lower ? 'Heroic and lower pulls' : 'Heroic pulls';
    return lower ? 'Normal or Raid Finder pulls' : 'no boss pulls';
  }

  // Under a log's date: what it holds. Until the site has read it, that it is being read.
  let waitingForKinds = null;
  function kindLabel(r) {
    if (!free(r)) return '';
    if (known(r.kinds)) return kindText(r.kinds);
    return waitingForKinds ? `Difficulties not read yet: Warcraft Logs allows requests again at ${clock(waitingForKinds)}`
      : 'Reading difficulties…';
  }

  function updateKindButtons() {
    const mythic = reports.filter(needsMythic).length;
    const heroic = reports.filter(needsHeroic).length;
    importMythicBtn.textContent = mythic ? `Import Mythic logs (${mythic})` : 'Import Mythic logs';
    importHeroicBtn.textContent = heroic ? `Import Heroic logs (${heroic})` : 'Import Heroic logs';
    importMythicBtn.disabled = mythic === 0;
    importHeroicBtn.disabled = heroic === 0;
  }

  function renderKinds() {
    for (const item of body.querySelectorAll('label[data-code]')) {
      item.querySelector('.wcl-kind').textContent = kindLabel(reportOf(item));
    }
    updateKindButtons();
  }

  async function postJson(url, body) {
    const resp = await fetch(url, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body ?? {}),
    });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    return resp.json();
  }

  // The difficulties of the listed logs the site does not know yet are read from Warcraft Logs behind the
  // list: each log once, for 1 point, and remembered (owner, 2026-12-24: automatic, every time the list loads,
  // with no cap). Until they are read, the buttons count without those logs, as the app's Ingest page does.
  async function checkKinds() {
    if (!reports.some((r) => free(r) && !known(r.kinds))) return;
    waitingForKinds = null;
    try {
      const data = await postJson('/wcl/reports/check');
      for (const r of reports) if (data.kinds[r.code]) r.kinds = data.kinds[r.code];
      waitingForKinds = data.waitingForWcl || null;
    } catch (err) {
      /* the buttons stay without those logs' counts until the list is loaded again */
    }
    renderKinds();
  }

  // About three minutes a log, and no faster than Warcraft Logs' hourly allowance allows: about 18 logs an
  // hour, as measured on 2026-12-24. The "Are you sure?" of the two buttons says the result.
  const MINUTES_A_LOG = 3;
  const LOGS_AN_HOUR = 18;
  const roughMinutes = (logs) => Math.max(logs * MINUTES_A_LOG, Math.ceil((logs * 60) / LOGS_AN_HOUR));
  function durationText(minutes) {
    if (minutes < 60) return `${minutes} minute${minutes === 1 ? '' : 's'}`;
    const hours = Math.floor(minutes / 60);
    return `${hours} hour${hours === 1 ? '' : 's'}${minutes % 60 ? ` ${minutes % 60} min` : ''}`;
  }

  // The two buttons: a window asks first, saying how many logs and roughly how long. The imports then go on
  // in the queue; the list's note says the page can be closed.
  async function importKind(kind) {
    const items = reports.filter(kind === 'mythic' ? needsMythic : needsHeroic);
    if (!items.length) return;
    const question = `Import ${items.length} log${items.length === 1 ? '' : 's'} with `
      + `${kind === 'mythic' ? 'Mythic' : 'Heroic'} pulls? Roughly ${durationText(roughMinutes(items.length))}, and no `
      + 'faster than Warcraft Logs’ hourly allowance allows. Are you sure?';
    if (!confirm(question)) return;
    importMythicBtn.disabled = importHeroicBtn.disabled = true;
    await queue(items.map((r) => ({ code: r.code, title: r.title })));
  }

  // A waiting log taken back out of the queue (owner, 2026-12-24: a way to interrupt a guild's imports). The
  // one being imported right now always finishes: a log is imported in one go.
  async function cancelOne(code) {
    const job = queueJobs.find((j) => j.code === code);
    try {
      const data = await postJson('/wcl/import/cancel', { code, guild: job ? job.guild : undefined });
      applyStatus(data.jobs, data.waitingForWcl);
    } catch (err) {
      alert(`Could not take the log out of the queue: ${err.message}`);
    }
  }

  // Every waiting log, of every guild, taken back out, as the app's Ingest page's button does.
  async function cancelAll() {
    const n = queueJobs.filter((j) => j.status === 'queued').length;
    if (!n) return;
    if (!confirm(`Take ${n} waiting log${n === 1 ? '' : 's'} out of the queue? `
                 + 'The one being imported right now finishes.')) return;
    try {
      const data = await postJson('/wcl/import/cancel');
      applyStatus(data.jobs, data.waitingForWcl);
    } catch (err) {
      alert(`Could not take the logs out of the queue: ${err.message}`);
    }
  }

  function updateCancelAll() {
    const n = queueJobs.filter((j) => j.status === 'queued').length;
    cancelAllBtn.hidden = n === 0;
    cancelAllBtn.textContent = `Cancel all queued (${n})`;
  }

  // --- Warcraft Logs' own count of the hour's points (owner, 2026-12-25) ---
  // "78 of 1,000 used this hour · resets 01:30". The site asks Warcraft Logs at most once a minute, whoever asks.
  const number = (n) => Math.round(Number(n)).toLocaleString('en-GB');   // Warcraft Logs counts with decimals
  async function loadPoints() {
    try {
      const p = await (await fetch('/wcl/points')).json();
      const resets = p.resets_at ? ` · resets ${clock(p.resets_at)}` : '';
      pointsLine.textContent = p.spent == null || p.limit == null
        ? (resets ? `Warcraft Logs points: none left this hour${resets}` : '')
        : `Warcraft Logs points: ${number(p.spent)} of ${number(p.limit)} used this hour${resets}`;
      pointsLine.hidden = !pointsLine.textContent;
    } catch (err) {
      /* the line stays as it was */
    }
  }

  // Warcraft Logs limits how much is asked of it in an hour. When it says to wait, that time is when the
  // imports go on; the page shows it and asks again then, instead of every second meanwhile.
  function clock(iso) { return timeOfDay(new Date(iso)); }
  function waitingText(iso) { return `Waiting for Warcraft Logs (allows requests again at ${esc(clock(iso))})`; }

  function renderWaiting(iso) {
    header.textContent = 'Warcraft Logs';
    refreshBtn.hidden = signOutBtn.hidden = true;
    setMessage(`<span class="text-muted">${waitingText(iso)}. The log list returns then.</span>`);
  }

  async function load(refresh) {
    setMessage('<span class="spinner-border spinner-border-sm me-2"></span>Loading logs…');
    try {
      const resp = await fetch('/wcl/reports' + (refresh ? '?refresh=true' : ''));
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      if (data.waiting_for_wcl) { renderWaiting(data.waiting_for_wcl); return; }
      data.signed_in ? renderReports(data) : renderSignedOut();
    } catch (err) {
      setMessage(`<span class="text-danger">Could not load logs: ${esc(err.message)}</span>`);
    }
  }

  async function importSelected() {
    const items = selectedItems();
    if (!items.length) return;
    const reimports = items.filter((i) => i.dataset.imported === '1').length;
    if (reimports && !confirm(`${reimports} of the selected logs ${reimports === 1 ? 'is' : 'are'} already imported. ` +
                              'Re-import (replaces their existing data)?')) return;
    importBtn.disabled = true;
    await queue(items.map((i) => ({ code: i.dataset.code, title: i.dataset.title, force: i.dataset.imported === '1' })));
  }

  async function queue(logs) {
    try {
      const resp = await fetch('/wcl/import', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ logs }),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      applyStatus((await resp.json()).jobs);
      startPolling();
    } catch (err) {
      alert(`Could not queue the import: ${err.message}`);
      updateImportButton();
    }
  }

  // Reflect queue state in the open list and on the Ingest tab.
  function applyStatus(jobs, waitingFor) {
    queueJobs = jobs;
    let back = false;   // a listed log came back out of the queue
    for (const code of [...shownJobs]) {
      if (!jobs.some((job) => job.code === code)) { resetStatus(code); back = true; }
    }
    for (const job of jobs) {
      const item = rowOf(job.code);
      if (!item) continue;
      shownJobs.add(job.code);
      const report = reportOf(item);
      if (report) report.job = job;
      item.querySelector('.wcl-status').innerHTML = statusHtml(item.dataset.imported === '1', job);
      item.querySelector('.wcl-error').textContent = job.status === 'failed' ? job.message : '';
      const box = item.querySelector('input[type=checkbox]');
      const inQueue = job.status === 'queued' || job.status === 'running';
      box.disabled = inQueue;
      if (inQueue) box.checked = false;
      if (inQueue) item.querySelector('.wcl-kind').textContent = '';   // on the queue: what it holds no longer matters
    }
    const finished = jobs.filter((j) => j.status === 'done' || j.status === 'failed').length;
    const active = jobs.length - finished;
    progress.innerHTML = active
      ? `${waitingFor ? 'Waiting · ' : ''}<span class="spinner-border spinner-border-sm me-1" style="width:.7rem;height:.7rem"></span>${finished}/${jobs.length}`
      : '';
    // The sidebar is narrow: next to the button only "Waiting" shows, the whole sentence is its tooltip.
    progress.title = waitingFor ? waitingText(waitingFor) : '';
    // While the queue works, the list says the page can be closed (owner, 2026-12-24).
    queueNote.hidden = !active;
    queueNote.textContent = active
      ? (waitingFor ? `Waiting for Warcraft Logs (allows requests again at ${clock(waitingFor)}). ` : '')
        + 'You can keep using the site and close this page: the imports go on while any page of the site is open.'
      : '';
    updateImportButton();
    updateKindButtons();
    updateCancelAll();
    // A log that came back may be one whose difficulties were never read (it was already waiting when the
    // list opened): read them now, as the app's page does when it reads its list again.
    if (back) checkKinds();
  }

  // A row whose job is gone from the queue (taken out, or finished without the page reloading) shows the log
  // as it stands.
  function resetStatus(code) {
    shownJobs.delete(code);
    const item = rowOf(code);
    if (!item) return;
    const report = reportOf(item);
    if (report) report.job = null;
    item.querySelector('.wcl-status').innerHTML = statusHtml(item.dataset.imported === '1', null);
    item.querySelector('.wcl-error').textContent = '';
    item.querySelector('input[type=checkbox]').disabled = false;
    item.querySelector('.wcl-kind').textContent = report ? kindLabel(report) : '';
  }

  // One request at a time, the next asked for when this one answered: hosted, the request does the queue's
  // work for a while and can take a minute (the desktop app's thread does the work and it answers at once).
  async function poll() {
    if (polling) return;
    polling = true;
    pollTimer = null;
    let data = null;
    try {
      data = await (await fetch('/wcl/import/run', { method: 'POST' })).json();
      applyStatus(data.jobs, data.waitingForWcl);
      if (!data.active) {
        if (data.jobs.length) {
          const fin = await (await fetch('/wcl/import/finish', { method: 'POST' })).json();
          if (fin.reload) { location.reload(); return; }   // summary flash + fresh data (not for a live check with nothing new)
          applyStatus([]);
        }
        return;
      }
    } catch (err) {
      /* app restarting, busy or the request was cut off — ask again */
    } finally {
      polling = false;
    }
    // Waiting for Warcraft Logs: ask again when it allows requests, at most a minute from now.
    const again = data && data.waitingForWcl
      ? Math.max(5000, Math.min(60000, new Date(data.waitingForWcl) - Date.now())) : 1000;
    pollTimer = setTimeout(poll, again);
  }

  function startPolling() { if (!pollTimer && !polling) pollTimer = setTimeout(poll, 0); }
  function stopPolling() { clearTimeout(pollTimer); pollTimer = null; }

  // --- Auto-import switch (shown when signed in) ---
  const autoRow = document.getElementById('wclAutoRow');
  const autoSwitch = document.getElementById('wclAutoImport');
  const autoStatus = document.getElementById('wclAutoStatus');
  function renderAuto(s) {
    autoSwitch.checked = !!s.enabled;
    let text = 'Checks every 10 minutes; a log is imported once it has ended 30 minutes ago.';
    if (s.enabled && s.last_check) {
      text = `Last checked ${timeOfDay(new Date(s.last_check))}` +
             (s.last_queued && s.last_queued.length ? ` — queued ${s.last_queued.length} log(s).` : ' — nothing new.');
    }
    if (s.last_error) text = `Last check failed: ${s.last_error}`;
    autoStatus.textContent = text;
  }
  async function loadAuto() {
    try { renderAuto(await (await fetch('/wcl/auto-import')).json()); } catch (err) { /* ignore */ }
  }
  autoSwitch.addEventListener('change', async () => {
    const resp = await fetch('/wcl/auto-import', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ enabled: autoSwitch.checked }),
    });
    renderAuto(await resp.json());
  });

  // --- Live mode switch ---
  const liveRow = document.getElementById('wclLiveRow');
  const liveSwitch = document.getElementById('wclLive');
  const liveStatus = document.getElementById('wclLiveStatus');
  const liveBadge = document.getElementById('wclLiveBadge');
  const liveBar = document.getElementById('wclLiveBar');
  let liveOn = false;
  const hhmm = (iso) => timeOfDay(new Date(iso));
  function renderLive(s) {
    liveOn = !!s.enabled;
    liveSwitch.checked = liveOn;
    liveBadge.hidden = !liveOn;
    let text = "Imports tonight's new pulls every 20 seconds while a page is open (every minute otherwise). Turns off after an hour without a new pull.";
    if (liveOn) {
      text = s.code ? `Following “${s.title}”` : 'No log is being written to yet';
      if (s.last_check) text += ` — checked ${hhmm(s.last_check)}`;
      text += s.code ? `, last change ${hhmm(s.last_new_pull)}.` : '.';
      if (s.combat_log) text += ` Reading ${s.combat_log}: each Mythic pull is looked for as soon as it ends.`;
    }
    if (s.last_error) text = `Live check failed: ${s.last_error}`;
    if (s.others_live && s.others_live.length) text += ` Also live: ${s.others_live.join(', ')}.`;
    liveStatus.textContent = text;
    // Strip at the top of every page: "LIVE  Last sync 21:43 · 14 pulls"
    liveBar.hidden = !liveOn;
    if (liveOn) {
      const pulls = s.pulls == null ? '' : ` · <strong>${s.pulls}</strong> pull${s.pulls === 1 ? '' : 's'}`;
      const sync = s.last_sync ? `Last sync <strong>${hhmm(s.last_sync)}</strong>${pulls}` : 'Waiting for the first sync…';
      liveBar.innerHTML = `<span class="rr-live">LIVE</span><span>${sync}</span>` +
        (s.last_error ? `<span class="text-danger">${s.last_error.replace(/</g, '&lt;')}</span>` : '');
    }
  }
  async function loadLive() {
    try { renderLive(await (await fetch('/wcl/live')).json()); } catch (err) { /* ignore */ }
  }
  liveSwitch.addEventListener('change', async () => {
    const resp = await fetch('/wcl/live', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ enabled: liveSwitch.checked }),
    });
    renderLive(await resp.json());
  });

  toggle.addEventListener('show.bs.dropdown', () => load(false).then(() => {
    autoRow.hidden = liveRow.hidden = footer.hidden;   // only when the log list (i.e. signed in) is showing
    if (!autoRow.hidden) { loadAuto(); loadLive(); }
    if (!footer.hidden) loadPoints();
    updateMenu();
  }));

  // Auto-import and live mode start imports while you're on a page: look for queue activity now and
  // then (every 5 s in live mode, so a new pull shows up soon after it's imported).
  let ticks = 0;
  setInterval(() => {
    if (++ticks % 6 === 0) loadLive();
    if (polling || pollTimer || (!liveOn && ticks % 6)) return;
    poll().then(() => { if (progress.querySelector('.spinner-border')) startPolling(); });
  }, 5000);
  loadLive();
  refreshBtn.addEventListener('click', () => load(true));
  signOutBtn.addEventListener('click', async () => {
    await fetch('/auth/wcl/logout', { method: 'POST' });
    renderSignedOut();
  });
  body.addEventListener('change', updateImportButton);
  body.addEventListener('click', (e) => {
    const btn = e.target.closest('.wcl-update, .wcl-cancel');
    if (!btn) return;
    e.preventDefault();   // it sits inside the row's label: don't tick the box
    const item = btn.closest('label');
    if (btn.classList.contains('wcl-cancel')) cancelOne(item.dataset.code);
    else queue([{ code: item.dataset.code, title: item.dataset.title, update: true }]);
  });
  importBtn.addEventListener('click', importSelected);
  importMythicBtn.addEventListener('click', () => importKind('mythic'));
  importHeroicBtn.addEventListener('click', () => importKind('heroic'));
  cancelAllBtn.addEventListener('click', cancelAll);
  selectNewBtn.addEventListener('click', () => {
    checkboxes().forEach((c) => {
      if (!c.disabled) c.checked = c.closest('label').dataset.imported !== '1';
    });
    updateImportButton();
  });

  // Imports keep running while you browse: pick up progress on every page load.
  poll().then(() => { if (progress.querySelector('.spinner-border')) startPolling(); });
})();
