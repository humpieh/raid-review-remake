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
