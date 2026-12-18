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

## Requirements

- **Windows 10 or 11** with the Microsoft Edge **WebView2** runtime (built into Windows 11; on Windows 10 it
  comes with Microsoft Edge, or get it from Microsoft's WebView2 download page)
- **[uv](https://docs.astral.sh/uv/)**, the Python package manager: it installs the right Python (3.13) by itself
- A **Warcraft Logs account** (free)
- Optional: **Git**, to download and update the app

---

## Installation

### 1. Install uv

In PowerShell:

```powershell
winget install --id astral-sh.uv -e
```

(or follow the [uv installation guide](https://docs.astral.sh/uv/getting-started/installation/)). Open a new
PowerShell window afterwards so `uv` is found.

### 2. Download Raid Review

```powershell
git clone https://github.com/roberthlombardi/raid-review-app.git
cd raid-review-app
```

No Git? Use **Code → Download ZIP** on GitHub, unzip it somewhere permanent (for example `Documents\raid-review-app`)
and open PowerShell in that folder.

### 3. Install the dependencies

```powershell
uv sync
```

This creates a `.venv` folder with Python 3.13 and everything the app needs.

### 4. Create a Warcraft Logs API client

The app reads logs through the Warcraft Logs API with your own API client:

1. Sign in on [warcraftlogs.com](https://www.warcraftlogs.com) and open
   **[warcraftlogs.com/api/clients](https://www.warcraftlogs.com/api/clients)**.
2. **Create Client**: any name (e.g. *Raid Review*), and the redirect URL
   `http://127.0.0.1:47820/auth/wcl/callback` — exactly that.
3. Copy the **client ID** and **client secret** it shows.

### 5. Put the credentials in `.env`

```powershell
copy .env.example .env
notepad .env
```

Fill in `WCL_CLIENT_ID` and `WCL_CLIENT_SECRET`, and save. The file stays on your computer (it's in `.gitignore`).

### 6. Add a Start-menu shortcut

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install-shortcut.ps1
```

Then start **Raid Review** from the Start menu. (Without the shortcut: `uv run python -m app.desktop`.)

---

## First run

1. The app opens on a welcome page. Paste a link to one of your guild's Warcraft Logs reports and press
   **Add guild**. The guild (name, realm, region) is read from the log, and all of the guild's logs in that raid
   are imported in the background (progress shows on **Ingest** in the sidebar).
2. Open **Ingest → Sign in with Warcraft Logs** to see your guild's newest logs (private and unlisted ones too)
   and import new ones. Turn on **Auto-import new logs** there to have them imported by themselves.
3. Add more guilds any time from the guild menu at the top of the sidebar.

Only **Mythic** pulls are imported.

### Live mode (optional)

Live mode (in the Ingest menu) imports new pulls every minute while you raid. If you log combat yourself, it
also watches WoW's combat log folder and fetches a pull from Warcraft Logs as soon as it ends. When WoW isn't
installed in the default place, set the folder in `.env`:

```
WOW_LOGS_DIR=D:\Games\World of Warcraft\_retail_\Logs
```

---

## Updating

```powershell
git pull        # or download the new ZIP over the old folder (keep your .env)
uv sync
```

Restart the app. Database changes are applied by themselves at startup; your data is kept.

---

## Where your data lives

Everything is in `%LOCALAPPDATA%\RaidReviewLocal`:

| What | Where |
|---|---|
| A guild's database | `guilds\<guild>\raidreview.db` |
| Tracked guilds | `guilds.json` |
| Log file | `app.log` |
| Warcraft Logs cache (safe to delete) | `wcl_cache.db` |
| Warcraft Logs sign-in | `wcl_user_token.json` (**Sign out** in the Ingest menu deletes it) |
| Talent / item names from Raidbots | `game_data\` |

**Uninstall:** delete the app folder, the *Raid Review* Start-menu shortcut, and `%LOCALAPPDATA%\RaidReviewLocal`.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| The window opens blank, or not at all | Install the WebView2 runtime; check `%LOCALAPPDATA%\RaidReviewLocal\app.log` |
| *redirect_uri mismatch* when signing in | The API client's redirect URL must be exactly `http://127.0.0.1:47820/auth/wcl/callback` |
| The app doesn't start: port 47820 in use | Another copy is already running (look for `pythonw.exe` in Task Manager) |
| *That's a personal log* when adding a guild | Paste a log uploaded to the guild, not a personal one |
| Warcraft Logs says you're out of points | The API allows a set number of points per hour; imports resume later. Re-imports mostly come from the cache |

---

## Development

- **[docs/development.md](docs/development.md)** — stack, import pipeline, pages, WCL quirks, data model, commands, architecture
- **[docs/data-rules.md](docs/data-rules.md)** — how deaths, wipes, mechanic hits and blame are counted
- **[docs/adding-a-mechanic.md](docs/adding-a-mechanic.md)** — tracking a new boss mechanic

Run the tests (no Warcraft Logs credentials needed):

```powershell
uv run pytest -q
```

Run the server with auto-reload in a normal browser while working on pages:

```powershell
uv run uvicorn app.main:app --reload --port 8000
```

## License

[MIT](LICENSE)
