// Keeps the Tier / Raid night / Boss filters when moving between pages. The rr_* session
// keys always hold the last filters picked on any page; this carries them along:
//  - links to app pages get the session's filters added (a filter the link sets itself wins)
//  - a page brought back by Back/Forward reloads if the filters were changed elsewhere since
(function () {
  var PAGES = /^\/(dashboard|bosses|tools|mechanics|raiders\/\d+)?$/;
  var KEYS = { tier_id: 'rr_tier_id', night: 'rr_night', boss: 'rr_boss' };

  function withFilters(url, override) {
    Object.keys(KEYS).forEach(function (k) {
      var v = sessionStorage.getItem(KEYS[k]) || '';
      if (override) url.searchParams.delete(k);
      if (v && !url.searchParams.has(k)) url.searchParams.set(k, v);
    });
    return url;
  }

  function addFilters(e) {
    var a = e.target.closest && e.target.closest('a[href]');
    if (!a || a.target === '_blank') return;
    var url = new URL(a.href, location.href);
    if (url.origin !== location.origin || !PAGES.test(url.pathname)) return;
    a.href = withFilters(url, false).toString();
  }
  document.addEventListener('click', addFilters, true);
  document.addEventListener('auxclick', addFilters, true);

  window.addEventListener('pageshow', function (e) {
    if (!e.persisted || !PAGES.test(location.pathname)) return;
    var p = new URLSearchParams(location.search);
    var stale = Object.keys(KEYS).some(function (k) {
      var v = sessionStorage.getItem(KEYS[k]) || '';
      if (k === 'tier_id' && !v) return false;   // no saved tier = the page's default
      return (p.get(k) || '') !== v;
    });
    if (stale) location.replace(withFilters(new URL(location.href), true).toString());
  });
})();
