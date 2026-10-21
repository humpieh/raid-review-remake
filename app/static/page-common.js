// Shared behaviour for pages built from collapsible boss cards (Mechanics, Bosses):
//  - Tier / Raid night / Boss filters that reload the page, remembered for the session
//    (same rr_* keys as the other pages). Load with data-base="/path".
//  - Caret flip on collapsible cards (.mech-boss).
//  - Click-to-sort on tables with class js-sortable (th.sortable[data-col], td[data-sort]).
(function () {
  var base = document.currentScript && document.currentScript.dataset.base;
  var tierFilter = document.getElementById('tierFilter');
  var nightFilter = document.getElementById('nightFilter');
  var bossFilter = document.getElementById('bossFilter');
  var clearBtn = document.getElementById('clearFiltersBtn');

  if (base && tierFilter) {
    var defaultTier = (tierFilter.querySelector('option[data-is-current]') || {}).value || '';
    var url = function (tier, night, boss) {
      var p = new URLSearchParams();
      if (tier) p.set('tier_id', tier);
      if (night) p.set('night', night);
      if (boss) p.set('boss', boss);
      return base + (p.toString() ? '?' + p : '');
    };
    var save = function (tier, night, boss) {
      sessionStorage.setItem('rr_tier_id', tier || '');
      sessionStorage.setItem('rr_night', night || '');
      sessionStorage.setItem('rr_boss', boss || '');
    };
    var go = function (tier, night, boss) { save(tier, night, boss); window.location = url(tier, night, boss); };

    tierFilter.addEventListener('change', function () { go(this.value, '', ''); });
    nightFilter.addEventListener('change', function () { go(tierFilter.value, this.value, ''); });
    bossFilter.addEventListener('change', function () { go(tierFilter.value, nightFilter.value, this.value); });
    if (clearBtn) clearBtn.addEventListener('click', function () { save('', '', ''); window.location = base; });

    // URL params win; otherwise restore the session's filters if they apply here.
    var params = new URLSearchParams(window.location.search);
    if (params.has('tier_id') || params.has('night') || params.has('boss')) {
      save(params.get('tier_id'), params.get('night'), params.get('boss'));
    } else {
      var t = sessionStorage.getItem('rr_tier_id') || '', n = sessionStorage.getItem('rr_night') || '',
          b = sessionStorage.getItem('rr_boss') || '';
      var known = function (sel, v) { return Array.prototype.some.call(sel.options, function (o) { return o.value === v; }); };
      if ((t && t !== tierFilter.value) || (n && known(nightFilter, n)) || (b && known(bossFilter, b))) {
        window.location = url(t || tierFilter.value, n, b);
        return;
      }
    }
    if (clearBtn) {
      clearBtn.style.display = (tierFilter.value !== defaultTier || nightFilter.value || bossFilter.value) ? '' : 'none';
    }
  }

  document.querySelectorAll('.mech-boss .collapse').forEach(function (body) {
    var caret = body.closest('.mech-boss').querySelector('.mech-caret');
    body.addEventListener('show.bs.collapse', function () { caret.textContent = '▾'; });
    body.addEventListener('hide.bs.collapse', function () { caret.textContent = '▸'; });
  });

  document.querySelectorAll('table.js-sortable').forEach(function (table) {
    var sortCol = null, sortAsc = true;
    table.querySelectorAll('th.sortable').forEach(function (th) {
      th.addEventListener('click', function () {
        var col = parseInt(th.dataset.col);
        sortAsc = !(sortCol === col && sortAsc);
        sortCol = col;
        table.dataset.sortCol = col;
        var tbody = table.tBodies[0];
        Array.from(tbody.rows).sort(function (a, b) {
          var va = a.cells[col].dataset.sort, vb = b.cells[col].dataset.sort;
          var na = parseFloat(va), nb = parseFloat(vb);
          var cmp = (!isNaN(na) && !isNaN(nb)) ? na - nb : String(va).localeCompare(String(vb));
          return sortAsc ? cmp : -cmp;
        }).forEach(function (r) { tbody.appendChild(r); });
        table.querySelectorAll('.sort-icon').forEach(function (el) { el.textContent = '⇅'; });
        th.querySelector('.sort-icon').textContent = sortAsc ? '↑' : '↓';
      });
    });
  });
})();
