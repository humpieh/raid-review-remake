import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { ContextService } from '../core/context.service';
import { CopyPageComponent } from '../shell/copy-page.component';
import { aligned, collectPage, copyText, stockholmStamp, toDiscord, toMarkdown } from './copy-page';

const DASHBOARD = `
<section class="rr-dashboard">
  <header class="rr-page-header">
    <div><h1 class="rr-page-title">Dashboard</h1><p class="rr-page-subtitle">Deaths, defensives</p></div>
    <div class="rr-filters">
      <label class="rr-filter"><span class="rr-filter-label">Tier</span>
        <select class="rr-select"><option value="1" selected>This Raid ★</option></select></label>
      <label class="rr-filter"><span class="rr-filter-label">Raid night</span>
        <select class="rr-select"><option value="">All raid nights</option><option value="n1" selected>Sun 20 Dec 2026</option></select></label>
      <label class="rr-filter"><span class="rr-filter-label">Boss</span>
        <select class="rr-select"><option value="">All bosses</option></select></label>
      <label class="rr-filter"><span class="rr-filter-label">Wipe at</span>
        <select class="rr-select"><option value="2" selected>2 deaths</option></select></label>
    </div>
  </header>
  <div class="rr-stats">
    <div class="rr-stat"><div class="rr-stat-label">Pulls</div><div class="rr-stat-value">940</div></div>
    <div class="rr-stat rr-stat--bad"><div class="rr-stat-label">Deaths per pull</div><div class="rr-stat-value">0.07</div>
      <div class="rr-stat-sub">raid average, wipes only</div></div>
  </div>
  <div class="rr-table-wrap"><table class="rr-table">
    <thead><tr>
      <th><button type="button" class="rr-sort">Name <span>↑</span></button></th>
      <th class="text-center"><button type="button" class="rr-sort">Role <span>⇅</span></button></th>
      <th class="text-right">Def. CDs</th></tr></thead>
    <tbody>
      <tr><td><a class="cls-warrior">Anna</a></td>
        <td class="text-center"><span class="rr-role rr-role-tank" title="Tank"><svg viewBox="0 0 24 24"><path d="M1 1"></path></svg></span></td>
        <td class="text-right">2,935<span class="rr-sub">3.7 / pull</span></td></tr>
      <tr><td><a class="cls-mage">Bob</a></td>
        <td class="text-center"><span class="rr-role rr-role-dps" title="DPS"></span></td>
        <td class="text-right"><span class="rr-muted">—</span></td></tr>
    </tbody></table></div>
</section>`;

const BOSS_PAGE = `
<section class="rr-bosses">
  <h1 class="rr-page-title">Bosses</h1>
  <section class="rr-mech-boss"><button type="button" class="rr-mech-head"><h2>Ula'tek</h2></button>
    <div class="rr-mech-body"><div class="rr-grid">
      <div class="rr-block"><h3 class="rr-subtitle">Per raid night</h3>
        <div class="rr-table-wrap"><table class="rr-table">
          <thead><tr><th>Night</th><th class="text-center">Pulls</th></tr></thead>
          <tbody><tr><td>Sun 20 Dec</td><td class="text-center">12</td></tr></tbody></table></div>
      </div>
      <div class="rr-block"><h3 class="rr-subtitle">Phases</h3>
        <div class="rr-table-wrap"><table class="rr-table">
          <thead><tr><th>Phase</th></tr></thead>
          <tbody><tr><td>P1</td></tr></tbody></table></div>
      </div>
    </div></div></div>
  </section>
</section>`;

const CONTEXT = { guild: 'Skitsamma', difficulty: 'Mythic', when: '25 Dec 2026, 00:45' };

function pageOf(html: string) {
  const root = document.createElement('div');
  root.className = 'rr-content';
  root.innerHTML = html;
  return collectPage(root);
}

