/**
 * "Copy page" (the plan's Phase 4): what a page shows on screen, as tables an officer can paste into the guild's
 * channel, as evenly spaced text for Discord or as Markdown. The tables are read from the page as it stands, so
 * every filter, sort and open boss card is followed. Pure functions on a page's DOM; the sidebar's copy buttons
 * (shell/copy-page.component.ts) use them.
 */

export type Align = 'left' | 'center' | 'right';
export type CopyFormat = 'discord' | 'markdown';

export interface PageTable {
  /** Where the table stands: its boss card or block ("Ula'tek — Per raid night"); '' for the page's own table. */
  heading: string;
  columns: string[];
  aligns: Align[];
  rows: string[][];
}

export interface PageContent {
  title: string;
  /** The stat tiles above a table, a line each ("Pulls: 940"). */
  stats: string[];
  /** What the filter bar shows ("Raid night: Sun 20 Dec 2026"). */
  filters: string[];
  tables: PageTable[];
}

export interface CopyContext {
  guild: string | null;
  difficulty: string | null;
  /** When it was copied ("25 Dec 2026, 00:45"). */
  when: string;
}

/** The headings a table is read under: the title of its block, and of the card around it. */
const HEADINGS = 'h2, h3, h4, .rr-section-title, .rr-subtitle';
/** Elements whose content starts on a line of its own. */
const BLOCKS = new Set(['DIV', 'DL', 'DT', 'DD', 'FIELDSET', 'FIGCAPTION', 'FIGURE', 'LI', 'P', 'PRE', 'SECTION', 'TD', 'TR']);
const ARROWS = /[⇅↑↓]/g;

/** A node's text, one line per block in it, joined with a middle dot: "2,935" over "3.7 / pull" reads
 * "2,935 · 3.7 / pull". A role icon stands for its name; a button is something to press, not to read. */
export function textOf(node: Node | null): string {
  const lines: string[] = [];
  let line = '';
  const flush = (): void => {
    const text = line.replace(/\s+/g, ' ').trim();
    if (text) {
      lines.push(text);
    }
    line = '';
  };
  const walk = (current: Node | null): void => {
    if (!current) {
      return;
    }
    if (current.nodeType === 3) {
      line += current.textContent ?? '';
      return;
    }
    if (current.nodeType !== 1) {
      return;
    }
    const element = current as HTMLElement;
    if (element.classList.contains('rr-role')) {
      line += element.getAttribute('title') ?? '';
      return;
    }
    if (element.tagName === 'BUTTON' && !element.classList.contains('rr-sort')) {
      return; // something to press, not to read (a sort button holds a column's label)
    }
    if (element.tagName.toLowerCase() === 'svg') {
      return;
    }
    const block = element.tagName === 'BR' || BLOCKS.has(element.tagName) || element.classList.contains('rr-sub');
    if (block) {
      flush();
    }
    for (let child = element.firstChild; child; child = child.nextSibling) {
      walk(child);
    }
    if (block) {
      flush();
    }
  };
  walk(node);
  flush();
  return lines.join(' · ');
}

/** What a page shows: its title, stat tiles, the filter bar's picks, and every table on it. */
export function collectPage(root: ParentNode | null): PageContent {
  if (!root) {
    return { title: '', stats: [], filters: [], tables: [] };
  }
  return {
    title: textOf(root.querySelector('.rr-page-title')),
    stats: Array.from(root.querySelectorAll('.rr-stat')).map((tile) =>
      [
        `${textOf(tile.querySelector('.rr-stat-label'))}: ${textOf(tile.querySelector('.rr-stat-value'))}`,
        textOf(tile.querySelector('.rr-stat-sub')),
      ]
        .filter(Boolean)
        .join(' — '),
    ),
    filters: filtersOf(root),
    tables: Array.from(root.querySelectorAll<HTMLTableElement>('table.rr-table'))
      .filter((table) => !table.closest('td')) // a table inside a cell is part of that cell's story
      .map((table) => readTable(table, root)),
  };
}

function filtersOf(root: ParentNode): string[] {
  const picked = Array.from(root.querySelectorAll<HTMLElement>('.rr-filter')).map((filter) => {
    const select = filter.querySelector('select');
    const option = select ? (select.selectedOptions[0] ?? select.querySelector('option[selected]') ?? select.options[0]) : null;
    // The star marks the current tier on the page; in a copy the tier's name is enough.
    return option ? `${textOf(filter.querySelector('.rr-filter-label'))}: ${textOf(option).replace(/\s*★/g, '')}` : '';
  });
  const view = Array.from(root.querySelectorAll('.rr-filter-button--on')).map((button) => textOf(button));
  return [...picked, ...view].filter((line): line is string => Boolean(line));
}

function readTable(table: HTMLTableElement, root: ParentNode): PageTable {
  const header = Array.from(table.tHead?.rows[0]?.cells ?? []);
  return {
    heading: headingOf(table, root),
    columns: header.map((cell) => textOf(cell).replace(ARROWS, '').replace(/\s+/g, ' ').trim()),
    aligns: header.map(alignOf),
    rows: Array.from(table.tBodies)
      .flatMap((body) => Array.from(body.rows))
      .map((row) => Array.from(row.cells).map(textOf))
      .filter((cells) => cells.some(Boolean)),
  };
}

