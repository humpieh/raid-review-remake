/**
 * The rule tester's answers (app/services/rule_tester.py): one pull, and why the site counts what it counts
 * in it. An imported pull comes from the site's own rows; any pull can also be read from Warcraft Logs.
 */

/** What the rule's verdict on a record is. */
export type Verdict = 'counted' | 'joined' | 'left out';

/** A pull as a report's list shows it. An imported one has the site's own id; one read from Warcraft Logs hasn't. */
export interface TesterPull {
  id: number | null;
  /** The pull's id on Warcraft Logs (what its address opens with `fight=`). */
  wcl_fight_id: number;
  code?: string | null;
  title?: string | null;
  when?: string | null;
  boss: string;
  /** By name, as everywhere on the site. */
  difficulty: string;
  /** Warcraft Logs' own id of it (4 is Heroic, 5 is Mythic): never shown as a number. */
  difficulty_id: number | null;
  kill: boolean;
  fight_pct: number | null;
  phase?: number | null;
  /** Into the report. */
  start_ms: number | null;
  duration_ms: number | null;
  size?: number | null;
  imported: boolean;
  /** Of an imported pull: the records the site holds of it. */
  records?: number | null;
  /** How many rules the site has for the boss. */
  rules?: number | null;
}

export interface TesterReport {
  source: 'imported' | 'warcraft logs';
  code: string;
  title: string | null;
  /** When the report starts: a day without a time zone for an imported one, a moment for one on Warcraft Logs. */
  when?: string | null;
  zone?: string | null;
  pulls: TesterPull[];
  /** The pull the address names (`fight=`), when it names one. */
  fight: number | null;
}

/** A rule of a boss, as the tester shows its definition (docs/adding-a-mechanic.md). */
export interface TesterRule {
  key: string;
  label: string;
  /** What and when it counts, shown as the column's tooltip on the Mechanics page. */
  note: string;
  /** What feeds the rule: the kind of event and the ability's id. */
  sources: [string, number][];
  /** Roles the rule isn't counted for. */
  excludes: string[];
  /** Above 0: records less than this apart are one application of a debuff, so one hit. */
  application_gap_ms: number;
  ticks_only: boolean;
  skip_ticks: boolean;
  carrier_debuff: number;
  /** Per ability: only the first n players hit count, each for their first hit. */
  first_players: [number, number][];
  /** The boss's soak cast, and the abilities whose hits around it are the planned soak. */
  soak: [number, number[]] | null;
  /** Another rule's key and the ability id: a hit that is the same mistake as one in that column. */
  same_as: string[];
  /** By name; empty: every tracked difficulty. */
  difficulties: string[];
  /** (debuff, ms): counts only for a player who did not get that debuff in that time before. */
  unless_marked?: [number, number] | [];
  /** (debuff, ms): counts only for a player who did get that debuff in that time before. */
  after_marked?: [number, number] | [];
  /** (debuff, earliest ms, latest ms): counts only that long after the debuff landed on anyone in the pull. */
  wave?: [number, number, number] | null;
  /** (ability, ms before, ms after): an event beside the player's own record of that ability doesn't count. */
  not_with?: [number, number, number][];
}

/** A record the site holds of a pull, with the rule's verdict on it. */
export interface TesterRecord {
  id: number | null;
  /** False: a wipe blame without a record of the player's own (one hit at the loss). */
  stored: boolean;
  /** Into the pull. */
  time_ms: number;
  raider_id: number | null;
  raider: string;
  role: string | null;
  /** The rule's key. */
  mechanic: string;
  label: string;
  ability_id: number;
  /** Damage; null for a debuff. */
  amount: number | null;
  detail: string | null;
  verdict: Verdict;
  /** Why a record is left out, or part of the hit before it. */
  reason: string | null;
  /** Something true of a counted record all the same (the tank's hit; a rule not tracked on this difficulty). */
  note: string | null;
  /** Of a record joined into a hit: when that hit began. */
  hit_at_ms: number | null;
  blamed: boolean;
}

