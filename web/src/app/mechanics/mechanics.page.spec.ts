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

/** What the "Hits / pull" column says for each row of the first boss card, with its tooltip. */
function rates(compiled: HTMLElement, card = 0): string[] {
  return Array.from(compiled.querySelectorAll('tbody')[card].querySelectorAll('tr')).map((tr) => {
    const cell = tr.cells[tr.cells.length - 2];
    return (cell.textContent ?? '').trim() + (cell.querySelector('[title]') ? ` (${cell.querySelector('[title]')!.getAttribute('title')})` : '');
  });
}

/** What the "Avoidable damage" column says for each row: the total, and per pull unless it is left blank. */
function damageCells(compiled: HTMLElement): string[] {
  return Array.from(compiled.querySelectorAll('tbody')[0].querySelectorAll('tr')).map((tr) => (tr.cells[tr.cells.length - 1].textContent ?? '').replace(/\s+/g, ' ').trim());
}

describe('MechanicsPage and the minimum of pulls', () => {
  const setUp = async (url: string) => {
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
    await TestBed.inject(Router).navigateByUrl(url);
    const fixture = TestBed.createComponent(MechanicsPage);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    const compiled = fixture.nativeElement as HTMLElement;
    for (const head of compiled.querySelectorAll<HTMLButtonElement>('.rr-mech-head')) {
      head.click();
    }
    fixture.detectChanges();
    return fixture;
  };

  it('leaves hits per pull blank under 10 pulls (the Dashboard\'s number), with the raw hits kept', async () => {
    const fixture = await setUp('/mechanics');
    const compiled = fixture.nativeElement as HTMLElement;
    const field = compiled.querySelector<HTMLInputElement>('.rr-filter-minpulls input')!;
    expect(field.value).toBe('10');
    expect(rates(compiled)).toEqual([   // Anna 4, Belle 2, Cindy 3 pulls: all under 10
      '— (Too few pulls to judge: under 10 pulls on this boss)',
      '— (Too few pulls to judge: under 10 pulls on this boss)',
      '— (Too few pulls to judge: under 10 pulls on this boss)',
    ]);
    expect(Array.from(compiled.querySelectorAll('tbody')[0].querySelectorAll('tr')).map((tr) => (tr.cells[2].textContent ?? '').trim()))
      .toEqual(['0', '3', '1']);   // the raw hits stay
    expect(damageCells(compiled)).toEqual(['—', '900', '45K']);   // and so does the damage, without its per pull
  });

  it('takes any number: with 2, nobody is under it', async () => {
    const fixture = await setUp('/mechanics?min_pulls=2');
    const compiled = fixture.nativeElement as HTMLElement;
    expect(rates(compiled)).toEqual(['0.75', '2.50', '0.67']);   // 3 hits in 4 pulls, 5 in 2, 2 in 3
    expect(damageCells(compiled)).toEqual(['—', '900 · 450/pull', '45K · 15K/pull']);
  });

  it('takes any number: with 4, the two raiders under it are blank', async () => {
    const fixture = await setUp('/mechanics?min_pulls=4');
    const compiled = fixture.nativeElement as HTMLElement;
    expect(rates(compiled)).toEqual(['0.75', '— (Too few pulls to judge: under 4 pulls on this boss)', '— (Too few pulls to judge: under 4 pulls on this boss)']);
    expect(damageCells(compiled)).toEqual(['—', '900', '45K']);
  });

  it('shows the rate for everyone with 0', async () => {
    const fixture = await setUp('/mechanics?min_pulls=0');
    const compiled = fixture.nativeElement as HTMLElement;
    expect(rates(compiled)).toEqual(['0.75', '2.50', '0.67']);
    expect(damageCells(compiled)).toEqual(['—', '900 · 450/pull', '45K · 15K/pull']);
  });

  it('follows a number typed in the field without asking the site for the list again', async () => {
    let asked = 0;
    await TestBed.configureTestingModule({
      imports: [MechanicsPage],
      providers: [
        provideRouter([{ path: 'mechanics', component: MechanicsPage }]),
        {
          provide: API_FETCH,
          useValue: async () => {
            asked += 1;
            return new Response(JSON.stringify(ANSWER), { status: 200, headers: { 'Content-Type': 'application/json' } });
          },
        },
      ],
    }).compileComponents();
    const router = TestBed.inject(Router);
    await router.navigateByUrl('/mechanics?min_pulls=2');
    const fixture = TestBed.createComponent(MechanicsPage);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    const compiled = fixture.nativeElement as HTMLElement;
    compiled.querySelector<HTMLButtonElement>('.rr-mech-head')!.click();
    fixture.detectChanges();
    const before = asked;
    expect(rates(compiled)).toEqual(['0.75', '2.50', '0.67']);

    const field = compiled.querySelector<HTMLInputElement>('.rr-filter-minpulls input')!;
    field.value = '3';
    field.dispatchEvent(new Event('change', { bubbles: true }));
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    expect(router.url).toBe('/mechanics?min_pulls=3');
    expect(rates(compiled)).toEqual(['0.75', '— (Too few pulls to judge: under 3 pulls on this boss)', '0.67']);
    expect(compiled.querySelector<HTMLInputElement>('.rr-filter-minpulls input')!.value).toBe('3');
    expect(asked).toBe(before);   // the rows were on screen: only the blanking changed

    field.value = '10';
    field.dispatchEvent(new Event('change', { bubbles: true }));
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    expect(router.url).toBe('/mechanics');   // the usual number leaves the address
  });
});