function alignOf(cell: Element): Align {
  if (cell.classList.contains('text-right')) {
    return 'right';
  }
  return cell.classList.contains('text-center') ? 'center' : 'left';
}

/** Where the table stands: the card it is in (the nearest box around it that names itself with an h2, "Ula'tek")
 * and the block it is in (the last heading above it whose box holds the table too, "Per raid night"). Nothing
 * when the table is the page's own. */
function headingOf(table: HTMLTableElement, root: ParentNode): string {
  if (table.closest('.rr-hidden')) {
    return 'Hidden raiders';
  }
  let card: ParentNode = root;
  let cardTitle = '';
  for (let scope = table.parentElement; scope && scope !== root; scope = scope.parentElement) {
    const title = scope.querySelector('h2');
    if (title && !table.contains(title)) {
      card = scope;
      cardTitle = textOf(title);
      break;
    }
  }
  const above = Array.from(card.querySelectorAll(HEADINGS)).filter(
    (heading) =>
      !table.contains(heading) &&
      // eslint-disable-next-line no-bitwise -- a flag of compareDocumentPosition
      Boolean(heading.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING),
  );
  const nearest = above[above.length - 1];
  const blockTitle = nearest?.parentElement?.contains(table) ? textOf(nearest) : '';
  return [cardTitle, blockTitle].filter(Boolean).join(' — ');
}

/** The first line: the site, the guild, the difficulty said by name, and the page. */
function headline(page: PageContent, context: CopyContext): string {
  return ['Raid Review', context.guild, context.difficulty, page.title].filter(Boolean).join(' · ');
}

function details(page: PageContent, context: CopyContext): string {
  return [...page.filters, context.when].filter(Boolean).join(' · ');
}

/** For a channel: the tables as evenly spaced text inside code blocks, which Discord and the like keep aligned. */
export function toDiscord(page: PageContent, context: CopyContext): string {
  const out = [headline(page, context)];
  const line = details(page, context);
  if (line) {
    out.push(line);
  }
  if (page.stats.length) {
    out.push(page.stats.join(' · '));
  }
  for (const table of page.tables) {
    out.push('');
    if (table.heading) {
      out.push(`**${table.heading}**`);
    }
    out.push('```', aligned(table), '```');
  }
  return out.join('\n');
}

export function toMarkdown(page: PageContent, context: CopyContext): string {
  const out = [`# ${headline(page, context)}`];
  const line = details(page, context);
  if (line) {
    out.push('', `_${line}_`);
  }
  if (page.stats.length) {
    out.push('', page.stats.join(' · '));
  }
  for (const table of page.tables) {
    if (table.heading) {
      out.push('', `## ${table.heading}`, '');
    } else if (page.tables.length > 1) {
      out.push('', `## ${page.title}`, '');
    } else {
      out.push('');
    }
    const cell = (text: string): string => text.replace(/\|/g, '\\|') || ' ';
    const mark = (align: Align): string => (align === 'right' ? ' ---: ' : align === 'center' ? ' :---: ' : ' --- ');
    out.push(`| ${table.columns.map(cell).join(' | ')} |`);
    out.push(`|${table.aligns.map(mark).join('|')}|`);
    for (const row of table.rows) {
      out.push(`| ${row.map(cell).join(' | ')} |`);
    }
  }
  return out.join('\n');
}

/** A table as evenly spaced text: each column as wide as its widest cell, numbers to the right. */
export function aligned(table: PageTable): string {
  if (!table.columns.length) {
    return table.rows.map((row) => row.join('  ')).join('\n');
  }
  const widths = table.columns.map((column, index) => Math.max(column.length, ...table.rows.map((row) => (row[index] ?? '').length)));
  const line = (cells: string[]): string =>
    widths
      .map((width, index) => place(cells[index] ?? '', width, table.aligns[index] ?? 'left'))
      .join('  ')
      .replace(/\s+$/, '');
  const bar = '-'.repeat(widths.reduce((sum, width) => sum + width, 0) + 2 * (widths.length - 1));
  return [line(table.columns), bar, ...table.rows.map(line)].join('\n');
}

function place(text: string, width: number, align: Align): string {
  const padding = ' '.repeat(Math.max(0, width - text.length));
  if (align === 'right') {
    return padding + text;
  }
  if (align === 'center') {
    const left = ' '.repeat(Math.floor(padding.length / 2));
    return left + text + padding.slice(left.length);
  }
  return text + padding;
}

/** When it was copied, the European way in Stockholm's time, as the site states every time. */
export function stockholmStamp(date: Date): string {
  return date.toLocaleString('en-GB', {
    timeZone: 'Europe/Stockholm',
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
}

/** Onto the clipboard: the browser's way, then the older one when it refuses (no permission, an older browser). */
export async function copyText(text: string, doc: Document): Promise<void> {
  const clipboard = doc.defaultView?.navigator?.clipboard;
  if (clipboard) {
    try {
      await clipboard.writeText(text);
      return;
    } catch {
      /* the older way below */
    }
  }
  const area = doc.createElement('textarea');
  area.value = text;
  area.setAttribute('readonly', '');
  area.style.position = 'fixed';
  area.style.opacity = '0';
  doc.body.appendChild(area);
  area.select();
  const copied = doc.execCommand('copy');
  area.remove();
  if (!copied) {
    throw new Error('the browser refused to copy');
  }
}
