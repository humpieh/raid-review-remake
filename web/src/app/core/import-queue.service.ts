import { DestroyRef, Injectable, InjectionToken, type Signal, computed, inject, signal } from '@angular/core';
import { ApiError, ApiService, toApiError } from './api';

export type ImportJobStatus = 'queued' | 'running' | 'done' | 'failed';

/**
 * One log on the import queue, as the site tells of it (app/services/import_queue.py): a job is a whole log.
 * `guild` is the id of the guild it is imported for: the queue holds every guild's jobs.
 */
export interface ImportJob {
  code: string;
  title: string;
  status: ImportJobStatus;
  /** The site's word on how it went: why a failed one failed. */
  message: string;
  /** The log was imported before: the job brings in the pulls added since. */
  update: boolean;
  /** Live mode queued it. */
  live: boolean;
  new_pulls: number;
  guild: string;
  /** The site doesn't count this job's failure when the log had no Heroic or Mythic pulls (app/routers/wcl.py). */
  quiet_empty?: boolean;
}

/** What the site says of the queue (app/routers/wcl.py). */
export interface ImportQueueView {
  /** Every job, every guild's, in the order they were queued. Finished ones stay until they are collected. */
  jobs: ImportJob[];
  /** Warcraft Logs said to wait until this ISO time: nothing is taken from the queue before it. */
  waitingForWcl: string | null;
}

/** How a run of imports ended: how many logs came in, and how many couldn't. */
export interface ImportSummary {
  done: number;
  failed: number;
}

/**
 * How the service waits between its checks: the browser's timers. A test gives a clock it turns by hand, so
 * that nothing in a test waits for real.
 */
export interface ImportQueueTimers {
  set(callback: () => void, ms: number): unknown;
  cancel(handle: unknown): void;
}

export const IMPORT_QUEUE_TIMERS = new InjectionToken<ImportQueueTimers>("The import queue's timers", {
  providedIn: 'root',
  factory: () => ({
    set: (callback, ms) => setTimeout(callback, ms),
    cancel: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
  }),
});

/** The first check comes this long after start(): a page's first requests are its own, not this one's. */
const FIRST_CHECK_MS = 2000;
const CHECK_MS = 5000;
/** While a run request is under way (it can last 100 s) the checks come closer together: the list on screen stays fresh. */
const CHECK_WHILE_RUNNING_MS = 3000;

/** Which request went wrong, so that the next good one of that kind clears what was said of it. */
type RequestKind = 'status' | 'run' | 'finish';

const UNREADABLE = new ApiError('http', 0, "Raid Review's answer couldn't be read.");

function isFinished(job: ImportJob): boolean {
  return job.status === 'done' || job.status === 'failed';
}

/** A job's place on the queue: a guild and a log. */
export function importJobKey(job: Pick<ImportJob, 'guild' | 'code'>): string {
  return `${job.guild}:${job.code}`;
}

/** The queue at a glance: what is on it, and how each stands. Two lists with the same marks differ only in order. */
function signature(jobs: ImportJob[]): string {
  return jobs.map((job) => `${importJobKey(job)}${job.status}`).sort().join();
}

/** The site's answer as the service knows a queue, or null when the site didn't speak of one. */
function queueIn(answer: unknown): ImportQueueView | null {
  if (answer === null || typeof answer !== 'object' || !Array.isArray((answer as { jobs?: unknown }).jobs)) {
    return null;
  }
  const { jobs, waitingForWcl } = answer as { jobs: unknown[]; waitingForWcl?: unknown };
  return {
    // A job without a code can't be told from another: it isn't one.
    jobs: jobs.filter(
      (job): job is ImportJob =>
        typeof job === 'object' && job !== null && typeof (job as { code?: unknown }).code === 'string',
    ),
    waitingForWcl: typeof waitingForWcl === 'string' ? waitingForWcl : null,
  };
}

const CLOCK = new Intl.DateTimeFormat('en-GB', {
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
  timeZone: 'Europe/Stockholm',
});

/** "21:40": a moment as European time on a 24-hour clock, whatever the browser is set to. */
export function clockText(iso: string): string {
  return CLOCK.format(new Date(iso));
}

/** Warcraft Logs said to wait until then, and that time isn't up yet. */
export function waitingForWarcraftLogs(iso: string | null | undefined): boolean {
  return !!iso && new Date(iso).getTime() > Date.now();
}

/**
 * The app's one driver of the import queue, on every page.
 *
 * Hosted, a log is imported inside a request that asks the site to work on the queue (POST /wcl/import/run), and
 * jobs join the queue from anywhere: adding a guild, auto-import, live mode. The page that queues them isn't the
 * one that waits for them, so before this service the logs of a guild just added sat in the queue unseen. Once
 * started, it watches the queue, works on it while there is something to import and Warcraft Logs isn't to be
 * waited for, collects the result when the queue stands still, and keeps what it sees in its signals for any page.
 */
