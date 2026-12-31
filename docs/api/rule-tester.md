# The rule tester: `/api/rule-tester/…`

For admins: a signed-in officer who isn't one gets `403` `{"detail": "Only an admin can use the rule tester."}`
(`app/main.py`). The page is the app's `/live/#/rule-tester` (`web/src/app/rule-tester/`). The work is
`app/services/rule_tester.py`; nothing is written to the database but the kept reads (`tester_pulls`).
Tested in `tests/test_rule_tester.py`.

Why the verdicts can be trusted: they come from the engine's own functions (`counted_events`, `pull_rules`,
`one_hit_per_collision`, `hits_in_pulls` in `app/mechanics.py`), the same ones the Mechanics page counts by.

## GET /api/rule-tester/report?q=`<address>`

`q` is a report's address on Warcraft Logs (`#fight=3` included), or a bare code. A report the shown guild has
imported is answered from the site's rows (`source: "imported"`); any other is read from Warcraft Logs
(`source: "warcraft logs"`, which costs points): its pulls as an import would take them (Heroic and Mythic boss
pulls, ignored bosses left out). `fight` is the pull the address names, or `null`.

```json
{
  "source": "imported", "code": "1W7NrTznVb2CF9Dm", "title": "Thursday", "when": "2026-12-18T00:00:00",
  "pulls": [
    {"id": 4812, "wcl_fight_id": 3, "boss": "Ula'tek", "difficulty": "Mythic", "difficulty_id": 5, "kill": false,
     "fight_pct": 37.2, "phase": 2, "duration_ms": 183000, "start_ms": 120000, "imported": true,
     "size": 20, "records": 61, "rules": 9}
  ],
  "fight": 3
}
```

- `id` is the site's own pull (a `Fight`): what `/pull` takes. `size` is its players. A pull read from
  Warcraft Logs has `id: null`; its report carries `when` (UTC) and `zone`.
- `records`: the mechanic records the site holds of the pull. `rules`: the rules the site has for its boss.
- Refusals: `400` "That is not the address of a Warcraft Logs report."; `404` "Warcraft Logs has no report
  with that code."

## GET /api/rule-tester/pull?fight=`<id>`

An imported pull, judged at the wipe limit of the `rr_deaths` cookie (2 unless picked).

```json
{
  "pull": {"id": 4812, "wcl_fight_id": 3, "code": "1W7NrTznVb2CF9Dm", "title": "Thursday", "when": "…",
           "boss": "Ula'tek", "difficulty": "Mythic", "difficulty_id": 5, "kill": false, "fight_pct": 37.2,
           "phase": 2, "start_ms": 120000, "duration_ms": 183000, "size": 20, "imported": true},
  "lost": {"time_ms": 61200, "kind": "death", "text": "its 2nd death"},
  "limit": 2,
  "mechanics": [
    {"key": "sever-p1", "label": "Sever (P1)", "note": "P1 — hit by the frontal Sever",
     "sources": [["damage", 1299684]], "excludes": ["tank"], "application_gap_ms": 0, "ticks_only": false,
     "skip_ticks": false, "carrier_debuff": 0, "first_players": [], "soak": null, "same_as": [], "unless_marked": [], "after_marked": [], "wave": null, "not_with": [],
     "difficulties": []}
  ],
  "players": [{"id": 1, "name": "Anna", "class": "Druid", "role": "dps"}],
  "totals": [{"raider_id": 1, "raider": "Anna", "role": "dps", "hits": {"sever-p1": 1}, "total": 1, "twice": 0,
              "damage": 2550}],
  "deaths": [{"id": 9, "raider_id": 3, "raider": "Bob", "time_ms": 30000, "ability": "Sever",
              "ability_id": 1299684, "order": 1, "counts": true, "wipe_wipe": false, "mechanic": null,
              "counted_as": false}],
  "records": [{"id": 77, "stored": true, "time_ms": 12400, "raider_id": 1, "raider": "Anna", "role": "dps",
               "mechanic": "sever-p1", "label": "Sever (P1)", "ability_id": 1299684, "amount": 2550,
               "detail": null, "verdict": "counted", "reason": null, "note": null, "hit_at_ms": null,
               "blamed": false}]
}
```

