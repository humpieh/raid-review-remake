import { DeferBlockState, TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { Router, provideRouter } from '@angular/router';
import { App } from './app';
import { routes } from './app.routes';
import { API_FETCH } from './core/api';
import { ShellComponent } from './shell/shell.component';
import { ImportQueueService } from './core/import-queue.service';

const CONTEXT = {
  guild: { id: 'skitsamma', label: 'Skitsamma' },
  guilds: [{ id: 'skitsamma', label: 'Skitsamma', server: 'Tarren Mill', region: 'EU', live: false, auto: false }],
  difficulty: {
    current: 5,
    name: 'Mythic',
    options: [
      { id: 4, name: 'Heroic', pulls: 2 },
      { id: 5, name: 'Mythic', pulls: 5 },
    ],
  },
  tiers: [{ id: 1, name: 'This Raid', wcl_zone_id: 53, is_current: true }],
  officer: { username: 'anna', is_admin: false },
};

const DASHBOARD = {
  tier: { id: 1, name: 'This Raid', wcl_zone_id: 53, is_current: true, start_date: null, end_date: null },
  all_tiers: [{ id: 1, name: 'This Raid', wcl_zone_id: 53, is_current: true, start_date: null, end_date: null }],
  selected_tier_id: 1,
  raiders: [
    { id: 1, name: 'Anna', role: 'tank', class_name: 'Warrior', spec_name: 'Protection', is_active: true },
    { id: 2, name: 'Bob', role: 'dps', class_name: 'Mage', spec_name: 'Fire', is_active: true },
  ],
  hidden_raiders: [],
  s: {
    pulls: { '1': 10, '2': 8 },
    wipe_pulls: { '1': 8, '2': 6 },
    deaths: { '1': 2, '2': 0 },
    death_rate: { '1': 0.25, '2': 0 },
    death_colors: { '1': 'bg-warning', '2': 'bg-success' },
    defs: { '1': 20, '2': 16 },
    def_rate: { '1': 2, '2': 2 },
    pots: { '1': 10, '2': 8 },
    pot_rate: { '1': 1, '2': 1 },
    avoidable: { '1': 1200, '2': 0 },
    avoidable_rate: { '1': 120, '2': 0 },
    wipes_caused: { '1': 1, '2': 0 },
    summary: { nights: 2, pulls: 18, killed: '3/9', raid_death_rate: '0.11' },
  },
  min_pulls: 10,
  raid_nights: ['2026-12-20', '2026-12-13'],
  selected_night: '',
  boss_names: ['Ula\'tek', 'Beledar'],
  selected_boss: '',
};

const BOSSES = {
  all_tiers: [{ id: 1, name: 'This Raid', is_current: true }],
  selected_tier_id: 1,
  raid_nights: ['2026-12-20'],
  selected_night: '',
  boss_names: ["Ula'tek"],
  selected_boss: '',
  sections: [
    {
      boss: "Ula'tek",
      pulls: 2,
      kills: 1,
      best: 0,
      furthest: 'P2',
      first_kill: '2026-12-20 (pull 2)',
      chart: {
        w: 900,
        h: 230,
        points: [
          { night: '2026-12-20', pull: 1, kill: false, pct: 45.2, phase: 'P1', end_phase: 1, duration: 120, lost: null, x: 100, y: 100 },
          { night: '2026-12-20', pull: 2, kill: true, pct: 0, phase: 'P2', end_phase: 2, duration: 180, lost: null, x: 200, y: 200 },
        ],
        best: '100,100 200,200',
        nights: [{ x: 100, label: '12-20' }],
        grid: [{ label: '100%', y: 18, line_y: 14, line: true }],
        bands: [{ label: 'P1', name: 'Stage One', cls: 1, y: 14, h: 100 }],
        by_phase: true,
        top: 14,
        left: 44,
        right: 888,
        bottom: 200,
      },
      nights: [{ night: '2026-12-20', pulls: 2, kills: 1, best: 0, avg: 22.6, furthest: 'P2' }],
      end_phase: [
        ['P1', 1],
        ['P2', 0],
      ],
      deaths_by_phase: [
        ['P1', 3],
        ['P2', 0],
      ],
      wipes: 1,
      first_deaths: [{ ability: 'Venom', ability_id: 123, count: 1, share: 1 }],
      first_dyers: [
        {
          raider: { id: 2, name: 'Bob', role: 'dps', class_name: 'Mage', spec_name: 'Fire', is_active: true },
          count: 1,
          wipe_pulls: 1,
          rate: 1,
        },
      ],
      lost_pulls: [],
      lost_triggers: [],
      lost_by: [],
      lost_no_player: [],
    },
  ],
};

const MECHANICS = {
  all_tiers: [{ id: 1, name: 'This Raid', is_current: true }],
  selected_tier_id: 1,
  raid_nights: ['2026-12-20'],
  selected_night: '',
  boss_names: ["Ula'tek"],
  selected_boss: '',
  sections: [
    {
      boss: "Ula'tek",
      mechanics: [{ key: 'venom', label: 'Venom', note: 'A tracked mechanic.' }],
      rows: [
        {
          raider: { id: 1, name: 'Anna', role: 'tank', class_name: 'Warrior', spec_name: 'Protection', is_active: true },
          pulls: 2,
          counts: { venom: 1 },
          total: 1,
          per_pull: 0.5,
          damage: 100,
          damage_by: { venom: 100 },
          damage_per_pull: 50,
        },
      ],
      totals: { venom: 1 },
    },
  ],
};

const TOOLS = {
  tier: { id: 1, name: 'This Raid', is_current: true },
  all_tiers: [{ id: 1, name: 'This Raid', is_current: true }],
  selected_tier_id: 1,
  filter: 'defensives',
  rows: [
    {
      raider: 'Anna',
      raider_id: 1,
      class_name: 'Warrior',
      role: 'tank',
      total: 5,
      top_abilities: ['Shield Wall ×3'],
      per_fight: '0.8',
    },
  ],
  boss_names: ["Ula'tek"],
  raid_nights: ['2026-12-20'],
  selected_night: '',
  selected_boss: '',
};

const RAIDER = {
  raider: { id: 1, name: 'Anna', role: 'tank', class_name: 'Warrior', spec_name: 'Protection', is_active: true },
  tier: { id: 1, name: 'This Raid', is_current: true },
  boss_summary: [
    {
      boss_name: "Ula'tek",
      pulls: 2,
      night_pulls: { '2026-12-20': 2 },
      wipes: 1,
      night_wipes: { '2026-12-20': 1 },
      raid_rate: 0.4,
      deaths: 1,
      night_deaths: { '2026-12-20': 1 },
      caused: 0,
      night_caused: {},
      nights: ['2026-12-20'],
    },
  ],
  parse_rows: [
    {
      boss_name: "Ula'tek",
      nights: ['2026-12-20'],
      kills: [
        {
          parse: 99,
          ilvl_parse: 90,
          amount: 12345,
          metric: 'dps',
          spec: 'Protection',
          night: '2026-12-20',
          link: 'https://www.warcraftlogs.com/reports/abc#fight=1',
        },
      ],
    },
  ],
  death_timeline: [
    {
      date: '2026-12-20',
      boss: "Ula'tek",
      pull: 1,
      is_kill: false,
      ability: 'Venom',
      ability_id: 123,
      last_hits: [{ id: 123, name: 'Venom' }],
      link: 'https://www.warcraftlogs.com/reports/abc#fight=1',
      survival_abilities: [['Shield Wall', 4.2]],
    },
  ],
  mechanic_groups: [
    {
      boss: "Ula'tek",
      key: 'venom',
      mechanic: 'Venom',
      note: 'A tracked mechanic.',
      ability_id: 123,
      hits: [
        {
          date: '2026-12-20',
          boss: "Ula'tek",
          pull: 1,
          key: 'venom',
          mechanic: 'Venom',
          note: 'A tracked mechanic.',
          ability_id: 123,
          at: '1:20',
          damage: 100,
          detail: null,
          link: 'https://www.warcraftlogs.com/reports/abc#fight=1',
        },
      ],
      damage: 100,
    },
  ],
  night_trend: [
    {
      night: '2026-12-20',
      pulls: 2,
      wipes: 1,
      deaths: 1,
      hits: 1,
      damage: 100,
      death_rate: 1,
      hit_rate: 0.5,
      damage_rate: 50,
      bar: 1,
    },
  ],
  header: { pulls: 2, death_rate: 0.5, raid_rate: 0.4, tone: 'warn', hits_per_pull: 0.5, defs_per_pull: 1 },
  cast_timeline: [
    {
      date: '2026-12-20',
      boss: "Ula'tek",
      pull: 1,
      type: 'defensive_cd',
      ability: 'Shield Wall',
      ability_id: 871,
      count: 1,
      link: 'https://www.warcraftlogs.com/reports/abc#fight=1',
      heal_amount: null,
      is_overheal: false,
      instances: [],
    },
  ],
  chart_labels: [],
  chart_data: [],
  raid_nights: ['2026-12-20'],
  boss_names: ["Ula'tek"],
  boss_nights: { "Ula'tek": ['2026-12-20'] },
  all_tiers: [{ id: 1, name: 'This Raid', is_current: true }],
  selected_tier_id: 1,
};

/** The Improve tab's state for a boss whose analysis is done: the server renders nothing, the document comes
 *  from IMPROVE_RESULT (the tab's own spec, improve-tab.spec.ts, has a full one). */
const IMPROVE = {
  status: 'done',
  message: null,
  updated_at: '2026-12-23T23:00:00+00:00',
  new_pulls: 0,
};
const IMPROVE_RESULT = {
  ...IMPROVE,
  result: {
    boss: "Ula'tek", class: 'Warrior', spec: 'Protection', metric: 'dps', tank: true, item_level: 333,
    bracket: [332, 334], ref_days: 14, refs_fetched: '2026-12-22T19:05',
    from_pull: { night: '2026-10-22', pull: 3 },
    references: [],
    build: { n_refs: 10, talents_same: 7, hero: { mine: 'Colossus', counts: [] }, talents: [], effects: [], stats: [] },
  },
};

const INGEST = {
  signed_in: true,
  user: 'humpieh',
  guild: 'Skitsamma',
  guild_missing: null,
  reports: [
    {
      code: 'abc',
      title: 'Raid - 2026-12-20',
      start_time: Date.UTC(2026, 11, 20, 18, 34),
      zone: 'The Venomous Abyss',
      owner: 'Jopsi',
      guild: 'Skitsamma',
      imported: true,
      job: null,
    },
  ],
  waiting_for_wcl: null,
};

/** Whether the Ingest tests find the officer signed out of Warcraft Logs (the sign-in card is shown then). */
let signedOut = false;
const SIGNED_OUT = { signed_in: false };

const GUILD_RENAMES = { renames: [] };

/** How many times a test's page has asked the API for the Dashboard's data. */
let dashboardLoads = 0;

/** A second guild, listed in the context only for the tests that switch guilds; its id on Warcraft Logs is known. */
const RIVAL = { id: 'rival', label: 'Rival', server: 'Kazzak', region: 'EU', wcl_id: 42, live: false, auto: false };

/** For the tests that pick a guild or a difficulty in the sidebar: the context then lists the rival too and shows
 * this guild and this difficulty (null: the plain context, one guild, Mythic). */
let shownGuild: string | null = null;
let shownDifficulty: number | null = null;

/** Logs on the import queue for the test that shows it in the sidebar (null: the queue is empty). */
let queuedLogs: { code: string; title: string; status: string }[] | null = null;

/** The signed-in officer the tests that need an admin get (null: the plain context's officer, not an admin). */
let shownOfficer: { username: string; is_admin: boolean } | null = null;

describe('App', () => {
  beforeEach(async () => {
    signedOut = false;
    dashboardLoads = 0;
    shownGuild = null;
    shownDifficulty = null;
    queuedLogs = null;
    shownOfficer = null;
    document.cookie = 'rr_deaths=; path=/; Max-Age=0';
    await TestBed.configureTestingModule({
      imports: [App],
      providers: [
        provideRouter(routes),
        {
          provide: API_FETCH,
          useValue: async (input: RequestInfo | URL) => {
            const url = String(input);
            if (url.includes('/api/dashboard')) dashboardLoads += 1;
            const context = shownGuild
              ? {
                  ...CONTEXT,
                  guild: { id: shownGuild, label: shownGuild === RIVAL.id ? RIVAL.label : CONTEXT.guild.label },
                  guilds: [...CONTEXT.guilds, RIVAL],
                  difficulty: {
                    ...CONTEXT.difficulty,
                    current: shownDifficulty ?? CONTEXT.difficulty.current,
                    name: shownDifficulty === 4 ? 'Heroic' : 'Mythic',
                  },
                }
              : CONTEXT;
            const shown = shownOfficer ? { ...context, officer: shownOfficer } : context;
            const body = url.includes('/guilds/select')
              ? { ok: true }
              : url.includes('/raiders/1/improve/result')
              ? IMPROVE_RESULT
              : url.includes('/raiders/1/improve')
              ? IMPROVE
              : url.includes('/wcl/import/status') || url.includes('/wcl/import/run')
                ? {
                    active: !!queuedLogs?.some((job) => job.status === 'queued' || job.status === 'running'),
                    jobs: queuedLogs ?? [],
                    waitingForWcl: null,
                  }
                : url.includes('/wcl/import/finish')
                  ? { done: 0, failed: 0, reload: false }
                  : url.includes('/guilds/renames')
                    ? GUILD_RENAMES
                : url.includes('/wcl/points')
                  ? { limit: 1000, spent: 78, resets_at: '2026-12-25T00:30:00Z' }
                : url.includes('/wcl/reports')
                  ? (signedOut ? SIGNED_OUT : INGEST)
                  : url.includes('/wcl/live') || url.includes('/wcl/auto-import')
                    ? { enabled: false }
                    : url.includes('/api/bosses')
                      ? BOSSES
                      : url.includes('/api/mechanics')
                        ? MECHANICS
                        : url.includes('/api/tools')
                          ? TOOLS
                          : url.includes('/api/raiders/')
                            ? RAIDER
                            : url.includes('/api/dashboard')
                              ? DASHBOARD
                              : shown;
            return new Response(JSON.stringify(body), {
              status: 200,
              headers: { 'Content-Type': 'application/json' },
            });
          },
        },
      ],
    }).compileComponents();
  });

  it('should create the app', () => {
    const fixture = TestBed.createComponent(App);
    expect(fixture.componentInstance).toBeTruthy();
  });

  it('renders the shell with the guild, difficulty switch and page links', async () => {
    await TestBed.inject(Router).navigateByUrl('/dashboard');
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.querySelector('.rr-brand-name')?.textContent).toContain('Raid Review');
    expect(compiled.querySelector('select')?.value).toBe('skitsamma');
    expect(compiled.textContent).toContain('Heroic');
    expect(compiled.textContent).toContain('Mythic');
    // Laid out like the upstream sidebar: headings, and an icon on every link.
    expect(compiled.querySelector('.rr-nav-label')?.textContent).toContain('Analyse');
    expect(compiled.querySelectorAll('nav .rr-nav-link svg').length).toBeGreaterThanOrEqual(4);
    expect(compiled.querySelector('a[href*="bosses"]')).toBeTruthy();
    expect(compiled.textContent).toContain('Dashboard');
    expect(compiled.textContent).toContain('Raid nights');
    expect(compiled.textContent).toContain('Anna');
    expect(compiled.querySelector('a[href*="watcher"]')).toBeFalsy(); // not an admin
    expect(compiled.querySelector('a[href*="rule-tester"]')).toBeFalsy(); // the rule tester is for admins too
  });

  it('sends a non-admin who opens the watcher address to the dashboard', async () => {
    const router = TestBed.inject(Router);
    await router.navigateByUrl('/watcher');
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    expect(router.url).toBe('/dashboard');
  });

  it('sends a non-admin who opens the rule tester address to the dashboard', async () => {
    const router = TestBed.inject(Router);
    await router.navigateByUrl('/rule-tester');
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    expect(router.url).toBe('/dashboard');
  });

  it('shows an admin the Watcher and the Rule tester links', async () => {
    shownOfficer = { username: 'anna', is_admin: true };
    await TestBed.inject(Router).navigateByUrl('/dashboard');
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.querySelector('a[href*="watcher"]')).toBeTruthy();
    expect(compiled.querySelector('a[href*="rule-tester"]')).toBeTruthy();
  });

  it('keeps the wipe limit picked in the filter bar in the cookie the server reads', async () => {
    await TestBed.inject(Router).navigateByUrl('/dashboard');
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    const page = () => fixture.nativeElement as HTMLElement;
    const pick = () => page().querySelector('.rr-filter-narrow select') as HTMLSelectElement;
    // Nothing picked: the agreed rule shows, and the label does not call attention to it.
    expect(pick().value).toBe('2');
    expect(page().querySelector('.rr-filter-narrow')?.classList).not.toContain('rr-filter-changed');
    const loadsBefore = dashboardLoads;
    pick().value = '3';
    pick().dispatchEvent(new Event('change'));
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    // The pick is kept where the server reads it on every request, and the page asks for its data again.
    expect(document.cookie).toContain('rr_deaths=3');
    expect(dashboardLoads).toBe(loadsBefore + 1);
    expect(pick().value).toBe('3');
    expect(page().querySelector('.rr-filter-narrow')?.classList).toContain('rr-filter-changed');
    document.cookie = 'rr_deaths=; path=/; Max-Age=0';
  });

  it('renders the Bosses page from its API answer', async () => {
    await TestBed.inject(Router).navigateByUrl('/bosses');
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.textContent).toContain("Ula'tek");
    expect(compiled.textContent).toContain('2 pulls');
  });

  it('renders the Mechanics and Defensives pages from their API answers', async () => {
    const router = TestBed.inject(Router);
    await router.navigateByUrl('/mechanics');
    let fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Venom');

    await router.navigateByUrl('/defensives');
    fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Shield Wall ×3');
  });

  it('renders the raider page with its header, tabs and overview', async () => {
    await TestBed.inject(Router).navigateByUrl('/raiders/1');
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.textContent).toContain('Anna');
    expect(compiled.textContent).toContain('Protection');
    expect(compiled.textContent).toContain('Death Timeline');
    expect(compiled.textContent).toContain("Ula'tek");
  });

  it('loads the Improve tab for the first boss and shows its result', async () => {
    await TestBed.inject(Router).navigateByUrl('/raiders/1?tab=improve');
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve, 20));
    fixture.detectChanges();
    for (const block of await fixture.getDeferBlocks()) {
      await block.render(DeferBlockState.Complete);
    }
    fixture.detectChanges();
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Compared with 10 top Protection Warrior parses');
  });

  it('renders the Ingest page with its reports and switches', async () => {
    await TestBed.inject(Router).navigateByUrl('/ingest');
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.textContent).toContain('Raid - 2026-12-20');
    expect(compiled.textContent).toContain('Live mode');
    expect(compiled.textContent).toContain('Auto-import new logs');
    // Warcraft Logs' count of the hour's points (owner, 2026-12-25), the time in Stockholm's clock.
    expect(compiled.textContent).toContain('Warcraft Logs points: 78 of 1,000 used this hour · resets 01:30');
  });

  it('says how signing in to Warcraft Logs went, and starts it from Ingest', async () => {
    signedOut = true;
    await TestBed.inject(Router).navigateByUrl('/ingest?wcl=failed');
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.textContent).toContain('Warcraft Logs sign-in failed');
    expect(TestBed.inject(Router).url).toBe('/ingest');     // said once: out of the address again
    const link = compiled.querySelector<HTMLAnchorElement>('a[href^="/auth/wcl/login"]');
    expect(link?.getAttribute('href')).toBe('/auth/wcl/login?next=%2Flive%2F%23%2Fingest');
  });

  it('renders the Guilds page with the tracked guild and rename form', async () => {
    await TestBed.inject(Router).navigateByUrl('/guilds');
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.textContent).toContain('Add a guild');
    expect(compiled.textContent).toContain('Skitsamma');
    expect(compiled.textContent).toContain('Character renames');
  });

  it('renders the Tiers page from the context', async () => {
    await TestBed.inject(Router).navigateByUrl('/tiers');
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.textContent).toContain('Tiers');
    expect(compiled.textContent).toContain('This Raid');
    expect(compiled.textContent).toContain('(zone 53)');
  });

  it('is dark by default, and the switch above the signed-in officer turns on light mode and remembers it', async () => {
    await TestBed.inject(Router).navigateByUrl('/dashboard');
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    const toggle = (fixture.nativeElement as HTMLElement).querySelector<HTMLButtonElement>('.rr-switch[role="switch"]');
    expect(toggle).toBeTruthy();
    expect(toggle!.textContent).toContain('Dark mode');
    expect(toggle!.getAttribute('aria-checked')).toBe('true');
    expect(document.documentElement.getAttribute('data-bs-theme')).toBe('dark');
    expect(toggle!.compareDocumentPosition(fixture.nativeElement.querySelector('.rr-officer')!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    toggle!.click();
    fixture.detectChanges();
    expect(toggle!.getAttribute('aria-checked')).toBe('false');
    expect(document.documentElement.getAttribute('data-bs-theme')).toBe('light');
    expect(localStorage.getItem('rr-theme-v2')).toBe('light');
    toggle!.click();
    fixture.detectChanges();
    expect(document.documentElement.getAttribute('data-bs-theme')).toBe('dark');
  });

  it('loads the page again after a guild or a difficulty is picked in the sidebar, so the page shows the new choice', async () => {
    shownGuild = 'skitsamma';
    await TestBed.inject(Router).navigateByUrl('/dashboard');
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    const element = fixture.nativeElement as HTMLElement;
    const shell = fixture.debugElement.query(By.directive(ShellComponent)).componentInstance as unknown as {
      reloadPage: () => void;
    };
    let reloads = 0;
    shell.reloadPage = () => {
      reloads += 1;
    };
    const select = element.querySelector<HTMLSelectElement>('select.rr-guild-toggle')!;
    expect([...select.options].map((option) => option.value)).toEqual(['skitsamma', 'rival']);
    shownGuild = 'rival';
    select.value = 'rival';
    select.dispatchEvent(new Event('change'));
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    expect(select.value).toBe('rival');
    expect(reloads).toBe(1);
    const heroic = [...element.querySelectorAll<HTMLButtonElement>('button')].find((button) =>
      button.textContent!.includes('Heroic'),
    )!;
    shownDifficulty = 4;
    heroic.click();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    expect(reloads).toBe(2);
  });

  it('links a tracked guild to its page on Warcraft Logs when its id there is known', async () => {
    shownGuild = 'skitsamma';
    await TestBed.inject(Router).navigateByUrl('/guilds');
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    const element = fixture.nativeElement as HTMLElement;
    const links = [...element.querySelectorAll<HTMLAnchorElement>('a.rr-guild-link')].map((link) => [
      link.textContent!.trim(),
      link.href,
      link.target,
    ]);
    expect(links).toEqual([['Rival', 'https://www.warcraftlogs.com/guild/id/42', '_blank']]);
    expect(element.textContent).toContain('Skitsamma');
  });

  it('shows the import queue live under the Ingest link, with the log of the moment', async () => {
    queuedLogs = [
      { code: 'a', title: 'Rival - Mythic - night 1', status: 'running' },
      { code: 'b', title: 'Rival - Mythic - night 2', status: 'queued' },
      { code: 'c', title: 'Rival - Heroic - night 3', status: 'queued' },
    ];
    await TestBed.inject(Router).navigateByUrl('/dashboard');
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    await TestBed.inject(ImportQueueService).check();
    fixture.detectChanges();
    const sidebar = (fixture.nativeElement as HTMLElement).querySelector('aside')!;
    expect(sidebar.querySelector('.rr-nav-count')?.textContent?.trim()).toBe('3');
    expect(sidebar.textContent).toContain('Importing 1 of 3');
    expect(sidebar.textContent).toContain('Rival - Mythic - night 1');
  });

  it('shows the guild the site shows in the dropdown, even when it is not the first one', async () => {
    shownGuild = 'rival';
    await TestBed.inject(Router).navigateByUrl('/dashboard');
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    const select = (fixture.nativeElement as HTMLElement).querySelector<HTMLSelectElement>('select.rr-guild-toggle')!;
    expect([...select.options].map((option) => option.value)).toEqual(['skitsamma', 'rival']);
    expect(select.value).toBe('rival');
  });
});