@Injectable({ providedIn: 'root' })
export class ImportQueueService {
  private readonly api = inject(ApiService);
  private readonly timers = inject(IMPORT_QUEUE_TIMERS);

  private readonly jobsState = signal<ImportJob[]>([]);
  private readonly waitingState = signal<string | null>(null);
  private readonly totalState = signal(0);
  private readonly finishedState = signal<ImportSummary | null>(null);
  private readonly finishedJobsState = signal<ImportJob[]>([]);
  private readonly errorState = signal<ApiError | null>(null);

  /** Every job on the queue, in queue order. */
  readonly jobs: Signal<ImportJob[]> = this.jobsState.asReadonly();
  /** The ISO time until which Warcraft Logs said to wait, or null. */
  readonly waitingForWcl: Signal<string | null> = this.waitingState.asReadonly();
  /** How the last run of imports ended, from the moment the queue stands still until `acknowledge()`. */
  readonly finished: Signal<ImportSummary | null> = this.finishedState.asReadonly();
  /** The logs `finished` tells of, as they stood when they were collected; cleared with it. */
  readonly finishedJobs: Signal<ImportJob[]> = this.finishedJobsState.asReadonly();
  /** The request that last went wrong, while no later one of its kind has answered. The service keeps trying. */
  readonly error: Signal<ApiError | null> = this.errorState.asReadonly();
  /** The log being imported now. */
  readonly running: Signal<ImportJob | null> = computed(
    () => this.jobs().find((job) => job.status === 'running') ?? null,
  );
  /** The logs waiting for their turn, in queue order. */
  readonly queued: Signal<ImportJob[]> = computed(() => this.jobs().filter((job) => job.status === 'queued'));
  readonly done: Signal<ImportJob[]> = computed(() => this.jobs().filter((job) => job.status === 'done'));
  readonly failed: Signal<ImportJob[]> = computed(() => this.jobs().filter((job) => job.status === 'failed'));
  /** The logs still to import: the queued ones and the running one. */
  readonly remaining: Signal<number> = computed(() => this.queued().length + (this.running() ? 1 : 0));
  /** Every log of the run going on, finished ones included, from the moment the run was first seen. */
  readonly total: Signal<number> = this.totalState.asReadonly();
  /** Of those, the ones no longer waiting: `total` minus `remaining`. */
  readonly settled: Signal<number> = computed(() => this.total() - this.remaining());
  /** Something is still to import. */
  readonly active: Signal<boolean> = computed(() => this.remaining() > 0);

  private started = false;
  /** Raised by start() and stop(): an answer to a request sent under an earlier one isn't gone by. */
  private generation = 0;
  /** Raised by every run answer and every collection: a status answer from before may be older than what is shown. */
  private revision = 0;
  private timer: unknown = null;
  private statusRequest: Promise<void> | null = null;
  /** The run request under way, for as long as it lasts: the next is asked for only once this one is gone. */
  private runRequest: Promise<void> | null = null;
  private finishRequest: Promise<void> | null = null;
  /** The jobs of the run going on, counted once each however the list moves. */
  private readonly seen = new Set<string>();
  private wrong: RequestKind | null = null;

  constructor() {
    // A root service outlives its pages: this is what ends its asking.
    inject(DestroyRef).onDestroy(() => this.stop());
  }

  /** Begins the checks. Nothing comes of calling it again, from this or any other page. */
  start(): void {
    if (this.started) {
      return;
    }
    this.started = true;
    this.generation += 1;
    this.heartbeat(FIRST_CHECK_MS);
  }

  /** Ends the checks and the working on the queue. Answers still on their way are let go of. */
  stop(): void {
    this.started = false;
    this.generation += 1;
    if (this.timer !== null) {
      this.timers.cancel(this.timer);
      this.timer = null;
    }
  }

  /** Reads the queue now, outside the checks' rhythm: a page that just queued logs asks for this. */
  check(): Promise<void> {
    this.statusRequest ??= this.status().finally(() => {
      this.statusRequest = null;
    });
    return this.statusRequest;
  }

  /** The result of the last run has been seen: it isn't `finished` any more. */
  acknowledge(): void {
    this.finishedState.set(null);
    this.finishedJobsState.set([]);
  }

  /** The next check in `ms`, and the ones after it for as long as the service is started. */
  private heartbeat(ms: number): void {
    this.timer = this.timers.set(() => {
      this.timer = null;
      if (!this.started) {
        return;
      }
      this.heartbeat(this.runRequest ? CHECK_WHILE_RUNNING_MS : CHECK_MS);
      void this.check();
    }, ms);
  }

