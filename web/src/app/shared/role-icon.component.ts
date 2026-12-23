import { ChangeDetectionStrategy, Component, input } from '@angular/core';

/** The role icons the server pages use (_ui.html's role_icon): shield = tank, plus = healer, swords = DPS. */
@Component({
  selector: 'app-role-icon',
  template: `
    @switch (role()) {
      @case ('tank') {
        <span class="rr-role rr-role-tank" title="Tank">
          <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.2"
               stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 21s7-3.5 7-9V6l-7-2.5L5 6v6c0 5.5 7 9 7 9z" />
          </svg>
        </span>
      }
      @case ('healer') {
        <span class="rr-role rr-role-healer" title="Healer">
          <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.2"
               stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 6v12M6 12h12" />
          </svg>
        </span>
      }
      @case ('dps') {
        <span class="rr-role rr-role-dps" title="DPS">
          <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2.2"
               stroke-linecap="round" stroke-linejoin="round">
            <polyline points="14.5 17.5 3 6 3 3 6 3 17.5 14.5" />
            <line x1="13" y1="19" x2="19" y2="13" />
            <line x1="16" y1="16" x2="20" y2="20" />
            <line x1="19" y1="21" x2="21" y2="19" />
          </svg>
        </span>
      }
      @default {
        <span class="rr-role-none">-</span>
      }
    }
  `,
  styles: `
    :host { display: inline-flex; }
    .rr-role {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 1.55rem;
      height: 1.55rem;
      border-radius: 6px;
    }
    .rr-role-tank { color: #6fa8dc; background: rgba(88, 144, 210, 0.16); }
    .rr-role-healer { color: #4cc27b; background: rgba(60, 190, 110, 0.15); }
    .rr-role-dps { color: #e07a5f; background: rgba(225, 110, 85, 0.15); }
    .rr-role-none { color: var(--rr-ink-soft); }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class RoleIconComponent {
  readonly role = input<string | null>(null);
}
