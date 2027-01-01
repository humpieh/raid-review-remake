import { Component } from '@angular/core';
import { ComponentFixture, DeferBlockBehavior, DeferBlockState, TestBed } from '@angular/core/testing';
import { RouterOutlet, Router, provideRouter } from '@angular/router';
import { API_FETCH } from '../core/api';
import { ImproveResult, ImproveResultState } from './improve/improve.model';
import type { RaiderPageData } from './raider.model';
import { RaiderPage } from './raider.page';

/** Stands in for the app's shell: the page under test is created by the router, with its own route. */
@Component({
  imports: [RouterOutlet],
  template: '<router-outlet />',
})
class Host {}

const NEW = '2026-12-20';
const ULATEK = "Ula'tek";
const BELEDAR = 'Beledar';

const ANSWER: RaiderPageData = {
  raider: { id: 1, name: 'Anna', role: 'dps', class_name: 'Mage', spec_name: 'Fire', is_active: true },
  tier: { id: 1, name: 'This Raid', is_current: true },
  boss_summary: [
    { boss_name: ULATEK, pulls: 9, night_pulls: { [NEW]: 9 }, wipes: 8, night_wipes: { [NEW]: 8 }, raid_rate: 0.6, deaths: 5,
      night_deaths: { [NEW]: 5 }, caused: 1, night_caused: { [NEW]: 1 }, nights: [NEW] },
    { boss_name: BELEDAR, pulls: 5, night_pulls: { [NEW]: 5 }, wipes: 0, night_wipes: {}, raid_rate: 1, deaths: 0, night_deaths: {},
      caused: 2, night_caused: { [NEW]: 2 }, nights: [NEW] },
  ],
  // Three kills on Ula'tek (median 90), none on Beledar: the Improve tab's scope line counts them.
  parse_rows: [
    { boss_name: ULATEK, nights: [NEW], kills: [80, 90, 98].map((parse, n) => ({
      parse, ilvl_parse: null, amount: 1, metric: 'dps', spec: 'Fire', night: NEW, link: `https://www.warcraftlogs.com/reports/k${n}#fight=1`,
    })) },
    { boss_name: BELEDAR, nights: [NEW], kills: [] },
  ],
  death_timeline: [],
  mechanic_groups: [],
  night_trend: [],
  header: null,
  cast_timeline: [],
  chart_labels: [],
  chart_data: [],
  raid_nights: [NEW],
  boss_names: [ULATEK, BELEDAR],
  boss_nights: { [ULATEK]: [NEW], [BELEDAR]: [NEW] },
  all_tiers: [
    { id: 1, name: 'This Raid', is_current: true },
    { id: 2, name: 'Last Raid', is_current: false },
  ],
  selected_tier_id: 1,
};

/** An analysis's document as run_analysis stores it, with every list empty: the scope line is what it shows. */
const RESULT: ImproveResult = {
  boss: ULATEK, class: 'Mage', spec: 'Fire', metric: 'dps', tank: false, item_level: 333, bracket: [332, 334], ref_days: 14,
  refs_fetched: '2026-12-22T19:05', from_pull: { night: '2026-10-22', pull: 3 }, references: [], pool: 0, dropped: [],
  build: { n_refs: 10, swaps: [], hero: { mine: null, counts: [] }, talents: [], talents_same: 3, effects: [], stats: [] },
  rotation: { phases: [], cooldowns: [], windows: null, ramp: null, dots: null, am: null, healer: false, tank: false, pulls: 3, horizon_s: 100 },
};

const doneState = (newPulls = 1) => ({ status: 'done', message: null, updated_at: '2026-12-22T19:05', new_pulls: newPulls });
const doneResult = (result: unknown, newPulls = 1): ImproveResultState =>
  ({ status: 'done', message: null, updated_at: '2026-12-22T19:05:00+00:00', new_pulls: newPulls, result: result as ImproveResult | null });

