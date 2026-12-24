// Shared UI: the light/dark theme switch (kept in localStorage, dark by default) and the mobile sidebar drawer.
(function () {
  const root = document.documentElement;
  const toggle = document.getElementById('themeToggle');
  // The same key as in _theme_head.html: a key of its own since dark became the default, on 24 December 2026.
  const THEME_KEY = 'rr-theme-v2';

  function dark() { return root.getAttribute('data-bs-theme') === 'dark'; }

  // The switch is on in the dark theme; its label, "Dark mode", stays the same in both.
  function renderThemeToggle() {
    if (!toggle) return;
    const isDark = dark();
    toggle.setAttribute('aria-checked', isDark ? 'true' : 'false');
    toggle.title = isDark ? 'Switch to light mode' : 'Switch to dark mode';
  }

  if (toggle) {
    renderThemeToggle();
    toggle.addEventListener('click', function () {
      const next = dark() ? 'light' : 'dark';
      root.setAttribute('data-bs-theme', next);
      try { localStorage.setItem(THEME_KEY, next); } catch (e) { /* private mode */ }
      renderThemeToggle();
    });
  }

  // On a phone or narrow window the sidebar becomes a drawer over the page.
  const body = document.body;
  const sidebar = document.getElementById('rrSidebar');
  const openBtn = document.getElementById('rrSidebarToggle');
  const closeBtn = document.getElementById('rrSidebarClose');
  const backdrop = document.getElementById('rrSidebarBackdrop');

  function setSidebar(open) {
    body.classList.toggle('rr-sidebar-open', open);
    if (openBtn) openBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (backdrop) backdrop.classList.toggle('rr-sidebar-backdrop-open', open);
  }

  if (sidebar && openBtn) {
    openBtn.addEventListener('click', function () {
      setSidebar(!body.classList.contains('rr-sidebar-open'));
    });
    if (closeBtn) closeBtn.addEventListener('click', function () { setSidebar(false); });
    if (backdrop) backdrop.addEventListener('click', function () { setSidebar(false); });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') setSidebar(false);
    });
    window.addEventListener('resize', function () {
      if (window.innerWidth > 900) setSidebar(false);
    });
    sidebar.querySelectorAll('a[href], button[type="submit"]').forEach(function (el) {
      if (el === openBtn || el === closeBtn) return;
      el.addEventListener('click', function () { setSidebar(false); });
    });
  }
})();
