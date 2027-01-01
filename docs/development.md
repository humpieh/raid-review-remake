# Development notes

Reference for working on the code: stack, import pipeline, pages, data rules and WCL quirks. Setup for users is in
the [README](../README.md); the counting rules are in [data-rules.md](data-rules.md).

---

## Stack

- **App:** the Angular app in `web/` (built with `ng build`, served by FastAPI at `/live/`) is the interface in both modes, hosted and desktop, since 2026-12-31; the desktop app shows it in a native window via **pywebview** (Edge WebView2) over a server that listens only on `127.0.0.1:47820`. FastAPI + Jinja2 still render the way in (the welcome page, sign-in, setup, the password change); every other page the server rendered was removed, the Improve tab's result with them on the same day (the tab is an Angular component now) (see **The server-rendered pages are gone** below).
- **Styling:** the app's own stylesheets (`web/src/styles.css`, `web/src/app/shared/rr-common.css`) carry `theme.css`'s palette under their own names; the pages the server renders use Bootstrap 5's CSS (`app/static/vendor/bootstrap.min.css`); the only script file left in `app/static` is the cookie dialog (`cookie-consent.js`, loaded on both interfaces)
- **Database:** SQLite (WAL mode), one per guild at `%LOCALAPPDATA%\RaidReviewLocal\guilds\<id>\raidreview.db` (see **Guilds**)
- **Migrations:** Alembic, applied automatically on every launch
- **Python/deps:** [uv](https://docs.astral.sh/uv/) (`pyproject.toml` + `uv.lock`), Python 3.13
- **Data source:** WarcraftLogs v2 GraphQL API (user sign-in for listing/importing your logs; client credentials as fallback) — the only network access


---

## How it works

### Importing logs

**Ingest** (a page of the app, `/live/#/ingest`) lists your guild's recent Warcraft Logs reports — tick one or more (or *Select all new*) and press **Import selected**; ticking an *Imported* one re-imports it. Imports run one after another in the background (progress under the Ingest link in the sidebar). It shows the logs of the guild picked in the sidebar.

This uses **Sign in with Warcraft Logs** (OAuth authorization code) so unlisted/private logs are visible. One-time setup: the WCL API client (https://www.warcraftlogs.com/api/clients/) must have the redirect URL `http://127.0.0.1:47820/auth/wcl/callback` — that's why the app uses the fixed port 47820. The user token is stored in `%LOCALAPPDATA%\RaidReviewLocal\wcl_user_token.json` (valid ~1 year, auto-refreshed); **Sign out** on the Ingest page deletes it.

Ingestion logic lives in `app/services/ingestion.py` (`run_ingestion`, `ingest_report`).

**A pull is imported once, however many logs hold it** (owner, 2026-12-30). Two members log a raid and both logs are in the guild's list; by December 113 pulls stood twice, so six nights counted every pull twice (rates per pull stayed right; counts and charts did not). The import now leaves out a pull that the guild already holds from another log of the same raid (`ingestion.py`, `_twin_ids`): the same boss, difficulty and result, started within 15 s of the stored pull and within 3 s of its length. Those two tolerances come from five nights of the guild's pairs: the same pull starts 2.5 to 11.7 s apart in the two logs (a different offset every night, within about a second on a night) and is at most 1.3 s longer or shorter, while two pulls of one boss are never that close. The log imported first keeps the pull, so a night's full log should be imported first; the other log then adds only what it lacks, and the import's message says how many pulls it left out for that reason. A log whose doubles are already in the guild loses them when it is imported again with its *Imported* box ticked. On 2026-12-30 the second member's six logs (119 pulls) were imported again that way, through the queue and in one run: the guild's Mythic pulls went from 959 to 840, and The Coiled Altar shows 13 pulls on 1 December and 9 on 20 December instead of 23 and 18.

### Pages at a glance

All analysis pages are pages of the Angular app (`/live/#/dashboard`, `#/bosses`, `#/defensives`, `#/mechanics`, `#/raiders/{id}`), built from their `/api/...` answers; Ingest, Guilds, Tiers, Officers, the rule tester and the watcher are its other pages (below). The server renders no analysis page since 2026-12-31.

| Page | What it shows |
|---|---|
| Dashboard | Per raider: pulls, deaths, **deaths per wipe pull** (colour-ranked vs the raid; grey under 10 wipe pulls), defensives and HP pots with per-pull rates |
| Bosses | Per boss: progression chart (boss % left per pull, best-so-far line, night markers; the plot is split into equal shaded bands, one per phase, labelled P1, P2, … top right, intermissions in grey as "Intermission"; on bosses that go through their phases in order each dot sits in the band of the phase its pull ended in, ordered by boss % left within it, with that band's % range on the left), per-night best/average/furthest phase, wipes ended and deaths per phase (WCL phase names), first death of each wipe by killing ability, who dies first (first **two** deaths of each wipe, per wipe played) |
| Defensives | Defensive CDs / HP pots per raider; **Interrupts & dispels** view (what they interrupted/dispelled most) |
| Mechanics | Per boss: hits per mechanic, hits per pull, **avoidable damage** (total and per pull) |
| Raider | Overview (per boss: pulls, deaths, deaths/pull vs raid average; **per-night trend**), Parses (WCL parse % per kill), Death Timeline, Mechanics (per hit), Defensives & Pots |

**Auto-import** (switch on the Ingest page, **per guild**, stored in `guilds.json`; off for a new guild): every 10 minutes, queues each switched-on guild's logs that ended more than 30 minutes ago and aren't imported yet (`app/services/auto_import.py`). It doesn't revisit a log once imported.

**Live mode** (switch on the Ingest page, for while you're raiding): every 20 seconds while a page is open (every minute otherwise), imports the new pulls (Heroic and Mythic alike) of the guild log that's being written to (ended < 30 min ago), the same as pressing Update (`app/services/live_import.py`). When a run of imports ends the pull counts on the difficulty buttons are loaded again; a check with nothing new stays quiet. The log list is re-read every 5 minutes, in case a new log is started. **Faster:** it also reads WoW's combat log (`WOW_LOGS_DIR`, default `C:\Program Files (x86)\World of Warcraft\_retail_\Logs`) every 2 s; when a Heroic or Mythic raid pull ends there (`ENCOUNTER_END`; `RAID_PULL_DIFFICULTIES` in that file lists both), updates follow 3, 8, 15, 30 and 45 s later until WCL has the pull (`app/services/combat_log.py`; app.log notes how many seconds it took). At most ~10 extra points per pull. About 415 WCL points an hour plus the pulls themselves. Not saved: a restart turns it off, and so does an hour without a new pull. **Per guild**: the switch is for the guild shown, and several guilds can be live at once (~415 points/hour each; the Guilds page marks them LIVE, shows a muted *Auto* badge for a guild with auto-import on, and a muted dash for a guild with neither — owner, 31 December 2026). One thread and one combat-log reader serve them all: a pull ending in your combat log brings every live guild's updates forward; the guild you raid with finds it, the others just run out of retries (~10 points each per pull).

**Update** (on each imported log on the Ingest page): for a log that's still being written to during the raid — imports only the pulls added since (Heroic and Mythic) (`run_ingestion(..., update=True)`); stored pulls are kept, WCL is queried for the new pulls alone, and pull numbers continue. A few seconds for a handful of pulls. A full re-import (tick + Import selected) still replaces the log's data.

### Guilds

The **guild dropdown** at the top of the sidebar picks the guild the **whole app** shows; the choice is kept in `guilds.json` and survives restarts. Every guild has its **own SQLite database** (`app/guilds.py`, `app/database.py`: `SessionLocal()` / `get_db` = the shown guild, `session_for(id)` = a given one); the WCL cache, sign-in, game data, boss mechanics, wipe triggers, boss order, ignored bosses and every data rule are shared. Every guild gets the full import and every page, Improve included. Switching loads the page again with its address and filters kept; from a raider page it opens the Dashboard (ids differ per database).

- **Add guild** (the welcome page's *Add guild*, and a field on the app's Guilds page): paste one of their log links. The guild (name, server, region, WCL id) comes from the log and it gets a database (`app/db_setup.py: prepare_guild`); until 2026-12-24 every log of theirs in that log's raid (WCL `reports(guildID, zoneID)`, up to 100) was queued as well, oldest first — now nothing is queued, the officer picks the logs on the Ingest page (see **Adding a guild imports nothing** below). Logs with no Heroic or Mythic pull fail quietly. Pasting a log of a guild already tracked switches to it. Cost: ~3 points to look up, then ~4 points per pull (a 29-pull night: 119) once its logs are imported.
- **Rename** and **Delete**, each guild's buttons on the app's Guilds page: the dropdown label (empty = the name; the server is added when two guilds share a name), and the guild with its database (`POST /guilds/{id}/delete`, which answers JSON, with a warning when the folder or the hosted tables could not be removed). A fresh install tracks no guild: every page opens the welcome page until one is added. Without a WCL API client it first asks for one (`POST /settings/wcl-client`: checked with a client-credentials token request, then written to the data folder's `.env` and used at once, no restart), then for one of your guild's logs.
- **Character renames** (a section of the app's Guilds page): per guild, in its `raider_renames` table (was `RENAMED` in code); adding one merges the old name's raider into the new one straight away.
- One import queue for all guilds (each job carries its guild); the Improve queue keeps the guild a run was started in. A guild's WCL id comes from the pasted log (a guild from an older install without one is looked up once among your WCL guilds by name). An older install's first guild keeps its database at `%LOCALAPPDATA%\RaidReviewLocal\raidreview.db` (`db_file` in `guilds.json`).

Progression data per pull comes from WCL fights: `fightPercentage` (stored as `fights.fight_pct`, 0 on kills), `bossPercentage`, `lastPhase`, `phaseTransitions`; phase names from `report.phases` (`encounter_phases`). The phase a pull reached is the last of its `phaseTransitions` (ids include intermissions); `lastPhase` counts stages *without* intermissions, so it isn't a phase id (Coiled Altar's Stage Three = 3, id 4). A phase seen again in the same pull is numbered, e.g. "Howling Maelstrom #2". Interrupts/dispels: WCL `Interrupts`/`Dispels` events (friendly source) → `utility_events`.

### Boss mechanics (Mechanics page)

Tracked per boss in `app/mechanics.py` (`BOSS_MECHANICS`): each mechanic is one or more ability IDs read as WCL damage taken or debuff applications. Ingestion stores every matching event in `mechanic_events`, plus who was in each pull (`fight_players`, from WCL `friendlyPlayers`) so players with zero hits are listed. The page counts **hits**: every event on a player is a hit, and events after a pull's 2nd death are ignored. New/changed mechanics need a re-import of affected logs.

**Difficulties** (`app/difficulty.py`, 2026-12-20): pulls are imported for every tracked difficulty, Heroic and Mythic, and numbered per boss and difficulty. Each visitor looks at one at a time (the sidebar's switch, kept in their session): a page's database session is told which one and sees no other's pulls, joins and subqueries included. A mechanic (or a wipe trigger) counts on both unless its definition names `difficulties`. The Improve tab's reference group is one per difficulty. Warcraft Logs is asked for all of a report's fights (it used to be asked for Mythic's only), so reports imported before need no re-import for Mythic and get their Heroic pulls with **Update**.

**Live mode, hosted** (2026-12-23): no thread there, so each guild's switch and timing live in the storage (`app_settings`, key `live:<guild>`), and whoever's turn it is moves them on (`LiveImports.check_due`): the minute trigger on raid nights, or any open page's poll on any night (which makes a check due every 20 seconds). The installed app's combat-log watcher can report a pull that just ended (`POST /wcl/live/pull-ended`), and every guild in live mode looks for it on Warcraft Logs seconds later, instead of at the next 20-second check; it is optional, not needed for live mode.

**The Angular app and the log watcher** (`web/`): built with `ng build` in `web/` for `/live/` (the built files aren't kept in git, so build before a deploy) and served by the site at `/live/` to every signed-in officer. Hash routing (`/live/#/dashboard`, `/live/#/bosses`, …) means static file serving needs no rewrite. The Dashboard, Ingest, Guilds, Tiers, Bosses, Mechanics, Defensives and raider pages are built in Angular from their `/api/...` answers, including the raider page's Improve tab (built from `GET /api/raiders/{id}/improve/result`, the analysis stored as JSON; its components are `web/src/app/raider/improve/`, loaded as a deferred block so the page's first bundle stays under its budget). Admins also get the Angular Officers page (`/live/#/officers`, guarded like the watcher); its JSON endpoints are in `app/routers/auth.py` beside the sign-in routes. And the rule tester (`/live/#/rule-tester`, guarded the same way: see "The rule tester" below). The log watcher is `/live/#/watcher`: its route redirects anyone who is not an admin, and its `POST /wcl/live/pull-ended` is admin-only too. Installed as an app on the logging officer's PC, it can watch a readable copy of WoW's combat log; when a Heroic or Mythic pull ends it tells the site and asks the queue to run at the moments the site names (`retry_in`), until an answer says the pull is in (`importedPulls`). Live mode itself does not need it: it checks Warcraft Logs every 20 seconds while a page is open. The API the Angular pages read is documented in `docs/api/`. Its tests: `ng test` in `web/`.

**The Angular app is the site's default interface** (owner, 2026-12-24; the only one since 31 December 2026, the next paragraph): on the hosted site `/`, signing in, a saved password, the return from the Warcraft Logs sign-in and the welcome page's *Add guild* all lead to `/live/`, and the first admin lands on its Officers page (`/live/#/officers`), where the other officers are added. The sign-in, setup and welcome pages stay server-rendered as the way in; until 31 December 2026 the other server-rendered pages stayed as well, so that bookmarks kept working, with the brand link on them leading back to the app. `app/dependencies.py` holds the two addresses: `front_path()` (the app's front page) and `home_path()` (the welcome page while no guild is tracked, the front page otherwise); a landing redirect takes them from there, never a typed `/dashboard`. Until that day the desktop app was as it was: its window opened the server-rendered dashboard, and `/` led there. Signing in to Warcraft Logs comes back to the page it was started from (`/auth/wcl/login?next=…`, checked like the officer sign-in's `next`): the app's Ingest page from its address (`?wcl=signed-in`, `cancelled` or `failed`, shown once); until 31 December 2026 a server-rendered page came back through its flash message, since then the welcome page reads `?wcl=` in its address the same way.

**The server-rendered pages are gone: the Angular app is the only interface, in both modes** (owner, 31 December 2026). Three instructions from the owner: the old pages need not stay for bookmarks' sake; the desktop app shows the same as the website; trim what only the old pages needed. So the pages FastAPI rendered itself were removed with their templates (`base.html`, `_ui.html`, `dashboard.html`, `bosses.html`, `mechanics.html`, `raider.html`, `tools.html`, `tiers.html`, `officers.html`) and their routes: `/dashboard`, `/dashboard/stats`, `/bosses`, `/mechanics`, `/raiders/{id}` (the HTML page), `/raiders/{id}/delete`, `/tools`, `/tiers`, and `/officers` with its five form routes. They answer 404 now; there is no redirect table. Their scripts went too (`ui.js`, `guilds.js`, `wcl-logs.js`, `page-ref.js`, `filters-nav.js`, `page-common.js`, `vendor/bootstrap.bundle.min.js`), and two icons. What stayed, and why: the way in is still rendered by the server (`/welcome`, `/auth/login`, `/auth/setup`, `/auth/password`, and the Warcraft Logs sign-in's `/auth/wcl/login`, `/auth/wcl/callback`, `/auth/wcl/logout`), because it is what a visitor meets before there is an app to sign in to, and without a guild to show (until 31 December 2026 also `_improve.html`, the Improve tab's result, which the app inserted as HTML). `app/templates` holds those five files (`_theme_head.html` is the fifth); `app/static` keeps `theme.css`, trimmed to the palette variables and what those pages use, `vendor/bootstrap.min.css`, `cookie-consent.js`, the favicon and two icons. Also removed: `app/services/updates.py`, the update notice, which pointed at the upstream project's releases (the portable app has none now); `scripts/dev/check_mechanics.py`; and the page checks of `scripts/dev/validate.py`, which still checks what the Warcraft Logs queries need. The consequences to know:

- The front page is `/live/` in both modes, hosted and desktop. `/` and a tracked guild's `/welcome` send a visitor there; with no guild tracked, `/welcome` is the way in (`front_path()` and `home_path()` in `app/dependencies.py`). All analysis pages, Ingest, Guilds, Tiers, Officers, the rule tester and the watcher are app pages; their data endpoints (`/api/...`) did not change.
- The form routes the app kept answer small JSON instead of a redirect: `POST /tiers/{id}/set-current` answers `{"ok": true, "name": ...}`; `POST /raiders/{id}/hide`, `/reactivate` and `/update` answer `{"ok": true}`; an unknown id answers 404. `POST /guilds/{id}/delete` answers `{"ok": true, "warning": <text or null>}`.
- Flash messages are gone entirely (`flash` and `pop_flash` no longer exist in `app/dependencies.py`). The welcome page's Warcraft Logs sign-in returns with `?wcl=<outcome>` in its address, as the app's Ingest page does.
- The desktop app needs the Angular build. `app/desktop.py` checks at start that `web/dist/raid-review-web/browser/index.html` exists and says how to build it if not; its window opens the same app at `/live/`, and its back button goes to the front page. Run from source without the build, `/live/` shows a page saying how to make it. The desktop mode keeps no service worker: the page it serves carries a mark, and the app, reading it, registers no worker and removes one that an earlier build left (`/live/ngsw-worker.js` answers a script that removes itself too), so a shell cached by a window that ran an earlier build cannot linger and a rebuilt bundled app is never shadowed; `/live` answers `Cache-Control: no-cache` in both modes.
- The portable build needs Node.js. `scripts\build-portable.ps1` builds the Angular app first every time (`npm install` only when `web\node_modules` is missing, then `npm run build`; `-SkipWebBuild` uses the build already in `web\dist`; without npm it warns and uses that build, or stops with a clear error when there is none), and `packaging/raid-review.spec` carries `web/dist/raid-review-web/browser` inside the bundle.
- Tests: those that read a removed page were moved to the app's JSON endpoints with the same values, or deleted with the test that covers them named. New: `web/src/app/raider/parse-colours.spec.ts` (Warcraft Logs' parse colour bands, once checked only by the old raider page's test); `tests/test_rendered_pages.py`, which parses the inline scripts of the pages the server still renders with Node, because in the removal the welcome page's script lost one line and neither of its forms did anything, and no test could see it; and `tests/test_desktop_app.py` with `web/src/app/core/service-worker.spec.ts`, for the desktop mode's serving of the app and the removal of an earlier service worker. `tests/test_updates.py` is gone. That day: Python 318 passed, 12 skipped; Angular 114.

**Imports in the app are worked on from every page and shown live** (owner, 2026-12-24: adding a guild queued every log of it, and nothing could be seen moving). Hosted, a log is imported inside a request that asks the site to work on the queue (`POST /wcl/import/run`, `app/services/import_queue.py`), and jobs join the queue from anywhere: the Ingest page, adding a guild, auto-import, live mode. Before, only the Ingest page asked, and only for the jobs it had queued itself, so the logs of a guild just added waited for the minute trigger. Now `ImportQueueService` (`web/src/app/core/import-queue.service.ts`), started by the shell, reads the queue (`GET /wcl/import/status`) every 5 seconds on every page, sends a run request while there is something to import (one at a time, and none while Warcraft Logs said to wait), and collects the result once the queue stands still (`POST /wcl/import/finish`), as the server-rendered pages' `wcl-logs.js` did from its polls until 31 December 2026 (gone with those pages). Its signals feed two views: the Ingest link in the sidebar, with the number of logs still to come and, while they are imported, a small panel under it (how many are done out of how many, a bar, the log of the moment) that becomes a note when the run ends; and a panel at the top of the Ingest page listing the queue, the running log first. The pull counts on the difficulty buttons are loaded again when a run ends. Those requests are marked as background (`ApiService`, `background = true`), so they never light the shell's *Loading…* bar. A job is still a whole log, imported in one go deep in `app/services/ingestion.py`, so there is no step inside a log to show.

**Adding a guild imports nothing, a guild is added by a log or by its page, and queued imports can be cancelled** (owner, 2026-12-24). Before, `POST /guilds/add` queued up to 100 of the guild's logs in the pasted log's raid on its own (`_queue_tier`, `tier_reports`, both gone): that is how one guild's 38 logs came to be queued without anyone asking. The route's one field (`app/routers/guilds.py`) now takes either kind of address: a link to one of the guild's logs, as before, or the address of the guild's page on Warcraft Logs (`https://www.warcraftlogs.com/guild/id/<n>`, the address the Guilds page links to; `GUILD_URL_RE` and `guild_from_url` in `app/services/guild_logs.py`, `WCLClient.fetch_guild`: 1 point, under a second, checked against Warcraft Logs). The guild's name, server, region and id come from Warcraft Logs either way. A guild has no field there that lists its logs, so the log list stays the signed-in officer's own query. Nothing is queued: the officer picks the logs on the Ingest page, where the app opens after a new guild is added (`/live/#/ingest`; the welcome page lands there too). Cancelling: `POST /wcl/import/cancel` with a `code` (one log, of the `guild` named or the one shown), a `guild` alone (its queued logs) or nothing (every guild's) deletes the queued jobs (`ImportQueue.cancel`, on both queues); the log being imported at that moment finishes, since a log is imported in one go. The Ingest page's queue panel has *Cancel* on each waiting log and *Cancel all queued (n)*, which asks first. Measured the same day on Warcraft Logs' own counter (`rateLimitData.limitPerHour`, "the total amount of application points this API key can spend per hour", read with the site's key): the allowance is 1,000 points an hour, of which at most 250 database points (rankings, report filtering), not 3,600 as `data-rules.md` had it from the general default quoted in guides; a signed-in user's own small pool of user points may come on top for requests sent with that user's sign-in, by Warcraft Logs' docs (updated 2026-10-20), which was not measured. That night's imports ran at about 17–19 logs an hour before Warcraft Logs made the site wait. A read of a log's fight list, without the event tables, costs 1.00 point a log, read one by one (0.63 s each) or batched (0.15 s each).

**The Ingest page sorts the logs by what they hold, and imports them by two buttons** (owner, 2026-12-24: the difficulty check automatic on every load of the list, with no cap; a log with pulls of both kinds belongs to both buttons). `app/services/log_kinds.py` keeps what each log holds (`mythic`, `heroic`, `lower`; hosted in the settings store under `log-kinds:<guild>`, in memory on desktop, the newest 500): `POST /wcl/reports/check` reads the listed logs the site does not know yet, one Warcraft Logs request for up to 25 of them (`WCLClient.fetch_fight_difficulties`), and skips a log that is imported or has a job; an imported log is known from its stored pulls (`_stored_logs`, in the guild's own session, which sees both difficulties; lower pulls are not stored, so a log imported before that night may miss that part). `GET /wcl/reports` carries each log's `kinds`. The page says what each log holds under its title and has *Import Mythic logs (n)* (every log with a Mythic pull) and *Import Heroic logs (n)* (every log with a Heroic pull or one below it); each asks first with the count and a rough time (`roughMinutes`: about 3 minutes a log, and no faster than about 18 logs an hour, from that one night's run), and the queue panel says the page can be closed, since the imports go on while any page of the site is open. Whichever button queued a log, it is imported whole and every pull is stored and counted under its own difficulty (`app/difficulty.py`), so a Heroic fail is never a Mythic fail. Until 31 December 2026 the server-rendered pages' Ingest dropdown offered the same (`app/static/wcl-logs.js`, gone with those pages): each log's line said what it held, the two buttons sat above the list with *Select all new*, *Cancel all queued* and *Import selected*, a waiting log had its own *Cancel*, and while the queue worked a line said the page could be closed.

**The app sorts its tables by header, and has Copy page** (2026-12-25; the plan's Phase 4). The Dashboard already sorted by header; Mechanics (each boss card on its own, as the server-rendered page's tables did) and Defensives (both its tables) now do too, with the same `.rr-sort` button in every header (`rr-common.css`) and `web/src/app/shared/table-sort.ts` to compare by (`compareValues`: numbers by size, words alphabetically, what is missing as the least; `sizeOf`: "1.2M" as a number). A header clicked sorts least first and reverses when clicked again; on Mechanics the header wins over the mechanic chip's most-hits-first order, and a boss card stays open when one of its chips is clicked (before, the reading of the list that follows a chip closed every card). *Copy page* sits in the sidebar above the theme switch (`shell/copy-page.component.ts`, reading the page through `shared/copy-page.ts`): it copies what the page shows on screen, so every filter, sort and open boss card is followed, as evenly spaced text in code blocks for the officers' channel (the button) or as Markdown (the small link beside it). A copy starts with the site, the guild, the difficulty by name and the page, then the filter bar's picks and the time in Stockholm's time; each table is named by the title above it and the card it is in ("Ula'tek — Per raid night"); a cell's two lines ("2,935" over "3.7 / pull") are joined with a middle dot, a role icon stands for its name, and buttons are left out. The server-rendered pages' *Copy page* was another thing until 31 December 2026, gone with them: it copied a reference to a page for a feature request (`page-ref.js`).

**Mechanics leaves hits per pull blank under a minimum of pulls** (owner, 2026-12-25: any number, blank; the plan's critique asked for a minimum-pulls filter). The filter bar of that page has a *Min pulls* number field (`FilterBarComponent`, where a page passes `minPulls`): a raider in fewer pulls than it on a boss keeps the raw hits, "Hits / pull" shows a grey "—" ("Too few pulls to judge"), the per-pull figure beside the avoidable damage is left out, and each hit's per-pull tooltip says the same. 10 unless changed, the number the Dashboard's ranking needs of wipe pulls; 0 shows the rate for everyone. The page keeps it in its address (`?min_pulls=`) as its other filters, and a change of only that number doesn't read the list again. The server-rendered Mechanics page (until 31 December 2026) had no such filter. While it was built, a zero in a mechanic's column was found showing as "—" like "not counted for this role": it is the green 0 badge again, as it was on that page.

**Ingest shows Warcraft Logs' own count of the hour's points** (owner, 2026-12-25). `GET /wcl/points` asks `rateLimitData` (`limitPerHour`, `pointsSpentThisHour`, `pointsResetIn` in seconds) with the credentials the imports use, the officer's sign-in when there is one, and answers the limit, the points used and when they come back. The read is a request itself, so the site makes it at most once a minute, whoever asks; while Warcraft Logs said to wait, that time is the answer and nothing is asked. The app's Ingest page reads it when the page opens, when the list is refreshed and when a run of imports ends, and shows under its title "Warcraft Logs points: 78 of 1,000 used this hour · resets 01:30" (`pointsText` in `web/src/app/ingest/ingest.model.ts`; "none left this hour" while the site waits, "not known right now" when Warcraft Logs did not answer). Until 31 December 2026 the server-rendered pages' Ingest dropdown showed the same line under its header when it opened with the log list.

**Where the plan's five phases stand** (the owner's plan, `wow.md` beside the repo; the point figure in it, 3,600, was measured to be 1,000 for this site's key, see above): 1, ingestion into the database with death timestamps stored and the wipe limit applied when the pages ask (`app/services/ingestion.py`, `wcl.py`; Warcraft Logs' own `rateLimitData` is read before an Improve analysis and shown on Ingest, and the site waits when Warcraft Logs says so); 2, the rule engine (`app/mechanics.py`, `docs/data-rules.md`: hits by ability with application-gap rules, debuffs, phases by spell id, wipe triggers with their own attribution, deaths by the killing ability); 3, aggregation (`app/routers/mechanics.py`: the player-by-mechanic matrix with pulls attended, hits per pull, tanked pulls shown as —, filtered by tier, night, boss and wipe limit, and since 2026-12-25 a minimum of pulls under which hits per pull is left blank; fixtures in `tests/fixtures`); 4, the table pages, sorting and Copy page in the app; 5, the Warcraft Logs sign-in, and the log list on Ingest where the new logs are picked. The plan's rule-tester view is in the site since 2026-12-30 (the next paragraph); the dev scripts `boss_abilities.py`, `ability_patterns.py` and `wcltool.py events` still do the same outside it.

**The rule tester** (owner, 2026-12-25: finding a new boss's ids and patterns in the site, for points, is fine; it is done on non-raid days): the app's `/live/#/rule-tester`, for admins (its answers under `/api/rule-tester/` are admin-only too: `app/routers/rule_tester.py`, `docs/api/rule-tester.md`). An admin pastes the address of a report (`#fight=` opens on that pull) and picks one of its pulls, listed as an import would take them (Heroic and Mythic boss pulls, ignored bosses left out). An imported pull comes from the guild's own rows, in a session that sees every difficulty (`session_for`, never a page's `get_db`): when the pull counts as lost and why; the hits the Mechanics page counts in it, player by rule, by the same function as that page (`hits_in_pulls`, `app/mechanics.py`) and with its columns; the deaths; the boss's rules in the words of their definitions; and every record the site holds of the pull with the rule's verdict: counted, joined into the hit before it (of the same instant, or within a rule's `application_gap_ms`), or left out and by which rule (taken off the pull by hand, after the pull was lost, the planned soak, not among the first players hit, a collision's raw record, a wipe trigger's blame column, a key no rule has any more; and a rule's own conditions: marked or unmarked for it, beside the player's own hit of another column, or not in the wake of the debuff it waits for). The verdicts come from the engine's own functions (`counted_events`, `pull_rules`, `one_hit_per_collision`), so the page says why the Mechanics page counts what it counts; nothing is written to the database but the kept reads below (`app/services/rule_tester.py`). The wipe limit of the filter bar applies, and the page reads the pull again when it changes. Any pull, imported or not, can also be read straight from Warcraft Logs with the site's key (*Read this pull from Warcraft Logs*): the damage the players took, the debuffs applied to them and the deaths (read whole since 2026-12-31: Warcraft Logs cuts an unfiltered read of a long pull after one page of 10,000 events and answers the next page all but empty — seen on a 14 Oct pull, 10,003 events and none of Malacrass's damage — so each of the two big reads is bounded by the pull's own times, and a window whose page comes back full is read again as its two halves, `WCLClient._whole_events`), kept in the guild's database (`tester_pulls`, one row per report code and pull, migration 021) until an admin removes it from the page, so opening the pull again asks Warcraft Logs for nothing (owner, 2026-12-30); *Read again* asks anew and replaces it, and the page lists every kept read, newest first, with *Open* and *Remove*. The page lists every ability by id with what cast it (the boss, players, other NPCs) and the rule that tracks it, and one ability's records one by one with what the counting does with each (the limit-th death, a rule's ticks and first players, records of the same instant joined). The roles played, the wipe triggers and soaks are judged on imported pulls only, and the page says so. Reading costs points (the report and the pull's events, in pages). Warcraft Logs' refusals reach the page as one sentence; a rate limit says when it lets requests through again, in Stockholm's clock. Tests: `web/src/app/rule-tester/rule-tester.page.spec.ts` and `tests/test_rule_tester.py`.

**The app looks like the server-rendered pages** (owner, 2026-12-24: its sidebar and the Officers page's buttons had been built as an approximation and were found to differ; those pages were removed on 31 December 2026, and what the app took from them is the reference now): `web/src/styles.css` holds `theme.css`'s palette, value for value (light and dark), under the app's variable names; the shell (`web/src/app/shell/`) ports the old pages' sidebar rules (in `theme.css` until that day) and `base.html`'s markup (gone with those pages), with Bootstrap's small buttons reproduced by hand (the app loads no Bootstrap, and the shell sets `box-sizing: border-box` on its own elements, as Bootstrap does for every element on those pages); `.rr-btn` and its `--ghost` / `--danger` kinds in `rr-common.css` reproduce those pages' `btn-sm` buttons; page titles use their title font. Checked in a browser against a server-rendered page, value for value, in both themes. The body text is 16px (owner, 2026-12-24); the pages the server still renders (sign-in, setup, welcome, the password change) got the same 16px on 31 December 2026, where they had the old pages' 0.9rem (owner), and the cookie dialog's text with them (`app/static/cookie-consent.js`, 1rem where it took nine tenths of the page). `app/static/theme.css` is the palette and what those pages and the dialog's script read, nothing more: on 31 December 2026 its variables without a reader and its rules for the old pages' selects, `.card` and `.btn-secondary` went, with every element of the five pages compared before and after, in both themes (no difference). Aligned since, piece by piece against those pages in the browser (owner, 2026-12-24: align the rest): the filter bar sits at the right of the page header on Dashboard, Bosses, Mechanics and Defensives, with Bootstrap's form-select shape and caret; the current tier is starred and the empty night option reads *All raid nights*, as there. It carries those pages' fourth select, *Wipe at* (1 to 5 deaths): the pick is kept in the session cookie `rr_deaths` that the server reads on every request (`app/death_limit.py`), as the old pages' `filters-nav.js` did, and the page loads its data again. Tables sit in the same card, with a band behind the header and the cells centred on their row; where those pages gave a table `table-hover`, the row under the mouse is lit (`rr-table--hover`). Stat tiles carry the coloured bar; badges, chips, role icons, text fields, alerts, the empty state and raider names (with the class-colour dot) are theirs. The raider page's header, tabs, tier filter and parse chips, the boss cards on Bosses and Mechanics, and the Defensives buttons are theirs too. Its filter bar is the shared one since the same day (owner: the Boss and Raid night filters like the old page): the night and the boss narrow every tab the server-rendered page narrows, by its rules and in the page itself (`?night=&boss=` in the address; a boss's numbers for a night come from its `night_*` counts; a tab with nothing left says so), and the rate in its boss table is the old page's badge with the raid average beside it. One rule for the app's own styles: a component's `styles` cannot look at the theme attribute on `<html>` (Angular keeps them inside the component, so `[data-bs-theme='dark'] …` there never applies). Colours that differ per theme are variables in `web/src/styles.css` (`--rr-role-*`, `--rr-parse-*`) that components read, and the sidebar's moon-and-sun rules live in `rr-common.css`.

**Dark is the default theme, on both interfaces** (owner, 2026-12-24). The choice is kept in the browser's local storage under `rr-theme-v2` (`web/src/index.html`, `app/templates/_theme_head.html`, `web/src/app/core/theme.service.ts`; the old pages' `ui.js` read it too until 31 December 2026). The key is a new one: a choice saved before that day was made with light as the default and does not carry over, so everyone sees dark once and can switch to light, which then sticks. The switch is an iOS-style toggle at the bottom of the sidebar, right above who is signed in (`.rr-switch`, in `shell.component.css`; `theme.css` had it too until 31 December 2026, for the old pages' sidebar), on in the dark theme; its off state carries a 3:1 outline, and the moon-and-sun nav link is gone. Three more of the owner's calls that day: the Defensives buttons read *Defensives* and *HP pots/Healthstones* (they read *Check defensives* and *Check HP pots*); the guild names on the app's Guilds page link to the guild's page on Warcraft Logs (`https://www.warcraftlogs.com/guild/id/<wcl_id>`, the id stored when a guild is added and sent as `guilds[].wcl_id` by `GET /api/context`); and picking a guild or a difficulty in the app's sidebar loads the page again (the address keeps the page and its filters; a raider's page opens the Dashboard), as the server-rendered pages did, because every page loads its data once.

**Edges and outlines stand at WCAG's 3:1** (WCAG 2.2 AA, 1.4.11 Non-text Contrast; owner, 2026-12-24, shown three pages side by side — the edges as they were, fields and focus ring as WCAG asks, and the same with card and table edges too — and choosing the third; the preview pages and their captures left the repository on 31 December 2026). On both interfaces and in both themes, the outline of a field, the focus ring and the edge of a card, table, menu or modal reach 3:1 against what surrounds them. The app: `--rr-input-border` (`#43556b` in the light theme, `#7c7568` in the dark one) and `--rr-edge` (`#43556b`, `#757066`), which the shell puts in place of `--rr-border` and `--rr-table-border` inside the page (`shell.component.css`, `.rr-main`). The server-rendered pages: `--rr-input-edge` and `--rr-edge` in `theme.css`, with Bootstrap's own borders taking the first. The focus ring is two pixels of the accent after a two-pixel gap in the field's colour, in place of the pale glow. What stays quiet on purpose: the sidebar's own lines, the dividers inside a modal, and a chart's grid (`--rr-line`). The middle page, fields and focus ring only with the cards as they were, was the other option and stays on record: the same values with `--rr-edge` left at the old `--rr-border`.

**Text meets WCAG AA contrast** (owner, 2026-12-24: an officer's friend found the site hard to read): every colour that text is written in reaches at least 4.5:1 on each surface it sits on, in both themes, on the app and on the server-rendered pages alike, the darkest stop of the page background included. `theme.css` and `web/src/styles.css` hold the same values under their two sets of names: the muted ink is `#2a3542` in the light theme (`--rr-muted`, `--rr-ink-soft`; 5:1 on the background, 8:1 on cards) and `#b3aa95` in the dark one; links take `--rr-link` (`#232a85` in the light theme, `#9aa4ff` in the dark one) beside the accent, which stays for bars and the active page's marker, and is `#4752c4` in the light theme where it marks a state (the focus ring, the active tab, the switch): 3.6:1 and more on cards, fields and the sidebar, where `#5865f2` did not reach 3:1; success, warning and danger are written in ink shades (`--rr-success-ink`, `--rr-warning-ink`, `--rr-danger-ink`: `#0e4d26`, `#6a4700`, `#8a171d` in the light theme) on their soft tints, the vivid fills staying for bars, dots and outlines, except the success badge in the light theme, which is solid: white on `#1b7a44` (5.35:1), by the owner's choice (2026-12-24: the pale tint was hard on his eyes), with a fine outline of its own since the ink tables came (the same day), so it keeps its shape on them; the dark theme keeps the tint; filled buttons take `--rr-accent-fill`, which the dark theme keeps at the light theme's `#5865f2` because white does not read on `#7c86ff`. Class colours are the game's own, exact, in both themes (owner, 2026-12-24, later the same day: the exact class colours, no darkened ones anywhere; `RAID_CLASS_COLORS`, warcraft.wiki.gg/wiki/Class_colors), so a name in a pale class colour does not reach 4.5:1 on the dark theme's cards or the light theme's ink and the audit lists it: that is the owner's choice. There is no exception: the Priest's exact colour, white, shows as it is (owner, later that day, on choosing the light theme below: solve it by the palette, the class colours 1:1). The parse colours are Warcraft Logs' own, exact, in both themes as well (owner, the same day), so a chip in a pale band does not reach 4.5:1 on the dark theme's cards either: the owner's choice. Kept for reference, in case they are wanted again (the parse sets are also in the comments above their two definitions): the parse bands darkened for khaki (`#a8801a`, `#c2407f`, `#d96a00`, `#8a2be2`, `#0060d0`, `#1a8a1a`, `#8a8170`: gold, pink, orange, purple, blue, green, grey) and darkened to 4.5:1 (`#7d5f0e`, `#a32f68`, `#9e4d00`, `#8a2be2`, `#0060d0`, `#167016`, `#655e51`); the class colours as the light theme had them for khaki before any of this (Druid `#e06700`, Hunter `#5f8a24`, Mage `#1488ad`, Monk `#00915a`, Paladin `#d1508c`, Rogue `#9a8600`, Shaman `#0062c4`, Warlock `#6466d8`, Warrior `#9c6d3f`, Evoker `#23705f`), and the eight darkened and four lifted for 4.5:1 (light: Druid `#a04c00`, Hunter `#45691b`, Mage `#0e6484`, Monk `#006e45`, Paladin `#a2356d`, Rogue `#756600`, Warlock `#5153c2`, Warrior `#7b5530`; dark: Death Knight `#ff5c75`, Demon Hunter `#dd6ff7`, Evoker `#44b499`, Shaman `#55a2ff`). Nothing that carries text is faded: the pull count in the difficulty buttons and the sort arrows take their element's own colour (the old pages' page-reference helper did too, until 31 December 2026). The hint inside an empty field is text too: it is the muted brown on both interfaces (the app's `.rr-input::placeholder` in `rr-common.css`, the server-rendered pages through `--bs-secondary-color`; the browser's own grey for it, which the app had, is 4.24:1 in the light theme and 3.22:1 in the dark one). A new colour is checked with `scripts/dev/contrast_audit.js`: pasted into the browser console on a page, it lists every text under 4.5:1, field hints included (a field has to be on screen for its hint to be measured).

**The light theme is Mist, with ink tables** (owner, 2026-12-24, choosing from four light palettes previewed as pages — Mist, the darkest of them — and then from five inks for their tables, Mist's the second-lightest). No light page on its own can show all thirteen class colours (white, pale yellow and spring green vanish on light grounds; the Death Knight's red, the Demon Hunter's purple and the Shaman's blue on dark ones), so the page stays light and every table is the ink: a table stands out less on this darker page than on a bright one, and all thirteen show on it, the weakest being the Death Knight's red at 2.4:1. The page is a blue-grey gradient (`#a3b5c9` to `#99adc3`, darkest stop `#92a6bd`), the cards `#c6d1de`, the fields `#bcc8d6`, the text slate `#101821`. Every table and the raider's header are the ink `#232b37` (`rr-common.css`, "Ink tables and the ink header"; `theme.css` carried the same rules for the old pages until 31 December 2026), and inside them the palette's variables take the dark theme's values, so text, links, badges and role icons read as on the dark cards; the soft badges take the dark theme's tints there, the solid green success badge keeps its own with its outline, and the raider's tiles are lighter panels of the ink. A class-coloured name therefore never stands on a light surface in the light theme: keep it that way, for that is what lets the class colours be exact everywhere. Other values of this palette, each checked with `scripts/dev/contrast_audit.js`: the ink shades and alerts as under "Text meets WCAG AA contrast" above (the light theme's alerts are opaque tints, `#a9c8c6`, `#d8ccb4`, `#cdbcc3`, `#c8cdea`, because a see-through tint would be the page itself, too dark for the ink shades); chips read from `--rr-chip-bg` (which `rr-common.css` sets inside the ink) and the quiet buttons from `--rr-btn-bg` and `--rr-btn-bg-hover`, so an ink surface can change them; the hidden-raiders table is not dimmed in either theme, since dimming would dim the class colours; the chart's dots and its intermission band are each theme's own (`--rr-chart-pull`, `--rr-chart-kill`, `--rr-chart-intermission`, the next paragraph); the cookie dialog reads the theme's variables instead of fixed cream. The previews and what they measured are in the two prototypes and in the commit of that day; the lighter inks fade the dark class colours (at "mid" the Death Knight is 1.7:1), which is why the ink stays where it does.

**The whole site audited against the theme** (owner, 2026-12-25: on the app's Improve tab "the cards didn't get the darker colour"). `scripts/dev/theme_audit.js`, pasted into the browser console as `contrast_audit.js` is, on every page and tab of both interfaces and in both themes, with the boss cards, the detail rows and the menus opened, lists what is off the theme: text under AA, field hints included; in the light theme a class-coloured or parse-coloured name that does not stand on the ink and a table that is not the ink; a card, table, menu or field whose outline is under 3:1 against what is behind it, and a field's outline under 3:1 against the field; a header cell with no band; and last the page's surfaces, to be read once against the palette. Run that way over everything (the hosted pages with the guild's own data, read-only; the pages a non-admin cannot reach and the sign-in pages on a local server), it found, and that day fixed:

- **The app's Improve result** (until 31 December 2026 the server-rendered `_improve.html`; since then the Angular component in `web/src/app/raider/improve/`, whose tables are the app's own `.rr-table-wrap` and need no rule to paint them. Of the old fragment, `rr-common.css`): its tables carry Bootstrap's `.table-responsive`, and the ink rule changed their variables but nothing painted them, so in Mist they stood transparent on the light card around them, the ink's light text at 1.3:1. They now have the box of every other table of the app (`.rr-table-wrap`), a band behind the header, and the app's table links: a link in the result has no class of its own and took the browser's default blue. The tick that says an effect is worn is written in the success ink shade, as text is, not the vivid green (2.8:1 on the light card).
- **The Bosses page's "+ Blame" row**: the field colour under the ink's light text on an ink table; now the darker panel of the ink the raider page's detail rows use (`--rr-detail-bg`).
- **The chart in the dark theme**: the app's slate pulls and grey intermission band vanished on the dark card, where the server-rendered pages' are khaki and light. Both read `--rr-chart-*` now: slate `#2c3a4a`, dark green `#14663a` and a grey band on the light card; khaki `#c9a66b`, the success green `#4cc27b` and a light band on the dark one (the server-rendered pages' kills were the dark green in the dark theme too, 2.2:1).
- **The cookie dialog on the app**: cream in both themes, for it read the server-rendered pages' variables (`--rr-bg-strong`, `--rr-text`) and the app names them otherwise. It is a card of the theme on both now, the Dashboard's cards its reference (owner, the same day): `--rr-surface` and `--rr-card-bg` for its ground, each the other's fallback, `--rr-text` and `--rr-ink` for its ink.
- **Phones**: the app's menu button and the drawer's close button carry a field's outline (`--rr-input-border`), as on the server-rendered pages; with the bar's quiet line they were 1.4:1 in both themes.
- **Bootstrap's coloured text on the server-rendered pages**: `.text-success`, `.text-danger`, `.text-warning` and `.text-primary` were Bootstrap's own green, red and blue (3.3:1 at most on the cards and menus of either theme; the error messages, the "Signed in to Warcraft Logs" line, the Improve result's tick, the pick helper's status). They take the palette's ink shades; the blue takes the link's. The `text-bg-primary` and `text-bg-warning` badges (the Officers page) were Bootstrap's too.
- **The guild menu**: its header took Bootstrap's grey (3.4:1 in the light theme, 2.9:1 in the dark one) and is the muted ink; its chosen guild was filled with the accent, so in the dark theme its name was white on `#7c86ff` (3.1:1) and the realm under it muted on the fill (1.9:1): it is filled like a primary button (`--rr-accent-fill`) and what stands under the name reads in white.
- **A field inside an ink table**, on both interfaces: its outline was white at 32% (2.8:1 at most against the ink) and is 46%, 3:1 and more against the ink, a detail panel and the field itself.

Also that day: the server-rendered pages' `<html>` says `data-bs-theme="dark"`, as the Angular index does, for where the script in `<head>` cannot run. Left as they stand: an alert keeps the tint of its hue as its border on both interfaces (the owner's edge decision was made over cards, tables and fields); the raider's tiles are lighter panels of the ink; a class colour on the dark theme's cards is the owner's choice (the Death Knight's red is 2.5:1 there). The Update button that stood inside the Improve result did nothing in the app, where the button above it was the one that ran; the tab's component has none (31 December 2026), so the one above the result runs the analysis.

**Cookies** (2026-12-24): the site uses only necessary cookies — the officer and Warcraft Logs sign-ins, the guild/difficulty choice, the wipe limit and the consent choice itself. `app/static/cookie-consent.js` shows a one-time dialog on every page (server-rendered and Angular) until the visitor accepts or chooses only necessary cookies; the choice is kept in `localStorage` and `rr_cookie_consent`.

**Improve analyses, hosted** (2026-12-23): no thread there, so an analysis runs inside the request that asks
for it (`ImproveQueue.run_if_free`, one at a time on all servers under a lock of the database), and the
request takes as long as the analysis. Its progress messages are its heartbeat: one silent for
`LEASE_S` (420 s) was cut off with its request, is marked failed with "Try again", and the retry resumes on
what the analysis had fetched (the WCL cache). While another analysis runs, the tab is told when to start
the waiting one (`start` in the state it reads). An analysis doesn't wait for imports there.

Mechanic kinds: `damage` (hits, from mechanic_events), `debuff` (applications, from mechanic_events), `death` (deaths whose killing blow was the ability — from the deaths table, so first 2 per pull, wipe-wipe excluded). Roles are judged per pull (`fight_players.role`), so e.g. tank exclusions follow whoever tanked that pull.

IDs were identified from our own logs (phase timing + targets):
- **The Coiled Altar:** Axegrinder 1285017, Sever (P1) 1299684, Gravebound *deaths* 1297906 + 1308330, Malevolent Resonance debuff 1310744, Blighted Sever (P3) 1307292, Noxious Ground 1283290 (Fangs' poison puddles: ticks only, each tick a hit), Soul Sever 1286620 (P2 frontal; its DoT 1312630 isn't counted). WCL numbers the final phase "4" because the ~38 s intermission is phase 3. **Wipe trigger "Orbs blew up"**: a raid-wide Venom Rupture 1299838 wave that no Sever, phase change or the 172 s Stage One time limit explains loses the pull; 9.8–10.5 s after a Sever = a purple the Sever missed (blames the purple carrier the Sever hit), a green carrier picking up a purple = a touch (blames them), a Toxic Deluge 1299960 cast with the wave = purples left on the ground (nobody), a carrier within a purple's blast range (8 yd, 6 yd from the 2026-10-13 hotfix) of another orb = near (blames them; orbs on the ground also from their Coalesced Venom 1282408 pulses; orb and player positions and the pulses fetched only for pulls lost to orbs, ~2 WCL points each), else cause unknown (rules in `docs/data-rules.md`). Its Mechanics column *Orbs blew up* counts the players blamed. **Gloombomb** (owner, 2026-12-31; two columns, set right the same day on the owner's word): the mark 1310881 (3–4 players a wave) and Gravebound 1286837, which each marked player gets 5 s later (4.9–5.2 s in every stored wave) and so does anyone within 15 yd. *Gloombomb (AoE)*: Gravebound on a player who wasn't marked in the 8 s before (`unless_marked`), any role (tanks counted: owner), only 4.5 to 5.5 s after a mark landed on anyone in the pull (`wave`), and never beside the player's own Soul Sever hit (`not_with`, half a second either way): Soul Sever is its own column (owner). The marks are stored under this column so both rules can see them, and a mark never counts. *Gloombomb (death)*: a death whose killing blow is Gloombomb 1310883, only for a player marked in the 15 s before (`after_marked`; any role). *Gravebound (deaths)* (the rule of 2026-10-23, any role since 2026-12-31: owner): a death whose killing blow is Gravebound, 1297906 or 1308330 (both are named Gravebound in the logs; the first kills about 11 s after the debuff landed, the second 3 to 6 s after): the ghosts Gravebound spawned weren't walked into, whichever put it on the player — a Gloombomb's mark or blast, Soul Sever, or stage three's Blighted Sever. Why the two new conditions: Gravebound has three origins and a stored record keeps no caster. Soul Sever's hit (1286620) lands it in the same millisecond (373 stored pairs) or up to 100 ms after it (89). Stage three's Blighted Sever (Zul'jan) lands it together with a debuff of its own, 1307403, which isn't stored, at any time relative to the marks (239 stored, 192 on tanks); its damage id 1307292 almost never appears in the logs, so *Sever (P3)* shows 5 hits for the whole tier against those 239 (open, to settle with the owner). Over the ten logs the guild held with these records, the blast column on the Mechanics page went from 127 (112 bystanders and 15 hits of the two frontals on damage dealers) to 132, and Gravebound deaths from 36 to 47, the 11 more being tanks'. The two September logs (20 and 24 Sep), imported again the same day because they predated the marks and Gravebound being stored, add 19 blast hits from 24 Sep (20 Sep stopped in stage one): 151 in all, 87 damage dealers, 41 healers, 23 tanks. Evidence: the 1 Dec kill, five waves of 4 marks and 4 Gravebound and one of 4 and 6; 19 Nov #15, 14 for 4 marks. Coalesced Venom 1282408 hits all twenty players identically (354 times each in one pull): the fight's raid-wide damage, not tracked (owner 2026-12-31). **Wipe trigger "Eternal Nightfall went off"** (owner 2026-12-31): Malacrass (NPC 259854) finishing his first Eternal Nightfall 1286918 loses the pull from that moment; nobody is blamed by the log, since breaking the Veil of Twilight and kicking is the raid's job, and the pull says why. When it finished (26 Nov #47 and #50) the deaths were credited to it and it left no damage records. The ten listed logs that hold the boss's pulls (every night from 27 Sep on) were imported again on 2026-12-31: 127 blast hits and 9 marked players who died from the blast in all, and four pulls lost to the trigger (1 Oct #22, 11 Oct #14, 12 Oct #24, 26 Nov #4, as the Bosses page numbers pulls). The nights of 20 and 24 Sep are not among the logs the site lists, so their pulls carry none of the three.
- **Sszorak:** Tempest 1287083 — the debuff landing plus the tornado's direct hit (`skip_ticks`: not its 1 s damage ticks over ~5 s). Counted like every other damage mechanic since 2026-10-23 (owner's call): a 2nd tornado on someone already debuffed (WCL logs a stack) and immune/shielded 0-damage hits count too. Caustic Claws 1305998 (venom landing), Caustic Residue 1296667 (its puddles: each tick a hit), Ravage 1277101 (tank frontal — anyone else in the cone).
- **Ula'tek:** Caustic Waves 1292403 (damage) — **every hit, egg or not** (owner 2026-10-26). A wave that hatched an egg also counts under *egg hatched*, but a player's total (and damage total, hits/pull) counts it once (`same_as`). *Outside Fester Burst* = the Blightscale Wretch's Fester Burst 1310763 **ticks only** (`ticks_only`, WCL `tick: true`): the impact hits everyone, then players >10 yd from the Wretch take 12 s of ticks — one fail per time the player got it (owner, 2026-12-20): its ticks are one application (`application_gap_ms`, 10 s; measured on 16,320 stored ticks: 0.5–1.5 s apart inside one application, two applications never under 21 s apart), however many landed before a death or an immunity. Confirmed with cast positions (tick-takers ~28 yd from the Wretch, others ~8 yd). Mephitic Thrash 1296301 (the tail swipe) hits ~the whole raid every time, so it isn't tracked. *Noxious Splash / egg hatched*: **on a pull lost to a viper, exactly the players blamed for it** (*Wipes caused*, by hand too, tanks included; owner 2026-10-27, `counted_events`: the same on every page). On other pulls: every **hit by Noxious Splash** 1307635 — its debuff (your egg cracked) or its direct damage (a neighbour's egg cracked next to you), not its damage-over-time ticks (`skip_ticks`) — plus **Caustic Waves** 1292403 hitting someone carrying Noxious Shell 1307612 (`carrier-hit`; verified: every such hit hatched the egg). Like all mechanics, nothing after the pull's 2nd death. **Per pull only the first 2 players hit by Noxious Splash and the first player whose egg Caustic Waves hatched count** (`first_players`), each for their first hit — a cracked egg wipes the pull, so later ones aren't held against anyone. Players splashed at the same ms keep WCL's event order. **The soak doesn't count** (`soak`): Gore Rattle's slam breaks the eggs on purpose, twice ~3.6 s apart; its time is stored per pull from the Spectral Coils cast 1299010 (`fights.soak_times`), and Noxious Splash from 2.5 s before to 0.5 s after a slam isn't counted (nor does it take a first-2 place). The log's cast trails the on-screen hit by up to ~2 s (checked against a VOD). When 2+ players are splashed at once the detail says "collided with …". Matches WCL's Noxious Splash hit count per player (e.g. Oswin 9 distinct Splash moments). Every egg end applies Rancid Yolk 1312150, hatched by a hit or not (checked 2026-10-24), so it doesn't say whether the egg ended well. *Falling Debris* 1286885 (damage): avoidable rocks ~150–170 s into the pull, one player per impact, no ticks. *Virulent Spit* 1302982: P2 swirlies.
- **Added 2026-10-23 from a tier review** (guides + our logs; each hits 1–2 players at a time, so someone stood in it): **The Twin Fangs** Sanguine Storm 1306876, Vile Flood 1294605 · **Vashnik** Plague Wave 1295798, Stygian Burst 1302489, Umbral Ejection 1286737 · **The Lost Explorers** Evil Eyes 1292764, Throw Junk 1291935 + 1306127, Blast Wave 1305844 · **Entombed Sentinels** Living Venom 1284209 · **Nek'zali** Soul Transfer 1295085. Nymrissa and Kith'ix aren't imported at all (`IGNORED_BOSSES`; owner: not prog bosses). Candidates still to look at (need a rule first): Sszorak Virulence burst, Twin Fangs Corrosive Spit / Stir the Depths, Lost Explorers Fire/Frost Patch, Sentinels Protovenom / Toxic Droplets. The Coiled Altar's three are settled (2026-12-31): Gloombomb in two columns, Coalesced Venom not tracked and Eternal Nightfall a wipe trigger (the boss's entry above). The owner closed the old raid's rules the same day (“the season is over”); the next raid, The Worldcore, has its prep in `docs/the-worldcore.md` (the game's own ability list per boss; its boss order is in `RAID_ORDER`).

### Import speed

- Independent WCL queries (deaths, casts, heals, buffs) run concurrently; every events query (deaths, casts, heals, buffs, mechanics, last hits, roles) is asked **one fight at a time** — a query over several fights can stop paginating at a fight boundary (it did: until 2026-10-24 the all-fights Healing query left 1,378 self-healing defensives without a heal amount). At most 6 requests are in flight (`MAX_CONCURRENT_REQUESTS`); 429/5xx responses are retried.
- Those per-fight queries are **batched**: up to 10 go in one request as GraphQL aliases (`BATCH_SIZE`, `_batch_query` in `wcl.py`), each still exactly the single-fight query. WCL charges at least 1 point per request, so light queries get much cheaper (6 fights' deaths: 1.35 points instead of 6); heavy ones cost about the same. Each answer is cached under its own single-query key, so the cache stays per fight and per query.
- Pots and the heal part of defensives come from **one** Healing query (both ID lists), split by ability.
- Raw WCL responses are cached in `%LOCALAPPDATA%\RaidReviewLocal\wcl_cache.db` (disposable — delete any time). Report metadata is always fetched fresh; if the report's `endTime` changed (live logging), its cached responses are dropped.
- Measured on a 52-pull night (2026-10-20): old sequential code 32.6 s / ~146 WCL points → 13.8 s / ~186 points first import, **0.5 s / ~3 points re-import**. Ingested rows were verified identical to the old code's.
- Measured 2026-10-24 (all 19 reports, 523 pulls, empty cache): ~5,130 requests before batching → **797 requests, ~2,190 points**; a 16-pull night 142 requests / ~175 points → 28 requests / ~95 points. Every stored row identical to the old code's except the filled-in heal amounts above.

### Development

Run the server with auto-reload and use a normal browser: `/live/` serves the Angular app (build it first, `cd web; npm run build`, or `npm run watch` in a second terminal while iterating; without a build `/live/` shows a page saying so), and the server-rendered way-in pages are templates that reload by themselves:

```powershell
uv run uvicorn app.main:app --reload --port 8000
```

Dev scripts (`scripts/dev/`, run from the repo root with `.venv\Scripts\python.exe`):

| Script | Use |
|---|---|
| `journal_abilities.py` | A raid's abilities from the game's own Dungeon Journal, in the journal's order: the prep of a new tier (it writes the list in `docs/the-worldcore.md`). |
| `reimport_all.py` | Back up (keep newest only), then re-import every report (after ingestion/mechanic changes). Mostly cached → ~1 min. Every guild, one after another (`--guild <id>`: one). |
| `backup_db.py` | Back up each guild's DB to `backup-<guild>-<time>`; deletes that guild's older backups. `--guild <id>`: one. |
| `death_audit.py` | Stored deaths vs WCL's own death events. Must print `pulls_ok == pulls` (per guild; exit 1 otherwise). |
| `boss_abilities.py "<boss>"` | Every ability that damaged/debuffed players on a boss (find IDs). In the site: the rule tester's read of a pull from Warcraft Logs. |
| `ability_patterns.py "<boss>" damage\|debuff <ids…>` | Players per instant, tick gaps, timing — tells mechanics apart. In the site: the rule tester's records of one ability. |
| `site_busy.py` | Read-only: is anything importing or being analysed on the hosted site? Prints `BUSY <n>` and `PULLS <n>`; `scripts/deploy-hosted.ps1` runs it. |
| `validate.py` | The data check: pulls, deaths, wipe timing, mechanic hits vs WCL raw events and the data rules, per-night outliers. Read-only, ~40 WCL points. `--boss`, `--night`, `--no-wcl`, `-v`. Every guild by default, a block each and a `Guilds:` line; exit 1 if any guild has a FAIL; `--guild <id>`: one. (Its page checks, and `check_mechanics.py`, went with the server-rendered pages on 31 December 2026.) |
| `screenshot.py <url> <out.png> [js]` | Capture a page in the real WebView2 engine. |
| `wcltool.py points\|fights\|events` | WCL probes: points spent, a boss's latest pulls, one fight's events; importable helpers (`client`, `measure`, `events`). |
| `improve_run.py <raider> "<boss>"` | Run the Improve analysis and print a compact summary (+ WCL points spent); `--json` keeps the full result. |

---

## Portable app (packaging)

`scripts\build-portable.ps1` builds the Angular app first, every time (it needs Node.js: `npm install` only when
`web\node_modules` is missing, then `npm run build`; `-SkipWebBuild` uses the build already in `web\dist`; without
npm it says so clearly and stops, unless `web\dist` holds a build), then `dist\RaidReview-<version>.zip` (version
from `pyproject.toml`). PyInstaller (`packaging\raid-review.spec`, one folder, no console) bundles
`packaging\raid_review.py` with `app/templates`, `app/static`, `web/dist/raid-review-web/browser` (the Angular app,
served at `/live/` in the bundle as on the hosted site), `alembic.ini` and the migrations as data files next to the
code, so `APP_DIR` / `PROJECT_DIR` work as in a checkout. `raid_review.py` imports `app.main` because uvicorn loads it by name. The zip holds one `Raid Review` folder
(the bundle + LICENSE.txt); nothing is installed. `app/desktop.py` checks at start that the app is built
(`web/dist/raid-review-web/browser/index.html`) and says how to build it when it is not, and for the WebView2 runtime
(registry `pv`, as Microsoft documents) and offers the download page when it's missing. The desktop mode keeps no
service worker: the app, marked as shown in the window, registers none and removes one that an earlier build left
(`/live/ngsw-worker.js` answers a script that removes itself too), so the window's stored cache never shadows a
rebuilt bundled app.
Releases 0.1.0 and 0.1.1 shipped an Inno Setup installer instead; it used the same data folder.

- **Data folder:** the portable (frozen) app uses `%LOCALAPPDATA%\RaidReview`; run from source it's
  `%LOCALAPPDATA%\RaidReviewLocal` (`app/config.py`), so the two never share data. `RAIDREVIEW_DATA_DIR` overrides
  both. The paths in these notes are the source copy's.
- **Trying a build without touching a running copy:** set `RAIDREVIEW_DATA_DIR` to a scratch folder and `PORT` to
  another port (e.g. 47821) before starting `dist\RaidReview\Raid Review.exe`. WCL sign-in needs the real port.
- The version lives in `app/__init__.py` and `pyproject.toml`. The portable app has no update notice: the old one
  (`app/services/updates.py`, which pointed at the upstream project's releases and showed *Update available* in the
  sidebar) was removed on 31 December 2026 with its tests.
- The exe is not code-signed: SmartScreen warns on first run (the fork ships no builds; the upstream README says how to continue).

## Migrations

Chain: `001` (baseline) … `021`; new ids continue `0NN`.

New migration after changing `app/models.py`:

```powershell
uv run alembic revision --autogenerate --rev-id 0NN -m "describe change"
```

`render_as_batch=True` is on, so column changes work on SQLite. The app applies pending migrations on launch.

---

## Tests

```powershell
uv run pytest -v
cd web; ng test --watch=false        # the Angular app's own
```

Uses in-memory SQLite and mocks the WCL API — no credentials needed. On 31 December 2026 the Python suite stood at 318 passed and 12 skipped, the Angular one at 147 passed; on 1 January 2027, 319 passed and 12 skipped, and 150 passed; the tests that read a removed server-rendered page were moved to the app's JSON endpoints with the same values, or deleted with the test that covers them named (see **The server-rendered pages are gone** above).

---

## Route inventory

The pages are the Angular app at `/live/` (hash routes: `#/dashboard`, `#/ingest`, `#/guilds`, `#/tiers`, `#/bosses`, `#/mechanics`, `#/defensives`, `#/raiders/{id}`, `#/officers`, `#/rule-tester`, `#/watcher`; `app/main.py` serves its built files). The server renders only the way in (`/welcome`, `/auth/login`, `/auth/setup`, `/auth/password`); the HTML pages it rendered until 31 December 2026 (`/dashboard`, `/dashboard/stats`, `/bosses`, `/mechanics`, `/raiders/{id}`, `/raiders/{id}/delete`, `/tools`, `/tiers`, `/officers` and its form routes) answer 404. Their `/api/...` data endpoints did not change, and the form routes the app kept answer small JSON.

| Router | Endpoints |
|---|---|
| `dashboard.py` | `GET /` (a redirect to `home_path()`: the app at `/live/`, the welcome page while no guild is tracked), `GET /api/dashboard` (the app's Dashboard), `POST /tiers/{id}/set-current` (`{"ok": true, "name": ...}`; 404 for an unknown id) |
| `bosses.py` | `GET /api/bosses` — progression + wipe analysis; blame: `GET /bosses/blame/candidates`, `POST /bosses/blame`, `POST /bosses/blame/remove` |
| `tools.py` | `GET /api/tools` (`?filter=defensives\|hp_pots\|utility`) — the Defensives page (utility = interrupts & dispels) |
| `mechanics.py` | `GET /api/mechanics` — boss mechanics |
| `raiders.py` | `GET /api/raiders/{id}`, `POST /raiders/{id}/hide`, `POST /raiders/{id}/reactivate`, `POST /raiders/{id}/update` (each `{"ok": true}`; 404 for an unknown id) |
| `improve.py` | `GET /raiders/{id}/improve?boss=` (state only, never calls WCL; the result is the JSON route's), `POST /raiders/{id}/improve` (start / Update), `GET /api/raiders/{id}/improve/result` (the stored analysis as JSON: what the app's Improve tab is built from) |
| `guilds.py` | `GET /welcome` (the welcome page while no guild is tracked; a redirect to the app otherwise), `POST /settings/wcl-client`, `GET /api/context`. Guilds: `POST /guilds/select`, `POST /guilds/add` (a log link or the guild's page address), `POST /guilds/label`, `POST /guilds/{id}/delete` (`{"ok": true, "warning": <text or null>}`), `GET/POST /guilds/renames`, `POST /guilds/renames/remove` |
| `auth.py` | Officers: `GET/POST /auth/setup`, `GET/POST /auth/login`, `GET/POST /auth/password`, `POST /auth/logout`; the app's Officers page: `GET /api/officers`, `POST /api/officers/add`, `POST /api/officers/{id}/password`, `…/admin`, `…/disabled`, `…/sessions` |
| `wcl.py` | Warcraft Logs sign-in: `GET /auth/wcl/login`, `GET /auth/wcl/callback`, `POST /auth/wcl/logout`. The log list and the queue: `GET /wcl/reports` (JSON; each log with what it holds), `POST /wcl/reports/check` (reads the difficulties of the logs not known yet), `POST /wcl/import` (queue logs), `POST /wcl/import/cancel`, `GET /wcl/import/status`, `POST /wcl/import/run` (hosted: works on the queue for a while), `POST /wcl/import/finish`, `GET/POST /wcl/auto-import`, `GET/POST /wcl/live`, `POST /wcl/live/pull-ended` (the watcher on the officer's computer), `GET /wcl/points` (Warcraft Logs' count of the hour's points) |
| `rule_tester.py` | The rule tester (admins; `app/services/rule_tester.py`, `docs/api/rule-tester.md`): `GET /api/rule-tester/report?q=<address>`, `GET /api/rule-tester/pull?fight=`, `GET /api/rule-tester/live?code=&fight=`, `GET /api/rule-tester/reads`, `POST /api/rule-tester/live/read`, `POST /api/rule-tester/live/remove`, `GET /api/rule-tester/ability?code=&fight=&kind=&ability_id=` |
| `view.py`, `system.py` | `POST /view/difficulty`; `GET /api/system/db-check`, `GET/POST /api/system/tick` (the minute trigger, behind the cron secret) |

---

## UI behaviour

### Raider page
- **Header card:** role badge, class/spec, stat tiles (pulls, deaths per wipe pull vs the raid, mechanic hits per pull, defensive CDs per pull).
- **Overview:** per boss: pulls they were in, deaths, deaths per wipe pull vs the raid average (boss names link to the Bosses page); per-raid-night trend table below.
- **Parses:** their Warcraft Logs parse % on every kill of a tracked difficulty (report rankings: DPS, healers on HPS, tanks not
  ranked), per boss: best, median, kills and every kill oldest first (coloured boxes, hover for DPS/HPS, spec and
  item-level parse; click opens the kill). Average row = mean of the bosses' best / median. Follows the night/boss
  filters. Stored in `kill_parses` at import, **Historical** (the percentile at the time of the kill, fixed — what
  the WCL character page shows; WCL's default "Today" keeps dropping as everyone gears up). Note: WCL's own zone
  average on the character page leaves out bosses with no All-Star points this tier (Vashnik, Nymrissa). Kills
  without parses (WCL ranks a few minutes after upload) are asked again on the next import/Update of that report.
  Only on the raider page — not on the dashboard (owner's call, 2026-10-23).
  The Parses tab's Best and Median and the Improve tab's *Their parse here* (the median of the raider's kills on
  the boss, `web/src/app/raider/improve/`) share one rounding (`wholeParse`, `web/src/app/raider/format.ts`): a
  tie goes away from zero, 2.5 is 3, as the server template's round filter did. From 31 December 2026 to 1 January
  2027 the Improve tab rounded a tie to the even neighbour, and the two tabs disagreed.
- **Death Timeline:** deaths with last 3 hits in "Killed by" column (chronological, killing blow last and bold); all Wowhead-linked; survival abilities within 30s of death shown.
- **Mechanics:** one row per mechanic with total hits and damage; click to list every hit (time in pull, damage, ticks, detail such as "collided with X", WCL link).
- **Defensives & Pots:** cast/heal events per pull, grouped by ability.
- **Improve** (milestone 1: the build check): pick a boss and it compares them with the **20 best parses of their spec on that
  boss from the last 14 days, in their WCL item-level bracket** (DPS rankings for damage dealers and tanks, HPS for healers).
  The spec analysed is the one they played most in their latest 30 pulls on the boss; only those pulls count (a Balance
  druid's Guardian night isn't mixed in). Compared: hero tree, talents (hero talents only against top players on the same hero tree),
  embellishments & gear effects (item bonuses that add a named effect, from Raidbots' bonus data) and the secondary-stat split
  (share of crit/haste/mastery/vers vs the top players' middle half). A choice is flagged only when **at least 60% of the top
  players agree** and they differ; build choices are "different", never "worse"; a split is shown, not flagged. A choice node
  picked the other way shares one row. Their build = their latest pull on that boss. The talent table puts, per tree, the common picks
  they skip (≥ 60% of the top players) next to what they take instead (≤ 40%); the two sides of one choice node share a row.
  - *Runs only on request:* picking a boss with no saved analysis, or Update. Never on a timer or from imports. One at a time
    (`ImproveQueue`), ≤ 4 WCL requests in flight, waits while an import runs. The tab polls every 5 s only while one is running. A change of raider starts the tab over (boss, state, result, message), and an answer counts only while its raider and boss are the ones shown (2027-01-01; until then the previous raider's tab stayed under the next raider's name when the address moved from one to the other).
    *Their parse here* is the median of the raider's kills on the boss in the raid the page shows (the Tier filter),
    not in the raid that is current (owner, 2027-01-01: keep as now). Until 31 December 2026 the server template
    asked for the current raid's kills and printed nothing for a boss outside that raid.
  - *Cost:* a new reference group ~225 WCL points (rankings pages, each candidate's details and clean-play check), reused for
    7 days by every raider of that spec; a run on an existing group is ~2 points. Stored: one row per reference group (~40 KB) and one per
    raider + boss (`improve_references`, `improve_analyses`) — summaries only, no raw events.
  - Talent names and hero trees: Raidbots' talents.json (WCL gives only entry ids); re-downloaded when a log has an unknown id.
  - *Clean-play check on the top players* (owner, 2026-10-24: a high parse can come from playing for the log — ignoring
    mechanics for uptime, padding on adds, being fed — so no single signal decides). The best **40** recent parses are
    candidates; each one's kill is checked in one batched request: died, avoidable hits (`avoidable_mechanics`: plain damage
    mechanics only, not soaks / first-player / carrier duty, since those depend on strategy), share of damage off the boss
    (DPS), external buffs received, their raid's other deaths, interrupts + dispels. A signal counts only when **clearly
    worse than the other candidates** (`clean_play_flags`: e.g. hits ≥ 2× the median and in the worst quarter; off-boss share
    10 points above the upper quarter). **Left out at 2+ signals**; the best 20 of the rest are the references; the tab lists
    who was left out and why, and any single signal on the ones kept. WCL quirk: for DamageTaken / Interrupts / Dispels the
    player is `sourceID` (`targetID` silently matches nothing). Cost: ~225 points per reference group (checked on Assassination,
    Ula'tek: 2 of 40 left out — verified against the raw logs).
  - *How they play* (milestone 2, DPS; `app/rotation.py`, fetching in `app/services/improve_rotation.py`): per phase, their
    **median pull** (pulls ≥ 30 s on the spec analysed, each cut where it was lost — `pull_cutoffs` — or earlier at their own death if they never cast again after it, i.e. weren't rezzed — `improve_ends`) vs the 20 clean references over
    **the same first stretch of that phase** (the median time our pulls last in it, rounded down to 10 s — a 2-minute wipe
    isn't compared with a whole 3-minute phase). Rows: active time (WCL's own, Casts table), damage per second (all targets /
    bosses, DamageDone table), average energy and casts made energy-capped (cast events with `includeResources`), casts per
    minute per ability, their own buffs' uptime, DoT uptime on the boss (**per boss, the best one** — WCL's number for that
    boss; united over bosses it read 99% where WCL says 84%). **Cooldowns over the whole pull** (a Stage One cooldown is still
    cooling down in Stage Two): uses vs possible, cooldown length = the shortest gap between casts in the top players' own logs,
    top players judged over the same first N s of their kills. Verdicts: better/worse where the direction is known, "different"
    for casts per minute / average energy, "top players vary" when their middle half is wider than half its median, and no
    verdict for gaps under 2 points (%) / 5% — top players can be very consistent (Rupture 96–98%). Abilities sharing a name
    count once per press (one Mutilate logs a cast per weapon). Verified on 2 pulls against WCL's tables: casts per ability,
    buff uptime and DoT uptime on Ula'tek identical.
  - *Cooldown windows* (owner, 2026-10-24): a window = while a major cooldown's aura is up (same id, else same name; its
    debuff on a boss or their own buff), else the 10 s after the cast. Over the whole pull vs the same first N s of the top
    players' kills: time inside a window, casts per minute per ability inside vs outside (flagged when either side is outside
    the top players' middle half, and which), energy when each cooldown is pressed (pooling), casts made energy-capped inside,
    and which cooldowns they stack (pairs most top players stack). From the events M2 already fetched — no new points.
  - *DoT drops* (owner, 2026-10-24; `dot_gaps`, `dot_drop_compare`): when a DoT is down ≥ 3 s on a boss unit (units they
    DoT in the pull's first 20 s — WCL types adds like Gore Rattle as Boss too; matched across logs by game id), whole pull
    vs the same first N s of the kills, in 5 s steps. Shown where ≤ 25% of the top kills are down and ≥ 30% more of their
    pulls; cooldown DoTs (Kingsbane) left out. Per drop: median drop / back time, pulls vs kills, and the top players' last
    cast of it in the 15 s before (their refresh). Cached events; the boss list now also fetches game id + name (1 point per
    log, once). Dellaris on Ula'tek: Rupture drops ~35 s → ~51 s in 14/27 pulls, 0/20 kills; top refresh at median 30 s.
  - *Healers* (owner, 2026-10-24): the phase view shows healing per second (effective, WCL's Healing table), overheal %
    (worse if higher), average mana and mana spent per minute (casts' resources, type 0) instead of damage and energy.
    **Ramp before the big raid hits** (`big_raid_hits`, `ramp_stats`): a big hit = one boss ability on ≥ 70% of the raid
    within 2 s; its hits < 10 s apart are one event (timed at the first); events lasting > 40 s are constant damage (Ula'tek's
    Necrotic Vapors pulses every 3 s) and the raid-wipe enrage is skipped. Per hit: casts in the **15 s before** (owner's
    choice), HoTs/shields out at impact (auras they put on other players — self-only buffs excluded), cooldowns from 15 s
    before to 5 s after, mana at impact — vs the top healers at the same hits in the first N s of their kills. Counts need a
    difference of at least 1 for a verdict. Their HoTs on themselves are left out of the buff uptime rows. Cost: ~6 points
    per pull the first time (the raid's damage taken is large), all cached.
  - *Tanks* (owner, 2026-11-02): DPS references and every DPS check above (with a note that tank assignments differ by
    raid), plus **active mitigation up while tanking** (`am_stats`, `am_compare`; spec → buff in `ACTIVE_MITIGATION`:
    Shield of the Righteous, Bone Shield, Ironfur, Shield Block + Ignore Pain, Shuffle, Demon Spikes). Tanking = an enemy
    melee swing (ability 1, boss **or add**, any outcome) on them in the last 3 s; uptime counts only that time, so add duty
    and off-tanking don't lower it. Time tanking is shown as context (no verdict). Pulls with < 10 s tanking aren't judged.
    The AM buffs are left out of the whole-pull buff rows. New fetch: their melee taken (DamageTaken, `ability.id = 1`).
  - *WCL cost (owner, 2026-10-24: "4 players an hour is unusable")* — measured per part on 10 pulls without cache:
    playerDetails 1 point per pull, a Casts / DamageDone / Healing table 1 point per window, a player's casts+buffs+debuffs
    ~0.6 per pull, the raid's damage taken 0.1 per pull. So: player ids come from the log's player list (one query per log);
    the tables are **whole-raid** (same price as one player's) so every raider analysed on the same pull reads them from the
    cache; only the **latest 30 pulls** on the boss are used (owner's choice; older stored stats are dropped); top players are
    checked 5 at a time after the first 20, stopping once 20 clean ones are found; reference windows are fetched only for phases
    reached in ≥ 3 pulls, and their length is rounded to 30 s so small drifts don't refetch them. Measured after (Ula'tek):
    a spec analysed for the first time ~230–365 points (its top-player group, reused 7 days by every raider of that spec);
    a raider whose spec group exists ~25–100 (their latest 30 pulls; less when the raid's tables are cached); repeat or
    Update with no new pulls ~1.
  - *Points check:* before fetching anything, a run reads WCL's `rateLimitData` and stops with "Not enough Warcraft Logs
    points … reset in N min" when fewer are left this hour than it may cost: 400 when the spec has no reference group from
    the last 7 days yet, 100 otherwise (`POINTS_NEW_GROUP` / `POINTS_RUN`).
  - *Speed:* the top players' kills are checked and their rotations read 4 at a time (`REF_READERS`), with up to 4 WCL
    requests in flight (`IN_FLIGHT`). The clean-play checks run in batches that end exactly where the one-at-a-time
    loop would test whether 20 clean ones are found, so the same candidates are checked (no extra points).
  - *Interrupted runs:* closing the app kills the background job; at startup any analysis left queued/running is marked
    "Interrupted" (Try again resumes from the cache).
  - *WCL quirks found here:* Buffs with `sourceID` returns every buff **on** the player (Ebon Might, Time Warp) — keep
    `sourceID == targetID == player`; enemy debuffs need `filterExpression: source.name = "…"` (`sourceID` and `targetID` both
    silently match nothing); the per-player Casts table's ability list is cut short (use cast events).
  - *Cost:* see "WCL cost" below. (The first unbatched run cost 1,217 points — never fetch per pull.)
  - *Parse:* their median WCL parse on that boss's kills (local data) is shown in the header. Mechanics (deaths, avoidable
    hits, wipes caused) aren't on this tab — that's the Mechanics tab (owner, 2026-10-24).

Officer notes, the dashboard Status/Last Review columns and the Guide page were removed (2026-10-20). The `raider_notes` / `raider_status` tables still exist but nothing in the UI reads or writes them.

### Hide / delete raider
- **Hide:** the *Hide from dashboard* button on the raider page's header sets `is_active=False` (`POST /raiders/{id}/hide`, `{"ok": true}`); the same button reads *Reactivate* on a hidden raider's page. Hidden raiders appear in a "Hidden raiders (N)" section at the bottom of the Dashboard with a Reactivate button (`POST /raiders/{id}/reactivate`).
- **Delete:** there is no way to delete a raider. The `POST /raiders/{id}/delete` route had no button in the UI (removed as too destructive) and went with the server-rendered pages on 31 December 2026.

### Dashboard deaths
- Deaths count wipe pulls only (`is_kill=False`), first 2 deaths per pull (the *Wipe at* filter: 1-5), wipe-wipe excluded.
- **Deaths / pull** = deaths ÷ wipe pulls the raider was in. Badge colour ranks that rate across active raiders: top 20% red, next 30% yellow, rest green; **grey** under 10 wipe pulls (too little data). Hidden raiders are excluded.
- Headline tiles above the table (raid nights, pulls, bosses killed, raid deaths per pull) follow the filters.
- **Avoidable dmg** = damage taken from boss mechanics, exactly the Mechanics page's count (counted hits only: nothing
  after a pull's 2nd death, excluded roles such as tanks left out, soak/first-player rules applied), summed over the
  bosses in the filter; per pull = over all their pulls in the filter (bosses without mechanics included, like the
  raider page's per-night trend). Added on request 2026-10-23. Parses are **not** on the dashboard (raider page only).

### Survival abilities window
Defensive casts within **30 seconds before death** in the same fight are shown on the Death Timeline tab.

### Role badges
SVG badges in the app (`web/src/app/shared/role-icon.component.ts`, ported from the old pages' `ui.role_icon` in `_ui.html`: shield = tank, plus = healer, swords = DPS).

---

## Filtering system

All pages share a 3-level cascade: **Tier → Raid Night → Boss**, on the app's filter bar (`web/src/app/shared/filter-bar.component.ts`: Dashboard, Bosses, Mechanics, Defensives and the raider page; the rule tester shows only *Wipe at*). The server-rendered pages' own filter machinery (`page-common.js`, `filters-nav.js`, `/dashboard/stats`, the `rr_*` sessionStorage keys) went with those pages on 31 December 2026.

### Addresses
- Each page keeps its picks in its own address (`/live/#/dashboard?tier_id=X&night=YYYY-MM-DD&boss=BossName`, the same on the other pages) and asks for its data again with them (`GET /api/dashboard?tier_id=X&night=Y&boss=Z`, and so on for the other pages).
- A tier change clears night and boss; a night change clears boss; *Reset* clears every pick.
- The raider page (`/live/#/raiders/{id}`) keeps `tab`, `tier_id`, `night` and `boss` in its address: the night and the boss narrow every tab in the page itself, and a change of anything else (the raider, the tier, the tab) loads the page again. The boss names in its Overview link to the Bosses page with that boss.
- The picks do not travel from page to page on their own: nothing is kept in the browser's session storage. A link may set a filter, as that one sets the boss, and the guild or the difficulty picked in the sidebar loads the page again with its address as it is.
- *Wipe at* (1 to 5 deaths) is kept in the session cookie `rr_deaths`, which the server reads on every request (`app/death_limit.py`); the page loads its data again after a change.
- The Mechanics page keeps its minimum of pulls in its address too (`?min_pulls=`, above).

### Mechanic chips (Mechanics page)
Clicking a mechanic chip in a boss header shows only that mechanic: the other mechanic columns hide, and Total / Hits per pull / Avoidable damage count just that mechanic (per-mechanic damage comes from `damage_by` in `_mechanic_rows`). Click it again for all mechanics; one at a time across the page; kept in the address as `?mech=<key>`, which a change of night or boss clears. The list is read again for the chip and the open boss cards stay open; the rows sort most-hits-first by that mechanic unless a header was clicked (the header wins).

### Deep links into a raider's Mechanics tab
On the Mechanics page, a hit-count badge opens the raider page's Mechanics tab (`/live/#/raiders/{id}?tab=mechanics&mech=<mechanic key>`: the page opens the tab, and a mechanic's row lists its hits when clicked), and a player's name opens their raider page.

---

## Design decisions and WCL quirks

These are non-obvious and will burn you if ignored.

**Name changes**
- One player under two character names: the app's Guilds page → **Character renames** (per guild, `raider_renames`). The import files the old name under the new one, and adding a rename (and startup) merges a raider already stored under the old name (`merge_renamed`).

**Deaths**
- *Who died and when* comes from `dataType: Deaths` (authoritative). Do NOT infer deaths from `overkill > 0` damage: killing blows often have no overkill (absorbs) and overkill can be survived (Cheat Death, Cauterize) — an audit on 2026-10-20 found 35% of pulls wrong that way.
- `dataType: Deaths` carries no usable ability, so the *killing ability* is the nearest `overkill > 0` DamageTaken hit (±1.5 s), else the last hit before death.
- **Spirit of Redemption** (Holy Priest, buff 27827) counts as a death at the moment it procs; WCL logs no death for it (or only when the angel ends, which is then dropped). It does **not** count toward the 2 deaths that lose a pull: stored with `death_order` 0, left out of the defensives and mechanics cutoffs; a SoR after the 2nd death isn't stored.
- Deaths on **kill pulls** are stored (raider Death Timeline shows them with a "Kill" badge) but not counted in death totals.
- **Wipe at (1-5 deaths, default 2):** a filter-bar dropdown on every page (session cookie `rr_deaths`, `app/death_limit.py`) to see the stats as if the raid wiped at that many deaths. The import stores the **first 5 deaths** per pull (`deaths.counts_from` = from which limit a death counts), defensives/pots up to the 5th death event (`cast_events.deaths_before`, from raw WCL events, not the stored deaths) and wipe triggers before the 5th death (`fights.lost_from_deaths`); every page cuts at the chosen limit at query time. The Improve tab always uses 2. `validate.py --limit N` checks the counts at N.
- **Battle-rez:** a player who dies, is battle-rezzed and dies again has both deaths stored, and both count toward the limit (owner, 2026-10-30). Defensives, mechanics and deaths all cut at the same death.
- `Death.last_hits` stores a JSON array of up to 3 `DamageTaken` events (amount > 0) before the killing blow, in chronological order. Last entry is the killing blow. Fetched with `target.type = 'Player'` — do NOT add `amount > 0` to the WCL filter, that is invalid syntax and silently returns 0 events.

**Multi-fight WCL fetch**
- The WCL API with multiple `fightIDs` stops pagination at the first fight's boundary. You must fetch **one fight at a time** and merge results. See `fetch_damage_taken_for_fights` in `app/services/wcl.py`.

**Ability data types**
- Defensive CDs: `dataType: Casts`
- HP pots / healthstones: `dataType: Healing` (not Casts — they register as heal events)
- Passive procs (Cauterize, Protective Light): `dataType: Buffs`, filter `type = 'applybuff'`

**Wipe-wipe detection**
- 5+ player deaths **to the same ability** within **1.5 seconds** → each of those deaths is flagged `is_wipe_wipe=True` on the `Death` row and excluded from death counts (scoped per ability, so an unrelated individual death next to a mass-death mechanic isn't swept in). Deaths before the cluster still count toward the 2-death limit. Requires re-ingest to apply.
- Deaths to a **raid-wipe mechanic** (`WIPE_ABILITY_IDS` in `ingestion.py`: Unchecked Rage 1301007, Ula'tek's enrage) are flagged `is_wipe_wipe` too: stored (and still among the first 2 of the pull), but left out of every death count.
- **Wipe triggers** (`WIPE_TRIGGERS` in `app/mechanics.py`, owner's rules 2026-10-24): a pull can be lost before its 2nd death. **Ula'tek: a Blightscale Viper (NPC 261915) in Stage One or Two loses the pull**; in the intermission and Stage Three it doesn't. Checked on 20 top-guild kills: 13 had no viper, 7 had one (5 in Stage Three), none had two; our 100 pulls had 418 Stage One/Two vipers. **Also: a Doomscale Warden (NPC 264045) finishing a 2nd Writhing Gestation 1302950 in Stage Two** (owner, 2026-10-25; `cast_id`/`nth_cast`, `cast_trigger_at`, from `fetch_enemy_casts`, ~1 point per log). Both Wardens share one actor id and are told apart by `sourceInstance`. Each casts it once ~3 s into Stage Two on every kill (12 top-guild kills: Wardens dead at 214–224 s, before the 2nd cast would start at ~226 s). Nobody blamed (a DPS check). In our logs it was the moment the pull was lost once (10-22 pull 24); in 9 other pulls the 2nd death came first.
  - *When:* the viper's first hit — WCL `DamageDone` with `targetID` = the viper actor, `limit: 1` (`fetch_first_hits`; the filterExpression forms `target.id = …` silently match nothing). Players' AoE hits it 0.2–1.7 s after its egg broke; its own first attack comes 3.5–6.6 s after. Stored if that first hit came before the pull's 5th death (an egg broken by a mass wipe spawns its viper after everyone died). It loses the pull at the limits whose last death came after its **egg's end** (`fights.lost_at_ms`, else the first hit; `lost_from_deaths`; owner 2026-10-30 — was the first hit, so a carrier killed by their own hatch ~0.1 s after it counted as a death before their viper, and a higher *Wipe at* could count fewer deaths).
  - *Who:* only verified causes, from timing and **positions** (`includeResources`: the carrier's position from their egg's periodic damage, Noxious Shell 1307617; the viper's from its first hit). A viper appears where its egg ended (0–4 yd). For the pull-ending viper, in order: **Caustic Waves 1292403 hit the carrier** as their egg (Noxious Shell 1307612) ended and every egg that ended in the window was hit by it (eggs the slam ended don't count; if no egg ended in the 2.5 s window, up to 6 s back: a viper nobody hit at once) → the carrier (one wave hatching two eggs → both, owner 2026-10-27); **Deadly Venom 1297338** (the venom pool around the platform) landing on the carrier as their egg ended → the carrier (*they stepped into the venom*); **two eggs ended together** (≤ 1 s) within 8 yd of the viper, no Caustic Waves, not at a slam → **both carriers** (their eggs collided; 11 of 12 match the Noxious Splash "collided with" mechanic); **one egg ended alone** within 8 yd, not at a slam → *cause unknown, check VOD* (owner 2026-10-27: eggs last up to 43 s, so it didn't run out; 10-26 #9 was a Caustic Waves hit WCL never logged, blamed by hand; the pull is cut at that egg's end); **no egg near, ≤ 6 s after Toxic Incubation** (1299759/1299919) → *a Blightscale Spawn was still alive* (it appears exactly where a Spawn stood; the raid's add kill, nobody blamed); **no egg near, on a Blightscale Clutch's spawn spot** (Stage Two; 5 fixed spots, `spawn_spots`, ≤ 3 yd) → *a Blightscale Clutch hatched before it died* (nobody blamed); **no egg near, ≤ 1 yd from where a Blightscale Spawn last stood** (Spawns drop to 1 HP as eggs to pick up; positions fetched only for pulls still without a cause, 45 s before the viper, ~1 WCL point each) → *a Blightscale Spawn's egg wasn't picked up* (nobody blamed). A collision's "more eggs ended at that moment" exception only applies at a slam. **Vipers appearing together** (first hit ≤ 1 s after the first, `NPCS_TOGETHER_MS`; owner 2026-10-27): each is judged on its own and every proven cause is blamed, the pull cut at the earliest (`merge_losses`; 10-18 #29: Garrowind's egg made one, Perrin and Dellaris colliding 19 yd away another). Each viper's first hit comes from one window per lost pull (`fetch_enemy_positions`, ~0.6 WCL points per pull). A collision makes two vipers, one per egg (24 of 27 multi-viper pulls agree). Eggs ending at a slam (Spectral Coils 1299010, ± 100 ms of its cast: it ends eggs within 50 ms, 2,006 ends checked; slam-ended eggs after the viper's first hit aren't near candidates) and anything else: *cause unknown*. Blamed players are in `wipe_blames`, the cause in `fights.lost_cause`; a pull with a known cause is cut from its egg's end. 2026-10-27 (4 nights): 85 pulls lost to a viper; after the owner's VOD checks only 3 stay without a logged cause (10-18 #1, #3, 10-25 #29: single eggs popped in a collision with a player, blamed by hand). Unknown pulls go to the owner to check on the VOD.
  - *Blame by hand* (Bosses page → *Every pull* → **+ Blame**, owner 2026-10-25): add players to a lost pull when the log can't prove the cause; egg carriers at that moment are listed first (from the cached debuff events + the log's player list, ~2 points). Stored in `manual_blames` by log code, WCL fight id and name, so re-imports keep them (`app/services/manual_blames.py`, re-applied by `ingest_report`), and copied into `wipe_blames` with `manual = 1`: counted in *Wipes caused* and *Caused by* like automatic blames, marked *by hand* with your note; × removes them. Mechanics' *egg hatched* column counts them too (below). **From the VOD, no button yet** (owner 2026-11-19): a `manual_blames` row with `removed = 1` takes an automatic blame off, and `manual_causes` (log code, WCL fight id, cause key) sets the pull's cause; both survive re-imports. 10-25 #27: the positions paired Lunavar' and Dellaris's egg ends as a collision (Dellaris's ended 0.06 s after the viper's first hit), but the VOD shows Isolde died with an egg → *a carrier died with their egg*, nobody blamed.
  - *Scrubbed mechanic* (owner, 2026-11-02): a mechanic taken off one pull isn't counted there for anyone (`scrubbed_mechanics`, by log code + WCL fight id + mechanic key, survives re-imports; skipped in `counted_events` and validate.py). 11-01 pull 25: Caustic Waves (the tank turned Ula'tek). No button: added on request.
  - *Effect:* nothing after `fights.lost_at_ms` counts: defensives/pots are cut at import (`cutoff_per_fight`), mechanics at query time (`mechanic_cutoff`: the blamed players' own hit, logged 1–98 ms after their egg's end, still counts up to 0.5 s after; owner 2026-10-25), and later deaths are flagged `is_wipe_wipe` (out of every death count, the Bosses page's first deaths included). Shown as *Wipes caused* on the dashboard and raider overview, and per pull on the Bosses page.

**Tiers**
- Auto-created from WCL zone ID/name on first ingest. **The pages follow the newest log** (owner, 2027-01-01): importing a log newer than every other the guild holds makes its raid the one the pages show (`ingest_report`), so a new season's first log switches by itself, and so does the night's log when the pages were left on a raid before. A re-import, an older log, or a raid of the past imported for its history never moves the pages; the raids before stay on the Tiers page, to be picked there by hand (`POST /tiers/{id}/set-current`).

**Role/spec detection**
- A raider's *main* role/spec comes from the WCL actor `icon` field (e.g. `"Warrior-Protection"` → tank), editable on the raider page.
- The role/spec **per pull** comes from WCL `playerDetails` (`fight_players.role/spec`) and is what role-based rules use (tank exclusions on mechanics) — players swap roles between nights.

---

## Current tracked abilities

Query the local DB: `SELECT ability_name, ability_id, wcl_data_type, spec_filter FROM tracked_abilities ORDER BY ability_name;`

### Defensive CDs (`wcl_data_type=cast`)
| ID | Name |
|---|---|
| 342245 | Alter Time |
| 48707 | Anti-Magic Shell |
| 31850 | Ardent Defender |
| 186265 | Aspect of the Turtle |
| 108271 | Astral Shift |
| 22812 | Barkskin |
| 5487 | Bear Form (Balance, Feral and Restoration only) |
| 235313 | Blazing Barrier |
| 1022 | Blessing of Protection |
| 6940 | Blessing of Sacrifice |
| 204018 | Blessing of Spellwarding |
| 198589 | Blur |
| 31224 | Cloak of Shadows |
| 185311 | Crimson Vial |
| 108416 | Dark Pact |
| 19236 | Desperate Prayer |
| 386208 | Defensive Stance (Fury and Arms only) |
| 118038 | Die by the Sword |
| 122783 | Diffuse Magic |
| 47585 | Dispersion |
| 498 | Divine Protection |
| 642 | Divine Shield |
| 184364 | Enraged Regeneration |
| 5277 | Evasion |
| 109304 | Exhilaration |
| 586 | Fade |
| 1966 | Feint |
| 243435 | Fortifying Brew |
| 22842 | Frenzied Regeneration (Balance, Feral, Restoration only; casts only — the automatic low-HP trigger is a buff with no cast and isn't counted) |
| 86659 | Guardian of Ancient Kings |
| 48792 | Icebound Fortitude |
| 11426 | Ice Barrier |
| 45438 | Ice Block |
| 414658 | Ice Cold |
| 116849 | Life Cocoon |
| 12975 | Last Stand |
| 49039 | Lichborne |
| 33206 | Pain Suppression |
| 235450 | Prismatic Barrier |
| 97462 | Rallying Cry |
| 53480 | Roar of Sacrifice |
| 363916 | Rewind |
| 184662 | Shield of Vengeance |
| 871 | Shield Wall |
| 23920 | Spell Reflection |
| 61336 | Survival Instincts |
| 264735 | Survival of the Fittest |
| 122470 | Touch of Karma |
| 104773 | Unending Resolve |
| 55233 | Vampiric Blood |

### Passive procs (`wcl_data_type=buff`)
| ID | Name |
|---|---|
| 87023 | Cauterize |
| 193065 | Protective Light |

### HP Pots (`wcl_data_type=heal`)
| ID | Name |
|---|---|
| 452930 | Demonic Healthstone |
| 5512 | Healthstone |
| 6262 | Healthstone (alt ID) |
| 1234768 | Silvermoon Health Potion |
| 387636 | Soulburn: Healthstone |
| 404840 | Stinky Bright Potion |

### Do not re-add
- **196718 Netherwalk** — no longer exists in game
- **51052 Anti-Magic Zone** — raid external, not personal defensive
- **207684 Darkness** — raid external, not personal defensive
- **2061 Flash Heal** — replaced by Protective Light buff tracking
- **45182 Cheat Death** — passive rogue proc; the owner doesn't count it as a defensive (removed by migration 008)

---

## Adding a tracked ability

1. Add it to `_DEFAULT_ABILITIES` in `app/db_setup.py` — on startup the app adds any listed ability the
   database doesn't track yet:
   - 3-tuple `(id, name, category)` — standard cast defensives
   - 4-tuple `(id, name, category, spec_filter)` — only counted for those specs (comma-separated),
     judged by the spec played **in that pull** (e.g. Bear Form 5487: Balance, Feral, Restoration —
     not when someone tanks as Guardian)
   - 5-tuple `(id, name, category, spec_filter, wcl_data_type)` — buff/heal types

2. Restart the app (adds it), then close it and re-ingest (`reimport_all.py`).

Existing ingested reports only pick up new abilities on re-ingest.

---

## Data model

| Table               | Purpose |
| ------------------- | ------- |
| `tiers`             | One per WCL zone. `is_current` drives default dashboard queries; set by an import of a log newer than every other (`ingest_report`) and with `POST /tiers/{id}/set-current`. |
| `raiders`           | One per player. Class/spec/role auto-set from WCL. `is_active=False` hides from dashboard without deleting data. |
| `reports`           | One per WCL report code. Re-ingest by ticking an *Imported* log on the Ingest page. |
| `fights`            | One per Heroic or Mythic boss attempt; `difficulty` tells them apart (`app/difficulty.py`, `TRACKED`). |
| `deaths`            | First 5 deaths per pull, a battle-rezzed player's second death too (`counts_from`: the wipe limit it counts from). `ability_id` links to Wowhead. `last_hits` JSON stores up to 3 prior hits. `is_wipe_wipe` flags cascade deaths. |
| `cast_events`       | Defensive CDs (cast/buff) and HP pots (heal) per fight, with `heal_amount` for pots. |
| `tracked_abilities` | Configurable list. `wcl_data_type` = cast\|heal\|buff. Optional `spec_filter` (comma-separated). |
| `raider_notes`      | Unused (officer notes UI removed). |
| `raider_status`     | Unused (status UI removed); ingestion still creates a default row per raider. |

---

## Working on the code

### Commands (Python: `.venv\Scripts\python.exe`)

```powershell
.venv\Scripts\python.exe -m pytest -q -p no:warnings                 # tests (fast, no network)
uv add <package>; uv run alembic revision --autogenerate --rev-id 0NN -m "..."   # alembic: the guild the app shows
.venv\Scripts\python.exe scripts\dev\reimport_all.py                 # close the app first; backs up (newest only)
.venv\Scripts\python.exe scripts\dev\backup_db.py
# validate / death_audit / reimport_all / backup_db: every guild by default, --guild <id> for one.
# The probes (wcltool, improve_run, boss_abilities, ...): the guild the app shows, or --guild <id>.
```

App: **http://127.0.0.1:47820** (fixed port, needed by the WCL sign-in redirect); its pages are the Angular app
at `/live/`, so build it first (`cd web; npm run build`; `npm run watch` while iterating). Log:
`%LOCALAPPDATA%\RaidReviewLocal\app.log`. Templates and static files reload by themselves; Python changes
need a restart. Run from a plain server (`uvicorn`, port 8000), open `http://127.0.0.1:8000/live/` the same way.

Dev scripts: the table under **Dev scripts** above lists `scripts/dev/`, `site_busy.py` and
`journal_abilities.py` included.

### Architecture

- `app/desktop.py`: a pywebview window over the Angular app at `/live/` (it checks at start that the app is built) + uvicorn. `app/main.py`: FastAPI; migrations, seeding and auto-import at startup; serves the built Angular app from `web/dist/raid-review-web/browser` at `/live/`.
- `app/services/ingestion.py`: `run_ingestion` / `ingest_report`, the whole import (`update=True` = only new pulls).
- `app/services/wcl.py`: GraphQL client (batched 10 per request, ≤ 6 in flight, retries, raw-response cache
  in `wcl_cache.py`). Also `wcl_auth.py` (OAuth), `import_queue.py`, `auto_import.py`.
- `app/mechanics.py`: `BOSS_MECHANICS`, `WIPE_TRIGGERS`, `RAID_ORDER` (per raid) and the `BOSS_ORDER` / `boss_order_key` built from it, hit counting.
- Improve tab: `app/improve.py` and `app/rotation.py` (pure rules), `app/services/improve.py` (references,
  `ImproveQueue`), `app/services/improve_rotation.py` (WCL fetches), `app/services/game_data.py` (Raidbots
  names), `app/routers/improve.py`, `web/src/app/raider/improve/` (the tab's components).
- `app/routers/`: `dashboard`, `bosses`, `tools` (Defensives), `mechanics`, `raiders`, `wcl`, `improve`, `guilds` (the welcome page and the app's sidebar data too), `auth` (sign-in and the Officers page's answers), `view`, `rule_tester`, `system`.
- `app/templates/`: the Jinja pages the server still renders (`welcome.html`, `auth_login.html`, `auth_setup.html`, `auth_password.html`, with `_theme_head.html`). `app/templating.py` holds `templates` and `asset()`, and registers the two landing addresses (`front_path`, `home_path`, defined in `app/dependencies.py`) as Jinja globals.
- `app/static/`: `theme.css` (the palette variables and what those pages use), `cookie-consent.js` (the dialog, on both interfaces), `vendor/bootstrap.min.css`, the favicon, two icons and `app.ico` (the exe's icon, used by the packaging spec).
- `web/`: the Angular app, the only interface. A page is a component under `web/src/app/<page>/` (`dashboard`, `ingest`, `guilds`, `tiers`, `bosses`, `mechanics`, `tools` = Defensives, `raider`, `officers`, `rule-tester`, `combat-log` = the watcher), built from its `/api/...` answer; `shell/` holds the sidebar, the guild and difficulty picks and the theme switch; `shared/` the filter bar, `rr-common.css`, `table-sort.ts`, the role icon and Copy page; `core/` the API service, the context, the import queue and the theme. Routes in `app.routes.ts`; tests with `ng test` in `web/`.
- DB: one SQLite file per guild (`app/guilds.py`; list + choice in `guilds.json`):
  `%LOCALAPPDATA%\RaidReviewLocal\guilds\<id>\raidreview.db` (or a guild's `db_file`); tables in `app/models.py`.
  No guild tracked = every page but `/welcome` and what it needs redirects to `/welcome` (`app/main.py`); with a guild tracked, `/welcome` redirects to the app.
  `SessionLocal()` / `get_db` = the guild the app shows; background work uses `session_for(guild_id)` (import
  queue, auto-import, live mode and Improve jobs carry their guild). Migrations run per guild (`app/db_setup.py`).
  Ad-hoc scripts: `from app.guild_cli import current_db_path`, not a hard-coded path.

### UI conventions

- The app: a page is a component under `web/src/app/<page>/`, built from its `/api/...` answer and loading its data once; the filter bar, the buttons (`.rr-btn`, `--ghost`, `--danger`), the tables (`.rr-table-wrap`), badges and chips are the shared pieces of `rr-common.css`. A colour that differs per theme is a variable in `web/src/styles.css`, never a literal in a component's own `styles` or a script, and a component's `styles` cannot look at the theme attribute on `<html>`.
- The pages the server renders (the way in): Jinja, with `_theme_head.html` in every head; static files are linked with `asset('file.js')`; colours only in `theme.css`; no CDNs; SVGs need explicit `width` and `height`.
- Both: class colours and parse colours are Warcraft Logs' and the game's own exact values, in both themes (owner, 2026-12-24).

### Gotchas

- Starlette 1.x: `templates.TemplateResponse(request, "x.html", {...})` (request first).
- SQLite migrations use batch mode; new rev ids continue `0NN`. Migrations hold schema only, never one guild's data.
- `pythonw.exe` is a launcher, and the real app is its child: to restart the app, stop the child too.
- For multi-line commit messages, use `git commit -F file`.
- PowerShell mangles inline `python -c`. Write a small script file instead.
- Ad-hoc DB scripts: the session is `app.database.SessionLocal`; migrations are in `migrations/versions/`. Print
  `pragma table_info(<table>)` (or read `app/models.py`) **before** writing a query: don't guess column names
  (e.g. `mechanic_events.time_ms`, `reports.report_date`). Run with `PYTHONIOENCODING=utf-8`: the console is cp1252
  and chokes on `→`, `—` and player names.
- WCL: never fetch events over several fights in one query (use `_paged_events_per_fight`). More quirks in `AGENTS.md`.
- Tests use an in-memory DB and a temp data folder (`tests/conftest.py`). `TestClient(app)` without `with`
  skips the lifespan.
