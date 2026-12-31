/**
 * The Improve tab's result: the analysis `run_analysis` stores (app/services/improve.py; the build check in
 * app/improve.py, the play in app/rotation.py) and GET /api/raiders/{id}/improve/result sends as JSON.
 * The app's Improve tab is built from it (improve-tab.component.ts); nothing of it is rendered by the server.
 */

export type ImproveVerdict = 'better' | 'worse' | 'different' | 'spread' | 'normal' | 'info';

/**
 * One metric: their median pull against the top players' middle half (app/rotation.py, `_row`). The verdict
 * is better / worse where the right direction is known, different where it isn't, spread where the top
 * players themselves are too wide to judge, normal inside their middle half, info for context only.
 */
export interface ImproveRow {
  label: string;
  kind: string;
  mine: number;
  low: number;
  median: number;
  high: number;
  verdict: ImproveVerdict;
  unit: string;
  /** How Python writes the numbers: "{:.0f}", "{:.1f}" or "{:,.0f}". */
  fmt: string;
  gap: number;
  /** Set on rows about one ability (a cooldown, a buff, a DoT, a cast): its spell on Wowhead. */
  ability?: number;
  /** Cooldown rows: the cooldown's length. */
  cooldown_s?: number;
}

/** A talent of the comparison (app/improve.py, compare_build): who takes it, and with how many points. */
export interface ImproveTalent {
  name: string;
  spell_id: number | null;
  tree: string;
  node: number | null;
  /** The points they put in it. */
  mine: number;
  takers: number;
  of: number;
  usual_points: number;
  status: 'missing' | 'extra' | 'fewer';
}

/** A row of the talents table: the pick most top players take (or nothing) beside theirs (or nothing). */
export interface ImproveSwap {
  common: ImproveTalent | null;
  yours: ImproveTalent | null;
  /** The same choice node, picked the other way. */
  choice: boolean;
}

export interface ImproveTree {
  tree: 'class' | 'spec' | 'hero' | '?';
  rows: ImproveSwap[];
  /** Talents they take with fewer points than most top players do. */
  fewer: ImproveTalent[];
}

export interface ImproveEffect {
  key: string;
  n: number;
  mine: boolean;
}

/** A secondary stat's share of the four, against the top players' middle half. */
export interface ImproveStat {
  stat: string;
  mine: number;
  low: number;
  median: number;
  high: number;
  outside: boolean;
}

export interface ImproveBuild {
  n_refs: number;
  /** Left out of a result saved before talent swaps were listed: the tab says so. */
  swaps?: ImproveTree[];
  /** Their hero tree, and how many top players take each. */
  hero: { mine: string | null; counts: [string, number][] };
  talents: ImproveTalent[];
  talents_same: number;
  effects: ImproveEffect[];
  stats: ImproveStat[];
}

/** One top player compared with: their kill on Warcraft Logs. */
export interface ImproveReference {
  name: string;
  server: string | null;
  region: string | null;
  amount: number | null;
  item_level: number | null;
  report: string;
  fight: number;
  /** The clean-play signals seen in their kill (app/improve.py, clean_play_flags); absent before the check was. */
  flags?: string[];
}

export interface ImprovePhase {
  phase: number;
  name: string;
  horizon_s: number;
  pulls: number;
  refs: number;
  rows: { overall: ImproveRow[]; abilities: ImproveRow[]; buffs: ImproveRow[]; dots: ImproveRow[] };
  /** The worse and different rows of them all, worse first. */
  findings: ImproveRow[];
}

/** An ability's casts per minute inside the cooldown windows and outside them, and which side is off. */
export interface ImproveWindow {
  label: string;
  ability: number;
  inside: ImproveRow;
  outside: ImproveRow;
  verdict: ImproveVerdict;
  /** The side that is "different": "in" or "out". */
  where: string | null;
  gap: number;
}

export interface ImproveWindows {
  share: ImproveRow | null;
  capped: ImproveRow | null;
  abilities: ImproveWindow[];
  pool: ImproveRow[];
  stacked: ImproveRow[];
}

/** A big raid hit, and what they do in the 15 s before it against top healers (healers only). */
export interface ImproveRamp {
  hit: number;
  label: string;
  mine_hits: number;
  refs: number;
  rows: ImproveRow[];
}

export interface ImproveDotDrop {
  drop_s: number;
  back_s: number;
  mine: number;
  of: number;
  top: number;
  top_of: number;
  /** When the top players refreshed it before that moment; null when none of them did. */
  refresh: { low: number; high: number; median: number; n: number } | null;
}

export interface ImproveDots {
  ability: number;
  label: string;
  target: string;
  drops: ImproveDotDrop[];
}

/** A tank's active mitigation while tanking (app/rotation.py, am_compare): judged, or too little tanking to be. */
export interface ImproveMitigation {
  pulls?: number;
  refs?: number;
  too_little?: number;
  of?: number;
  rows?: ImproveRow[];
}

export interface ImproveRotation {
  phases: ImprovePhase[];
  cooldowns: ImproveRow[];
  windows: ImproveWindows | null;
  ramp: ImproveRamp[] | null;
  dots: ImproveDots[] | null;
  am: ImproveMitigation | null;
  healer: boolean;
  tank: boolean;
  pulls: number;
  horizon_s: number | null;
}

export interface ImproveResult {
  boss: string;
  class: string;
  spec: string;
  metric: 'dps' | 'hps';
  tank: boolean;
  item_level: number;
  bracket: [number, number];
  ref_days: number;
  refs_fetched: string;
  from_pull: { night: string; pull: number };
  references: ImproveReference[];
  /** How many top parses the clean-play check saw; left out of a result saved before the check was. */
  pool?: number;
  /** The top parses the check left out. */
  dropped: ImproveReference[];
  build: ImproveBuild;
  /** Left out of a result saved before how they play was compared: the tab says so. */
  rotation?: ImproveRotation;
}

/** GET /api/raiders/{id}/improve/result: the analysis's state, with the document when it is done. */
export interface ImproveResultState {
  status: 'none' | 'queued' | 'running' | 'failed' | 'done';
  message?: string | null;
  updated_at?: string;
  new_pulls?: number | null;
  /** The stored analysis; null when the stored text isn't JSON. */
  result?: ImproveResult | null;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

/**
 * Whether a stored result is in the analysis's current shape, which the tab can show. One saved by an older
 * version of the analysis (an empty build, cooldowns as a dict) isn't, and the tab says so and offers Update
 * instead of breaking. A result from before the rotation was compared is: the tab shows its build.
 */
export function isImproveResult(value: unknown): value is ImproveResult {
  if (!isRecord(value)) {
    return false;
  }
  const build = value['build'];
  const hero = isRecord(build) ? build['hero'] : undefined;
  const rotation = value['rotation'];
  const buildOk = isRecord(build) && typeof build['n_refs'] === 'number' && isRecord(hero) && Array.isArray(hero['counts'])
    && Array.isArray(build['effects']) && Array.isArray(build['stats']);
  const restOk = isRecord(value['from_pull']) && Array.isArray(value['references']);
  const rotationOk = rotation === undefined || (isRecord(rotation) && Array.isArray(rotation['phases'])
    && Array.isArray(rotation['cooldowns']));
  return buildOk && restOk && rotationOk;
}
