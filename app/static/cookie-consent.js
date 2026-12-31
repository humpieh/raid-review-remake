// A cookie-consent dialog, shown once per browser. Raid Review only uses necessary cookies (the sign-in,
// the guild and difficulty choice, the wipe limit and the Warcraft Logs sign-in); this records the choice
// so the question is not asked on every visit.
(function () {
  const KEY = 'rr-cookie-choice';
  const already = () => {
    try { return !!localStorage.getItem(KEY); } catch (e) { return false; }
  };
  if (already()) return;

  const style = document.createElement('style');
  // The dialog reads the theme's variables and is a card of the theme. The pages the server renders name that
  // surface and the ink --rr-surface and --rr-text (app/static/theme.css); the Angular app --rr-card-bg and
  // --rr-ink (web/src/styles.css). Each is read with the other as its fallback, so the dialog is of the theme on
  // either; without the second name the app fell back to the cream written here, in its dark theme too. The text
  // is 1rem, the size of the pages and of the app (owner, 2026-12-31).
  style.textContent = `
    .rr-cookie-consent{position:fixed;inset:0;z-index:2000;display:flex;align-items:center;justify-content:center;
      padding:1rem;background:rgba(0,0,0,.55);backdrop-filter:blur(2px)}
    .rr-cookie-card{max-width:34rem;width:100%;padding:1.1rem 1.2rem;border-radius:12px;
      background:var(--rr-surface,var(--rr-card-bg,#fffaf3));color:var(--rr-text,var(--rr-ink,#3f3510));
      box-shadow:0 18px 50px rgba(0,0,0,.35);border:1px solid var(--rr-edge,rgba(77,64,0,.18))}
    .rr-cookie-card h2{margin:0 0 .45rem;font-size:1.1rem}
    .rr-cookie-card p{margin:0 0 .9rem;font-size:1rem;line-height:1.45}
    .rr-cookie-actions{display:flex;flex-wrap:wrap;gap:.5rem;justify-content:flex-end}
    .rr-cookie-actions button{padding:.4rem .8rem;font:inherit;font-weight:600;border-radius:7px;cursor:pointer;
      border:1px solid transparent;background:var(--rr-btn-bg,rgba(77,64,0,.08));color:inherit}
    .rr-cookie-actions button[data-choice="all"]{background:var(--rr-accent-fill,#5865f2);border-color:var(--rr-accent-fill,#5865f2);color:#fff}
    .rr-cookie-actions button:hover{filter:brightness(.97)}
    @media (max-width:600px){.rr-cookie-card{padding:1rem}.rr-cookie-actions{justify-content:stretch}
      .rr-cookie-actions button{flex:1 1 auto}}
  `;
  document.head.appendChild(style);

  const overlay = document.createElement('div');
  overlay.className = 'rr-cookie-consent';
  overlay.innerHTML = `
    <div class="rr-cookie-card" role="dialog" aria-modal="true" aria-labelledby="rr-cookie-title">
      <h2 id="rr-cookie-title">Cookies on Raid Review</h2>
      <p>Raid Review uses only necessary cookies: to keep you signed in, remember your guild, difficulty and
        filters, and connect to Warcraft Logs. We do not use analytics or advertising cookies.</p>
      <div class="rr-cookie-actions">
        <button type="button" data-choice="necessary">Only necessary cookies</button>
        <button type="button" data-choice="all">Accept cookies</button>
      </div>
    </div>`;
  document.body.appendChild(overlay);

  const accept = (choice) => {
    try { localStorage.setItem(KEY, choice); } catch (e) { /* private mode: this visit only */ }
    document.cookie = 'rr_cookie_consent=' + choice + '; path=/; Max-Age=31536000; SameSite=Lax';
    overlay.remove();
  };
  overlay.querySelectorAll('button[data-choice]').forEach((button) => {
    button.addEventListener('click', () => accept(button.dataset.choice));
  });
  const primary = overlay.querySelector('button[data-choice="all"]');
  if (primary) primary.focus();
})();