/** When a pull counts as lost, and why: its limit-th death, or a wipe trigger that came first. */
export interface TesterLost {
  time_ms: number;
  kind: 'death' | 'trigger';
  text: string;
  cause?: string | null;
}

export interface TesterDeath {
  id: number;
  raider_id: number;
  raider: string;
  time_ms: number;
  ability: string | null;
  ability_id: number | null;
  order: number;
  /** Whether the death counts toward the wipe limit at this limit. */
  counts: boolean;
  wipe_wipe: boolean;
  /** The rule whose hit this death is (a killing blow the site tracks). */
  mechanic: string | null;
  counted_as: boolean;
}

export interface TesterPullAnswer {
  pull: TesterPull;
  lost: TesterLost | null;
  /** The wipe limit the verdicts are judged at (the filter bar's). */
  limit: number;
  /** The boss's rules: the columns of the hits below, as on the Mechanics page. */
  mechanics: TesterRule[];
  players: { id: number; name: string; class: string | null; role: string | null }[];
  /** Per player, the hits the Mechanics page counts in this pull. A column is null where the role isn't counted. */
  totals: {
    raider_id: number;
    raider: string;
    role: string | null;
    hits: Record<string, number | null>;
    total: number;
    /** Hits that are in two columns; the total counts them once. */
    twice: number;
    damage: number;
  }[];
  deaths: TesterDeath[];
  records: TesterRecord[];
}

export interface TesterCast {
  id: number | null;
  name: string;
  kind: 'boss' | 'player' | 'npc' | 'mixed' | 'unknown';
  events: number;
  /** The caster's game id when it isn't a player: what a wipe trigger's NPC is named by. */
  game_id?: number | null;
}

/** An ability that hit the players in a pull read from Warcraft Logs. */
export interface TesterAbility {
  kind: 'damage' | 'debuff';
  ability_id: number;
  name: string;
  /** Every event of it on the players: the site's counting may make fewer hits of them. */
  events: number;
  amount: number;
  ticks: number;
  players: number;
  cast_by: TesterCast[];
  /** Sources beyond the four listed. */
  cast_by_more: number;
  cast_kind: TesterCast['kind'];
  /** The rule of the site that tracks it on this boss, when one does. */
  tracked: { key: string; label: string; note?: string } | null;
}

export interface TesterLiveAnswer {
  pull: TesterPull;
  abilities: TesterAbility[];
  events: number;
  deaths: number;
  /** The boss's rules on the site. */
  rules?: TesterRule[];
  /** When Warcraft Logs was read for this (a moment with its time zone). The read is kept until it is removed. */
  read_at: string;
}

/** A pull read from Warcraft Logs that the site keeps until an admin removes it from the page. */
export interface TesterKeptRead {
  report_code: string;
  wcl_fight_id: number;
  boss: string | null;
  /** By name, as everywhere on the site. */
  difficulty: string | null;
  events: number;
  read_at: string;
}

/** One event of an ability on a player in a pull read from Warcraft Logs. */
export interface TesterLiveRecord {
  time_ms: number;
  player_id: number;
  player: string;
  class: string | null;
  amount: number | null;
  tick: boolean;
  type: string | null;
  source_id: number | null;
  source: string;
  verdict: Verdict;
  reason: string | null;
  hit_at_ms: number | null;
}

export interface TesterAbilityAnswer {
  ability: { kind: 'damage' | 'debuff'; ability_id: number; name: string };
  tracked: TesterRule | null;
  lost: { time_ms: number; text: string } | null;
  records: TesterLiveRecord[];
  hits: { player_id: number; player: string | null; hits: number }[];
  hits_total: number;
  /** What a read from Warcraft Logs can't judge (the roles played, the wipe triggers). */
  note: string;
}
