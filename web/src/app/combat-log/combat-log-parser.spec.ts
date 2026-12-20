import { MYTHIC_RAID, parseEncounterEnd, raidDifficultyName } from './combat-log-parser';

// Real lines from a WoW combat log (combat log version 22).
describe('parseEncounterEnd', () => {
  it("reads a Mythic raid wipe the way WoW writes it", () => {
    const encounter = parseEncounterEnd('7/10/2026 21:04:36.2682  ENCOUNTER_END,3420,"Sszorak",16,20,0,42448');
    expect(encounter).toEqual({
      loggedAtMs: new Date(2026, 6, 10, 21, 4, 36, 268).getTime(),
      encounterId: 3420,
      name: 'Sszorak',
      difficulty: MYTHIC_RAID,
      groupSize: 20,
      kill: false,
      fightMs: 42448,
    });
  });

  it('reads a kill', () => {
    const encounter = parseEncounterEnd('10/26/2026 14:58:41.3671  ENCOUNTER_END,3101,"Kystia Manaheart",8,5,1,112820');
    expect(encounter?.kill).toBe(true);
    expect(encounter?.difficulty).toBe(8);
    expect(encounter?.fightMs).toBe(112820);
  });

  it('unescapes a quote inside the boss name', () => {
    const encounter = parseEncounterEnd('7/10/2026 21:04:36.2682  ENCOUNTER_END,3420,"The ""Boss""",16,20,0,1');
    expect(encounter?.name).toBe('The "Boss"');
  });

  it('ignores every other kind of combat-log line', () => {
    expect(parseEncounterEnd('7/10/2026 23:31:43.0702  ZONE_CHANGE,3004,"UNKNOWN AREA",16')).toBeNull();
    expect(parseEncounterEnd('7/10/2026 21:02:00.0000  ENCOUNTER_START,3420,"Sszorak",16,20,0')).toBeNull();
    expect(parseEncounterEnd('')).toBeNull();
  });

  it('needs the two spaces WoW puts between the time and the event', () => {
    expect(parseEncounterEnd('7/10/2026 21:04:36.2682 ENCOUNTER_END,3420,"Sszorak",16,20,0,42448')).toBeNull();
  });
});

describe('raidDifficultyName', () => {
  it('names the four raid difficulties', () => {
    expect(raidDifficultyName(17)).toBe('LFR');
    expect(raidDifficultyName(15)).toBe('Normal');
    expect(raidDifficultyName(14)).toBe('Heroic');
    expect(raidDifficultyName(16)).toBe('Mythic');
  });

  it('has no name for anything that is not a raid', () => {
    expect(raidDifficultyName(8)).toBeNull(); // a Mythic dungeon
    expect(raidDifficultyName(0)).toBeNull();
  });
});
