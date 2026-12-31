# GET /api/bosses and blame-by-hand routes

The app's Bosses page's data (`/live/#/bosses`). Query parameters: `tier_id`, `night`, `boss`
(`docs/api/context.md`). Tested in `tests/test_api_bosses.py`.

Keys: `all_tiers`, `selected_tier_id`, `raid_nights`, `selected_night`, `boss_names`, `selected_boss`,
`sections`. With no tier all lists are empty and `selected_tier_id` is `null`.

`all_tiers`: `{id, name, is_current}`. `sections` is one entry per boss (raid order):
`{boss, pulls, kills, best, furthest, first_kill, chart, nights, end_phase, deaths_by_phase, first_deaths, first_dyers, wipes, lost_pulls, lost_triggers, lost_by, lost_no_player}`.

- `best`: best boss % reached on a wipe (`0.0` kill, `null` when no pull has a percentage).
- `furthest`: furthest phase name reached; `first_kill`: `"<night> (pull <n>)"` or `null`.
- `chart`: `{w, h, points, best, nights, grid, bands, by_phase, top, left, right, bottom}` — SVG geometry
  for progression; each point has `{night, pull, kill, pct, phase, end_phase, duration, lost, x, y}`.
- `nights`: `[{night, pulls, kills, best, avg, furthest}]`; `best` is the lowest and `avg` the mean of the night's `pct`.
- `end_phase` / `deaths_by_phase`: `[[phase name, count], ...]` in phase order.
- `first_deaths`: `[{ability, ability_id, count, share}]`; `first_dyers`: `[{raider, count, wipe_pulls, rate}]`
  where `raider` is `{id, name, role, class_name}` (`raider_data`, as everywhere in the API).
- `lost_pulls`: pulls lost to a wipe trigger:
  `{fight_id, night, pull, at, trigger, raiders, by_hand, cause}` (`at` is `"m:ss"` from pull start;
  `cause` is the trigger's cause text or `null`; `raiders` are player objects; `by_hand` maps raider id
  (string) to note). `lost_triggers`: trigger labels seen; `lost_by`: `[{raider, count, by_hand}]`;
  `lost_no_player`: `[[cause, count], ...]` (`cause` `null` = unknown, for the owner's VOD).

## Blame by hand

Only a pull lost to a wipe trigger, on the difficulty the visitor looks at, can be blamed. The app's Bosses
page asks for these; each answers JSON.

- `GET /bosses/blame/candidates?fight_id=<id>` → `{"players": [{id, name, class_name, carrier, blamed}]}`.
  `404` when the fight isn't such a lost pull of the shown difficulty.
- `POST /bosses/blame` JSON `{"fight_id": <id>, "raider_ids": [<id>, ...], "note": "..."}` → `{"ok": true}`.
  `404` as above; `400` `{"detail": "Only a pull lost to a wipe trigger can be blamed by hand."}` when the
  pull isn't a lost pull; `422` when `fight_id` is missing.
- `POST /bosses/blame/remove` JSON `{"fight_id": <id>, "raider_ids": [<id>, ...]}` → `{"ok": true}` (same
  refusals).
