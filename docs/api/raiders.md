# GET /api/raiders/{raider_id} and GET /api/tools

Tested in `tests/test_api_raiders.py`.

## GET /api/raiders/{raider_id}

What the app's raider page (`/live/#/raiders/<id>`) is built from; the HTML page that was there is gone
(see the end of this file). Query parameters: `tier_id` (default current
tier); `night` and `boss` are not taken here. Unknown id: `404`.

Keys: `raider`, `tier`, `boss_summary`, `parse_rows`, `death_timeline`, `mechanic_groups`, `night_trend`,
`header`, `cast_timeline`, `chart_labels`, `chart_data`, `raid_nights`, `boss_names`, `boss_nights`,
`all_tiers`, `selected_tier_id`.

- `raider`: `{id, name, role, class_name, spec_name, is_active}`.
- `tier`: `{id, name, is_current}` or `null`; `all_tiers`: same shape, every tier.
- `header`: `{pulls, death_rate, raid_rate, tone, hits_per_pull, defs_per_pull}` — rates `null` when no
  pull; `tone` picks the colour (`"good"`, `"warn"`, `"bad"`, or `""` when either rate is `null`).
- `boss_summary`: `[{boss_name, pulls, night_pulls, wipes, night_wipes, raid_rate, deaths, night_deaths, caused, night_caused, nights}]`
  in raid order, only bosses the raider played (`night_pulls` etc. map night to count; `nights` newest first).
- `night_trend`: `[{night, deaths, wipes, pulls, hits, damage, death_rate, hit_rate, damage_rate, bar}]`;
  `chart_labels` / `chart_data`: deaths per week (`YYYY-Www`).
- `parse_rows`: `[{boss_name, nights, kills}]` per boss the raider pulled, oldest kill first; each kill:
  `{parse, ilvl_parse, amount, metric, spec, night, link}` (empty when none).
- `death_timeline`: `[{date, boss, pull, is_kill, ability, ability_id, last_hits, link, survival_abilities}]`
  — one entry per counted death (`survival_abilities` is `[[ability, seconds before death], ...]`).
- `mechanic_groups`: `[{boss, key, mechanic, note, ability_id, hits}]` in boss raid order, then each boss's
  rule order; each hit:
  `{date, boss, pull, key, mechanic, note, ability_id, at, damage, detail, link}` (plus `twice` /
  `copy_damage` on hits shared with another column; `damage`/`detail` `null` where none; grouping keys
  `_sort` are never sent).
- `cast_timeline`: `[{date, boss, pull, type, ability, ability_id, count, link, heal_amount, is_overheal, instances}]`
  — defensive and other tool casts; `heal_amount` is a formatted string (`"1.2M"`, `"340K"`) or `null`;
  `instances` are `[{heal_amount, is_overheal, link}]` for multi-use healing abilities (else `[]`); `link`
  is a Warcraft Logs deep link (`https://www.warcraftlogs.com/reports/<code>#fight=..&start=..&end=..`).
- `raid_nights`: all raid nights of the tier (every difficulty); `boss_names`: the bosses of `boss_summary` (those the raider pulled) in raid
  order (shown difficulty); `boss_nights`: `{boss: [nights]}`.

## The raider's form routes

The app's raider page and Dashboard ask for these; each answers small JSON, never a redirect:

- `POST /raiders/{raider_id}/hide` → `{"ok": true}`: leaves the raider out of the pages (`is_active`
  false; they move to `hidden_raiders` on `/api/dashboard`). `404` unknown id.
- `POST /raiders/{raider_id}/reactivate` → `{"ok": true}`: brings them back. `404` unknown id.
- `POST /raiders/{raider_id}/update`, form fields `role` and `spec_name` → `{"ok": true}`: sets them by
  hand; an empty field is left as it is. `404` unknown id.

Gone with the server-rendered pages (2026-12-31): the HTML page `GET /raiders/{id}` and
`POST /raiders/{id}/delete`; both answer `404`.

## GET /api/tools

The app's Defensives page's data (`/live/#/defensives`). Query parameters: `filter` (default `defensives`;
also `hp_pots`, `utility`; an unknown filter gives empty rows), `tier_id`, `night`, `boss`, plus the
`rr_deaths` cookie rule.

Keys: `tier`, `all_tiers`, `selected_tier_id`, `filter`, `rows`, `boss_names`, `raid_nights`,
`selected_night`, `selected_boss`. `tier` / `all_tiers` entries are `{id, name, is_current}`; `tier` is
`null` when none matches.

Row shapes by filter (sorted as the page sorts them):

- `defensives`: `{raider, raider_id, class_name, role, total, top_abilities, per_fight, total_heal, avg_heal}`
  — `raider` name only (not the player object); `top_abilities` e.g. `["Feint ×3", "Evasion ×2"]`;
  `per_fight` is always a string (`"0.8"`); `total_heal` / `avg_heal` are sent on every filter and
  `null` where nothing was healed.
- `hp_pots`: same row, `total_heal` / `avg_heal` filled.
- `utility`: `{raider, pulls, interrupts, dispels, interrupts_pp, dispels_pp, top_interrupts, top_dispels}` —
  `raider` is the player object here (`{id, name, class_name, role}`); `interrupts_pp` / `dispels_pp` are per
  pull, rounded to three decimals at most (`null` when the raider has no pulls; owner, 2026-12-31);
  `top_interrupts` / `top_dispels` are the three most common targets (`["<name> ×<n>", ...]`).

## GET /api/raiders/{raider_id}/improve/result

An Improve analysis's stored state, as JSON, without starting or advancing one. Query parameter `boss`
(required, `422` without it). Unknown raider or never asked: `{"status": "none"}`.

Other states carry `{status, message, updated_at, new_pulls}` (`new_pulls` is `null` while queued or running,
and counts pulls since the analysis for the shown difficulty when done or failed); `status` is one of
`queued`, `running`, `failed`, `done`. `done` adds `result`: the stored analysis JSON document, or `null`
when the stored text isn't JSON. Hosted, an analysis cut off past its lease is marked `failed` before it is
read. The state route `GET /raiders/{raider_id}/improve?boss=<name>` answers the same without the result
(`{status, message, updated_at, new_pulls}`, plus `start: true` hosted for a queued analysis nothing blocks):
the app's Improve tab reads it first and this route when the state is `done`, and renders the result itself
(`web/src/app/raider/improve/`; nothing of Improve is rendered by the server since 2026-12-31).
`POST /raiders/{raider_id}/improve` with JSON `{"boss": "<name>"}` starts or updates the analysis
(`docs/api/improve.md`).
