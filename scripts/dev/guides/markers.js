/*
 * Places the guides' numbered circles on a capture (docs/guides.md, "Taking the pictures").
 *
 * With the preview's page open in the browser (dark theme, the window as wide as the scene's line in shots/ says),
 * run this file in the page's console, or through the browser tool's evaluate. Then, for each picture:
 *
 *   document.body.style.zoom = '1.5'            a close-up: 1.3 to 1.6 for a whole page, 2 for the sidebar alone
 *   __zoomToFit('.rr-table tbody tr:nth-child(2)')   or: the zoom at which that element's bottom still fits
 *   __cap({ crop: ['.rr-ingest-controls'], pad: 36, marks: [{ n: 1, sel: '.rr-signin h2', at: 'left' }] })
 *
 * It answers { crop, marks, zoom }: the box (the page's px at that zoom) and, for every mark, its place as a share
 * of that box, for the guide file's markers. The box, the zoom and the window's size go into the scene's line in
 * shots/, and capture_pictures.py takes the picture there.
 *
 * crop: the elements the box is grown around; from: a point to include (the page's corner [0, 0]); pad: CSS px
 * around them (12; padBottom: the same at the bottom, when it is to be less); right: the box's right edge, to widen it (1918 leaves out the scrollbar); rightEl: an element
 * whose right edge the box reaches; extraRight: px more on the right, room for the circles of a close-up;
 * frame: a box given as it is ([left, top, width, height]): the circles are counted against it.
 * marks: n, and what it points at: sel (or all and index for the n-th of many), text to measure an inline text,
 * and at: gutter (between the menu and the page), left, right, inright, above, below (dy in CSS px) or centre.
 */

window.__cap = function (spec) {
  const q = (s) => document.querySelector(s);
  const qa = (s) => [...document.querySelectorAll(s)];
  const z = parseFloat(document.body.style.zoom) || 1;
  const rect = (el) => el.getBoundingClientRect();
  let l = Infinity;
  let t = Infinity;
  let r = -Infinity;
  let b = -Infinity;
  for (const sel of spec.crop) {
    const el = q(sel);
    if (!el) {
      continue;
    }
    const x = rect(el);
    l = Math.min(l, x.left);
    t = Math.min(t, x.top);
    r = Math.max(r, x.right);
    b = Math.max(b, x.bottom);
  }
  if (spec.from) {
    l = Math.min(l, spec.from[0]);
    t = Math.min(t, spec.from[1]);
  }
  const pad = (spec.pad === undefined ? 12 : spec.pad) * z;
  const padBottom = (spec.padBottom === undefined ? pad : spec.padBottom) * z;
  l = Math.max(0, l - pad);
  t = Math.max(0, t - pad);
  r = Math.min(window.innerWidth, r + pad);
  b = Math.min(window.innerHeight, b + padBottom);
  if (spec.right) {
    r = Math.max(r, Math.min(window.innerWidth - 18, spec.right));
  }
  if (spec.rightEl && q(spec.rightEl)) {
    r = Math.max(r, rect(q(spec.rightEl)).right);
  }
  if (spec.extraRight) {
    r = Math.min(window.innerWidth, r + spec.extraRight);
  }
  if (spec.frame) {
    // A box given as it is: the circles are counted against it.
    l = spec.frame[0];
    t = spec.frame[1];
    r = l + spec.frame[2];
    b = t + spec.frame[3];
  }
  const crop = [Math.round(l), Math.round(t), Math.round(r - l), Math.round(b - t)];
  const marks = [];
  for (const m of spec.marks) {
    const el = m.all ? qa(m.all)[m.index || 0] : q(m.sel);
    if (!el) {
      marks.push({ n: m.n, missing: m.sel || m.all });
      continue;
    }
    let x = rect(el);
    if (m.text) {
      const range = document.createRange();
      range.selectNodeContents(el);
      x = range.getBoundingClientRect();
    }
    const dy = m.dy === undefined ? 22 : m.dy;
    let px;
    let py;
    if (m.at === 'gutter') {
      px = (rect(q('aside.rr-sidebar')).right + rect(q('.rr-content')).left) / 2;
      py = x.top + x.height / 2;
    } else if (m.at === 'left') {
      px = x.left - 20 * z;
      py = x.top + x.height / 2;
    } else if (m.at === 'right') {
      px = x.right + 20 * z;
      py = x.top + x.height / 2;
    } else if (m.at === 'inright') {
      px = x.right - 16 * z;
      py = x.top + x.height / 2;
    } else if (m.at === 'above') {
      px = x.left + x.width / 2;
      py = x.top - dy * z;
    } else if (m.at === 'below') {
      px = x.left + x.width / 2;
      py = x.bottom + dy * z;
    } else {
      px = x.left + x.width / 2;
      py = x.top + x.height / 2;
    }
    marks.push({
      n: m.n,
      x: +(((px - l) / (r - l)) * 100).toFixed(1),
      y: +(((py - t) / (b - t)) * 100).toFixed(1),
    });
  }
  return { crop, marks, zoom: z };
};

/** The zoom at which the element's bottom (and `extra` CSS px more) still fits the window's height, at most `max`. */
window.__zoomToFit = function (selector, extra, max) {
  const el = document.querySelector(selector);
  const need = el.getBoundingClientRect().bottom / (parseFloat(document.body.style.zoom) || 1) + (extra || 40);
  const z = Math.max(1, Math.min(max || 1.7, Math.floor(((window.innerHeight - 30) / need) * 100) / 100));
  document.body.style.zoom = String(z);
  window.scrollTo(0, 0);
  return z;
};
