import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { ActivatedRoute } from '@angular/router';

/** A page not built in Angular yet: says which page this is, with the route's title. */
@Component({
  selector: 'app-placeholder-page',
  template: `
    <section class="rr-placeholder">
      <h2>{{ title }}</h2>
      <p>This page is built in Angular in a later phase. The server-rendered page has the same data.</p>
    </section>
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class PlaceholderPage {
  protected readonly title = String(inject(ActivatedRoute).snapshot.data['title'] ?? 'Raid Review');
}
