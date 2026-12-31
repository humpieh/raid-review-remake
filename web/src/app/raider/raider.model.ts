/** The raider page's answer from GET /api/raiders/{id} (docs/api/raiders.md). */

import type { FilterTier } from '../shared/filter-bar.component';
import type { RaiderData } from '../shared/raider.model';

export interface BossSummary {
  boss_name: string;
  pulls: number;
  night_pulls: Record<string, number>;
  wipes: number;
  night_wipes: Record<string, number>;
  raid_rate: number;
  deaths: number;
  night_deaths: Record<string, number>;
  caused: number;
  night_caused: Record<string, number>;
  nights: string[];
}

export interface ParseKill {
  parse: number;
  ilvl_parse: number | null;
  amount: number | null;
  metric: string;
  spec: string | null;
  night: string;
  link: string;
}

export interface ParseRow {
  boss_name: string;
  nights: string[];
  kills: ParseKill[];
}

export interface LastHit {
  id?: number;
  name: string;
}

export interface DeathTimelineEntry {
  date: string | null;
  boss: string;
  pull: number;
  is_kill: boolean;
  ability: string | null;
  ability_id: number | null;
  last_hits: LastHit[] | null;
  link: string;
  survival_abilities: [string, number][];
}

export interface MechanicHit {
  date: string | null;
  boss: string;
  pull: number;
  key: string;
  mechanic: string;
  note: string;
  ability_id: number | null;
  at: string;
  damage: number | null;
  detail: string | null;
  link: string;
  twice?: boolean;
  copy_damage?: number;
}

export interface MechanicGroup {
  boss: string;
  key: string;
  mechanic: string;
  note: string;
  ability_id: number | null;
  hits: MechanicHit[];
  damage: number;
}

export interface NightTrend {
  night: string;
  pulls: number;
  wipes: number;
  deaths: number;
  hits: number;
  damage: number;
  death_rate: number | null;
  hit_rate: number | null;
  damage_rate: number | null;
  bar: number;
}

export interface RaiderHeader {
  pulls: number;
  death_rate: number | null;
  raid_rate: number | null;
  tone: string;
  hits_per_pull: number | null;
  defs_per_pull: number | null;
}

export interface CastInstance {
  heal_amount: string | null;
  is_overheal: boolean;
  link: string;
}

export interface CastTimelineEntry {
  date: string | null;
  boss: string;
  pull: number;
  type: string;
  ability: string;
  ability_id: number | null;
  count: number;
  link: string;
  heal_amount: string | null;
  is_overheal: boolean;
  instances: CastInstance[];
}

export interface RaiderPageData {
  raider: RaiderData;
  tier: FilterTier | null;
  boss_summary: BossSummary[];
  parse_rows: ParseRow[];
  death_timeline: DeathTimelineEntry[];
  mechanic_groups: MechanicGroup[];
  night_trend: NightTrend[];
  header: RaiderHeader | null;
  cast_timeline: CastTimelineEntry[];
  chart_labels: string[];
  chart_data: number[];
  raid_nights: string[];
  boss_names: string[];
  boss_nights: Record<string, string[]>;
  all_tiers: FilterTier[];
  selected_tier_id: number | null;
}

/** The Improve tab's state from GET/POST /raiders/{id}/improve (app/routers/improve.py): not started, queued,
 *  running, failed or done. The done analysis's document comes from GET /api/raiders/{id}/improve/result
 *  (improve.model.ts). */
export interface ImproveState {
  status: 'none' | 'queued' | 'running' | 'failed' | 'done';
  message?: string | null;
  updated_at?: string;
  /** Hosted, a queued analysis nothing blocks: the page starts it with the POST. */
  start?: boolean;
  new_pulls?: number | null;
}
