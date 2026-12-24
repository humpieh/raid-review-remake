import { Component } from '@angular/core';
import { ComponentFixture, TestBed } from '@angular/core/testing';
import { RouterOutlet, Router, provideRouter } from '@angular/router';
import { API_FETCH } from '../core/api';
import type { CastTimelineEntry, DeathTimelineEntry, MechanicHit, ParseKill, RaiderPageData } from './raider.model';
import { RaiderPage } from './raider.page';

/** Stands in for the app's shell: the page under test is created by the router, with its own route. */
@Component({
  imports: [RouterOutlet],
  template: '<router-outlet />',
})
class Host {}

const NEW = '2026-12-20';
const OLD = '2026-12-13';
const ULATEK = "Ula'tek";
const BELEDAR = 'Beledar';

const kill = (parse: number, night: string, code: string): ParseKill => ({
  parse,
  ilvl_parse: null,
  amount: 12345,
  metric: 'dps',
  spec: 'Fire',
  night,
  link: `https://www.warcraftlogs.com/reports/${code}#fight=1&type=damage-done`,
});

const death = (date: string, boss: string, pull: number): DeathTimelineEntry => ({
  date,
  boss,
  pull,
  is_kill: false,
  ability: 'Venom',
  ability_id: 123,
  last_hits: null,
  link: `https://www.warcraftlogs.com/reports/d${pull}#fight=1`,
  survival_abilities: [],
});

const hit = (date: string, boss: string, key: string, damage: number): MechanicHit => ({
  date,
  boss,
  pull: 1,
  key,
  mechanic: key,
  note: 'A tracked mechanic.',
  ability_id: 123,
  at: '1:20',
  damage,
  detail: null,
  link: `https://www.warcraftlogs.com/reports/${key}${damage}#fight=1&start=${damage}`,
});

const cast = (date: string, boss: string, ability: string, n: number): CastTimelineEntry => ({
  date,
  boss,
  pull: 1,
  type: 'defensive_cd',
  ability,
  ability_id: 871,
  count: 1,
  link: `https://www.warcraftlogs.com/reports/c${n}#fight=1`,
  heal_amount: null,
  is_overheal: false,
  instances: [],
});

/** One raider who pulled Ula'tek on both nights and Beledar on the newer one only. */
const ANSWER: RaiderPageData = {
  raider: { id: 1, name: 'Anna', role: 'dps', class_name: 'Mage', spec_name: 'Fire', is_active: true },
  tier: { id: 1, name: 'This Raid', is_current: true },
  boss_summary: [
    {
      boss_name: ULATEK,
      pulls: 9,
      night_pulls: { [NEW]: 3, [OLD]: 6 },
      wipes: 10,
      night_wipes: { [NEW]: 2, [OLD]: 8 },
      raid_rate: 0.6,
      deaths: 5,
      night_deaths: { [NEW]: 3, [OLD]: 2 },
      caused: 1,
      night_caused: { [OLD]: 1 },
      nights: [NEW, OLD],
    },
    {
      // No wipe pull: there is no deaths-per-wipe rate to show.
      boss_name: BELEDAR,
      pulls: 5,
      night_pulls: { [NEW]: 5 },
      wipes: 0,
      night_wipes: {},
      raid_rate: 1,
      deaths: 0,
      night_deaths: {},
      caused: 2,
      night_caused: { [NEW]: 2 },
      nights: [NEW],
    },
  ],
  parse_rows: [
    { boss_name: ULATEK, nights: [NEW, OLD], kills: [kill(80, OLD, 'a'), kill(90, OLD, 'b'), kill(98, OLD, 'c'), kill(86, NEW, 'd')] },
    { boss_name: BELEDAR, nights: [NEW], kills: [kill(70, NEW, 'e')] },
  ],
  death_timeline: [death(NEW, ULATEK, 2), death(OLD, ULATEK, 5), death(NEW, BELEDAR, 1)],
  mechanic_groups: [
    { boss: ULATEK, key: 'venom', mechanic: 'Venom', note: 'A tracked mechanic.', ability_id: 123, hits: [hit(NEW, ULATEK, 'venom', 100), hit(OLD, ULATEK, 'venom', 300), hit(OLD, ULATEK, 'venom', 50)], damage: 450 },
    { boss: ULATEK, key: 'slam', mechanic: 'Slam', note: 'A tracked mechanic.', ability_id: 124, hits: [hit(NEW, ULATEK, 'slam', 500)], damage: 500 },
    { boss: BELEDAR, key: 'rupture', mechanic: 'Rupture', note: 'A tracked mechanic.', ability_id: 125, hits: [hit(NEW, BELEDAR, 'rupture', 200)], damage: 200 },
  ],
  // Oldest first, as the server sends it.
  night_trend: [
    { night: OLD, pulls: 6, wipes: 8, deaths: 2, hits: 2, damage: 350, death_rate: 0.25, hit_rate: 0.33, damage_rate: 58, bar: 0.17 },
    { night: NEW, pulls: 8, wipes: 2, deaths: 3, hits: 2, damage: 600, death_rate: 1.5, hit_rate: 0.25, damage_rate: 75, bar: 1 },
  ],
  header: null,
  cast_timeline: [cast(NEW, ULATEK, 'Shield Wall', 1), cast(NEW, ULATEK, 'Ice Block', 2), cast(NEW, BELEDAR, 'Healthstone', 3)],
  chart_labels: [],
  chart_data: [],
  raid_nights: [NEW, OLD],
  boss_names: [ULATEK, BELEDAR],
  boss_nights: { [ULATEK]: [NEW, OLD], [BELEDAR]: [NEW] },
  all_tiers: [
    { id: 1, name: 'This Raid', is_current: true },
    { id: 2, name: 'Last Raid', is_current: false },
  ],
  selected_tier_id: 1,
};

