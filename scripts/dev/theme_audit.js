/*
 * Lists what is off the theme on a page. contrast_audit.js measures text against WCAG 2.2 AA; this adds the
 * owner's rules of 24 December 2026 (docs/development.md, "The light theme is Mist, with ink tables"):
 *
 *   - text under AA contrast (4.5:1, 3:1 for large text), as there, the hint inside an empty field included;
 *   - in the light theme, a class-coloured or parse-coloured name that does not stand on the ink: the class
 *     colours and Warcraft Logs' parse colours are exact in both themes, and in the light theme all thirteen show
 *     only on the ink (a table, the raider's header), so none may stand anywhere else;
 *   - in the light theme, a table that is not the ink;
 *   - a card, table, menu or field whose outline is under 3:1 against what is behind it, and a field whose
 *     outline is under 3:1 against the field itself;
 *   - a table header cell with no band behind it.
 *
 * Usage: open a page of the site in a browser, paste this file into the console and read the tables. Run it in
 * each theme (the sidebar's theme switch), on each page and tab of both interfaces (the Angular app at /live/
 * and the server-rendered pages), with the boss cards and the detail rows opened and the menus shown. It ends
 * with the page's surfaces (what is painted, and where), to be read once against the palette.
 *
 * For every text node it takes the colour the text is written in, walks up through the backgrounds behind it
 * (each ancestor's colour and gradient, down to the page's own gradient) and computes the ratio against the worst
 * stop of that gradient: a number that passes here passes wherever on the gradient the text may sit.
 *
 * Left alone on purpose: the raider's tiles in the light theme (lighter panels of the ink, the owner's choice),
 * an alert (it keeps the tint of its hue as its border, on both interfaces), a quiet button, a control that is
 * switched off, and text that is only decorative.
 */
