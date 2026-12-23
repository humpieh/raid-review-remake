/**
 * WoW's combat log, for live mode: a pull ending (ENCOUNTER_END) is the moment to look for it on Warcraft Logs.
 * The same rule as the Python app's app/services/combat_log.py, so the hosted site behaves like the desktop app.
 */

/** Difficulty id of a Mythic raid (WoW's own value). */
export const MYTHIC_RAID = 16;

/** The raid difficulties Raid Review imports pulls of, Heroic and Mythic (the Python app's
 * app/difficulty.py): the watcher reports the end of those pulls and of no others. */
export const TRACKED_RAID_DIFFICULTIES: readonly number[] = [14, 16];

/** Raid difficulties, by the id WoW writes after the boss name. Shown by name only, never as a number. */
export const RAID_DIFFICULTY_NAMES: Readonly<Record<number, string>> = {
  14: 'Heroic',
  15: 'Normal',
  16: 'Mythic',
  17: 'LFR',
};

/** The name of a raid difficulty, or null for anything else (a dungeon, the world). */
export function raidDifficultyName(difficulty: number): string | null {
  return RAID_DIFFICULTY_NAMES[difficulty] ?? null;
}

export interface EncounterEnd {
  /** When WoW wrote the line, in ms since the epoch on the logging PC's clock. */
  loggedAtMs: number;
  encounterId: number;
  name: string;
  difficulty: number;
  groupSize: number;
  kill: boolean;
  fightMs: number;
}

// 7/10/2026 21:04:36.2682  ENCOUNTER_END,3420,"Sszorak",16,20,0,42448
//                              id      name    difficulty size kill fight ms
// The name is quoted, with "" for a quote inside it. The timestamp and the event are separated by two spaces.
const ENCOUNTER_END_LINE =
  /^(\d{1,2})\/(\d{1,2})\/(\d{4}) (\d{2}):(\d{2}):(\d{2})\.(\d{1,6})\s{2,}ENCOUNTER_END,(\d+),(?:"((?:[^"]|"")*)"|([^,]*)),(\d+),(\d+),(\d),(\d+)/;

/** The pull end a combat-log line describes, or null for any other line. */
export function parseEncounterEnd(line: string): EncounterEnd | null {
  if (!line.includes('ENCOUNTER_END,')) {
    return null;
  }
  const match = ENCOUNTER_END_LINE.exec(line);
  if (!match) {
    return null;
  }
  const [, month, day, year, hour, minute, second, fraction, id, quoted, plain, difficulty, size, kill, fightMs] =
    match;
  // WoW writes the time in the logging PC's local clock, so read it as a local time too.
  const loggedAt = new Date(
    +year,
    +month - 1,
    +day,
    +hour,
    +minute,
    +second,
    Math.round(+fraction / 10 ** (fraction.length - 3)),
  );
  return {
    loggedAtMs: loggedAt.getTime(),
    encounterId: +id,
    name: quoted !== undefined ? quoted.replace(/""/g, '"') : plain,
    difficulty: +difficulty,
    groupSize: +size,
    kill: kill === '1',
    fightMs: +fightMs,
  };
}