/** What the page asked the site for. */
let requested: string[] = [];

/** Lets the page's request (and a navigation a test started) finish, and draws what came of it. */
async function settle(fixture: ComponentFixture<Host>): Promise<void> {
  await new Promise((resolve) => setTimeout(resolve));
  fixture.detectChanges();
}

/** Opens the raider page at `url`. */
async function open(url = '/raiders/1'): Promise<ComponentFixture<Host>> {
  const fixture = TestBed.createComponent(Host);
  fixture.detectChanges();
  await go(fixture, url);
  return fixture;
}

/** Goes to `url` on the page a test already opened. */
async function go(fixture: ComponentFixture<Host>, url: string): Promise<void> {
  await TestBed.inject(Router).navigateByUrl(url);
  await settle(fixture);
}

const page = (fixture: ComponentFixture<Host>): HTMLElement => fixture.nativeElement as HTMLElement;

/** A select of the filter bar, found by the label over it. */
function pick(root: HTMLElement, label: string): HTMLSelectElement {
  const field = [...root.querySelectorAll('app-filter-bar .rr-filter')].find(
    (element) => element.querySelector('.rr-filter-label')?.textContent?.trim() === label,
  );
  return field!.querySelector('select')!;
}

/** Picks a value as a visitor would: the select takes it and says it changed. */
function choose(select: HTMLSelectElement, value: string): void {
  select.value = value;
  select.dispatchEvent(new Event('change'));
}

function options(select: HTMLSelectElement): string[] {
  return [...select.options].map((option) => option.value);
}

/** The first table on the page, cell by cell; the cells' text with the page's whitespace taken out. */
function cells(root: HTMLElement, table = 0): string[][] {
  const element = root.querySelectorAll('table.rr-table')[table];
  if (!element) {
    return [];
  }
  return [...element.querySelectorAll(':scope > tbody > tr')].map((row) =>
    [...row.querySelectorAll(':scope > td')].map((cell) => (cell.textContent ?? '').replace(/\s+/g, ' ').trim()),
  );
}

