/** The Bosses page's answer from GET /api/bosses (docs/api/bosses.md). */

import type { FilterTier } from '../shared/filter-bar.component';
import type { RaiderData } from '../shared/raider.model';

export interface ChartPoint {
  night: string;
  pull: number;
  kill: boolean;
  pct: number | null;
  phase: string;
  end_phase: number | null;
  duration: number;
  lost: LostPull | null;
  x: number;
  y: number;
}

export interface ChartBand {
  label: string;
  name: string;
  cls: number | string;
  y: number;
  h: number;
}

export interface ChartGrid {
  label: string;
  y: number;
  line_y?: number;
  line: boolean;
}

export interface BossChart {
  w: number;
  h: number;
  points: ChartPoint[];
  best: string;
  nights: { x: number; label: string }[];
  grid: ChartGrid[];
  bands: ChartBand[];
  by_phase: boolean;
  top: number;
  left: number;
  right: number;
  bottom: number;
}

export interface LostPull {
  fight_id: number;
  night: string;
  pull: number;
  at: string;
  trigger: string;
  raiders: RaiderData[];
  by_hand: Record<string, string>;
  cause: string | null;
}

export interface BlameCandidate {
  id: number;
  name: string;
  class_name: string | null;
  carrier: boolean;
  blamed: boolean;
}

export interface BossNight {
  night: string;
  pulls: number;
  kills: number;
  best: number | null;
  avg: number | null;
  furthest: string;
}

export interface FirstDeath {
  ability: string;
  ability_id: number | null;
  count: number;
  share: number;
}

export interface FirstDyer {
  raider: RaiderData;
  count: number;
  wipe_pulls: number;
  rate: number | null;
}

export interface BossSection {
  boss: string;
  pulls: number;
  kills: number;
  best: number | null;
  furthest: string;
  first_kill: string | null;
  chart: BossChart;
  nights: BossNight[];
  end_phase: [string, number][];
  deaths_by_phase: [string, number][];
  wipes: number;
  first_deaths: FirstDeath[];
  first_dyers: FirstDyer[];
  lost_pulls: LostPull[];
  lost_triggers: string[];
  lost_by: { raider: RaiderData; count: number; by_hand: number }[];
  lost_no_player: [string | null, number][];
}

export interface BossesData {
  all_tiers: FilterTier[];
  selected_tier_id: number | null;
  raid_nights: string[];
  selected_night: string;
  boss_names: string[];
  selected_boss: string;
  sections: BossSection[];
}
