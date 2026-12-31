import { ChangeDetectionStrategy, Component, input } from '@angular/core';
import { ImproveTalent } from './improve.model';

/**
 * A talent of the talents table: its name (a link to Wowhead when its spell is known) and how many top
 * players take it; a dash where that side of the row has none.
 */
@Component({
  selector: 'app-improve-talent',
  template: `
    @if (talent(); as t) {
      @if (t.spell_id) {
        <a [href]="'https://www.wowhead.com/spell=' + t.spell_id" target="_blank" rel="noopener">{{ t.name }}</a>
      } @else {
        {{ t.name }}
      }
      <span class="rr-muted rr-small">&ngsp;— {{ t.takers }} of {{ t.of }} top players</span>
    } @else {
      <span class="rr-muted">—</span>
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ImproveTalentComponent {
  readonly talent = input<ImproveTalent | null>(null);
}
