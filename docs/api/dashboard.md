# GET /api/dashboard

What the app's Dashboard page (`/live/#/dashboard`) is built from; there is no `/dashboard/stats` any more
(it went with the server-rendered pages on 2026-12-31). Query parameters: `tier_id`, `night`, `boss` (see
`docs/api/context.md`). Tested in `tests/test_api_dashboard.py`.

Keys: `tier`, `all_tiers`, `selected_tier_id`, `raiders`, `hidden_raiders`, `s`, `min_pulls`,
`raid_nights`, `selected_night`, `boss_names`, `selected_boss`.

- `tier`: `{id, name, wcl_zone_id, is_current, start_date, end_date}` (dates ISO strings or `null`), or
  `null` when no tier matches. `all_tiers` lists every tier in that shape.
- `raiders`: active raiders ordered by role (tank, healer, dps) then name:
  `{id, name, role, class_name, spec_name, is_active}`. `hidden_raiders`: the inactive ones, same shape.
- `raid_nights`: the tier's raid nights (`YYYY-MM-DD`), most recent first; `boss_names`: bosses in the tier,
  in raid order, narrowed to the selected night when one is given.
- `min_pulls`: wipe pulls a raider needs before death/pull is colour-ranked (10).
- `s`: per-raider stats keyed by raider
  id as a string (`pulls`, `wipe_pulls`, `deaths`, `death_rate`, `defs`, `def_rate`, `pots`, `pot_rate`,
  `avoidable`, `avoidable_rate`, `wipes_caused`, `death_colors`), plus `summary`:
  `{nights, pulls, killed: "kills/bosses", raid_death_rate}`. Empty `{}` when there is no tier.
  Rates are per wipe pull; `wipes_caused` and the defensive/pot counts follow the `rr_deaths` cookie's
  "wipe at N deaths" rule (default `DEFAULT_DEATH_LIMIT`).

## The Tiers page's form route

The app's Tiers page (`/live/#/tiers`) asks for `POST /tiers/{tier_id}/set-current`: that tier becomes the one
every page shows by default, and the answer is `{"ok": true, "name": <tier name>}`; an unknown id answers `404`
and changes nothing. There is no `/tiers` page any more (it went with the server-rendered pages on
2026-12-31).
