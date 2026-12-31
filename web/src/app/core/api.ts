import { InjectionToken, Injectable, inject, signal } from '@angular/core';
import type { AppContext } from './context';
import type { LogKinds, PointsData } from '../ingest/ingest.model';
import type {
  TesterAbilityAnswer,
  TesterKeptRead,
  TesterLiveAnswer,
  TesterPullAnswer,
  TesterReport,
} from '../rule-tester/rule-tester.model';

/**
 * How the app reaches the site: the same origin as the page, so the visitor's cookies go along (the session
 * with the shown guild and difficulty, and the access key). A test gives ApiService a fake through this token.
 */
export const API_FETCH = new InjectionToken<typeof fetch>("The app's fetch", {
  providedIn: 'root',
  factory: () => (input, init) => globalThis.fetch(input, init),
});

/** JSON as TypeScript sees it before a shape is known. */
export type Json = null | boolean | number | string | Json[] | { [key: string]: Json };

/** A page's answer from the site, until the shape of that answer is known and named. */
export type PageData = Record<string, Json>;

/** Query parameters of a page's request; empty and null values are left out. */
export type PageParams = Record<string, string | number | boolean | null | undefined>;

/** One officer as the admin list shows them. */
export interface OfficerRow {
  id: number;
  username: string;
  is_admin: boolean;
  disabled: boolean;
  must_change_password: boolean;
  sessions: number;
  signed_in_at: string | null;
  created_at: string | null;
}

/** An officer action's answer: the new list and the message to show. */
export interface OfficerAnswer {
  ok: boolean;
  temporary?: string;
  officers: OfficerRow[];
  message: string;
}

function withQuery(path: string, params: PageParams): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') {
      query.set(key, String(value));
    }
  }
  const text = query.toString();
  return text ? `${path}?${text}` : path;
}

/** What went wrong, in the terms a page shows it. */
export type ApiErrorKind =
  /** HTTP 403 from the access-key gate: the site isn't open to this browser. */
  | 'locked'
  /** HTTP 409 "No guild is tracked yet.": the welcome page adds the first guild. */
  | 'no-guild'
  /** HTTP 429: Warcraft Logs is limiting requests. */
  | 'rate-limited'
  /** The site wasn't reached at all (offline, the server didn't answer). */
  | 'network'
  /** Anything else: `message` says the status, and what the site said about it. */
  | 'http';

/** Shown when the site isn't open to this browser (the access-key gate, app/main.py). */
export const LOCKED_MESSAGE =
  'Raid Review is not open to this browser yet. Open it once with the access key.';

/** What the site answers when no guild is tracked yet (app/main.py). */
const NO_GUILD_DETAIL = 'No guild is tracked yet.';

const UNREACHABLE_MESSAGE = "Raid Review can't be reached. Check the connection and try again.";
const RATE_LIMITED_MESSAGE = 'Warcraft Logs is limiting requests. Try again in a minute.';

/** The site answered, but not with what was asked for. `kind` says what to tell the officer; `message` does. */
export class ApiError extends Error {
  override readonly name = 'ApiError';

  constructor(
    readonly kind: ApiErrorKind,
    /** The HTTP status; 0 when the site wasn't reached. */
    readonly status: number,
    message: string,
    /** What the site said in the `detail` of its answer, when it said something that way. */
    readonly detail: string | null = null,
  ) {
    super(message);
  }
}

/** The error as an ApiError (one that already is, or an unexpected one put in those terms). */
export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) {
    return error;
  }
  const message = error instanceof Error ? error.message : String(error);
  return new ApiError('http', 0, message);
}

/** What the site says when asked to show another difficulty (POST /view/difficulty). */
export interface DifficultyAnswer {
  ok: boolean;
  /** Warcraft Logs' id of the difficulty (4 Heroic, 5 Mythic): shown by its name, never as a number. */
  difficulty: number;
  name: string;
}

