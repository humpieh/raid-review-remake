import { ChangeDetectionStrategy, Component, DestroyRef, OnInit, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Params, Router, RouterLink } from '@angular/router';
import { ApiError, ApiService, toApiError } from '../core/api';
import { FilterBarComponent } from '../shared/filter-bar.component';
import type { MechanicRow, MechanicsData, MechanicsSection } from './mechanics.model';

/**
 * The Mechanics page: every hit each raider took from the tracked boss mechanics, from GET /api/mechanics.
 * A mechanic chip narrows a boss card to that mechanic, as the server page's chips do.
 */
@Component({
  selector: 'app-mechanics-page',
  imports: [RouterLink, FilterBarComponent],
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

  ngOnInit(): void {
    this.route.queryParams.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((params) => void this.load(params));
  }

  protected async load(params: Params): Promise<void> {
    this.loading.set(true);
    this.error.set(null);
    try {
      const data = await this.api.mechanics<MechanicsData>({
        tier_id: param(params, 'tier_id'),
        night: param(params, 'night'),
        boss: param(params, 'boss'),
      });
      this.data.set(data);
      this.openBosses.set(new Set(data.selected_boss ? [data.selected_boss] : []));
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
    return row.pulls ? `${(count / row.pulls).toFixed(2)} per pull` : '—';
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

  protected sortedRows(section: MechanicsSection): MechanicRow[] {
    const selected = this.selectedMechanic();
    if (!selected) {
      return section.rows;
    }
    return section.rows
      .slice()
      .sort((a, b) => (b.counts[selected] ?? -1) - (a.counts[selected] ?? -1));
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
