import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { API_FETCH } from '../core/api';
import { ToolsPage } from './tools.page';

const raider = (id: number, name: string) => ({ id, name, role: 'healer', class_name: 'Priest', spec_name: 'Holy', is_active: true });

const USAGE = {
  tier: { id: 1, name: 'This Raid', is_current: true },
  all_tiers: [{ id: 1, name: 'This Raid', is_current: true }],
  selected_tier_id: 1,
  filter: 'hp_pots',
  rows: [
    { raider: 'Anna', raider_id: 1, class_name: 'Warrior', role: 'tank', total: 5, top_abilities: [], per_fight: '0.8',
      total_heal: '1.2M', avg_heal: '240K' },
    { raider: 'Bob', raider_id: 2, class_name: 'Mage', role: 'dps', total: 12, top_abilities: [], per_fight: '1.4',
      total_heal: '340K', avg_heal: '28K' },
    { raider: 'Cara', raider_id: 3, class_name: 'Druid', role: 'healer', total: 9, top_abilities: [], per_fight: '2',
      total_heal: '900K', avg_heal: '100K' },
  ],
  boss_names: ["Ula'tek"],
  raid_nights: ['2026-12-20'],
  selected_night: '',
  selected_boss: '',
};

const UTILITY = {
  ...USAGE,
  filter: 'utility',
  rows: [
    { raider: raider(1, 'Anna'), pulls: 4, interrupts: 0, interrupts_pp: 0, dispels: 5, dispels_pp: 1.25, top_interrupts: [], top_dispels: [] },
    { raider: raider(2, 'Bob'), pulls: 4, interrupts: 7, interrupts_pp: 1.75, dispels: 0, dispels_pp: 0, top_interrupts: [], top_dispels: [] },
    { raider: raider(3, 'Cara'), pulls: 2, interrupts: 2, interrupts_pp: 1, dispels: 1, dispels_pp: 0.5, top_interrupts: [], top_dispels: [] },
  ],
};

let answer: object = USAGE;

function names(compiled: HTMLElement): string[] {
  return Array.from(compiled.querySelectorAll('tbody tr')).map((tr) => (tr.querySelector('td') as HTMLElement).textContent!.trim());
}

function header(compiled: HTMLElement, label: string): HTMLButtonElement {
  return Array.from(compiled.querySelectorAll<HTMLButtonElement>('thead button.rr-sort')).find((button) =>
    (button.textContent ?? '').trim().startsWith(label),
  )!;
}

describe('ToolsPage', () => {
  const setUp = async (url: string, data: object) => {
    answer = data;
    await TestBed.configureTestingModule({
      imports: [ToolsPage],
      providers: [
        provideRouter([{ path: 'defensives', component: ToolsPage }]),
        {
          provide: API_FETCH,
          useValue: async () =>
            new Response(JSON.stringify(answer), { status: 200, headers: { 'Content-Type': 'application/json' } }),
        },
      ],
    }).compileComponents();
    await TestBed.inject(Router).navigateByUrl(url);
    const fixture = TestBed.createComponent(ToolsPage);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    return fixture;
  };

  it('sorts the defensive-cooldown and HP-pot table by a header, sizes like "1.2M" by their size', async () => {
    const fixture = await setUp('/defensives?filter=hp_pots', USAGE);
    const compiled = fixture.nativeElement as HTMLElement;
    expect(names(compiled)).toEqual(['Anna', 'Bob', 'Cara']);

    header(compiled, 'Total Uses').click();
    fixture.detectChanges();
    expect(names(compiled)).toEqual(['Anna', 'Cara', 'Bob']);
    header(compiled, 'Total Uses').click();
    fixture.detectChanges();
    expect(names(compiled)).toEqual(['Bob', 'Cara', 'Anna']);

    header(compiled, 'Total Healed').click();
    fixture.detectChanges();
    expect(names(compiled)).toEqual(['Bob', 'Cara', 'Anna']);   // 340K, 900K, 1.2M
  });

  it('sorts the interrupts-and-dispels table by a header', async () => {
    const fixture = await setUp('/defensives?filter=utility', UTILITY);
    const compiled = fixture.nativeElement as HTMLElement;

    header(compiled, 'Interrupts').click();
    header(compiled, 'Interrupts').click();
    fixture.detectChanges();
    expect(names(compiled)).toEqual(['Bob', 'Cara', 'Anna']);   // 7, 2, 0
  });
});
