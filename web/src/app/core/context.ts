/**
 * What every page's sidebar and filter bar are built from (GET /api/context, docs/api/context.md). The visitor's
 * shown guild and difficulty are kept in their session on the site; the shell mirrors them here.
 */

/** One guild in the sidebar's guild dropdown. */
export interface GuildOption {
  id: string;
  label: string;
  server: string;
  region: string;
  /** The guild's id on Warcraft Logs, when it is known: its page there is https://www.warcraftlogs.com/guild/id/<id>. */
  wcl_id?: number | null;
  /** Live mode is on: the site watches Warcraft Logs on raid nights. */
  live: boolean;
  /** Auto-import is on: new logs of this guild are added on their own. */
  auto: boolean;
}

/** One difficulty on the sidebar's switch. */
export interface DifficultyOption {
  /** Warcraft Logs' id: 4 Heroic, 5 Mythic. Shown by name only. */
  id: number;
  name: string;
  /** Pulls of this difficulty in the shown guild's current tier. */
  pulls: number;
}

/** The difficulty the visitor is looking at, and the ones they can pick. */
export interface DifficultyNav {
  current: number;
  name: string;
  options: DifficultyOption[];
}

/** One tier in the sidebar's filter bar. */
export interface TierOption {
  id: number;
  name: string;
  /** Warcraft Logs' id of the tier's zone: GET /api/context's tiers carry it (the Tiers page shows it); the pages' filter bars don't. */
  wcl_zone_id?: number;
  is_current: boolean;
}

/** The signed-in hosted officer (null on the desktop app). */
export interface OfficerInfo {
  username: string;
  is_admin: boolean;
}

/** GET /api/context. */
export interface AppContext {
  /** The guild shown; null when none is tracked or shown. */
  guild: { id: string; label: string } | null;
  guilds: GuildOption[];
  difficulty: DifficultyNav;
  tiers: TierOption[];
  /** The signed-in officer, or null on the desktop app. */
  officer: OfficerInfo | null;
}
