# Raid Review

Performance tracking tool for a WoW mythic raid guild (MyGuild). Officers paste a WarcraftLogs report link; the app fetches fights, deaths (first 2 per pull), and defensive/HP-pot usage automatically.

**Live app:** https://myguild-raidreview.azurewebsites.net  
**Login:** shared officer password in `.env` → `APP_PASSWORD`

> **Migration in progress:** currently hosted on Azure App Service + Azure PostgreSQL. Moving to GCP.

---

## Stack

- **Backend:** FastAPI + Jinja2 (server-rendered, no frontend build step)
- **Styling:** Bootstrap 5 CDN, vanilla JS
- **Database:** PostgreSQL (Azure Flexible Server B1ms, North Europe)
- **Hosting:** Azure App Service Basic B1 Linux, North Europe — resource group `rg-raidreview`
- **Migrations:** Alembic — 8 migrations applied (001–008)
- **Data source:** WarcraftLogs v2 GraphQL API (OAuth2 client credentials)

---

## Local development

```bash
cd /Users/rombardi/raid-review-app
python3 -m venv .venv
pip install -r requirements.txt

# Start dev server (nohup keeps it running in background)
nohup .venv/bin/uvicorn app.main:app --reload --port 8000 > /tmp/raidreview-dev.log 2>&1 &
```

- Open http://localhost:8000
- Connects directly to the live Azure PostgreSQL DB (firewall rule in place for local IP `31.209.42.65`)
- Check logs: `tail -f /tmp/raidreview-dev.log`
- Kill server: `pkill -f "uvicorn app.main:app"`

**Important:** use `.venv/bin/python` directly — `source .venv/bin/activate && python` does not work in non-interactive shells.

### Run against live DB via script

```bash
cd /Users/rombardi/raid-review-app
.venv/bin/python - <<'EOF'
# your script here
EOF
```

---

## Deploy to Azure

```bash
cd /Users/rombardi/raid-review-app
zip -r /tmp/raidreview.zip . \
  --exclude "*.venv/*" --exclude "*__pycache__*" \
  --exclude "*.pytest_cache*" --exclude ".env" \
  --exclude "*.pyc" --exclude "*.git*" -q

az webapp deploy \
  --name myguild-raidreview \
  --resource-group rg-raidreview \
  --src-path /tmp/raidreview.zip \
  --type zip
```

Migrations run automatically when applied locally — local dev connects directly to Azure PostgreSQL. No separate migration step on deploy.

---

## Migrations

Current chain: `001 → 002 → 003 → 004 → 005 → 006 → 007 → 008`

Next migration: `009_*.py` with `down_revision = "008"`

Apply locally (hits live Azure DB):

```bash
alembic upgrade head
```

---

## Tests

```bash
pytest -v
```

Uses in-memory SQLite and mocks the WCL API — no live DB or credentials needed.

---

## Route inventory

| Router | Endpoints |
|---|---|
| `auth.py` | `GET/POST /login`, `GET /logout` |
| `dashboard.py` | `GET /`, `GET /dashboard`, `GET /dashboard/stats` (JSON), `GET /tiers` |
| `ingest.py` | `GET/POST /ingest`, `POST /ingest/clear-all` |
| `raiders.py` | `GET /raiders/{id}`, `POST /raiders/{id}/hide`, `POST /raiders/{id}/reactivate`, `POST /raiders/{id}/delete`, `POST /raiders/{id}/notes`, `POST /raiders/{id}/update` |
| `tools.py` | `GET /tools` — Defensive Overview page |
| `guide.py` | `GET /guide` — Swedish how-to page |

---

## UI behaviour

### Raider page tabs
- **Overview** (was "Boss Overview"): per-boss pull/death summary table + General Notes card (officer comment + improvements side-by-side). Boss notes edited via modal.
- **Death Timeline:** deaths with last 3 hits in "Killed by" column (chronological, killing blow last and bold); all Wowhead-linked; survival abilities within 30s of death shown.
- **Defensives & Pots:** cast/heal events per pull, grouped by ability.
- ~~Notes~~ tab was removed — merged into Overview.