(() => {
  const theme = document.documentElement.getAttribute('data-bs-theme') || 'light';
  const INK = { r: 35, g: 43, b: 55 };                                    // --rr-ink-table
  const CLASS = { c41e3a: 'Death Knight', a330c9: 'Demon Hunter', ff7c0a: 'Druid', '33937f': 'Evoker', aad372: 'Hunter',
    '3fc7eb': 'Mage', '00ff98': 'Monk', f48cba: 'Paladin', ffffff: 'Priest', fff468: 'Rogue', '0070dd': 'Shaman',
    '8788ee': 'Warlock', c69b6d: 'Warrior' };
  const PARSE = { e2bf55: 'gold', f08cbc: 'pink', f59a4a: 'orange', c48cff: 'purple', '6db4ff': 'blue', '78d478': 'green',
    b8b1a0: 'grey' };
  const BOXES = '.rr-card, .card, .rr-table-wrap, .table-responsive, .rr-hero, .rr-stat, .rr-empty, .rr-guild-toggle, ' +
    '.dropdown-menu, .modal-content, .rr-menu-btn, .rr-sidebar-close, .rr-mech-boss, .rr-boss, .rr-nav-imports, ' +
    '.rr-select, .rr-input, .form-select, .form-control, .rr-switch-track, .rr-cookie-card';
  const FIELDS = '.rr-select, .rr-input, .form-select, .form-control';

  const parse = (colour) => {
    if (colour.indexOf('color(srgb') === 0) {                 // a color-mix(): 0 to 1 per channel
      const p = colour.slice(10, -1).trim().split(/[\s/]+/);
      return { r: parseFloat(p[0]) * 255, g: parseFloat(p[1]) * 255, b: parseFloat(p[2]) * 255, a: p.length > 3 ? parseFloat(p[3]) : 1 };
    }
    if (colour === 'transparent') return { r: 0, g: 0, b: 0, a: 0 };
    const p = colour.slice(colour.indexOf('(') + 1, colour.indexOf(')')).split(/[\s,/]+/).filter(Boolean).map(Number);
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
  };
  const luminance = ({ r, g, b }) => {
    const channel = (v) => {
      v /= 255;
      return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
    };
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
  };
  const contrast = (a, b) => {
    const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x);
    return (high + 0.05) / (low + 0.05);
  };
  const over = (top, bottom) => {
    const mix = (t, b) => t * top.a + b * (1 - top.a);
    return { r: mix(top.r, bottom.r), g: mix(top.g, bottom.g), b: mix(top.b, bottom.b), a: 1 };
  };
  const stops = (image) => (image === 'none' ? [] : image.split('rgb').slice(1)
    .map((part) => parse(`rgb${part.slice(0, part.indexOf(')') + 1)}`)));
  const hex = ({ r, g, b }) => '#' + [r, g, b].map((v) => Math.round(v).toString(16).padStart(2, '0')).join('');

  // The page's own background: the colour of <html> and every stop of the gradient on <html> or <body>. Text is
  // measured against all of it. An edge is measured against the gradient alone ("under"): the gradient is fixed
  // and always covers the window, and the colour of <html> shows only while a page overscrolls.
  const page = [];
  const under = [];
  for (const element of [document.documentElement, document.body]) {
    const style = getComputedStyle(element);
    const colour = parse(style.backgroundColor);
    if (colour.a > 0) page.push(colour);
    if (colour.a > 0 && element === document.body) under.push(colour);
    for (const stop of stops(style.backgroundImage)) {
      page.push({ r: stop.r, g: stop.g, b: stop.b, a: 1 });
      under.push({ r: stop.r, g: stop.g, b: stop.b, a: 1 });
    }
  }
  if (!under.length) under.push(...page);
  // What is painted behind an element, outermost first, and the opacity it is shown at.
  const behind = (element) => {
    const layers = [];
    let opacity = 1;
    for (let e = element; e && e !== document.body; e = e.parentElement) {
      const style = getComputedStyle(e);
      opacity *= Number(style.opacity);
      const colour = parse(style.backgroundColor);
      if (!Number.isNaN(colour.r) && colour.a > 0) layers.unshift(colour);
      const [first] = stops(style.backgroundImage);
      if (first) layers.unshift({ r: first.r, g: first.g, b: first.b, a: 1 });
    }
    return { layers, opacity };
  };
  const grounds = ({ layers }, bases = page) => bases.map((base) => {
    let background = base;
    for (const layer of layers) background = over(layer, background);
    return background;
  });
  const label = (element) => {
    const names = (typeof element.className === 'string' ? element.className : '').trim().split(/\s+/).filter(Boolean);
    return element.tagName.toLowerCase() + (names.length ? '.' + names.slice(0, 2).join('.') : '');
  };
  const container = (element) => {
    const box = element.closest('.rr-table-wrap, .table-responsive, .rr-improve, .rr-hero, .rr-card, .card, ' +
      '.rr-sidebar, .rr-mobilebar, .rr-mech-boss, .rr-boss, .rr-empty, .rr-stat, .dropdown-menu, .modal-content');
    return box ? label(box) : 'page';
  };
  const fromInk = (ground) => Math.max(Math.abs(ground.r - INK.r), Math.abs(ground.g - INK.g), Math.abs(ground.b - INK.b));

  const findings = new Map();
  const add = (check, key, row) => {
    const group = findings.get(check + key);
    if (group) group.times += 1;
    else findings.set(check + key, Object.assign({ check, times: 1 }, row));
  };
  const text = (element) => {
    if (/^(text|tspan)$/.test(element.tagName.toLowerCase())) return element.textContent.trim();
    for (const node of element.childNodes) {
      if (node.nodeType === Node.TEXT_NODE && node.textContent.trim()) return node.textContent.trim();
    }
    return '';
  };
  const measure = (ink, element) => {
    // The lowest ratio over the page's grounds, with the pair that gives it.
    const { layers, opacity } = behind(element);
    let worst = Infinity;
    let pair = null;
    for (const background of grounds({ layers })) {
      const colour = over({ r: ink.r, g: ink.g, b: ink.b, a: ink.a * opacity }, background);
      const ratio = contrast(colour, background);
      if (ratio < worst) {
        worst = ratio;
        pair = [hex(colour), hex(background)];
      }
    }
    return { worst, pair };
  };

  for (const element of document.querySelectorAll('body *')) {
    const box = element.getBoundingClientRect();
    if (!box.width || !box.height) continue;
    if (element.closest(':disabled, [aria-disabled="true"], [hidden]')) continue;
    const style = getComputedStyle(element);
    if (style.visibility === 'hidden') continue;
    const colour = parse(style.color);
    if (Number.isNaN(colour.r)) continue;

    // A class colour is known by its class (the Priest's white is the colour of other text too).
    const name = hex(colour).slice(1);
    let kind = null;
    if (element.closest('[class*="cls-"]')) kind = `class: ${CLASS[name] || name}`;
    else if (element.closest('.rr-parse, [class*="pc-"], .rr-parse-chip')) kind = `parse: ${PARSE[name] || name}`;
    else if (CLASS[name] && name !== 'ffffff') kind = `class: ${CLASS[name]}`;

    const words = text(element);
    const where = `${container(element)} > ${label(element)}`;
    if (words) {
      const on = grounds(behind(element));
      const { worst, pair } = measure(colour, element);
      const size = parseFloat(style.fontSize);
      const weight = style.fontWeight === 'bold' ? 700 : Number(style.fontWeight) || 400;
      const need = size >= 24 || (size >= 18.66 && weight >= 700) ? 3 : 4.5;
      if (!kind && worst < need) {
        add('text under AA', [worst.toFixed(2), ...pair, size].join('|'),
          { measure: `${worst.toFixed(2)}:1, needs ${need}`, colour: pair[0], on: pair[1], where, text: words.slice(0, 40) });
      }
      if (kind && theme === 'light' && Math.max(...on.map(fromInk)) > 16) {
        add('class or parse colour off the ink', [kind, where].join('|'),
          { measure: kind, on: on.map(hex).join(' / '), where, text: words.slice(0, 24) });
      }
    }

    const own = parse(style.backgroundColor);
    if (own.a > 0.02 && box.width * box.height >= 2500) {
      add('surface', [where, style.backgroundColor].join('|'), { measure: style.backgroundColor, on: grounds(behind(element)).map(hex).join(' / '), where });
    }
    if (element.tagName.toLowerCase() === 'th' && own.a <= 0.02) {
      add('table header without a band', [container(element), label(element)].join('|'), { measure: style.backgroundColor, where });
    }
    if (element.matches(BOXES) && !(theme === 'light' && element.matches('.rr-hero .rr-stat'))) {
      const width = Math.max(parseFloat(style.borderTopWidth) || 0, parseFloat(style.borderLeftWidth) || 0);
      const line = parse(style.borderTopColor);
      const outside = grounds(behind(element.parentElement || element), under);
      let against = 0;
      let againstOwn = 0;
      let filled = 0;
      outside.forEach((background) => {
        if (width && !Number.isNaN(line.r) && line.a > 0) {
          const edge = over(line, background);
          against = Math.min(against || Infinity, contrast(edge, background));
          if (own.a > 0.02) againstOwn = Math.min(againstOwn || Infinity, contrast(edge, over(own, background)));
        }
        if (own.a > 0.5) filled = Math.min(filled || Infinity, contrast(over(own, background), background));
      });
      const edge = Math.max(against || 0, filled || 0);
      if (edge < 3) {
        add('outline under 3:1', [where, style.borderTopColor].join('|'),
          { measure: width ? `${(against || 0).toFixed(2)}:1` : 'no outline', colour: style.borderTopColor, on: outside.map(hex).join(' / '), where });
      }
      if (element.matches(FIELDS) && width && (againstOwn || 0) < 3) {
        add('field outline under 3:1 against the field', [where, style.borderTopColor].join('|'),
          { measure: `${(againstOwn || 0).toFixed(2)}:1`, colour: style.borderTopColor, on: style.backgroundColor, where });
      }
    }
  }

  // The hint inside an empty field is text too, in a colour of its own.
  for (const element of document.querySelectorAll('input[placeholder], textarea[placeholder]')) {
    if (!element.getClientRects().length || element.closest(':disabled, [aria-disabled="true"], [hidden]')) continue;
    const { worst, pair } = measure(parse(getComputedStyle(element, '::placeholder').color), element);
    if (worst < 4.5) {
      add('text under AA', ['placeholder', worst.toFixed(2)].join('|'),
        { measure: `${worst.toFixed(2)}:1, needs 4.5`, colour: pair[0], on: pair[1], where: `${container(element)} > ${label(element)}`, text: `placeholder: ${element.placeholder.trim().slice(0, 30)}` });
    }
  }

  // Every table, and the ground it stands on.
  const tables = [...document.querySelectorAll('table')].filter((table) => table.getClientRects().length)
    .map((table) => {
      const on = grounds(behind(table));
      return { where: `${container(table)} > ${label(table.parentElement)}`, on: on.map(hex).join(' / '), ink: Math.max(...on.map(fromInk)) <= 16 };
    });
  if (theme === 'light') {
    for (const table of tables.filter((t) => !t.ink)) {
      add('table not the ink', [table.where, table.on].join('|'), { measure: table.on, where: table.where });
    }
  }

  const rows = [...findings.values()].sort((a, b) => a.check.localeCompare(b.check));
  const columns = ['check', 'measure', 'colour', 'on', 'where', 'text', 'times'];
  const fail = (check) => rows.filter((row) => row.check === check);
  const problems = fail('text under AA').length + fail('class or parse colour off the ink').length +
    fail('table not the ink').length + fail('outline under 3:1').length +
    fail('field outline under 3:1 against the field').length + fail('table header without a band').length;
  const report = (check) => {
    const list = fail(check);
    if (list.length) console.table(list, columns);
    return list.length;
  };
  console.log(`Theme audit (${theme} theme) of ${location.pathname + location.hash}: ${tables.length} table(s), ` +
    `${problems} kind(s) off the theme.`);
  const count = (check) => console.log(`  ${check}: ${report(check)}`);
  count('text under AA');
  count('class or parse colour off the ink');
  if (theme === 'light') count('table not the ink');
  count('outline under 3:1');
  count('field outline under 3:1 against the field');
  count('table header without a band');
  console.log('  surfaces (read them once against the palette):');
  console.table(fail('surface').map(({ measure: fill, on, where }) => ({ fill, on, where })), ['fill', 'on', 'where']);
  return { theme, tables: tables.length, problems };
})();
