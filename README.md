# Raid Review

Performance tracking tool for a WoW mythic raid guild. Officers paste a WarcraftLogs report link; the app fetches fights, deaths (first 2 per pull), and defensive/HP-pot usage automatically. Browse a dashboard, per-raider views, and deep-linked tool-check tables.

---

## Pre-flight checklist — complete in order before running anything

### Tools to install

- [ ] **Python 3.11+**
      [python.org/downloads](https://www.python.org/downloads/) — verify with `python3 --version`

- [ ] **Git**
      [git-scm.com/downloads](https://git-scm.com/downloads) — verify with `git --version`

- [ ] **Azure CLI**
      [learn.microsoft.com/cli/azure/install-azure-cli](https://learn.microsoft.com/en-us/cli/azure/install-azure-cli) — verify with `az --version`
      Bicep support ships with `az` and auto-installs on first use. You can also pre-install it with `az bicep install`.

### Accounts and credentials

- [ ] **Azure subscription access**
      Log in: `az login`
      Set the correct subscription: `az account set --subscription <subscription-id>`

- [ ] **WarcraftLogs API client**
  1. Log in to [www.warcraftlogs.com](https://www.warcraftlogs.com)
  2. Go to [warcraftlogs.com/api/clients](https://www.warcraftlogs.com/api/clients)
  3. Create a new client. The redirect URI can be anything (e.g. `http://localhost`) — it is not used.
  4. Note the **Client ID** and **Client Secret** — you will need them in `.env`.

---

## Local development setup (Step 1)

```bash
# 1. Enter the project folder
cd raid-review-app

# 2. Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Create your .env from the example
cp .env.example .env
# Edit .env — fill in DATABASE_URL, WCL_CLIENT_ID, WCL_CLIENT_SECRET, SECRET_KEY, APP_PASSWORD
```

Generate a SECRET_KEY:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

---

## Deploy the database — Azure PostgreSQL (Step 2)

Find your current public IP:

```bash
curl -s https://api.ipify.org
```

Create a resource group if you don't have one:

```bash
az group create --name rg-raidreview --location swedencentral
```

Deploy PostgreSQL (replace values):

```bash
az deployment group create \
  --resource-group rg-raidreview \
  --template-file infra/db.bicep \
  --parameters suffix=YOUR_SUFFIX \
               dbAdminPassword='YourSecureP@ssw0rd!' \
               localIpAddress=$(curl -s https://api.ipify.org)
```

The deployment output includes `serverFqdn` and a ready-to-paste `connectionString`.
Copy the `connectionString` value into `DATABASE_URL` in your `.env`.

> **Note:** The database takes 3–5 minutes to provision.

---

## Create the schema (Step 3)

```bash
alembic upgrade head
```

Verify tables were created by connecting to the database with `psql`, Azure Data Studio, or DBeaver.

---

## Run locally (Steps 4–9)

```bash
uvicorn app.main:app --reload --port 8000
```

Open [http://localhost:8000](http://localhost:8000) and log in with the `APP_PASSWORD` from `.env`.

**Ingest a real report:** go to `/ingest`, paste a WarcraftLogs URL, and click "Fetch & ingest".

---

## Run the test suite

```bash
pytest -v
```

Tests use an in-memory SQLite database and mock the WCL API client — no live database or credentials needed.

---

## Deploy to Azure App Service (Step 10)

Once the app works locally, deploy it:

```bash
az deployment group create \
  --resource-group rg-raidreview \
  --template-file infra/app.bicep \
  --parameters suffix=YOUR_SUFFIX \
               databaseUrl='postgresql://...' \
               wclClientId='...' \
               wclClientSecret='...' \
               secretKey='...' \
               appPassword='...'
```

Then deploy the app code:

```bash
az webapp up \
  --name app-raidreview-YOUR_SUFFIX \
  --resource-group rg-raidreview \
  --runtime PYTHON:3.11
```

**Important:** After deployment, add the App Service's outbound IPs to the PostgreSQL firewall:

```bash
# Get outbound IPs
az webapp show --name app-raidreview-YOUR_SUFFIX --resource-group rg-raidreview \
  --query outboundIpAddresses -o tsv

# Add each IP as a firewall rule on the PostgreSQL server
az postgres flexible-server firewall-rule create \
  --resource-group rg-raidreview \
  --name pgserver-raidreview-YOUR_SUFFIX \
  --rule-name AllowAppService1 \
  --start-ip-address <IP> --end-ip-address <IP>
```

Run migrations against the production database:

```bash
DATABASE_URL='postgresql://...' alembic upgrade head
```

---

## Adding HP pot ability IDs

The default list seeds Healthstone (ID 5512) but does NOT include current-expansion health potion IDs, which change every major patch. To add more:

1. Find the spell ID on [wowhead.com](https://www.wowhead.com) or from a WCL log.
2. Insert a row directly:
   ```sql
   INSERT INTO tracked_abilities (ability_id, ability_name, category)
   VALUES (12345, 'Potion of the Dying Dawn', 'hp_pot');
   ```
   Or simply add it to the `_DEFAULT_ABILITIES` list in `app/main.py` and delete the `tracked_abilities` table rows to trigger a re-seed on next startup.

---

## Data model summary

| Table               | Purpose                                                                                   |
| ------------------- | ----------------------------------------------------------------------------------------- |
| `tiers`             | One row per WCL zone (auto-created on ingest). Set `is_current=true` for the active tier. |
| `raiders`           | One row per player. Class auto-detected from WCL; role/spec set manually in the UI.       |
| `reports`           | One row per ingested WCL report code. Never overwritten.                                  |
| `fights`            | One row per mythic boss attempt in a report.                                              |
| `deaths`            | First 2 deaths per fight only. Cascade deaths (3+) are discarded at ingestion time.       |
| `cast_events`       | Every cast of a tracked ability (defensive CD or HP pot) per fight.                       |
| `tracked_abilities` | Configurable list of ability IDs the ingestion pipeline watches.                          |
| `raider_notes`      | Officer comments and focus areas. Never touched by ingestion.                             |
| `raider_status`     | 🟢/🟡/🔴 per raider. Never set automatically.                                             |

---

## Cost estimate (Azure, monthly)

| Resource                   | SKU              | ~USD/month |
| -------------------------- | ---------------- | ---------- |
| App Service                | Basic B1 (Linux) | ~$13       |
| PostgreSQL Flexible Server | Burstable B1ms   | ~$12       |
| **Total**                  |                  | **~$25**   |

Both are always-on dedicated instances — no spin-down or weekly pausing.
