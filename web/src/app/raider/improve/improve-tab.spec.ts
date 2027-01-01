import { ComponentFixture, TestBed } from '@angular/core/testing';
import { fixed, pythonRound } from '../format';
import { ImproveResult, ImproveResultState, ImproveRow, ImproveTalent, ImproveVerdict } from './improve.model';
import { ImproveTabComponent } from './improve-tab.component';

/** One metric row as app/rotation.py's _row writes it. */
const row = (
  label: string, kind: string, mine: number, low: number, median: number, high: number,
  verdict: ImproveVerdict, unit: string, fmt = '{:.0f}', extra: Partial<ImproveRow> = {},
): ImproveRow => ({ label, kind, mine, low, median, high, verdict, unit, fmt, gap: 0, ...extra });

const talent = (name: string, spellId: number | null, takers: number, mine: number, usual: number, status: ImproveTalent['status']): ImproveTalent =>
  ({ name, spell_id: spellId, tree: 'class', node: 1, mine, takers, of: 10, usual_points: usual, status });

const WCL = 'https://www.warcraftlogs.com/reports/';
const WOWHEAD = 'https://www.wowhead.com/spell=';

/** A full analysis as run_analysis stores it: every section the tab can show, with a row in each. */
const RESULT: ImproveResult = {
  boss: "Ula'tek", class: 'Rogue', spec: 'Assassination', metric: 'dps', tank: true, item_level: 333, bracket: [332, 334],
  ref_days: 14, refs_fetched: '2026-12-22T19:05', from_pull: { night: '2026-10-22', pull: 3 },
  references: [
    { name: 'Topa', server: 'Stormrage', region: 'EU', amount: 1_234_567, item_level: 333, report: 'R'.repeat(16), fight: 1, flags: ['died'] },
    { name: 'Topb', server: null, region: 'US', amount: 45_300, item_level: 334, report: 'S'.repeat(16), fight: 2, flags: [] },
  ],
  pool: 12,
  dropped: [{ name: 'Loggy', server: 'Kazzak', region: 'EU', amount: 9e5, item_level: 334, report: 'T'.repeat(16), fight: 3, flags: ['died', 'avoidable hits'] }],
  build: {
    n_refs: 10,
    talents_same: 7,
    hero: { mine: 'Deathstalker', counts: [['Fatebound', 7], ['Deathstalker', 3]] },
    talents: [],
    swaps: [
      { tree: 'class', fewer: [], rows: [
        { common: talent('Sprint', 101, 9, 0, 1, 'missing'), yours: null, choice: false },
        { common: talent('Thistle Tea', 301, 9, 0, 1, 'missing'), yours: talent('Thistle Tea', 302, 1, 1, 1, 'extra'), choice: true },
      ] },
      { tree: 'spec', fewer: [talent('Lethal Dose', 104, 10, 1, 2, 'fewer')], rows: [] },
      { tree: 'hero', fewer: [talent('Darkest Night', 120, 10, 1, 2, 'fewer')], rows: [] },
    ],
    effects: [{ key: 'Arcanoweave Lining', n: 7, mine: true }, { key: 'Blue embellishment', n: 3, mine: false }],
    stats: [
      { stat: 'Crit', mine: 27.4, low: 25.1, median: 26, high: 28.2, outside: false },
      { stat: 'Haste', mine: 35.6, low: 20.1, median: 22, high: 24.9, outside: true },
    ],
  },
  rotation: {
    healer: false, tank: true, pulls: 3, horizon_s: 120,
    cooldowns: [row('Pillar of Frost', 'cd', 67, 90, 95, 100, 'worse', '%', '{:.0f}', { ability: 51271, cooldown_s: 90 })],
    windows: {
      share: row('Time inside a cooldown window', 'share', 30, 25, 28, 32, 'normal', '%'),
      capped: null,
      pool: [row('Pillar of Frost', 'pool', 40, 60, 70, 80, 'different', '', '{:.0f}', { ability: 51271 })],
      stacked: [row('Pillar of Frost pressed while Frostpillar is up', 'stack', 50, 60, 70, 80, 'different', '%')],
      abilities: [{
        label: 'Howling Blast', ability: 49184, verdict: 'different', where: 'in', gap: 0.2,
        inside: row('Howling Blast', 'in', 12, 15, 17, 20, 'different', '/min', '{:.1f}'),
        outside: row('Howling Blast', 'out', 3, 4, 5, 6, 'normal', '/min', '{:.1f}'),
      }],
    },
    ramp: [{ hit: 123, label: 'Vile Ambush', mine_hits: 2, refs: 8, rows: [row('Healing Wave', 'cast', 4, 5, 6, 7, 'worse', '', '{:.1f}')] }],
    dots: [{
      ability: 1943, label: 'Rupture', target: "Ula'tek",
      drops: [
        { drop_s: 45, back_s: 52, mine: 3, of: 3, top: 1, top_of: 10, refresh: { low: 40, high: 44, median: 42, n: 9 } },
        { drop_s: 100, back_s: 110, mine: 2, of: 3, top: 2, top_of: 10, refresh: null },
      ],
    }],
    am: {
      pulls: 3, refs: 9,
      rows: [
        row('Time tanking (share of the pull)', 'tanking', 80, 50, 60, 70, 'info', '%'),
        row('Shield Block up while tanking', 'am', 70, 85, 90, 95, 'worse', '%', '{:.0f}', { ability: 132404 }),
      ],
    },
    phases: [{
      phase: 1, name: 'Stage One', horizon_s: 90, pulls: 3, refs: 10,
      rows: {
        overall: [row('Active time', 'active', 80, 85, 90, 95, 'worse', '%'), row('Damage per second, all targets', 'dps', 1_234_567, 1_500_000, 1_600_000, 1_700_000, 'worse', '', '{:,.0f}')],
        abilities: Array.from({ length: 14 }, (_, i) =>
          row(`Ability ${i + 1}`, 'cpm', 10 + i, 12, 14, 16, i ? 'normal' : 'different', '/min', '{:.1f}', { ability: 1000 + i })),
        buffs: [row('Slice and Dice', 'buffs', 90, 95, 97, 99, 'worse', '%', '{:.0f}', { ability: 5171 })],
        dots: [],
      },
      findings: [
        row('Rupture', 'dots', 85, 95, 97, 99, 'worse', '%', '{:.0f}', { ability: 1943 }),
        row('Slice and Dice', 'buffs', 90, 95, 97, 99, 'worse', '%', '{:.0f}', { ability: 5171 }),
        row('Backstab', 'cpm', 30, 12, 14, 16, 'different', '/min', '{:.1f}', { ability: 53 }),
      ],
    }],
  },
};

