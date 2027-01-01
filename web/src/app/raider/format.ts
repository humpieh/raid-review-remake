/**
 * The raider page's number formats, shared by its tabs: the Parses tab's chips and medians, and the Improve
 * tab's result (the analysis writes its numbers Python's way, app/services/improve.py).
 */

/**
 * The Warcraft Logs colour band of a parse, as the upstream raider page's `parse_class` gave it: 100 tan,
 * 99 and up pink, 95 and up orange, then purple, blue, green and grey from 75, 50, 25 and below.
 */
export function parseClass(parse: number): string {
  if (parse >= 100) {
    return 'rr-parse--gold';
  }
  if (parse >= 99) {
    return 'rr-parse--pink';
  }
  if (parse >= 95) {
    return 'rr-parse--orange';
  }
  if (parse >= 75) {
    return 'rr-parse--purple';
  }
  if (parse >= 50) {
    return 'rr-parse--blue';
  }
  if (parse >= 25) {
    return 'rr-parse--green';
  }
  return 'rr-parse--grey';
}

/** "1.2M", "45K", "1.5K": a damage or healing amount, as the server pages' short_num wrote it; "—" without one. */
export function shortNum(value: number | null | undefined): string {
  if (value == null) {
    return '—';
  }
  if (value >= 1_000_000) {
    return `${(value / 1_000_000).toFixed(1)}M`;
  }
  if (value >= 10_000) {
    return `${Math.round(value / 1_000)}K`;
  }
  if (value >= 1_000) {
    return `${(value / 1_000).toFixed(1)}K`;
  }
  return String(Math.round(value));
}

/** The median of values (the mean of the two middle ones over an even count); null without any. */
export function median(values: number[]): number | null {
  if (!values.length) {
    return null;
  }
  const sorted = [...values].sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
}

/**
 * A parse as a whole number, the way the Parses tab's Best and Median write it and the Improve tab's "Their
 * parse here" with them: a tie goes away from zero (2.5 is 3), as the server-rendered pages' round filter did.
 * Not Python's round, which the analysis's own numbers follow (pythonRound): it would say 2.
 */
export function wholeParse(value: number): number {
  return Number(value.toFixed(0));
}

/** Python's round(): a tie goes to the even neighbour (round(96.5) is 96, round(97.5) is 98). */
export function pythonRound(value: number): number {
  const floor = Math.floor(value);
  return value - floor === 0.5 ? (floor % 2 === 0 ? floor : floor + 1) : Math.round(value);
}

/**
 * A number as the analysis's format spec writes it in Python ("{:.0f}", "{:.1f}" or "{:,.0f}": fixed
 * decimals, a comma every three): the digits the server-rendered result showed. Both round a tie to even
 * where the tie is exact (96.5 is "96", 97.5 is "98") and follow the binary value elsewhere.
 */
export function fixed(value: number | null | undefined, spec: string): string {
  if (value == null || !Number.isFinite(value)) {
    return '—';
  }
  const match = /^\{:(,?)\.(\d)f\}$/.exec(spec);
  const decimals = match ? Number(match[2]) : 0;
  const text = decimals === 0 ? pythonRound(value).toFixed(0) : value.toFixed(decimals);
  if (!match?.[1]) {
    return text;
  }
  const [whole, fraction] = text.split('.');
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',') + (fraction ? `.${fraction}` : '');
}
