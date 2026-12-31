# The site's JSON API for the Angular app

The Angular app (`web/`, served at `/live/`) is the interface, hosted and desktop alike; its pages read their
data from the same site as JSON, with the visitor's cookies: the shown guild, the shown difficulty and (hosted,
once officers exist) their sign-in. The endpoints under `/api/...` did not change when the server-rendered pages
were removed (2026-12-31): each is what an app page is built from, and nothing else.

All answers are plain data: JSON's own types only, already ready for `JSON.stringify`, with the visitor's
session applied. The context builders live in `app/routers/*.py`; the JSON routes return `plain_data(...)` or
the builder's return value directly, with no `request` or template helpers. Flash messages are gone: the form
routes the app kept answer small JSON (`docs/api/raiders.md`, `docs/api/dashboard.md`), and the welcome page's
Warcraft Logs sign-in comes back with `?wcl=<outcome>` in the address (`signed-in`, `cancelled`, `failed`), as
the app's Ingest page does.

## Rules that hold for every endpoint

- **Session.** The visitor's guild, difficulty (Heroic or Mythic) and the "wipe at N deaths" cookie
  (`rr_deaths`, app/death_limit.py) apply. A page's session only sees the shown difficulty's pulls.
- **Refusals.** No guild tracked yet: every path outside the welcome page's set (`/welcome`, `/live/` and what
  they need) answers `409` `{"detail": "No guild is tracked yet."}`. Hosted, once officers exist: no valid
  sign-in answers `401` (pages redirect to `/auth/login`), and a temporary password answers `403` until
  `/auth/password` is used. Before officers exist the access-key gate answers `403` with a plain sentence. A
  signed-in officer who is not an admin gets `403` for the combat-log watcher's `POST /wcl/live/pull-ended`
  and for the rule tester's `/api/rule-tester/…` (the app itself, `/live/`, is for every officer; only its
  watcher and rule-tester routes are admin-only).
- **Filters.** `tier_id` (default: the current tier), `night` (`YYYY-MM-DD`, default all) and `boss` (exact
  boss name, default all) are query parameters on every page-data endpoint that takes filters. A tier that
  doesn't exist gives the "no tier" answer (`tier: null`, empty rows and filters), not an error.
- **Difficulty.** `POST /view/difficulty` with `{"difficulty": 4}` (Heroic) or `{"difficulty": 5}`
  (Mythic) stores the visitor's choice in their session and answers
  `{"ok": true, "difficulty": 4, "name": "Heroic"}`. Any other id answers `400`. Names only ever appear
  in full ("Heroic", "Mythic"); the ids are for the API.
- **Guild.** `POST /guilds/select` with `{"id": "<guild id>"}` stores the visitor's choice (`{"ok": true}`,
  `404` unknown guild). The app's Guilds page's other routes are JSON too (`app/routers/guilds.py`):
  `POST /guilds/add` `{"url": "<a link to one of the guild's logs, or its Warcraft Logs page>"}` →
  `{guild, label, new, queued}` (`400` a link that is neither, `404` Warcraft Logs has no guild with that id,
  `429` hosted when the points are spent); `POST /guilds/label` `{"label": "..."}` → `{"label": "..."}`;
  `POST /guilds/{guild_id}/delete` → `{"ok": true, "warning": <text or null>}` (`404` unknown guild, `409`
  an import of it still running); `GET /guilds/renames` → `{"renames": [{old_name, new_name}]}`, which
  `POST /guilds/renames` and `POST /guilds/renames/remove` (`{"old_name", "new_name"}`) answer too. The
  welcome page's own form, `POST /settings/wcl-client` `{"client_id", "client_secret"}`, answers `{"ok": true}`
  (`400` when Warcraft Logs refuses the client, `403` when the client comes from the environment, as on the
  hosted site).

# GET /api/context

What the app's sidebar and filter bar, on every page, are built from. Tested in `tests/test_api_dashboard.py`.

```json
{
  "guild": {"id": "skitsamma", "label": "Skitsamma"},
  "guilds": [
    {"id": "skitsamma", "label": "Skitsamma", "server": "Tarren Mill", "region": "EU", "wcl_id": 584911, "live": true, "auto": false}
  ],
  "difficulty": {
    "current": 5, "name": "Mythic",
    "options": [
      {"id": 4, "name": "Heroic", "pulls": 7},
      {"id": 5, "name": "Mythic", "pulls": 38}
    ]
  },
  "tiers": [{"id": 3, "name": "Manaforge Omega", "wcl_zone_id": 53, "is_current": true}],
  "officer": {"username": "anna", "is_admin": true}
}
```

- `guild` is `null` when no guild is shown (only reachable without the request gate, e.g. in a builder
  test). `guilds[].live` and `guilds[].auto` are the live-mode and auto-import switches.
- `guilds[].wcl_id` is the guild's id on Warcraft Logs (`null` when it is not known), as it is stored when
  the guild is added: the guild's page there is `https://www.warcraftlogs.com/guild/id/<wcl_id>`, which the
  app's Guilds page links each guild's name to.
- `difficulty.options[].pulls` counts the shown guild's pulls in its current tier for each tracked
  difficulty, whichever one the visitor is looking at; 0 when there is no tier or database.
- `tiers` lists every tier, oldest first, each with its Warcraft Logs zone id (`wcl_zone_id`); the pages' own
  filter bars carry `all_tiers` as `{id, name, is_current}` only.
- `officer` is the signed-in hosted officer, or `null` on the desktop app. Only an admin
  (`is_admin: true`) may open the combat-log watcher (`/live/#/watcher`) or the rule tester
  (`/live/#/rule-tester`, `docs/api/rule-tester.md`), post to `/wcl/live/pull-ended` or read
  `/api/rule-tester/…`.
- Page-data endpoints use their own filter-bar shapes: `dashboard` carries full tier rows
  (`id`, `name`, `wcl_zone_id`, `is_current`, `start_date`, `end_date` ISO or `null`), while `bosses`,
  `mechanics`, `raiders` and `tools` carry `all_tiers` as `{id, name, is_current}`; all include
  `selected_tier_id`.
