import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { API_FETCH } from '../core/api';
import type { GuildOption } from '../core/context';
import { ContextService } from '../core/context.service';
import { GuildsPage } from './guilds.page';

/** The Guilds page. Its Status column (owner, 2026-12-31): a red LIVE badge while live mode is on for a guild, a
 *  muted Auto badge while auto-import is on, both while both are, and a muted dash while neither is. */
describe('the Guilds page', () => {
  const guild = (overrides: Partial<GuildOption>): GuildOption =>
    ({ id: 'guild', label: 'Guild', server: 'Tarren Mill', region: 'EU', live: false, auto: false, ...overrides });
  const guilds = [
    guild({ id: 'quiet', label: 'Quiet' }),
    guild({ id: 'live', label: 'Live', live: true }),
    guild({ id: 'auto', label: 'Auto', auto: true }),
    guild({ id: 'both', label: 'Both', live: true, auto: true }),
  ];

  /** The page with these guilds in its context, its rows loaded: the Status cell of each, in order. */
  async function statusCells(): Promise<HTMLElement[]> {
    await TestBed.configureTestingModule({
      imports: [GuildsPage],
      providers: [
        provideRouter([{ path: 'guilds', component: GuildsPage }]),
        { provide: API_FETCH, useValue: async () => new Response(JSON.stringify({ renames: [] })) },
        { provide: ContextService, useValue: { context: signal({ guild: guilds[0], guilds }) } },
      ],
    }).compileComponents();
    const fixture = TestBed.createComponent(GuildsPage);
    await fixture.whenStable();
    fixture.detectChanges();
    return [...fixture.nativeElement.querySelectorAll('table tbody tr')].map(
      (row) => row.querySelectorAll('td')[2] as HTMLElement,
    );
  }

  it('shows a muted dash while neither live mode nor auto-import is on', async () => {
    const [quiet, live, auto, both] = await statusCells();
    expect(quiet.textContent?.trim()).toBe('—');
    const dash = quiet.querySelector('.rr-muted');
    expect(dash?.getAttribute('title')).toBe('Neither live mode nor auto-import is on');
    expect(quiet.querySelector('.rr-badge')).toBeNull();
    expect(live.textContent?.trim()).toBe('LIVE');
    expect(auto.textContent?.trim()).toBe('Auto');
    expect(both.textContent?.trim()).toBe('LIVEAuto');
  });

  it('uses the badges of the sidebar for the guilds that are on', async () => {
    const [, live, auto] = await statusCells();
    expect(live.querySelector('.rr-badge.rr-badge--danger')?.textContent?.trim()).toBe('LIVE');
    expect(auto.querySelector('.rr-badge.rr-badge--muted')?.textContent?.trim()).toBe('Auto');
  });
});