describe('RaiderPage raid night and boss filters', () => {
  beforeEach(async () => {
    requested = [];
    await TestBed.configureTestingModule({
      imports: [Host],
      providers: [
        provideRouter([{ path: 'raiders/:id', component: RaiderPage }]),
        {
          provide: API_FETCH,
          useValue: async (input: RequestInfo | URL) => {
            requested.push(String(input));
            return new Response(JSON.stringify(ANSWER), { status: 200, headers: { 'Content-Type': 'application/json' } });
          },
        },
      ],
    }).compileComponents();
  });

  it('shows every boss of the whole tier, and offers every raid night and every boss', async () => {
    const fixture = await open();
    const root = page(fixture);
    expect(requested).toEqual(['/api/raiders/1']);
    // Ula'tek: 5 deaths on 10 wipe pulls, against the raid's 0.60. Beledar has no wipe pull, so no rate.
    expect(cells(root)).toEqual([
      [ULATEK, '9', '5', '0.50 avg 0.60', '1'],
      [BELEDAR, '5', '0', '—', '2'],
    ]);
    // The rate is coloured against the raid's: at or below it is green, as on the server-rendered page.
    expect(root.querySelector('table.rr-table .rr-badge')?.classList).toContain('rr-badge--success');
    expect(options(pick(root, 'Raid night'))).toEqual(['', NEW, OLD]);
    expect(options(pick(root, 'Boss'))).toEqual(['', ULATEK, BELEDAR]);
    expect(pick(root, 'Raid night').value).toBe('');
    expect(pick(root, 'Boss').value).toBe('');
  });

  it("keeps the bosses pulled on the night chosen, with that night's counts", async () => {
    const fixture = await open(`/raiders/1?night=${OLD}`);
    const root = page(fixture);
    // Beledar was pulled on the newer night only, so its row goes; Ula'tek shows the older night's counts.
    expect(cells(root)).toEqual([[ULATEK, '6', '2', '0.25 avg 0.60', '1']]);
    expect(pick(root, 'Raid night').value).toBe(OLD);

    await go(fixture, `/raiders/1?night=${NEW}`);
    // 3 deaths on 2 wipe pulls is above one and a half times the raid's 0.60: red. Nothing was caused that night.
    expect(cells(root)).toEqual([
      [ULATEK, '3', '3', '1.50 avg 0.60', '—'],
      [BELEDAR, '5', '0', '—', '2'],
    ]);
    expect(root.querySelector('table.rr-table .rr-badge')?.classList).toContain('rr-badge--danger');
    // Only the server sends the counts once: the filters never ask it again.
    expect(requested).toEqual(['/api/raiders/1']);
  });

  it("narrows the Boss select to the night's bosses, and lets a boss go that wasn't pulled that night", async () => {
    const fixture = await open(`/raiders/1?boss=${BELEDAR}`);
    const root = page(fixture);
    expect(pick(root, 'Boss').value).toBe(BELEDAR);
    expect(cells(root)).toEqual([[BELEDAR, '5', '0', '—', '2']]);

    choose(pick(root, 'Raid night'), OLD);
    await settle(fixture);
    // Beledar wasn't pulled on the older night: the pick goes from the select and from the address.
    expect(TestBed.inject(Router).url).toBe(`/raiders/1?night=${OLD}`);
    expect(pick(root, 'Boss').value).toBe('');
    expect(options(pick(root, 'Boss'))).toEqual(['', ULATEK]);
    expect(cells(root)).toEqual([[ULATEK, '6', '2', '0.25 avg 0.60', '1']]);
    expect(requested).toEqual(['/api/raiders/1']);

    // The same from a shared address.
    await go(fixture, `/raiders/1?boss=${BELEDAR}&night=${OLD}`);
    expect(pick(root, 'Boss').value).toBe('');
    expect(cells(root)).toEqual([[ULATEK, '6', '2', '0.25 avg 0.60', '1']]);
  });

  it('narrows the Parses table, counting best, median and kills over the kills of the night chosen', async () => {
    const fixture = await open('/raiders/1?tab=parses');
    const root = page(fixture);
    expect(cells(root)).toEqual([
      [ULATEK, '98', '88', '4', '80 90 98 86'],
      [BELEDAR, '70', '70', '1', '70'],
    ]);

    await go(fixture, `/raiders/1?tab=parses&night=${OLD}`);
    // Only Ula'tek was pulled that night, and only its three older kills count.
    expect(cells(root)).toEqual([[ULATEK, '98', '90', '3', '80 90 98']]);

    await go(fixture, `/raiders/1?tab=parses&boss=${BELEDAR}`);
    expect(cells(root)).toEqual([[BELEDAR, '70', '70', '1', '70']]);
  });

  it('keeps the rows of the night chosen and the boss chosen on Death Timeline, Mechanics and Defensives & Pots', async () => {
    const fixture = await open('/raiders/1?tab=timeline');
    const root = page(fixture);
    const firstCells = () => cells(root).map((row) => row.slice(0, 3));
    expect(firstCells()).toEqual([
      [NEW, ULATEK, '2'],
      [OLD, ULATEK, '5'],
      [NEW, BELEDAR, '1'],
    ]);
    await go(fixture, `/raiders/1?tab=timeline&night=${OLD}`);
    expect(firstCells()).toEqual([[OLD, ULATEK, '5']]);
    await go(fixture, `/raiders/1?tab=timeline&boss=${BELEDAR}`);
    expect(firstCells()).toEqual([[NEW, BELEDAR, '1']]);

    // Mechanics: only the hits of the night chosen are counted, and a group without any is left out.
    await go(fixture, '/raiders/1?tab=mechanics');
    expect(cells(root)).toEqual([
      ['▸', 'Venom', ULATEK, '3', '450'],
      ['▸', 'Slam', ULATEK, '1', '500'],
      ['▸', 'Rupture', BELEDAR, '1', '200'],
    ]);
    await go(fixture, `/raiders/1?tab=mechanics&night=${OLD}`);
    expect(cells(root)).toEqual([['▸', 'Venom', ULATEK, '2', '350']]);
    await go(fixture, `/raiders/1?tab=mechanics&boss=${BELEDAR}`);
    expect(cells(root)).toEqual([['▸', 'Rupture', BELEDAR, '1', '200']]);

    // Defensives & Pots: nothing was cast on the older night.
    await go(fixture, '/raiders/1?tab=tools');
    expect(firstCells()).toEqual([
      [NEW, ULATEK, '1'],
      [NEW, ULATEK, '1'],
      [NEW, BELEDAR, '1'],
    ]);
    await go(fixture, `/raiders/1?tab=tools&boss=${BELEDAR}`);
    expect(firstCells()).toEqual([[NEW, BELEDAR, '1']]);
    await go(fixture, `/raiders/1?tab=tools&night=${OLD}`);
    expect(root.querySelector('table.rr-table')).toBeFalsy();
    expect(root.textContent).toContain('Nothing recorded for these filters.');
  });

  it('does not narrow the per-raid-night trend', async () => {
    const fixture = await open(`/raiders/1?night=${OLD}&boss=${ULATEK}`);
    // The second table is the trend: every night of the tier stays in it.
    expect(cells(page(fixture), 1).map((row) => row[0])).toEqual([OLD, NEW]);
  });

  it('keeps the night and the boss in the address, where a reload or a shared link finds them', async () => {
    const fixture = await open();
    const root = page(fixture);
    const router = TestBed.inject(Router);
    choose(pick(root, 'Raid night'), NEW);
    await settle(fixture);
    expect(router.url).toBe(`/raiders/1?night=${NEW}`);
    choose(pick(root, 'Boss'), BELEDAR);
    await settle(fixture);
    expect(router.url).toBe(`/raiders/1?night=${NEW}&boss=${BELEDAR}`);
    expect(cells(root)).toEqual([[BELEDAR, '5', '0', '—', '2']]);
    expect(requested).toEqual(['/api/raiders/1']);

    // A boss stays picked when the night goes: it is still a boss the raider pulled.
    choose(pick(root, 'Raid night'), '');
    await settle(fixture);
    expect(router.url).toBe(`/raiders/1?boss=${BELEDAR}`);
    expect(pick(root, 'Boss').value).toBe(BELEDAR);

    // A page opened afresh at such an address (a reload, a shared link) shows the same.
    const reloaded = page(await open(`/raiders/1?boss=${BELEDAR}&night=${NEW}`));
    expect(pick(reloaded, 'Raid night').value).toBe(NEW);
    expect(pick(reloaded, 'Boss').value).toBe(BELEDAR);
    expect(cells(reloaded)).toEqual([[BELEDAR, '5', '0', '—', '2']]);
  });

  it('starts the address over on Reset and on a change of tier', async () => {
    const fixture = await open(`/raiders/1?tab=parses&tier_id=1&night=${NEW}&boss=${ULATEK}`);
    const root = page(fixture);
    const router = TestBed.inject(Router);
    const reset = [...root.querySelectorAll<HTMLButtonElement>('app-filter-bar button')].find(
      (button) => button.textContent?.trim() === 'Reset',
    );
    expect(reset).toBeTruthy();
    reset!.click();
    await settle(fixture);
    // Reset clears the tier, the night and the boss; the tab stays.
    expect(router.url).toBe('/raiders/1?tab=parses');
    expect(pick(root, 'Raid night').value).toBe('');
    expect(pick(root, 'Boss').value).toBe('');
    expect(cells(root)).toHaveLength(2);

    // Another tier is another tier's nights and bosses: both go, as on the server-rendered page.
    await go(fixture, `/raiders/1?tab=parses&night=${NEW}&boss=${BELEDAR}`);
    choose(pick(root, 'Tier'), '2');
    await settle(fixture);
    expect(router.url).toBe('/raiders/1?tier_id=2');
    expect(requested[requested.length - 1]).toBe('/api/raiders/1?tier_id=2');
  });
});
