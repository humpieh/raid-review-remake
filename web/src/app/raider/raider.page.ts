import { ChangeDetectionStrategy, Component, DestroyRef, OnInit, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, ParamMap, Params, Router, RouterLink } from '@angular/router';
import { combineLatest } from 'rxjs';
import { ApiError, ApiService, toApiError } from '../core/api';
import { FilterBarComponent } from '../shared/filter-bar.component';
import { RoleIconComponent } from '../shared/role-icon.component';
import { median as medianOf, parseClass as parseBand, shortNum as short, wholeParse } from './format';
import { ImproveTabComponent } from './improve/improve-tab.component';
import type { ImproveResultState } from './improve/improve.model';
import type {
  BossSummary,
  CastTimelineEntry,
  DeathTimelineEntry,
  ImproveState,
  MechanicGroup,
  ParseRow,
  RaiderPageData,
} from './raider.model';

type Tab = 'overview' | 'parses' | 'timeline' | 'mechanics' | 'tools' | 'improve';

/** One row of the Overview's boss table: a boss and its counts for the night shown (else the tier's). */
interface BossRow {
  boss: BossSummary;
  pulls: number;
  deaths: number;
  wipes: number;
  caused: number;
  /** Deaths per wipe pull; null without a wipe pull. */
  rate: number | null;
  /** The rate's badge colour against the raid's rate; null without a rate. */
  tone: 'success' | 'warning' | 'danger' | null;
}
import { GuideLinkComponent } from '../guides/guide-link.component';

/**
 * One raider's page: the overview, parses, death timeline, mechanics and tool usage from
 * GET /api/raiders/{id}, and the Improve tab (improve/) from its own two routes. The tab lives in the URL so a
 * link can open one directly, and so do the raid night and boss filters: the server sends every tab whole and
 * the page narrows them itself.
 */
