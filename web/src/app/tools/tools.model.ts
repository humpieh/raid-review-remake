/** The Defensives page's answer from GET /api/tools (docs/api/raiders.md). */

import type { FilterTier } from '../shared/filter-bar.component';
import type { RaiderData } from '../shared/raider.model';

export type ToolsFilter = 'defensives' | 'hp_pots' | 'utility';

/** A row of the defensive-cooldown and HP-pot tables: the raider is a name here. */
export interface UsageRow {
  raider: string;
  raider_id: number;
  class_name: string | null;
  role: string | null;
  total: number;
  top_abilities: string[];
  per_fight: string | null;
  total_heal?: string | null;
  avg_heal?: string | null;
}

/** A row of the interrupts and dispels table: the raider is the player object. */
export interface UtilityRow {
  raider: RaiderData;
  pulls: number;
  interrupts: number;
  interrupts_pp: number | null;
  dispels: number;
  dispels_pp: number | null;
  top_interrupts: string[];
  top_dispels: string[];
}

export type ToolRow = UsageRow | UtilityRow;

export interface ToolsData {
  tier: FilterTier | null;
  all_tiers: FilterTier[];
  selected_tier_id: number | null;
  filter: ToolsFilter;
  rows: ToolRow[];
  boss_names: string[];
  raid_nights: string[];
  selected_night: string;
  selected_boss: string;
}
