import { ChangeDetectionStrategy, Component, computed, input, output, signal } from '@angular/core';

export interface FilterTier {
  id: number;
  name: string;
  is_current: boolean;
}

/** How many deaths lose a pull, and the agreed rule (app/death_limit.py). */
const DEATH_LIMITS = [1, 2, 3, 4, 5];
const DEFAULT_DEATH_LIMIT = 2;

/** The limit picked in this browser: the session cookie the server reads on every request, else the agreed rule. */
function pickedDeathLimit(): number {
  const found = document.cookie.match(/(?:^|; )rr_deaths=(\d)/);
  const limit = found ? Number(found[1]) : DEFAULT_DEATH_LIMIT;
  return DEATH_LIMITS.includes(limit) ? limit : DEFAULT_DEATH_LIMIT;
}

/**
 * The tier / raid night / boss / wipe-at filters the analysis pages share (the server pages' filter_bar,
 * app/templates/_ui.html). It sits at the right of the page header, as there.
 */
@Component({
  selector: 'app-filter-bar',
  template: `
    <div class="rr-filters">
      <label class="rr-filter">
        <span class="rr-filter-label">Tier</span>
        <select class="rr-select" (change)="tierChange.emit(value($event))">
          @for (tier of tiers(); track tier.id) {
            <option [value]="tier.id" [selected]="tier.id === selectedTierId()">{{ tierLabel(tier) }}</option>
          }
        </select>
      </label>

      <label class="rr-filter">
        <span class="rr-filter-label">Raid night</span>
        <select class="rr-select" [value]="selectedNight()" (change)="nightChange.emit(value($event))">
          <option value="">All raid nights</option>
          @for (night of nights(); track night) {
            <option [value]="night" [selected]="night === selectedNight()">{{ night }}</option>
          }
        </select>
      </label>

      <label class="rr-filter">
        <span class="rr-filter-label">Boss</span>
        <select class="rr-select" [value]="selectedBoss()" (change)="bossChange.emit(value($event))">
          <option value="">All bosses</option>
          @for (boss of bosses(); track boss) {
            <option [value]="boss" [selected]="boss === selectedBoss()">{{ boss }}</option>
          }
        </select>
      </label>

      <label
        class="rr-filter rr-filter-narrow"
        [class.rr-filter-changed]="deathLimit() !== DEFAULT_DEATH_LIMIT"
        title="How many deaths lose a pull. The agreed rule is 2."
      >
        <span class="rr-filter-label">Wipe at</span>
        <select class="rr-select" (change)="setDeathLimit(value($event))">
          @for (limit of DEATH_LIMITS; track limit) {
            <option [value]="limit" [selected]="limit === deathLimit()">{{ limit }} death{{ limit > 1 ? 's' : '' }}</option>
          }
        </select>
      </label>

      @if (changed()) {
        <button type="button" class="rr-btn rr-btn--ghost" title="Reset filters" (click)="clear.emit()">Reset</button>
      }
    </div>
  `,
  styles: `
    /* The label and the select come from rr-common.css, shaped like the server-rendered pages' filter bar. */
    :host { display: block; }
    .rr-filters { display: flex; align-items: flex-end; gap: 10px; flex-wrap: wrap; }
    .rr-filter-narrow .rr-select { width: 110px; }
    .rr-filter-changed .rr-filter-label { color: var(--rr-warning-ink); }
    .rr-filter-changed .rr-select { border-color: var(--rr-warning); }
    .rr-btn { appearance: none; padding: 0.35rem 0.7rem; font: inherit; font-weight: 600; color: #fff;
      background: var(--rr-accent-fill); border: 1px solid var(--rr-accent-fill); border-radius: 0.4rem; cursor: pointer; }
    .rr-btn:hover { background: var(--rr-accent-fill-hover); }
    .rr-btn--ghost { color: var(--rr-ink); background: var(--rr-hover); border-color: var(--rr-border); }
    @media (max-width: 600px) {
      .rr-filter, .rr-select { width: 100%; min-width: 0; }
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class FilterBarComponent {
  readonly tiers = input<FilterTier[]>([]);
  readonly selectedTierId = input<number | null>(null);
  readonly nights = input<string[]>([]);
  readonly selectedNight = input('');
  readonly bosses = input<string[]>([]);
  readonly selectedBoss = input('');

  readonly tierChange = output<string>();
  readonly nightChange = output<string>();
  readonly bossChange = output<string>();
  /** The wipe limit picked: the page loads its data again, as the server-rendered pages reload. */
  readonly deathLimitChange = output<number>();
  readonly clear = output<void>();

  protected readonly DEATH_LIMITS = DEATH_LIMITS;
  protected readonly DEFAULT_DEATH_LIMIT = DEFAULT_DEATH_LIMIT;
  protected readonly deathLimit = signal(pickedDeathLimit());

  protected readonly changed = computed(() => {
    const current = this.tiers().find((tier) => tier.is_current)?.id;
    return Boolean(
      this.selectedNight() || this.selectedBoss() || (this.selectedTierId() != null && this.selectedTierId() !== current),
    );
  });

  /** The current tier is marked with a star, as in the server-rendered select. */
  protected tierLabel(tier: FilterTier): string {
    return tier.name + (tier.is_current ? ' ★' : '');
  }

  /** Keeps the pick in the session cookie the server reads (rr_deaths), as filters-nav.js does on those pages. */
  protected setDeathLimit(picked: string): void {
    const limit = Number(picked);
    if (!DEATH_LIMITS.includes(limit)) return;
    document.cookie = `rr_deaths=${limit}; path=/; SameSite=Lax`;
    this.deathLimit.set(limit);
    this.deathLimitChange.emit(limit);
  }

  protected value(event: Event): string {
    return (event.target as HTMLSelectElement).value;
  }
}