/** What the page asked the site for, method first. */
let requested: string[] = [];
/** The bodies of the POSTs to start an analysis. */
let posted: string[] = [];
/** Per boss: what the state route and the result route answer; what a POST answers. */
let states: Record<string, unknown> = {};
let results: Record<string, unknown> = {};
let resultStatus = 200;
let postedState: unknown = { status: 'queued', message: 'Waiting to start', updated_at: '2026-12-22T19:05' };
/** Bosses whose result the site holds back until `release()` is called. */
let held: Set<string> = new Set();
let release: (() => void) | null = null;

const text = (node: Element | null | undefined): string => (node?.textContent ?? '').replace(/\s+/g, ' ').trim();

/** Lets the page's requests (and a navigation a test started) finish, and draws what came of them. The
 *  result's component is deferred: its block is waited for and drawn, so a test finds it rendered. */
async function settle(fixture: ComponentFixture<Host>): Promise<void> {
  await new Promise((resolve) => setTimeout(resolve));
  fixture.detectChanges();
  for (const block of await fixture.getDeferBlocks()) {
    await block.render(DeferBlockState.Complete);
  }
  fixture.detectChanges();
}

async function open(url = '/raiders/1?tab=improve'): Promise<ComponentFixture<Host>> {
  const fixture = TestBed.createComponent(Host);
  fixture.detectChanges();
  await TestBed.inject(Router).navigateByUrl(url);
  await settle(fixture);
  return fixture;
}

const root = (fixture: ComponentFixture<Host>): HTMLElement => fixture.nativeElement as HTMLElement;
const improveButton = (fixture: ComponentFixture<Host>): HTMLButtonElement => root(fixture).querySelector<HTMLButtonElement>('.rr-improve-controls .rr-btn')!;
const improveSelect = (fixture: ComponentFixture<Host>): HTMLSelectElement => root(fixture).querySelector<HTMLSelectElement>('.rr-improve-controls select')!;

/** A select of the filter bar, found by the label over it. */
function pick(page: HTMLElement, label: string): HTMLSelectElement {
  const field = [...page.querySelectorAll('app-filter-bar .rr-filter')].find(
    (element) => element.querySelector('.rr-filter-label')?.textContent?.trim() === label,
  );
  return field!.querySelector('select')!;
}

function choose(select: HTMLSelectElement, value: string): void {
  select.value = value;
  select.dispatchEvent(new Event('change'));
}

