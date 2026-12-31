import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { API_FETCH } from '../core/api';
import { RaiderPage } from './raider.page';

/** The colour band a parse chip gets on the raider page (RaiderPage.parseClass) is Warcraft Logs' own, as the
 *  owner wants the parse colours (Warcraft Logs' help page, /help/ranks): 100 tan, 99 and up pink, 95 and up
 *  orange, then purple, blue, green and grey from 75, 50, 25 and below. Pinned at every edge. The upstream
 *  raider page's test of two values of it (96.4 is orange, 42 is green) was their only check until that page
 *  went (2026-12-31). */
describe('a parse and its Warcraft Logs colour band on the raider page', () => {
  let bandOf: (parse: number) => string;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [RaiderPage],
      providers: [
        provideRouter([{ path: 'raiders/:id', component: RaiderPage }]),
        { provide: API_FETCH, useValue: () => new Promise<Response>(() => undefined) },   // nothing loads here
      ],
    }).compileComponents();
    const page = TestBed.createComponent(RaiderPage).componentInstance as unknown as { parseClass(parse: number): string };
    bandOf = (parse) => page.parseClass(parse);
  });

  it('is the band Warcraft Logs gives that parse', () => {
    const bands: Array<[number, string]> = [
      [100, 'gold'], [99.9, 'pink'], [99, 'pink'], [98.9, 'orange'], [95, 'orange'], [94.9, 'purple'], [75, 'purple'],
      [74.9, 'blue'], [50, 'blue'], [49.9, 'green'], [25, 'green'], [24.9, 'grey'], [0, 'grey'],
    ];
    expect(bands.map(([parse]) => bandOf(parse))).toEqual(bands.map(([, band]) => `rr-parse--${band}`));
    expect(bandOf(96.4)).toBe('rr-parse--orange');     // the upstream raider page's test: 96.4 is orange, 42 is green
    expect(bandOf(42)).toBe('rr-parse--green');
  });
});
