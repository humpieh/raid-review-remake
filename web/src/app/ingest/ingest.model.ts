/** The Ingest page's data (app/routers/wcl.py). */

import type { ImportJob } from '../core/import-queue.service';

/** A log on the import queue, as ImportQueueService knows it: the page shows the same jobs the service does. */
export type { ImportJob };

export interface WclReport {
  code: string;
  title: string;
  start_time: number;
  zone: string | null;
  owner: string | null;
  guild: string | null;
  imported: boolean;
  /** The log's job as the site had it when the list was read; ImportQueueService has the queue as it is now. */
  job: ImportJob | null;
  /** What pulls the log holds, as the site knows them; null until they were read (app/services/log_kinds.py). */
  kinds?: LogKinds | null;
}

/** What pulls a log holds. `missing`: Warcraft Logs would not show the log when it was read. */
export interface LogKinds {
  mythic: boolean;
  heroic: boolean;
  lower: boolean;
  missing?: boolean;
}

export function isActive(job: ImportJob | null | undefined): boolean {
  return job?.status === 'queued' || job?.status === 'running';
}

/**
 * The two buttons' logs (owner, 2026-12-24): "Import Mythic logs" takes every log with a Mythic pull, "Import
 * Heroic logs" every log with a Heroic pull or one below it. A log with pulls of both kinds belongs to both: it is
 * imported whole, and on the site every pull is stored and counted under its own difficulty.
 */
export function needsMythicImport(report: WclReport): boolean {
  return !report.imported && !isActive(report.job) && report.kinds?.mythic === true && !report.kinds.missing;
}

export function needsHeroicImport(report: WclReport): boolean {
  return !report.imported && !isActive(report.job) && !!report.kinds && !report.kinds.missing
    && (report.kinds.heroic || report.kinds.lower);
}

/** What a log holds, for its row; '' when there is nothing to say. */
export function kindText(kinds: LogKinds | null | undefined): string {
  if (!kinds || kinds.missing) {
    return '';
  }
  if (kinds.mythic && kinds.heroic) {
    return kinds.lower ? 'Mythic, Heroic and lower pulls' : 'Mythic and Heroic pulls';
  }
  if (kinds.mythic) {
    return kinds.lower ? 'Mythic and lower pulls' : 'Mythic pulls';
  }
  if (kinds.heroic) {
    return kinds.lower ? 'Heroic and lower pulls' : 'Heroic pulls';
  }
  return kinds.lower ? 'Normal or Raid Finder pulls' : 'no boss pulls';
}

/** About three minutes a log, and no faster than Warcraft Logs' hourly allowance allows: about 18 logs an hour,
 * as measured on 2026-12-24. The "Are you sure?" of the two buttons says the result (owner: how many, roughly how long). */
export const MINUTES_A_LOG = 3;
export const LOGS_AN_HOUR = 18;

export function roughMinutes(logs: number): number {
  return Math.max(logs * MINUTES_A_LOG, Math.ceil((logs * 60) / LOGS_AN_HOUR));
}

/** How long, for the "Are you sure?" of the two buttons: "17 minutes", "2 hours 7 min". */
export function durationText(minutes: number): string {
  if (minutes < 60) {
    return `${minutes} minute${minutes === 1 ? '' : 's'}`;
  }
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return `${hours} hour${hours === 1 ? '' : 's'}${rest ? ` ${rest} min` : ''}`;
}

export interface ReportsData {
  signed_in: boolean;
  user?: string;
  guild?: string | null;
  guild_missing?: string | null;
  reports?: WclReport[];
  waiting_for_wcl?: string | null;
}

export interface LiveStatus {
  enabled: boolean;
  code?: string | null;
  title?: string | null;
  last_check?: string | null;
  last_new_pull?: string | null;
  last_sync?: string | null;
  pulls?: number | null;
  last_error?: string | null;
  combat_log?: string | null;
  others_live?: string[];
}

export interface AutoStatus {
  enabled: boolean;
  last_check?: string | null;
  last_queued?: string[];
  last_error?: string | null;
}

/** Warcraft Logs' own count of this hour's points (GET /wcl/points); the numbers are null while it is out of them. */
export interface PointsData {
  limit: number | null;
  spent: number | null;
  /** When the hour's points come back. */
  resets_at: string | null;
  /** Why there are no numbers, when Warcraft Logs did not answer. */
  error?: string;
}

/**
 * The line for Ingest (owner, 2026-12-25): "Warcraft Logs points: 78 of 1,000 used this hour · resets 01:30". The
 * clock is the page's (European time on a 24-hour clock).
 */
export function pointsText(points: PointsData | null | undefined, clock: (iso: string) => string): string {
  if (!points) {
    return '';
  }
  if (points.error) {
    return `Warcraft Logs points: not known right now (${points.error})`;
  }
  const resets = points.resets_at ? ` · resets ${clock(points.resets_at)}` : '';
  if (points.spent == null || points.limit == null) {
    return resets ? `Warcraft Logs points: none left this hour${resets}` : '';
  }
  // Warcraft Logs counts points with decimals (a request costs 1.35); a count of the hour is whole points.
  const count = (value: number): string => Math.round(value).toLocaleString('en-GB');
  return `Warcraft Logs points: ${count(points.spent)} of ${count(points.limit)} used this hour${resets}`;
}
