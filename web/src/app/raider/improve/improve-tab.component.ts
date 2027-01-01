import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';
import { fixed, median, parseClass, shortNum, wholeParse } from '../format';
import { ImproveReference, ImproveResult, ImproveResultState, ImproveRow, ImproveWindows } from './improve.model';
import { isImproveResult } from './improve.model';
import { ImproveMetricTableComponent } from './improve-metric-table.component';
import { ImproveTalentComponent } from './improve-talent.component';
import { ImproveVerdictComponent } from './improve-verdict.component';

/** "22 Dec 2026, 19:05": a moment on a 24-hour clock, as European time (owner's rule). */
const MOMENT = new Intl.DateTimeFormat('en-GB', {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
  timeZone: 'Europe/Stockholm',
});

const TREE_NAMES: Record<string, string> = { class: 'Class', spec: 'Spec', hero: 'Hero', '?': 'Other' };

/**
 * The raider page's Improve tab's result: what GET /api/raiders/{id}/improve/result sends (improve.model.ts),
 * built as the app's own markup. It was the server-rendered app/templates/_improve.html, inserted as HTML,
 * until 2026-12-31. The page keeps the tab's state (not started, running, failed) and hands the done state
 * here; a result the server has but this can't show (saved by an older version of the analysis, or not JSON)
 * is said so, with Update — the page's own button — the way on.
 */
@Component({
  selector: 'app-improve-tab',
  imports: [ImproveMetricTableComponent, ImproveTalentComponent, ImproveVerdictComponent],
  templateUrl: './improve-tab.component.html',
  styleUrl: './improve-tab.component.css',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ImproveTabComponent {
  /** The analysis's state as the result route sends it; null while the page loads it. */
  readonly state = input<ImproveResultState | null>(null);
  /** The parse of each of their kills on this boss (the Parses tab's own rows): the scope line's median. */
  readonly kills = input<number[]>([]);

  /** The stored document when this tab can show it; null without one, or in a shape it can't. */
  protected readonly result = computed<ImproveResult | null>(() => {
    const state = this.state();
    const result = state?.status === 'done' ? state.result : null;
    return result && isImproveResult(result) ? result : null;
  });

  /** The server has a result, in the shape of an older version of the analysis. */
  protected readonly olderFormat = computed(() => this.state()?.status === 'done' && !!this.state()?.result && !this.result());

  /** Their median parse on this boss's kills, rounded as the Parses tab's Median rounds it; null without a kill. */
  protected readonly killParse = computed(() => {
    const value = median(this.kills());
    return value == null ? null : { value: wholeParse(value), kills: this.kills().length };
  });

  /** When the analysis ran, as the result route's time says (stored UTC, with its zone). */
  protected readonly analysed = computed(() => {
    const at = this.state()?.updated_at;
    return at ? MOMENT.format(new Date(at)) : '';
  });

  protected readonly fixed = fixed;
  protected readonly shortNum = shortNum;
  protected readonly castsHint = 'Casts per minute have no right direction on their own — "different" means outside the top players\' middle half.';

  /** The parse of their kills as Warcraft Logs' colour band has it (the Parses tab's chips). */
  protected parseClass(parse: number): string {
    return parseClass(parse);
  }

  protected treeName(tree: string): string {
    return TREE_NAMES[tree] ?? tree;
  }

  /** How many top players take each hero tree, as the hero badge's tooltip lists them. */
  protected heroCounts(counts: [string, number][], nRefs: number): string {
    return counts.map(([name, n]) => `${name}: ${n} of ${nRefs}`).join('; ');
  }

  protected heroMine(counts: [string, number][], mine: string | null): number {
    return counts.find(([name]) => name === mine)?.[1] ?? 0;
  }

  /** The cooldown windows' own two rows: the time inside a window and the casts made energy-capped there. */
  protected overall(windows: ImproveWindows): ImproveRow[] {
    return [windows.share, windows.capped].filter((row): row is ImproveRow => !!row);
  }

  protected reportLink(reference: ImproveReference): string {
    return `https://www.warcraftlogs.com/reports/${reference.report}#fight=${reference.fight}`;
  }

  /** Where a top player plays: "Stormrage (EU)", or only the region when Warcraft Logs names no server. */
  protected place(reference: ImproveReference): string {
    return `${reference.server ? `${reference.server} ` : ''}(${reference.region})`;
  }
}