describe('RaiderPage Improve tab', () => {
  beforeEach(async () => {
    requested = [];
    posted = [];
    states = {};
    results = {};
    resultStatus = 200;
    postedState = { status: 'queued', message: 'Waiting to start', updated_at: '2026-12-22T19:05' };
    held = new Set();
    release = null;
    await TestBed.configureTestingModule({
      imports: [Host],
      // The result's component is deferred on the page (its own chunk): here it renders at once.
      deferBlockBehavior: DeferBlockBehavior.Playthrough,
      providers: [
        provideRouter([{ path: 'raiders/:id', component: RaiderPage }]),
        {
          provide: API_FETCH,
          useValue: async (input: RequestInfo | URL, init?: RequestInit) => {
            const url = String(input);
            const method = init?.method ?? 'GET';
            // A GET is written as its address, as the other specs' lists have them; a POST says so.
            requested.push(method === 'POST' ? `POST ${url}` : url);
            const json = (body: unknown, status = 200) =>
              new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
            if (url === '/api/raiders/1') {
              return json(ANSWER);
            }
            if (url === '/api/raiders/2') {
              return json({ ...ANSWER, raider: { ...ANSWER.raider, id: 2, name: 'Bob' } });
            }
            if (method === 'POST') {
              posted.push(String(init?.body));
              return json(postedState);
            }
            const boss = new URL(url, 'http://raid.review').searchParams.get('boss')!;
            // Another raider's answers are kept under '<id>:<boss>' (the first raider's under the boss, as the
            // tests set them): the page has to ask for the raider it shows.
            const raider = url.match(/^\/(?:api\/)?raiders\/(\d+)/)![1];
            const key = raider === '1' ? boss : `${raider}:${boss}`;
            if (/^\/api\/raiders\/\d+\/improve\/result/.test(url)) {
              if (held.has(key)) {
                await new Promise<void>((resolve) => { release = resolve; });
              }
              return json(results[key] ?? { status: 'none' }, resultStatus);
            }
            if (/^\/raiders\/\d+\/improve\?/.test(url)) {
              return json(states[key] ?? { status: 'none' });
            }
            throw new Error(`Unexpected request: ${method} ${url}`);
          },
        },
      ],
    }).compileComponents();
  });

  it('reads the first boss\'s state, and when it is done its result from the JSON route, and shows it as the app\'s own markup', async () => {
    states[ULATEK] = doneState();
    results[ULATEK] = doneResult(RESULT);
    const fixture = await open();
    const page = root(fixture);
    expect(requested).toEqual([
      '/api/raiders/1',
      `/raiders/1/improve?boss=${encodeURIComponent(ULATEK)}`,
      `/api/raiders/1/improve/result?boss=${encodeURIComponent(ULATEK)}`,
    ]);
    expect(improveSelect(fixture).value).toBe(ULATEK);
    const tab = page.querySelector('app-improve-tab')!;
    expect(text(tab)).toContain(`Compared with 10 top Fire Mage parses (DPS) on Ula'tek — item level 332–334, last 14 days.`);
    // Their parse here is the Parses tab's own kills: 80, 90 and 98 have the median 90.
    expect(text(tab)).toContain('Their parse here: 90 (median of 3 kills).');
    expect(tab.querySelector('.rr-parse')!.classList).toContain('rr-parse--purple');
    expect(text(tab)).toContain('1 new pull since.');
    expect(improveButton(fixture).textContent?.trim()).toBe('Update');
    // Nothing of the result is HTML inserted: the wrapper that held it is gone.
    expect(page.querySelector('.rr-improve')).toBeFalsy();
    expect(page.querySelector('[innerHTML]')).toBeFalsy();
  });

  it('starts the tab over for another raider: their boss and their analysis, and none of the previous raider\'s', async () => {
    states[ULATEK] = doneState();
    results[ULATEK] = doneResult(RESULT);
    // Bob's analysis of the same boss: a raid lists its bosses for both, so the boss alone tells whose it is.
    states[`2:${ULATEK}`] = doneState();
    results[`2:${ULATEK}`] = doneResult({ ...RESULT, spec: 'Frost' });
    const fixture = await open();
    expect(text(root(fixture))).toContain('Compared with 10 top Fire Mage parses');

    await TestBed.inject(Router).navigateByUrl('/raiders/2?tab=improve');
    await settle(fixture);

    expect(requested.slice(-3)).toEqual([
      '/api/raiders/2',
      `/raiders/2/improve?boss=${encodeURIComponent(ULATEK)}`,
      `/api/raiders/2/improve/result?boss=${encodeURIComponent(ULATEK)}`,
    ]);
    const page = text(root(fixture));
    expect(page).toContain('Compared with 10 top Frost Mage parses');
    expect(page).not.toContain('Fire Mage parses');
  });

  it('forgets the previous raider\'s message with the rest of their tab', async () => {
    states[ULATEK] = doneState();
    results[ULATEK] = doneResult(RESULT);
    resultStatus = 500;                     // the result route fails for Anna: the tab says so
    const fixture = await open();
    expect(root(fixture).querySelector('.rr-alert--bad')).not.toBeNull();

    resultStatus = 200;
    states[`2:${ULATEK}`] = doneState();
    results[`2:${ULATEK}`] = doneResult(RESULT);
    await TestBed.inject(Router).navigateByUrl('/raiders/2?tab=improve');
    await settle(fixture);

    expect(root(fixture).querySelector('.rr-alert--bad')).toBeNull();
    expect(text(root(fixture))).toContain('Compared with 10 top Fire Mage parses');
  });

  it('shows a boss without an analysis as a prompt, and Analyse starts it through the POST', async () => {
    const fixture = await open();
    expect(text(root(fixture))).toContain('Pick a boss to compare Anna with the top players of their spec. The first time takes a minute.');
    expect(root(fixture).querySelector('app-improve-tab')).toBeFalsy();
    expect(requested).toEqual(['/api/raiders/1', `/raiders/1/improve?boss=${encodeURIComponent(ULATEK)}`]);
    expect(improveButton(fixture).textContent?.trim()).toBe('Analyse');

    improveButton(fixture).click();
    await settle(fixture);
    expect(requested[requested.length - 1]).toBe('POST /raiders/1/improve');
    expect(posted).toEqual([JSON.stringify({ boss: ULATEK })]);
    // The POST's answer is the tab's state: queued, with the server's message for it.
    expect(text(root(fixture))).toContain('Waiting to start');
    expect(root(fixture).querySelector('app-improve-tab')).toBeFalsy();
    expect(improveButton(fixture).textContent?.trim()).toBe('Analyse');
  });

  it('starts a queued analysis the state route says is free to start, and shows the result that POST made', async () => {
    states[ULATEK] = { status: 'queued', message: null, updated_at: '2026-12-22T19:05', start: true };
    postedState = doneState(0);
    results[ULATEK] = doneResult(RESULT, 0);
    const fixture = await open();
    expect(requested).toEqual([
      '/api/raiders/1',
      `/raiders/1/improve?boss=${encodeURIComponent(ULATEK)}`,
      'POST /raiders/1/improve',
      `/api/raiders/1/improve/result?boss=${encodeURIComponent(ULATEK)}`,
    ]);
    expect(posted).toEqual([JSON.stringify({ boss: ULATEK })]);
    expect(text(root(fixture).querySelector('app-improve-tab'))).toContain('Compared with 10 top Fire Mage parses');
    expect(improveButton(fixture).textContent?.trim()).toBe('Update');
  });

  it('leaves a queued analysis to the server when the state route doesn\'t ask for it to be started', async () => {
    states[ULATEK] = { status: 'queued', message: 'Waiting for the import', updated_at: '2026-12-22T19:05' };
    const fixture = await open();
    expect(requested).toEqual(['/api/raiders/1', `/raiders/1/improve?boss=${encodeURIComponent(ULATEK)}`]);
    expect(posted).toEqual([]);
    expect(text(root(fixture))).toContain('Waiting for the import');
  });

  it('shows a running analysis\'s message, and a failed one as its error, each with the way on', async () => {
    states[ULATEK] = { status: 'running', message: 'Reading their build', updated_at: '2026-12-22T19:05' };
    states[BELEDAR] = { status: 'failed', message: 'Only 3 top Fire Mage parses on Beledar in the last 14 days: too few to compare.', updated_at: '2026-12-22T19:05' };
    const fixture = await open();
    expect(text(root(fixture))).toContain('Reading their build');
    expect(root(fixture).querySelector('app-improve-tab')).toBeFalsy();
    expect(root(fixture).querySelector('.rr-alert')).toBeFalsy();
    expect(improveButton(fixture).textContent?.trim()).toBe('Analyse');

    choose(improveSelect(fixture), BELEDAR);
    await settle(fixture);
    expect(requested[requested.length - 1]).toBe(`/raiders/1/improve?boss=${BELEDAR}`);
    expect(text(root(fixture).querySelector('.rr-alert--bad'))).toBe('Only 3 top Fire Mage parses on Beledar in the last 14 days: too few to compare.');
    expect(root(fixture).querySelector('app-improve-tab')).toBeFalsy();
    expect(improveButton(fixture).textContent?.trim()).toBe('Update');
  });

  it('says a result that can\'t be shown, and keeps Update as the way on', async () => {
    states[ULATEK] = doneState(2);
    results[ULATEK] = doneResult({ boss: ULATEK, build: {}, rotation: { phases: [], cooldowns: { 'Pillar of Frost': 45 } } }, 2);
    // A stored result that isn't JSON: the result route says null.
    states[BELEDAR] = doneState(0);
    results[BELEDAR] = doneResult(null, 0);
    const fixture = await open();
    const tab = root(fixture).querySelector('app-improve-tab')!;
    expect(text(tab)).toContain("This result was saved by an older version of the analysis, and can't be shown. Press Update to analyse this boss again.");
    expect(tab.querySelector('table')).toBeFalsy();
    expect(improveButton(fixture).textContent?.trim()).toBe('Update');

    choose(improveSelect(fixture), BELEDAR);
    await settle(fixture);
    expect(text(root(fixture).querySelector('app-improve-tab'))).toContain("This result can't be shown. Press Update to analyse this boss again.");
    expect(improveButton(fixture).textContent?.trim()).toBe('Update');
  });

  it('shows the result route\'s own failure as the tab\'s error', async () => {
    states[ULATEK] = doneState();
    results[ULATEK] = doneResult(RESULT);
    resultStatus = 500;
    const fixture = await open();
    expect(text(root(fixture).querySelector('.rr-alert--bad'))).toBe('Raid Review answered HTTP 500.');
    expect(root(fixture).querySelector('app-improve-tab')!.textContent?.trim()).toBe('');
    expect(improveButton(fixture).textContent?.trim()).toBe('Update');
  });

  it('reads another boss when it is picked, and shows nothing of the one before', async () => {
    states[ULATEK] = doneState();
    results[ULATEK] = doneResult(RESULT);
    states[BELEDAR] = doneState();
    results[BELEDAR] = doneResult({ ...RESULT, boss: BELEDAR, build: { ...RESULT.build, n_refs: 8 } });
    const fixture = await open();
    expect(text(root(fixture).querySelector('app-improve-tab'))).toContain('on Ula\'tek');

    choose(improveSelect(fixture), BELEDAR);
    await settle(fixture);
    expect(requested.slice(3)).toEqual([
      `/raiders/1/improve?boss=${BELEDAR}`,
      `/api/raiders/1/improve/result?boss=${BELEDAR}`,
    ]);
    const tab = root(fixture).querySelector('app-improve-tab')!;
    expect(text(tab)).toContain('Compared with 8 top Fire Mage parses (DPS) on Beledar');
    expect(text(tab)).not.toContain('on Ula\'tek');
    // No kill on Beledar: no parse chip.
    expect(tab.querySelector('.rr-parse')).toBeFalsy();
  });

  it('shows nothing of a result that arrives for a boss unpicked meanwhile', async () => {
    states[ULATEK] = doneState();
    results[ULATEK] = doneResult(RESULT);
    states[BELEDAR] = { status: 'none' };
    held = new Set([ULATEK]);
    const fixture = await open();
    // Ula'tek's result is held back: the tab waits for it.
    expect(root(fixture).querySelector('app-improve-tab')!.textContent?.trim()).toBe('');
    expect(text(root(fixture))).toContain('Loading analysis…');

    choose(improveSelect(fixture), BELEDAR);
    await settle(fixture);
    expect(text(root(fixture))).toContain('Pick a boss to compare Anna');
    release!();
    await settle(fixture);
    expect(text(root(fixture))).toContain('Pick a boss to compare Anna');
    expect(root(fixture).querySelector('app-improve-tab')).toBeFalsy();
    expect(text(root(fixture))).not.toContain('Loading analysis…');
    expect(text(root(fixture))).not.toContain('Compared with');
  });

  it('starts the tab over on a change of tier', async () => {
    states[ULATEK] = doneState();
    results[ULATEK] = doneResult(RESULT);
    const fixture = await open();
    expect(text(root(fixture).querySelector('app-improve-tab'))).toContain('Compared with 10');
    choose(pick(root(fixture), 'Tier'), '2');
    await settle(fixture);
    // The address starts over: the tab is the Overview again, and nothing of the Improve result stays.
    expect(TestBed.inject(Router).url).toBe('/raiders/1?tier_id=2');
    expect(root(fixture).querySelector('app-improve-tab')).toBeFalsy();
  });
});