### General notes
Rows with `boss_name=None` are "general notes" and appear in the Overview tab below the boss table — not a separate tab.

### Hide / delete raider
- **Hide:** "Hide from dashboard" button on raider page sets `is_active=False`. Yellow banner shown on the hidden raider's page. Hidden raiders appear in a collapsed "Hidden raiders (N)" section at the bottom of the dashboard with a Reactivate button.
- **Delete:** `POST /raiders/{id}/delete` endpoint exists but there is **no button in the UI** — intentionally removed because it is too destructive. Only callable directly.

### Dashboard deaths column
- Shows wipe attempts only (`is_kill=False`).
- Badge colour is percentile-based across active raiders: worst 10% = red, 10–40% = yellow, rest = green.
- Hidden raiders (`is_active=False`) are excluded from the percentile calculation.

### Survival abilities window
Defensive casts within **30 seconds before death** in the same fight are shown on the Death Timeline tab.

### Role icons
`/static/role-{tank|healer|dps}.jpg` — 49×49 JPEG, `border-radius: 50%` makes them circular.

---

## Filtering system

All pages share a 3-level cascade: **Tier → Raid Night → Boss**

### Dashboard (`/dashboard`)
- URL params: `?tier_id=X&night=YYYY-MM-DD&boss=BossName`
- Tier change → full page reload (resets night + boss)
- Night/boss changes → `fetch('/dashboard/stats?tier_id=X&night=Y&boss=Z')` — updates table cells in-place, no reload
- `/dashboard/stats` returns JSON: `{death_counts, def_counts, pot_counts, death_colors, boss_names}`

### Raider page (`/raiders/{id}`)
- URL params: `?tier_id=X` (night/boss are client-side only)
- Tier change → full page reload (resets night + boss)
- Night/boss → pure client-side JS using `data-night` and `data-boss` attributes on table rows; `data-nights` (plural, comma-separated) on boss overview rows for night filtering
- Boss dropdown options have `data-nights` to hide irrelevant bosses after night selection

### Session persistence
Filter values persist within the browser tab via `sessionStorage`:
- Keys: `rr_tier_id`, `rr_night`, `rr_boss`
- Changing tier clears night + boss in sessionStorage
- Persists when navigating dashboard → raider → different raider → dashboard

---

## Design decisions and WCL quirks

These are non-obvious and will burn you if ignored.

**Deaths**
- Deaths are fetched via `dataType: DamageTaken` with `overkill > 0` — NOT `dataType: Deaths` (that returns `ability_id=0` and is useless).
- Only the **first 2 unique raiders** per pull are stored. Everything after the 2nd death (defensives, pots, further deaths) is discarded — the 2-death cutoff is calculated from raw WCL events, not the stored deaths.
- A raider can only appear once per pull in the deaths table — if the same raider gets a second `overkill > 0` event on the same pull (e.g. multi-hit or battle-rez scenario), only the first is stored.
- `Death.last_hits` stores a JSON array of up to 3 `DamageTaken` events (amount > 0) before the killing blow, in chronological order. Last entry is the killing blow. Fetched with `target.type = 'Player'` — do NOT add `amount > 0` to the WCL filter, that is invalid syntax and silently returns 0 events.

**Multi-fight WCL fetch**
- The WCL API with multiple `fightIDs` stops pagination at the first fight's boundary. You must fetch **one fight at a time** and merge results. See `fetch_damage_taken_for_fights` in `app/services/wcl.py`.

**Ability data types**
- Defensive CDs: `dataType: Casts`
- HP pots / healthstones: `dataType: Healing` (not Casts — they register as heal events)
- Passive procs (Cheat Death, Cauterize, Protective Light): `dataType: Buffs`, filter `type = 'applybuff'`

**Wipe-wipe detection**
- 5+ player deaths within 3 seconds → each of those deaths is flagged `is_wipe_wipe=True` on the `Death` row. Deaths before the cluster still count toward the 2-death limit. Requires re-ingest to apply.

**Tiers**
- Auto-created from WCL zone ID/name on first ingest. Every ingest sets `is_current=True` on the ingested tier — no manual step needed when a new season starts.

