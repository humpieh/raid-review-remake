/** The Ingest page's data (app/routers/wcl.py). */

export interface ImportJob {
  code: string;
  title: string;
  status: 'queued' | 'running' | 'done' | 'failed';
  message: string;
  update: boolean;
  live: boolean;
  new_pulls: number;
  guild: string;
}

export interface WclReport {
  code: string;
  title: string;
  start_time: number;
  zone: string | null;
  owner: string | null;
  guild: string | null;
  imported: boolean;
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

export interface QueueRun {
  active: boolean;
  jobs: ImportJob[];
  waitingForWcl?: string | null;
  importedPulls?: number;
}