/** The result route's answer for a done analysis. */
const state = (result: unknown, extra: Partial<ImproveResultState> = {}): ImproveResultState =>
  ({ status: 'done', message: null, updated_at: '2026-12-22T19:05:00+00:00', new_pulls: 2, result: result as ImproveResult | null, ...extra });

/** An element's text, the page's whitespace taken out. */
const text = (node: Element | null): string => (node?.textContent ?? '').replace(/\s+/g, ' ').trim();

/** The tables inside `scope`, cell by cell. */
function cells(scope: ParentNode, selector: string, table = 0): string[][] {
  const element = scope.querySelectorAll(`${selector} table.rr-table`)[table];
  if (!element) {
    return [];
  }
  return [...element.querySelectorAll(':scope > tbody > tr')].map((tr) =>
    [...tr.querySelectorAll(':scope > td')].map((td) => text(td)),
  );
}

describe('ImproveTabComponent', () => {
  let fixture: ComponentFixture<ImproveTabComponent>;
  let root: HTMLElement;
  const build = (result: unknown, kills: number[] = [80, 90, 98], extra: Partial<ImproveResultState> = {}): void => {
    fixture = TestBed.createComponent(ImproveTabComponent);
    fixture.componentRef.setInput('state', state(structuredClone(result), extra));
    fixture.componentRef.setInput('kills', kills);
    fixture.detectChanges();
    root = fixture.nativeElement as HTMLElement;
  };

  beforeEach(async () => {
    await TestBed.configureTestingModule({ imports: [ImproveTabComponent] }).compileComponents();
  });

  it('says what it compared, from which pull, when, and how their parses read here', () => {
    build(RESULT);
    const scope = text(root.querySelector('[data-ui="improve-scope"]'));
    expect(scope).toContain('Compared with 10 top Assassination Rogue parses (DPS) on Ula\'tek — item level 332–334, last 14 days.');
    expect(scope).toContain('Their build: 2026-10-22 pull 3 (item level 333).');
    // A tank is ranked on DPS, and told why damage here isn't only their play.
    expect(scope).toContain('Tanks are ranked on DPS. Tank assignments (taunt swaps, who takes the adds) differ from raid to raid, so damage and boss share here are partly the raid\'s plan, not only your play.');
    expect(scope).toContain('Their parse here: 90 (median of 3 kills).');
    expect(scope).toContain('Analysed 22 Dec 2026, 20:05.');                    // stored 19:05 UTC: European time, 24-hour
    expect(scope).toContain('2 new pulls since.');
    // The median parse is the Parses tab's chip: Warcraft Logs' own colour band for 90 is purple.
    const chip = root.querySelector('[data-ui="improve-scope"] .rr-parse')!;
    expect(text(chip)).toBe('90');
    expect(chip.classList).toContain('rr-parse--purple');
  });

  it('leaves out the tank note and the pull count a result does not raise', () => {
    build({ ...RESULT, tank: false }, [99], { new_pulls: 0 });
    const scope = text(root.querySelector('[data-ui="improve-scope"]'));
    expect(scope).not.toContain('Tanks are ranked');
    expect(scope).toContain('Their parse here: 99 (median of 1 kill).');       // one kill: the pink band
    expect(root.querySelector('[data-ui="improve-scope"] .rr-parse')!.classList).toContain('rr-parse--pink');
    expect(scope).not.toContain('new pull');
  });

  it('rounds a tie as the Parses tab\'s Median does: away from zero, the old template\'s way', () => {
    // Two kills of parses 2 and 3: their median is 2.5. The Parses tab writes it 3 (formatParse), and the
    // server template's round filter did too. Python's own round, which the analysis's numbers follow, says 2.
    build(RESULT, [3, 2]);
    const scope = text(root.querySelector('[data-ui="improve-scope"]'));
    expect(scope).toContain('Their parse here: 3 (median of 2 kills).');
  });

  it('shows nothing of a parse when they have no kill on the boss', () => {
    build(RESULT, []);
    expect(text(root.querySelector('[data-ui="improve-scope"]'))).not.toContain('Their parse here');
    expect(root.querySelector('.rr-parse')).toBeFalsy();
  });

  it('lists the talents most top players take beside theirs, by tree, with the hero tree they share', () => {
    build(RESULT);
    const hero = text(root.querySelector('[data-ui="improve-hero"]'));
    expect(hero).toContain('Hero: Deathstalker — 3 of 10 top players');
    expect(root.querySelector('[data-ui="improve-hero"]')!.getAttribute('title')).toBe('Fatebound: 7 of 10; Deathstalker: 3 of 10');
    expect(text(root.querySelector('[data-ui="improve-talents-block"]'))).toContain('Fatebound: 7 of 10');
    expect(cells(root, '[data-ui="improve-talents"]')).toEqual([
      ['Class', 'Sprint — 9 of 10 top players', '—'],
      ['', 'Thistle Tea — 9 of 10 top players', 'Thistle Tea — 1 of 10 top players other side of this choice'],
      ['Spec', 'Lethal Dose — 10 of 10 top players at 2 points', 'Lethal Dose at 1 point'],
      ['Hero', 'Darkest Night — 10 of 10 top players at 2 points', 'Darkest Night at 1 point'],
    ]);
    // The talent names link to Wowhead when their spell is known.
    const links = [...root.querySelectorAll<HTMLAnchorElement>('[data-ui="improve-talents"] a')].map((a) => a.getAttribute('href'));
    expect(links).toEqual([`${WOWHEAD}101`, `${WOWHEAD}301`, `${WOWHEAD}302`, `${WOWHEAD}104`, `${WOWHEAD}120`]);
    expect(text(root.querySelector('[data-ui="improve-talents-block"]'))).toContain('7 other talents match most top players.');
    expect(text(root.querySelector('[data-ui="improve-talents-block"]'))).toContain("otherwise there's no 1:1 swap");
  });

  it('names a talent that has no spell, and says when most top players take what they take', () => {
    build({
      ...RESULT,
      build: { ...RESULT.build, swaps: [{ tree: 'class', rows: [{ common: talent('Unnamed', null, 9, 0, 1, 'missing'), yours: null, choice: false }], fewer: [] }] },
    });
    expect(cells(root, '[data-ui="improve-talents"]')).toEqual([['Class', 'Unnamed — 9 of 10 top players', '—']]);
    expect(root.querySelector('[data-ui="improve-talents"] a')).toBeFalsy();

    build({ ...RESULT, build: { ...RESULT.build, swaps: [] } });
    expect(text(root.querySelector('[data-ui="improve-talents-block"]'))).toContain('You take what most top players take.');
    expect(root.querySelector('[data-ui="improve-talents"]')).toBeFalsy();
  });

  it('shows the effects the top players wear with a bar and a tick for their own, and the stats outside the middle half', () => {
    build(RESULT);
    expect(cells(root, '[data-ui="improve-effects"]')).toEqual([
      ['Arcanoweave Lining', '7 of 10', '✓'],
      ['Blue embellishment', '3 of 10', '—'],
    ]);
    const bars = [...root.querySelectorAll<HTMLElement>('[data-ui="improve-effects"] .rr-bar > span')];
    expect(bars.map((bar) => bar.style.width)).toEqual(['70%', '30%']);
    expect(text(root.querySelector('[data-ui="improve-effects-block"]'))).not.toContain('No embellishments');
    expect(cells(root, '[data-ui="improve-stats"]')).toEqual([
      ['Crit', '27%', '25–28%'],
      ['Haste', '36%', '20–25%'],
    ]);
    // The top players' numbers, and only those, are muted.
    const cellsOf = root.querySelectorAll('[data-ui="improve-stats"] tbody td');
    expect(cellsOf[5].classList).toContain('rr-muted');
    expect(cellsOf[1].classList).not.toContain('rr-muted');
    // Outside the top players' middle half: a warning badge.
    const badges = root.querySelectorAll('[data-ui="improve-stats"] .rr-badge');
    expect(badges.length).toBe(1);
    expect(badges[0].classList).toContain('rr-badge--warning');
    expect(text(badges[0])).toBe('36%');
  });

  it('says so when an effect or a stat has nothing to show', () => {
    build({ ...RESULT, build: { ...RESULT.build, effects: [], stats: [] } });
    expect(text(root.querySelector('[data-ui="improve-effects-block"]'))).toContain('No embellishments or gear effects found.');
    expect(text(root.querySelector('[data-ui="improve-stats-block"]'))).toContain('Not enough stat data.');
  });

  it('shows the cooldowns over the whole pull with their length', () => {
    build(RESULT);
    expect(text(root.querySelector('[data-ui="improve-cooldowns"]'))).toContain('Cooldowns — over the whole pull');
    expect(text(root.querySelector('[data-ui="improve-cooldowns"]'))).toContain('Uses vs possible in your pulls (median of 3, each up to where it was lost) vs the top players over the first 120 s of their kills');
    const table = root.querySelector('[data-ui="improve-cooldowns"]')!;
    expect(cells(table, ':scope')[0]).toEqual(['Pillar of Frost every 90 s', '67%', '90–100%', 'worse']);
    expect(text(table.querySelector('.rr-badge'))).toBe('worse');
    expect(table.querySelector('.rr-badge')!.classList).toContain('rr-badge--danger');
    expect(table.querySelector<HTMLAnchorElement>('tbody a')!.getAttribute('href')).toBe(`${WOWHEAD}51271`);
    expect(text(table)).toContain('Cooldown length = the shortest gap between casts');
  });

  it('shows a tank\'s active mitigation while tanking, or why it is not judged', () => {
    build(RESULT);
    const card = root.querySelector('[data-ui="improve-mitigation"]')!;
    expect(text(card)).toContain('Your pulls (3 judged, each up to where it was lost; pulls with under 10 s of tanking left out) vs 9 top tanks over the first 120 s of their kills.');
    // The time tanking is context only: no verdict, though the rows are numbered.
    expect(cells(card, ':scope')).toEqual([
      ['Time tanking (share of the pull)', '80%', '50–70%', ''],
      ['Shield Block up while tanking', '70%', '85–95%', 'worse'],
    ]);
    expect(text(card)).toContain('Time tanking is context only');

    build({ ...RESULT, rotation: { ...RESULT.rotation!, am: { too_little: 4, of: 3 } } });
    expect(text(root.querySelector('[data-ui="improve-mitigation"]'))).toContain('Not judged: you tanked little here (median 4 s per pull over 3 pulls; fewer than 3 pulls with 10 s or more). Your co-tank likely holds this boss.');
    expect(root.querySelector('[data-ui="improve-mitigation"] table')).toBeFalsy();
  });

  it('shows when their DoTs drop on the boss against the top players', () => {
    build(RESULT);
    const card = root.querySelector('[data-ui="improve-dot-drops"]')!;
    expect(cells(card, ':scope')).toEqual([
      ['Rupture', "Ula'tek", '~45 s', '~52 s', '3/3', '1/10', 'at 40–44 s (median 42) in 9/10'],
      ['Rupture', "Ula'tek", '~100 s', '~110 s', '2/3', '2/10', '—'],
    ]);
    expect(card.querySelector<HTMLAnchorElement>('tbody a')!.getAttribute('href')).toBe(`${WOWHEAD}1943`);
    expect(text(card)).toContain('Times from the pull.');
  });

  it('shows the ramp before each big raid hit, for a healer', () => {
    build(RESULT);
    const card = root.querySelector('[data-ui="improve-ramp"]')!;
    expect(text(card)).toContain('Before Vile Ambush — 2 of your hits vs 8 top healers');
    expect(cells(card, ':scope')).toEqual([['Healing Wave', '4.0', '5.0–7.0', 'worse']]);
  });

  it('shows the cooldown windows: the time in them, the pooling, the stacking, and the casts inside and outside', () => {
    build(RESULT);
    const card = root.querySelector('[data-ui="improve-cd-windows"]')!;
    expect(cells(card, ':scope', 0)).toEqual([['Time inside a cooldown window', '30%', '25–32%', '']]);
    expect(cells(card, ':scope', 1)).toEqual([['Pillar of Frost', '40', '60–80', 'different']]);
    expect(cells(card, ':scope', 2)).toEqual([['Pillar of Frost pressed while Frostpillar is up', '50%', '60–80%', 'different']]);
    expect(text(card)).toContain('No right amount on its own');
    expect(text(card)).toContain('Only pairs most top players stack.');
    expect(cells(card, ':scope', 3).map((r) => r.slice(0, 5))).toEqual([['Howling Blast', '12.0', '15.0–20.0', '3.0', '4.0–6.0']]);
    // The verdict, and under it the side that is off.
    expect(text(card.querySelector('[data-ui="improve-cdw-casts"] tbody .rr-badge'))).toBe('different');
    expect(text(card.querySelector('[data-ui="improve-cdw-casts"] tbody .rr-small'))).toBe('inside');
    expect(card.querySelector<HTMLAnchorElement>('[data-ui="improve-cdw-casts"] a')!.getAttribute('href')).toBe(`${WOWHEAD}49184`);
    expect(text(card)).toContain('"different": your rate inside or outside the windows');
  });

  it('shows each phase: its findings, its tables, and its casts per minute with the rest behind a toggle', () => {
    build(RESULT);
    const card = root.querySelector('[data-ui="improve-rotation-1"]')!;
    expect(text(card.querySelector('.rr-improve-title'))).toBe('Stage One');
    expect(text(card)).toContain('Your median of 3 pulls that reached this phase (each up to where the pull was lost) vs 10 top players over the first 90 s of this phase in their kills');
    // A row's unit is written once, after its numbers; a DoT's or a buff's row says "uptime".
    const findings = [...card.querySelectorAll('.rr-improve-findings li')].map(text);
    expect(findings).toEqual([
      'worse Rupture: 85% uptime — top players 95–99%',
      'worse Slice and Dice: 90% uptime — top players 95–99%',
      'different Backstab: 30.0/min — top players 12.0–16.0/min',
    ]);
    // The rows are as the analysis sorted them: worse first.
    expect(cells(card, ':scope', 0)).toEqual([
      ['Active time', '80%', '85–95%', 'worse'],
      ['Damage per second, all targets', '1,234,567', '1,500,000–1,700,000', 'worse'],
    ]);
    expect(text(card.querySelectorAll('h5')[1])).toBe('Buffs — uptime');
    // Without rows there is no table and no title (as the server-rendered result left them out).
    expect(card.textContent).not.toContain('DoTs on the boss');
    const casts = card.querySelector('[data-ui="improve-casts"]')!;
    const shown = cells(casts, ':scope', 0);
    expect(shown).toHaveLength(12);
    expect(shown[0]).toEqual(['Ability 1', '10.0/min', '12.0–16.0/min', 'different']);
    expect(shown[11]).toEqual(['Ability 12', '21.0/min', '12.0–16.0/min', '']);
    expect(text(casts.querySelector('summary'))).toBe('All 14 abilities');
    expect(cells(casts, ':scope', 1).map((r) => r[0])).toEqual(['Ability 13', 'Ability 14']);
    expect(text(casts)).toContain('Casts per minute have no right direction on their own');
  });

  it('shows the clean-play check and the top players compared with, each with their log', () => {
    build(RESULT);
    expect(text(root.querySelector('[data-ui="improve-clean"]'))).toBe(
      '12 top parses were checked for signs of playing for the log — deaths, avoidable hits, damage off the boss, external buffs, their raid\'s deaths, interrupts/dispels — each against the other top players. 1 left out (clearly worse on 2 or more):',
    );
    const dropped = [...root.querySelectorAll('.rr-improve-dropped li')];
    expect(dropped.map(text)).toEqual(['Loggy (Kazzak) — died; avoidable hits ↗']);
    expect(dropped[0].querySelector('a')!.getAttribute('href')).toBe(`${WCL}${'T'.repeat(16)}#fight=3`);
    const refs = root.querySelector('[data-ui="improve-references"]')!;
    expect(text(refs.querySelector('summary'))).toBe('The 10 top players compared with');
    expect([...refs.querySelectorAll('thead th')].map(text)).toEqual(['Player', 'Server', 'Item level', 'DPS', 'One signal (kept)', 'Log']);
    expect(cells(refs, ':scope')).toEqual([
      ['Topa', 'Stormrage (EU)', '333', '1.2M', 'died', '↗'],
      ['Topb', '(US)', '334', '45K', '', '↗'],
    ]);
    expect(refs.querySelector<HTMLAnchorElement>('tbody a')!.getAttribute('href')).toBe(`${WCL}${'R'.repeat(16)}#fight=1`);
  });

  it('names healing, and says so when nobody was left out or the check never ran', () => {
    build({ ...RESULT, metric: 'hps', dropped: [] });
    expect(text(root.querySelector('[data-ui="improve-clean"]'))).toContain('None were clearly worse on 2 or more, so none were left out.');
    expect(root.querySelector('.rr-improve-dropped')).toBeFalsy();
    expect([...root.querySelectorAll('[data-ui="improve-references"] thead th')].map(text)[3]).toBe('HPS');

    const { pool, ...unchecked } = RESULT;
    build(unchecked);
    expect(text(root.querySelector('[data-ui="improve-clean"]'))).toBe('This reference group was built before the clean-play check: press Update.');
  });

  it('asks for an Update where a result saved before a comparison has nothing to show', () => {
    const { rotation, ...buildOnly } = RESULT;
    build(buildOnly);
    expect(text(root.querySelector('.rr-improve-far'))).toBe('Press Update to compare how they play (rotation, uptime, cooldowns, energy).');
    expect(root.querySelector('[data-ui="improve-cooldowns"]')).toBeFalsy();

    const { swaps, ...buildNoSwaps } = RESULT.build;
    build({ ...RESULT, build: buildNoSwaps });
    expect(text(root.querySelector('[data-ui="improve-talents-block"]'))).toContain('Press Update to see the talent comparison.');
  });

  it('shows nothing of what went on 2026-10-24: trinkets, a list of top findings, the raid-cost table', () => {
    build(RESULT);
    const shown = text(root).toLowerCase();
    expect(shown).not.toContain('trinket');
    expect(shown).not.toContain('top findings');
    expect(shown).not.toContain('cost');
    expect(root.querySelector('.rr-btn')).toBeFalsy();              // the tab's own Update button is the page's
  });

  it('says a result of an older version can\'t be shown, instead of breaking', () => {
    build({ boss: "Ula'tek", build: {}, rotation: { phases: [], cooldowns: { 'Pillar of Frost': 45 } } });
    expect(text(root.querySelector('.rr-empty'))).toBe("This result was saved by an older version of the analysis, and can't be shown. Press Update to analyse this boss again.");
    expect(root.querySelector('table')).toBeFalsy();
    // Before the hero trees and effects were compared, the build isn't one either.
    build({ ...RESULT, build: { n_refs: 10, hero: null } });
    expect(text(root.querySelector('.rr-empty'))).toContain('older version');
  });

  it('says a result that isn\'t JSON can\'t be shown', () => {
    build(null);
    expect(text(root.querySelector('.rr-empty'))).toBe("This result can't be shown. Press Update to analyse this boss again.");
    build(undefined);
    expect(text(root.querySelector('.rr-empty'))).toBe("This result can't be shown. Press Update to analyse this boss again.");
  });

  it('shows nothing before the analysis is done, or while its result is read', () => {
    build(RESULT, [90], { status: 'running' });
    expect(root.querySelector('.rr-empty')).toBeFalsy();
    expect(text(root)).toBe('');
    fixture.componentRef.setInput('state', null);
    fixture.detectChanges();
    expect(text(root)).toBe('');
  });

  it('rounds and groups as the analysis does in Python', () => {
    expect(fixed(96.5, '{:.0f}')).toBe('96');
    expect(fixed(97.5, '{:.0f}')).toBe('98');
    expect(fixed(35.6, '{:.0f}')).toBe('36');
    expect(fixed(12.34, '{:.1f}')).toBe('12.3');
    expect(fixed(1234567.4, '{:,.0f}')).toBe('1,234,567');
    expect(fixed(-1234567.5, '{:,.0f}')).toBe('-1,234,568');
    expect(fixed(null, '{:.0f}')).toBe('—');
    expect(fixed(12, 'nonsense')).toBe('12');
    expect([pythonRound(96.5), pythonRound(97.5), pythonRound(96.4), pythonRound(-0.5)]).toEqual([96, 98, 96, 0]);
  });
});