describe('copy page', () => {
  it('reads the page as it stands: title, figures, the filter bar, and the table cell by cell', () => {
    const page = pageOf(DASHBOARD);
    expect(page.title).toBe('Dashboard');
    expect(page.stats).toEqual(['Pulls: 940', 'Deaths per pull: 0.07 — raid average, wipes only']);
    expect(page.filters).toEqual(['Tier: This Raid', 'Raid night: Sun 20 Dec 2026', 'Boss: All bosses', 'Wipe at: 2 deaths']);
    expect(page.tables).toHaveLength(1);
    expect(page.tables[0].heading).toBe('');
    expect(page.tables[0].columns).toEqual(['Name', 'Role', 'Def. CDs']);
    expect(page.tables[0].aligns).toEqual(['left', 'center', 'right']);
    expect(page.tables[0].rows).toEqual([
      ['Anna', 'Tank', '2,935 · 3.7 / pull'],
      ['Bob', 'DPS', '—'],
    ]);
  });

  it('names each table by the card it is in and the block it is in, and by nothing beside it', () => {
    expect(pageOf(BOSS_PAGE).tables.map((table) => table.heading)).toEqual(["Ula'tek — Per raid night", "Ula'tek — Phases"]);
  });

  it('gives text for a channel: a heading line, the filters, then every table in a code block', () => {
    const text = toDiscord(pageOf(DASHBOARD), CONTEXT);
    const lines = text.split('\n');
    expect(lines[0]).toBe('Raid Review · Skitsamma · Mythic · Dashboard');
    expect(lines[1]).toBe('Tier: This Raid · Raid night: Sun 20 Dec 2026 · Boss: All bosses · Wipe at: 2 deaths · 25 Dec 2026, 00:45');
    expect(lines[2]).toBe('Pulls: 940 · Deaths per pull: 0.07 — raid average, wipes only');
    expect(lines.slice(3)).toEqual([
      '',
      '```',
      'Name  Role' + ' '.repeat(12) + 'Def. CDs',
      '-'.repeat(30),
      'Anna  Tank  2,935 · 3.7 / pull',
      'Bob   DPS' + ' '.repeat(20) + '—',
      '```',
    ]);
  });

  it('gives Markdown with the columns aligned as the page has them', () => {
    const text = toMarkdown(pageOf(DASHBOARD), CONTEXT);
    expect(text).toContain('# Raid Review · Skitsamma · Mythic · Dashboard');
    expect(text).toContain('_Tier: This Raid · Raid night: Sun 20 Dec 2026 · Boss: All bosses · Wipe at: 2 deaths · 25 Dec 2026, 00:45_');
    expect(text).toContain('| Name | Role | Def. CDs |');
    expect(text).toContain('| --- | :---: | ---: |');
    expect(text).toContain('| Anna | Tank | 2,935 · 3.7 / pull |');
    expect(toMarkdown(pageOf(BOSS_PAGE), CONTEXT)).toContain("## Ula'tek — Per raid night");
  });

  it('spreads a table evenly and lets a pipe in a cell pass through Markdown', () => {
    // Column "B" is as wide as its widest cell ("12"), so its one-letter header sits one space in.
    expect(aligned({ heading: '', columns: ['A', 'B'], aligns: ['left', 'right'], rows: [['x', '12']] })).toBe(
      ['A   B', '-----', 'x  12'].join('\n'),
    );
    expect(toMarkdown(pageOf('<table class="rr-table"><thead><tr><th>A|B</th></tr></thead><tbody><tr><td></td></tr></tbody></table>'), CONTEXT))
      .toContain('| A\\|B |');
  });

  it('states the time the European way, in Stockholm', () => {
    expect(stockholmStamp(new Date('2026-12-24T23:45:00Z'))).toBe('25 Dec 2026, 00:45');
    expect(stockholmStamp(new Date('2026-07-01T10:05:00Z'))).toBe('01 Jul 2026, 12:05');
  });

  describe('the buttons', () => {
    let copied: string[];
    let clipboard: unknown;

    beforeEach(async () => {
      copied = [];
      clipboard = Object.getOwnPropertyDescriptor(navigator, 'clipboard');
      Object.defineProperty(navigator, 'clipboard', {
        configurable: true,
        value: { writeText: async (text: string) => { copied.push(text); } },
      });
      await TestBed.configureTestingModule({
        imports: [CopyPageComponent],
        providers: [
          {
            provide: ContextService,
            useValue: {
              context: signal({ guild: { id: 'g', label: 'Skitsamma' }, difficulty: { current: 5, name: 'Mythic', options: [] } }),
            },
          },
        ],
      }).compileComponents();
    });

    afterEach(() => {
      if (clipboard) {
        Object.defineProperty(navigator, 'clipboard', clipboard);
      }
    });

    const button = (compiled: HTMLElement, label: string): HTMLButtonElement =>
      Array.from(compiled.querySelectorAll('button')).find((element) => (element.textContent ?? '').includes(label))!;

    it('copy what the page shows, for Discord and as Markdown, and say what was copied', async () => {
      document.body.innerHTML = `<div class="rr-content">${DASHBOARD}</div>`;
      const fixture = TestBed.createComponent(CopyPageComponent);
      fixture.detectChanges();
      const compiled = fixture.nativeElement as HTMLElement;

      button(compiled, 'Copy page').click();
      await new Promise((resolve) => setTimeout(resolve));
      fixture.detectChanges();
      expect(copied).toHaveLength(1);
      expect(copied[0]).toContain('Raid Review · Skitsamma · Mythic · Dashboard');
      expect(copied[0]).toContain('```');
      expect(compiled.querySelector('.rr-copypage-status')!.textContent).toMatch(/^Copied for Discord: 1 table, [\d,]+ characters\.$/);

      button(compiled, 'Markdown').click();
      await new Promise((resolve) => setTimeout(resolve));
      fixture.detectChanges();
      expect(copied).toHaveLength(2);
      expect(copied[1].startsWith('# Raid Review')).toBe(true);
      expect(compiled.querySelector('.rr-copypage-status')!.textContent).toMatch(/^Copied as Markdown: 1 table/);
    });

    it('says so when the page has nothing to copy', async () => {
      document.body.innerHTML = '<div class="rr-content"><h1 class="rr-page-title">Guilds</h1></div>';
      const fixture = TestBed.createComponent(CopyPageComponent);
      fixture.detectChanges();
      const compiled = fixture.nativeElement as HTMLElement;
      button(compiled, 'Copy page').click();
      await new Promise((resolve) => setTimeout(resolve));
      fixture.detectChanges();
      expect(copied).toHaveLength(0);
      expect(compiled.querySelector('.rr-copypage-status')!.textContent).toBe('Nothing to copy on this page.');
    });

    it('says when a copy for Discord runs past what Discord takes in one message', async () => {
      const rows = `<tr><td>Raider</td><td>${'x'.repeat(60)}</td></tr>`.repeat(40);
      document.body.innerHTML =
        `<div class="rr-content"><h1 class="rr-page-title">Mechanics</h1>`
        + `<table class="rr-table"><thead><tr><th>Name</th><th>Hits</th></tr></thead><tbody>${rows}</tbody></table></div>`;
      const fixture = TestBed.createComponent(CopyPageComponent);
      fixture.detectChanges();
      const compiled = fixture.nativeElement as HTMLElement;
      button(compiled, 'Copy page').click();
      await new Promise((resolve) => setTimeout(resolve));
      fixture.detectChanges();
      expect(copied[0].length).toBeGreaterThan(2000);
      expect(compiled.querySelector('.rr-copypage-status')!.textContent).toMatch(
        /^Copied for Discord: 1 table, [\d,]+ characters, more than Discord takes in one message \(2,000\)\.$/,
      );
    });

    it('falls back to the older way of copying when the clipboard is refused', async () => {
      Object.defineProperty(navigator, 'clipboard', { configurable: true, value: undefined });
      const calls: string[] = [];
      document.execCommand = (command: string) => { calls.push(command); return true; };
      await copyText('a table', document);
      expect(calls).toEqual(['copy']);
    });
  });
});