- `lost`: when the pull counts as lost (`pull_cutoffs`: its limit-th death, or a wipe trigger that came first).
  `text` is "its 2nd death", or for a trigger (`kind: "trigger"`) its own label ("Viper spawned"), as the site
  words it elsewhere; `cause` is what the site shows of a trigger's cause. `null`: nothing in the pull is cut
  off.
- `mechanics` are the boss's rules, the columns of `totals` as on the Mechanics page (all of them, whatever the
  pull's difficulty; `difficulties` names the ones a rule is tracked on, empty for every tracked difficulty).
- `totals[]` is the Mechanics page's count for this one pull (`hits_in_pulls`): `hits` per rule key, `null`
  where the player's role in the pull isn't counted for the rule; `total` counts a hit that is in two columns
  (`twice`, a rule's `same_as`) once.
- `deaths[]`: `counts` says whether the death counts toward the wipe limit at this limit; `counted_as` that a
  death rule (a killing blow the site tracks) counts it, `mechanic` being that rule's label.
- `records[]` is every `MechanicEvent` of the pull, in time order, with the rule's verdict:
  - `counted`: a hit on the Mechanics page. `note` may qualify it: the player's role isn't counted for the rule
    in this pull ("Not counted for tanks in this pull"), or the rule isn't tracked on this difficulty.
  - `joined`: part of the hit that began at `hit_at_ms` (the same instant, or within a rule's
    `application_gap_ms`).
  - `left out`: not counted; `reason` says which rule left it out (taken off the pull by hand, after the pull
    was lost, the planned soak, not among the first players hit, a collision's raw record, a wipe trigger's
    blame column, a key no rule has any more).
  - `stored: false`: a wipe blame without a record of the player's own; the hit stands at the loss, and its
    `detail` is the cause the site shows.
- `404` "The site holds no such pull."

## GET /api/rule-tester/live?code=`<code>`&fight=`<fight>`

The pull read straight from Warcraft Logs with the site's key (costs points: the report and the pull's events,
in pages) the first time it is opened. The read is then kept in the guild's database (`tester_pulls`, one row
per report code and pull) until an admin removes it from the page (owner, 2026-12-30), so opening the pull
again, and asking for its abilities' records, ask Warcraft Logs for nothing.

```json
{
  "pull": {"id": null, "wcl_fight_id": 3, "code": "1W7NrTznVb2CF9Dm", "title": "Thursday",
           "when": "2026-12-18T19:04:00+00:00", "boss": "Ula'tek", "difficulty": "Mythic", "difficulty_id": 5,
           "kill": false, "fight_pct": 37.2, "phase": 2, "start_ms": 120000, "duration_ms": 183000, "size": 20,
           "imported": false, "records": null, "rules": 9},
  "abilities": [
    {"kind": "damage", "ability_id": 1299684, "name": "Sever", "events": 14, "amount": 71200, "ticks": 0,
     "players": 2, "cast_by": [{"id": 4, "name": "Ula'tek", "kind": "boss", "events": 14, "game_id": null}], "cast_by_more": 0,
     "cast_kind": "boss", "tracked": {"key": "sever-p1", "label": "Sever (P1)",
                                      "note": "P1 — hit by the frontal Sever"}}
  ],
  "events": 2412, "deaths": 2, "read_at": "2026-12-30T18:52:03+00:00",
  "rules": ["…the boss's rules, as `/pull`'s `mechanics`…"]
}
```

