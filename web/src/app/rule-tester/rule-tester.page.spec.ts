import { TestBed } from '@angular/core/testing';
import { API_FETCH } from '../core/api';
import { RuleTesterPage } from './rule-tester.page';

const CODE = '1W7NrTznVb2CF9Dm';
const LINK = `https://www.warcraftlogs.com/reports/${CODE}`;

const IMPORTED_PULL = {
  id: 11,
  wcl_fight_id: 3,
  boss: 'Gnarlroot',
  difficulty: 'Heroic',
  difficulty_id: 4,
  kill: false,
  fight_pct: 12.5,
  phase: 2,
  duration_ms: 90_000,
  start_ms: 1_000_000,
  imported: true,
  records: 4,
  rules: 2,
};
const KILL_PULL = {
  ...IMPORTED_PULL,
  id: 12,
  wcl_fight_id: 4,
  kill: true,
  fight_pct: 100,
  phase: 3,
  duration_ms: 245_000,
  start_ms: 2_000_000,
  records: 0,
};

const SLAM = {
  key: 'slam',
  label: 'Slam',
  note: 'hit by the slam',
  sources: [['damage', 111]],
  excludes: ['tank'],
  application_gap_ms: 0,
  ticks_only: false,
  skip_ticks: false,
  carrier_debuff: 0,
  first_players: [],
  soak: null,
  same_as: [],
  difficulties: [],
  after_marked: [222, 15_000],
  wave: null,
  not_with: [],
};
const FIRST = {
  ...SLAM,
  key: 'first-hit',
  label: 'First Hit',
  note: '',
  sources: [['damage', 555]],
  first_players: [[555, 1]],
  difficulties: ['Mythic'],
  unless_marked: [222, 8_000],
  after_marked: [],
  wave: [222, 4_500, 5_500],
  not_with: [[333, 500, 500]],
};

const RECORD = {
  id: 0,
  stored: true,
  time_ms: 0,
  raider_id: 1,
  raider: 'Alice',
  role: 'dps',
  mechanic: 'slam',
  label: 'Slam',
  ability_id: 111,
  amount: 100,
  detail: null,
  verdict: 'counted',
  reason: null,
  note: null,
  hit_at_ms: null,
  blamed: false,
};

const REPORT = {
  source: 'imported',
  code: CODE,
  title: 'Thursday',
  when: '2026-12-18T00:00:00',
  pulls: [IMPORTED_PULL, KILL_PULL],
  fight: null,
};

const PULL = {
  pull: { ...IMPORTED_PULL, code: CODE, title: 'Thursday', size: 4 },
  lost: { time_ms: 60_000, kind: 'death', text: 'its 2nd death' },
  limit: 2,
  mechanics: [SLAM, FIRST],
  players: [],
  totals: [
    { raider_id: 1, raider: 'Alice', role: 'dps', hits: { slam: 2, 'first-hit': 0 }, total: 2, twice: 0, damage: 400 },
    { raider_id: 2, raider: 'Bob', role: 'tank', hits: { slam: null, 'first-hit': null }, total: 0, twice: 0, damage: 0 },
  ],
  deaths: [
    { id: 1, raider_id: 1, raider: 'Alice', time_ms: 30_000, ability: 'Falling', ability_id: 999, order: 1, counts: true, wipe_wipe: false, mechanic: null, counted_as: false },
    { id: 2, raider_id: 3, raider: 'Carol', time_ms: 60_000, ability: 'Slam', ability_id: 111, order: 2, counts: true, wipe_wipe: false, mechanic: 'Slam', counted_as: true },
  ],
  // In the order the site sends them: by time, then by rule.
  records: [
    { ...RECORD, id: 4, time_ms: 3_500, mechanic: 'first-hit', label: 'First Hit', ability_id: 555, verdict: 'left out', reason: 'Not among the first 1 players hit' },
    { ...RECORD, id: 1, time_ms: 10_000 },
    { ...RECORD, id: 2, time_ms: 10_000, verdict: 'joined', reason: 'The same instant as the record at 0:10', hit_at_ms: 10_000 },
    { ...RECORD, id: 3, time_ms: 12_000, raider_id: 2, raider: 'Bob', role: 'tank', note: 'Not counted for tanks in this pull' },
  ],
};