**Role/spec detection**
- Auto-detected from the WCL actor `icon` field (e.g. `"Warrior-Protection"` → tank).

---

## Current tracked abilities

Query live DB: `SELECT ability_name, ability_id, wcl_data_type, spec_filter FROM tracked_abilities ORDER BY ability_name;`

### Defensive CDs (`wcl_data_type=cast`)
| ID | Name |
|---|---|
| 342245 | Alter Time |
| 48707 | Anti-Magic Shell |
| 186265 | Aspect of the Turtle |
| 108271 | Astral Shift |
| 22812 | Barkskin |
| 235313 | Blazing Barrier |
| 1022 | Blessing of Protection |
| 6940 | Blessing of Sacrifice |
| 204018 | Blessing of Spellwarding |
| 198589 | Blur |
| 31224 | Cloak of Shadows |
| 108416 | Dark Pact |
| 19236 | Desperate Prayer |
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
| 48792 | Icebound Fortitude |
| 11426 | Ice Barrier |
| 45438 | Ice Block |
| 414658 | Ice Cold |
| 116849 | Life Cocoon |
| 49039 | Lichborne |
| 363916 | Obsidian Scales |
| 33206 | Pain Suppression |
| 235450 | Prismatic Barrier |
| 97462 | Rallying Cry |
| 53480 | Roar of Sacrifice |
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
| 45182 | Cheat Death |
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

---

## Adding a tracked ability

1. Insert into live DB:

```python
from app.database import SessionLocal
from app.models import TrackedAbility
db = SessionLocal()
db.add(TrackedAbility(
    ability_id=12345,
    ability_name="Name",
    category="defensive_cd",   # or "hp_pot"
    wcl_data_type="cast",      # or "heal" or "buff"
    spec_filter=None           # or "Fury,Arms" etc.
))
db.commit()
```

2. Also add to `_DEFAULT_ABILITIES` in `app/main.py` for fresh deployments:
   - 3-tuple `(id, name, category)` — standard cast defensives
   - 4-tuple `(id, name, category, spec_filter)` — spec-filtered
   - 5-tuple `(id, name, category, spec_filter, wcl_data_type)` — buff/heal types

3. Re-deploy after code changes.
4. Existing ingested reports will NOT pick up new abilities — must re-ingest.

---

## Data model

| Table               | Purpose |
| ------------------- | ------- |
| `tiers`             | One per WCL zone. `is_current` drives default dashboard queries; auto-promoted on every ingest. |
| `raiders`           | One per player. Class/spec/role auto-set from WCL. `is_active=False` hides from dashboard without deleting data. |
| `reports`           | One per WCL report code. Re-ingest supported via force checkbox on `/ingest`. |
| `fights`            | One per mythic boss attempt (difficulty=5). |
| `deaths`            | First 2 unique raiders per pull. `ability_id` links to Wowhead. `last_hits` JSON stores up to 3 prior hits. `is_wipe_wipe` flags cascade deaths. |
| `cast_events`       | Defensive CDs (cast/buff) and HP pots (heal) per fight, with `heal_amount` for pots. |
| `tracked_abilities` | Configurable list. `wcl_data_type` = cast\|heal\|buff. Optional `spec_filter` (comma-separated). |
| `raider_notes`      | Officer comments and improvement notes. Never touched by ingestion. |
| `raider_status`     | Per-raider status indicator. Never set automatically. |

---

## Azure infrastructure

| Resource | Name | SKU | Region |
| -------- | ---- | --- | ------ |
| App Service | `myguild-raidreview` | Basic B1 Linux | North Europe |
| PostgreSQL | `pgserver-raidreview-raidneu1` | Flexible Server B1ms | North Europe |
| Resource group | `rg-raidreview` | — | Sweden Central |

- Subscription: Coruscant 2.0
- DB: `raidreview`, admin: `pgadmin`
- IaC: `infra/db.bicep` (DB), `infra/app.bicep` (App Service)
- Monthly cost: ~$25 USD (App Service ~$13 + PostgreSQL ~$12)