- `abilities[]`: every ability that hit the players (damage taken, and debuffs applied), the rules' ones first,
  then what the boss casts. `events` is the raw count on the players (the site's counting may make fewer hits
  of them), `ticks` the periodic ones, `amount` the damage. `cast_by` lists at most four sources by their
  events (`cast_by_more`: how many more), each `boss`, `player`, `npc` or `unknown`; `cast_kind` is the one kind
  or `"mixed"`. `tracked` is the rule that counts the ability on this boss and difficulty, or `null`.
- `events` and `deaths` are counts. `read_at` is when Warcraft Logs was read for this, UTC with its zone.
- Each entry of `cast_by[]` carries `game_id`: the game id of a boss or NPC, which is what a wipe trigger's
  `npc_game_id` names it by (`null` for a player, or when the log gives none).
- `400` "That is not a report code."; `404` "Warcraft Logs has no such pull in that report."

## POST /api/rule-tester/live/read

Body `{"code": "<code>", "fight": <fight>}`. Reads the pull from Warcraft Logs now (costs points), in place of
the kept read, and answers what `GET /live` does. Same refusals.

## POST /api/rule-tester/live/remove

Body `{"code": "<code>", "fight": <fight>}`. Takes the kept read away; nothing else changes.

```json
{"ok": true, "removed": true, "reads": ["…every read still kept, as `/reads`…"]}
```

- `removed` is `false` when none was kept.
- `400` "That is not a report code."

## GET /api/rule-tester/reads

Every read the guild keeps, newest first: what the page lists with *Open* and *Remove*.

```json
{"reads": [
  {"report_code": "1W7NrTznVb2CF9Dm", "wcl_fight_id": 3, "boss": "Ula'tek", "difficulty": "Mythic",
   "events": 2412, "read_at": "2026-12-30T18:52:03+00:00"}
]}
```

- `difficulty` is said by name; `null` for one the site doesn't track.

## GET /api/rule-tester/ability?code=`<code>`&fight=`<fight>`&kind=`damage`|`debuff`&ability_id=`<id>`

One ability's records in that pull, each with what the site's counting does with it. Judged at the wipe limit of
the `rr_deaths` cookie.

```json
{
  "ability": {"kind": "damage", "ability_id": 1299684, "name": "Sever"},
  "tracked": {"…the rule, as `/pull`'s `mechanics`… or null"},
  "lost": {"time_ms": 61200, "text": "its 2nd death"},
  "records": [
    {"time_ms": 12400, "player_id": 1, "player": "Anna", "class": "Druid", "amount": 2550, "tick": false,
     "type": "damage", "source_id": 4, "source": "Ula'tek", "verdict": "counted", "reason": null,
     "hit_at_ms": null}
  ],
  "hits": [{"player_id": 1, "player": "Anna", "hits": 1}],
  "hits_total": 1,
  "note": "Read straight from Warcraft Logs, one ability at a time, with the limit-th death taken from its death events; the roles played, the wipe triggers are judged on imported pulls only."
}
```

- `verdict` and `reason` as on `/pull`. Judged here: a rule's `ticks_only` and `skip_ticks`, its first players,
  the limit-th death (from Warcraft Logs' own death events), and records of the same instant joined (a rule's
  `application_gap_ms` joins for longer). An ability no rule tracks gets the same instant rule alone.
- Not judged here (an imported pull's rows hold them): the roles played, the wipe triggers, soaks when the rule
  has one, and for a rule with `unless_marked`, `after_marked`, `wave` or `not_with` the rule's own conditions
  (marks, the wave, hits beside it). `note` lists them.
- `hits[]`: the hits by the site's counting, per player. `400` for a `kind` that isn't damage or a debuff.

## Refusals from Warcraft Logs

Each is one sentence in `detail`: `429` "Warcraft Logs allows requests again at 21:40." (Stockholm's clock; the
client raises instead of waiting a rate limit out inside a request), `404` "Warcraft Logs has no report with
that code.", `502` "Warcraft Logs did not answer." or "Warcraft Logs refused that request: …" (a GraphQL error),
`504` a timeout. The app shows the sentence as it is (`ApiError.message`).
