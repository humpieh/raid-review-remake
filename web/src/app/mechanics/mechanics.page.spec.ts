import { TestBed } from '@angular/core/testing';
import { Router, provideRouter } from '@angular/router';
import { API_FETCH } from '../core/api';
import { MechanicsPage } from './mechanics.page';

const raider = (id: number, name: string) => ({ id, name, role: 'dps', class_name: 'Mage', spec_name: 'Fire', is_active: true });
const row = (id: number, name: string, pulls: number, counts: Record<string, number | null>, damage: number) => {
  const total = Object.values(counts).reduce<number>((sum, value) => sum + (value ?? 0), 0);
  return {
    raider: raider(id, name),
    pulls,
    counts,
    total,
    per_pull: total / pulls,
    damage,
    damage_by: {},
    damage_per_pull: damage / pulls,
  };
};

const ANSWER = {
  all_tiers: [{ id: 1, name: 'This Raid', is_current: true }],
  selected_tier_id: 1,
  raid_nights: ['2026-12-20'],
  selected_night: '',
  boss_names: ['Ula\'tek', 'Other Boss'],
  selected_boss: '',
  sections: [
    {
      boss: 'Ula\'tek',
      mechanics: [
        { key: 'venom', label: 'Venom', note: 'A tracked mechanic.' },
        { key: 'orbs', label: 'Orbs', note: 'Another one.' },
      ],
      rows: [row(1, 'Anna', 4, { venom: 0, orbs: 3 }, 0), row(2, 'Belle', 2, { venom: 3, orbs: 2 }, 900), row(3, 'Cindy', 3, { venom: 1, orbs: 1 }, 45_000)],
      totals: { venom: 4, orbs: 6 },
    },
    {
      boss: 'Other Boss',
      mechanics: [{ key: 'fire', label: 'Fire', note: 'It burns.' }],
      rows: [row(4, 'Dave', 9, { fire: 4 }, 10), row(5, 'Erin', 1, { fire: 7 }, 20)],
      totals: { fire: 11 },
    },
  ],
};

/** The first cell of each row of the n-th boss card's table. */
function names(compiled: HTMLElement, card = 0): string[] {
  const table = compiled.querySelectorAll('tbody')[card];
  return Array.from(table.querySelectorAll('tr')).map((tr) => (tr.querySelector('td') as HTMLElement).textContent!.trim());
}

function header(compiled: HTMLElement, card: number, label: string): HTMLButtonElement {
  const buttons = Array.from(compiled.querySelectorAll('thead')[card].querySelectorAll<HTMLButtonElement>('button.rr-sort'));
  return buttons.find((button) => (button.textContent ?? '').trim().startsWith(label))!;
}

describe('MechanicsPage', () => {
  let fixture: ReturnType<typeof TestBed.createComponent<MechanicsPage>>;
  let compiled: HTMLElement;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [MechanicsPage],
      providers: [
        provideRouter([{ path: 'mechanics', component: MechanicsPage }]),
        {
          provide: API_FETCH,
          useValue: async () =>
            new Response(JSON.stringify(ANSWER), { status: 200, headers: { 'Content-Type': 'application/json' } }),
        },
      ],
    }).compileComponents();
    await TestBed.inject(Router).navigateByUrl('/mechanics');
    fixture = TestBed.createComponent(MechanicsPage);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    compiled = fixture.nativeElement as HTMLElement;
    for (const head of compiled.querySelectorAll<HTMLButtonElement>('.rr-mech-head')) {
      head.click();   // open every boss card
    }
    fixture.detectChanges();
  });

  it('lists a boss card\'s rows as they came until a header is clicked', () => {
    expect(names(compiled)).toEqual(['Anna', 'Belle', 'Cindy']);
    expect(names(compiled, 1)).toEqual(['Dave', 'Erin']);
  });

  it('sorts by the header clicked: least first, and most first when it is clicked again', () => {
    header(compiled, 0, 'Venom').click();
    fixture.detectChanges();
    expect(names(compiled)).toEqual(['Anna', 'Cindy', 'Belle']);
    header(compiled, 0, 'Venom').click();
    fixture.detectChanges();
    expect(names(compiled)).toEqual(['Belle', 'Cindy', 'Anna']);
  });

  it('sorts by the fixed columns too, with what is not counted as the least', () => {
    header(compiled, 0, 'Avoidable damage').click();
    fixture.detectChanges();
    expect(names(compiled)).toEqual(['Anna', 'Belle', 'Cindy']);
    header(compiled, 0, 'Orbs').click();
    fixture.detectChanges();
    expect(names(compiled)).toEqual(['Cindy', 'Belle', 'Anna']);   // 1, 2, 3 ascending
  });

  it('sorts each boss card on its own', () => {
    header(compiled, 1, 'Fire').click();
    header(compiled, 1, 'Fire').click();
    fixture.detectChanges();
    expect(names(compiled, 1)).toEqual(['Erin', 'Dave']);
    expect(names(compiled)).toEqual(['Anna', 'Belle', 'Cindy']);
  });

  it('sorts by the mechanic chip picked when no header was clicked, and by the header once one was', async () => {
    const chip = Array.from(compiled.querySelectorAll<HTMLButtonElement>('.rr-mech-chip')).find((button) =>
      (button.textContent ?? '').includes('Orbs'),
    )!;
    chip.click();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    expect(names(compiled)).toEqual(['Anna', 'Belle', 'Cindy']);   // most Orbs hits first: 3, 2, 1
    header(compiled, 0, 'Orbs').click();
    fixture.detectChanges();
    expect(names(compiled)).toEqual(['Cindy', 'Belle', 'Anna']);   // the header's order: least first
  });
});
