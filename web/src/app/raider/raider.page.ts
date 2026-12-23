import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { ActivatedRoute } from '@angular/router';

/** One raider's page: not built in Angular yet; shows which raider the route names. */
@Component({
  selector: 'app-raider-page',
  template: `
    <section class="rr-placeholder">
      <h2>Raider {{ raiderId }}</h2>
      <p>This page is built in Angular in a later phase. The server-rendered page has the same data.</p>
    </section>
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class RaiderPage {
  protected readonly raiderId = inject(ActivatedRoute).snapshot.paramMap.get('id') ?? '';
}
