import { ChangeDetectionStrategy, Component, DestroyRef, OnInit, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Params, Router, RouterLink } from '@angular/router';
import { combineLatest } from 'rxjs';
import { ApiError, ApiService, toApiError } from '../core/api';
import { RoleIconComponent } from '../shared/role-icon.component';
import type { BossSummary, DeathTimelineEntry, ParseRow, RaiderPageData } from './raider.model';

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
  private readonly destroyRef = inject(DestroyRef);

  protected readonly data = signal<RaiderPageData | null>(null);
  protected readonly loading = signal(false);
  protected readonly error = signal<ApiError | null>(null);
  protected readonly tab = signal<Tab>('overview');
  protected readonly openMechanics = signal<Set<string>>(new Set());
  protected readonly openCasts = signal<Set<number>>(new Set());
  protected readonly raiderId = signal('');

  protected readonly tabs: { key: Tab; label: string }[] = [
    { key: 'overview', label: 'Overview' },
    { key: 'parses', label: 'Parses' },
    { key: 'timeline', label: 'Death Timeline' },
    { key: 'mechanics', label: 'Mechanics' },
    { key: 'tools', label: 'Defensives & Pots' },
    { key: 'improve', label: 'Improve' },
  ];

  ngOnInit(): void {
    combineLatest([this.route.paramMap, this.route.queryParams])
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe(([params, query]) => void this.load(params, query));
  }

  protected async load(params: Params, query: Params): Promise<void> {
    const id = String(params['id'] ?? '');
    this.raiderId.set(id);
    const tab = param(query, 'tab');
    this.tab.set(isTab(tab) ? tab : 'overview');
    this.loading.set(true);
    this.error.set(null);
    try {
      this.data.set(await this.api.raider<RaiderPageData>(id, { tier_id: param(query, 'tier_id') }));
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
    void this.router.navigate(['/raiders', this.raiderId()], {
      queryParams: { tier_id: value || null },
    });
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
}

function param(params: Params, key: string): string | undefined {
  const value = params[key];
  return typeof value === 'string' && value ? value : undefined;
}

function isTab(value: string | undefined): value is Tab {
  return value === 'overview' || value === 'parses' || value === 'timeline' || value === 'mechanics'
    || value === 'tools' || value === 'improve';
}
