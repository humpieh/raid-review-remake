/** Sorting a table by its header, as the server-rendered pages' `js-sortable` tables do (app/static/page-common.js). */

export type SortValue = string | number | null | undefined;

/** Numbers by size, words alphabetically; what is missing counts as the smallest, so it sorts last on a click. */
export function compareValues(left: SortValue, right: SortValue): number {
  const a = left ?? -1;
  const b = right ?? -1;
  if (typeof a === 'number' && typeof b === 'number') {
    return a - b;
  }
  return String(a).localeCompare(String(b));
}

/** "1.2M", "340K", "2.7" and "12,345" as numbers for sorting; null for anything else ("—"). */
export function sizeOf(text: string | null | undefined): number | null {
  const match = /^([\d.,]+)\s*([KMB])?$/i.exec((text ?? '').trim());
  if (!match) {
    return null;
  }
  const scale: Record<string, number> = { k: 1e3, m: 1e6, b: 1e9 };
  return Number(match[1].replace(/,/g, '')) * (match[2] ? scale[match[2].toLowerCase()] : 1);
}
