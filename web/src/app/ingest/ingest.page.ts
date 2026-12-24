import { ChangeDetectionStrategy, Component, DestroyRef, OnInit, computed, inject, signal } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { ApiError, ApiService, toApiError } from '../core/api';
import type { AutoStatus, LiveStatus, QueueRun, ReportsData, WclReport } from './ingest.model';

/** What the Ingest page says for how a signing in to Warcraft Logs went. */
type SignInOutcome = { text: string; bad: boolean };

const FAILED: SignInOutcome = { text: 'Warcraft Logs sign-in failed. Please try again.', bad: true };

/** By the outcome the site sends in the address (app/routers/wcl.py); one it doesn't know reads as a failure. */
const SIGN_IN_OUTCOME: Record<string, SignInOutcome> = {
  'signed-in': { text: 'Signed in to Warcraft Logs.', bad: false },
  cancelled: { text: 'Warcraft Logs sign-in was cancelled.', bad: true },
  failed: FAILED,
};

/** Ingest: the shown guild's Warcraft Logs reports, imports, live mode and auto-import. */
@Component({
  selector: 'app-ingest-page',
  templateUrl: './ingest.page.html',
  styleUrl: './ingest.page.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class IngestPage implements OnInit {
  private readonly api = inject(ApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);
  private timer: ReturnType<typeof setInterval> | null = null;
  private ticks = 0;
  private polling = false;

  protected readonly data = signal<ReportsData | null>(null);
  protected readonly live = signal<LiveStatus | null>(null);
  protected readonly auto = signal<AutoStatus | null>(null);
  protected readonly loading = signal(false);
  protected readonly error = signal<ApiError | null>(null);
  protected readonly queueActive = signal(false);
  protected readonly waiting = signal<string | null>(null);
  protected readonly selected = signal<Set<string>>(new Set());

  /** Where signing in to Warcraft Logs starts: it comes back to this page (app/routers/wcl.py). */
  protected readonly wclSignIn = `/auth/wcl/login?next=${encodeURIComponent('/live/#/ingest')}`;
  /** How that sign-in went, when the site sends the officer back here to hear it. */
  protected readonly notice = signal<SignInOutcome | null>(null);

  protected readonly selectedCount = computed(() => this.selected().size);
  protected readonly reports = computed(() => this.data()?.reports ?? []);

  ngOnInit(): void {
    this.readSignInOutcome();
    void this.loadReports();
    void this.loadLive();
    void this.loadAuto();
    this.timer = setInterval(() => void this.tick(), 5000);
    this.destroyRef.onDestroy(() => {
      if (this.timer) {
        clearInterval(this.timer);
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

  protected async loadReports(refresh = false): Promise<void> {
    this.loading.set(true);
    this.error.set(null);
    try {
      const data = await this.api.wclReports<ReportsData>(refresh);
      this.data.set(data);
      this.waiting.set(data.waiting_for_wcl ?? null);
    } catch (error) {
      this.error.set(toApiError(error));
    } finally {
      this.loading.set(false);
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

  protected async tick(): Promise<void> {
    if (this.polling) {
      return;
    }
    this.polling = true;
    try {
      this.ticks += 1;
      if (this.queueActive() || this.live()?.enabled) {
        await this.runQueue();
      }
      if (this.ticks % 6 === 0) {
        await this.loadLive();
      }
    } finally {
      this.polling = false;
    }
  }

  protected async runQueue(): Promise<void> {
    try {
      const run = await this.api.runImportQueue<QueueRun>();
      this.applyJobs(run.jobs);
      this.queueActive.set(run.active);
      this.waiting.set(run.waitingForWcl ?? null);
      if (!run.active && run.jobs.length) {
        await this.api.finishImports();
        await this.loadReports();
      }
    } catch (error) {
      this.error.set(toApiError(error));
    }
  }

  private applyJobs(jobs: QueueRun['jobs']): void {
    const byCode = new Map(jobs.map((job) => [job.code, job]));
    this.data.update((data) => data && {
      ...data,
      reports: (data.reports ?? []).map((report) => ({ ...report, job: byCode.get(report.code) ?? report.job })),
    });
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
      this.queueActive.set(true);
      await this.runQueue();
    } catch (error) {
      this.error.set(toApiError(error));
    }
  }

  protected async update(report: WclReport): Promise<void> {
    try {
      await this.api.importLogs([{ code: report.code, title: report.title, update: true }]);
      this.queueActive.set(true);
      await this.runQueue();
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
    await this.loadReports(true);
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

  protected statusText(report: WclReport): string {
    const job = report.job;
    if (job) {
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
    return report.imported ? 'Imported' : '';
  }

  protected statusClass(report: WclReport): string {
    const job = report.job;
    if (job?.status === 'queued') {
      return 'rr-badge--muted';
    }
    if (job?.status === 'running') {
      return 'rr-badge--primary';
    }
    if (job?.status === 'failed') {
      return 'rr-badge--danger';
    }
    return 'rr-badge--success';
  }

  protected dateText(ms: number): string {
    return new Intl.DateTimeFormat('en-GB', {
      weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false,
    }).format(new Date(ms));
  }

  protected clock(iso: string | null | undefined): string {
    return iso ? new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', hour12: false }).format(new Date(iso)) : '';
  }

  protected meta(report: WclReport): string {
    return [report.zone, report.owner || report.guild].filter(Boolean).join(' · ');
  }

  protected progressText(): string {
    const jobs = this.reports().map((report) => report.job).filter((job): job is NonNullable<typeof job> => !!job);
    const active = jobs.filter((job) => job.status === 'queued' || job.status === 'running').length;
    const finished = jobs.filter((job) => job.status === 'done' || job.status === 'failed').length;
    return active ? `${finished}/${jobs.length}` : '';
  }
}
