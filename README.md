# Raid Review

A Windows desktop app for raid leaders and officers who want to review their guild's **Mythic raid** performance
from [Warcraft Logs](https://www.warcraftlogs.com). It imports your guild's logs into a local database and shows,
per raider and per boss, who died, how and when, what mechanics they were hit by, which pulls they wiped,
whether they used their defensives and health pots, and how the guild progressed night by night.

Everything stays on your computer: there is no server, no account, and no cloud. The app only talks to the
Warcraft Logs API (to read logs) and Raidbots (to look up talent and item names).

> Not affiliated with Blizzard Entertainment, Warcraft Logs or Raidbots.

---

## What's in it

| Page | What it shows |
|---|---|
| **Dashboard** | Per raider: pulls, deaths, deaths per wipe pull (ranked against the raid), defensives and health pots per pull, avoidable damage, wipes caused |
| **Bosses** | Progression chart per boss (boss % per pull, best so far, phases), per-night summaries, what ended each wipe, who dies first |
| **Defensives** | Defensive cooldowns and health pots per raider, plus interrupts and dispels |
| **Mechanics** | Hits per boss mechanic and per pull, avoidable damage, wipes caused by a mechanic |
| **Raider** | One player: overview per boss, parses, death timeline, mechanic hits, defensives, and an *Improve* tab that compares their play with top logs |

You can track several guilds; each has its own database, and the guild menu in the sidebar switches between
them. **Auto-import** picks up new logs by itself, and **live mode** imports new pulls while you're raiding.

Boss mechanics and wipe rules are written for the current raid tier (`app/mechanics.py`); deaths, defensives,
pots, parses and progression work on any boss.

---

## Installation

You need **Windows 10 or 11** and a free **Warcraft Logs account**.

Raid Review is portable: there's nothing to install.

1. Download **`RaidReview-<version>.zip`** from the
   [latest release](https://github.com/roberthlombardi/raid-review-app/releases/latest).
2. Right-click it → **Extract All…** and put the **Raid Review** folder anywhere you like (e.g. your Documents).
3. Open the folder and run **Raid Review.exe**. Windows may show *"Windows protected your PC"* because the app
   isn't code-signed: click **More info → Run anyway**. To start it from the Start menu or taskbar, right-click
   the exe → **Pin to Start** / **Pin to taskbar**.
4. Raid Review opens on its welcome page and walks you through the rest (below).

Raid Review uses Microsoft's **WebView2** runtime to show its window. It's built into Windows 11 and comes with
Microsoft Edge on Windows 10; if it's missing, the app says so and opens the download page.

---

## First run

1. **Connect to Warcraft Logs.** The app reads logs through your own (free) Warcraft Logs API client:
   - Open [warcraftlogs.com/api/clients](https://www.warcraftlogs.com/api/clients) and press **Create Client**.
   - Name: anything (e.g. *Raid Review*). Redirect URL, exactly: `http://127.0.0.1:47820/auth/wcl/callback`
     (the welcome page has a **Copy** button for it).
   - Paste the **client ID** and **client secret** into the welcome page and press **Connect**. The app checks
     them with Warcraft Logs and saves them on your computer.
2. **Add your guild.** Paste a link to one of your guild's Warcraft Logs reports and press **Add guild**. The guild
   (name, realm, region) is read from the log, and all of the guild's logs in that raid are imported in the
   background (progress shows on **Ingest** in the sidebar).
3. Optional: **Ingest → Sign in with Warcraft Logs** shows your guild's newest logs (private and unlisted ones too).
   Turn on **Auto-import new logs** there to have them imported by themselves.

Add more guilds any time from the guild menu at the top of the sidebar. Only **Mythic** pulls are imported.

### Live mode (optional)

Live mode (in the Ingest menu) imports new pulls every minute while you raid. If you log combat yourself, it
also watches WoW's combat log folder and fetches a pull from Warcraft Logs as soon as it ends. When WoW isn't
installed in the default place, add this line to `%LOCALAPPDATA%\RaidReview\.env` (Notepad is fine) and restart
the app:

```
WOW_LOGS_DIR=D:\Games\World of Warcraft\_retail_\Logs
```

---

## Updating

When a new version is out, **Update available** shows at the bottom of the sidebar (the app checks once a day).
Click it and download the new zip. Close Raid Review, delete the old **Raid Review** folder and extract the new
one in its place (re-pin it if you had pinned the old exe). Your guilds, data and Warcraft Logs client are kept,
because they live outside the app folder (below), and database changes are applied by themselves at the next start.

**Coming from the setup version (0.1.0 or 0.1.1)?** Extract the zip as above, then uninstall the old version in
*Settings → Apps → Installed apps → Raid Review*. The portable app uses the same data folder, so your guilds and
Warcraft Logs client carry over. (0.1.0 has no update notice, so it won't tell you about new versions.)

---

## Where your data lives

Not in the app folder: everything is in `%LOCALAPPDATA%\RaidReview`, so replacing or moving the app folder keeps it.

| What | Where |
|---|---|
| A guild's database | `guilds\<guild>\raidreview.db` |
| Tracked guilds | `guilds.json` |
| Your Warcraft Logs API client | `.env` |
| Log file | `app.log` |
| Warcraft Logs cache (safe to delete) | `wcl_cache.db` |
| Warcraft Logs sign-in | `wcl_user_token.json` (**Sign out** in the Ingest menu deletes it) |
| Talent / item names from Raidbots | `game_data\` |

**Remove:** delete the **Raid Review** folder. To remove your data too, delete `%LOCALAPPDATA%\RaidReview`.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| It won't start, or closes right away | Extract the zip first (**Extract All…**): running the exe from inside the zip doesn't work |
| The window opens blank, or not at all | Install the WebView2 runtime; check `%LOCALAPPDATA%\RaidReview\app.log` |
| *Warcraft Logs didn't accept that client ID and secret* | Copy both again from warcraftlogs.com/api/clients (the secret is shown only when the client is created; make a new client if it's lost) |
| *redirect_uri mismatch* when signing in | The API client's redirect URL must be exactly `http://127.0.0.1:47820/auth/wcl/callback` |
| *Raid Review is already running* | Another copy is open (look for *Raid Review* in Task Manager) |
| *That's a personal log* when adding a guild | Paste a log uploaded to the guild, not a personal one |
| Warcraft Logs says you're out of points | The API allows a set number of points per hour; imports resume later. Re-imports mostly come from the cache |

---

## Development

- **[docs/development.md](docs/development.md)** — stack, import pipeline, pages, WCL quirks, data model, commands, architecture
- **[docs/data-rules.md](docs/data-rules.md)** — how deaths, wipes, mechanic hits and blame are counted
- **[docs/adding-a-mechanic.md](docs/adding-a-mechanic.md)** — tracking a new boss mechanic

### Run from source

Needs [uv](https://docs.astral.sh/uv/) (`winget install --id astral-sh.uv -e`), which installs Python 3.13 by itself.

```powershell
git clone https://github.com/roberthlombardi/raid-review-app.git
cd raid-review-app
uv sync
uv run python -m app.desktop
```

The welcome page asks for the Warcraft Logs client as in the portable app (or put `WCL_CLIENT_ID` and
`WCL_CLIENT_SECRET` in a `.env` in the repo, see `.env.example`). Run from source, the app keeps its data in
`%LOCALAPPDATA%\RaidReviewLocal`, apart from the portable app's. `scripts\install-shortcut.ps1` adds a
Start-menu shortcut to the source copy.

Run the tests (no Warcraft Logs credentials needed):

```powershell
uv run pytest -q
```

Run the server with auto-reload in a normal browser while working on pages:

```powershell
uv run uvicorn app.main:app --reload --port 8000
```

### Build the portable app

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build-portable.ps1
```

This makes `dist\RaidReview-<version>.zip`: PyInstaller bundles the app (`packaging\raid-review.spec`), and the
zip holds one **Raid Review** folder with the exe.

**Releasing a version:** raise the version in `pyproject.toml` and `app/__init__.py` (a test checks they match),
build, then make a GitHub release tagged `v<version>` with the zip attached. Running copies see it within a day.

## License

[MIT](LICENSE)
