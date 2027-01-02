import { ChangeDetectionStrategy, Component, DestroyRef, OnInit, computed, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Params, Router, RouterLink } from '@angular/router';
import { ApiError, ApiService, toApiError } from '../core/api';
import { FilterBarComponent } from '../shared/filter-bar.component';
import { RoleIconComponent } from '../shared/role-icon.component';
import type { DashboardData, RaiderData } from './dashboard.model';

type SortKey =
  | 'name'
  | 'role'
  | 'class'
  | 'pulls'
  | 'deaths'
  | 'deathRate'
  | 'defs'
  | 'pots'
  | 'avoidable'
  | 'wipesCaused';
import { GuideLinkComponent } from '../guides/guide-link.component';

/**
 * The dashboard: the same table as the upstream page, built from
 * GET /api/dashboard. Its filters live in the URL, so a filtered view can be shared and reloaded.
 */
@Component({
  selector: 'app-dashboard-page',
  imports: [RouterLink, GuideLinkComponent, FilterBarComponent, RoleIconComponent],
  templateUrl: './dashboard.page.html',
  styleUrl: './dashboard.page.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class DashboardPage implements OnInit {
  private readonly api = inject(ApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly data = signal<DashboardData | null>(null);
  protected readonly loading = signal(false);
  protected readonly error = signal<ApiError | null>(null);
  protected readonly sortKey = signal<SortKey>('name');
  protected readonly sortAsc = signal(true);
  protected readonly showHidden = signal(false);

  protected readonly rows = computed(() => {
    const data = this.data();
    if (!data) {
      return [];
    }
    const key = this.sortKey();
    const asc = this.sortAsc();
    return data.raiders
      .filter((raider) => (data.s?.pulls?.[String(raider.id)] ?? 0) > 0)
      .slice()
      .sort((a, b) => {
        const left = this.value(a, key);
        const right = this.value(b, key);
        const compared =
          typeof left === 'number' && typeof right === 'number'
            ? left - right
            : String(left).localeCompare(String(right));
        return asc ? compared : -compared;
      });
  });

  protected readonly summary = computed(() => {
    const summary = this.data()?.s?.summary;
    return summary ?? { nights: 0, pulls: 0, killed: '—', raid_death_rate: '—' };
  });

  ngOnInit(): void {
    this.route.queryParams.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((params) => void this.load(params));
  }

  protected async load(params: Params): Promise<void> {
    this.loading.set(true);
    this.error.set(null);
    try {
      this.data.set(
        await this.api.dashboard<DashboardData>({
          tier_id: param(params, 'tier_id'),
          night: param(params, 'night'),
          boss: param(params, 'boss'),
        }),
      );
    } catch (error) {
      this.error.set(toApiError(error));
    } finally {
      this.loading.set(false);
    }
  }

  protected onTierChange(value: string): void {
    void this.router.navigate(['/dashboard'], { queryParams: { tier_id: value || null } });
  }

  protected onNightChange(value: string): void {
    void this.router.navigate(['/dashboard'], {
      queryParams: { ...this.route.snapshot.queryParams, night: value || null, boss: null },
    });
  }

  protected onBossChange(value: string): void {
    void this.router.navigate(['/dashboard'], {
      queryParams: { ...this.route.snapshot.queryParams, boss: value || null },
    });
  }

  protected clearFilters(): void {
    void this.router.navigate(['/dashboard']);
  }

  protected async reactivate(row: RaiderData): Promise<void> {
    try {
      await this.api.reactivateRaider(row.id);
      await this.load(this.route.snapshot.queryParams);
    } catch (error) {
      this.error.set(toApiError(error));
    }
  }

  protected reload(): void {
    void this.load(this.route.snapshot.queryParams);
  }

  protected toggleSort(key: SortKey): void {
    if (this.sortKey() === key) {
      this.sortAsc.update((asc) => !asc);
    } else {
      this.sortKey.set(key);
      this.sortAsc.set(true);
    }
  }

  protected sortIcon(key: SortKey): string {
    if (this.sortKey() !== key) {
      return '⇅';
    }
    return this.sortAsc() ? '↑' : '↓';
  }

  protected count(key: 'pulls' | 'deaths' | 'defs' | 'pots' | 'avoidable' | 'wipes_caused', id: number): number {
    return this.data()?.s?.[key]?.[String(id)] ?? 0;
  }

  protected rate(
    key: 'death_rate' | 'def_rate' | 'pot_rate' | 'avoidable_rate',
    id: number,
  ): number | null {
    const value = this.data()?.s?.[key]?.[String(id)];
    return typeof value === 'number' ? value : null;
  }

  protected rateText(key: 'def_rate' | 'pot_rate' | 'avoidable_rate', id: number): string {
    return (this.rate(key, id) ?? 0).toFixed(1);
  }

  protected deathColor(id: number): string {
    const color = this.data()?.s?.death_colors?.[String(id)];
    if (color === 'bg-danger') {
      return 'rr-badge--danger';
    }
    if (color === 'bg-warning') {
      return 'rr-badge--warning';
    }
    if (color === 'bg-success') {
      return 'rr-badge--success';
    }
    return 'rr-badge--muted';
  }

  protected classSlug(name: string | null): string {
    return (name ?? 'unknown').trim().toLowerCase().replace(/\s+/g, '-');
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

  private value(raider: RaiderData, key: SortKey): string | number {
    switch (key) {
      case 'name':
        return raider.name.toLowerCase();
      case 'role':
        return raider.role ?? '';
      case 'class':
        return raider.class_name ?? '';
      case 'pulls':
        return this.count('pulls', raider.id);
      case 'deaths':
        return this.count('deaths', raider.id);
      case 'deathRate':
        return this.rate('death_rate', raider.id) ?? -1;
      case 'defs':
        return this.count('defs', raider.id);
      case 'pots':
        return this.count('pots', raider.id);
      case 'avoidable':
        return this.count('avoidable', raider.id);
      case 'wipesCaused':
        return this.count('wipes_caused', raider.id);
    }
  }
}

function param(params: Params, key: string): string | undefined {
  const value = params[key];
  return typeof value === 'string' && value ? value : undefined;
}
