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

## Design decisions and WCL quirks

These are non-obvious and will burn you if ignored.

**Deaths**
- Deaths are fetched via `dataType: DamageTaken` with `overkill > 0` — NOT `dataType: Deaths` (that returns `ability_id=0` and is useless).
- Only the **first 2 unique raiders** per pull are stored. Everything after the 2nd death (defensives, pots, further deaths) is discarded — the 2-death cutoff is calculated from raw WCL events, not the stored deaths.
- A raider can only appear once per pull in the deaths table (dedup on raider+pull).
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

**Do not re-add:** Netherwalk (removed from game), Anti-Magic Zone and Darkness (raid externals, not personal), Flash Heal (replaced by Protective Light buff tracking).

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
