# Raid Review

A review app for a guild's raid leaders and officers. It imports the guild's logs from
[Warcraft Logs](https://www.warcraftlogs.com) and shows, per raider and per boss, who died, how and when, what
mechanics they were hit by, which pulls they wiped, whether they used their defensives and health pots, and how
the guild progressed night by night.

This repository is a **fork** of [roberthlombardi/raid-review-app](https://github.com/roberthlombardi/raid-review-app),
a Windows desktop app. The fork keeps the desktop app and turns Raid Review into a **hosted website**: the same
engine runs on [Vercel](https://vercel.com), officers sign in from their browser, and everything is stored in one
PostgreSQL database.

> Not affiliated with Blizzard Entertainment, Warcraft Logs or Raidbots.

---

## What this fork changes

| | Upstream: the desktop app | This fork: the hosted site |
|---|---|---|
| Where it runs | A window on one computer | A website with its own address |
| Who uses it | One person, no account | Officers who sign in with a username and password; admins manage the accounts |
| Where the data lives | One SQLite file per guild, on that computer | One PostgreSQL database, with a schema per guild |
| The pages | Server-rendered pages | The Angular app at `/live/` (the desktop app too); the server renders only sign-in, setup and welcome |
| Imports | Background threads | A queue worked on inside web requests, and by a minute trigger on raid nights |
| Difficulties | Mythic pulls | Heroic and Mythic pulls alike, with a switch that picks what the pages show |

What that means day to day:

- **Ingest** lists the guild's logs with what each one holds, and imports them with one button per difficulty
  (*Import Mythic logs*, *Import Heroic logs*) after a window that says how many logs and roughly how long. A log
  can be cancelled while it waits. A pull is imported once however many logs hold it, so two members can log the
  same raid without every pull counting twice.
- **The rule tester** (admins) reads a pull straight from Warcraft Logs and lists every ability with its id, and
  what the boss's rules say of each record. Boss mechanics are written in the site this way; a read stays until
  it is removed.
- **Guilds** are added with a link to one of the guild's logs or to its Warcraft Logs page. Adding a guild imports
  nothing: the logs are picked on Ingest.
- **Officers** (admins) manages the accounts: add an officer, set a password, make an admin, disable, sign out.
- **Dark mode** is the default; a switch gives a light theme.

---

## What's in it

| Page | What it shows |
|---|---|
| **Dashboard** | Per raider: pulls, deaths, deaths per wipe pull (ranked against the raid), defensives and health pots per pull, avoidable damage, wipes caused |
| **Bosses** | Progression chart per boss (boss % per pull, best so far, phases), per-night summaries, what ended each wipe, who dies first |
| **Mechanics** | Hits per boss mechanic and per pull, avoidable damage, wipes caused by a mechanic |
| **Defensives** | Defensive cooldowns and health pots per raider, plus interrupts and dispels |
| **Raider** | One player: overview per boss, parses, death timeline, mechanic hits, defensives, and an *Improve* tab that compares their play with top logs |
| **Ingest** | The guild's Warcraft Logs logs, what each holds and which are imported; the import queue; live mode and auto-import |
| **Guilds** | The tracked guilds: add, rename, delete |
| **Tiers** | The raid tiers, one per Warcraft Logs zone, and which one the pages show: the raid of the newest imported log. A new raid's first log switches the pages to it by itself; this page switches back to a raid before |
| **Rule tester** *(admins)* | A pull read from Warcraft Logs: every ability with its id, and what the rules say of each record |
| **Officers** *(admins)* | The accounts |
| **Watcher** *(admins)* | Live mode's combat-log watcher: it runs on an officer's computer and tells the site when a pull ends there |
| **Guides** | A guide to each page: real captures with numbered circles, explained in plain words for people who are not used to such sites (written one page at a time; Ingest so far) |

Several guilds can be tracked at once; the guild menu in the sidebar switches between them, and each keeps its own
data. **Auto-import** picks up new logs by itself, and **live mode** imports new pulls while you're raiding.

Boss mechanics and wipe rules are written per raid (`app/mechanics.py`); deaths, defensives, pots, parses and
progression work on any boss.

---

## How the hosted site works

- **One deployment, one database.** A Vercel function runs the FastAPI app (`vercel.json`); all state is in a
  PostgreSQL database. The app runs as the hosted site when `DATABASE_URL` is set, and as the desktop app without
  it (`app/store.py`).
- **A schema per guild.** Each guild's tables are created and migrated when the app starts (`app/db_setup.py`). The
  site's own tables (guilds, officers, import jobs, …) are shared.
- **Accounts.** Once the first officer exists, the site is open to signed-in officers only. Until then it is kept
  private with an access key: whoever opens it once with `?key=<ACCESS_KEY>` gets a cookie and can create the
  first admin on the setup page. An officer who is given a temporary password changes it at the first sign-in.
- **Warcraft Logs.** The site has its own API client for reading logs. Each officer signs in with their Warcraft
  Logs account to list and import the guild's logs, private ones included; the API client's redirect URL is
  `https://<the site>/auth/wcl/callback`.
- **Imports wait their turn.** Logs are queued and imported inside web requests: whenever a page asks, and by a
  minute trigger on raid nights (`/api/system/tick`, behind `CRON_SECRET`). Warcraft Logs allows a number of
  points an hour; when they run out, the site waits for the next hour instead of holding a request open.

The settings a hosted deployment reads are `DATABASE_URL`, `SESSION_SECRET`, `ACCESS_KEY`, `CRON_SECRET`,
`WCL_CLIENT_ID` and `WCL_CLIENT_SECRET`. Their values belong in the host's settings, never in the repository.

---

## Run it yourself

You need **Python 3.13** with [uv](https://docs.astral.sh/uv/) (`winget install --id astral-sh.uv -e`, which
installs Python by itself), **Node.js** with npm for the pages (the Angular app in `web/`), and a free
**Warcraft Logs account**.

```powershell
git clone https://github.com/humpieh/raid-review-remake.git
cd raid-review-remake
uv sync
```

### As the desktop app

The pages are the Angular app, so build it once first (Node.js):

```powershell
cd web; npm install; npm run build; cd ..
uv run python -m app.desktop
```

The window shows the app at `/live/` (it says how to build it when the build is missing); the welcome page walks
you through the rest:

1. **Connect to Warcraft Logs.** The app reads logs through your own Warcraft Logs API client: create one at
   [warcraftlogs.com/api/clients](https://www.warcraftlogs.com/api/clients) with the redirect URL
   `http://127.0.0.1:47820/auth/wcl/callback` (the welcome page has a **Copy** button for it), then paste its
   client ID and secret into the welcome page. They can also go in a `.env` in the repository (see `.env.example`).
2. **Add your guild.** Paste a link to one of your guild's logs, or to its Warcraft Logs page.
3. **Ingest** picks the logs to import. *Sign in with Warcraft Logs* there shows the guild's newest logs, private
   and unlisted ones too; **Auto-import** and **live mode** are switched on there as well.

The desktop app has no accounts; once a guild is tracked, the window opens on the app's Dashboard. Everything
stays on your computer, in `%LOCALAPPDATA%\RaidReviewLocal` (`RAIDREVIEW_DATA_DIR` points it elsewhere): a SQLite
database per guild, the Warcraft Logs client, the log file and caches.

**Live mode** can also read WoW's combat log folder on your computer, so that a pull is fetched as soon as it ends
there. If WoW isn't installed in the default place, set `WOW_LOGS_DIR` in a `.env` in the repository or in the data
folder.

To work on the pages in a normal browser instead of the window (with the app built as above):

```powershell
uv run uvicorn app.main:app --reload --port 8000
```

and open `http://127.0.0.1:8000/live/`. Without the build, `/live/` shows a page saying how to make it.

### The Angular app

The pages are an Angular app in `web/`, on the hosted site and in the desktop window alike. It needs Node.js and npm:

```powershell
cd web
npm install
npm run build
```

The build lands in `web\dist\raid-review-web\browser`, made for `/live/`, the address the server serves it at
(`baseHref` in `web/angular.json`); its routes sit after a `#`, so the host needs no rewrite rule. The built files
are not kept in git; the server serves them at `/live/` whenever they are there, and `/live/` says how to build
them when they are not.

### As the hosted site, against a database

With `DATABASE_URL` set, the same app runs as the hosted site against that PostgreSQL database, with the access
key, the accounts and the rest as described above. Build the Angular app first (Node.js): the front page is
`/live/`. The access key's cookie is HTTPS-only, so open the site on `localhost` (`http://localhost:8000/live/`)
or behind HTTPS.

```powershell
$env:DATABASE_URL = "postgresql://user:password@localhost:5432/raidreview"
$env:ACCESS_KEY = "a key of your own"
uv run uvicorn app.main:app --port 8000
```

### Tests

```powershell
uv run pytest -q -p no:warnings
cd web; npm test -- --watch=false
```

The Python tests use an in-memory SQLite and a mocked Warcraft Logs API, so they need no credentials. The tests of
the hosted side's PostgreSQL parts are skipped unless `RAIDREVIEW_TEST_DATABASE_URL` names a database with *test*
in its name; they refuse any other.

### Deploying the hosted site

```powershell
cd web; npm run build; cd ..
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\deploy-hosted.ps1
```

The script deploys to production with the Vercel CLI, and does it carefully: it stops if an import or an *Improve*
analysis is running on the site (a deploy cuts the request doing it), checks that the upload holds nothing but the
application, the migrations, the build files and the built Angular app (`.vercelignore` is an allowlist), deploys,
and checks the site's health. The settings listed above are set in the Vercel project.

---

## Documentation

- **[docs/development.md](docs/development.md)**: how the code works: stack, import pipeline, pages, route
  inventory, data model, commands
- **[docs/data-rules.md](docs/data-rules.md)**: how deaths, wipes, mechanic hits and blame are counted
- **[docs/adding-a-mechanic.md](docs/adding-a-mechanic.md)**: tracking a new boss mechanic
- **[docs/api/](docs/api/)**: the JSON the app's pages are built from, endpoint by endpoint
- **[docs/the-worldcore.md](docs/the-worldcore.md)**: the prep for a new raid, with the game's Dungeon Journal
  list of every ability
- **[docs/guides.md](docs/guides.md)**: the Guides page: how a guide is written and how its pictures are taken
- **[AGENTS.md](AGENTS.md)**: the rules and commands for coding agents working in this repository

## Project layout

| Path | What |
|---|---|
| `app/` | The engine: FastAPI, the sign-in, setup and welcome pages (Jinja), the Warcraft Logs client, the desktop window |
| `web/` | The Angular app served at `/live/` |
| `migrations/` | Alembic migrations, applied to each guild's schema at start |
| `tests/` | The Python tests |
| `scripts/` | The deploy script, the portable build, and developer probes |
| `packaging/` | The PyInstaller spec of the desktop app |
| `docs/` | The notes above |

## The desktop app's packaged build

Upstream ships the desktop app as a portable zip. The build is still here (`scripts\build-portable.ps1` makes
`dist\RaidReview-<version>.zip`; it needs Node.js and builds the Angular app first every time, and `-SkipWebBuild`
uses the build already in `web\dist`), but this fork has no releases of its own, and the desktop app no longer
looks for updates. For installing the packaged app, see the upstream README.

## License

[MIT](LICENSE)
