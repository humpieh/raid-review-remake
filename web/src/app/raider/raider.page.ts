import { ChangeDetectionStrategy, Component, DestroyRef, OnInit, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, ParamMap, Params, Router, RouterLink } from '@angular/router';
import { DomSanitizer, SafeHtml } from '@angular/platform-browser';
import { combineLatest } from 'rxjs';
import { ApiError, ApiService, toApiError } from '../core/api';
import { RoleIconComponent } from '../shared/role-icon.component';
import type { BossSummary, DeathTimelineEntry, ImproveState, ParseRow, RaiderPageData } from './raider.model';

type Tab = 'overview' | 'parses' | 'timeline' | 'mechanics' | 'tools' | 'improve';

/**
 * One raider's page: the overview, parses, death timeline, mechanics and tool usage from
 * GET /api/raiders/{id}. The tab lives in the URL so a link can open one directly.
 */
@Component({
  selector: 'app-raider-page',
  imports: [RouterLink, RoleIconComponent],
  templateUrl: './raider.page.html',
  styleUrl: './raider.page.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class RaiderPage implements OnInit {
  private readonly api = inject(ApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly sanitizer = inject(DomSanitizer);
  private readonly destroyRef = inject(DestroyRef);
  private improveTimer: ReturnType<typeof setTimeout> | null = null;

  protected readonly data = signal<RaiderPageData | null>(null);
  protected readonly loading = signal(false);
  protected readonly error = signal<ApiError | null>(null);
  protected readonly tab = signal<Tab>('overview');
  protected readonly openMechanics = signal<Set<string>>(new Set());
  protected readonly openCasts = signal<Set<number>>(new Set());
  protected readonly raiderId = signal('');
  protected readonly improveBoss = signal('');
  protected readonly improveState = signal<ImproveState | null>(null);
  protected readonly improveLoading = signal(false);
  protected readonly improveSaving = signal(false);
  protected readonly improveError = signal<string | null>(null);
  protected readonly editOpen = signal(false);
  protected readonly editRole = signal('');
  protected readonly editSpec = signal('');
  protected readonly actionError = signal<string | null>(null);
  protected readonly trustedHtml = computed<SafeHtml>(() =>
    this.sanitizer.bypassSecurityTrustHtml(this.improveState()?.html ?? ''),
  );

  protected readonly tabs: { key: Tab; label: string }[] = [
    { key: 'overview', label: 'Overview' },
    { key: 'parses', label: 'Parses' },
    { key: 'timeline', label: 'Death Timeline' },
    { key: 'mechanics', label: 'Mechanics' },
    { key: 'tools', label: 'Defensives & Pots' },
    { key: 'improve', label: 'Improve' },
  ];

  ngOnInit(): void {
    this.destroyRef.onDestroy(() => this.clearImproveTimer());
    combineLatest([this.route.paramMap, this.route.queryParams])
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe(([params, query]) => void this.load(params, query));
  }

  protected async load(params: ParamMap, query: Params): Promise<void> {
    const id = params.get('id') ?? '';
    this.raiderId.set(id);
    const tab = param(query, 'tab');
    this.tab.set(isTab(tab) ? tab : 'overview');
    this.loading.set(true);
    this.error.set(null);
    try {
      const data = await this.api.raider<RaiderPageData>(id, { tier_id: param(query, 'tier_id') });
      this.data.set(data);
      if (this.tab() === 'improve' && !this.improveBoss()) {
        const first = data.boss_summary[0]?.boss_name;
        if (first) {
          this.improveBoss.set(first);
          void this.loadImprove();
        }
      }
    } catch (error) {
      this.error.set(toApiError(error));
    } finally {
      this.loading.set(false);
    }
  }

  protected setTab(tab: Tab): void {
    void this.router.navigate(['/raiders', this.raiderId()], {
      queryParams: { ...this.route.snapshot.queryParams, tab },
    });
  }

  protected onTierChange(value: string): void {
    this.improveBoss.set('');
    this.improveState.set(null);
    this.clearImproveTimer();
    void this.router.navigate(['/raiders', this.raiderId()], {
      queryParams: { tier_id: value || null },
    });
  }

  protected selectImproveBoss(boss: string): void {
    this.improveBoss.set(boss);
    this.improveState.set(null);
    this.improveError.set(null);
    if (boss) {
      void this.loadImprove();
    } else {
      this.clearImproveTimer();
    }
  }

  protected async loadImprove(): Promise<void> {
    const boss = this.improveBoss();
    if (!boss) {
      return;
    }
    this.clearImproveTimer();
    this.improveLoading.set(true);
    this.improveError.set(null);
    try {
      const state = await this.api.improveState<ImproveState>(this.raiderId(), boss);
      this.improveState.set(state);
      if (state.status === 'queued' && state.start) {
        await this.runImprove();
      } else if (state.status === 'queued' || state.status === 'running') {
        this.scheduleImprove();
      }
    } catch (error) {
      this.improveError.set(toApiError(error).message);
    } finally {
      this.improveLoading.set(false);
    }
  }

  protected async runImprove(): Promise<void> {
    const boss = this.improveBoss();
    if (!boss) {
      return;
    }
    this.clearImproveTimer();
    this.improveSaving.set(true);
    this.improveError.set(null);
    try {
      const state = await this.api.startImprove<ImproveState>(this.raiderId(), boss);
      this.improveState.set(state);
      if (state.status === 'queued' || state.status === 'running') {
        this.scheduleImprove();
      }
    } catch (error) {
      this.improveError.set(toApiError(error).message);
    } finally {
      this.improveSaving.set(false);
    }
  }

  protected improveButtonLabel(): string {
    const status = this.improveState()?.status;
    if (this.improveSaving()) {
      return 'Analysing…';
    }
    return status === 'done' || status === 'failed' ? 'Update' : 'Analyse';
  }

  protected improveStatusText(): string {
    const state = this.improveState();
    if (!state) {
      return '';
    }
    if (state.status === 'queued') {
      return state.message || 'Queued…';
    }
    if (state.status === 'running') {
      return state.message || 'Analysing…';
    }
    return '';
  }

  private scheduleImprove(): void {
    this.clearImproveTimer();
    this.improveTimer = setTimeout(() => void this.loadImprove(), 5000);
  }

  private clearImproveTimer(): void {
    if (this.improveTimer) {
      clearTimeout(this.improveTimer);
      this.improveTimer = null;
    }
  }

  protected reload(): void {
    void this.load(this.route.snapshot.paramMap, this.route.snapshot.queryParams);
  }

  protected toggleMechanic(groupKey: string): void {
    this.openMechanics.update((open) => {
      const next = new Set(open);
      if (next.has(groupKey)) {
        next.delete(groupKey);
      } else {
        next.add(groupKey);
      }
      return next;
    });
  }

  protected isMechanicOpen(groupKey: string): boolean {
    return this.openMechanics().has(groupKey);
  }

  protected toggleCast(index: number): void {
    this.openCasts.update((open) => {
      const next = new Set(open);
      if (next.has(index)) {
        next.delete(index);
      } else {
        next.add(index);
      }
      return next;
    });
  }

  protected isCastOpen(index: number): boolean {
    return this.openCasts().has(index);
  }

  protected rate(boss: BossSummary): number | null {
    return boss.wipes ? boss.deaths / boss.wipes : null;
  }

  protected rateText(value: number | null): string {
    return value == null ? '—' : value.toFixed(2);
  }

  protected best(row: ParseRow): number | null {
    return row.kills.length ? Math.max(...row.kills.map((kill) => kill.parse)) : null;
  }

  protected median(row: ParseRow): number | null {
    if (!row.kills.length) {
      return null;
    }
    const sorted = row.kills.map((kill) => kill.parse).sort((a, b) => a - b);
    const middle = Math.floor(sorted.length / 2);
    return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
  }

  protected metrics(): string {
    const metrics = new Set<string>();
    for (const row of this.data()?.parse_rows ?? []) {
      for (const kill of row.kills) {
        metrics.add(kill.metric.toUpperCase());
      }
    }
    return [...metrics].join(' / ');
  }

  protected parseClass(parse: number): string {
    if (parse >= 100) {
      return 'rr-parse--gold';
    }
    if (parse >= 99) {
      return 'rr-parse--pink';
    }
    if (parse >= 95) {
      return 'rr-parse--orange';
    }
    if (parse >= 75) {
      return 'rr-parse--purple';
    }
    if (parse >= 50) {
      return 'rr-parse--blue';
    }
    if (parse >= 25) {
      return 'rr-parse--green';
    }
    return 'rr-parse--grey';
  }

  protected shortNum(value: number): string {
    if (value >= 1_000_000) {
      return `${(value / 1_000_000).toFixed(1)}M`;
    }
    if (value >= 10_000) {
      return `${Math.round(value / 1_000)}K`;
    }
    if (value >= 1_000) {
      return `${(value / 1_000).toFixed(1)}K`;
    }
    return String(Math.round(value));
  }

  protected formatAmount(value: number | null): string {
    return value == null ? '' : Math.round(value).toLocaleString('en-US').replace(/,/g, ' ');
  }

  protected formatParse(value: number | null): string {
    return value == null ? '—' : value.toFixed(0);
  }

  protected groupKey(boss: string, key: string): string {
    return `${boss}|${key}`;
  }

  protected classSlug(name: string | null): string {
    return (name ?? 'unknown').trim().toLowerCase().replace(/\s+/g, '-');
  }

  protected selectValue(event: Event): string {
    return (event.target as HTMLSelectElement).value;
  }

  protected inputValue(event: Event): string {
    return (event.target as HTMLInputElement).value;
  }

  protected openEdit(): void {
    const raider = this.data()?.raider;
    if (!raider) {
      return;
    }
    this.editRole.set(raider.role ?? '');
    this.editSpec.set(raider.spec_name ?? '');
    this.actionError.set(null);
    this.editOpen.set(true);
  }

  protected async saveEdit(): Promise<void> {
    const id = this.raiderId();
    try {
      await this.api.updateRaider(id, this.editRole(), this.editSpec());
      this.editOpen.set(false);
      await this.load(this.route.snapshot.paramMap, this.route.snapshot.queryParams);
    } catch (error) {
      this.actionError.set(toApiError(error).message);
    }
  }

  protected async toggleActive(): Promise<void> {
    const raider = this.data()?.raider;
    if (!raider) {
      return;
    }
    try {
      if (raider.is_active) {
        await this.api.hideRaider(raider.id);
      } else {
        await this.api.reactivateRaider(raider.id);
      }
      await this.load(this.route.snapshot.paramMap, this.route.snapshot.queryParams);
    } catch (error) {
      this.actionError.set(toApiError(error).message);
    }
  }
}

function param(params: Params, key: string): string | undefined {
  const value = params[key];
  return typeof value === 'string' && value ? value : undefined;
}

function isTab(value: string | undefined): value is Tab {
  return value === 'overview' || value === 'parses' || value === 'timeline' || value === 'mechanics'
    || value === 'tools' || value === 'improve';
}
