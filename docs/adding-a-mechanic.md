# Adding a boss mechanic (the workflow that worked)

1. `boss_abilities.py "<boss>"` → candidate IDs (damage and debuff lists).
2. Check guides (Wowhead / Warcraft Wiki / Method / Icy Veins) for what the mechanic does.
3. `ability_patterns.py` to confirm behaviour: players per instant (2 at once = collision),
   tick gaps (DoT vs hit), time in pull (phase), whether ~everyone is hit (unavoidable → skip).
   If position matters, player x/y come from **Casts** events with `includeResources: true`
   (only approximate: last cast can be 1–2 s old).
4. Add/adjust the `Mechanic(...)` in `BOSS_MECHANICS` with a comment on how it was verified.
5. Back up → `reimport_all.py` → `check_mechanics.py` → screenshot → update docs/development.md → commit.
6. Report per-player numbers and how the rule counts; ask if anything is a judgement call.
