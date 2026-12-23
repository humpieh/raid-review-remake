import { ChangeDetectionStrategy, Component, DestroyRef, OnInit, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Params, Router, RouterLink } from '@angular/router';
import { ApiError, ApiService, toApiError } from '../core/api';
import { FilterBarComponent } from '../shared/filter-bar.component';
import type { BossesData, BossSection, ChartPoint } from './bosses.model';

/**
 * The Bosses page: progression per pull and what wipes the raid, from GET /api/bosses. A boss card is
 * expanded from its heading; the selected boss filter opens that card.
 */
@Component({
  selector: 'app-bosses-page',
  imports: [RouterLink, FilterBarComponent],
  templateUrl: './bosses.page.html',
  styleUrl: './bosses.page.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class BossesPage implements OnInit {
  private readonly api = inject(ApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly data = signal<BossesData | null>(null);
  protected readonly loading = signal(false);
  protected readonly error = signal<ApiError | null>(null);
  protected readonly openBosses = signal<Set<string>>(new Set());

  ngOnInit(): void {
    this.route.queryParams.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((params) => void this.load(params));
  }

  protected async load(params: Params): Promise<void> {
    this.loading.set(true);
    this.error.set(null);
    try {
      const data = await this.api.bosses<BossesData>({
        tier_id: param(params, 'tier_id'),
        night: param(params, 'night'),
        boss: param(params, 'boss'),
      });
      this.data.set(data);
      this.openBosses.set(new Set(data.selected_boss ? [data.selected_boss] : []));
    } catch (error) {
      this.error.set(toApiError(error));
    } finally {
      this.loading.set(false);
    }
  }

  protected onTierChange(value: string): void {
    void this.router.navigate(['/bosses'], { queryParams: { tier_id: value || null } });
  }

  protected onNightChange(value: string): void {
    void this.router.navigate(['/bosses'], {
      queryParams: { ...this.route.snapshot.queryParams, night: value || null, boss: null },
    });
  }

  protected onBossChange(value: string): void {
    void this.router.navigate(['/bosses'], {
      queryParams: { ...this.route.snapshot.queryParams, boss: value || null },
    });
  }

  protected clearFilters(): void {
    void this.router.navigate(['/bosses']);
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

  protected pct(value: number | null): string {
    return value == null ? '—' : `${value.toFixed(1)}%`;
  }

  protected phaseRows(section: BossSection): { name: string; ended: number; died: number }[] {
    return section.end_phase.map(([name, ended], index) => ({
      name,
      ended,
      died: section.deaths_by_phase[index]?.[1] ?? 0,
    }));
  }

  protected chartTitle(point: ChartPoint): string {
    const minutes = Math.floor(point.duration / 60);
    const seconds = String(point.duration % 60).padStart(2, '0');
    const result = point.kill ? 'KILL' : `${this.pct(point.pct)} left`;
    const lost = point.lost
      ? ` · lost at ${point.lost.at}: ${point.lost.trigger}${
          point.lost.raiders.length
            ? ` (${point.lost.raiders.map((raider) => raider.name).join(', ')})`
            : point.lost.cause
              ? ` (${point.lost.cause})`
              : ''
        }`
      : '';
    return `${point.night} pull ${point.pull}: ${result} · ${point.phase} · ${minutes}:${seconds}${lost}`;
  }

  protected causeText(cause: string | null): string {
    if (!cause) {
      return 'Cause unknown, check VOD';
    }
    return `${cause.slice(0, 1).toUpperCase()}${cause.slice(1)} (nobody blamed)`;
  }

  protected causeLabel(cause: string | null): string {
    if (!cause) {
      return 'Cause unknown, check VOD';
    }
    return `${cause.slice(0, 1).toUpperCase()}${cause.slice(1)}`;
  }

  protected percent(value: number | null): string {
    return value == null ? '—' : `${Math.round(value * 100)}%`;
  }

  protected classSlug(name: string | null): string {
    return (name ?? 'unknown').trim().toLowerCase().replace(/\s+/g, '-');
  }
}

function param(params: Params, key: string): string | undefined {
  const value = params[key];
  return typeof value === 'string' && value ? value : undefined;
}