/** The site's refusal of a request, in the terms a page shows it. */
async function refusal(response: Response): Promise<ApiError> {
  const status = response.status;
  const detail = await detailOf(response);
  // The gate answers with a sentence, not JSON; a 403 with a detail is a refusal of something else.
  if (status === 403 && detail === null) {
    return new ApiError('locked', status, LOCKED_MESSAGE);
  }
  if (status === 409 && detail === NO_GUILD_DETAIL) {
    return new ApiError('no-guild', status, detail);
  }
  if (status === 429) {
    return new ApiError('rate-limited', status, detail ?? RATE_LIMITED_MESSAGE, detail);
  }
  return new ApiError(
    'http',
    status,
    detail ? `Raid Review answered HTTP ${status}: ${detail}` : `Raid Review answered HTTP ${status}.`,
    detail,
  );
}

/** The `detail` of a JSON answer, or null when the answer hasn't one (it's a sentence, or empty). */
async function detailOf(response: Response): Promise<string | null> {
  const text = await response.text().catch(() => '');
  if (!text) {
    return null;
  }
  try {
    const body: unknown = JSON.parse(text);
    if (typeof body === 'object' && body !== null && 'detail' in body) {
      const detail = (body as { detail: unknown }).detail;
      return typeof detail === 'string' ? detail : null;
    }
  } catch {
    // not JSON: the access-key gate's own sentence
  }
  return null;
}

/**
 * The site's API (same origin, JSON). Each method is one endpoint; pages ask through these and catch
 * `ApiError` (or let a Loader keep it for them).
 */
@Injectable({ providedIn: 'root' })
export class ApiService {
  /** The requests under way, every page together: the shell shows a line while one is. */
  readonly pending = signal(0);

  private readonly request = inject(API_FETCH);

  /**
   * `background` marks a request of the app's own that nobody sits waiting for (the import queue's checks): it
   * isn't counted in `pending`, so the shell's "Loading…" doesn't come and go with every check.
   */
  get<T>(path: string, background = false): Promise<T> {
    return this.send<T>(path, { method: 'GET' }, background);
  }

