import {
  durationText, isActive, kindText, needsHeroicImport, needsMythicImport, pointsText, roughMinutes,
} from './ingest.model';
import type { LogKinds, WclReport } from './ingest.model';

function report(kinds: LogKinds | null, overrides: Partial<WclReport> = {}): WclReport {
  return {
    code: 'A'.repeat(16), title: 'Night', start_time: 0, zone: null, owner: null, guild: null,
    imported: false, job: null, kinds, ...overrides,
  };
}

describe('the Ingest page\'s two import buttons', () => {
  it('take the logs by what they hold, and a log with pulls of both kinds in both', () => {
    const mixed = report({ mythic: true, heroic: true, lower: false });
    const mythic = report({ mythic: true, heroic: false, lower: false });
    const heroic = report({ mythic: false, heroic: true, lower: false });
    const lower = report({ mythic: false, heroic: false, lower: true });
    expect(needsMythicImport(mixed) && needsHeroicImport(mixed)).toBe(true);
    expect([needsMythicImport(mythic), needsHeroicImport(mythic)]).toEqual([true, false]);
    expect([needsMythicImport(heroic), needsHeroicImport(heroic)]).toEqual([false, true]);
    expect([needsMythicImport(lower), needsHeroicImport(lower)]).toEqual([false, true]);   // below Heroic counts
  });

  it('leave out what is imported, on the queue, not read yet, or not shown by Warcraft Logs', () => {
    const kinds: LogKinds = { mythic: true, heroic: false, lower: false };
    const queued = { status: 'queued' } as never;
    expect(needsMythicImport(report(kinds, { imported: true }))).toBe(false);
    expect(needsMythicImport(report(kinds, { job: queued }))).toBe(false);
    expect(needsMythicImport(report(null))).toBe(false);
    expect(needsHeroicImport(report(null))).toBe(false);
    expect(needsMythicImport(report({ ...kinds, missing: true }))).toBe(false);
    expect(isActive(null)).toBe(false);
    expect(isActive({ status: 'running' } as never)).toBe(true);
  });

  it('say what a log holds', () => {
    expect(kindText({ mythic: true, heroic: true, lower: true })).toBe('Mythic, Heroic and lower pulls');
    expect(kindText({ mythic: true, heroic: true, lower: false })).toBe('Mythic and Heroic pulls');
    expect(kindText({ mythic: true, heroic: false, lower: false })).toBe('Mythic pulls');
    expect(kindText({ mythic: false, heroic: true, lower: false })).toBe('Heroic pulls');
    expect(kindText({ mythic: false, heroic: true, lower: true })).toBe('Heroic and lower pulls');
    expect(kindText({ mythic: false, heroic: false, lower: true })).toBe('Normal or Raid Finder pulls');
    expect(kindText({ mythic: false, heroic: false, lower: false })).toBe('no boss pulls');
    expect(kindText(null)).toBe('');
  });

  it('give a rough time: three minutes a log, and no faster than about 18 logs an hour', () => {
    expect(roughMinutes(5)).toBe(17);   // no faster than 18 logs an hour
    expect(roughMinutes(38)).toBe(127);
    expect(durationText(17)).toBe('17 minutes');
    expect(durationText(127)).toBe('2 hours 7 min');
    expect(durationText(1)).toBe('1 minute');
    expect(durationText(60)).toBe('1 hour');
  });

  it("say how many of the hour's Warcraft Logs points are used, and when they come back", () => {
    const clock = (iso: string): string => iso.slice(11, 16);
    expect(pointsText(null, clock)).toBe('');
    expect(pointsText({ limit: 1000, spent: 78, resets_at: '2026-12-25T00:30:00Z' }, clock))
      .toBe('Warcraft Logs points: 78 of 1,000 used this hour · resets 00:30');
    expect(pointsText({ limit: 1000, spent: 331.28, resets_at: '2026-12-25T00:30:00Z' }, clock))
      .toBe('Warcraft Logs points: 331 of 1,000 used this hour · resets 00:30');   // whole points: Warcraft Logs counts with decimals
    expect(pointsText({ limit: null, spent: null, resets_at: '2026-12-25T00:30:00Z' }, clock))
      .toBe('Warcraft Logs points: none left this hour · resets 00:30');
    expect(pointsText({ limit: null, spent: null, resets_at: null, error: 'Warcraft Logs did not answer.' }, clock))
      .toBe('Warcraft Logs points: not known right now (Warcraft Logs did not answer.)');
  });
});
