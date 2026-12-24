import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { API_FETCH } from '../core/api';
import { ContextService } from '../core/context.service';
import type { ImportJob, ImportQueueTimers } from '../core/import-queue.service';
import { IMPORT_QUEUE_TIMERS, ImportQueueService } from '../core/import-queue.service';
import { IngestPage } from './ingest.page';

const STATUS = 'GET /wcl/import/status';
const RUN = 'POST /wcl/import/run';
const FINISH = 'POST /wcl/import/finish';
const REPORTS = 'GET /wcl/reports';
const CONTEXT = 'GET /api/context';

const GUILD = { id: 'skitsamma', label: 'Skitsamma', server: 'Tarren Mill', region: 'EU', live: false, auto: false };
const OTHER_GUILD = { ...GUILD, id: 'other', label: 'Other Guild' };
const CONTEXT_ANSWER = {
  guild: { id: 'skitsamma', label: 'Skitsamma' },
  guilds: [GUILD, OTHER_GUILD],
  difficulty: {
    current: 5,
    name: 'Mythic',
    options: [
      { id: 4, name: 'Heroic', pulls: 0 },
      { id: 5, name: 'Mythic', pulls: 0 },
    ],
  },
  tiers: [{ id: 1, name: 'This Raid', wcl_zone_id: 53, is_current: true }],
  officer: { username: 'anna', is_admin: false },
};

const REPORTS_ANSWER = {
  signed_in: true,
  user: 'anna',
  guild: 'Skitsamma',
  guild_missing: null,
  reports: [
    {
      code: 'abc',
      title: 'Raid - 2026-12-20',
      start_time: Date.UTC(2026, 11, 20, 18, 34),
      zone: 'The Venomous Abyss',
      owner: 'Jopsi',
      guild: 'Skitsamma',
      imported: false,
      job: null,
    },
  ],
  waiting_for_wcl: null,
};

const NO_FIGHTS = 'No Heroic or Mythic boss fights in this log.';

function job(code: string, status: ImportJob['status'], extra: Partial<ImportJob> = {}): ImportJob {
  return {
    code,
    title: `Raid - ${code}`,
    status,
    message: '',
    update: false,
    live: false,
    new_pulls: 0,
    guild: 'skitsamma',
    ...extra,
  };
}

const finished = (jobs: ImportJob[]): ImportJob[] =>
  jobs.filter((job) => job.status === 'done' || job.status === 'failed');

/** Lets what a timer started run to its end: turns of the event loop until three in a row ask for nothing. */
async function quiet(site: Site): Promise<void> {
  let idle = 0;
  while (idle < 3) {
    const before = site.calls.length;
    await new Promise((resolve) => setTimeout(resolve));
    idle = site.calls.length === before ? idle + 1 : 0;
  }
}

/**
 * A Raid Review with an import queue. Every request is remembered, and the queue moves as the hosted one does
 * (app/services/import_queue.py): a run request imports one log, answers at once while Warcraft Logs is to be
 * waited for or another request holds the running log, and the finish request clears the finished logs.
 */
class Site {
  readonly calls: string[] = [];
  jobs: ImportJob[] = [];
  waitingForWcl: string | null = null;
  reports: unknown = REPORTS_ANSWER;
  /** How many run requests answer HTTP 500 before they do their work. */
  runFailures = 0;
  finishFailures = 0;
  /** Another request holds the running log: a run request answers at once, as the site's does then. */
  heldElsewhere = false;
  /** Run requests wait for `release()` before they answer, as one that is importing does. */
  holdRuns = false;
  /** Run requests come straight back with nothing done, for a reason their answer doesn't show. */
  stuck = false;
  private held: (() => void)[] = [];

