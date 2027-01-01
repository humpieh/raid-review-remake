# The Worldcore: the prep for Midnight's last raid

Added 31 Dec 2026 (owner: “If prep work for the coming raid can already be started, do that now”). This page
holds what can be known before the guild's first log: the raid and its timing, the order of its bosses (which the
app now knows), the game's own list of every ability with its id (generated below by a tool), and the steps of the
first days. It holds no rules. A rule is written from the guild's own logs and the owner's decisions, in the rule
tester; until then every id below is a candidate.

## The raid

The Worldcore is the last raid of Midnight (Season 3, patch 12.2 “Eclipse”), eight bosses.

**When.** Blizzard's target for the patch is mid-February 2027 (16 Feb in the Americas, 17 Feb in Europe,
“subject to change”, said on 14 Dec 2026). The raid opens with the season shortly after; guides expect the week of
23 Feb 2027. Neither date is announced: check before planning around it.

**The bosses**, in the game's own order (its encounter table, instance 1327). These are the names the combat logs
carry, and the names in `RAID_ORDER`:

1. Azhemoth
2. Keth'rezar, Oblivion's Grasp
3. Forgewatcher Eccutus
4. Vixilath
5. and 6. Gemellus Prime and The Oracle, in either order
7. Echo of Archaedas
8. Xal'atath

The first four come in a fixed order and both of the middle pair must fall before the Echo of Archaedas. Xal'atath
was not on the public test realm, so her entry may change in the release.

## What the app does for a new raid, and what waits for logs

- **Nothing to set up.** The tier is created from the log's zone at the first import and, that log being newer
  than every other the guild holds, it becomes the one the pages show at once (`ingest_report` in
  `app/services/ingestion.py`; owner, 2027-01-01). The Venomous Abyss stays on the Tiers page, one click away,
  and importing its older logs again never moves the pages. Heroic and Mythic pulls are taken alike.
- **The order.** `RAID_ORDER` in `app/mechanics.py` holds the raid's line, so every page lists its bosses in order
  from the first log. If the game's names differ from those written there (a rename, a comma), the fix is that line.
- **Rules wait for logs.** The Mechanics page counts a boss only once a rule exists, and a rule counts from the day
  its ability is among the rule's sources: logs imported before that hold no events of it and must be imported again
  (Ingest page, *Imported* box ticked). So the first evening's pulls show on the Bosses page and the Dashboard, with
  nothing counted, until the rules are written and those logs are imported again.
- **Also to check on day one:** the tracked defensives and potions against patch 12.2's class changes (the
  Defensives page); the raid-wipe abilities (`WIPE_ABILITY_IDS` in `app/services/ingestion.py`), if a boss's wipe
  needs one of its own; the ignored bosses (`IGNORED_BOSSES` in `app/mechanics.py`), if a boss shows in the log as
  several fights.

## The first days

1. Import the night's full log first. A pull is imported once, whichever log holds it, and the log imported first
   keeps the pull.
2. Open the rule checker (`/live/#/rule-tester`, admins): paste the report's address, pick a pull, press *Read this
   pull from Warcraft Logs*. The ability list gives every ability's id, whether it is damage or a debuff, how many
   hits and players it had, and who cast it; a click shows its records with the verdicts the rules would give. The
   read stays until it is removed, so the abilities can be weighed at leisure. Reading a new boss's abilities for
   points is the owner's standing permission, used on non-raid days.
3. Decide, per ability, the questions that settled The Venomous Abyss's rules. Does it hit one or two players who
   could have avoided it (count it), or everyone alike (leave it)? Do tanks take it on purpose (leave tanks out)? Is
   it a debuff that ticks (one hit per application, or every tick)? Does one failure wipe the raid (a wipe trigger
   with blame, or a raid-wipe ability)? Does a failure make the next ones not count (`first_players`)? Does the
   journal say Mythic only (`difficulties`)?
4. Write the rule under the boss's name in `app/mechanics.py`. `docs/adding-a-mechanic.md` has the steps and the
   checks.
5. Import again every log that holds pulls from before the rule.

## First look, boss by boss

From the game's Dungeon Journal alone (the list below). Every id is to confirm in the rule checker, and the verdict
on each is the owner's. **Candidates** are abilities whose text says they hit players who could have avoided them.
**Soaks** are taken on purpose. **Raid-wide** hits everyone and is no one's mistake by itself. **A failure** is one
player's or the raid's miss that hurts everyone: the candidates for a wipe trigger or for blame.

**Azhemoth**: crystals hurled at marked players, a floor that cracks, a second stage in the air.
- Candidates: Crystalline Impact 1310225 (a crystal's landing), Radiant Deluge 1327518 (orbs of azerite), his
  landing 1311557 (players caught beneath), Fractured Earth 1310268 (the fissures left by Rupturing Spikes 1310958
  and Earthfracture Stomp 1310265), Pulsing Core 1315882 (unbound azerite).
- Raid-wide: Crystalline Tremor 1308609 (less with distance), Crystalline Rebound 1308615. Tank: Bonecrumble Slam
  1313406.
- A failure: Crystalline Collision 1310229 (two crystals meet: all players, stunned).
- Mythic by the journal's own text: Shattering Crystals call Explosive Geodes (Explode 1328247, Splintering Shield
  1328249).

