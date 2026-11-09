// Page reference widget (bottom-left): copies a precise description of the current
// page — or of one element on it — to paste into a feature request.
//
// Labels come from: <body data-page="..."> (set per template), the active tab,
// filter dropdowns, an open modal/accordion, and the picked element's surroundings
// (tab, card, table row/column). Add data-ui="name" to any element to give it (and
// everything inside it) an explicit label that shows up in picks.
(function () {
  const clean = (s, max = 60) => {
    s = (s || '').replace(/\s+/g, ' ').trim();
    return s.length > max ? s.slice(0, max - 1) + '…' : s;
  };

  function pageContext() {
    const lines = [];
    const page = document.body.dataset.page || 'unknown';
    const heading = clean(document.querySelector('.rr-page-title')?.textContent);
    lines.push(`Raid Review page: ${page}${heading ? ` ("${heading}")` : ''}`);
    if (document.body.dataset.guild) lines.push(`Guild: ${document.body.dataset.guild}`);
    lines.push(`URL: ${location.pathname}${location.search}`);

    const tab = document.querySelector('.nav-tabs .nav-link.active, .nav-pills .nav-link.active');
    if (tab) lines.push(`Tab: ${clean(tab.textContent)}`);

    const filters = [['tierFilter', 'Tier'], ['nightFilter', 'Raid night'], ['bossFilter', 'Boss'], ['deathFilter', 'Wipe at']]
      .map(([id, label]) => {
        const sel = document.getElementById(id);
        return sel ? `${label} = ${clean(sel.options[sel.selectedIndex]?.textContent) || '(none)'}` : null;
      })
      .filter(Boolean);
    if (filters.length) lines.push(`Filters: ${filters.join(' · ')}`);

    const modal = document.querySelector('.modal.show');
    if (modal) lines.push(`Open dialog: "${clean(modal.querySelector('.modal-title')?.textContent) || modal.id}" (#${modal.id})`);

    const sections = [...document.querySelectorAll('.accordion-collapse.show')]
      .map((c) => clean(c.closest('.accordion-item')?.querySelector('.accordion-button')?.textContent))
      .filter(Boolean);
    if (sections.length) lines.push(`Expanded sections: ${sections.join(', ')}`);
    return lines;
  }

  function describeElement(el) {
    const parts = [];
    let node = el;
    const seen = new Set();
    while (node && node !== document.body) {
      let part = null;
      if (node.dataset?.ui) part = `[${node.dataset.ui}]`;
      else if (node.classList?.contains('modal')) part = `dialog "${clean(node.querySelector('.modal-title')?.textContent) || node.id}"`;
      else if (node.classList?.contains('tab-pane') && node.id) {
        const btn = document.querySelector(`[data-bs-target="#${node.id}"]`);
        part = `tab "${clean(btn?.textContent) || node.id}"`;
      } else if (node.classList?.contains('card')) {
        const head = node.querySelector(':scope > .card-header');
        if (head) part = `card "${clean(head.textContent, 40)}"`;
      } else if (node.classList?.contains('accordion-item')) {
        part = `section "${clean(node.querySelector('.accordion-button')?.textContent, 40)}"`;
      } else if (node.tagName === 'TABLE') {
        part = 'table';
      } else if (node.tagName === 'TR' && node.closest('tbody')) {
        const first = clean(node.cells[0]?.textContent, 40);
        if (first) part = `row "${first}"`;
      } else if ((node.tagName === 'TD' || node.tagName === 'TH') && node.closest('table')) {
        const table = node.closest('table');
        const th = table.tHead?.rows[0]?.cells[node.cellIndex];
        const col = clean(th?.textContent, 40);
        if (col) part = `column "${col}"`;
      } else if (node.tagName === 'NAV') {
        part = 'navbar';
      }
      if (part && !seen.has(part)) { parts.unshift(part); seen.add(part); }
      node = node.parentElement;
    }
    const tag = { A: 'link', BUTTON: 'button', SELECT: 'dropdown', INPUT: 'input', TEXTAREA: 'text box',
                  IMG: 'image', SPAN: 'text', TD: 'cell', TH: 'header cell', LABEL: 'label' }[el.tagName]
                || el.tagName.toLowerCase();
    const text = clean(el.tagName === 'IMG' ? el.alt : (el.value && el.tagName !== 'BUTTON' ? el.value : el.textContent), 50);
    parts.push(text ? `${tag} "${text}"` : tag);
    return parts.join(' › ');
  }

  window.__pageRef = { pageContext, describeElement };   // for debugging / tests

  async function copy(text) {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const ta = Object.assign(document.createElement('textarea'), { value: text });
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      ta.remove();
    }
  }

  // ---- UI ----
  const box = document.createElement('div');
  box.id = 'pageRef';
  box.innerHTML = `
    <button type="button" class="btn btn-sm rr-btn-ghost flex-fill" data-act="page" title="Copy a reference to this page (tab, filters, open dialog)">⧉ Copy page</button>
    <button type="button" class="btn btn-sm rr-btn-ghost flex-fill" data-act="pick" title="Then click any element to copy a reference to it (Esc cancels)">⌖ Pick</button>
    <span class="small w-100" data-role="status"></span>`;
  // Sits in the sidebar's bottom corner (see .rr-sidebar padding in theme.css).
  Object.assign(box.style, {
    position: 'fixed', left: '10px', bottom: '12px', width: '216px', zIndex: 2000,
    display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '6px', opacity: '0.8',
  });
  box.addEventListener('mouseenter', () => { box.style.opacity = '1'; });
  box.addEventListener('mouseleave', () => { if (!picking) box.style.opacity = '0.75'; });
  document.body.appendChild(box);
  const status = box.querySelector('[data-role="status"]');

  const highlight = document.createElement('div');
  Object.assign(highlight.style, {
    position: 'fixed', pointerEvents: 'none', zIndex: 1999, border: '2px solid #0d6efd',
    background: 'rgba(13,110,253,.08)', borderRadius: '3px', display: 'none',
  });
  document.body.appendChild(highlight);

  let statusTimer;
  function flashStatus(msg, cls = 'text-success') {
    status.className = `small w-100 fw-semibold ${cls}`;
    status.textContent = msg;
    clearTimeout(statusTimer);
    statusTimer = setTimeout(() => { status.textContent = ''; }, 2500);
  }

  let picking = false;
  function setPicking(on) {
    picking = on;
    document.body.style.cursor = on ? 'crosshair' : '';
    highlight.style.display = 'none';
    box.querySelector('[data-act="pick"]').classList.toggle('active', on);
    if (on) { status.className = 'small w-100 text-primary fw-semibold'; status.textContent = 'Click an element… (Esc to cancel)'; }
    else if (status.textContent.startsWith('Click')) status.textContent = '';
  }

  box.addEventListener('click', async (e) => {
    const act = e.target.closest('button')?.dataset.act;
    if (act === 'page') {
      setPicking(false);
      await copy(pageContext().join('\n'));
      flashStatus('Page reference copied');
    } else if (act === 'pick') {
      setPicking(!picking);
    }
  });

  document.addEventListener('mousemove', (e) => {
    if (!picking || box.contains(e.target)) { highlight.style.display = 'none'; return; }
    const r = e.target.getBoundingClientRect();
    Object.assign(highlight.style, { display: 'block', left: `${r.left}px`, top: `${r.top}px`,
                                     width: `${r.width}px`, height: `${r.height}px` });
  }, true);

  // Swallow mousedown too while picking, so selects/dropdowns don't open.
  document.addEventListener('mousedown', (e) => {
    if (picking && !box.contains(e.target)) { e.preventDefault(); e.stopPropagation(); }
  }, true);

  document.addEventListener('click', async (e) => {
    if (!picking || box.contains(e.target)) return;
    e.preventDefault();
    e.stopPropagation();
    setPicking(false);
    await copy([...pageContext(), `Element: ${describeElement(e.target)}`].join('\n'));
    flashStatus('Element reference copied');
  }, true);

  document.addEventListener('keydown', (e) => {
    if (picking && e.key === 'Escape') setPicking(false);
  });
})();
