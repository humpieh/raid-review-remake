/**
 * Reads WoW's combat log as it is written, from the folder the officer picked, and reports every pull end.
 *
 * Runs as a Web Worker so the check isn't slowed down when the app's window is minimized. The reading
 * state (which file, from where, the unfinished line) lives in CombatLogTail; this file only touches files.
 */
import { MYTHIC_RAID } from './combat-log-parser';
import { CombatLogTail } from './combat-log-tail';
import type { EncounterEnd } from './combat-log-parser';

export interface StartMessage {
  type: 'start';
  dir: FileSystemDirectoryHandle;
  pollMs: number;
}

export interface StopMessage {
  type: 'stop';
}

export type WorkerMessageIn = StartMessage | StopMessage;

export type WorkerMessageOut =
  | {
      type: 'status';
      /** The file being read, once one was found. */
      file: string | null;
      /** How fast the log grew over the last check, or null when it didn't. */
      bytesPerSecond: number | null;
      error: string | null;
      checkedAt: number;
    }
  | {
      type: 'encounter_end';
      id: number;
      encounter: EncounterEnd;
      mythic: boolean;
      detectedAt: number;
      /** How long after WoW wrote the line it was read. */
      latencyMs: number;
      /** True for a line that was already old when read (a file read from its start), so the latency is meaningless. */
      backlog: boolean;
      file: string;
    };

interface WorkerScope {
  onmessage: ((event: MessageEvent<WorkerMessageIn>) => void) | null;
  postMessage(message: WorkerMessageOut): void;
}

const scope = self as unknown as WorkerScope;

const LOG_FILE = /^WoWCombatLog.*\.txt$/i;
/** Never read more than this at once (e.g. after the PC slept). */
const READ_MAX = 64 * 1024 * 1024;
/** A line older than this when read counts as backlog. */
const BACKLOG_MS = 60_000;

let dir: FileSystemDirectoryHandle | null = null;
let tail = new CombatLogTail();
let pollMs = 2000;
let timer: ReturnType<typeof setTimeout> | null = null;
let stopped = true;
/** The file read last time, for the status. */
let lastName: string | null = null;
let lastCheckAt = 0;
let eventId = 0;

async function newestLog(
  d: FileSystemDirectoryHandle,
): Promise<{ name: string; file: File } | null> {
  let best: { name: string; file: File } | null = null;
  // Iterating a folder yields [name, handle] pairs, but needs the async-iterable typings not every
  // TypeScript DOM lib includes, hence the cast.
  for await (const [name, handle] of d as unknown as AsyncIterable<[string, FileSystemHandle]>) {
    if (handle.kind !== 'file' || !LOG_FILE.test(name)) {
      continue;
    }
    const file = await (handle as FileSystemFileHandle).getFile();
    const isNewer =
      best === null ||
      file.lastModified > best.file.lastModified ||
      (file.lastModified === best.file.lastModified && name > best.name);
    if (isNewer) {
      best = { name, file };
    }
  }
  return best;
}

async function check(): Promise<void> {
  if (stopped || !dir) {
    return;
  }
  const startedAt = Date.now();
  const checkedAt = startedAt;
  let error: string | null = null;
  let bytesPerSecond: number | null = null;
  try {
    const newest = await newestLog(dir);
    if (newest) {
      lastName = newest.name;
      const from = tail.startFile(newest.name, newest.file.size);
      if (newest.file.size > from) {
        const bytes = Math.min(newest.file.size - from, READ_MAX);
        const chunk = await newest.file.slice(from, from + bytes).arrayBuffer();
        const pullEnds = tail.push(new Uint8Array(chunk), newest.name);
        const detectedAt = Date.now();
        for (const { encounter, file } of pullEnds) {
          const latencyMs = detectedAt - encounter.loggedAtMs;
          scope.postMessage({
            type: 'encounter_end',
            id: ++eventId,
            encounter,
            mythic: encounter.difficulty === MYTHIC_RAID,
            detectedAt,
            latencyMs,
            backlog: latencyMs > BACKLOG_MS,
            file,
          });
        }
        if (lastCheckAt && checkedAt > lastCheckAt) {
          bytesPerSecond = (bytes / (checkedAt - lastCheckAt)) * 1000;
        }
      }
    }
  } catch (e) {
    error = e instanceof Error ? e.message : String(e);
  }
  lastCheckAt = checkedAt;
  scope.postMessage({ type: 'status', file: lastName, bytesPerSecond, error, checkedAt });
  if (!stopped) {
    // Keep the checks pollMs apart whatever the reading took.
    timer = setTimeout(() => void check(), Math.max(0, pollMs - (Date.now() - startedAt)));
  }
}

scope.onmessage = (event) => {
  const message = event.data;
  if (message.type === 'start') {
    if (timer) {
      clearTimeout(timer);
    }
    dir = message.dir;
    tail = new CombatLogTail();
    pollMs = message.pollMs;
    lastName = null;
    lastCheckAt = 0;
    stopped = false;
    void check();
  } else {
    stopped = true;
    if (timer) {
      clearTimeout(timer);
      timer = null;
    }
  }
};
