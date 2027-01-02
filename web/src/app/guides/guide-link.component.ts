import { ChangeDetectionStrategy, Component, input } from '@angular/core';
import { RouterLink } from '@angular/router';

/**
 * The small Guide button beside a page's title: it opens that page's guide (web/src/app/guides). Its look is
 * the quiet button's (rr-common.css), a size smaller; the page names the guide by its id.
 */
@Component({
  selector: 'app-guide-link',
  imports: [RouterLink],
  template: `
    <a class="rr-btn rr-btn--ghost rr-guide-link" [routerLink]="['/guides', topic()]" title="A guide to this page">
      <svg
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2"
        stroke-linecap="round"
        stroke-linejoin="round"
        aria-hidden="true"
      >
        <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" />
        <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" />
      </svg>
      Guide
    </a>
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class GuideLinkComponent {
  readonly topic = input.required<string>();
}
