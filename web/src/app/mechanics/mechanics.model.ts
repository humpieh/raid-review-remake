/** The Mechanics page's answer from GET /api/mechanics (docs/api/mechanics.md). */

import type { FilterTier } from '../shared/filter-bar.component';
import type { RaiderData } from '../shared/raider.model';

export interface Mechanic {
  key: string;
  label: string;
  note: string;
}

export interface MechanicRow {
  raider: RaiderData;
  pulls: number;
  counts: Record<string, number | null>;
  total: number;
  per_pull: number | null;
  damage: number;
  damage_by: Record<string, number>;
  damage_per_pull: number | null;
}

export interface MechanicsSection {
  boss: string;
  mechanics: Mechanic[];
  rows: MechanicRow[];
  totals: Record<string, number>;
}

export interface MechanicsData {
  all_tiers: FilterTier[];
  selected_tier_id: number | null;
  raid_nights: string[];
  selected_night: string;
  boss_names: string[];
  selected_boss: string;
  sections: MechanicsSection[];
}
