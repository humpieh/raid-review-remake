/*
 * Lists the text on a page that falls under WCAG 2.2 AA contrast: 4.5:1 for text, 3:1 for large text
 * (24px, or 18.66px bold and up). docs/development.md, "Text meets WCAG AA contrast", holds the rule.
 *
 * Usage: open a page of the site in a browser, paste this file into the console and read the table. Run it in
 * each theme (the sidebar's theme switch), on each page and on each tab. A control that is switched off is
 * exempt, and so is text that is only decorative.
 *
 * For every text node, and for the hint inside an empty field, it takes the colour the text is written in, walks up
 * through the backgrounds behind it
 * (each ancestor's colour and gradient, down to the page's own gradient) and computes the ratio against the
 * worst stop of that gradient: a number that passes here passes wherever on the gradient the text may sit.
 */
(() => {
  const parse = (colour) => {
    const inside = colour.slice(colour.indexOf('(') + 1, colour.indexOf(')'));
    const [r, g, b, a = 1] = inside.split(',').map(Number);
    return { r, g, b, a };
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

  // The page's own background: the colour of <html> and every stop of the gradient on <html> or <body>.
  const page = [];
  for (const element of [document.documentElement, document.body]) {
    const style = getComputedStyle(element);
    const colour = parse(style.backgroundColor);
    if (colour.a > 0) page.push(colour);
    for (const stop of stops(style.backgroundImage)) page.push({ ...stop, a: 1 });
  }

  const groups = new Map();
  const measure = (ink, element, size, weight, text) => {
    const layers = [];                                   // outermost first
    let opacity = 1;
    for (let e = element; e && e !== document.body; e = e.parentElement) {
      const style = getComputedStyle(e);
      opacity *= Number(style.opacity);
      const colour = parse(style.backgroundColor);
      if (colour.a > 0) layers.unshift(colour);
      const [first] = stops(style.backgroundImage);
      if (first) layers.unshift({ ...first, a: 1 });
    }
    const colour = { ...ink, a: ink.a * opacity };
    let worst = Infinity;
    let worstPair = null;
    for (const base of page) {
      let background = base;
      for (const layer of layers) background = over(layer, background);
      const ratio = contrast(over(colour, background), background);
      if (ratio < worst) {
        worst = ratio;
        worstPair = [hex(over(colour, background)), hex(background)];
      }
    }
    const need = size >= 24 || (size >= 18.66 && weight >= 700) ? 3 : 4.5;
    if (worst >= need) return;
    const key = `${worstPair.join('|')}|${size}|${weight}`;
    const group = groups.get(key) || {
      text, where: (typeof element.className === 'string' ? element.className.trim() : element.tagName).slice(0, 48),
      size: `${size}px`, weight: String(weight), colour: worstPair[0], on: worstPair[1], ratio: worst.toFixed(2), need: String(need), times: 0,
    };
    group.times += 1;
    groups.set(key, group);
  };

  for (const element of document.querySelectorAll('body *')) {
    if (!element.getClientRects().length || element.closest(':disabled, [aria-disabled="true"]')) continue;
    const style = getComputedStyle(element);
    if (style.visibility === 'hidden') continue;
    const size = parseFloat(style.fontSize);
    const weight = style.fontWeight === 'bold' ? 700 : Number(style.fontWeight) || 400;
    const tag = element.tagName.toLowerCase();
    if (tag === 'text' || tag === 'tspan') {             // a chart's labels
      const label = element.textContent.trim();
      if (label) measure(parse(style.fill), element, size, weight, label);
      continue;
    }
    for (const node of element.childNodes) {
      const text = node.textContent.trim();
      if (node.nodeType === Node.TEXT_NODE && text) measure(parse(style.color), element, size, weight, text);
    }
  }

  // The hint inside an empty field is text too, in a colour of its own.
  for (const element of document.querySelectorAll('input[placeholder], textarea[placeholder]')) {
    if (!element.getClientRects().length || element.closest(':disabled, [aria-disabled="true"]')) continue;
    const style = getComputedStyle(element);
    const size = parseFloat(style.fontSize);
    const weight = style.fontWeight === 'bold' ? 700 : Number(style.fontWeight) || 400;
    measure(parse(getComputedStyle(element, '::placeholder').color), element, size, weight, `placeholder: ${element.placeholder.trim()}`);
  }

  if (!groups.size) {
    console.log('Contrast: every text on this page meets WCAG AA.');
    return;
  }
  const rows = [...groups.values()].sort((a, b) => a.ratio - b.ratio);
  console.table(rows, ['ratio', 'need', 'size', 'weight', 'colour', 'on', 'times', 'where', 'text']);
  console.log(`Contrast: ${rows.length} kind(s) of text on this page fall under WCAG AA.`);
})();