  /** POST a JSON body, with the visitor's cookies. */
  post<T>(path: string, body: unknown, background = false): Promise<T> {
    return this.send<T>(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }, background);
  }

  /** What the site shows this visitor: the guild, the guilds, the difficulty and the tiers. */
  context(): Promise<AppContext> {
    return this.get<AppContext>('/api/context');
  }

  /** Shows another guild from now on, for this visitor. */
  selectGuild(id: string): Promise<{ ok: boolean }> {
    return this.post<{ ok: boolean }>('/guilds/select', { id });
  }

  /** Shows another difficulty from now on, for this visitor (4 is Heroic, 5 is Mythic). */
  setDifficulty(difficulty: number): Promise<DifficultyAnswer> {
    return this.post<DifficultyAnswer>('/view/difficulty', { difficulty });
  }

  /** The pages' data. Their shapes aren't known yet: a page names its own answer's type when it is. */
  dashboard<T = PageData>(params: PageParams = {}): Promise<T> {
    return this.get<T>(withQuery('/api/dashboard', params));
  }

  bosses<T = PageData>(params: PageParams = {}): Promise<T> {
    return this.get<T>(withQuery('/api/bosses', params));
  }

  /** The Defensives page's data (the site calls it "tools"). */
  tools<T = PageData>(params: PageParams = {}): Promise<T> {
    return this.get<T>(withQuery('/api/tools', params));
  }

  mechanics<T = PageData>(params: PageParams = {}): Promise<T> {
    return this.get<T>(withQuery('/api/mechanics', params));
  }

  /** One raider's page. */
  raider<T = PageData>(id: string | number, params: PageParams = {}): Promise<T> {
    return this.get<T>(withQuery(`/api/raiders/${encodeURIComponent(String(id))}`, params));
  }

  /** The players of a lost pull, for blaming one by hand (docs/api/bosses.md). */
  blameCandidates(fightId: number): Promise<{ players: { id: number; name: string; class_name: string | null; carrier: boolean; blamed: boolean }[] }> {
    return this.get(`/bosses/blame/candidates?fight_id=${encodeURIComponent(String(fightId))}`);
  }

  /** Blame players for a lost pull by hand. */
  addBlame(fightId: number, raiderIds: number[], note: string): Promise<{ ok: boolean }> {
    return this.post('/bosses/blame', { fight_id: fightId, raider_ids: raiderIds, note });
  }

  /** Remove a blame added by hand. */
  removeBlame(fightId: number, raiderIds: number[]): Promise<{ ok: boolean }> {
    return this.post('/bosses/blame/remove', { fight_id: fightId, raider_ids: raiderIds });
  }

  /** Make another tier the one every page shows by default. */
  setCurrentTier(tierId: number): Promise<void> {
    return this.submitForm(`/tiers/${tierId}/set-current`);
  }

  /** The Improve tab's state for one raider and boss: not started, queued, running, failed or done. The server
   *  renders nothing; the done analysis's document is read with improveResult. */
  improveState<T>(raiderId: string | number, boss: string): Promise<T> {
    return this.get<T>(`/raiders/${encodeURIComponent(String(raiderId))}/improve?boss=${encodeURIComponent(boss)}`);
  }

  /** The Improve analysis's result as JSON (app/routers/improve.py), with its state: the app's Improve tab is built from it. */
  improveResult<T>(raiderId: string | number, boss: string): Promise<T> {
    return this.get<T>(`/api/raiders/${encodeURIComponent(String(raiderId))}/improve/result?boss=${encodeURIComponent(boss)}`);
  }

  /** Start or update an Improve analysis; hosted, the analysis runs in this request. */
  startImprove<T>(raiderId: string | number, boss: string): Promise<T> {
    return this.post<T>(`/raiders/${encodeURIComponent(String(raiderId))}/improve`, { boss });
  }

  /** The shown guild's Warcraft Logs reports and their import state (app/routers/wcl.py). */
  wclReports<T>(refresh = false): Promise<T> {
    return this.get<T>(`/wcl/reports${refresh ? '?refresh=true' : ''}`);
  }

  /** Queue reports for import: `{code, title, force?, update?}` each. */
  importLogs(logs: { code: string; title: string; force?: boolean; update?: boolean }[]): Promise<{ jobs: unknown[] }> {
    return this.post('/wcl/import', { logs });
  }

  /**
   * Take queued imports back out: the one log of its guild, every queued log of a guild, or (neither given) of
   * every guild. A log being imported right now finishes.
   */
  cancelImports(target: { guild?: string; code?: string } = {}): Promise<{ cancelled: number; active: boolean; jobs: unknown[] }> {
    return this.post('/wcl/import/cancel', target);
  }

  /** Read the difficulties of the listed logs the site does not know yet (behind the two import buttons). */
  checkLogKinds(): Promise<{ kinds: Record<string, LogKinds | null>; checked: number; waiting_for_wcl?: string | null }> {
    return this.post('/wcl/reports/check', {});
  }

  /** Warcraft Logs' own count of this hour's points, and when they come back (owner, 2026-12-25: on Ingest). */
  wclPoints(): Promise<PointsData> {
    return this.get<PointsData>('/wcl/points');
  }

  /**
   * The import queue as it stands: `{active, jobs, waitingForWcl}`. It is read again and again while the app is
   * open, so it is given up after 20 s rather than left to hang (ImportQueueService).
   */
  importStatus<T>(): Promise<T> {
    return this.send<T>('/wcl/import/status', { method: 'GET', signal: AbortSignal.timeout(20000) }, true);
  }

  /**
   * Let this request work on the import queue for a while (the page asks again while it is active). Hosted, it
   * does the work in this request, so it can last minutes: it is never given up on.
   */
  runImportQueue<T>(background = false): Promise<T> {
    return this.post<T>('/wcl/import/run', {}, background);
  }

  /** Turn finished imports into the page's flash message and clear them. Read again if it doesn't answer in 20 s. */
  finishImports(background = false): Promise<{ done: number; failed: number; reload: boolean }> {
    return this.send<{ done: number; failed: number; reload: boolean }>('/wcl/import/finish', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
      signal: AbortSignal.timeout(20000),
    }, background);
  }

  /** Live mode's state for the shown guild. */
  liveStatus<T>(): Promise<T> {
    return this.get<T>('/wcl/live');
  }

  setLive<T>(enabled: boolean): Promise<T> {
    return this.post<T>('/wcl/live', { enabled });
  }

  /** Auto-import's state for the shown guild. */
  autoImportStatus<T>(): Promise<T> {
    return this.get<T>('/wcl/auto-import');
  }

  setAutoImport<T>(enabled: boolean): Promise<T> {
    return this.post<T>('/wcl/auto-import', { enabled });
  }

  signOutWarcraftLogs(): Promise<{ ok: boolean }> {
    return this.post('/auth/wcl/logout', {});
  }

  /** Add a guild from one of its Warcraft Logs reports. */
  addGuild(url: string): Promise<{ guild: string; label: string; new: boolean; queued: number }> {
    return this.post('/guilds/add', { url });
  }

  /** Rename the shown guild's label in the dropdown. */
  setGuildLabel(label: string): Promise<{ label: string }> {
    return this.post('/guilds/label', { label });
  }

  /** Delete a guild and its data. The answer's warning says when something of it had to be left behind. */
  deleteGuild(guildId: string): Promise<{ ok: boolean; warning?: string | null }> {
    return this.post(`/guilds/${encodeURIComponent(guildId)}/delete`, {});
  }

  /** The shown guild's character renames. */
  guildRenames(): Promise<{ renames: { old_name: string; new_name: string }[] }> {
    return this.get('/guilds/renames');
  }

  addGuildRename(oldName: string, newName: string): Promise<{ renames: { old_name: string; new_name: string }[] }> {
    return this.post('/guilds/renames', { old_name: oldName, new_name: newName });
  }

  removeGuildRename(oldName: string): Promise<{ renames: { old_name: string; new_name: string }[] }> {
    return this.post('/guilds/renames/remove', { old_name: oldName, new_name: '' });
  }

  /** The officers list and actions for admins (app/routers/auth.py). */
  officers(): Promise<{ me: { id: number; username: string }; officers: OfficerRow[] }> {
    return this.get('/api/officers');
  }

  addOfficer(username: string): Promise<OfficerAnswer> {
    return this.post('/api/officers/add', { username });
  }

  newOfficerPassword(officerId: number): Promise<OfficerAnswer> {
    return this.post(`/api/officers/${officerId}/password`, {});
  }

  toggleOfficerAdmin(officerId: number): Promise<OfficerAnswer> {
    return this.post(`/api/officers/${officerId}/admin`, {});
  }

  toggleOfficerDisabled(officerId: number): Promise<OfficerAnswer> {
    return this.post(`/api/officers/${officerId}/disabled`, {});
  }

  endOfficerSessions(officerId: number): Promise<OfficerAnswer> {
    return this.post(`/api/officers/${officerId}/sessions`, {});
  }

  // The rule tester (admin-only, app/routers/rule_tester.py). A report that isn't imported, and every pull
  // read straight from Warcraft Logs, costs points there. A pull's read is kept until it is removed from the
  // page, so opening the pull again costs nothing.

  /** The report at an address, and its pulls (the site's own rows if it is imported). */
  ruleTesterReport(address: string): Promise<TesterReport> {
    return this.get<TesterReport>(withQuery('/api/rule-tester/report', { q: address }));
  }

  /** An imported pull: the rule's verdict on every record the site holds of it. */
  ruleTesterPull(fightId: number): Promise<TesterPullAnswer> {
    return this.get<TesterPullAnswer>(withQuery('/api/rule-tester/pull', { fight: fightId }));
  }

  /** A pull read from Warcraft Logs: everything that hit the players in it, per ability. */
  ruleTesterLive(code: string, fight: number): Promise<TesterLiveAnswer> {
    return this.get<TesterLiveAnswer>(withQuery('/api/rule-tester/live', { code, fight }));
  }

  /** One ability's records in that pull, with what the site's counting does with each. */
  ruleTesterAbility(code: string, fight: number, kind: 'damage' | 'debuff', abilityId: number): Promise<TesterAbilityAnswer> {
    return this.get<TesterAbilityAnswer>(withQuery('/api/rule-tester/ability', { code, fight, kind, ability_id: abilityId }));
  }

  /** Read the pull from Warcraft Logs now, in place of the kept read (costs points). */
  ruleTesterReadAgain(code: string, fight: number): Promise<TesterLiveAnswer> {
    return this.post<TesterLiveAnswer>('/api/rule-tester/live/read', { code, fight });
  }

  /** Take a kept read away. → the reads still kept, newest first. */
  ruleTesterRemoveRead(code: string, fight: number): Promise<{ ok: boolean; removed: boolean; reads: TesterKeptRead[] }> {
    return this.post<{ ok: boolean; removed: boolean; reads: TesterKeptRead[] }>('/api/rule-tester/live/remove', {
      code,
      fight,
    });
  }

  /** Every read the site keeps, newest first. */
  ruleTesterReads(): Promise<{ reads: TesterKeptRead[] }> {
    return this.get<{ reads: TesterKeptRead[] }>('/api/rule-tester/reads');
  }

  /** Send one of the forms the app kept from the server pages. Each answers with a small JSON body. */
  async submitForm(path: string, data: Record<string, string> = {}): Promise<void> {
    this.pending.update((count) => count + 1);
    try {
      let response: Response;
      try {
        response = await this.request(path, {
          method: 'POST',
          credentials: 'include',
          headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
          body: new URLSearchParams(data).toString(),
        });
      } catch {
        throw new ApiError('network', 0, UNREACHABLE_MESSAGE);
      }
      if (!response.ok) {
        throw await refusal(response);
      }
    } finally {
      this.pending.update((count) => count - 1);
    }
  }

  hideRaider(raiderId: string | number): Promise<void> {
    return this.submitForm(`/raiders/${encodeURIComponent(String(raiderId))}/hide`);
  }

  reactivateRaider(raiderId: string | number): Promise<void> {
    return this.submitForm(`/raiders/${encodeURIComponent(String(raiderId))}/reactivate`);
  }

  updateRaider(raiderId: string | number, role: string, specName: string): Promise<void> {
    return this.submitForm(`/raiders/${encodeURIComponent(String(raiderId))}/update`, { role, spec_name: specName });
  }

  private async send<T>(path: string, init: RequestInit, background = false): Promise<T> {
    if (!background) {
      this.pending.update((count) => count + 1);
    }
    try {
      let response: Response;
      try {
        response = await this.request(path, {
          ...init,
          credentials: 'include',
          cache: 'no-store',
          headers: { Accept: 'application/json', ...(init.headers ?? {}) },
        });
      } catch {
        throw new ApiError('network', 0, UNREACHABLE_MESSAGE);
      }
      if (!response.ok) {
        throw await refusal(response);
      }
      const text = await response.text();
      try {
        return JSON.parse(text) as T;
      } catch {
        throw new ApiError('http', response.status, "Raid Review's answer couldn't be read.");
      }
    } finally {
      if (!background) {
        this.pending.update((count) => count - 1);
      }
    }
  }
}