const LIVE = {
  pull: { ...IMPORTED_PULL, code: CODE, title: 'Thursday', size: 4, imported: false, records: null },
  events: 311,
  deaths: 2,
  rules: [SLAM, FIRST],
  read_at: '2026-12-30T18:52:03+00:00',
  abilities: [
    {
      kind: 'damage', ability_id: 555, name: 'First', events: 3, amount: 360, ticks: 0, players: 2, cast_by_more: 0,
      cast_by: [{ id: 10, name: 'Gnarlroot', kind: 'boss', events: 3, game_id: 10 }], cast_kind: 'boss',
      tracked: { key: 'first-hit', label: 'First Hit', note: '' },
    },
    {
      kind: 'damage', ability_id: 111, name: 'Slam', events: 4, amount: 500, ticks: 0, players: 1, cast_by_more: 0,
      cast_by: [{ id: 10, name: 'Gnarlroot', kind: 'boss', events: 3 }, { id: 1, name: 'Alice', kind: 'player', events: 1 }],
      cast_kind: 'mixed', tracked: { key: 'slam', label: 'Slam', note: 'hit by the slam' },
    },
    {
      kind: 'debuff', ability_id: 222, name: 'Mark', events: 2, amount: 0, ticks: 0, players: 1, cast_by_more: 1,
      cast_by: [
        { id: 10, name: 'Gnarlroot', kind: 'boss', events: 2 }, { id: 11, name: 'Egg', kind: 'npc', events: 1 },
        { id: 12, name: 'Wave', kind: 'npc', events: 1 }, { id: 13, name: 'Orb', kind: 'npc', events: 1 },
      ],
      cast_kind: 'mixed', tracked: null,
    },
  ],
};

const HIT = {
  time_ms: 0, player_id: 1, player: 'Alice', class: 'Druid', amount: 100, tick: false, type: 'damage',
  source_id: 10, source: 'Gnarlroot', verdict: 'counted', reason: null, hit_at_ms: null,
};

const ABILITY = {
  ability: { kind: 'damage', ability_id: 111, name: 'Slam' },
  tracked: SLAM,
  lost: { time_ms: 70_000, text: 'its 2nd death' },
  records: [
    { ...HIT, time_ms: 10_000 },
    { ...HIT, time_ms: 10_000, verdict: 'joined', reason: 'The same instant as the record at 0:10', hit_at_ms: 10_000 },
    { ...HIT, time_ms: 75_000, verdict: 'left out', reason: 'After the pull was lost (its 2nd death)' },
  ],
  hits: [{ player_id: 1, player: 'Alice', hits: 1 }],
  hits_total: 1,
  note: 'Read straight from Warcraft Logs, one ability at a time.',
};

/** The same pull's Mark debuff, which no rule of the site tracks. */
const UNTRACKED = {
  ability: { kind: 'debuff', ability_id: 222, name: 'Mark' },
  tracked: null,
  lost: { time_ms: 70_000, text: 'its 2nd death' },
  records: [{ ...HIT, time_ms: 15_000, amount: null, type: 'applydebuff' }],
  hits: [{ player_id: 1, player: 'Alice', hits: 1 }],
  hits_total: 1,
  note: 'Read straight from Warcraft Logs, one ability at a time.',
};

interface Answer {
  status?: number;
  /** The answer's body; of a refusal, its one sentence. */
  body: unknown;
}

interface Answers {
  report?: Answer;
  pull?: Answer;
  live?: Answer | ((url: string) => Answer);
  ability?: Answer | ((url: string) => Answer);
  /** The kept reads (an empty list unless given), reading a pull again, and removing a kept read. */
  reads?: Answer;
  readAgain?: Answer;
  remove?: Answer;
}