  /** Warcraft Logs said to wait, and that time isn't up yet. */
  private waitingNow(): boolean {
    return waitingForWarcraftLogs(this.waitingState());
  }

  private canRun(): boolean {
    return this.active() && !this.waitingNow();
  }

  private async status(): Promise<void> {
    const { generation, revision } = this;
    let answer: unknown;
    try {
      answer = await this.api.importStatus<unknown>();
    } catch (error) {
      this.wentWrong('status', error);
      return;
    }
    // A run answered or the result was collected since this was asked for: that said more, and this may be older.
    if (generation !== this.generation || revision !== this.revision) {
      return;
    }
    const view = queueIn(answer);
    if (!view) {
      this.wentWrong('status', UNREADABLE);
      return;
    }
    this.cameRight('status');
    this.apply(view);
    if (!this.canRun()) {
      this.cameRight('run'); // nothing to ask for, or Warcraft Logs said to wait: that says why a run went wrong
    }
    await this.collect();
    if (generation === this.generation) {
      this.runIfNeeded();
    }
  }

  /**
   * Works on the queue if there is work and this service isn't doing so already: one run request at a time,
   * the next asked for as soon as this one answers with more to do.
   */
  private runIfNeeded(): void {
    if (this.runRequest || !this.canRun()) {
      return;
    }
    const settled = (): void => {
      this.runRequest = null;
    };
    this.runRequest = this.run().then((again) => {
      settled();
      if (again) {
        this.runIfNeeded();
      }
    }, settled);
  }

  /** One run request. Answers whether the next is to be asked for at once. */
  private async run(): Promise<boolean> {
    const { generation, revision } = this;
    const before = signature(this.jobsState());
    let answer: unknown;
    try {
      answer = await this.api.runImportQueue<unknown>(true);
    } catch (error) {
      this.wentWrong('run', error);
      return false;
    }
    if (generation !== this.generation || revision !== this.revision) {
      return false;
    }
    const view = queueIn(answer);
    if (!view) {
      this.wentWrong('run', UNREADABLE);
      return false;
    }
    this.cameRight('run');
    this.revision += 1;
    this.apply(view);
    await this.collect();
    // The next request goes out at once only if this one moved the queue. A log shown as running is being
    // imported by another request (another page, the minute trigger), and whatever else brings a run request
    // straight back would bring the next one back the same way: the check that follows asks again.
    return generation === this.generation && signature(view.jobs) !== before && this.canRun();
  }

  /**
   * The queue stands still and holds finished logs: collect them, once (app/routers/wcl.py clears them, and says
   * how the run ended). While the site hasn't let go of them, every check asks again.
   */
  private collect(): Promise<void> {
    const finished = this.jobsState().filter(isFinished);
    if (this.active() || !finished.length) {
      return Promise.resolve();
    }
    this.finishRequest ??= this.finish(finished).finally(() => {
      this.finishRequest = null;
    });
    return this.finishRequest;
  }

  private async finish(finished: ImportJob[]): Promise<void> {
    let answer: { done: number; failed: number; reload: boolean };
    try {
      answer = await this.api.finishImports(true);
    } catch (error) {
      this.wentWrong('finish', error);
      return; // the finished logs stay listed, so that this is seen to be owed
    }
    this.cameRight('finish');
    this.revision += 1;
    // The site has let go of the finished logs. A run request sent before it did may still list them when it
    // answers: the revision above sees that that answer is let go of.
    this.apply({ jobs: this.jobsState().filter((job) => !isFinished(job)), waitingForWcl: this.waitingState() });
    const { done, failed } = answer;
    if (done || failed) {
      this.finishedState.set({ done, failed });
      this.finishedJobsState.set(finished);
    }
  }

  /** The queue as the site now tells of it. An empty queue ends the run the count was kept of. */
  private apply(view: ImportQueueView): void {
    this.jobsState.set(view.jobs);
    this.waitingState.set(view.waitingForWcl);
    if (!view.jobs.length) {
      this.seen.clear();
      this.totalState.set(0);
      return;
    }
    // Logs that join while the run goes on count; finished ones that another page collected don't uncount.
    for (const job of view.jobs) {
      this.seen.add(importJobKey(job));
    }
    this.totalState.set(this.seen.size);
  }

  /** Nothing is logged of what went wrong: what the site said can hold what doesn't belong in a log. */
  private wentWrong(kind: RequestKind, error: unknown): void {
    this.wrong = kind;
    this.errorState.set(toApiError(error));
  }

  private cameRight(kind: RequestKind): void {
    if (this.wrong === kind) {
      this.wrong = null;
      this.errorState.set(null);
    }
  }
}
