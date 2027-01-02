import {
  ChangeDetectionStrategy, Component, DestroyRef, OnInit, computed, effect, inject, signal,
} from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { ApiError, ApiService, toApiError } from '../core/api';
import { ContextService } from '../core/context.service';
import {
  ImportQueueService, clockText, importJobKey, waitingForWarcraftLogs,
} from '../core/import-queue.service';
import type { ImportJob } from '../core/import-queue.service';
import type { AutoStatus, LiveStatus, PointsData, ReportsData, WclReport } from './ingest.model';
import {
  durationText, kindText, needsHeroicImport, needsMythicImport, pointsText as pointsLineOf, roughMinutes,
} from './ingest.model';

/** What the Ingest page says for how a signing in to Warcraft Logs went. */
type SignInOutcome = { text: string; bad: boolean };

const FAILED: SignInOutcome = { text: 'Warcraft Logs sign-in failed. Please try again.', bad: true };

/** By the outcome the site sends in the address (app/routers/wcl.py); one it doesn't know reads as a failure. */
const SIGN_IN_OUTCOME: Record<string, SignInOutcome> = {
  'signed-in': { text: 'Signed in to Warcraft Logs.', bad: false },
  cancelled: { text: 'Warcraft Logs sign-in was cancelled.', bad: true },
  failed: FAILED,
};

/** How a run of imports ended, as the page keeps it: the service's word is gone once it is acknowledged. */
interface ImportResult {
  done: number;
  failed: number;
  /** The logs that couldn't be imported, with what the site said of each. */
  failedJobs: ImportJob[];
}

/** How often the live-mode line is read again: it says when the last check was. */
const LIVE_EVERY_MS = 30000;

/** Where a job stands in the panel's list: the one being imported, the ones waiting, then the finished ones. */
const ORDER: Record<ImportJob['status'], number> = { running: 0, queued: 1, failed: 2, done: 3 };

function logs(count: number): string {
  return count === 1 ? 'log' : 'logs';
}

function isFinished(job: ImportJob): boolean {
  return job.status === 'done' || job.status === 'failed';
}

/** "3 logs imported, 1 failed": how a run ended. */
function resultText(done: number, failed: number): string {
  return `${done} ${logs(done)} imported${failed ? `, ${failed} failed` : ''}`;
}
import { GuideLinkComponent } from '../guides/guide-link.component';

