# GET /api/mechanics

The app's Mechanics page's data (`/live/#/mechanics`). Query parameters: `tier_id`, `night`, `boss`
(`docs/api/context.md`). Tested in `tests/test_api_bosses.py`.

Same filter keys as `/api/bosses`: `all_tiers`, `selected_tier_id`, `raid_nights`, `selected_night`,
`boss_names`, `selected_boss`, `sections`. With no tier: empty lists, `selected_tier_id: null`.

`all_tiers`: `{id, name, is_current}`. `boss_names` lists only bosses with tracked mechanics and pulls of the
shown difficulty.

Each section: `{boss, mechanics, rows, totals}`:

- `mechanics`: `[{key, label, note}]` — the tracked mechanics of that boss, as defined in `app/mechanics.py`.
- `rows`: `[{raider, pulls, counts, total, per_pull, damage, damage_by, damage_per_pull}]`, sorted by
  `total` descending then name. `raider` is `{id, name, role, class_name, spec_name, is_active}`;
  `counts` maps mechanic key to hits (or `null` when the raider's role is excluded from that mechanic in
  every pull they played; `null` is left out of the total); `damage_by` maps mechanic key to avoidable
  damage; `per_pull` / `damage_per_pull` are `null` when the raider has no pulls.
- `totals`: mechanic key → total hits across raiders.

Every hit counts (only same-millisecond records are one hit, plus each mechanic's own
`application_gap_ms` rule), per `docs/data-rules.md`.