  readonly fetchLike = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const method = init?.method ?? 'GET';
    const url = String(input);
    this.calls.push(`${method} ${url}`);
    const { status, body } = await this.answer(url);
    return new Response(JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    });
  };

  count(call: string): number {
    return this.calls.filter((made) => made === call).length;
  }

  release(): void {
    this.holdRuns = false;
    this.held.splice(0).forEach((go) => go());
  }

  private async answer(url: string): Promise<{ status: number; body: unknown }> {
    if (url === '/wcl/import/status') {
      return { status: 200, body: this.queue() };
    }
    if (url === '/wcl/import/run') {
      return this.run();
    }
    if (url === '/wcl/import/finish') {
      return this.finish();
    }
    if (url === '/wcl/reports') {
      return { status: 200, body: this.reports };
    }
    if (url === '/wcl/live' || url === '/wcl/auto-import') {
      return { status: 200, body: { enabled: false } };
    }
    return { status: 200, body: CONTEXT_ANSWER };
  }

  /** As the site tells of its queue (app/routers/wcl.py). */
  private queue(): unknown {
    return {
      active: this.jobs.some((job) => job.status === 'queued' || job.status === 'running'),
      jobs: this.jobs.map((job) => ({ ...job })),
      waitingForWcl: this.waitingForWcl,
    };
  }

  private async run(): Promise<{ status: number; body: unknown }> {
    if (this.runFailures > 0) {
      this.runFailures -= 1;
      return { status: 500, body: { detail: 'The queue is busy' } };
    }
    if (this.holdRuns) {
      await new Promise<void>((go) => this.held.push(go));
    }
    const waiting = !!this.waitingForWcl && new Date(this.waitingForWcl).getTime() > Date.now();
    if (!waiting && !this.heldElsewhere && !this.stuck) {
      const next = this.jobs.find((job) => job.status === 'queued');
      if (next) {
        next.status = 'done';
      }
    }
    return { status: 200, body: this.queue() };
  }

  private finish(): { status: number; body: unknown } {
    if (this.finishFailures > 0) {
      this.finishFailures -= 1;
      return { status: 500, body: { detail: 'Not now' } };
    }
    const done = finished(this.jobs);
    this.jobs = this.jobs.filter((job) => !done.includes(job));
    return {
      status: 200,
      body: {
        done: done.filter((job) => job.status === 'done').length,
        failed: done.filter((job) => job.status === 'failed').length,
        reload: done.length > 0,
      },
    };
  }
}

/** The service's timers, turned by hand: nothing in these tests waits for real. */
class Clock implements ImportQueueTimers {
  private now = 0;
  private next = 1;
  private readonly waiting = new Map<number, { at: number; run: () => void }>();

  constructor(private readonly site: Site) {}

  set(run: () => void, ms: number): unknown {
    const id = this.next++;
    this.waiting.set(id, { at: this.now + ms, run });
    return id;
  }

  cancel(handle: unknown): void {
    this.waiting.delete(handle as number);
  }

  get pending(): number {
    return this.waiting.size;
  }

  /** Turns the clock forward, running what falls due on the way and letting each be answered before going on. */
  async advance(ms: number): Promise<void> {
    const until = this.now + ms;
    for (;;) {
      const due = [...this.waiting]
        .filter(([, timer]) => timer.at <= until)
        .sort((a, b) => a[1].at - b[1].at)[0];
      if (!due) {
        break;
      }
      this.waiting.delete(due[0]);
      this.now = due[1].at;
      due[1].run();
      await quiet(this.site);
    }
    this.now = until;
    await quiet(this.site);
  }
}

/** Shows the page what has come in since its last look: an effect's writing is drawn by the look after it. */
async function show(fixture: ComponentFixture<IngestPage>): Promise<void> {
  fixture.detectChanges();
  await new Promise((resolve) => setTimeout(resolve));
  fixture.detectChanges();
}

function text(fixture: ComponentFixture<IngestPage>): string {
  return (fixture.nativeElement as HTMLElement).textContent ?? '';
}

function titles(fixture: ComponentFixture<IngestPage>): (string | null)[] {
  return [...(fixture.nativeElement as HTMLElement).querySelectorAll('.rr-ingest-job-title')].map(
    (title) => title.textContent,
  );
}

