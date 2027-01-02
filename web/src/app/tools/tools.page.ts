import { ChangeDetectionStrategy, Component, DestroyRef, OnInit, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Params, Router, RouterLink } from '@angular/router';
import { ApiError, ApiService, toApiError } from '../core/api';
import { FilterBarComponent } from '../shared/filter-bar.component';
import { RoleIconComponent } from '../shared/role-icon.component';
import { compareValues, sizeOf, type SortValue } from '../shared/table-sort';
import type { ToolsData, ToolsFilter, UsageRow, UtilityRow } from './tools.model';

/** What the tables sort by when a header is clicked; a key of the other table is ignored. */
type SortKey =
  | 'raider'
  | 'role'
  | 'class'
  | 'total'
  | 'perFight'
  | 'totalHeal'
  | 'avgHeal'
  | 'pulls'
  | 'interrupts'
  | 'dispels';
import { GuideLinkComponent } from '../guides/guide-link.component';

/** The Defensives page: defensive cooldowns, HP pots, or interrupts and dispels, from GET /api/tools. */
@Component({
  selector: 'app-tools-page',
  imports: [RouterLink, GuideLinkComponent, FilterBarComponent, RoleIconComponent],
  templateUrl: './tools.page.html',
  styleUrl: './tools.page.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ToolsPage implements OnInit {
  private readonly api = inject(ApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly destroyRef = inject(DestroyRef);

  protected readonly data = signal<ToolsData | null>(null);
  protected readonly loading = signal(false);
  protected readonly error = signal<ApiError | null>(null);
  protected readonly filters: ToolsFilter[] = ['defensives', 'hp_pots', 'utility'];
  /** The header clicked last, and its direction. */
  protected readonly sortKey = signal<SortKey | null>(null);
  protected readonly sortAsc = signal(true);

  ngOnInit(): void {
    this.route.queryParams.pipe(takeUntilDestroyed(this.destroyRef)).subscribe((params) => void this.load(params));
  }

  protected async load(params: Params): Promise<void> {
    this.loading.set(true);
    this.error.set(null);
    try {
      this.data.set(
        await this.api.tools<ToolsData>({
          filter: param(params, 'filter') ?? 'defensives',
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
    void this.router.navigate(['/defensives'], {
      queryParams: { ...this.route.snapshot.queryParams, tier_id: value || null, night: null, boss: null },
    });
  }

  protected onNightChange(value: string): void {
    void this.router.navigate(['/defensives'], {
      queryParams: { ...this.route.snapshot.queryParams, night: value || null, boss: null },
    });
  }

  protected onBossChange(value: string): void {
    void this.router.navigate(['/defensives'], {
      queryParams: { ...this.route.snapshot.queryParams, boss: value || null },
    });
  }

  protected clearFilters(): void {
    void this.router.navigate(['/defensives'], {
      queryParams: { filter: this.data()?.filter ?? 'defensives' },
    });
  }

  protected setFilter(filter: ToolsFilter): void {
    void this.router.navigate(['/defensives'], {
      queryParams: { ...this.route.snapshot.queryParams, filter },
    });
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

  /** The rows in the order the header clicked last asks for. */
  private sorted<T>(rows: T[], value: (row: T) => SortValue): T[] {
    const asc = this.sortAsc();
    return rows
      .slice()
      .sort((a, b) => {
        const compared = compareValues(value(a), value(b));
        return asc ? compared : -compared;
      });
  }

  /** The defensive-cooldown and HP-pot table's rows. */
  protected usageRows(data: ToolsData): UsageRow[] {
    const rows = data.rows as UsageRow[];
    switch (this.sortKey()) {
      case 'raider':
        return this.sorted(rows, (row) => row.raider.toLowerCase());
      case 'role':
        return this.sorted(rows, (row) => row.role ?? '');
      case 'class':
        return this.sorted(rows, (row) => row.class_name ?? '');
      case 'total':
        return this.sorted(rows, (row) => row.total);
      case 'perFight':
        return this.sorted(rows, (row) => sizeOf(row.per_fight));
      case 'totalHeal':
        return this.sorted(rows, (row) => sizeOf(row.total_heal));
      case 'avgHeal':
        return this.sorted(rows, (row) => sizeOf(row.avg_heal));
      default:
        return rows;
    }
  }

  /** The interrupts-and-dispels table's rows. */
  protected utilityRows(data: ToolsData): UtilityRow[] {
    const rows = data.rows as UtilityRow[];
    switch (this.sortKey()) {
      case 'raider':
        return this.sorted(rows, (row) => row.raider.name.toLowerCase());
      case 'pulls':
        return this.sorted(rows, (row) => row.pulls);
      case 'interrupts':
        return this.sorted(rows, (row) => row.interrupts);
      case 'dispels':
        return this.sorted(rows, (row) => row.dispels);
      default:
        return rows;
    }
  }

  protected classSlug(name: string | null): string {
    return (name ?? 'unknown').trim().toLowerCase().replace(/\s+/g, '-');
  }
}

function param(params: Params, key: string): string | undefined {
  const value = params[key];
  return typeof value === 'string' && value ? value : undefined;
}
