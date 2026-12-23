/** The dashboard's answer from GET /api/dashboard (docs/api/dashboard.md). */

export interface TierData {
  id: number;
  name: string;
  wcl_zone_id: number | null;
  is_current: boolean;
  start_date: string | null;
  end_date: string | null;
}

export interface RaiderData {
  id: number;
  name: string;
  role: string | null;
  class_name: string | null;
  spec_name: string | null;
  is_active: boolean;
}

/** Per-raider numbers, keyed by raider id as a string. */
export type StatMap = Record<string, number>;

export interface DashboardSummary {
  nights: number;
  pulls: number;
  killed: string;
  raid_death_rate: string;
}

export interface DashboardStats {
  pulls: StatMap;
  wipe_pulls: StatMap;
  deaths: StatMap;
  death_rate: StatMap;
  death_colors: Record<string, string>;
  defs: StatMap;
  def_rate: StatMap;
  pots: StatMap;
  pot_rate: StatMap;
  avoidable: StatMap;
  avoidable_rate: StatMap;
  wipes_caused: StatMap;
  summary: DashboardSummary;
}

export interface DashboardData {
  tier: TierData | null;
  all_tiers: TierData[];
  selected_tier_id: number | null;
  raiders: RaiderData[];
  hidden_raiders: RaiderData[];
  /** `{}` when there is no tier. */
  s: Partial<DashboardStats>;
  min_pulls: number;
  raid_nights: string[];
  selected_night: string;
  boss_names: string[];
  selected_boss: string;
}