/** A site that answers the tester's addresses from a table, and remembers what was asked. */
function site(answers: Answers = {}, calls: string[] = []) {
  return async (input: RequestInfo | URL) => {
    const url = String(input);
    calls.push(url);
    const answer = url.includes('/api/rule-tester/live/read')
      ? answers.readAgain
      : url.includes('/api/rule-tester/live/remove')
        ? answers.remove
        : url.endsWith('/api/rule-tester/reads')
          ? answers.reads ?? { body: { reads: [] } }
          : url.includes('/api/rule-tester/report')
            ? answers.report
            : url.includes('/api/rule-tester/pull')
              ? answers.pull
              : url.includes('/api/rule-tester/live')
                ? answers.live
                : answers.ability;
    const chosen = typeof answer === 'function' ? answer(url) : answer;
    if (!chosen) {
      throw new Error(`nothing to answer ${url} with`);
    }
    const status = chosen.status ?? 200;
    return new Response(JSON.stringify(status === 200 ? chosen.body : { detail: chosen.body }), {
      status,
      headers: { 'Content-Type': 'application/json' },
    });
  };
}

type Fixture = ReturnType<typeof TestBed.createComponent<RuleTesterPage>>;

async function mount(fetcher: ReturnType<typeof site>): Promise<Fixture> {
  await TestBed.configureTestingModule({
    imports: [RuleTesterPage],
    providers: [{ provide: API_FETCH, useValue: fetcher }],
  }).compileComponents();
  const fixture = TestBed.createComponent(RuleTesterPage);
  fixture.detectChanges();
  return fixture;
}

async function settle(fixture: Fixture): Promise<void> {
  await new Promise((resolve) => setTimeout(resolve));
  fixture.detectChanges();
}

/** Types the report's address and presses Open. */
function open(fixture: Fixture, link = LINK): void {
  const compiled = fixture.nativeElement as HTMLElement;
  const input = compiled.querySelector('input[name="report"]') as HTMLInputElement;
  input.value = link;
  input.dispatchEvent(new Event('input'));
  fixture.detectChanges();
  (compiled.querySelector('.rr-tester-open button') as HTMLButtonElement).click();
}

function button(compiled: HTMLElement, text: string): HTMLButtonElement {
  const found = [...compiled.querySelectorAll('button')].find((candidate) => candidate.textContent?.trim() === text);
  expect(found?.textContent?.trim()).toBe(text);
  return found as HTMLButtonElement;
}

function rows(compiled: HTMLElement, table: string): string[][] {
  return [...compiled.querySelectorAll(`${table} tbody tr`)].map((row) =>
    [...row.querySelectorAll('td')].map((cell) => (cell.textContent ?? '').replace(/\s+/g, ' ').trim()),
  );
}

/** The page as it reads: its text with runs of whitespace collapsed, as a browser shows them. */
function text(compiled: HTMLElement): string {
  return (compiled.textContent ?? '').replace(/\s+/g, ' ').trim();
}

/** The rules table: each rule, what it counts, what else it says, and where it counts. */
function rules(compiled: HTMLElement) {
  return [...compiled.querySelectorAll('.rr-tester-rules tbody tr')].map((row) => {
    const cells = row.querySelectorAll('td');
    return {
      rule: (cells[0].textContent ?? '').replace(/\s+/g, ' ').trim(),
      counts: (cells[1].textContent ?? '').trim(),
      notes: [...cells[2].querySelectorAll('li')].map((line) => (line.textContent ?? '').trim()),
      where: (cells[3].textContent ?? '').trim(),
    };
  });
}

/** Picks a value in one of the page's selects, as a visitor would. */
function pick(select: HTMLSelectElement | null, value: string): void {
  expect(select).not.toBeNull();
  (select as HTMLSelectElement).value = value;
  (select as HTMLSelectElement).dispatchEvent(new Event('change'));
}

