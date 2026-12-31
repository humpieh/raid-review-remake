# Adding a boss mechanic (the workflow that worked)

In the site, admins have the **rule tester** (`/live/#/rule-tester`; `docs/api/rule-tester.md`), which does
what steps 1 and 3 need, and shows what the rules of a boss say: paste the address of a report on Warcraft
Logs, pick a pull, *Read this pull from Warcraft Logs* (it costs points) for every ability that hit the
players with its id, what cast it and the rule that tracks it; pick an ability for its records one by one
with what the counting does with each. An imported pull shows every record the site holds of it with the
rule's verdict and why, so a rule can be checked against what it counts. The scripts below still work.

Before any log of a raid exists, `docs/the-worldcore.md` holds what the game's Dungeon Journal says of the next
raid's every ability, with its id and the owner's first look per boss; `scripts/dev/journal_abilities.py` writes
that list from the game's tables.

1. `boss_abilities.py "<boss>"` → candidate IDs (damage and debuff lists).
2. Check guides (Wowhead / Warcraft Wiki / Method / Icy Veins) for what the mechanic does.
3. `ability_patterns.py` to confirm behaviour: players per instant (2 at once = collision),
   tick gaps (DoT vs hit), time in pull (phase), whether ~everyone is hit (unavoidable → skip).
   If position matters, player x/y come from **Casts** events with `includeResources: true`
   (only approximate: last cast can be 1–2 s old).
4. Add/adjust the `Mechanic(...)` in `BOSS_MECHANICS` with a comment on how it was verified.
5. Back up → `reimport_all.py` → check the counts (the app's Mechanics page, `/live/#/mechanics`, against a
   raider's Mechanics tab; `check_mechanics.py`, which read the old pages, went with them on 2026-12-31 —
   `GET /api/mechanics` and `GET /api/raiders/{id}` hold both) → screenshot → update docs/development.md → commit.
6. Report per-player numbers and how the rule counts; ask if anything is a judgement call.
