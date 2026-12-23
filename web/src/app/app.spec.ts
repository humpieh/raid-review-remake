import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { App } from './app';
import { routes } from './app.routes';
import { API_FETCH } from './core/api';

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
  tiers: [{ id: 1, name: 'This Raid', is_current: true }],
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

describe('App', () => {
  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [App],
      providers: [
        provideRouter(routes),
        {
          provide: API_FETCH,
          useValue: async (input: RequestInfo | URL) =>
            new Response(
              JSON.stringify(String(input).includes('/api/dashboard') ? DASHBOARD : CONTEXT),
              { status: 200, headers: { 'Content-Type': 'application/json' } },
            ),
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
    expect(compiled.querySelector('h1')?.textContent).toContain('Raid Review');
    expect(compiled.querySelector('select')?.value).toBe('skitsamma');
    expect(compiled.textContent).toContain('Heroic');
    expect(compiled.textContent).toContain('Mythic');
    expect(compiled.querySelector('a[href*="bosses"]')).toBeTruthy();
    expect(compiled.textContent).toContain('Dashboard');
    expect(compiled.textContent).toContain('Raid nights');
    expect(compiled.textContent).toContain('Anna');
    expect(compiled.querySelector('a[href*="watcher"]')).toBeFalsy(); // not an admin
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

  it('toggles dark mode from the sidebar and remembers it', async () => {
    await TestBed.inject(Router).navigateByUrl('/dashboard');
    const fixture = TestBed.createComponent(App);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    const toggle = (fixture.nativeElement as HTMLElement).querySelector<HTMLButtonElement>('.rr-theme-toggle');
    expect(toggle).toBeTruthy();
    const before = document.documentElement.getAttribute('data-bs-theme');
    toggle!.click();
    fixture.detectChanges();
    const after = document.documentElement.getAttribute('data-bs-theme');
    expect(after).not.toBe(before);
    expect(localStorage.getItem('rr-theme')).toBe(after);
  });
});
