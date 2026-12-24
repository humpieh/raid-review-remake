import { TestBed } from '@angular/core/testing';
import { API_FETCH } from '../core/api';
import { OfficersPage } from './officers.page';

const ANSWER = {
  me: { id: 1, username: 'anna' },
  officers: [
    {
      id: 1,
      username: 'anna',
      is_admin: true,
      disabled: false,
      must_change_password: false,
      sessions: 1,
      signed_in_at: '2026-12-23T18:00:00+00:00',
      created_at: '2026-12-01T18:00:00+00:00',
    },
  ],
};

describe('OfficersPage', () => {
  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [OfficersPage],
      providers: [
        {
          provide: API_FETCH,
          useValue: async () =>
            new Response(JSON.stringify(ANSWER), { status: 200, headers: { 'Content-Type': 'application/json' } }),
        },
      ],
    }).compileComponents();
  });

  it('lists the officers and their actions', async () => {
    const fixture = TestBed.createComponent(OfficersPage);
    fixture.detectChanges();
    await new Promise((resolve) => setTimeout(resolve));
    fixture.detectChanges();
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.textContent).toContain('anna');
    expect(compiled.textContent).toContain('New temporary password');
    expect(compiled.textContent).toContain('Remove admin');
  });
});