describe('ImportQueueService', () => {
  let site: Site;
  let clock: Clock;

  beforeEach(async () => {
    site = new Site();
    clock = new Clock(site);
    await TestBed.configureTestingModule({
      providers: [
        { provide: API_FETCH, useValue: site.fetchLike },
        { provide: IMPORT_QUEUE_TIMERS, useValue: clock },
      ],
    });
  });

  it('works on the queue while the status says active, and collects it once when it stands still', async () => {
    site.jobs = [job('a', 'queued'), job('b', 'queued')];
    const queue = TestBed.inject(ImportQueueService);
    queue.start();
    await clock.advance(1999);
    expect(site.calls).toEqual([]); // the first check waits a moment after start
    await clock.advance(1);
    // One check, then a run request for each log: the next asked for the moment the one before answered
    expect(site.calls).toEqual([STATUS, RUN, RUN, FINISH]);
    expect(queue.finished()).toEqual({ done: 2, failed: 0 });
    expect(queue.finishedJobs().map((job) => job.code)).toEqual(['a', 'b']);
    expect(queue.jobs()).toEqual([]);
    expect(queue.total()).toBe(0);
    expect(queue.active()).toBe(false);
    // Nothing is left to do: the checks go on, the work doesn't, and the result isn't collected twice.
    await clock.advance(30000);
    expect(site.count(STATUS)).toBe(7);
    expect(site.count(RUN)).toBe(2);
    expect(site.count(FINISH)).toBe(1);
  });

  it('sends no run request while Warcraft Logs is to be waited for', async () => {
    site.jobs = [job('a', 'queued')];
    site.waitingForWcl = '2099-01-01T20:40:00+00:00';
    const queue = TestBed.inject(ImportQueueService);
    queue.start();
    await clock.advance(17000);
    expect(site.count(STATUS)).toBe(4);
    expect(site.calls).not.toContain(RUN);
    expect(site.calls).not.toContain(FINISH);
    expect(queue.waitingForWcl()).toBe('2099-01-01T20:40:00+00:00');
    expect(queue.active()).toBe(true);
    // The time is up: the next check goes to work.
    site.waitingForWcl = null;
    await clock.advance(5000);
    expect(site.count(RUN)).toBe(1);
    expect(queue.finished()).toEqual({ done: 1, failed: 0 });
  });

  it('takes a wait whose time has passed as no wait', async () => {
    site.jobs = [job('a', 'queued')];
    site.waitingForWcl = '2000-01-01T20:40:00+00:00';
    const queue = TestBed.inject(ImportQueueService);
    queue.start();
    await clock.advance(2000);
    expect(site.calls).toEqual([STATUS, RUN, FINISH]);
    expect(queue.finished()).toEqual({ done: 1, failed: 0 });
  });

  it('counts the run from the moment it is first seen', async () => {
    site.heldElsewhere = true;
    site.jobs = [job('a', 'done'), job('b', 'running'), job('c', 'queued')];
    const queue = TestBed.inject(ImportQueueService);
    queue.start();
    await clock.advance(2000);
    expect(queue.jobs().map((job) => job.code)).toEqual(['a', 'b', 'c']); // queue order
    expect(queue.total()).toBe(3);
    expect(queue.remaining()).toBe(2);
    expect(queue.settled()).toBe(1);
    expect(queue.running()?.code).toBe('b');
    expect(queue.queued().map((job) => job.code)).toEqual(['c']);
    expect(queue.done().map((job) => job.code)).toEqual(['a']);
    expect(queue.failed()).toEqual([]);
    // A log that joins while the run goes on is counted with it.
    site.jobs.push(job('d', 'queued'));
    await clock.advance(5000);
    expect(queue.total()).toBe(4);
    expect(queue.remaining()).toBe(3);
    expect(queue.settled()).toBe(1);
  });

  it('leaves a log that another request is importing to it, and asks again at the next check', async () => {
    site.heldElsewhere = true;
    site.jobs = [job('a', 'running'), job('b', 'queued')];
    const queue = TestBed.inject(ImportQueueService);
    queue.start();
    await clock.advance(2000);
    // Asked once: the answer still showed the log as running, so the next request would come straight back too.
    expect(site.calls).toEqual([STATUS, RUN]);
    await clock.advance(5000);
    expect(site.calls).toEqual([STATUS, RUN, STATUS, RUN]);
    expect(queue.active()).toBe(true);
    expect(queue.finished()).toBeNull();
  });

  it('asks once per check, not in a loop, when a run request comes back with nothing done', async () => {
    site.stuck = true;
    site.jobs = [job('a', 'queued')];
    const queue = TestBed.inject(ImportQueueService);
    queue.start();
    await clock.advance(2000);
    expect(site.calls).toEqual([STATUS, RUN]);
    await clock.advance(5000);
    expect(site.calls).toEqual([STATUS, RUN, STATUS, RUN]);
    expect(queue.active()).toBe(true);
  });

  it('checks every 5 seconds, and every 3 while a run request is under way', async () => {
    site.holdRuns = true;
    site.jobs = [job('a', 'queued')];
    const queue = TestBed.inject(ImportQueueService);
    queue.start();
    await clock.advance(2000);
    expect(site.calls).toEqual([STATUS, RUN]);
    await clock.advance(4999);
    expect(site.count(STATUS)).toBe(1);
    await clock.advance(1);
    expect(site.count(STATUS)).toBe(2); // 5 s after the first: no run was under way when that check was set
    await clock.advance(2999);
    expect(site.count(STATUS)).toBe(2);
    await clock.advance(1);
    expect(site.count(STATUS)).toBe(3); // then every 3 s
    await clock.advance(3000);
    expect(site.count(STATUS)).toBe(4);
    expect(site.count(RUN)).toBe(1); // one run request at a time
    expect(queue.active()).toBe(true);
    // The request comes back with the log imported: the queue stands still, and is collected.
    site.release();
    await clock.advance(0);
    expect(site.count(FINISH)).toBe(1);
    expect(queue.finished()).toEqual({ done: 1, failed: 0 });
  });

  it('keeps going when a request goes wrong', async () => {
    site.runFailures = 1;
    site.jobs = [job('a', 'queued')];
    const queue = TestBed.inject(ImportQueueService);
    queue.start();
    await clock.advance(2000);
    expect(queue.error()?.status).toBe(500);
    expect(queue.active()).toBe(true); // the log is still waiting
    expect(site.calls).toEqual([STATUS, RUN]);
    await clock.advance(5000);
    expect(site.count(RUN)).toBe(2);
    expect(queue.error()).toBeNull();
    expect(queue.finished()).toEqual({ done: 1, failed: 0 });
  });

  it('collects logs that were finished before anyone looked', async () => {
    // The minute trigger works on the queue with no page open: the next page that looks finds the run over.
    site.jobs = [job('a', 'done'), job('b', 'failed', { message: NO_FIGHTS })];
    const queue = TestBed.inject(ImportQueueService);
    queue.start();
    await clock.advance(2000);
    expect(site.calls).toEqual([STATUS, FINISH]);
    expect(queue.finished()).toEqual({ done: 1, failed: 1 });
    expect(queue.finishedJobs().map((job) => job.code)).toEqual(['a', 'b']);
    expect(queue.jobs()).toEqual([]);
  });

  it('asks again for the result while the site has not let go of the finished logs', async () => {
    site.finishFailures = 1;
    site.jobs = [job('a', 'done')];
    const queue = TestBed.inject(ImportQueueService);
    queue.start();
    await clock.advance(2000);
    expect(queue.error()?.status).toBe(500);
    expect(queue.jobs().map((job) => job.code)).toEqual(['a']); // still listed: still owed
    expect(queue.finished()).toBeNull();
    await clock.advance(5000);
    expect(site.count(FINISH)).toBe(2);
    expect(queue.finished()).toEqual({ done: 1, failed: 0 });
    expect(queue.error()).toBeNull();
  });

  it('keeps the result of a run until it is acknowledged', async () => {
    site.jobs = [job('a', 'queued')];
    const queue = TestBed.inject(ImportQueueService);
    queue.start();
    await clock.advance(2000);
    expect(queue.finished()).toEqual({ done: 1, failed: 0 });
    expect(queue.finishedJobs().map((job) => job.code)).toEqual(['a']);
    queue.acknowledge();
    expect(queue.finished()).toBeNull();
    expect(queue.finishedJobs()).toEqual([]);
  });

  it('starts once, and stops with stop() and with the injector that made it', async () => {
    const queue = TestBed.inject(ImportQueueService);
    queue.start();
    queue.start();
    await queue.check(); // a check outside the rhythm doesn't start a second set of checks
    await clock.advance(2000);
    expect(site.count(STATUS)).toBe(2);
    expect(clock.pending).toBe(1);
    queue.stop();
    expect(clock.pending).toBe(0);
    await clock.advance(60000);
    expect(site.count(STATUS)).toBe(2);
    queue.start();
    await clock.advance(2000);
    expect(site.count(STATUS)).toBe(3);
    TestBed.resetTestingModule(); // what ends a root service: the injector that created it
    expect(clock.pending).toBe(0);
    await clock.advance(60000);
    expect(site.count(STATUS)).toBe(3);
  });

  it('reads the queue on a check asked for outside the rhythm', async () => {
    const queue = TestBed.inject(ImportQueueService);
    expect(queue.error()).toBeNull();
    await queue.check();
    expect(site.calls).toEqual([STATUS]);
    expect(clock.pending).toBe(0); // asking doesn't start the checks
  });
});

