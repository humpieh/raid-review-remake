import { NgTemplateOutlet } from '@angular/common';
import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { fixed, pythonRound } from '../format';
import { ImproveRow } from './improve.model';
import { ImproveVerdictComponent } from './improve-verdict.component';

/**
 * One metric table of the Improve result: their median pull against the top players' middle half, a verdict
 * each. A card holds several, so each has a title; a hint can stand under it. Cooldown rows say how long the
 * cooldown is, and a long list can show its first rows with the rest behind "All N abilities".
 */
@Component({
  selector: 'app-improve-metric-table',
  imports: [NgTemplateOutlet, ImproveVerdictComponent],
  templateUrl: './improve-metric-table.component.html',
  styleUrl: './improve-metric-table.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ImproveMetricTableComponent {
  readonly rows = input.required<ImproveRow[]>();
  readonly title = input('');
  readonly hint = input('');
  /** Cooldown rows: each says how long the cooldown is. */
  readonly cooldowns = input(false);
  /** How many rows are shown at most (all without it). */
  readonly limit = input<number | null>(null);
  /** With a limit: the rows beyond it sit behind "All N abilities" instead of being left out. */
  readonly expandable = input(false);

  protected readonly count = computed(() => this.rows()?.length ?? 0);
  protected readonly shown = computed(() => this.part(0, this.limit()));
  protected readonly rest = computed(() => (this.expandable() ? this.part(this.limit(), null) : []));

  /** The analysis's numbers, as its format specs write them. */
  protected readonly fixed = fixed;
  protected readonly round = pythonRound;

  private part(from: number | null, to: number | null): ImproveRow[] {
    return (this.rows() ?? []).slice(from ?? 0, to ?? undefined);
  }
}
