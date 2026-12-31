# Established data rules

Agreed with the owner. Don't change them silently: a change to a counting rule is the owner's call.

**Deaths**
- *Who/when* comes from WCL `dataType: Deaths`. Never infer deaths from `overkill > 0`
  (35% of pulls were wrong that way). Killing ability = nearest overkill hit (±1.5 s), else last hit.
- **Spirit of Redemption** (Holy Priest, buff 27827) **counts as a death** when it procs, but **not toward the 2
  deaths that lose a pull** (owner, 2026-10-26): stored with `death_order` 0, left out of both cutoffs.
- **"A pull is lost after 2 deaths"** is the agreed rule and the default everywhere. **Wipe at 1-5 deaths** (owner,
  2026-10-29): the filter bar's *Wipe at* dropdown (session cookie `rr_deaths`, `app/death_limit.py`) recounts every
  page at that limit; everything below that says "2nd death" means the limit-th then. The import stores the
  **first 5 deaths** per pull (a battle-rezzed player dying again is a second death and counts toward the limit, owner 2026-10-30) (`MAX_DEATH_LIMIT`, plus any SoR before the 5th; `deaths.counts_from` =
  the limit it counts from), defensives/pots up to the 5th death event (`cast_events.deaths_before`), and every wipe
  trigger before the 5th death (`fights.lost_from_deaths`); each limit is cut at query time (`counted_deaths`,
  `counted_casts`, `trigger_counts`, `pull_cutoffs(..., limit)`). The Improve tab stays at 2. **A wipe trigger
  (viper) loses the pull at every limit** once it came before the limit-th death (owner, 2026-10-29: "if viper
  spawned it's a loss 100%"); a higher limit never ignores it, so hits after a viper never count.
- **One cutoff (owner, 2026-10-30; was two since 10-23):** deaths, defensives/pots and mechanics all stop at the
  limit-th death *event*. A player who dies, gets battle-rezzed and dies again is counted twice (10-29 #5: Corvane,
  Caustic Waves then Falling Debris).
- Death counts exclude **kill pulls** and **wipe-wipe** mass deaths (5+ to the same ability in 1.5 s),
  and deaths to **raid-wipe mechanics** (`WIPE_ABILITY_IDS` in ingestion: Ula'tek's Unchecked Rage),
  flagged `is_wipe_wipe` the same way.
- **Wipe triggers** (`WIPE_TRIGGERS` in `app/mechanics.py`, owner 2026-10-24): a pull is also lost when a trigger
  NPC appears — Ula'tek: a viper in Stage One/Two (not intermission/Stage Three) — or an NPC finishes its nth cast
  (`cast_id`, `nth_cast`) — Ula'tek: a Doomscale Warden's **2nd** Writhing Gestation in Stage Two (owner 2026-10-25;
  the 1st comes on every kill; nobody blamed) — or Malacrass: **Eternal Nightfall** finishing (owner
  2026-12-31; the shield must be broken and the cast kicked; nobody blamed; trigger `nightfall`). Two triggers in one pull: the earlier counts. Found by the viper's first hit
  (`fetch_first_hits`); moment = `fights.lost_at_ms` (the egg's end when one is found, else the first hit / the cast),
  compared with the limit-th death for every pull (`lost_from_deaths` = 1 + the deaths up to that moment; owner
  2026-10-30, was the first hit: a carrier killed by their own hatch ~0.1 s after the egg's end counted as a death
  before their viper, and a higher limit could count fewer deaths). Stored only if the first hit came before the 5th
  death: an egg broken by a mass wipe (deaths 1-77 ms after its end, 9 pulls) spawns its viper after everyone died. Nothing after `fights.lost_at_ms` counts at a limit where the trigger counts (deaths, defensives and
  mechanics, all at query time). That includes a carrier killed by the wave that hatched their egg (logged 12 ms-2 s after the egg's end; 44 of 44 by 2026-10-30): **not a counted death** (owner, 2026-10-30: they are already in Wipes caused and the egg column). **Blame only a verified
  cause** (`pull_lost`: Caustic Waves on the carrier — one wave hatching two eggs blames both, owner 2026-10-27; two eggs ending together where the viper appeared → both
  carriers, via player positions — at the slam too, owner 2026-10-26, unless more eggs ended with them); Deadly Venom (venom pool) on the carrier as the egg ended → the carrier (owner 2026-10-27); one egg ended alone where the viper appeared, not at a slam → *cause unknown, check VOD* (owner 2026-10-27: eggs last up to 43 s, so it didn't run out; 10-26 #9 was a wave WCL never logged — blame by hand; the pull is still cut at that egg's end); Spawn alive at Toxic Incubation / Clutch hatched on its spawn spot (Stage Two) / viper where a Spawn's egg lay unpicked (≤ 1 yd) = cause shown, nobody blamed (owner); "at the slam" = ± 100 ms of its cast, and slam-ended eggs never hide a Caustic Waves hatch or a collision; **several vipers at once** (first hit ≤ 1 s after the first; owner 2026-10-27, 10-18 #29) → each judged on its own, every proven cause blamed, causes joined (`merge_losses`; one without a cause adds "cause unknown");
  the rest is "cause unknown" (shown "Cause unknown, check VOD") — never guess: list those pulls (night, pull, time) for the owner to check on the VOD. Blames live in `wipe_blames` (several per pull). **Blame by hand** (owner,
  2026-10-25): on the Bosses page the owner can add players to any pull lost to a wipe trigger, for causes the log can't
  prove (10-25 pull 3: Emberly's Wild Charge past Jorvik broke only his egg). Kept in `manual_blames` (log code +
  WCL fight id + name, survives re-imports), copied into `wipe_blames` with `manual`; counted like automatic ones, shown
  "by hand". **From the VOD** (owner 2026-11-19, no button yet): `manual_blames.removed` takes an automatic blame off
  and `manual_causes` sets the cause (10-25 #27: Isolde died with an egg, *a carrier died with their egg*, nobody
  blamed; the positions had paired Lunavar and Dellaris as a collision). **One rule on every page** (owner, 2026-10-27): on a pull lost to
  a trigger with a `mechanic` (Ula'tek viper -> *egg hatched*), that Mechanics column counts exactly the pull's
  `wipe_blames` (by hand too, tanks included) and nobody else; its other rules apply only to the other pulls.
  All pages count mechanics through `counted_events` (Mechanics page, raider tab, dashboard).
- **The Coiled Altar: orbs blew up** (owner 2026-12-12; trigger `orb`, a *burst* trigger: `orb_bursts` / `orb_pull_lost`).
  Carried orbs: Volatile Venom 1282419 (green) and Mutagenic Venom 1310498 (purple), 5 s each, dropped where the carry ends.
  Every orb that blows up gives the whole raid a Venom Rupture 1299838 stack. A **raid-wide wave** (≥ 8 players, each
  application ≤ 400 ms after the last) loses the pull, **except**: a Sever / Blighted Sever cast 0–1.5 s before it (or
  ≤ 0.3 s after: log order) — the Sever blowing up the orbs it hits; a phase start within 1.5 s — the end of Stage
  One; ≥ 30 stacks at once — Stage One's 172 s time limit (60–99 stacks; a DPS check, nobody's orb). The pull is lost
  at the wave (the first one; none on our 3 kills). Causes: **missed Sever** = the wave comes 9.8–10.5 s after a Sever
  (a purple it missed pops ~10.1 s after the cast; owner's VOD 11-19 #3) → blamed: the purple carrier whose carry ended
  within 150 ms of that cast (hit by it while carrying), else nobody, cause shown; **never the tank** (owner). **Touch** =
  a player's green ended and a purple started ≤ 100 ms later, ≤ 2 s before the wave (walked onto a purple carrying a
  green; owner's VOD 11-19 #1, Alderan) → that player. **Toxic Deluge** (owner 2026-12-12; wiki, Method) = a Toxic Deluge
  1299960 cast ≤ 0.3 s from the wave: the purples left on the ground blew up → nobody. **Near** (owner 2026-12-12;
  wiki, Method) = a carrier within a purple's blast range of another orb at the wave (a purple carried or on the
  ground blows up every orb within **8 yd, 6 yd from the 2026-10-13 hotfix**; purple-purple too) → every such
  carrier. Orbs on the ground (`orb_ground`): every landing (spawn or drop) is an orb cast with its position, one
  per orb NPC instance; a pickup takes the nearest orb of its colour ≤ 4 yd; a Sever takes the orbs in its 45° cone;
  a phase start clears them; a purple older than a Sever 10.5 s ago is gone. **Plus every orb still pulsing** (owner
  2026-12-12): each orb on the ground hits the raid with Coalesced Venom 1282408, a green every 2 s and a purple every
  1 s from its landing (one hit per orb; 95%+ of them matched to an orb). An orb is on the ground while those hits
  come (± 30 ms, gone after 2 missed, counted 3 periods past its last hit), unless a pickup of its colour ≤ 4 yd came
  after its last hit. (The model above loses live orbs: WCL reuses orb NPC instances, 90% of drops land from another
  one, and the Sever cone has no range; 20% of pickups had no orb in it.) Not counted: an orb of the carrier's own
  colour ≤ 4 yd **of where they picked theirs up** (the pile they took it from), and an orb they were already in range
  of **0.7**-1.5 s before (it would have blown up then; carriers come into range 0.06-0.55 s before the wave). Player
  positions: the carry abilities' hits, plus every event with a position in the 6 s before the wave. Checked on normal
  play: the rule names someone at 3.4% of non-wipe moments (1.4% before the pulses), against 57% of the wipes.
  Anything else: *cause unknown, check VOD*. In our logs (to 12-01), before Deluge/Near:
  86 pulls — missed Sever 10 (5 blamed), touch 10, unknown 66. Mechanics column **Orbs blew up** (`orb-wipe`, owner
  2026-12-12): exactly the pull's `wipe_blames` (by hand too, any role), like Ula'tek's egg column; nothing else counts there.
  **Scrubbed mechanic** (owner, 2026-11-02): a mechanic the owner takes off one pull isn't counted there for anyone
  (11-01 pull 25: the tank turned Ula'tek, so the raid's Caustic Waves hits aren't counted; Norrick blamed by hand).
  Kept in `scrubbed_mechanics` (log code + WCL fight id + mechanic key, survives re-imports); `counted_events` and
  validate.py skip it. No button yet: added on request.
  Use `pull_cutoffs` (not just `death_order == 2`) for any new per-pull cutoff. **Blamed players' own hit counts**
  (owner, 2026-10-25): WCL logs the splash / Caustic Waves hit 1-98 ms after the egg's end (= `lost_at_ms`), so a
  blamed player's mechanic events up to 0.5 s after it still count (`mechanic_cutoff`); nobody else's.
- Deaths/pull = deaths ÷ *wipe* pulls the raider was in. The Dashboard's colours rank the raid by that
  rate: the worst fifth red, the next third yellow, the rest green (green at zero; grey under 10 wipe
  pulls); the raider page's badge compares with the raid's rate.
- Same-millisecond deaths keep WCL's event order.

**Pulls & roles** — pulls = pulls the raider was actually in (`fight_players`). A pull the guild holds from two members' logs of one raid is imported once (owner, 2026-12-30; `ingestion.py` `_twin_ids`). Roles are
judged **per pull** (`fight_players.role` from WCL playerDetails) — players swap (Emberly tanked a night).

**Mechanics** (`app/mechanics.py`; details and IDs in docs/development.md)
- Kinds: `damage`, `debuff`, `death` (killing blow), `collision` (debuff on 2+ players at
  once), `carrier-hit` (damage while carrying a debuff) and `blame` (no event of its own: on a pull lost to
  a wipe trigger, the players blamed — `orb-wipe`). Options: `ticks_only`, `skip_ticks`,
  `exclude_roles` (default **tanks not counted**), `carrier_debuff`, `unless_marked` and `after_marked` ((debuff, ms): a record counts only if the player did not, or only if the player did, get that debuff so long before — Gloombomb, owner 2026-12-31), `wave` ((debuff, earliest ms, latest ms): a record counts only that long after the debuff landed on anyone in the pull — Gloombomb's blast comes 4.9 to 5.2 s after the marks) and `not_with` ((ability, ms before, ms after), …: a record beside the player's own record of that ability never counts, whatever the role and whether that record counts — Soul Sever's hit lands Gloombomb's Gravebound, and Soul Sever is its own column; owner 2026-12-31), `first_players` (per pull only the
  first n players hit by an ability count — Ula'tek: first 2 Noxious Splash, first Caustic Waves hatch),
  `soak` (enemy cast id + ability ids: events from 2.5 s before to 0.5 s after that cast are the
  planned soak; cast times stored in `fights.soak_times` — Ula'tek's slam). **Except a collision** (owner,
  2026-10-26): 2 eggs cracking together (stored "collided with …") in the window count; a solo splash there is the soak.
  `same_as` (owner, 2026-10-26, replaces "one mistake, one column"): Ula'tek: every Caustic Waves hit counts
  under Caustic Waves, egg or not. One that hatched an egg is also "egg hatched" (first player per pull); a hit in
  both columns counts **once** in the player's total, damage total, hits/pull and per-night trend. The raider tab
  lists it under both mechanics.
- A **hit** = one event on a player (records of the same millisecond are one hit). Until 2026-12-20 events
  under 3 s apart counted once; the owner had that removed, so a ground effect counts at every tick for
  someone standing in it. **Nothing after the pull's 2nd death** counts. A DoT's ticks don't count where
  the mechanic says so (`skip_ticks`: "1 hit is 1 hit"). The windows of a mechanic's own rules (`same_as`,
  `first_players`, `soak`) stay 3 s (`RULE_WINDOW_MS`).
- **Once per application** (`application_gap_ms`): a damage mechanic's events less than that apart are one
  hit. Outside Fester Burst (owner, 2026-12-20): one fail per time the player got the debuff, however many
  of its ticks landed before they died or immuned; ticks under 10 s apart are one application (they come
  every second, and two applications are never under 21 s apart).
- **Difficulties** (`app/difficulty.py`): Heroic and Mythic pulls are both imported; each visitor looks at
  one at a time (the sidebar's switch). Every rule above counts on both unless the definition names
  `difficulties`. Difficulties are said by name, never by number.
- Raw events are stored; counting happens at query time — so counting-rule changes need
  no re-import, but new/changed IDs do.
- The Mechanics page and each raider's Mechanics tab must agree: both are built from the same
  `counted_events` through `GET /api/mechanics` and `GET /api/raiders/{id}`, which is where to compare them.
- Bosses without mechanics are hidden on the Mechanics page.

**Bosses page** — progress % = WCL `fightPercentage` (0 on kills); chart has 100% at the top,
0% (kill) at the bottom. "Who dies first" = the first **two** deaths of each wipe;
"killed by" = the first death of each wipe.

**Interrupts/dispels** count whole pulls (good plays, no cutoff).

**Parses** — WCL report rankings per kill (`kill_parses`, `wcl.fetch_rankings`, never cached): DPS for damage
dealers, HPS for healers, tanks none. **`timeframe: Historical`** (the % at the kill, like the WCL character page;
Today was 20+ points lower on early kills). Raider page *Parses* tab only — **not on the dashboard** (owner, 2026-10-23).

**Improve tab** (owner, 2026-10-24) — **scope: what raises output**: DPS parse, offensive cooldowns used well, talents,
embellishments, stats; healers ramping before big hits. **Not** mechanics (dodging, dying, avoidable hits, wipes caused):
that's the Mechanics tab. **No defensives or potions** either: everything in the Defensives list (`TrackedAbility`)
is left out of Improve's cooldown checks — a missing defensive goes into that list (`_DEFAULT_ABILITIES`). Trinkets and the "top findings" list were removed (owner, 2026-10-24). **Runs only on request** (boss picked / Update): never on a timer or from imports;
one at a time, ≤ 4 WCL requests in flight (owner, 2026-10-25), waits while an import runs. Reference = 20 best parses of the spec on the boss,
last 14 days, same WCL item-level bracket (DPS / HPS), reused 7 days. Flag a build choice only when ≥ 60% of them agree;
build = "different", never "worse". Spec = the one played most in their latest 30 pulls on the boss; only those pulls
count (owner, 2026-11-02). **Own death** (owner, 2026-11-02): a pull counts for them up to their own death when they
weren't battle-rezzed (no cast of theirs > 1 s after it; `improve_ends`), not on to the 2nd death; after a rez the pull counts on
(the seconds dead before the rez too). A pull that gets shorter than 30 s that way isn't used. **Tanks** (owner, 2026-11-02): DPS references and checks (note: assignments differ), plus
active mitigation uptime **while tanking** = an enemy melee swing (boss or add, any outcome) in the last 3 s — the one
exception to "no defensives"; big tank cooldowns (Shield Wall, Vampiric Blood...) stay out. Store summaries only (no raw events) — the owner doesn't want bloat.
References must be **clean play**: 40 candidates, each scored on several signals vs the others (`clean_play_flags`), left out
at 2+ — never on one signal alone (owner: "playing bad isn't only dying"). Only strategy-independent mechanics count.
Rotation (M2): compare the same stretch of a phase (our median time in it), cooldowns over the whole pull, DoT uptime per
boss (best one), own buffs only; DoT drops = down ≥ 3 s on a boss unit DoTed in the first 20 s (not adds), shown only where
≤ 25% of top kills and ≥ 30% more of their pulls are down, cooldown DoTs left out; always batch WCL fetches per log. Check new metrics against WCL's own tables on a pull or two.
WCL points are the owner's budget (1,000 an hour by Warcraft Logs' own counter, `rateLimitData`, read on 2026-12-24; it had been noted as 3,600): player ids from the log's player list (not playerDetails per pull), whole-raid
tables (shared via the cache), latest 30 pulls only. Measure a new fetch's cost (rateLimitData before/after) before shipping it.

**Boss order** — every page lists bosses in raid order: `RAID_ORDER` (one line per raid, in the game's own names of its encounters) with the `BOSS_ORDER` / `boss_order_key` built from it, in `app/mechanics.py`
(owner, 2026-10-23; The Worldcore added 2026-12-31, `docs/the-worldcore.md`); bosses not in it go last. Use `boss_order_key` for any new boss list.
**Ignored bosses** — `IGNORED_BOSSES` (Nymrissa, Kith'ix: not prog bosses) are **not imported at all**
(skipped in `ingest_report`), so they're in no page or total. Existing pulls were deleted 2026-10-23.
