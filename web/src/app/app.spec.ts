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

describe('App', () => {
  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [App],
      providers: [
        provideRouter(routes),
        {
          provide: API_FETCH,
          useValue: async () =>
            new Response(JSON.stringify(CONTEXT), { status: 200, headers: { 'Content-Type': 'application/json' } }),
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
    expect(compiled.querySelector('a[href*="watcher"]')).toBeFalsy(); // not an admin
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