@Component({
  selector: 'app-raider-page',
  imports: [RouterLink, GuideLinkComponent, FilterBarComponent, RoleIconComponent, ImproveTabComponent],   // the Improve tab's is a deferred dependency
  templateUrl: './raider.page.html',
  styleUrl: './raider.page.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class RaiderPage implements OnInit {
  private readonly api = inject(ApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);
  private improveTimer: ReturnType<typeof setTimeout> | null = null;
  /** What the page last asked the server for: the raider, the tier and the tab in the address. */
  private loadedKey = '';

  protected readonly data = signal<RaiderPageData | null>(null);
  protected readonly loading = signal(false);
  protected readonly error = signal<ApiError | null>(null);
  protected readonly tab = signal<Tab>('overview');
  /** The filters as the address has them. The server takes neither: the page applies them to what it loaded. */
  private readonly queryNight = signal('');
  private readonly queryBoss = signal('');

  /** The night shown: the address's, while it is one of the tier's. */
  protected readonly night = computed(() => {
    const night = this.queryNight();
    return this.data()?.raid_nights.includes(night) ? night : '';
  });

  /** The bosses the Boss select offers: the raider's, or only those of the night shown. */
  protected readonly nightBosses = computed(() => {
    const data = this.data();
    const night = this.night();
    if (!data) {
      return [];
    }
    return night
      ? data.boss_names.filter((name) => data.boss_nights[name]?.includes(night))
      : data.boss_names;
  });

  /** The boss shown: the address's, while it is one the raider pulled on the night shown. */
  protected readonly boss = computed(() => {
    const boss = this.queryBoss();
    return this.nightBosses().includes(boss) ? boss : '';
  });

  /** The Overview's boss table, its counts taken for the night shown: the server page's renderBossRow. */
  protected readonly bossRows = computed<BossRow[]>(() => {
    const data = this.data();
    if (!data) {
      return [];
    }
    const night = this.night();
    const boss = this.boss();
    const rows: BossRow[] = [];
    for (const summary of data.boss_summary) {
      if ((night && !summary.nights.includes(night)) || (boss && summary.boss_name !== boss)) {
        continue;
      }
      const pulls = night ? summary.night_pulls[night] ?? 0 : summary.pulls;
      const deaths = night ? summary.night_deaths[night] ?? 0 : summary.deaths;
      const wipes = night ? summary.night_wipes[night] ?? 0 : summary.wipes;
      const rate = wipes ? deaths / wipes : null;
      rows.push({
        boss: summary,
        pulls,
        deaths,
        wipes,
        caused: night ? summary.night_caused[night] ?? 0 : summary.caused,
        rate,
        tone: rate == null ? null : rateTone(rate, summary.raid_rate),
      });
    }
    return rows;
  });

  /** The Parses table: a row shown keeps only the kills of the night shown, so best, median and the count follow. */
  protected readonly parseRows = computed<ParseRow[]>(() => {
    const data = this.data();
    if (!data) {
      return [];
    }
    const night = this.night();
    const boss = this.boss();
    const rows: ParseRow[] = [];
    for (const row of data.parse_rows) {
      if ((night && !row.nights.includes(night)) || (boss && row.boss_name !== boss)) {
        continue;
      }
      // A new row with the fewer kills: what the server sent stays as it was.
      rows.push(night ? { ...row, kills: row.kills.filter((kill) => kill.night === night) } : row);
    }
    return rows;
  });

  protected readonly deaths = computed<DeathTimelineEntry[]>(() => {
    const data = this.data();
    if (!data) {
      return [];
    }
    const night = this.night();
    const boss = this.boss();
    return data.death_timeline.filter((death) => shown(death.date, death.boss, night, boss));
  });

  protected readonly casts = computed<CastTimelineEntry[]>(() => {
    const data = this.data();
    if (!data) {
      return [];
    }
    const night = this.night();
    const boss = this.boss();
    return data.cast_timeline.filter((cast) => shown(cast.date, cast.boss, night, boss));
  });

  /** The Mechanics table: the hits of the night shown, counted again, and only the groups of the boss shown. */
  protected readonly mechanicGroups = computed<MechanicGroup[]>(() => {
    const data = this.data();
    if (!data) {
      return [];
    }
    const night = this.night();
    const boss = this.boss();
    const groups: MechanicGroup[] = [];
    for (const group of data.mechanic_groups) {
      const hits = night ? group.hits.filter((hit) => hit.date === night) : group.hits;
      // As on the server page: a group without a hit on the night shown is left out, and so is another boss's.
      if (!hits.length || (boss && group.boss !== boss)) {
        continue;
      }
      groups.push(
        hits === group.hits
          ? group
          : { ...group, hits, damage: hits.reduce((sum, hit) => sum + (hit.damage ?? 0), 0) },
      );
    }
    return groups;
  });

  protected readonly openMechanics = signal<Set<string>>(new Set());
  protected readonly openCasts = signal<Set<string>>(new Set());
  protected readonly raiderId = signal('');
  protected readonly improveBoss = signal('');
  protected readonly improveState = signal<ImproveState | null>(null);
  /** The done analysis's result (GET /api/raiders/{id}/improve/result); null until it is read, or in any other state. */
  protected readonly improveResult = signal<ImproveResultState | null>(null);
  protected readonly improveLoading = signal(false);
  protected readonly improveSaving = signal(false);
  protected readonly improveError = signal<string | null>(null);
  protected readonly editOpen = signal(false);
  protected readonly editRole = signal('');
  protected readonly editSpec = signal('');
  protected readonly actionError = signal<string | null>(null);

  /** The parse of each of their kills on the Improve tab's boss, as the Parses tab lists them: its scope line's median. */
  protected readonly improveKills = computed<number[]>(() => {
    const row = this.data()?.parse_rows.find((candidate) => candidate.boss_name === this.improveBoss());
    return row?.kills.map((kill) => kill.parse) ?? [];
  });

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
      .subscribe(([params, query]) => this.onRoute(params, query));
  }

  /**
   * Every change of the address. The night and the boss only narrow what the page already shows, as on the
   * upstream page; when anything else in the address changed, the page asks for its data again.
   */
  private onRoute(params: ParamMap, query: Params): void {
    const tab = param(query, 'tab');
    this.tab.set(isTab(tab) ? tab : 'overview');
    this.queryNight.set(param(query, 'night') ?? '');
    this.queryBoss.set(param(query, 'boss') ?? '');
    const key = JSON.stringify([params.get('id'), param(query, 'tier_id'), this.tab()]);
    if (key !== this.loadedKey || !this.data()) {
      this.loadedKey = key;
      void this.load(params, query);
    }
  }

  protected async load(params: ParamMap, query: Params): Promise<void> {
    const id = params.get('id') ?? '';
    if (id !== this.raiderId()) {
      this.resetImprove();   // another raider: the tab starts over; the previous raider's analysis is not theirs
    }
    this.raiderId.set(id);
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

  /** Another tier: the address starts over, so the night and the boss go with the tab, as on the server page. */
  protected onTierChange(value: string): void {
    this.resetImprove();
    void this.router.navigate(['/raiders', this.raiderId()], {
      queryParams: { tier_id: value || null },
    });
  }

  protected onNightChange(value: string): void {
    // A boss picked stays picked on a night it was pulled; on another the Boss select has let it go, as there.
    const boss = this.boss();
    const pulled = boss && (!value || this.data()?.boss_nights[boss]?.includes(value));
    void this.router.navigate(['/raiders', this.raiderId()], {
      queryParams: { ...this.route.snapshot.queryParams, night: value || null, boss: pulled ? boss : null },
    });
  }

  protected onBossChange(value: string): void {
    void this.router.navigate(['/raiders', this.raiderId()], {
      queryParams: { ...this.route.snapshot.queryParams, boss: value || null },
    });
  }

  /** The bar's Reset: the tier, the night and the boss go, as there; the tab stays. */
  protected clearFilters(): void {
    const query = this.route.snapshot.queryParams;
    const picked = Number(param(query, 'tier_id'));
    const current = this.data()?.all_tiers.find((tier) => tier.is_current)?.id;
    // A tier other than the current one dropped is a change of tier: the Improve tab starts over, as above.
    if (picked && picked !== current) {
      this.resetImprove();
    }
    void this.router.navigate(['/raiders', this.raiderId()], {
      queryParams: { ...query, tier_id: null, night: null, boss: null },
    });
  }

  /** The Improve tab's boss, result and message belong to a raider and a tier: another of either starts it
   * over. A request out for the old raider or boss answers to nobody (loadImprove and runImprove check both). */
  private resetImprove(): void {
    this.improveBoss.set('');
    this.improveState.set(null);
    this.improveResult.set(null);
    this.improveError.set(null);
    this.clearImproveTimer();
    this.improveLoading.set(false);
    this.improveSaving.set(false);
  }

  protected selectImproveBoss(boss: string): void {
    this.improveBoss.set(boss);
    this.improveState.set(null);
    this.improveResult.set(null);
    this.improveError.set(null);
    // A request out for the boss unpicked answers to nobody (loadImprove and runImprove check the boss): the
    // tab isn't waiting for it.
    this.clearImproveTimer();
    this.improveLoading.set(false);
    this.improveSaving.set(false);
    if (boss) {
      void this.loadImprove();
    }
  }

  /** Whether the Improve tab still shows this raider's boss: two raiders of a raid share their bosses, so an
   *  answer has to match both to be shown. */
  private improveIsFor(raider: string, boss: string): boolean {
    return this.raiderId() === raider && this.improveBoss() === boss;
  }

  protected async loadImprove(): Promise<void> {
    const boss = this.improveBoss();
    if (!boss) {
      return;
    }
    const raider = this.raiderId();
    this.clearImproveTimer();
    this.improveLoading.set(true);
    this.improveError.set(null);
    try {
      const state = await this.api.improveState<ImproveState>(raider, boss);
      if (!this.improveIsFor(raider, boss)) {
        return;               // another raider or boss was opened meanwhile: that one's answer is the one shown
      }
      this.improveState.set(state);
      this.improveResult.set(null);
      if (state.status === 'done') {
        await this.loadImproveResult(raider, boss);
      } else if (state.status === 'queued' && state.start) {
        await this.runImprove();
      } else if (state.status === 'queued' || state.status === 'running') {
        this.scheduleImprove();
      }
    } catch (error) {
      if (this.improveIsFor(raider, boss)) {
        this.improveError.set(toApiError(error).message);
      }
    } finally {
      if (this.improveIsFor(raider, boss)) {
        this.improveLoading.set(false);
      }
    }
  }

  /** The done analysis's document for the boss (GET /api/raiders/{id}/improve/result), which the tab shows. */
  private async loadImproveResult(raider: string, boss: string): Promise<void> {
    const result = await this.api.improveResult<ImproveResultState>(raider, boss);
    if (this.improveIsFor(raider, boss)) {
      this.improveResult.set(result);
    }
  }

  protected async runImprove(): Promise<void> {
    const boss = this.improveBoss();
    if (!boss) {
      return;
    }
    const raider = this.raiderId();
    this.clearImproveTimer();
    this.improveSaving.set(true);
    this.improveError.set(null);
    try {
      const state = await this.api.startImprove<ImproveState>(raider, boss);
      if (!this.improveIsFor(raider, boss)) {
        return;
      }
      this.improveState.set(state);
      this.improveResult.set(null);
      if (state.status === 'done') {
        // Hosted, the analysis ran in that request: its result is read next.
        await this.loadImproveResult(raider, boss);
      } else if (state.status === 'queued' || state.status === 'running') {
        this.scheduleImprove();
      }
    } catch (error) {
      if (this.improveIsFor(raider, boss)) {
        this.improveError.set(toApiError(error).message);
      }
    } finally {
      if (this.improveIsFor(raider, boss)) {
        this.improveSaving.set(false);
      }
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

  /**
   * What tells one cast row of the Defensives & Pots table from another, and keeps its open state through the
   * filters: the server groups the casts of a pull by ability and type, and the link names the report, the
   * pull and the moment of the group's first use.
   */
  protected castKey(cast: CastTimelineEntry): string {
    return `${cast.link}|${cast.type}|${cast.ability}`;
  }

  protected toggleCast(key: string): void {
    this.openCasts.update((open) => {
      const next = new Set(open);
      if (next.has(key)) {
        next.delete(key);
      } else {
        next.add(key);
      }
      return next;
    });
  }

  protected isCastOpen(key: string): boolean {
    return this.openCasts().has(key);
  }

  protected rateText(value: number | null): string {
    return value == null ? '—' : value.toFixed(2);
  }

  protected best(row: ParseRow): number | null {
    return row.kills.length ? Math.max(...row.kills.map((kill) => kill.parse)) : null;
  }

  protected median(row: ParseRow): number | null {
    return medianOf(row.kills.map((kill) => kill.parse));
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

  /** A parse's Warcraft Logs colour band (format.ts), as the Parses tab's chips and the Improve tab's median take it. */
  protected readonly parseClass = parseBand;

  protected readonly shortNum = short;

  protected formatAmount(value: number | null): string {
    return value == null ? '' : Math.round(value).toLocaleString('en-US').replace(/,/g, ' ');
  }

  protected formatParse(value: number | null): string {
    return value == null ? '—' : String(wholeParse(value));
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

/** Whether a row from the night `date` and the boss `boss` is shown: the server page's `nightOk && bossOk`. */
function shown(date: string | null, boss: string, night: string, chosen: string): boolean {
  return (!night || date === night) && (!chosen || boss === chosen);
}

/**
 * The colour of a deaths-per-wipe rate against the raid's on that boss, as the server page's renderBossRow
 * ranks it: at or below it green, up to one and a half times it yellow, above that red.
 */
function rateTone(rate: number, raidRate: number): 'success' | 'warning' | 'danger' {
  return rate <= raidRate ? 'success' : rate <= raidRate * 1.5 ? 'warning' : 'danger';
}

function isTab(value: string | undefined): value is Tab {
  return value === 'overview' || value === 'parses' || value === 'timeline' || value === 'mechanics'
    || value === 'tools' || value === 'improve';
}