**Keth'rezar, Oblivion's Grasp**
- Candidates: Void Bound 1304906 (the arena's edge; it may carry no damage), Consuming Horror 1305304 (a pool),
  Phantasmal Echoes 1308191 and Phantasmal Oblivion 1308484 (caught in their path).
- Soaks: Writhing Madness 1305273 (the orbs), Abyssal Crush 1306935 and Abyssal Assault 1309589 (the fist's centre
  must land on a player).
- A failure: Unchecked Anger 1307546 and Unchecked Rage 1309615 (the centre hit nobody), Phantasmal Wrath 1310880
  (at 100 energy: everyone not Void-Tempered 1310859).

**Forgewatcher Eccutus**
- Candidates: Alignment Blade 1334330 (a line on the marked player), Constellating Arrow 1321081, Cynosure Staff
  1325999 and 1326557 (surges on the floor), Energy Beam 1323851 (Protocol: Forge Order 1321646: a stacking
  debuff), 1319070 (an arcane field), 1319227 (fields sweeping the room).
- Tank: Hammer of Conviction 1319247. Raid-wide: Holographic Crash 1331633, 1318610.
- Many of his spells are still called “Weapons of Order” in the game's spell table; the ids are what matter.

**Vixilath**
- Candidate: Cosmic Miasma 1308363 (Mythic). Soaks: Cosmic Collision 1308158, Void Eruption 1307616.
- A failure: Volatile Detonation 1312103 (munitions struck or expired), Umbral Pillar 1307583, Heat Vent 1308563
  (Mythic: a cannon left open), Omega Beam 1308392.
- Tank: Voidclaw Slam 1307463. The cannon's spells, to tell its loading by: Cannon Primed! 1308560, Colossal
  Titanshell 1308577, Aegisguard Canister 1308611, Realmbreaker Round 1308621, Destabilize 1310059, Titanic
  Resistance 1308923.

**Gemellus Prime**
- Candidates: Cosmic Rip 1318359 (its landing points, stacking), Null Zone 1318429, Psychic Sear 1315869 and
  1319555 (players near the target).
- Targeted or raid-wide: Astral Cinders 1315895 and 1319554, Gravity Pulse 1318160, Proliferate 1318509,
  Candescent Stardust 1325963. Tank: Galactic Blast 1315808.
- Mythic: Silent Oblivion 1325658; Hunger: Mote 1327136, Star 1327119 and Entropy 1327159 (the marked players
  “perish”).

**The Oracle**
- Candidates: Cosmic Threads 1316609, Dark Discharge 1322173, Void Mist 1319410, Desolation Beam 1319578,
  Atonement Strike 1319530, Blades of Wrath 1320608, Umbral Expulsion 1335124 (Mythic).
- Soaks: Riftshred 1318075, Mindshatter Assault 1319370, Fire of Resentment 1334198 (Mythic).
- A failure: Black Hole 1318111 (a rift left to grow), Phantasmal Burst 1318040 (Devour Soul 1317648 removed),
  Annihilation Pulse 1330744 (nobody in melee), Unchecked Resentment 1334231, Spirit Convergence 1321085.
- Raid-wide: Whispers of Fate 1318264, Calamity Foretold 1322333, Future Materialized 1322765.

**Echo of Archaedas**
- Candidates: The Dark Eclipse 1317303, Lockdown Network 1319895 and Dark Tethers 1335607, Purging Protocol
  1333946, Extermination Beam 1326892, Directive: Bulwark 1318179, Replication Circuit 1329402, Resonance of the
  Worldsoul 1325973, Dark Lightning 1325258, Darkened Cosmos 1330345, Umbral Constellation 1330971, Directive:
  Eradicate 1333721 (Mythic).
- Soaks: Tempered Spark 1335375 (all players take it when it hits none), Stellar Collapse 1336023, Titanic
  Barrage 1319739.
- A failure: Void Convulsions 1327328 (a player or a construct crosses the edge), Runaway Meltdown 1325471,
  Corruption Overload 1323334, Corrupted Mass 1323561.
- Tank: Forging Strike 1317329, Eclipsed Verdict 1318047.

**Xal'atath**: not on the public test realm, so her entry may change.
- Stage One. Candidates: Betrayal 1321811 (dissenting players touch), Entrap 1321531 (Mythic), Obliterate 1335398,
  Scar 1333768, Pulverized 1332588. Soak: Sinister Hand 1335365. Tank: Blade of the Black Empire 1315514.
- Stage Two: one memory at a time, each with its own avoidable damage. Beguiled (Abyssal Infusion 1334424, Frothing
  Gluttony 1315594, Web Blades 1315596); Abandoned (Scatterblast Canisters 1334583, Bad Belated Boom 1334633,
  Sapper's Satchel 1334639, Suppression 1334640); Subjugated (Oath-Breaker 1323285, King's Thrall 1323290,
  Vanquish 1323119); Devoured (Oblivion 1334706 kills on entry, Devour 1315602, Shadowquake 1335884); Unbridled
  (Gravity Collapse 1315605 hits all others, Grasp of Emptiness 1335966); Profaned (Dark Archangel 1315607,
  Dissonance 1334531 hits all, Light Siphon 1334515, Dark Constellation 1323411).
- Intermission: Twilight Thunder 1336176; Xal'atath Unleashed 1329253 (the fail).
- Stage Three. Candidates: Maw of Infinity 1315632 (crossing the horizon devours), Fracture the Cosmos 1315637,
  Galaxy's Cloak 1315628 (Mythic), Supernova 1320523.

## The list below

`scripts/dev/journal_abilities.py` generates it from the game's tables of client build 12.2.0.71509, a build
whose tables hold the raid (they are read from wago.tools). Regenerate it when the release build is known:

```powershell
uv run python scripts/dev/journal_abilities.py docs/the-worldcore.md --instance 1327 --build <build>
```

The part above stays; only the block between the two markers is replaced. Three things to know when reading it:

- A difficulty said in words (“On Mythic difficulty…”; the notes in brackets) is the journal's own.
- “flags N, difficulty mask M” is the game's table value, printed raw because it was there. It is not a verdict:
  the flags do not separate Mythic-only abilities (Writhing Madness carries them on every difficulty).
- Where a text has a blank (“inflicting X Arcane damage to players within ”) the game fills the number in while
  playing; where an ability is called “Weapons of Order” the game's spell table holds a placeholder name.

<!-- journal: start -->
### The Dungeon Journal's list: The Worldcore (client build 12.2.0.71509)

From the game's own tables (wago.tools, DB2 export of that build), by `scripts/dev/journal_abilities.py`. The text is the journal's. An id here is a candidate until a pull of the guild's own confirms it in the rule tester.

#### Azhemoth (encounter 1)

- *Overview*: Azhemoth unearths massive Azerite crystals that he launches at players with Crystalline Sling (1308551) and recalls with Crystalline Rebound (1308615). At 100 energy, Azehemoth draws out Unbound Azerite and Azerite Shardlings from the earth, before taking to the skies in a Brilliant Ascent (1311501) and raining down a Radiant Deluge (1311019).

  - *Tanks*: Bonecrumble Slam (1313406) inflicts high damage and increases damage taken by its effect. Azhemoth's Earthfracture Stomp (1310265) leaves Fractured Earth (1310268) at his location. Multiple Unbound Azerite will gain Amplified Resonance (1309212) when near each other.

  - *Damage Dealers*: Crystalline Sling (1308551) launches Azerite crystals at players that inflict damage upon impact with a wall. The damage from a resulting Crystalline Tremor (1308609) is reduced by distance from the impact. Players afflicted with Rupturing Spikes (1310958) create Fractured Earth (1310268) at their location when the effect expires.

  - *Healers*: Crystalline Sling (1308551) launches Azerite crystals at players that inflict damage upon impact with a wall. The damage from a resulting Crystalline Tremor (1308609) is reduced by distance from the impact. Earthfracture Stomp (1310265) inflicts damage to all players.

- **Stage One: Crystalline Assault** *(flags 1, difficulty mask -1)*

  - **Crystalline Sling** — 1308551 *(flags 1, difficulty mask -1)* — (Mythic: On Mythic difficulty, Azhemoth unearths both Resonating Crystals and Shattering Crystals. Shattering Crystals do not trigger Crystalline Collision.)

    - **Resonating Crystal** *(flags 1, difficulty mask -1)*

      - **Crystalline Impact** — 1310225 — The Azerite crystal inflicts Fire damage to players upon impact and knocks them back.

      - **Crystalline Tremor** — 1308609 — The Azerite Crystal crashes to a halt, inflicting up to Fire damage to all players. Players further from the impact position receive less damage.

      - **Crystalline Collision** — 1310229 — Collision between two Azerite Crystals produces a devastating blast, inflicting Fire damage to all players and Fire damage every sec while stunning them for .

    - **Shattering Crystal** *(flags 3, difficulty mask 0)*: Shattering Crystals contain Explosive Geodes that are dislodged on impact.

      - **Explosive Geode** *(flags 2, difficulty mask 0)*

        - **Splintering Shield** — 1328249 *(flags 2, difficulty mask 0)* — A thick Azerite crust reduces damage taken by %. This effect is removed when is interrupted. When an application of is removed, the Explosive Geode fractures into two, each with one less charge of this effect.

        - **Explode** — 1328247 *(flags 2, difficulty mask 0)* — The Explosive Geode detonates, fracturing into two Explosive Geodes and inflicting Fire damage and an additional Fire damage every sec for to all players.

      - **Crystalline Impact** — 1310225 — The Azerite crystal inflicts Fire damage to players upon impact and knocks them back.

  - **Rupturing Spikes** — 1310958 — Azhemoth marks the ground beneath several players, inflicting X Nature damage to them every X sec. After X, a spike erupts at their location, inflicting X Nature damage to players within X yards and leaving behind .

    - **Fractured Earth** — 1310268 — The fissures inflict Nature damage every sec to players within the effect while slowing them by %.

  - **Earthfracture Stomp** — 1310265 — Azhemoth unleashes a massive stomp that inflicts an initial blast of Nature damage to all players, and an additional Nature damage every sec for . The force of the impact leaves at Azhemoth's location.

    - **Fractured Earth** — 1310268 — The fissures inflict Nature damage every sec to players within the effect while slowing them by %.

  - **Crystalline Rebound** — 1308615 — Azhemoth recalls all Azerite Crystals back to his location and shatters them, inflicting X Fire damage to all players every sec.

    - **Crystalline Impact** — 1310225 — The Azerite crystal inflicts Fire damage to players upon impact and knocks them back.

  - **Bonecrumble Slam [tank hit]** — 1313406 — Azhemoth bashes his current target, inflicting Physical damage and X Fire damage. The impacted target suffers an additional X% damage taken from for X.

- **Stage Two: Skybound Radiance**

  - **Unbound Azerite** *(flags 1, difficulty mask -1)*

    - **Crystallized Crust** — 1309281 *(flags 1, difficulty mask -1)* — Upon reaching 1% health remaining, a hardened shell crystallizes around the Unbound Azerite. Tremendous force shatters the crust into .

    - **Resonant Bond** — 1309209 — The Unbound Azerite grant each other when within yards of each other.

      - **Amplified Resonance** — 1309212 — Empowered by their bond, the Unbound Azerite grant each other % increased damage done and % decreased damage taken.

    - **Unbound Echoes** — 1329348 *(flags 2, difficulty mask 0)*

    - **Pulsing Core** — 1315882 — Volatile energy pulses from within the Unbound Azerite, inflicting X Fire damage to players within X yards every sec.

    - **Radiant Blast** — 1309207 — The Unbound Azerite slams its current target, inflicting Fire damage to players in a frontal cone.

  - **Azerite Shardling** *(flags 1, difficulty mask -1)*

    - **Fixate [fixate]** — 1313460 *(flags 1, difficulty mask -1)* — The Azerite Shardling fixates on a single target.

    - **Jagged Fists** — 1327918 *(flags 2, difficulty mask 0)* — The Azerite Shardling's crags rake its target, causing them to bleed for X Physical damage every X sec for X. This effect stacks.

  - **Radiant Deluge** — 1327518 — Azhemoth emits orbs of Azerite that inflict X Fire damage on impact with players and an additional X Fire damage every X sec for X.

  - **Shattering Descent [landing spell]** — 1311557 *(flags 1, difficulty mask -1)* — Azhemoth dives back down to the ground, fracturing into . Players caught in the blast suffer X Nature damage on impact and an additional X Nature damage every X sec for X.

    - **Crumbled Azerite [azerite area denial spell]** — 1315453

  - **Aerial Aegis** — 1311489 *(flags 1, difficulty mask -1)* — While in aerial form, Azhemoth takes reduced damage.

#### Keth'rezar, Oblivion's Grasp (encounter 2)

- *Overview*: Keth'rezar begins the fight by imprisoning players in its void boundary. Writhing Madness (1305273) will periodically seep from one side of the boundary, searching to empower the monstrosity and corrupt its enemies. Keth'rezar further traps players in Abyssal Domains (1306631): cages of darkness that obscure visibility. Upon reaching 100 energy, Keth'rezar casts Phantasmal Wrath (1310880).

  - *Damage Dealers*: Writhing Madness (1305273) leaves a pool of Consuming Horror (1305304) upon expiration and corrupts all players if absorbed by Keth'rezar. Keth'rezar smashes one side of the Abyssal Domain (1306631) with Abyssal Crush (1306935), releasing Writhing Madness (1305273). Phantasmal Oblivion (1308484) destroys any players and Phantasmal Echoes (1308191) caught in its path.

  - *Healers*: Writhing Madness (1305273) inflicts damage over time and leaves a pool of Consuming Horror (1305304) upon expiration. Abyssal Domain (1306631) traps and obscures players inside, leaving players Void-Tempered (1310859) upon escape. Upon reaching 100 energy, Keth'rezar inflicts Phantasmal Wrath (1310880) upon any players that are not Void-Tempered (1310859) and summons Phantasmal Echoes (1308191).

  - *Tanks*: Keth'rezar aims Abyssal Domain (1306631) at its current target, before charging a fist and smashing a side of the domain with Abyssal Crush (1306935). If Abyssal Crush's (1306935) center fails to hit any players, Keth'rezar casts Unchecked Anger (1307546). Upon reaching 100 energy, Keth'rezar inflicts Phantasmal Wrath (1310880) upon any players that are not Void-Tempered (1310859) and summons Phantasmal Echoes (1308191).

- **Stage One: Grasp of Oblivion** *(flags 1, difficulty mask -1)*

  - **Oblivion's Grasp** — 1317945 — Keth'rezar traps enemies in its void arena, inflicting X Shadow damage to all players every sec. Arena boundaries inflict on any players they touch.

    - **Void Bound** — 1304906 — Arena boundaries knock back and wither any player they touch. This reduces movement speed, damage done, and healing done by % for .

  - **Writhing Madness** — 1305273 *(flags 2, difficulty mask 0)* — Keth'rezar calls orbs of madness from the Void that writhe toward their master. If absorbed by a player, this madness inflicts Shadow damage every sec, increasing movement speed but reducing healing received by % for . This effect stacks. If the orbs reach Keth'rezar, they inflict Writhing Madness upon all players instead. When Writhing Madness expires, it creates (Mythic: roaming Consuming Horrors as well as) a pool of Consuming Horror that lasts for X and grows based on number of applications.

    - **Consuming Horror** — 1305304 *(flags 1, difficulty mask -1)* — Festering horror that consumes any player it touches, reducing movement speed by % and inflicting Shadow damage every sec for .

  - **Writhing Madness** — 1305273 *(flags 2, difficulty mask 0)* — (Heroic and Mythic: On Heroic and Mythic difficulty, pools of Consuming Horror last for 10 min.)

    - **Consuming Horror** — 1305304 *(flags 1, difficulty mask -1)* — Festering horror that consumes any player it touches, reducing movement speed by % and inflicting Shadow damage every sec for .

  - **Writhing Madness** — 1305273 *(flags 2, difficulty mask 0)* — (Mythic: On Mythic difficulty, Writhing Madness also creates roaming Consuming Horrors.)

    - **Consuming Horror** — 1305304 *(flags 1, difficulty mask -1)* — Festering horror that consumes any player it touches, reducing movement speed by % and inflicting Shadow damage every sec for .

  - **Abyssal Domain** — 1306631 — Keth'rezar slams its current target, inflicting Shadow damage divided evenly between all players within yards, trapping them and obscuring their vision. Abyssal Domain inflicts X Shadow damage every X sec to players within. Keth'rezar then attacks its domain victims repeatedly with . Being trapped in an leaves players .

    - **Abyssal Crush** — 1306935 — (Mythic: On Mythic difficulty, each Abyssal Crush is followed by an additional slam on the opposite side of the Abyssal Domain.)

    - **Unchecked Anger** — 1307546 — If Abyssal Crush's center fails to strike any player, Keth'rezar inflicts Shadow damage to all players within the Abyssal Domain and stuns them for .

    - **Void-Tempered** — 1310859 — Domain exposure weakens the victim's body but strengthens their soul. Void-Tempered players take % increased damage from the initial impact of , but resist for .

  - **Phantasmal Wrath** — 1310880 *(flags 1, difficulty mask -1)* — Upon reaching 100 energy, Keth'rezar screams into the Void, summoning Phantasmal Echoes and overwhelming any player not . This violently knocks back victims and inflicts Shadow damage every sec for .

    - **Phantasmal Echoes** — 1308191 *(flags 1, difficulty mask -1)* — Keth'rezar summons umbral shades of itself. Each Phantasmal Echo inflicts Shadow damage every sec to any players caught in their wake, and will target a player for .

    - **Phantasmal Oblivion** — 1308484 *(flags 1, difficulty mask -1)* — Phantasmal Echoes channel a deadly torrent, inflicting Shadow damage every sec to any players and Phantasms caught in its path. The Void comes for both player and Phantasm alike.

- **Stage Two: End of Oblivion** *(flags 1, difficulty mask -1)*

  - **Oblivion's Grasp** — 1317945 — Keth'rezar traps enemies in its void arena, inflicting X Shadow damage to all players every sec. Arena boundaries inflict on any players they touch.

    - **Void Bound** — 1304906 — Arena boundaries knock back and wither any player they touch. This reduces movement speed, damage done, and healing done by % for .

  - **Writhing Madness** — 1305273 *(flags 2, difficulty mask 0)* — Keth'rezar calls orbs of madness from the Void that writhe toward their master. If absorbed by a player, this madness inflicts Shadow damage every sec, increasing movement speed but reducing healing received by % for . This effect stacks. If the orbs reach Keth'rezar, they inflict Writhing Madness upon all players instead. When Writhing Madness expires, it creates (Mythic: roaming Consuming Horrors as well as) a pool of Consuming Horror that lasts for X and grows based on number of applications.

    - **Consuming Horror** — 1305304 — Festering horror that consumes any player it touches, reducing movement speed by % and inflicting Shadow damage every sec for .

  - **Writhing Madness** — 1305273 *(flags 2, difficulty mask 0)* — (Mythic: On Mythic difficulty, Writhing Madness also creates roaming Consuming Horrors.)

    - **Consuming Horror** — 1305304 — Festering horror that consumes any player it touches, reducing movement speed by % and inflicting Shadow damage every sec for .

  - **Abyssal Assault** — 1309589 *(flags 1, difficulty mask -1)* — Keth'rezar charges a fist and slams one side of the domain, inflicting to any player struck. Eruptions cascade down that side of the domain, knocking up all players struck and inflicting Shadow damage. If Keth'rezar's fist fails to strike any player, it will inflict to all players.

    - **Oblivion's End** — 1315707 — Keth'rezar's fist slowly unravels the target into oblivion, inflicting Physical damage and increasing damage taken from by % for .

    - **Unchecked Rage** — 1309615 — If Abyssal Assault's center fails to strike any player, Keth'rezar inflicts Shadow damage to all players within the Abyssal Domain and stuns them for .

  - **Phantasmal Echoes** — 1308191 *(flags 2, difficulty mask 0)* — (Mythic: On Mythic difficulty, Phantasmal Echoes also spawn during Stage Two.)

    - **Phantasmal Oblivion** — 1308484 *(flags 2, difficulty mask 0)* — Phantasmal Echoes channel a deadly torrent, inflicting Shadow damage every sec to any players and Phantasms caught in its path. The Void comes for both player and Phantasm alike.

#### Forgewatcher Eccutus (encounter 3)

- *Overview*: Forgewatcher Eccutus creates Titanice Matrices (1323408) throughout the chamber while assaulting his enemies with Alignment Blade (1334330), Constellating Arrow (1321081), and Cynosure Staff (1325999). In an attempt to purge the chamber of life-forms and discard any suboptimal weapons, Eccutus periodically triggers a Lens Flare (1319070). Upon reaching 100 energy, the Forgewatcher begins Protocol: Forge Order (1321646) to arm himself with a new weapon of his own creation.

  - *Tanks*: Hammer of Conviction (1319247) increases Physical damage taken. Hammer of Conviction (1319247) disarms Titanic Matrices (1323408). All Titanforged Weapons disarm Titanic Matrices (1323408).

  - *Healers*: Targeting Signature (1321121) leaves behind a decoy when dispelled. Energy Beam (1323845)s inflict stacking Arcane damage to their targets. All Titanforged Weapons disarm Titanic Matrices (1323408).

  - *Damage Dealers*: Forgewatcher Eccutus takes increased damage during Protocol: Forge Order (1321646). All Titanforged Weapons disarm Titanic Matrices (1323408).

- *Overview*: Forgewatcher Eccutus creates Titanice Matrices (1323408) throughout the chamber while assaulting his enemies with Alignment Blade (1334330), Constellating Arrow (1321081), and Cynosure Staff (1326557). In an attempt to purge the chamber of life-forms and discard any suboptimal weapons, Eccutus periodically triggers a Lens Flare (1319070). Upon reaching 100 energy, the Forgewatcher begins Protocol: Forge Order (1321646) to arm himself with a new weapon of his own creation.

  - *Tanks*: Hammer of Conviction (1319247) increases Physical damage taken. Hammer of Conviction (1319247) disarms Titanic Matrices (1323408). All Titanforged Weapons disarm Titanic Matrices (1323408).

  - *Healers*: Targeting Signature (1321121) leaves behind a decoy when dispelled. Energy Beam (1323845)s inflict stacking Arcane damage to their targets. All Titanforged Weapons disarm Titanic Matrices (1323408).

  - *Damage Dealers*: Forgewatcher Eccutus takes increased damage during Protocol: Forge Order (1321646). All Titanforged Weapons disarm Titanic Matrices (1323408).

- **Titanic Matrices** — 1323408 *(flags 1, difficulty mask -1)* — (Mythic: On Mythic difficulty, when disarmed, the matrices explode into Stellar Shrapnel (1330931).

  - **Matrix Armor** — 1334301 — Each Titanic Matrix grants Eccutus protection, reducing his damage taken by %. This effect stacks.

  - **Stellar Shrapnel** — 1330931 *(flags 3, difficulty mask 0)* — A matrix explodes into shards of titanic energy which inflict Arcane damage on contact. After flying outward, they are pulled back to the matrix core they came from. Each core that isn't smothered by an enemy when the shards converge reforms into a . Enemies that interfere with the matrix's take X Arcane damage.

- **Titanforged Weapons** *(flags 1, difficulty mask -1)*: Forgewatcher Eccutus brings forth new weapons from the Forge of Creation.

  - **Alignment Blade** — 1334330 — Forgewatcher Eccutus marks several players to be struck with deadly blades with a . Upon removal, a marked decoy is left in the target's wake. The blades surge to their marked targets as the effect expires, inflicting Arcane damage in a line centered on the target. Disarms .

  - **Constellating Arrow** — 1321081 — The Forgewatcher marks several players, then ricochets an arrow of light through their locations, inflicting Arcane damage. Disarms .

  - **Cynosure Staff** — 1326557 *(flags 2, difficulty mask 0)* — The Forgewatcher concentrates several surges of titanic magic at points on the ground, inflicting Arcane damage to enemies within each surge. Disarms .

  - **Cynosure Staff** — 1325999 *(flags 2, difficulty mask 0)* — The Forgewatcher concentrates a surge of titanic magic at a point on the ground. The release of that magical energy inflicts X Arcane damage to all enemies, and an additional Arcane damage to enemies within the surge area. (Mythic: On Mythic difficulty, enemies within the surge area also take an additional Arcane damage every sec for .) Disarms Titanic Matrices.

  - **Cynosure Staff** — 1325999 *(flags 2, difficulty mask 0)* — The Forgewatcher concentrates a surge of titanic magic at a point on the ground. The release of that magical energy inflicts X Arcane damage to all enemies, and an additional Arcane damage to enemies within the surge area. (Mythic: On Mythic difficulty, enemies within the surge area also take an additional Arcane damage every sec for .) Disarms Titanic Matrices.

- **Protocol: Forge Order** — 1321646 — The Forgewatcher moves to the forge to craft a new creation. Beams of energy activate throughout the chamber, accelerating the creation of his next weapon if they make contact with the forge. His unwavering focus on his work leaves him vulnerable to attack, increasing his damage taken by %.

  - **Energy Beam** — 1323851 — A beam of light that inflicts X Arcane damage upon impact, and an additional X Arcane damage every X sec for X. This effect stacks.

- **Lens Flare** — 1319070 *(flags 3, difficulty mask 0)* — Forgewatcher Eccutus creates an arcane field to rid the chamber of life-forms and discard suboptimal weapons. Enemies passing through the field suffer X Arcane damage. (Mythic: Enemies within yd of them also suffer Arcane damage.) Any caught in the field are detonated, causing a .

  - **Matrix Detonation** — 1319071 *(flags 1, difficulty mask -1)*

- **Lens Flare** — 1319070 *(flags 3, difficulty mask 0)* — Forgewatcher Eccutus creates an arcane field to rid the chamber of life-forms and discard suboptimal weapons. Enemies passing through the field suffer X Arcane damage. (Mythic: Enemies within yd of them also suffer Arcane damage.) Any caught in the field are detonated, causing a .

  - **Matrix Detonation** — 1319071 *(flags 1, difficulty mask -1)*

- **Containment Field** — 1319227 *(flags 2, difficulty mask 0)* — Fields of titanic energy sweep across the forge room, inflicting Arcane damage every sec to players within their effects, and reduces the movement speed of players who come into contact with it by X% for X.

- **Containment Field** — 1319227 *(flags 2, difficulty mask 0)* — Fields of titanic energy sweep across the forge room, inflicting Arcane damage every sec to players within their effects, and reduces the movement speed of players who come into contact with it by X% for X.

- **Hammer of Conviction** — 1319247 — The Forgewatcher crushes his current target with the weight of Val'denar, inflicting X Physical damage in a frontal cone and increasing Physical damage taken by X% for X. Disarms .

- **Celestial Static** — 1318610 — The Forgewatcher sends a jolt of titanic energy through players, inflicting X Arcane damage upon impact and an additional X Arcane damage every X sec for X.

- **Holographic Crash** — 1331633 — Blasts of energy hit all enemies as Eccutus's holograms teleport out to their standby positions to await his orders, inflicting Arcane damage.

#### Vixilath (encounter 4)

- *Overview*: Vixilath charges energy over time and, upon reaching 100 energy, eradicates players using Omega Beam (1308392). When the Titanstrike Cannons gain Cannon Primed! (1308560), they can be utilized to fire a Colossal Titanshell (1309014), an Aegisguard Canister (1308949), or a Realmbreaker Round (1309011).

  - *Tanks*: When the Titanstrike Cannons gain Cannon Primed! (1308560), they gain Heat Vent (1308563) until munitions are deposited within. Carried munitions explode with Volatile Detonation (1312103) when struck. Voidclaw Slam (1307463) inflicts high damage and knockback to the target struck.

  - *Damage Dealers*: When the Titanstrike Cannons gain Cannon Primed! (1308560), they gain Heat Vent (1308563) until munitions are deposited within. Carried munitions explode with Volatile Detonation (1312103) when struck. Munitions Caches across the bridge open and dispense munitions when Titanstrike Cannons gain Cannon Primed! (1308560).

  - *Healers*: When the Titanstrike Cannons gain Cannon Primed! (1308560), they gain Heat Vent (1308563) until munitions are deposited within. Carried munitions explode with Volatile Detonation (1312103) when struck. Unstable Energy (1307616) will create an Umbral Formation upon expiration.

- **Omega Beam** — 1308392 — Upon reaching 100 energy, Vixilath unleashes a world-ending beam from his maw, inflicting X Shadow damage to players in front of him every X sec for . Each blast additionally inflicts X Shadow damage to all players.

- **Cosmic Collision** — 1308158 *(flags 1, difficulty mask -1)* — Vixilath focuses a cosmic star on a player, causing it to crash into them after . This impact inflicts X Shadow damage split evenly among players within X yards.

  - **Cosmic Miasma** — 1308363 *(flags 2, difficulty mask 0)* — Cosmic Collisions leave behind a growing patch of darkness, inflicting Shadow damage to players within every sec. The maximum size of the patch is reduced by the number of players struck by the Cosmic Collision.

    - **Volatile Detonation** — 1312103 — Munitions erupt when they expire or are struck, inflicting Fire damage to all players every sec for .

- **Unstable Energy [Void Eruption]** — 1307616 — Vixilath roars and causes unstable energy to form around players, inflicting X Shadow damage every sec for . Upon expiration, this triggers a .

  - **Void Eruption** — 1307630 — A burst of void energy inflicts X Shadow damage to players within yards, creating an .

- **Umbral Formation [Umbral Pillar]** — 1307583 *(flags 1, difficulty mask -1)* — Umbral Formations radiate cosmic energy, inflicting X Shadow damage to all players every sec. Colliding with an while carrying munitions causes a .

  - **Shuddering Tremor** — 1327510 — Destroying an Umbral Formation causes a shuddering cosmic quake, inflicting Shadow damage to all players.

  - **Volatile Detonation** — 1312103 — Munitions erupt when they expire or are struck, inflicting Fire damage to all players every sec for .

- **Voidclaw Slam** — 1307463 — Vixilath slams his current target, inflicting Physical damage and X Shadow damage. This strike causes the target to take X% increased damage from for X. Void energy coalesces around the target, creating an after X.

- **Titanstrike Cannon** *(flags 1, difficulty mask -1)*

  - **Cannon Primed!** — 1308560 *(flags 1, difficulty mask -1)* — When a Titanstrike Cannon reaches 100 energy, its breech opens and munitions can be deposited.

    - **Colossal Titanshell** — 1308577 — Firing a inflicts Arcane damage every X sec to targets struck and increases their damage taken by % for .

    - **Aegisguard Canister** — 1308611 — (Heroic and Mythic: On Heroic and Mythic difficulties, Aegisguard Canister also protects all creatures within.)

    - **Realmbreaker Round** — 1308621 — Firing a smashes it into the ground and inflicts Arcane damage to all players and creatures, knocking them away. Players are afflicted with .

      - **Destabilize** — 1310059 — Players struck are Destabilized, suffering Arcane damage every sec for . Colliding with an destroys the formation.

    - **Titanic Resistance** — 1308923 *(flags 2, difficulty mask 0)* — Interacting with a Titanic device causes the player to suffer X Arcane damage every sec for . This resistance prevents the player from interacting with Titanic devices any further.

  - **Heat Vent** — 1308563 *(flags 2, difficulty mask 0)* — While a Titanstrike Cannon's breech is open, it inflicts X Fire damage to all players every sec. Depositing munitions properly seals the vent and closes the breech.

- **Munitions Cache** *(flags 3, difficulty mask 0)*

  - **Request Munitions** — 1308828 — When a Titanstrike Cannon's vents are open, a player can request different munitions from the cache. Carrying munitions attracts creatures from the Void.

  - **Titanic Resistance** — 1308923 *(flags 2, difficulty mask 0)* — Interacting with a Titanic device causes the player to suffer X Arcane damage every sec for . This resistance prevents the player from interacting with Titanic devices any further.

- **The Oracle** *(flags 3, difficulty mask 0)*: The Oracle arrives and assaults players with cosmic energy. Upon reaching X% health remaining, he retreats to recover his health.

  - **Void Shell** — 1327373 — A nigh-indestructible shell of Void magic surrounds The Oracle, reducing damage taken by %. Only the most powerful titan energy can hope to pierce this shell.

  - **Cosmic Threads** — 1327370 — The Oracle weaves strands of cosmic energy around players, inflicting X Shadow damage every X sec to those standing in the effect.

  - **Whispers of Fate** — 1327501 — The Oracle's presence sows fear, inflicting X Shadow damage to all players every sec.

- **Winged Horror** *(flags 3, difficulty mask 0)*

  - **Void Spit** — 1312261 — The Winged Horror spits Void magic at players, inflicting Shadow damage with additional Shadow damage every sec and reducing movement speed by % for .

  - **Dark Force** — 1312407 *(flags 2, difficulty mask 0)* — The Winged Horror projects an orb of Void towards its target. Upon colliding with the first player, it inflicts Shadow damage and detonates any munitions that player is holding.

    - **Volatile Detonation** — 1312103 — Munitions erupt when they expire or are struck, inflicting Fire damage to all players every sec for .

- **Voidbound Burrower** *(flags 1, difficulty mask -1)*

  - **Shadowclaw** — 1326911 — The Voidbound Burrower lashes out with a dark claw, inflicting Shadow damage.

  - **Frantic Leap [Frantic Charge]** — 1312506 *(flags 2, difficulty mask 0)* — The Voidbound Burrower rears up and leaps to its target, inflicting X Physical damage and detonating any munitions that player is holding. This effect stuns the target for .

    - **Volatile Detonation** — 1312103 — Munitions erupt when they expire or are struck, inflicting Fire damage to all players every sec for .

#### Gemellus Prime (encounter 5)

- *Overview*: Gemellus assaults players with cosmic forces, empowered by Constellation: Two From One (1315695), Constellation: Leader of the Swarm (1315697), and Constellation: Cosmic Invaders (1315698). At 100 energy, it casts Proliferate (1318509), manifesting a Constellation based on player positioning. If a valid Constellation is generated and defeated, Gemellus becomes afflicted with Shatter: Two From One (1319409), Shatter: Leader of the Swarm (1319414), or Shatter: Cosmic Invaders (1319416).

  - *Tanks*: Proliferate (1318509) creates spawn of Gemellus based on the positioning of players. Galactic Blast (1315806) inflicts high damage and knockback, and greatly increases the damage and knockback of subsequent blasts. Gravity Pulse (1318160) pushes all players away from Gemellus while channeled.

  - *Damage Dealers*: Proliferate (1318509) creates spawn of Gemellus based on the positioning of players. Gravity Pulse (1318160) pushes all players away from Gemellus while channeled. Cosmic Rip (1318359) inflicts Shadow damage in an area around random targets.

  - *Healers*: Proliferate (1318509) creates spawn of Gemellus based on the positioning of players. Gravity Pulse (1318160) pushes all players away from Gemellus while channeled. Shatter: Cosmic Invaders (1319416) causes Astral Cinders (1315895) to inflict Wrack (1322960) when dispelled.

- **Proliferate** — 1318509 *(flags 1, difficulty mask -1)* — Gemellus inflicts X Shadow damage to all players every X sec as it draws power. After X, Gemellus erupts into a Constellation and inflicts Shadow damage to all players. Large groups of players form big stars and isolated players form small stars.

  - **Constellation: Two From One** — 1315695 — Gemellus draws power from a Constellation formed of two large stars, increasing its damage done by %.

    - **Shatter: Two From One** — 1319409 — Breaking this Constellation causes to inflict % additional damage and Gemellus to take % increased damage. This effect empowers , splitting Gemellus each time it teleports.

  - **Constellation: Leader of the Swarm [Constellation: Lead the Path]** — 1315697 — Gemellus draws power from a Constellation formed of one large star and a multitude of small stars, increasing its damage done by %.

    - **Shatter: Leader of the Swarm** — 1319414 — Breaking this Constellation causes to inflict % additional damage and Gemellus to take % increased damage. This effect empowers , causing it to grow in intensity.

  - **Constellation: Cosmic Invaders** — 1315698 — Gemellus draws power from a Constellation formed completely of small stars, increasing its damage done by %.

    - **Shatter: Cosmic Invaders** — 1319416 — Breaking this Constellation causes to inflict % additional damage and Gemellus to take % increased damage. This effect empowers , causing when dispelled.

      - **Wrack** — 1322960 — Dispelling wracks the mind, absorbing the next healing on the dispeller.

  - **Shield of Many** — 1319548 — Gemellus spawn protect the Prime, reducing damage taken by % for . This effect is removed early if the spawn are destroyed.

  - **Gemellus**

    - **Cosmic Rip** — 1318359 — Gemellus gathers energy and rapidly teleports to up to players, inflicting X Shadow damage every X sec for X to players within X yards of the impact points. This effect stacks.

      - **Null Zone** — 1318429 — tears a hole in the cosmos for , inflicting X Shadow damage to players within every X sec.

    - **Gravity Pulse** — 1318160 — Gemellus pulses cosmic power, inflicting X Shadow damage to all players every sec for . This effect pushes players away.

  - **Gemellus Minoris**

    - **Astral Cinders** — 1319554 — Gemellus calls down motes of star energy upon random players, inflicting Shadow damage every sec for .

    - **Psychic Sear** — 1319555

- **Mercurial Gemellus** *(flags 2, difficulty mask 0)*

  - **Silent Oblivion** — 1325658 *(flags 1, difficulty mask -1)* — Gemellus drains power from all players, inflicting Shadow damage and silencing them for . Interrupting this spell shatters the caster in two, splitting its health.

- **The Insatiable Cosmos** *(flags 3, difficulty mask 0)*

  - **Hunger: Mote** — 1327136 — Gemellus marks random players with for . Upon expiration, if those players are not forming a small star, they perish.

  - **Hunger: Star** — 1327119 — Gemellus marks random players with for . Upon expiration, if those players are not forming a large star, they perish.

  - **Hunger: Entropy** — 1327159 — Gemellus marks random players with for . Upon expiration, if those players are forming any star, they perish.

- **Cosmic Rip** — 1318359 — Gemellus gathers energy and rapidly teleports to up to players, inflicting X Shadow damage every X sec for X to players within X yards of the impact points. This effect stacks.

  - **Null Zone** — 1318429 — tears a hole in the cosmos for , inflicting X Shadow damage to players within every X sec.

- **Gravity Pulse** — 1318160 — Gemellus pulses cosmic power, inflicting X Shadow damage to all players every sec for . This effect pushes players away.

- **Astral Cinders** — 1315895 — Gemellus calls down motes of star energy upon random players, inflicting Shadow damage every sec for .

- **Psychic Sear** — 1315869 — Gemellus assaults the minds of random players, inflicting Shadow damage to all players within yards of each target every X sec for X.

- **Galactic Blast** — 1315808 — Gemellus launches cosmic energy at its current target, inflicting X Shadow damage and knocking them away. This causes the target to suffer % more damage and knockback from for . This effect stacks.

- **Candescent Stardust** — 1325963 — Stardust radiates from Gemellus, inflicting Shadow damage to all players every X sec.

#### The Oracle (encounter 6)

- *Overview*: The Oracle shreds open ever-growing Void Rifts (1317842) while invoking Devouring Phantasms and Ravenous Shades to aid in his psychic assault. At 100 energy, The Oracle casts Calamity Foretold (1322333), weaving manifestations of Turalyon and Arator's void-corrupted futures as they succumb to their darkest fears.

  - *Tanks*: Standing in a Void Rift (1317842) reduces its size, while one left vacant will grow into a Black Hole (1318111). Dark Discharge (1325608) pulses high damage to its target's nearby allies.

  - *Damage Dealers*: Standing in a Void Rift (1317842) reduces its size, while one left vacant will grow into a Black Hole (1318111). Devour Soul (1317648) can only be interrupted by the spell's target. Ravenous Shades Fixate (1326654) on a target they attempt to Consume (1326672).

  - *Damage Dealers*: Standing in a Void Rift (1317842) reduces its size, while one left vacant will grow into a Black Hole (1318111). Devour Soul (1317648) can only be interrupted by the spell's target. Ravenous Shades Fixate (1326654) on a single target.

  - *Healers*: Standing in a Void Rift (1317842) reduces its size, while one left vacant will grow into a Black Hole (1318111). Ravenous Shades Fixate (1326654) on a target they attempt to Consume (1326672).

  - *Healers*: Standing in a Void Rift (1317842) reduces its size, while one left vacant will grow into a Black Hole (1318111). Ravenous Shades Fixate (1326654) on a single target.

- **Stage One: Rift Expanse** *(flags 1, difficulty mask -1)*

  - **Riftshred** — 1318075 *(flags 1, difficulty mask -1)* — The Oracle tears open rifts that grow in size until eventually forming a . Standing within the rift inflicts X Shadow damage every X sec and reduces its size.

    - **Black Hole** — 1318111 — A Black Hole erupts from a fully formed rift and pulses X Shadow damage every sec.

  - **Devouring Phantasm**

    - **Devour Soul** — 1317648 — The Devouring Phantasm channels on a player, inflicting X Shadow damage and absorbing the next X incoming healing to them every X sec. Triggers a upon removal.

    - **Phantasmal Burst** — 1318040 — The Devouring Phantasm's tether to existence snaps, triggering a burst that inflicts Shadow damage every sec to all players for . (Heroic and Mythic: This effect stacks.)

  - **Ravenous Shade**

    - **Fixate** — 1326654 — (Looking For Raid: The Ravenous Shade fixates on a single target.; otherwise: The Ravenous Shade fixates on a single target and attempts to them.)

    - **Consume** — 1326666 *(flags 2, difficulty mask 0)* — The Ravenous Shade feasts upon their target, inflicting X Shadow damage every X sec for X.

    - **Rift-Charged** — 1334881 *(flags 2, difficulty mask 0)* — Upon touching a , the Ravenous Shade swells with void energy, increasing its damage done by % and movement speed by %, and absorbing the next damage taken. The shade also becomes immune to crowd controlling effects.

  - **Cosmic Threads [Cosmic Shards]** — 1316609 — The Oracle weaves strands of cosmic energy around players, inflicting X Shadow damage every X sec to those standing in the effect.

  - **Umbral Collapse** — 1335113 *(flags 2, difficulty mask 0)* — The Oracle swathes players in void, inflicting X Shadow damage every X sec and reducing their movement speed by X% until the effect is removed. Upon removal triggers an .

    - **Umbral Expulsion** — 1335124 *(flags 2, difficulty mask 0)* — Inflicts Shadow damage to players within yards and knocks them back.

  - **Whispers of Fate** — 1318264 — The Oracle's presence sows fear, inflicting X Shadow damage to all players every sec.

  - **Dark Discharge** — 1322173 — The Oracle beams down cosmic energy on his target, inflicting X Shadow damage to players within X yards of their location every X sec for X. Applies upon removal.

    - **Dark Remnants** — 1322183 — Damage taken from increased by %. This effect stacks.

  - **Calamity Foretold** — 1322333 — The Oracle inflicts X Shadow damage to all players every X sec as he shifts reality into his vision of the future.

  - **Annihilation Pulse** — 1330744 — If no targets are engaged in melee, The Oracle pulses Shadow damage to all players.

- **Future Sight: Turalyon**

  - **Turalyon Simulacrum**

    - **Rally the Light** — 1322753 — Turalyon calls in reinforcements from the Army of the Light.

    - **Atonement Strike [Zealous Strike]** — 1319530 — Turalyon slashes in front of him, inflicting X Holy damage to players within the effect. Each player struck causes and suffers .

      - **Echoes of Atonement** — 1319534 — The target erupts with Holy energy, inflicting up to Holy damage to all players. This damage is reduced by reducing the damage taken from .

      - **Light's Scars** — 1319533 — Damage from increased by %. This effect stacks.

    - **Commander's Might** — 1335084 — Inflicts X Holy damage to all players every sec.

    - **Light's Hammer** — 1317592 *(flags 2, difficulty mask 0)* — Turalyon marks players and flings a hammer at their location after X. Standing within the hammer's light heals Turalyon and his allies by X% every sec. Players within the effect suffer X Holy damage every X sec.

    - **Future Materialized** — 1322765 — At 100 energy, the Simulacrum fully manifests, draining the life force of its progenitor and inflicting X Shadow damage to all players every X sec.

  - **Lightforged Battlemage**

    - **Blinding Light** — 1317550 — The Battlemage emits a flash of light that disorients all players for .

  - **Fervid Warrior**

    - **Ardent Leap** — 1317555 — Charges to a player's location and slashes them, inflicting X Physical damage and causing them to bleed an additional X Physical damage every X sec for X. This effect stacks.

  - **Lightforged Construct** *(flags 2, difficulty mask 0)*

    - **Lightforce Barrage** — 1332539 — The Warframe fires several prongs of Light that inflict X Holy damage on impact and an additional X Holy damage every X sec for X. This effect stacks.

    - **Zealous Blows** — 1322725 — The Warframe becomes more fervent with each successful melee attack, increasing its attack speed by X%. This effect stacks.

- **Future Sight: Arator**

  - **Arator Simulacrum**

    - **Hymn of the Forgotten [Shield of the Forgotten]** — 1321215 — Arator chants a song of sorrow, inflicting X Holy damage to all players every sec.

    - **Waves of Agony [Blades of Wrath]** — 1320608 — Arator's emotions burst out in waves around him that inflict X Holy damage and X additional Holy damage every X sec to players within the effect. This effect stacks.

      - **Fire of Resentment** — 1334198 *(flags 3, difficulty mask 0)* — Arator's burning anguish manifests around him. Touching the flame snuffs it, inflicts X Holyfire damage, and increases damage taken from for X. This effect stacks. If the fire is allowed to burn for , it triggers .

        - **Unchecked Resentment** — 1334231 *(flags 2, difficulty mask 0)* — The flames reach their apex, inflicting Holyfire damage to all players and an additional Radiant damage every sec for .

    - **Future Materialized** — 1322765 — At 100 energy, the Simulacrum fully manifests, draining the life force of its progenitor and inflicting X Shadow damage to all players every X sec.

  - **Loneliness Manifest**

    - **Spirit Convergence [failure spell]** — 1321085 — Upon reaching Arator, the Loneliness Manifest attempts to re-enter his heart, inflicting X Shadow damage to all players and stunning them in place for X.

    - **Touch of Emptiness [Restless Heart]** — 1321080 *(flags 2, difficulty mask 0)* — The Loneliness Manifest lashes out when touched, stunning the target in place for X.

- **Stage Two: Desolation Strikes**

  - **Desolation Beam** — 1319578 — The Oracle blasts void energy in front of him, inflicting X Shadow damage every X sec to players within the effect.

  - **Mindshatter Assault** — 1319370 — The Oracle marks a player. After X, they erupt with void energy, inflicting X Shadow damage split evenly among players within X yards as forms at the impact location. Players outside the impact are afflicted with .

    - **Shattered Mind** — 1319387 — Players outside the are disoriented for .

    - **Void Mist** — 1319410 — The Oracle creates a cloud of mist that inflicts X Shadow damage every X sec and silences players within the effect.

  - **Riftshred** — 1318075 — The Oracle tears open rifts that grow in size until eventually forming a . Standing within the rift inflicts X Shadow damage every X sec and reduces its size.

    - **Black Hole** — 1318111 — A Black Hole erupts from a fully formed rift and pulses X Shadow damage every sec.

  - **Devouring Phantasm**

    - **Devour Soul** — 1317648 — The Devouring Phantasm channels on a player, inflicting X Shadow damage and absorbing the next X incoming healing to them every X sec. Triggers a upon removal.

    - **Phantasmal Burst** — 1318040 — The Devouring Phantasm's tether to existence snaps, triggering a burst that inflicts Shadow damage every sec to all players for . (Heroic and Mythic: This effect stacks.)

  - **Ravenous Shade**

    - **Fixate** — 1326654 — (Looking For Raid: The Ravenous Shade fixates on a single target.; otherwise: The Ravenous Shade fixates on a single target and attempts to them.)

    - **Consume** — 1326666 — The Ravenous Shade feasts upon their target, inflicting X Shadow damage every X sec for X.

    - **Rift-Charged** — 1334881 *(flags 2, difficulty mask 0)* — Upon touching a , the Ravenous Shade swells with void energy, increasing its damage done by % and movement speed by %, and absorbing the next damage taken. The shade also becomes immune to crowd controlling effects.

  - **Whispers of Fate** — 1318264 — The Oracle's presence sows fear, inflicting X Shadow damage to all players every sec.

#### Echo of Archaedas (encounter 7)

- *Overview*: As The Dark Eclipse (1317303) waxes across the Seat of the Architect, the Echo of Archaedas binds intruders with Lockdown (1319949) and forges titan constructs to purge them. When the eclipse reaches the center of the chamber, the Echo of Archaedas flickers and fades. Corrupted Custodians Overwrite (1326117) his programming as the Worldcore Mainframe spirals into a Runaway Meltdown (1325471). Returning Mainframe Components (1324619) ends the spiraling disaster and restores the Echo of Archaedas, who now answers to the Void. Each Eclipsed Verdict (1318047) launches Corrupted Masses (1323561), condemning players to share his fate.

  - *Tanks*: Each application of Stellar Might (1331618) increases the Echo of Archaedas' autoattack damage. The Worldcore Warder's Titanic Resonance (1319665) builds outside The Dark Eclipse (1317303) and drains within it. Null Fracture (1323491) increases damage taken from Eclipsed Verdict (1318047).

  - *Damage Dealers*: Projected Plating (1321071) significantly reduces damage taken by Worldcore Warders near the Echo of Archaedas. Interrupting a Containment Apparatus redirects its Containment (1326841) to the interrupter. Defeating a Corrupted Custodian drops its Mainframe Component (1324619).

  - *Healers*: Reverberating Slams (1331541) strike all players twice. Runaway Meltdown (1325471) inflicts more damage for each Corrupted Custodian channeling Overwrite (1326117). Corruption (1323705) absorbs healing and increases damage taken from Corrupted Mass (1323561).

- **The Dark Eclipse** — 1317303 *(flags 3, difficulty mask 0)* — Midnight waxes across the chamber floor as Xal'atath eclipses the Worldsoul above, inflicting X Shadow damage every X sec to players within.

- **The Dark Eclipse** — 1317303 *(flags 3, difficulty mask 0)* — Midnight waxes across the chamber floor as Xal'atath eclipses the Worldsoul above, inflicting X Shadow damage every X sec to players within.

  - **Waning Twilight** — 1335361 *(flags 2, difficulty mask 0)* — (Heroic and Mythic: When The Dark Eclipse enters Totality, Waning Twilight becomes permanent.)

- **Stage One: The Titans' Will** *(flags 1, difficulty mask -1)*: The Echo of Archaedas seals the Seat of the Architect and turns its defenses against intruders as the Dark Eclipse spreads.

  - **Lockdown** — 1321568 *(flags 2, difficulty mask 0)*

    - **Lockdown Network** — 1319895 — A network of titan beams links players, inflicting X Arcane damage every X sec and reducing their movement speed by %. The network dissipates once none of its beams cross, granting linked players .

      - **Unauthorized Access** — 1326106 — Reduces damage taken from by % for up to .

        - **Purging Protocol** — 1333946 — The Seat of the Architect attempts to purge players with outside , inflicting X Arcane damage every X sec for X. This effect stacks every sec.

  - **Lockdown** — 1321568 *(flags 2, difficulty mask 0)*

    - **Lockdown Network** — 1319895 — A network of titan beams links players, inflicting X Arcane damage every X sec and reducing their movement speed by %. The network dissipates once none of its beams cross, granting linked players .

      - **Unauthorized Access** — 1326106 — Reduces damage taken from by % for up to .

        - **Purging Protocol** — 1333946 — The Seat of the Architect attempts to purge players with outside , inflicting X Arcane damage every X sec for X. This effect stacks every sec.

    - **Umbral Grasp** — 1335603 — twists and mimics , marking the remaining players with Void energy. After X, each mark detonates, inflicting X Shadow damage to the marked player.

      - **Dark Tethers** — 1335607 — Tendrils of Void energy link players, inflicting X Shadow damage every X sec and reducing their movement speed by %. The network dissipates once none of its tethers cross.

  - **Deploy Constructs** — 1321060 — The Echo of Archaedas directs beams of titan energy across the chamber, fabricating a Worldcore Warder and several Containment Apparatuses.

    - **Projected Plating** — 1321071 *(flags 1, difficulty mask -1)* — The Echo of Archaedas reinforces Worldcore Warders within yards with holographic titansteel plating, reducing their damage taken by X%.

    - **Worldcore Warder**

      - **Titanic Resonance** — 1319665 — The Worldcore Warder gains Resonance every sec while outside . Upon reaching Resonance, its damage done permanently increases by X%. Within , the Warder instead loses Resonance every sec. A Warder drained of all Resonance explodes with .

        - **Corruption Overload** — 1323334 — The Worldcore Warder explodes, inflicting Shadow damage to all players and an additional Shadow damage every sec for .

      - **Reverberating Slams** — 1331541 — The Worldcore Warder slams the ground twice. Each impact inflicts X Arcane damage to all players.

      - **Neutralizing Shield** — 1334568 *(flags 2, difficulty mask 0)* — The Worldcore Warder shields itself at X% health, absorbing damage equal to % of its maximum health. While the shield holds, it afflicts all players with every sec. The strength of this effect increases with each pulse.

        - **Neutralization** — 1334571 — Absorbs the next healing received.

    - **Containment Apparatus**

      - **Power Failure** — 1335031 — A Containment Apparatus that enters loses power and falls back to emergency reserves, disabling all of its abilities except for .

        - **Titanic Barrage** — 1319739 — The Containment Apparatus blasts several players with a salvo of titan energy, inflicting X Arcane damage.

      - **Containment** — 1326841 — The Containment Apparatus tethers the nearest player, inflicting X Arcane damage every X sec and reducing their movement speed by X%. Interrupting the apparatus redirects the tether to the interrupter and makes the apparatus immune to interrupts for X.

      - **Defense Matrix** — 1326870 — The Containment Apparatus shields itself, reducing its damage taken by % and making it immune to forced movement.

      - **Extermination Beam** — 1326892 — The Containment Apparatus channels a torrential beam of destruction that inflicts X Arcane damage every X sec to players within it.

  - **Forging Strike** — 1317329 *(flags 2, difficulty mask 0)* — The Echo of Archaedas slams his hammer into his current target, inflicting X Physical damage and X Arcane damage to players within yards and knocking the target back. The impact creates a . (Mythic: The impact also launches a into .)

    - **Replication Circuit** — 1329402 — A circuit of titan energy spreads from the impact, slowing players within it by X%. When it discharges, it inflicts Arcane damage to players still inside and forges X Holographic Guardians; along its path.

    - **Holographic Guardian**

      - **Directive: Whirlwind** — 1322317

      - **Directive: Bulwark** — 1318179 — The Echo of Archaedas commands his Holographic Guardians to raise barriers that inflict X Arcane damage to players who enter them, knocking them away and stunning them for X.

  - **Forging Strike** — 1317329 *(flags 2, difficulty mask 0)* — The Echo of Archaedas slams his hammer into his current target, inflicting X Physical damage and X Arcane damage to players within yards and knocking the target back. The impact creates a . (Mythic: The impact also launches a into .)

    - **Tempered Spark** — 1335375 — A spark of tempered titan energy arcs and crashes down into , inflicting X Arcane damage to players within X yards of the impact. If fails to hit a player, it inflicts X Arcane damage to all players instead. Upon impact, the corrupted spark rebounds out of as an .

      - **Eclipsed Spark** — 1335384 — A Void-infused spark arcs out of , absorbing the next X healing received by players within X yards of the impact. If it fails to hit a player, it absorbs the next X healing received by all players instead. Upon impact, the spark rebounds back into as a .

    - **Replication Circuit** — 1329402 — A circuit of titan energy spreads from the impact, slowing players within it by X%. When it discharges, it inflicts Arcane damage to players still inside and forges X Holographic Guardians; along its path.

    - **Holographic Guardian**

      - **Directive: Whirlwind** — 1322317

      - **Directive: Bulwark** — 1318179 — The Echo of Archaedas commands his Holographic Guardians to raise barriers that inflict X Arcane damage to players who enter them, knocking them away and stunning them for X.

  - **Stellar Might** — 1331618 — The Echo of Archaedas' melee attacks imbue him with additional strength, increasing his autoattack damage by X%. This effect stacks. When the Echo of Archaedas switches to a new target, is reset.

  - **Void Convulsions** — 1327328 *(flags 2, difficulty mask 0)* — A player or construct that crosses the edge of causes the Void to convulse, inflicting Shadow damage to all players.

  - **Resonance of the Worldsoul** — 1325973 — The Seat of the Architect thrums with titanic power, inflicting X Arcane damage every sec to players outside .

- **Intermission: Meltdown**: The Echo of Archaedas falls silent as the Void overwhelms the mainframe that sustains him.

  - **Umbral Grasp** — 1335978 *(flags 2, difficulty mask 0)* — (Mythic: While Umbral Grasp is active, Malevolent Upload does not occur.)

    - **Dark Tethers** — 1335607 — Tendrils of Void energy link players, inflicting X Shadow damage every X sec and reducing their movement speed by %. The network dissipates once none of its tethers cross.

  - **Malevolent Upload** — 1329135 *(flags 1, difficulty mask -1)* — Void within the Worldcore Mainframe projects Corrupted Custodians across the chamber, inflicting Shadow damage to players within yards of impact.

    - **Corrupted Custodian** *(flags 1, difficulty mask -1)*

      - **Overwrite** — 1326117 — The Corrupted Custodian channels Void energy into the Mainframe Component it carries, increasing the damage of by X% while it channels. This effect stacks.

      - **Mainframe Component** — 1324619 — Each slain Corrupted Custodian jettisons its Mainframe Component, inflicting X Arcane damage to players within X yards of its location. Components can be carried and deposited into the Worldcore Mainframe.

      - **Reactor Shielding** — 1336071 *(flags 2, difficulty mask 0)* — The Mainframe Component stabilizes itself within a protective matrix, preventing the component from being carried and knocking away nearby players. vaporizes the shield, rendering it inert.

  - **Runaway Meltdown** — 1325471 — The Worldcore Mainframe surges with Void energy every sec, inflicting X Shadow damage to all players. Returning enough Mainframe Components ends the meltdown and triggers .

    - **Core Discharge** — 1321042 — The restored Worldcore Mainframe releases a burst of corrupted energy as the Echo of Archaedas reassembles, inflicting Shadow damage to all players and knocking them away.

  - **Dark Lightning** — 1325258 — Void lightning arcs from the Worldcore Mainframe toward several players, inflicting Shadow damage to players within yards of each impact.

  - **Whispers of the Worldsoul** — 1326588 — The Seat of the Architect thrums with an insidious power, inflicting Shadow damage every X sec to all players.

- **Stage Two: Totality**: The Echo of Archaedas succumbs to corruption as the Dark Eclipse waxes toward endless night.

  - **Totality** — 1324139 — The Echo of Archaedas channels Void energy into the Worldcore Mainframe, inflicting X Shadow damage to all players every sec for .

  - **Eclipsed Verdict** — 1318047 — The Echo of Archaedas slams his current target with Void-infused force, inflicting X Physical damage and applying to players within X yards of the impact. The impact also launches several Corrupted Masses into the air.

    - **Null Fracture** — 1323491 — Inflicts X Shadow damage every sec and increases damage taken from by % for . This effect stacks.

    - **Corrupted Mass** — 1323561 — A suspended Corrupted Mass slowly falls toward the floor. Players standing beneath draw it closer to them. The Corrupted Mass bursts when it lands, inflicting X Shadow damage to all players and afflicting them with .

      - **Corruption** — 1323705 — Absorbs the next healing received. While the absorb persists, damage taken from is increased by %.

  - **Stellar Collapse** — 1336023 *(flags 2, difficulty mask 0)* — When a lands it sheds stellar material, inflicting X Shadow damage split evenly among players within yards and afflicting them with . If fails to hit at least players, the effect inflicts full damage to all players.

    - **Echo of Oblivion** — 1336028 — Increases damage taken from by % for . This effect stacks.

  - **Darkened Cosmos** — 1330345 — The Echo of Archaedas calls down darkened remnants of stars on several players. After X, each shard crashes to the ground, inflicting X Shadow damage to players within X yards of the impact.

    - **Umbral Constellation** — 1330971 — Beams of Void energy link the darkened stars into constellations, inflicting Shadow damage every sec to players within and reducing their movement speed by %.

  - **Directive: Eradicate** — 1333721 *(flags 2, difficulty mask 0)* — The Echo of Archaedas summons Corrupted Guardians that arc cascading waves of lightning. Each wave inflicts X Shadow damage to players it hits and stuns them for X.

  - **Whispers of the Worldsoul** — 1326588 — The Seat of the Architect thrums with an insidious power, inflicting Shadow damage every X sec to all players.

#### Xal'atath (encounter 8)

- *Overview*: Xal'atath turns armies against each other with Whispers of Dissension (1315504). Her cosmic orbs dominate the battlefield, and the weak-minded surrender to her Psychic Torment (1315496). Those who survive the relentless deceptions are imprisoned deep within the Eyes of Midnight (1315516). Conquer Dark Recollections (1315584) of the past in order to break free and exact revenge. Despite it all, nothing can stop what is to come. Her Ascension (1324274) is inevitable. Drive back the eclipse before Xal'atath Devours the Worldsoul (1315643) and Azeroth is lost forever.

  - *Tanks*: Hungering Strikes (1319847) feed the Blade of the Black Empire (1315514). Heavenfall (1315638) inflicts massive Cosmic Damage.

  - *Damage Dealers*: Face your fears to escape Psychic Torment (1315496). Twilight Execution (1315618) accumulates all damage dealt to Xal'atath.

  - *Healers*: Face your fears to escape Psychic Torment (1315496). Maw of Infinity (1315632) inflicts heavy damage to all players.

- **Stage One: The Harbinger** *(flags 1, difficulty mask -1)*: The nightmares prevail. Face their maker.

  - **Whispers of Dissension** — 1315504 — Xal'atath sows doubt among players, creating distrust between them.

    - **Betrayal** — 1321811 — Contact between dissenting players results in bloodshed.

  - **Psychic Torment** — 1315496 *(flags 2, difficulty mask 0)* — Upon reaching 100 energy, Xal'atath infiltrates the minds of all players, inflicting X Shadow damage as they become .

    - **Tormented** — 1315502 — The player becomes trapped inside their own mind for up to before they are lost forever.

    - **Nightmares** — 1322306 — Nightmares of Xal'atath haunt the . Face your fears to escape.

  - **Psychic Torment** — 1315496 *(flags 2, difficulty mask 0)* — (Heroic and Mythic: On Heroic difficulty, Xal'atath terrorizes players with Mind Rend.)

    - **Tormented** — 1315502 — The player becomes trapped inside their own mind for up to before they are lost forever.

    - **Mind Rend** — 1335355 *(flags 2, difficulty mask 0)* — Xal'atath rives the nightmare realm, inflicting X Shadow damage to any players ripped apart.

    - **Nightmares** — 1322306 — Nightmares of Xal'atath haunt the . Face your fears to escape.

  - **Psychic Torment** — 1315496 *(flags 2, difficulty mask 0)* — (Mythic: On Mythic difficulty, Xal'atath assumes a Sinister Form.)

    - **Tormented** — 1315502 — The player becomes trapped inside their own mind for up to before they are lost forever.

    - **Sinister Form** — 1335366 *(flags 2, difficulty mask 0)* — Now it's personal.

      - **Sinister Mask** — 1335363 *(flags 2, difficulty mask 0)* — Xal'atath veils herself in darkness, absorbing damage for . The shield bursts upon expiration, inflicting what remains as Shadow damage.

      - **Sinister Hand** — 1335365 *(flags 2, difficulty mask 0)* — Xal'atath summons wicked meteors that inflict X Shadow damage within yards. If no player is struck, the impact inflicts X Shadow damage.

      - **Sinister Cloak** — 1335362 *(flags 2, difficulty mask 0)* — Xal'atath shrouds players in suffocating shadows, absorbing their next healing received.

    - **Mind Rend** — 1335355 *(flags 2, difficulty mask 0)* — Xal'atath rives the nightmare realm, inflicting X Shadow damage to any players ripped apart.

    - **Nightmares** — 1322306 — Nightmares of Xal'atath haunt the . Face your fears to escape.

  - **False Promises** — 1315507 *(flags 2, difficulty mask 0)* — Xal'atath channels malicious energy, inflicting X Shadow damage to all players every X sec for X. Projections of Xal'atath appear to cast a series of . Do they tell the truth?

    - **Entrap** — 1321531 — The projection of Xal'atath blasts a wave of darkness, inflicting Shadow damage to players struck and reducing their movement speed by X% for X.

  - **False Promises** — 1315507 *(flags 2, difficulty mask 0)* — (Heroic and Mythic: On Heroic difficulty, the projections of Xal'atath become Two-Faced.)

    - **Two-Faced** — 1335325 *(flags 2, difficulty mask 0)* — Different faces to different people.

    - **Entrap** — 1321531 — The projection of Xal'atath blasts a wave of darkness, inflicting Shadow damage to players struck and reducing their movement speed by X% for X.

  - **False Promises** — 1315507 *(flags 2, difficulty mask 0)* — (Mythic: On Mythic difficulty, the projections of Xal'atath begin Paltering.)

    - **Paltering** — 1335326 *(flags 2, difficulty mask 0)* — Truths and lies blend together.

    - **Two-Faced** — 1335325 *(flags 2, difficulty mask 0)* — Different faces to different people.

    - **Entrap** — 1321531 — The projection of Xal'atath blasts a wave of darkness, inflicting Shadow damage to players struck and reducing their movement speed by X% for X.

  - **Eyes of Midnight** — 1315516 — Xal'atath deploys the cosmic orbs from her shoulders.

    - **Obliterate** — 1335398 *(flags 2, difficulty mask 0)* — The lock onto targets and charge lasers, firing upon cast or interrupt. Players struck are vaporized for up to X% of their max health as Cosmic damage.

    - **Barrage** — 1332490

    - **Plummet** — 1332589

      - **Pulverized** — 1332588 — Crushing wounds inflict X Cosmic damage every sec for . This effect stacks. Increases damage taken from by %.

    - **Swarm** — 1321384

      - **Scar** — 1333768 — The dimensional rift brands the ground, inflicting X Cosmic damage every X sec to players within it.

  - **Blade of the Black Empire** — 1315514 — Xal'atath eviscerates her current target, inflicting X Physical damage plus all damage harvested by . The brutal gash absorbs X healing and increases damage taken from by X% for X.

  - **Hungering Strikes** — 1319847 — Xal'atath's melee attacks inflict an additional X Shadow damage. The dagger feasts on its host, accumulating % of unmitigated Shadow damage.

  - **Supremacy** — 1315524 — Xal'atath's dominating presence inflicts X Shadow damage every sec.

- **Stage Two: Descent into Darkness**: The end is nigh. Remember what led you here.

  - **One With the Worldsoul** — 1315588 — Xal'atath siphons energy from the Worldsoul to feed her ascension.

  - **Horizon's Gates** — 1315583

  - **Dark Recollections**: The Eyes of Midnight witnessed everything.

    - **Memory of the Beguiled** — 1319686 — Memories of a nerubian queen.

      - **Abyssal Infusion** — 1334424 — The memory afflicts players with dark energy, inflicting X Cosmic damage every X sec for X to players within X yards. Upon expiration, the energy ruptures into an .

        - **Abyssal Conduit** — 1334430 — Void conduits tear open, inflicting X Cosmic damage to players within X yards. The conduits teleport players between them when touched.

          - **Abyssal Reverberation** — 1334465 *(flags 2, difficulty mask 0)* — Abyssal energy explodes after , inflicting X Cosmic damage to players within X yards.

          - **Conduit Ejections** — 1334460 *(flags 2, difficulty mask 0)* — Abyssal fragments launch out from the conduit, inflicting X Cosmic damage to players in their paths and knocking them away.

      - **Frothing Gluttony** — 1315594 — The memory draws in a ring of cosmic energy, inflicting X Cosmic damage every X sec for X to players that touch it and reducing their movement speed by X%.

        - **Consume** — 1334477 — The memory consumes the essence of its victim, inflicting X Cosmic damage.

        - **Glutton Threads** — 1334476 — The memory grips all players with web threads, pulling them toward its frothing maw. This pull force increases over time.

      - **Web Blades** — 1315596 — Silk strands pull bladed webbing, inflicting X Cosmic damage to players struck and reducing their movement speed for X.

    - **Memory of the Abandoned** — 1322680 — Memories of a cartel goblin.

      - **Scatterblast Canisters** — 1334583 — The memory blasts players in a frontal cone, inflicting X Cosmic damage and increasing damage taken from by X% for X. This damage is split evenly among affected players. All targets become afflicted with .

        - **Mechengineer's Canisters** — 1334590 — The memory's experiment covers afflicted enemies, absorbing healing for up to . Upon expiration or consuming this healing, a is incurred.

          - **Canister Detonation** — 1334591 *(flags 2, difficulty mask 0)* — Explodes, inflicting up to Cosmic damage to (Heroic and Mythic: all players; otherwise: the wearer) based on the remaining healing absorb in the .

          - **Canister Detonation** — 1334591 *(flags 2, difficulty mask 0)* — (Heroic and Mythic: On Heroic difficulty, Canister Detonation affects all players.)

      - **Big Bad Buncha Bombs** — 1334613 — The memory calls in explosives which (mostly) detonate moments later, inflicting X Cosmic damage and applying . However, some of the fuses within the bunch scatter about the arena.

        - **Blast Burns** — 1334623 — The ordinance singes slowpokes, inflicting Cosmic damage every sec for . This effect stacks.

        - **Bad Belated Boom** — 1334633 — Loaded with out-of-compliance "safety fuses," these bombs scatter and detonate late, inflicting X Cosmic damage to players within X yards and applying .

        - **Sapper's Satchel** — 1334639 — Marked players gain a value pack! After X, these detonate, inflicting X Cosmic damage to players within X yards and applying both (Heroic and Mythic: and .; otherwise: .)

      - **Suppression** — 1334640 — The memory shrapnels subordinates for X, inflicting X Cosmic damage plus an additional X Cosmic damage every X sec to players within X yards of indicated locations for X. This effect stacks.

    - **Memory of the Subjugated** — 1319688 — Memories of an ethereal king.

      - **Decree: Oath-Bound** — 1315600 — The memory declares a trial of loyalty, inflicting X Cosmic damage to all players and applying .

        - **Oath-Breaker** — 1323285 — An oath shatters, inflicting Shadow damage to all players.

        - **Invoke the Oath** — 1323293 — The memory invokes the oath, converting any player that is still into .

          - **King's Thrall** — 1323290 — A player succumbs to their oath, becoming mind-controlled for X. The Void invigorates the player, healing them to full health. Upon expiration, the player explodes, inflicting X Cosmic damage to all players.

      - **Subjugation Rule** — 1323302 — The memory executes a combination of strikes to subdue players.

        - **Conquer** — 1315598 — The memory smashes its current target, inflicting X Cosmic damage split among all players within X yards, knocking them upwards. Players struck lose an application of and take X% increased damage from for X.

        - **Vanquish** — 1323119 — The memory cleaves its current target, inflicting X Physical damage and an additional X Cosmic damage to all players in front of it, knocking them away.

      - **Command: Behead** — 1323304 *(flags 2, difficulty mask 0)* — The memory commands its drake to shred players with its claws, inflicting X Cosmic damage and dragging any players caught within their path.

      - **Command: Besiege** — 1323305 — The memory commands its drake to sweep across the sky, exhaling a breath that inflicts X Cosmic damage to any players within it.

    - **Memory of the Devoured** — 1319689 — Memories of a void lord.

      - **Oblivion** — 1334706 — The memory instantly devours any player who enters its body for any reason, killing them horribly.

      - **Extinguish the Stars** — 1334712 — The memory calls down around it over , each inflicting X Cosmic damage to all players plus an additional X Cosmic damage to players within X yards of the impact location. The then begin to orbit the memory and project a .

        - **Gravity Well** — 1334719 — project a that inflicts X Cosmic damage every X sec to players within X yards and reduces their movement speed by X%. The memory cannot players affected by a .

      - **Devour** — 1315602 — The memory attempts to devour all players, inflicting X Cosmic damage every X sec for X. After X, any player outside of a 's is immediately pulled into the memory and consigned to .

      - **Darkened Sky** — 1335862 — The memory calls down a series of massive celestial objects that collide with the ground one after another. Each impact inflicts X Cosmic damage to players within X yards and triggers a .

        - **Shadowquake** — 1335884 — A tremendous shockwave of dark energy radiates outward from the impact, inflicting X Cosmic damage to players on contact and increasing damage taken from by X% for X. This effect stacks.

      - **Fists of the Voidlord** — 1334679 — The memory's melee attacks disrupt the very fabric of space, forcing its target into melee range if they can't be reached and inflicting X Cosmic damage to players within X yards.

    - **Memory of the Unbridled [Memory of the Corrupted]** — 1319690 — Memories of an elven ranger.

      - **Devouring Cosmos** — 1335970 — The memory calls upon the unending cosmos to consume its foes. Players caught within suffer X Cosmic damage every X sec and receive X% reduced healing and absorbs.

      - **Aspect of the End** — 1315604 — The memory marks players with consuming arrows, reducing their healing received by X% until they move yards away from the arrow. This effect stacks, growing in intensity every X sec. Upon removal, a is triggered.

        - **Gravity Collapse** — 1315605 — Reverberating darkness knocks the target upwards and inflicts X Cosmic damage to all other players.

      - **Grasp of Emptiness** — 1335966 — Ancient obelisks grasp players with Void energy, inflicting X Cosmic damage every X sec and reducing their movement speed by X% for X. Upon removal, fires out through each obelisk.

        - **Bursting Emptiness** — 1315510 — A backlash of magic blasts out from each obelisk, inflicting X Cosmic damage to all players struck.

    - **Memory of the Profaned [Memory of the Weaponized]** — 1319691 — Memories of a dark naaru.

      - **The Dark Archangel** — 1315607 — The memory transfigures into an unholy weapon of godlike destruction, firing a cataclysmic blast that inflicts deadly Cosmic damage to all players.

      - **Death's Requiem** — 1334534 *(flags 2, difficulty mask 0)* — The memory sings a dreadful melody before marking players with a corresponding to each note. Collision between marked players activates each .

        - **Dark Rune** — 1334520 — Marked with a musical note, inflicting X Cosmic damage every sec. Upon activation, triggers either or .

          - **Resonance** — 1334530 — A hit in the correct order creates a transcendant toll, inflicting Cosmic damage to players within yards.

          - **Dissonance** — 1334531 — A hit out of order creates an echoing clamor, silencing the target and inflicting X Cosmic damage to all players every sec for .

      - **Light Siphon** — 1334515 — The memory invokes voracious rifts that hunger for light, inflicting X Cosmic damage to players within X yards every X.1 for up to X. Rifts that expire before they are satiated detonate in a .

        - **Stellar Implosion** — 1333316 — Space-time collapses, inflicting X Cosmic damage to all players.

      - **Dark Constellation** — 1323411 — The memory calls down dark stars, inflicting X Cosmic damage within X yards of each impact. The stars interconnect, inflicting X Cosmic damage to players within the patterns.

    - **Collective Memories** — 1322683 — are remembered and forgotten together, inflicting % of their damage taken to each other.

  - **Dark Eternities** — 1315570 — The darkness has become their reality. Who are you to say otherwise?

    - **Chains of Eternity** — 1334906 — Alleria and Turalyon are bound by interdimensional chains.

    - **Alleria Windrunner**

      - **One True Arrow** — 1315664 — Alleria unleashes the ultimate silver arrow, penetrating the and breaking everyone out.

    - **High Exarch Turalyon**

      - **One True Blade** — 1315678 — Turalyon unleashes his divine sword, sundering the and breaking everyone out.

  - **Spacetime Dilation** — 1315586 — Time is accelerated inside the , inflicting Cosmic damage every sec and increasing haste by %.

- **Intermission: Twilight's Vengeance**: The wicked shall atone. Exact your revenge.

  - **Xal'atath** *(flags 1, difficulty mask -1)*

    - **Reckoning** — 1315619 — Xal'atath struggles violently to break free from the family's power, inflicting X Twilight damage to all players every sec.

      - **Xal'atath Unleashed** — 1329253 — Xal'atath erupts with unstoppable rage. Your efforts were not enough.

  - **Arator** *(flags 1, difficulty mask -1)*

    - **Twilight Execution** — 1315618 — With the family's might combined, Arator stuns Xal'atath and calls down a grand hammer of Light and Void that descends from the sky upon her. The hammer strikes Xal'atath after , inflicting % of all the damage she took during that time.

      - **Twilight Thunder** — 1336176 — Bolts of Light and Void strike out from the hammer, inflicting X Twilight damage within X yards of each impact.

  - **Alleria Windrunner** *(flags 1, difficulty mask -1)*

    - **Void Empowerment** — 1315612 — Alleria channels into Arator, granting him the Void's power.

  - **High Exarch Turalyon** *(flags 1, difficulty mask -1)*

    - **Light Empowerment** — 1315615 — Turalyon channels into Arator, granting him the Light's power.

- **Stage Three: Empress of the Eclipse**: The eclipse is now. Experience ascension.

  - **Ascension** — 1315626 — Xal'atath draws upon the Worldsoul's energy and her own unbreakable will to constellate astronomic power, igniting in a brilliant eruption as she ascends to her final form.

  - **Devour the Worldsoul** — 1315643 — Upon reaching 100 energy, Xal'atath siphons power from Azeroth to fire in a cataclysmic beam, razing everything in her sights.

    - **Midnight Eclipse** — 1315644

    - **March of the Eclipse** — 1315645 — Xal'atath animates the , raising it into an army of void creatures that march forth and slaughter anyone in their path.

    - **Crescent of Light** — 1315646 — The family conjures a bastion of light, halting the at the last moment. Survivors within the become and gain a charge of .

      - **Emboldened** — 1315647 — Drive back the darkness. Gain % increased damage done. This effect stacks.

      - **Deliverance** — 1315648 — Call down a pillar of light at a targeted location, exterminating creatures within the .

    - **Might of the Worldsoul** — 1329981 — The Worldsoul's energy empowers Xal'atath, increasing her damage done by %. This effect stacks.

  - **Maw of Infinity** — 1315632 — Xal'atath enshrouds in her cape and collapses into a black hole, inflicting X Cosmic damage to all players every sec for . Any players who cross her event horizon are brutally devoured.

    - **Shreds of Infinity** — 1328956 — Streaks of stellar material are drawn into the singularity, expanding the event horizon and granting a shield absorbing the next X damage. Upon interception by a player, the streaks instead inflict X Cosmic damage every X sec. These effects stack.

  - **Fracture the Cosmos** — 1315637 — Xal'atath rends the very fabric of reality, inflicting X Cosmic damage to any players struck by the fissures.

  - **Galaxy's Cloak** — 1315628 *(flags 2, difficulty mask 0)* — Xal'atath whirls her cape, inflicting X Cosmic damage within X yards of all players as are left behind.

    - **Forgotten Stars** — 1315629 — Dying stars orbit players for up to X before going . Stars are instead destroyed upon impact with each other.

      - **Supernova** — 1320523 — The star detonates upon expiration, inflicting Cosmic damage to the orbited player.

  - **Galaxy's Cloak** — 1315628 *(flags 2, difficulty mask 0)* — (Heroic and Mythic: On Heroic difficulty and above, Galaxy's Cloak also leaves behind Forgotten Suns.)

    - **Forgotten Suns** — 1329974 — Burning suns orbit players for up to X before going . Suns are instead destroyed upon impact with each other. Impact with triggers a .

      - **Fusion Nova** — 1329962 — The violent collision of light and dark inflicts Twilight damage to the orbited players.

      - **Supernova** — 1329976 — The sun detonates upon expiration, inflicting Radiant damage to the orbited player.

    - **Forgotten Stars** — 1315629 — Dying stars orbit players for up to X before going . Stars are instead destroyed upon impact with each other.

      - **Supernova** — 1320523 — The star detonates upon expiration, inflicting Cosmic damage to the orbited player.

  - **Heavenfall** — 1315638 — Xal'atath opens the sky and calls down a galactic beam on her current target for , inflicting X Cosmic damage on impact and X Cosmic damage every X sec. The cataclysmic force radiates waves through space-time, inflicting up to X Cosmic damage to all players every sec, reduced based on distance.

    - **Heavenstruck** — 1323912 — Razed by powers above, increasing damage taken from by % for .

  - **Ruin** — 1315639 — Xal'atath hurls an unending barrage of asteroids at her current target, inflicting X Physical damage and X Cosmic damage with every impact.

  - **Azeroth Weeps** — 1315642 — The cries of a doomed Worldsoul inflict X Fire damage to all players every sec.
<!-- journal: end -->