/** Ingest: the shown guild's Warcraft Logs reports, imports, live mode and auto-import. */
@Component({
  selector: 'app-ingest-page',
  templateUrl: './ingest.page.html',
  imports: [GuideLinkComponent],
  styleUrl: './ingest.page.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class IngestPage implements OnInit {
  private readonly api = inject(ApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);
  protected readonly context = inject(ContextService);
  protected readonly queue = inject(ImportQueueService);

  private statusTimer: ReturnType<typeof setInterval> | null = null;
  /** The latest reading of the reports list: an earlier one's answer doesn't land over a later one's. */
  private latestLoad = 0;
  private reportsFailed = false;
  /** The queue's finished logs as the page last saw them; empty until the queue first had any. */
  private marksSeen = '';

  protected readonly data = signal<ReportsData | null>(null);
  protected readonly live = signal<LiveStatus | null>(null);
  protected readonly auto = signal<AutoStatus | null>(null);

  /**
   * Warcraft Logs' own count of the hour's points (owner, 2026-12-25), as the site read it: when the page
   * opens, when the list is refreshed, and when a run of imports ends. The site asks Warcraft Logs at most once
   * a minute, whoever asks.
   */
  protected readonly points = signal<PointsData | null>(null);
  protected readonly pointsText = computed(() => pointsLineOf(this.points(), clockText));
  protected readonly loading = signal(false);
  protected readonly error = signal<ApiError | null>(null);
  protected readonly selected = signal<Set<string>>(new Set());
  /** How the last run of imports ended. It stays until another run is seen. */
  protected readonly result = signal<ImportResult | null>(null);

  /** Where signing in to Warcraft Logs starts: it comes back to this page (app/routers/wcl.py). */
  protected readonly wclSignIn = `/auth/wcl/login?next=${encodeURIComponent('/live/#/ingest')}`;
  /** How that sign-in went, when the site sends the officer back here to hear it. */
  protected readonly notice = signal<SignInOutcome | null>(null);

  protected readonly selectedCount = computed(() => this.selected().size);
  /** Warcraft Logs is limiting requests, so the site's list of logs is missing or old. */
  protected readonly waiting = computed(() => this.data()?.waiting_for_wcl ?? null);
  /**
   * The logs as the page shows them, each with its job as the queue has it now. A log is queued from anywhere
   * (adding a guild, auto-import, live mode), and the service hears of the queue on every page: reading its
   * jobs is what makes the badges follow, where reading the list again would lag by a check.
   */
  protected readonly reports = computed(() => {
    const shown = this.context.context()?.guild?.id;
    const jobs = new Map(
      this.queue
        .jobs()
        .filter((job) => !shown || job.guild === shown)
        .map((job) => [job.code, job] as const),
    );
    return (this.data()?.reports ?? []).map(
      (report) => ({ ...report, job: jobs.get(report.code) ?? report.job ?? null }),
    );
  });

  /** The panel is on for the queue's logs, for the last run's result, or for a request that went wrong. */
  protected readonly queuePanel = computed(
    () => this.queue.jobs().length > 0 || this.result() !== null || this.queue.error() !== null,
  );
  /** The logs the panel lists: the queue's while it has any, else the last run's failures. */
  protected readonly queueJobs = computed(() => {
    const jobs = this.queue.jobs();
    if (!jobs.length) {
      return this.result()?.failedJobs ?? [];
    }
    return [...jobs].sort((a, b) => ORDER[a.status] - ORDER[b.status]);
  });
  /**
   * The panel's first line, from the service's counts: "Importing 3 of 37 logs", "35 logs waiting",
   * "Waiting for Warcraft Logs until 21:40", "3 logs imported, 1 failed".
   */
  protected readonly queueHeadline = computed(() => {
    const queue = this.queue;
    const remaining = queue.remaining();
    // The wait matters here while it holds logs back; with nothing queued the alert above speaks of it.
    const until = remaining > 0 && waitingForWarcraftLogs(queue.waitingForWcl()) ? queue.waitingForWcl() : null;
    const waiting = until ? `Waiting for Warcraft Logs until ${clockText(until)}` : '';
    const done = queue.done().length;
    const failed = queue.failed().length;
    let state: string;
    if (queue.running()) {
      const total = queue.total();
      state = `Importing ${queue.settled() + 1} of ${total} ${logs(total)}${failed ? `, ${failed} failed` : ''}`;
    } else if (remaining) {
      state = `${remaining} ${logs(remaining)} waiting`;
    } else if (done || failed) {
      state = resultText(done, failed); // finished, and being collected this moment
    } else {
      const result = this.result();
      state = result ? resultText(result.done, result.failed) : '';
    }
    return waiting && state ? `${waiting} — ${state}` : waiting || state;
  });

  constructor() {
    // A run of imports ended: say how it went, read the page's lists again, then let the service know it was seen.
    effect(() => {
      const result = this.queue.finished();
      if (!result) {
        return;
      }
      this.result.set({
        done: result.done,
        failed: result.failed,
        failedJobs: this.queue.finishedJobs().filter((job) => job.status === 'failed'),
      });
      void this.runEnded();
    });
    // Another run is going on: what became of the last one gives way to it.
    effect(() => {
      if (this.queue.total() > 0) {
        this.result.set(null);
      }
    });
    // A log was imported or failed, or left the queue: the page's own list says which logs are imported, so it
    // is read again. The first sight of the queue isn't a change: the page has just read the list for itself.
    effect(() => {
      const marks = this.queue
        .jobs()
        .map((job) => (isFinished(job) ? '!' : '') + importJobKey(job))
        .sort()
        .join();
      if (this.marksSeen && this.marksSeen !== marks) {
        void this.loadReports();
      }
      this.marksSeen = marks;
    });
  }

  ngOnInit(): void {
    this.readSignInOutcome();
    void this.loadReports();
    void this.loadPoints();
    void this.loadLive();
    void this.loadAuto();
    // The service drives the queue from whichever page is open; this page is where its work is shown.
    this.queue.start();
    this.statusTimer = setInterval(() => void this.loadLive(), LIVE_EVERY_MS);
    this.destroyRef.onDestroy(() => {
      if (this.statusTimer) {
        clearInterval(this.statusTimer);
      }
    });
  }

  /** The site puts the outcome in this page's address (`?wcl=…`): shown once, then taken out of the address. */
  private readSignInOutcome(): void {
    const outcome = this.route.snapshot.queryParamMap.get('wcl');
    if (!outcome) {
      return;
    }
    this.notice.set(SIGN_IN_OUTCOME[outcome] ?? FAILED);
    void this.router.navigate([], { queryParams: { wcl: null }, queryParamsHandling: 'merge', replaceUrl: true });
  }

  /** The run's logs are in: the reports say which logs are imported now, the context holds the pull counts on the Heroic and Mythic buttons, and the points were used. */
  private async runEnded(): Promise<void> {
    try {
      await Promise.all([this.loadReports(), this.context.load(), this.loadPoints()]);
    } finally {
      this.queue.acknowledge();
    }
  }

  /**
   * Warcraft Logs said to wait, so the site sent no list (app/routers/wcl.py): the logs on screen stay, or a
   * reading in the middle of a run of imports would empty the table. The alert says when a fresh list comes.
   */
  private withListKept(data: ReportsData): ReportsData {
    const shown = this.data()?.reports;
    return data.waiting_for_wcl && !data.reports?.length && shown?.length ? { ...data, reports: shown } : data;
  }

  protected async loadReports(refresh = false): Promise<void> {
    const load = ++this.latestLoad;
    this.loading.set(true);
    if (this.reportsFailed) {
      this.reportsFailed = false;
      this.error.set(null);
    }
    try {
      const data = await this.api.wclReports<ReportsData>(refresh);
      if (load !== this.latestLoad) {
        return; // a later reading answers for the page
      }
      this.data.set(this.withListKept(data));
      void this.checkKinds();   // the difficulties of the logs the site does not know yet, behind the list
    } catch (error) {
      if (load === this.latestLoad) {
        this.reportsFailed = true;
        this.error.set(toApiError(error));
      }
    } finally {
      if (load === this.latestLoad) {
        this.loading.set(false);
      }
    }
  }

  protected async loadLive(): Promise<void> {
    try {
      this.live.set(await this.api.liveStatus<LiveStatus>());
    } catch {
      // the live switch is not essential to the page
    }
  }

  protected async loadAuto(): Promise<void> {
    try {
      this.auto.set(await this.api.autoImportStatus<AutoStatus>());
    } catch {
      // likewise
    }
  }

  protected isSelected(code: string): boolean {
    return this.selected().has(code);
  }

  protected toggle(report: WclReport): void {
    this.selected.update((selected) => {
      const next = new Set(selected);
      if (next.has(report.code)) {
        next.delete(report.code);
      } else {
        next.add(report.code);
      }
      return next;
    });
  }

  protected selectNew(): void {
    this.selected.set(new Set(
      this.reports().filter((report) => !report.imported && !this.jobActive(report)).map((report) => report.code),
    ));
  }

  protected jobActive(report: WclReport): boolean {
    return report.job?.status === 'queued' || report.job?.status === 'running';
  }

  protected async importSelected(): Promise<void> {
    const items = this.reports().filter((report) => this.isSelected(report.code) && !this.jobActive(report));
    if (!items.length) {
      return;
    }
    const reimports = items.filter((item) => item.imported).length;
    if (reimports && !confirm(`${reimports} of the selected logs are already imported. Re-import them?`)) {
      return;
    }
    try {
      await this.api.importLogs(items.map((item) => ({ code: item.code, title: item.title, force: item.imported })));
      this.selected.set(new Set());
      // The queue is read now rather than at the next check, so the work starts from this click.
      void this.queue.check();
    } catch (error) {
      this.error.set(toApiError(error));
    }
  }

  protected async update(report: WclReport): Promise<void> {
    try {
      await this.api.importLogs([{ code: report.code, title: report.title, update: true }]);
      void this.queue.check();
    } catch (error) {
      this.error.set(toApiError(error));
    }
  }

  /** The logs waiting in the queue, every guild's, as the panel lists them: what "Cancel all queued" takes out. */
  protected readonly queuedCount = computed(
    () => this.queue.jobs().filter((job) => job.status === 'queued').length,
  );

  /** One queued log taken back out (owner, 2026-12-24). The list is read again, so its stale "Queued" goes too. */
  protected async cancel(job: ImportJob): Promise<void> {
    try {
      await this.api.cancelImports({ guild: job.guild, code: job.code });
      await this.loadReports();
      void this.queue.check();
    } catch (error) {
      this.error.set(toApiError(error));
    }
  }

  /** Every queued log of every guild taken back out. The one being imported right now finishes. */
  protected async cancelAll(): Promise<void> {
    const count = this.queuedCount();
    if (!count) {
      return;
    }
    const question = `Take ${count} waiting log${count === 1 ? '' : 's'} out of the queue? `
      + 'The one being imported right now finishes.';
    if (!confirm(question)) {
      return;
    }
    try {
      await this.api.cancelImports();
      await this.loadReports();
      void this.queue.check();
    } catch (error) {
      this.error.set(toApiError(error));
    }
  }

  /**
   * The difficulties of the page's logs that the site does not know yet, read from Warcraft Logs behind the list
   * (owner, 2026-12-24: automatic, every time the list loads, with no cap). The site asks each log once, for 1
   * point, and remembers; the buttons count what it learned.
   */
  protected async checkKinds(): Promise<void> {
    const current = this.data();
    if (!current?.signed_in || !this.uncheckedCount()) {
      return;
    }
    try {
      const answer = await this.api.checkLogKinds();
      const kinds = answer.kinds ?? {};
      this.data.update((d) => d && {
        ...d,
        waiting_for_wcl: answer.waiting_for_wcl ?? d.waiting_for_wcl,
        reports: (d.reports ?? []).map((report) => (kinds[report.code] ? { ...report, kinds: kinds[report.code] } : report)),
      });
    } catch {
      // The buttons stay without those logs' counts until the list is loaded again.
    }
  }

  /** The logs whose difficulties the site has not read yet: neither imported nor on the queue. */
  protected readonly uncheckedCount = computed(
    () => this.reports().filter((report) => !report.kinds && !report.imported && !this.jobActive(report)).length,
  );

  /** What the two buttons would import (owner, 2026-12-24). A log with pulls of both kinds counts in both. */
  protected readonly mythicCount = computed(() => this.reports().filter(needsMythicImport).length);
  protected readonly heroicCount = computed(() => this.reports().filter(needsHeroicImport).length);

  /** What a log holds, under its title; the site is still reading it until it knows. */
  protected kindLabel(report: WclReport): string {
    if (report.imported || this.jobActive(report)) {
      return '';
    }
    return report.kinds ? kindText(report.kinds) : 'Reading difficulties…';
  }

  protected countText(count: number): string {
    return count ? ` (${count})` : '';
  }

  /**
   * "Import Mythic logs" and "Import Heroic logs": a window asks first, saying how many logs and roughly how long
   * (owner, 2026-12-24). The imports then go on in the queue; the page can be closed.
   */
  protected async importKind(kind: 'mythic' | 'heroic'): Promise<void> {
    const items = this.reports().filter((report) => (kind === 'mythic' ? needsMythicImport(report) : needsHeroicImport(report)));
    if (!items.length) {
      return;
    }
    const question = `Import ${items.length} log${items.length === 1 ? '' : 's'} with `
      + `${kind === 'mythic' ? 'Mythic' : 'Heroic'} pulls? Roughly ${durationText(roughMinutes(items.length))}, and no `
      + 'faster than Warcraft Logs’ hourly allowance allows. Are you sure?';
    if (!confirm(question)) {
      return;
    }
    try {
      await this.api.importLogs(items.map((item) => ({ code: item.code, title: item.title })));
      this.selected.set(new Set());
      // The queue is read now rather than at the next check, so the work starts from this click.
      void this.queue.check();
    } catch (error) {
      this.error.set(toApiError(error));
    }
  }

  protected async toggleLive(): Promise<void> {
    try {
      this.live.set(await this.api.setLive<LiveStatus>(!this.live()?.enabled));
    } catch (error) {
      this.error.set(toApiError(error));
    }
  }

  protected async toggleAuto(): Promise<void> {
    try {
      this.auto.set(await this.api.setAutoImport<AutoStatus>(!this.auto()?.enabled));
    } catch (error) {
      this.error.set(toApiError(error));
    }
  }

  protected async refresh(): Promise<void> {
    await Promise.all([this.loadReports(true), this.loadPoints()]);
  }

  /** The count of the hour's points; when it can't be read, the line stays as it was. */
  protected async loadPoints(): Promise<void> {
    try {
      this.points.set(await this.api.wclPoints());
    } catch {
      // nothing to stop for
    }
  }

  protected async signOut(): Promise<void> {
    try {
      await this.api.signOutWarcraftLogs();
      this.data.set(null);
      this.selected.set(new Set());
      await this.loadReports();
    } catch (error) {
      this.error.set(toApiError(error));
    }
  }

  protected jobKey(job: ImportJob): string {
    return importJobKey(job);
  }

  /** A job's log, named by its guild too when the queue holds another guild's: the list is every guild's. */
  protected jobTitle(job: ImportJob): string {
    const context = this.context.context();
    const other = job.guild === context?.guild?.id
      ? ''
      : context?.guilds.find((guild) => guild.id === job.guild)?.label ?? '';
    const title = job.title || job.code;
    return other ? `${other}: ${title}` : title;
  }

  protected jobStatus(job: ImportJob): string {
    if (job.status === 'queued') {
      return 'Queued';
    }
    if (job.status === 'running') {
      return 'Importing…';
    }
    if (job.status === 'failed') {
      return 'Failed';
    }
    return job.update ? 'Updated' : 'Imported';
  }

  protected jobClass(job: ImportJob): string {
    if (job.status === 'queued') {
      return 'rr-badge--muted';
    }
    if (job.status === 'running') {
      return 'rr-badge--primary';
    }
    if (job.status === 'failed') {
      return 'rr-badge--danger';
    }
    return 'rr-badge--success';
  }

  protected statusText(report: WclReport): string {
    return report.job ? this.jobStatus(report.job) : report.imported ? 'Imported' : '';
  }

  protected statusClass(report: WclReport): string {
    return report.job ? this.jobClass(report.job) : 'rr-badge--success';
  }

  protected dateText(ms: number): string {
    return new Intl.DateTimeFormat('en-GB', {
      weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false,
    }).format(new Date(ms));
  }

  protected clock(iso: string | null | undefined): string {
    return iso ? clockText(iso) : '';
  }

  protected meta(report: WclReport): string {
    return [report.zone, report.owner || report.guild].filter(Boolean).join(' · ');
  }
}
