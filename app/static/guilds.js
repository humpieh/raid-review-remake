// Guild dropdown (sidebar, app/routers/guilds.py): every page shows the picked guild's own database.
// Switching clears the Tier / Raid night / Boss filters (ids differ per guild) and reloads the page,
// or opens the Dashboard from a raider page (raider ids are per guild too).
(function () {
  const post = async (url, body) => {
    const resp = await fetch(url, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);
    return data;
  };
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) =>
    ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function reopen() {
    ['rr_tier_id', 'rr_night', 'rr_boss'].forEach((k) => { try { sessionStorage.removeItem(k); } catch (e) { /* ignore */ } });
    location.href = /^\/(dashboard|bosses|tools|mechanics)$/.test(location.pathname) ? location.pathname : '/dashboard';
  }

  document.querySelectorAll('.js-guild').forEach((btn) => btn.addEventListener('click', async () => {
    if (btn.classList.contains('active')) return;
    try { await post('/guilds/select', { id: btn.dataset.guild }); reopen(); } catch (err) { alert(err.message); }
  }));

  // Difficulty switch (sidebar, app/routers/view.py): Heroic or Mythic pulls on every page, kept in the
  // session like the guild. The Tier / Raid night / Boss filters are left as they are: the raids and bosses
  // are the same on both.
  document.querySelectorAll('.js-difficulty').forEach((btn) => btn.addEventListener('click', async () => {
    if (btn.classList.contains('btn-primary')) return;
    try { await post('/view/difficulty', { difficulty: Number(btn.dataset.difficulty) }); location.reload(); }
    catch (err) { alert(err.message); }
  }));

  const addForm = document.getElementById('guildAddForm');
  addForm?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn = document.getElementById('guildAddBtn');
    const error = document.getElementById('guildAddError');
    btn.disabled = true;
    error.textContent = '';
    btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Reading the log…';
    try {
      await post('/guilds/add', { url: document.getElementById('guildAddUrl').value });
      reopen();
    } catch (err) {
      error.textContent = err.message;
      btn.disabled = false;
      btn.textContent = 'Add guild';
    }
  });
  document.getElementById('guildAddModal')?.addEventListener('shown.bs.modal', () => document.getElementById('guildAddUrl').focus());

  document.getElementById('guildLabelBtn')?.addEventListener('click', async () => {
    const current = document.body.dataset.guild || '';
    const label = prompt('Name shown in the guild dropdown (empty = the guild name):', current);
    if (label === null) return;
    try { await post('/guilds/label', { label }); location.reload(); } catch (err) { alert(err.message); }
  });

  const del = document.getElementById('guildDeleteBtn');
  del?.addEventListener('click', async () => {
    const name = document.body.dataset.guild;
    if (!confirm(`Delete ${name} and all its imported data? This can't be undone.`)) return;
    try { await post(`/guilds/${encodeURIComponent(del.dataset.guild)}/delete`); reopen(); } catch (err) { alert(err.message); }
  });

  // Character renames (per guild)
  const list = document.getElementById('guildRenamesList');
  const renameError = document.getElementById('guildRenameError');
  function renderRenames(data) {
    list.innerHTML = data.renames.length
      ? data.renames.map((r) => `<tr><td>${esc(r.old_name)}</td><td class="text-muted">→</td><td class="fw-semibold">${esc(r.new_name)}</td>
          <td class="text-end"><button type="button" class="btn btn-sm btn-link text-danger p-0 js-unrename" data-old="${esc(r.old_name)}"
          title="Forget this rename (data already moved stays under the new name)">Remove</button></td></tr>`).join('')
      : '<tr><td class="text-muted small">No renames.</td></tr>';
  }
  document.getElementById('guildRenamesModal')?.addEventListener('show.bs.modal', async () => {
    renameError.textContent = '';
    try { renderRenames(await (await fetch('/guilds/renames')).json()); } catch (err) { renameError.textContent = err.message; }
  });
  document.getElementById('guildRenameForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    renameError.textContent = '';
    const oldBox = document.getElementById('guildRenameOld');
    const newBox = document.getElementById('guildRenameNew');
    try {
      renderRenames(await post('/guilds/renames', { old_name: oldBox.value, new_name: newBox.value }));
      oldBox.value = newBox.value = '';
    } catch (err) { renameError.textContent = err.message; }
  });
  list?.addEventListener('click', async (e) => {
    const btn = e.target.closest('.js-unrename');
    if (!btn) return;
    try { renderRenames(await post('/guilds/renames/remove', { old_name: btn.dataset.old })); } catch (err) { renameError.textContent = err.message; }
  });
})();
