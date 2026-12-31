import { ChangeDetectionStrategy, Component, computed, input } from '@angular/core';

/**
 * The role icons the upstream pages used (their role_icon helper): shield = tank, plus = healer, swords = DPS.
 * size="lg" is the 56px one that stands in a raider's header.
 */
@Component({
  selector: 'app-role-icon',
  template: `
    @switch (role()) {
      @case ('tank') {
        <span class="rr-role rr-role-tank" [class.rr-role-lg]="large()" title="Tank">
          <svg viewBox="0 0 24 24" [attr.width]="edge()" [attr.height]="edge()" fill="none" stroke="currentColor"
               stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 21s7-3.5 7-9V6l-7-2.5L5 6v6c0 5.5 7 9 7 9z" />
          </svg>
        </span>
      }
      @case ('healer') {
        <span class="rr-role rr-role-healer" [class.rr-role-lg]="large()" title="Healer">
          <svg viewBox="0 0 24 24" [attr.width]="edge()" [attr.height]="edge()" fill="none" stroke="currentColor"
               stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 6v12M6 12h12" />
          </svg>
        </span>
      }
      @case ('dps') {
        <span class="rr-role rr-role-dps" [class.rr-role-lg]="large()" title="DPS">
          <svg viewBox="0 0 24 24" [attr.width]="edge()" [attr.height]="edge()" fill="none" stroke="currentColor"
               stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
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
    /* The upstream pages' role badges: a 24px rounded square in a tint, the icon in the darker shade of the same hue
     * (the shades of each theme are the --rr-role-* variables in styles.css). */
    .rr-role {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 24px;
      height: 24px;
      border-radius: 7px;
      vertical-align: middle;
      flex-shrink: 0;
    }
    .rr-role-lg {
      width: 56px;
      height: 56px;
      border-radius: 16px;
      box-shadow: 0 2px 8px rgba(16, 24, 33, 0.25);
    }
    .rr-role-tank { color: var(--rr-role-tank); background: var(--rr-role-tank-bg); }
    .rr-role-healer { color: var(--rr-role-healer); background: var(--rr-role-healer-bg); }
    .rr-role-dps { color: var(--rr-role-dps); background: var(--rr-role-dps-bg); }
    .rr-role-none { color: var(--rr-ink-soft); }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class RoleIconComponent {
  readonly role = input<string | null>(null);
  readonly size = input<'' | 'lg'>('');

  protected readonly large = computed(() => this.size() === 'lg');
  protected readonly edge = computed(() => (this.size() === 'lg' ? 28 : 14));
}
