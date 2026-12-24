import { ChangeDetectionStrategy, Component, computed, input, output } from '@angular/core';

export interface FilterTier {
  id: number;
  name: string;
  is_current: boolean;
}

/** The tier / raid night / boss filters every analysis page shares (the server pages' filter_bar). */
@Component({
  selector: 'app-filter-bar',
  template: `
    <div class="rr-filters">
      <label class="rr-filter">
        <span class="rr-filter-label">Tier</span>
        <select class="rr-select" [value]="selectedTierId() ?? ''" (change)="tierChange.emit(value($event))">
          @for (tier of tiers(); track tier.id) {
            <option [value]="tier.id">{{ tier.name }}</option>
          }
        </select>
      </label>

      <label class="rr-filter">
        <span class="rr-filter-label">Raid night</span>
        <select class="rr-select" [value]="selectedNight()" (change)="nightChange.emit(value($event))">
          <option value="">All nights</option>
          @for (night of nights(); track night) {
            <option [value]="night">{{ night }}</option>
          }
        </select>
      </label>

      <label class="rr-filter">
        <span class="rr-filter-label">Boss</span>
        <select class="rr-select" [value]="selectedBoss()" (change)="bossChange.emit(value($event))">
          <option value="">All bosses</option>
          @for (boss of bosses(); track boss) {
            <option [value]="boss">{{ boss }}</option>
          }
        </select>
      </label>

      @if (changed()) {
        <button type="button" class="rr-btn rr-btn--ghost" (click)="clear.emit()">Clear filters</button>
      }
    </div>
  `,
  styles: `
    :host { display: block; }
    .rr-filters { display: flex; align-items: flex-end; gap: 0.65rem; flex-wrap: wrap; margin-bottom: 1rem; }
    .rr-filter { display: flex; flex-direction: column; gap: 0.25rem; font-size: 0.8rem; color: var(--rr-ink-soft); }
    .rr-filter-label { font-size: 0.68rem; font-weight: 700; letter-spacing: 0.04em; text-transform: uppercase; }
    .rr-select { min-width: 9rem; padding: 0.35rem 0.45rem; font: inherit; color: var(--rr-ink);
      background: var(--rr-input-bg); border: 1px solid var(--rr-input-border); border-radius: 0.35rem; }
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
  readonly clear = output<void>();

  protected readonly changed = computed(() => {
    const current = this.tiers().find((tier) => tier.is_current)?.id;
    return Boolean(
      this.selectedNight() || this.selectedBoss() || (this.selectedTierId() != null && this.selectedTierId() !== current),
    );
  });

  protected value(event: Event): string {
    return (event.target as HTMLSelectElement).value;
  }
}
