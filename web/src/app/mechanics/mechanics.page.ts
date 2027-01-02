import { ChangeDetectionStrategy, Component, DestroyRef, OnInit, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Params, Router, RouterLink } from '@angular/router';
import { ApiError, ApiService, toApiError } from '../core/api';
import { DEFAULT_MIN_PULLS, FilterBarComponent } from '../shared/filter-bar.component';
import { compareValues } from '../shared/table-sort';
import type { MechanicRow, MechanicsData, MechanicsSection } from './mechanics.model';

/** What a boss card's table can be sorted by: its fixed columns, or one mechanic's column (`mech:<key>`). */
type SortKey = 'player' | 'pulls' | 'total' | 'perPull' | 'damage' | `mech:${string}`;
import { GuideLinkComponent } from '../guides/guide-link.component';

/**
 * The Mechanics page: every hit each raider took from the tracked boss mechanics, from GET /api/mechanics.
 * A mechanic chip narrows a boss card to that mechanic, as the server page's chips do.
 */
@Component({
  selector: 'app-mechanics-page',
  imports: [RouterLink, GuideLinkComponent, FilterBarComponent],
  templateUrl: './mechanics.page.html',
  styleUrl: './mechanics.page.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class MechanicsPage implements OnInit {
  private readonly api = inject(ApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly data = signal<MechanicsData | null>(null);
  protected readonly loading = signal(false);
  protected readonly error = signal<ApiError | null>(null);
  protected readonly openBosses = signal<Set<string>>(new Set());
  protected readonly selectedMechanic = signal<string | null>(null);
  /**
   * The minimum of pulls on a boss for hits per pull to be judged (owner, 2026-12-25: any number picked in the
   * filter bar, 0 for everyone); under it the rate is left blank and the raw hits stay. Kept in the address.
   */
  protected readonly minPulls = signal(DEFAULT_MIN_PULLS);
  /** The filters the list on screen was read with, to tell a change of only the minimum of pulls. */
  private listQuery: string | null = null;
  /** The header clicked last in each boss card, and its direction (the old page's tables sort each on their own). */
  protected readonly sortKeys = signal<Record<string, SortKey>>({});
  protected readonly sortAscs = signal<Record<string, boolean>>({});
  /** Set before the list is read again because a chip was clicked: `load` then leaves the open cards open. */
  private keepOpen = false;

  ngOnInit(): void {
    this.route.queryParams.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((params) => {
      this.minPulls.set(minPullsOf(params));
      const list = [param(params, 'tier_id'), param(params, 'night'), param(params, 'boss'), param(params, 'mech')].join('|');
      if (this.data() && list === this.listQuery) {
        return; // only the minimum of pulls changed: the rows are on screen already
      }
      this.listQuery = list;
      void this.load(params);
    });
  }

  protected async load(params: Params): Promise<void> {
    const keepOpen = this.keepOpen;   // a chip click reads the list again: the cards stay as they are
    this.keepOpen = false;
    this.minPulls.set(minPullsOf(params));
    this.loading.set(true);
    this.error.set(null);
    try {
      const data = await this.api.mechanics<MechanicsData>({
        tier_id: param(params, 'tier_id'),
        night: param(params, 'night'),
        boss: param(params, 'boss'),
      });
      this.data.set(data);
      this.openBosses.set(new Set(keepOpen
        ? [...this.openBosses()].filter((boss) => data.sections.some((section) => section.boss === boss))
        : data.selected_boss ? [data.selected_boss] : []));
      this.selectedMechanic.set(param(params, 'mech') ?? null);
    } catch (error) {
      this.error.set(toApiError(error));
    } finally {
      this.loading.set(false);
    }
  }

  protected onTierChange(value: string): void {
    void this.router.navigate(['/mechanics'], { queryParams: { tier_id: value || null } });
  }

  protected onNightChange(value: string): void {
    void this.router.navigate(['/mechanics'], {
      queryParams: { ...this.route.snapshot.queryParams, night: value || null, boss: null, mech: null },
    });
  }

  protected onBossChange(value: string): void {
    void this.router.navigate(['/mechanics'], {
      queryParams: { ...this.route.snapshot.queryParams, boss: value || null, mech: null },
    });
  }

  protected clearFilters(): void {
    void this.router.navigate(['/mechanics']);
  }

  protected reload(): void {
    void this.load(this.route.snapshot.queryParams);
  }

  protected toggleBoss(boss: string): void {
    this.openBosses.update((open) => {
      const next = new Set(open);
      if (next.has(boss)) {
        next.delete(boss);
      } else {
        next.add(boss);
      }
      return next;
    });
  }

  protected isBossOpen(boss: string): boolean {
    return this.openBosses().has(boss);
  }

  protected toggleMechanic(key: string): void {
    const next = this.selectedMechanic() === key ? null : key;
    this.selectedMechanic.set(next);
    if (next !== param(this.route.snapshot.queryParams, 'mech')) {
      this.keepOpen = true;   // the list is read again for the chip: leave the open cards open
    }
    void this.router.navigate([], {
      relativeTo: this.route,
      queryParams: { ...this.route.snapshot.queryParams, mech: next },
      queryParamsHandling: 'merge',
    });
  }

  protected visibleMechanics(section: MechanicsSection) {
    const selected = this.selectedMechanic();
    return selected ? section.mechanics.filter((mechanic) => mechanic.key === selected) : section.mechanics;
  }

  protected count(row: MechanicRow, key: string): number | null {
    return row.counts[key] ?? null;
  }

  protected countPerPull(row: MechanicRow, key: string): string {
    const count = row.counts[key];
    if (count == null) {
      return 'Not counted for this role';
    }
    if (this.tooFew(row)) {
      return 'Too few pulls to judge';
    }
    return row.pulls ? `${(count / row.pulls).toFixed(2)} per pull` : '—';
  }

  /** Fewer pulls on this boss than the minimum picked: a rate over them would mislead (two hits in one pull). */
  protected tooFew(row: MechanicRow): boolean {
    return row.pulls < this.minPulls();
  }

  protected tooFewTitle(): string {
    return `Too few pulls to judge: under ${this.minPulls()} pulls on this boss`;
  }

  /** The minimum typed in the filter bar goes into the page's address, as the other filters do. */
  protected onMinPulls(pulls: number): void {
    void this.router.navigate([], {
      relativeTo: this.route,
      queryParams: { ...this.route.snapshot.queryParams, min_pulls: pulls === DEFAULT_MIN_PULLS ? null : pulls },
      queryParamsHandling: 'merge',
    });
  }

  protected perPullText(row: MechanicRow): string {
    const value = this.perPull(row);
    return value == null ? '—' : value.toFixed(2);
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

  protected total(row: MechanicRow): number {
    const selected = this.selectedMechanic();
    if (!selected) {
      return row.total;
    }
    return row.counts[selected] ?? 0;
  }

  protected perPull(row: MechanicRow): number | null {
    const selected = this.selectedMechanic();
    if (!selected) {
      return row.per_pull;
    }
    const count = row.counts[selected];
    return count == null || !row.pulls ? null : count / row.pulls;
  }

  protected damage(row: MechanicRow): number {
    const selected = this.selectedMechanic();
    return selected ? row.damage_by[selected] ?? 0 : row.damage;
  }

  protected damagePerPull(row: MechanicRow): number | null {
    const selected = this.selectedMechanic();
    if (!selected) {
      return row.damage_per_pull;
    }
    return row.pulls ? (row.damage_by[selected] ?? 0) / row.pulls : null;
  }

  /** A mechanic's column, as the sort key of it. */
  protected mechKey(key: string): SortKey {
    return `mech:${key}`;
  }

  protected toggleSort(boss: string, key: SortKey): void {
    if (this.sortKeys()[boss] === key) {
      this.sortAscs.update((ascs) => ({ ...ascs, [boss]: !(ascs[boss] ?? true) }));
    } else {
      this.sortKeys.update((keys) => ({ ...keys, [boss]: key }));
      this.sortAscs.update((ascs) => ({ ...ascs, [boss]: true }));
    }
  }

  protected sortIcon(boss: string, key: SortKey): string {
    if (this.sortKeys()[boss] !== key) {
      return '⇅';
    }
    return this.sortAscs()[boss] === false ? '↓' : '↑';
  }

  /** A boss card's rows: by the header clicked last (as long as that column is showing), else by the mechanic
   * chip picked (most hits first), else as they came. */
  protected sortedRows(section: MechanicsSection): MechanicRow[] {
    const selected = this.selectedMechanic();
    const key = this.sortKeys()[section.boss];
    const showing = key && (!key.startsWith('mech:') || this.visibleMechanics(section).some((mechanic) => `mech:${mechanic.key}` === key));
    if (key && showing) {
      const asc = this.sortAscs()[section.boss] ?? true;
      return section.rows
        .slice()
        .sort((a, b) => {
          const compared = compareValues(this.sortValue(a, key), this.sortValue(b, key));
          return asc ? compared : -compared;
        });
    }
    if (!selected) {
      return section.rows;
    }
    return section.rows
      .slice()
      .sort((a, b) => (b.counts[selected] ?? -1) - (a.counts[selected] ?? -1));
  }

  /** What a column shows for a row, as a number or a word to sort by. */
  private sortValue(row: MechanicRow, key: SortKey): string | number {
    if (key.startsWith('mech:')) {
      return row.counts[key.slice('mech:'.length)] ?? -1;
    }
    switch (key) {
      case 'player':
        return row.raider.name.toLowerCase();
      case 'pulls':
        return row.pulls;
      case 'total':
        return this.total(row);
      case 'perPull':
        return this.tooFew(row) ? -1 : (this.perPull(row) ?? -1);
      case 'damage':
        return this.damage(row);
      default:
        return -1;
    }
  }

  protected badgeClass(count: number): string {
    if (count === 0) {
      return 'rr-badge--success';
    }
    return count < 3 ? 'rr-badge--warning' : 'rr-badge--danger';
  }

  protected classSlug(name: string | null): string {
    return (name ?? 'unknown').trim().toLowerCase().replace(/\s+/g, '-');
  }
}

function param(params: Params, key: string): string | undefined {
  const value = params[key];
  return typeof value === 'string' && value ? value : undefined;
}

/** The minimum of pulls in the page's address (any number); the usual 10 when it says nothing. */
function minPullsOf(params: Params): number {
  const raw = param(params, 'min_pulls');
  if (raw == null) {
    return DEFAULT_MIN_PULLS;
  }
  const pulls = Number(raw);
  return Number.isFinite(pulls) && pulls >= 0 ? Math.floor(pulls) : DEFAULT_MIN_PULLS;
}