describe('RuleTesterPage', () => {
  beforeEach(() => {
    document.cookie = 'rr_deaths=; path=/; Max-Age=0';
  });

  it('opens with nothing asked but the kept reads, and Open stays off until there is an address', async () => {
    const calls: string[] = [];
    const fixture = await mount(site({}, calls));
    const compiled = fixture.nativeElement as HTMLElement;
    expect(calls).toEqual(['/api/rule-tester/reads']);
    expect(compiled.querySelector('.rr-page-title')?.textContent).toContain('Rule tester');
    expect(button(compiled, 'Open').disabled).toBe(true);
    expect(compiled.querySelector('table')).toBeFalsy();
  });

  it('shows an imported report, and the verdict on every record of a pull picked in it', async () => {
    const calls: string[] = [];
    const fixture = await mount(site({ report: { body: REPORT }, pull: { body: PULL } }, calls));
    open(fixture);
    await settle(fixture);
    await settle(fixture);

    const compiled = fixture.nativeElement as HTMLElement;
    expect(calls).toEqual(['/api/rule-tester/reads', `/api/rule-tester/report?q=${encodeURIComponent(LINK)}`]);
    expect(compiled.textContent).toContain('Thursday');
    expect(compiled.textContent).toContain('Imported');
    expect(compiled.textContent).toContain('18 Dec 2026 · 2 pulls');
    expect(compiled.textContent).not.toContain('Nothing after');
    expect(rows(compiled, '.rr-tester-pulls')).toEqual([
      ['3', 'Gnarlroot', 'Heroic', 'Wipe', '1:30', '—', '2', '4'],
      ['4', 'Gnarlroot', 'Heroic', 'Kill', '4:05', '—', '2', '0'],
    ]);

    button(compiled, '3').click();
    await settle(fixture);
    expect(calls[2]).toBe('/api/rule-tester/pull?fight=11');

    expect(compiled.textContent).toContain('Heroic · wipe · 1:30');
    expect(compiled.textContent).toContain('Nothing after 1:00 counts. The pull was lost there: its 2nd death.');
    // The hits the Mechanics page counts in this pull: a column per rule, blank where the role isn't counted.
    expect(rows(compiled, '.rr-table:not(.rr-tester-pulls):not(.rr-tester-rules):not(.rr-tester-deaths):not(.rr-tester-records)')).toEqual([
      ['Alice', 'dps', '2', '0', '2', '400'],
      ['Bob', 'tank', '—', '—', '0', '0'],
    ]);
    expect(compiled.querySelector('a[href="https://www.warcraftlogs.com/reports/1W7NrTznVb2CF9Dm#fight=3"]')).toBeTruthy();
    // The boss's rules as the site has them, in the words of their definitions.
    expect(rules(compiled)).toEqual([
      { rule: 'Slam slam', counts: 'damage 111', notes: ['not counted for tank', 'only for a player marked by 222 in the 15 s before'], where: 'hit by the slam' },
      {
        rule: 'First Hit first-hit',
        counts: 'damage 555',
        notes: ['not counted for tank', 'the first 1 player hit by 555, their first hit alone', 'Mythic only', 'only for a player not marked by 222 in the 8 s before',
          'only 4.5 to 5.5 s after 222 landed on anyone', "not beside the player's own hit by 333 (0.5 s before to 0.5 s after)"],
        where: '—',
      },
    ]);
    expect(rows(compiled, '.rr-tester-deaths')).toEqual([
      ['0:30', 'Alice', 'Falling 999', 'Yes', '—'],
      ['1:00', 'Carol', 'Slam 111', 'Yes', 'Slam'],
    ]);
    // Every record with its verdict, and why.
    expect(rows(compiled, '.rr-tester-records')).toEqual([
      ['0:03', 'Alice', 'First Hit', '555', '100', '—', 'Left out', 'Not among the first 1 players hit'],
      ['0:10', 'Alice', 'Slam', '111', '100', '—', 'Counted', '—'],
      ['0:10', 'Alice', 'Slam', '111', '100', '—', 'Same hit', 'The same instant as the record at 0:10'],
      ['0:12', 'Bob', 'Slam', '111', '100', '—', 'Counted', 'Not counted for tanks in this pull'],
    ]);
    expect(compiled.querySelector('[data-records="count"]')?.textContent?.replace(/\s+/g, ' ').trim()).toBe(
      '2 counted · 1 the same hit · 1 left out',
    );
  });

  it('filters the records by rule, by player and by verdict', async () => {
    const fixture = await mount(site({ report: { body: REPORT }, pull: { body: PULL } }));
    open(fixture);
    await settle(fixture);
    await settle(fixture);
    const compiled = fixture.nativeElement as HTMLElement;
    button(compiled, '3').click();
    await settle(fixture);

    const shown = () => rows(compiled, '.rr-tester-records').map((row) => `${row[1]} ${row[2]} ${row[6]}`);
    const count = () => compiled.querySelector('[data-records="count"]')?.textContent?.replace(/\s+/g, ' ').trim();

    pick(compiled.querySelector('[data-records="rule"]'), 'First Hit');
    fixture.detectChanges();
    expect(shown()).toEqual(['Alice First Hit Left out']);
    expect(count()).toBe('2 counted · 1 the same hit · 1 left out · 1 shown');

    pick(compiled.querySelector('[data-records="player"]'), 'Alice');
    fixture.detectChanges();
    expect(shown()).toEqual(['Alice First Hit Left out']);

    pick(compiled.querySelector('[data-records="verdict"]'), 'counted');
    fixture.detectChanges();
    expect(shown()).toEqual([]);

    pick(compiled.querySelector('[data-records="rule"]'), '');
    fixture.detectChanges();
    expect(shown()).toEqual(['Alice Slam Counted']);

    pick(compiled.querySelector('[data-records="verdict"]'), 'joined');
    fixture.detectChanges();
    expect(shown()).toEqual(['Alice Slam Same hit']);
  });

  it('reads the pull again at another wipe limit, as the verdicts are judged at it', async () => {
    const calls: string[] = [];
    const fixture = await mount(site({ report: { body: REPORT }, pull: { body: PULL } }, calls));
    open(fixture);
    await settle(fixture);
    await settle(fixture);
    const compiled = fixture.nativeElement as HTMLElement;
    button(compiled, '3').click();
    await settle(fixture);
    expect(calls.filter((url) => url.includes('/pull?'))).toEqual(['/api/rule-tester/pull?fight=11']);

    pick(compiled.querySelector('app-filter-bar select'), '3');
    await settle(fixture);
    expect(calls.filter((url) => url.includes('/pull?'))).toEqual(['/api/rule-tester/pull?fight=11', '/api/rule-tester/pull?fight=11']);
    // The filter bar shows the wipe limit alone here: no tier, night or boss to pick.
    expect(compiled.querySelectorAll('app-filter-bar select').length).toBe(1);
    expect(compiled.querySelector('app-filter-bar')?.textContent).toContain('Wipe at');
  });

  it('reads an imported pull from Warcraft Logs when asked, and one ability at a click', async () => {
    const calls: string[] = [];
    const fixture = await mount(site({
      report: { body: REPORT },
      pull: { body: PULL },
      live: { body: LIVE },
      ability: (url) => ({ body: url.includes('ability_id=222') ? UNTRACKED : ABILITY }),
    }, calls));
    open(fixture);
    await settle(fixture);
    await settle(fixture);
    const compiled = fixture.nativeElement as HTMLElement;
    button(compiled, '3').click();
    await settle(fixture);
    expect(compiled.querySelector('.rr-tester-abilities')).toBeFalsy();

    button(compiled, 'Read this pull from Warcraft Logs').click();
    await settle(fixture);
    expect(calls).toContain(`/api/rule-tester/live?code=${CODE}&fight=3`);
    expect(calls.at(-1)).toBe('/api/rule-tester/reads');      // the read is kept: the list is read again
    expect(compiled.textContent).toContain(
      'read from Warcraft Logs on 30 Dec 2026, 19:52 · 311 events on the players · 2 deaths',
    );
    expect(rows(compiled, '.rr-tester-abilities')).toEqual([
      ['First 555', 'Damage', 'Gnarlroot (id 10)', '360', '3', '—', '2', 'First Hit'],
      ['Slam 111', 'Damage', 'Gnarlroot, Alice', '500', '4', '—', '1', 'Slam'],
      ['Mark 222', 'Debuff', 'Gnarlroot, Egg, Wave, Orb and 1 more', '—', '2', '—', '1', '—'],
    ]);
    // The site's own records stay on the page next to what Warcraft Logs holds.
    expect(compiled.querySelector('.rr-tester-records')).toBeTruthy();

    button(compiled, 'Mark').click();
    await settle(fixture);
    expect(calls.at(-1)).toBe(`/api/rule-tester/ability?code=${CODE}&fight=3&kind=debuff&ability_id=222`);
    expect(text(compiled)).toContain('Mark debuff · ID 222');
    expect(text(compiled)).toContain('No rule of the site tracks this ability');

    button(compiled, 'Slam').click();
    await settle(fixture);
    expect(calls.at(-1)).toBe(`/api/rule-tester/ability?code=${CODE}&fight=3&kind=damage&ability_id=111`);
    expect(text(compiled)).toContain(
      "1 hit by the site's counting · nothing after 1:10 counts (its 2nd death)",
    );
    expect(compiled.querySelector('.rr-tester-hits')?.textContent?.replace(/\s+/g, ' ').trim()).toBe('Alice: 1');
    expect(rows(compiled, '.rr-tester-ability')).toEqual([
      ['0:10', 'Alice', 'Gnarlroot', '100', 'hit', 'Counted', '—'],
      ['0:10', 'Alice', 'Gnarlroot', '100', 'hit', 'Same hit', 'The same instant as the record at 0:10'],
      ['1:15', 'Alice', 'Gnarlroot', '100', 'hit', 'Left out', 'After the pull was lost (its 2nd death)'],
    ]);
  });

  it('goes straight to Warcraft Logs for a report the site has not imported, and to the pull its address names', async () => {
    const calls: string[] = [];
    const notImported = {
      ...REPORT,
      source: 'warcraft logs',
      title: 'Mythic night',
      when: '2026-11-14T22:13:20Z',
      zone: 'Zone',
      fight: 3,
      pulls: [{ ...IMPORTED_PULL, id: null, imported: false, records: null, rules: 2, size: 20 }],
    };
    const fixture = await mount(site({ report: { body: notImported }, live: { body: LIVE } }, calls));
    open(fixture, `${LINK}#fight=3`);
    await settle(fixture);
    await settle(fixture);

    const compiled = fixture.nativeElement as HTMLElement;
    expect(calls).toEqual([
      '/api/rule-tester/reads',
      `/api/rule-tester/report?q=${encodeURIComponent(`${LINK}#fight=3`)}`,
      `/api/rule-tester/live?code=${CODE}&fight=3`,
      '/api/rule-tester/reads',
    ]);
    expect(compiled.textContent).toContain('Mythic night');
    expect(compiled.textContent).toContain('Not imported');
    expect(compiled.textContent).toContain('Zone · 14 Nov 2026, 23:13 · 1 pull');
    expect(compiled.querySelector('.rr-tester-records')).toBeFalsy();
    expect(compiled.querySelector('.rr-tester-abilities')).toBeTruthy();
    // While the read is open, the pull's own button gives way to the two in the card of what was read.
    expect(button(compiled, 'Read again from Warcraft Logs').disabled).toBe(false);
    expect(button(compiled, 'Remove this read').disabled).toBe(false);
    expect(
      [...compiled.querySelectorAll('button')].some(
        (candidate) => candidate.textContent?.trim() === 'Read this pull from Warcraft Logs',
      ),
    ).toBe(false);
  });

  it('lists the reads the site keeps, opens one on its pull, and removes one', async () => {
    const calls: string[] = [];
    const KEPT = [
      { report_code: CODE, wcl_fight_id: 3, boss: 'Gnarlroot', difficulty: 'Heroic', events: 311, read_at: '2026-12-30T18:52:03+00:00' },
      { report_code: 'Z'.repeat(16), wcl_fight_id: 9, boss: null, difficulty: null, events: 12, read_at: '2026-12-29T08:00:00+00:00' },
    ];
    const fixture = await mount(
      site(
        {
          // The address the row opens names pull 3: the site's answer says so too.
          report: { body: { ...REPORT, fight: 3 } },
          pull: { body: PULL },
          reads: { body: { reads: KEPT } },
          remove: { body: { ok: true, removed: true, reads: [KEPT[0]] } },
        },
        calls,
      ),
    );
    await settle(fixture);
    const compiled = fixture.nativeElement as HTMLElement;
    const shown = () => rows(compiled, '.rr-tester-kept');
    const removes = () =>
      [...compiled.querySelectorAll('.rr-tester-kept tbody tr button')].filter(
        (candidate) => candidate.textContent?.trim() === 'Remove',
      ) as HTMLButtonElement[];
    expect(text(compiled)).toContain('Reads kept from Warcraft Logs 2');
    expect(text(compiled)).toContain('A pull read from Warcraft Logs stays here until it is removed');
    expect(shown()).toEqual([
      [CODE, '#3', 'Gnarlroot', 'Heroic', '311', '30 Dec 2026, 19:52', 'Open Remove'],
      ['Z'.repeat(16), '#9', '—', '—', '12', '29 Dec 2026, 09:00', 'Open Remove'],
    ]);

    removes()[1].click();
    await settle(fixture);
    expect(calls.at(-1)).toBe('/api/rule-tester/live/remove');
    expect(shown()).toEqual([[CODE, '#3', 'Gnarlroot', 'Heroic', '311', '30 Dec 2026, 19:52', 'Open Remove']]);

    // Open: the report on that pull, from the site's own rows while it is imported.
    ([...compiled.querySelectorAll('.rr-tester-kept tbody tr button')].find(
      (candidate) => candidate.textContent?.trim() === 'Open',
    ) as HTMLButtonElement).click();
    await settle(fixture);
    await settle(fixture);
    expect(calls.slice(-2)).toEqual([
      `/api/rule-tester/report?q=${encodeURIComponent(`${LINK}#fight=3`)}`,
      '/api/rule-tester/pull?fight=11',
    ]);
    expect((compiled.querySelector('input[name="report"]') as HTMLInputElement).value).toBe(`${LINK}#fight=3`);
    expect(compiled.querySelector('.rr-tester-kept-open')).toBeTruthy();      // the pull that is open, marked
  });

  it('says when the open pull was read, reads it again on request, and removing the read closes what it showed', async () => {
    const calls: string[] = [];
    const KEPT = { report_code: CODE, wcl_fight_id: 3, boss: 'Gnarlroot', difficulty: 'Heroic', events: 311, read_at: '2026-12-30T18:52:03+00:00' };
    const anew = { ...LIVE, events: 300, read_at: '2026-12-30T19:40:00+00:00' };
    const fixture = await mount(
      site(
        {
          report: { body: REPORT },
          pull: { body: PULL },
          live: { body: LIVE },
          ability: { body: ABILITY },
          reads: { body: { reads: [KEPT] } },
          readAgain: { body: anew },
          remove: { body: { ok: true, removed: true, reads: [] } },
        },
        calls,
      ),
    );
    open(fixture);
    await settle(fixture);
    await settle(fixture);
    const compiled = fixture.nativeElement as HTMLElement;
    button(compiled, '3').click();
    await settle(fixture);
    button(compiled, 'Read this pull from Warcraft Logs').click();
    await settle(fixture);
    expect(text(compiled)).toContain('read from Warcraft Logs on 30 Dec 2026, 19:52');

    button(compiled, 'Slam').click();
    await settle(fixture);
    expect(compiled.querySelector('.rr-tester-ability')).toBeTruthy();

    button(compiled, 'Read again from Warcraft Logs').click();
    await settle(fixture);
    expect(calls.slice(-2)).toEqual(['/api/rule-tester/live/read', '/api/rule-tester/reads']);
    expect(text(compiled)).toContain('read from Warcraft Logs on 30 Dec 2026, 20:40');
    expect(text(compiled)).toContain('300 events on the players');
    expect(compiled.querySelector('.rr-tester-ability')).toBeFalsy();      // it was cut from the read before

    button(compiled, 'Remove this read').click();
    await settle(fixture);
    expect(calls.at(-1)).toBe('/api/rule-tester/live/remove');
    expect(compiled.querySelector('.rr-tester-abilities')).toBeFalsy();
    expect(compiled.querySelector('.rr-tester-kept')).toBeFalsy();        // nothing is kept any more
    expect(compiled.querySelector('.rr-tester-records')).toBeTruthy();    // the site's own records stay
    expect(button(compiled, 'Read this pull from Warcraft Logs').disabled).toBe(false);
  });

  it('keeps what it showed when the site refuses to remove a read', async () => {
    const fixture = await mount(
      site({
        report: { body: REPORT },
        pull: { body: PULL },
        live: { body: LIVE },
        remove: { status: 403, body: 'Only an admin can use the rule tester.' },
      }),
    );
    open(fixture);
    await settle(fixture);
    await settle(fixture);
    const compiled = fixture.nativeElement as HTMLElement;
    button(compiled, '3').click();
    await settle(fixture);
    button(compiled, 'Read this pull from Warcraft Logs').click();
    await settle(fixture);
    button(compiled, 'Remove this read').click();
    await settle(fixture);
    expect(compiled.querySelector('[role="alert"]')?.textContent).toContain('Only an admin can use the rule tester.');
    expect(compiled.querySelector('.rr-tester-abilities')).toBeTruthy();
  });

  it('says what the site answered when it refused', async () => {
    const fixture = await mount(site({ report: { status: 404, body: 'Warcraft Logs has no report with that code.' } }));
    open(fixture);
    await settle(fixture);
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.querySelector('[role="alert"]')?.textContent).toContain('Raid Review answered HTTP 404: Warcraft Logs has no report with that code.');
    expect(compiled.querySelector('table')).toBeFalsy();
  });

  it('says when Warcraft Logs allows requests again', async () => {
    const fixture = await mount(site({ report: { status: 429, body: 'Warcraft Logs allows requests again at 21:40.' } }));
    open(fixture);
    await settle(fixture);
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.querySelector('[role="alert"]')?.textContent).toContain('Warcraft Logs allows requests again at 21:40.');
    // The address stays in the field, so Open can be pressed again once Warcraft Logs lets requests through.
    expect(button(compiled, 'Open').disabled).toBe(false);
  });

  it('keeps the report when the pull asked for is gone from the site', async () => {
    const fixture = await mount(site({ report: { body: REPORT }, pull: { status: 404, body: 'The site holds no such pull.' } }));
    open(fixture);
    await settle(fixture);
    await settle(fixture);
    const compiled = fixture.nativeElement as HTMLElement;
    button(compiled, '3').click();
    await settle(fixture);
    expect(compiled.textContent).toContain('Thursday');
    expect(compiled.querySelector('[role="alert"]')?.textContent).toContain('The site holds no such pull.');
    expect(compiled.querySelector('.rr-tester-records')).toBeFalsy();
  });
});
