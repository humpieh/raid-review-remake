import { Injectable, signal } from '@angular/core';
import { TRACKED_RAID_DIFFICULTIES } from './combat-log-parser';

/** A pull as the combat log ended it. */
export interface EndedPull {
  /** WoW's combat-log difficulty id. */
  difficulty: number;
  name: string;
  kill: boolean;
}

/** What Raid Review answers when asked to run its import queue (app/routers/wcl.py). */
export interface QueueAnswer {
  /** Something is still queued or running. */
  active: boolean;
  /** The pulls this request's work brought in. */
  importedPulls?: number;
  /** When Warcraft Logs allows requests again, while it is limiting them. */
  waitingForWcl?: string | null;
}

/** Raid Review answered, but not with a yes. */
export class RaidSyncRefused extends Error {
  constructor(readonly status: number) {
    super(`Raid Review answered ${status}.`);
  }
}

export function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/** "18:30": a 24-hour clock whatever the browser's settings. */
function timeOfDay(iso: string): string {
  const d = new Date(iso);
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

function reason(error: unknown): string {
  if (error instanceof RaidSyncRefused) {
    return error.status === 403
      ? 'Raid Review is not open to this browser yet: open it once with the access key.'
      : `Raid Review answered ${error.status}.`;
  }
  return error instanceof Error ? error.message : String(error);
}

/**
 * The hosted Raid Review's other half, for the officer whose combat log is watched: the moment a Heroic or
 * Mythic pull ends, tell Raid Review (it looks for the pull on Warcraft Logs seconds later), then ask it to
 * run its import queue at the moments it names, until the pull is in. Raid Review is this page's own site.
 */
@Injectable({ providedIn: 'root' })
export class RaidSyncService {
  /** What became of the last pull that ended, in a sentence. */
  readonly status = signal<string | null>(null);
  /** Replaced in tests. */
  protected request: typeof fetch = (input, init) => globalThis.fetch(input, init);
  protected pause: (ms: number) => Promise<void> = sleep;
  private busy = false;

  /** A pull just ended (not an older line read when watching started). */
  async pullEnded(pull: EndedPull): Promise<void> {
    if (!TRACKED_RAID_DIFFICULTIES.includes(pull.difficulty)) {
      return;
    }
    let answer: { ok?: boolean; live?: string[]; retry_in?: number[]; detail?: string };
    try {
      answer = await this.post('/wcl/live/pull-ended', pull);
    } catch (error) {
      this.status.set(reason(error));
      return;
    }
    if (!answer.ok) {
      this.status.set(answer.detail ?? 'Raid Review does not follow that pull.');
      return;
    }
    if (!answer.live?.length) {
      this.status.set('Raid Review is not following the raid: switch live mode on (Ingest menu).');
      return;
    }
    this.status.set('Pull ended: looking for it on Warcraft Logs…');
    void this.drive(answer.retry_in ?? []);
  }

  /** Asks Raid Review to run its queue at each moment after the pull, until the pull is in. */
  protected async drive(retryIn: number[]): Promise<void> {
    if (this.busy) {
      return; // an earlier pull's asking is under way: its next moments look for this pull too
    }
    this.busy = true;
    const ended = Date.now();
    try {
      for (const seconds of retryIn) {
        await this.pause(Math.max(0, ended + seconds * 1000 - Date.now()));
        let queue = await this.post<QueueAnswer>('/wcl/import/run', {});
        if (queue.waitingForWcl) {
          this.status.set(
            `Warcraft Logs is limiting requests until ${timeOfDay(queue.waitingForWcl)}; Raid Review goes on then.`,
          );
          return;
        }
        if ((queue.importedPulls ?? 0) > 0) {
          while (queue.active) {
            queue = await this.post<QueueAnswer>('/wcl/import/run', {});
          }
          this.status.set('Imported.');
          return;
        }
      }
      this.status.set(
        'Warcraft Logs does not have the pull yet. Raid Review looks again at its next minute.',
      );
    } catch (error) {
      this.status.set(reason(error));
    } finally {
      this.busy = false;
    }
  }

  protected async post<T>(url: string, body: unknown): Promise<T> {
    const response = await this.request(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    if (!response.ok) {
      throw new RaidSyncRefused(response.status);
    }
    return (await response.json()) as T;
  }
}
