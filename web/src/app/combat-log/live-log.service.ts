import { Injectable, afterNextRender, inject, signal } from '@angular/core';
import { raidDifficultyName } from './combat-log-parser';
import { loadWowLogsDir, saveWowLogsDir } from './handles';
import { RaidSyncService } from './raid-sync.service';
import type { WorkerMessageIn, WorkerMessageOut } from './combat-log.worker';

/** A pull end the watcher read, ready to show. */
export interface DetectedEncounter {
  id: number;
  name: string;
  /** The raid difficulty's name ("Mythic"), or "Other" for a pull that isn't a raid difficulty. */
  difficulty: string;
  mythic: boolean;
  kill: boolean;
  fightMs: number;
  loggedAtText: string;
  latencyMs: number;
  backlog: boolean;
  file: string;
}

type Picker = (options?: { mode?: 'read' }) => Promise<FileSystemDirectoryHandle>;

/** The permission calls exist in Chromium but not in every TypeScript DOM lib, hence the optional methods. */
interface PermissionHandle {
  queryPermission?(descriptor: { mode: 'read' }): Promise<PermissionState>;
  requestPermission?(descriptor: { mode: 'read' }): Promise<PermissionState>;
}

/** How often the log is checked. */
const POLL_MS = 2000;
/** How many pull ends the page keeps. */
const KEPT_EVENTS = 200;

function picker(): Picker | undefined {
  return (globalThis as unknown as { showDirectoryPicker?: Picker }).showDirectoryPicker;
}

async function permissionNow(handle: FileSystemDirectoryHandle): Promise<PermissionState> {
  const query = (handle as unknown as PermissionHandle).queryPermission;
  return query ? query.call(handle, { mode: 'read' }) : 'prompt';
}

function isCancelled(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError';
}

function text(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

/** What to tell the officer when the folder picker fails, in their terms. */
export function folderErrorText(error: unknown): string {
  const message = text(error);
  if (/contains system files/i.test(message)) {
    // Chrome and Edge refuse folders under Program Files, where WoW's Logs folder usually is. A link (junction)
    // to it inside Documents can be picked instead and reads through to the same files.
    return (
      "Chrome and Edge won't open folders inside Program Files (they call them system files). " +
      'Make a link to the Logs folder in Documents and choose that link instead: in PowerShell, ' +
      'New-Item -ItemType Junction -Path "$env:USERPROFILE\\Documents\\RaidReviewWoWLogs" ' +
      '-Target "C:\\Program Files (x86)\\World of Warcraft\\_retail_\\Logs"'
    );
  }
  return message;
}

function clock(ms: number): string {
  return new Date(ms).toLocaleTimeString('en-GB');
}

/**
 * Live mode's local half: watch WoW's combat log on this PC (the officer who logs the raid).
 * The worker does the reading; this service owns the folder, its permission and what the page shows.
 */
@Injectable({ providedIn: 'root' })
export class LiveLogService {
  /** Only Chrome and Edge on a desktop can read local files. */
  readonly supported = picker() !== undefined;
  /** True in the installed app, where the folder permission is remembered between sessions. */
  readonly standalone = typeof matchMedia === 'function' && matchMedia('(display-mode: standalone)').matches;

  readonly folderName = signal<string | null>(null);
  readonly permission = signal<PermissionState | null>(null);
  readonly watching = signal(false);
  readonly status = signal('Not watching.');
  readonly file = signal<string | null>(null);
  readonly kilobytesPerSecond = signal<number | null>(null);
  readonly lastError = signal<string | null>(null);
  readonly events = signal<DetectedEncounter[]>([]);

  private dir: FileSystemDirectoryHandle | null = null;
  private worker: Worker | null = null;
  private readonly sync = inject(RaidSyncService);

  constructor() {
    afterNextRender(() => void this.restore());
  }

  /** Needs a click: the folder picker only opens from a user action. */
  async pickFolder(): Promise<void> {
    const show = picker();
    if (!show) {
      this.lastError.set('This browser cannot read local files. Use Chrome or Edge on a desktop.');
      return;
    }
    try {
      const dir = await show({ mode: 'read' });
      this.stop();
      this.dir = dir;
      this.folderName.set(dir.name);
      this.file.set(null);
      this.lastError.set(null);
      await saveWowLogsDir(dir);
      this.permission.set(await permissionNow(dir));
      this.start();
    } catch (error) {
      if (!isCancelled(error)) {
        this.lastError.set(folderErrorText(error));
      }
    }
  }

  /** Needs a click too: the browser only asks for permission from a user action. */
  async requestPermission(): Promise<void> {
    if (!this.dir) {
      return;
    }
    const request = (this.dir as unknown as PermissionHandle).requestPermission;
    if (!request) {
      return;
    }
    this.permission.set(await request.call(this.dir, { mode: 'read' }));
  }

  start(): void {
    if (!this.dir || this.worker) {
      return;
    }
    const worker = new Worker(new URL('./combat-log.worker', import.meta.url));
    worker.onmessage = (event: MessageEvent<WorkerMessageOut>) => this.onMessage(event.data);
    worker.onerror = (event) => this.lastError.set(event.message || 'The combat-log reader stopped unexpectedly.');
    this.worker = worker;
    this.watching.set(true);
    this.lastError.set(null);
    this.status.set('Starting…');
    const message: WorkerMessageIn = { type: 'start', dir: this.dir, pollMs: POLL_MS };
    worker.postMessage(message);
  }

  stop(): void {
    this.worker?.terminate();
    this.worker = null;
    this.watching.set(false);
    this.status.set('Not watching.');
    this.kilobytesPerSecond.set(null);
  }

  /** The folder picked last time; the watcher starts by itself when its permission is still granted. */
  private async restore(): Promise<void> {
    if (typeof indexedDB === 'undefined') {
      return;
    }
    try {
      const dir = await loadWowLogsDir();
      if (!dir) {
        return;
      }
      this.dir = dir;
      this.folderName.set(dir.name);
      const permission = await permissionNow(dir);
      this.permission.set(permission);
      if (permission === 'granted') {
        this.start();
      }
    } catch (error) {
      this.lastError.set(text(error));
    }
  }

  private onMessage(message: WorkerMessageOut): void {
    if (message.type === 'status') {
      this.status.set(
        message.error ? `Reading failed: ${message.error}` : `Watching (last check ${clock(message.checkedAt)})`,
      );
      if (message.file) {
        this.file.set(message.file);
      }
      this.kilobytesPerSecond.set(message.bytesPerSecond === null ? null : message.bytesPerSecond / 1024);
      return;
    }
    const encounter = message.encounter;
    const event: DetectedEncounter = {
      id: message.id,
      name: encounter.name,
      difficulty: raidDifficultyName(encounter.difficulty) ?? 'Other',
      mythic: message.mythic,
      kill: encounter.kill,
      fightMs: encounter.fightMs,
      loggedAtText: clock(encounter.loggedAtMs),
      latencyMs: message.latencyMs,
      backlog: message.backlog,
      file: message.file,
    };
    this.events.update((list) => [event, ...list].slice(0, KEPT_EVENTS));
    if (!message.backlog) {
      // a pull that just ended: Raid Review looks for it seconds later (it ignores the other difficulties)
      void this.sync.pullEnded({ difficulty: encounter.difficulty, name: encounter.name, kill: encounter.kill });
    }
  }
}