describe('IngestPage', () => {
  let site: Site;
  let clock: Clock;

  beforeEach(async () => {
    site = new Site();
    clock = new Clock(site);
    await TestBed.configureTestingModule({
      imports: [IngestPage],
      providers: [
        provideRouter([]),
        { provide: API_FETCH, useValue: site.fetchLike },
        { provide: IMPORT_QUEUE_TIMERS, useValue: clock },
      ],
    }).compileComponents();
  });

  it("shows the queue's logs that are among no listed report, as after adding a guild, with the right count", async () => {
    // Adding a guild queues every one of its logs (app/routers/guilds.py); the list on this page is another's.
    site.holdRuns = true;
    site.jobs = [
      job('x1', 'queued', { guild: 'other' }),
      job('x2', 'queued', { guild: 'other' }),
      job('x3', 'queued', { guild: 'other' }),
    ];
    await TestBed.inject(ContextService).load(); // the shell reads the context before any page is shown
    const fixture = TestBed.createComponent(IngestPage);
    await show(fixture);
    expect(text(fixture)).toContain('Raid - 2026-12-20');
    expect(text(fixture)).not.toContain('logs waiting');

    await clock.advance(2000);
    await show(fixture);
    const panel = () => (fixture.nativeElement as HTMLElement).querySelector('.rr-ingest-queue') as HTMLElement;
    expect(text(fixture)).toContain('3 logs waiting');
    expect(panel().querySelector('.rr-bar > span')?.getAttribute('style')).toContain('width: 0%');
    expect(panel().querySelector('.rr-bar')?.getAttribute('aria-valuemax')).toBe('3');
    expect(titles(fixture)).toEqual(['Other Guild: Raid - x1', 'Other Guild: Raid - x2', 'Other Guild: Raid - x3']);
    expect([...panel().querySelectorAll('.rr-badge')].map((badge) => badge.textContent)).toEqual([
      'Queued',
      'Queued',
      'Queued',
    ]);
    expect(site.count(REPORTS)).toBe(1); // the badges come from the queue, not from reading the list again

    // The run goes through: the page says how it ended, reads its lists again, and lets the service know.
    site.release();
    await clock.advance(0);
    await quiet(site);
    await show(fixture);
    expect(text(fixture)).toContain('3 logs imported');
    expect(site.count(REPORTS)).toBeGreaterThan(1);
    expect(site.count(CONTEXT)).toBe(2); // the shell's reading, and the page's once the run was over
    expect(TestBed.inject(ImportQueueService).finished()).toBeNull();
  });

  it('says which log is being imported, which failed and why, the running one first', async () => {
    site.heldElsewhere = true;
    site.jobs = [
      job('x1', 'failed', { message: NO_FIGHTS }),
      job('x2', 'running'),
      job('x3', 'queued'),
    ];
    const fixture = TestBed.createComponent(IngestPage);
    await show(fixture);
    await clock.advance(2000);
    await show(fixture);
    expect(text(fixture)).toContain('Importing 2 of 3 logs, 1 failed');
    expect(text(fixture)).toContain(NO_FIGHTS);
    expect(titles(fixture)).toEqual(['Raid - x2', 'Raid - x3', 'Raid - x1']);
    const running = (fixture.nativeElement as HTMLElement).querySelector('.rr-ingest-job--running');
    expect(running?.textContent).toContain('Raid - x2');
    expect(running?.querySelector('.rr-badge')?.className).toContain('rr-badge--primary');
    expect((fixture.nativeElement as HTMLElement).querySelectorAll('.rr-ingest-job--running').length).toBe(1);
  });

  it("says until when it waits for Warcraft Logs, in European time on a 24-hour clock, and runs nothing", async () => {
    site.jobs = [job('x1', 'queued')];
    site.waitingForWcl = '2099-01-01T20:40:00+00:00';
    const fixture = TestBed.createComponent(IngestPage);
    await show(fixture);
    await clock.advance(12000);
    await show(fixture);
    expect(text(fixture)).toContain('Waiting for Warcraft Logs until 21:40 — 1 log waiting');
    expect(text(fixture)).not.toMatch(/\d[AP]M/);
    expect(site.count(RUN)).toBe(0);
  });

  it('says why the imports are held up, and goes on when whatever it was has passed', async () => {
    site.runFailures = 1;
    site.jobs = [job('x1', 'queued')];
    const fixture = TestBed.createComponent(IngestPage);
    await show(fixture);
    await clock.advance(2000);
    await show(fixture);
    expect(text(fixture)).toContain('Imports are held up: Raid Review answered HTTP 500: The queue is busy');
    expect(text(fixture)).toContain('1 log waiting');
    await clock.advance(5000);
    await quiet(site);
    await show(fixture);
    expect(text(fixture)).not.toContain('held up');
    expect(text(fixture)).toContain('1 log imported');
  });

  it("gives a listed log its badge from the queue, and reads the list again once the run is over", async () => {
    site.holdRuns = true;
    site.jobs = [job('abc', 'queued')];
    const fixture = TestBed.createComponent(IngestPage);
    await show(fixture);
    const row = () => (fixture.nativeElement as HTMLElement).querySelector('tbody tr') as HTMLElement;
    expect(row().textContent).not.toContain('Queued');

    await clock.advance(2000);
    await show(fixture);
    expect(row().textContent).toContain('Queued'); // queued from anywhere: the badge follows the queue
    expect((row().querySelector('input') as HTMLInputElement).disabled).toBe(true);
    expect(site.count(REPORTS)).toBe(1);

    site.release();
    await clock.advance(0);
    await quiet(site);
    await show(fixture);
    expect(text(fixture)).toContain('1 log imported');
    expect(site.count(REPORTS)).toBeGreaterThan(1);
  });

  it('keeps the logs on screen when a reading of the list is cut short by a wait on Warcraft Logs', async () => {
    site.holdRuns = true;
    site.jobs = [job('abc', 'queued')];
    const fixture = TestBed.createComponent(IngestPage);
    await show(fixture);
    await clock.advance(2000);
    await show(fixture);
    // The run goes on; the list is read again as its log ends, and Warcraft Logs is limiting requests by then.
    site.reports = { signed_in: true, user: 'anna', guild: 'Skitsamma', reports: [], waiting_for_wcl: '2099-01-01T20:40:00+00:00' };
    site.release();
    await clock.advance(0);
    await show(fixture);
    expect(text(fixture)).toContain('Raid - 2026-12-20');
    expect(text(fixture)).toContain('The log list returns then');
    expect(text(fixture)).not.toContain('No logs found');
  });
});
