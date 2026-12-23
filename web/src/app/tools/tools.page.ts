import { ChangeDetectionStrategy, Component, DestroyRef, OnInit, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ActivatedRoute, Params, Router, RouterLink } from '@angular/router';
import { ApiError, ApiService, toApiError } from '../core/api';
import { FilterBarComponent } from '../shared/filter-bar.component';
import { RoleIconComponent } from '../shared/role-icon.component';
import type { ToolsData, ToolsFilter, UsageRow, UtilityRow } from './tools.model';

/** The Defensives page: defensive cooldowns, HP pots, or interrupts and dispels, from GET /api/tools. */
@Component({
  selector: 'app-tools-page',
  imports: [RouterLink, FilterBarComponent, RoleIconComponent],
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

  protected usageRows(data: ToolsData): UsageRow[] {
    return data.rows as UsageRow[];
  }

  protected utilityRows(data: ToolsData): UtilityRow[] {
    return data.rows as UtilityRow[];
  }

  protected classSlug(name: string | null): string {
    return (name ?? 'unknown').trim().toLowerCase().replace(/\s+/g, '-');
  }
}

function param(params: Params, key: string): string | undefined {
  const value = params[key];
  return typeof value === 'string' && value ? value : undefined;
}
