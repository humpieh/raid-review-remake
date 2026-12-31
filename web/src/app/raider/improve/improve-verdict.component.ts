import { ChangeDetectionStrategy, Component, input } from '@angular/core';
import { ImproveVerdict } from './improve.model';

/**
 * A metric's verdict, as the server-rendered result wrote it: worse and better as soft badges, different as
 * the quiet one, and where the top players themselves are too spread to judge, a note instead of a verdict.
 * Normal (inside their middle half) and info (context only) show nothing.
 */
@Component({
  selector: 'app-improve-verdict',
  template: `
    @switch (verdict()) {
      @case ('worse') {
        <span class="rr-badge rr-badge--danger">worse</span>
      }
      @case ('better') {
        <span class="rr-badge rr-badge--success">better</span>
      }
      @case ('different') {
        <span class="rr-badge rr-badge--muted">different</span>
      }
      @case ('spread') {
        <span class="rr-muted rr-small" title="The top players themselves are spread too wide to judge">top players vary</span>
      }
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class ImproveVerdictComponent {
  readonly verdict = input.required<ImproveVerdict>();
}
