"""Boss mechanics shown on the Mechanics page, per boss.

Each mechanic is one or more WCL ability IDs, read as one of:
  "damage" — damage taken (WCL DamageTaken events, stored in mechanic_events)
  "debuff" — a debuff landing (WCL Debuffs applydebuff events, stored in mechanic_events)
  "death"  — a death whose killing blow was that ability (from the deaths table, so
             like all deaths: first 2 per pull, wipe-wipe cascades excluded)
  "collision" — players running into each other: the debuff landing on 2+ players at the
             same instant (stored in mechanic_events with "collided with <names>" as detail)
  "carrier-hit" — damage from the ability landing while the player carries `carrier_debuff`
             (stored with "hit by <ability>" as detail)
IDs were identified from real guild logs (2026-10).

Adding/changing a damage/debuff mechanic needs a re-ingest of the affected reports
(cheap: the raw WCL cache only downloads the new queries); death mechanics don't.
"""
import bisect
import math
from dataclasses import dataclass, field, replace

from app.death_limit import DEFAULT_DEATH_LIMIT, counted_deaths, trigger_counts


@dataclass(frozen=True)
class Mechanic:
    key: str                 # stored on MechanicEvent.mechanic
    label: str               # column header
    note: str                # tooltip: phase / what counts as a hit
    sources: tuple = field(default_factory=tuple)   # ((kind, ability_id), ...)
    # Roles not counted (judged per pull). Tanks by default: they take frontals, waves and
    # axes on purpose. Pass exclude_roles=() to count a mechanic for tanks too.
    exclude_roles: tuple = ("tank",)
    # "carrier-hit" sources: the debuff the player must be carrying when the damage lands.
    carrier_debuff: int = 0
    # "damage" sources: ignore periodic ticks (count the hit, not the DoT that follows).
    skip_ticks: bool = False
    # "damage" mechanics: only count periodic ticks (WCL tick=true), not the initial hit.
    ticks_only: bool = False
    # ((stored ability id, n), ...): per pull, only the first n players hit by that ability
    # count, each for their first hit — one mistake already loses the pull, so what follows
    # isn't on the next players. Players hit at the same ms keep WCL's event order.
    first_players: tuple = ()
    # (enemy cast id, (stored ability ids, ...)): events of those abilities from SOAK_BEFORE_MS
    # before to SOAK_AFTER_MS after that cast are the planned soak, not a mistake — except a collision
    # (stored "collided with ..."): its players' events from it to RULE_WINDOW_MS after count.
    soak: tuple = ()
    # (other mechanic key, stored ability id): a hit of this mechanic with an event from such a counted
    # event of the player's to RULE_WINDOW_MS after is the same mistake: both columns show it, totals count it once.
    same_as: tuple = ()
    # The difficulties this is tracked on (Warcraft Logs' ids). () = every tracked one (app/difficulty.py):
    # an ability's numbers come in for Heroic and Mythic alike from the day it is tracked, unless it says
    # otherwise here.
    difficulties: tuple = ()
    # "damage" mechanics counted once per application of the debuff: events less than this apart are the same
    # application (Fester Burst: one fail per time the player got it, however many of its ticks landed before
    # they died or immuned). 0 = every event is a hit.
    application_gap_ms: int = 0
    # (debuff ability id, ms): an event counts only if the player did NOT get that debuff in that time
    # before it (Gloombomb: Gravebound is the blast; the marked player's own doesn't count — and the mark,
    # stored under the same rule so the rule can see it, never counts: it is its own "marked" record).
    unless_marked: tuple = ()
    # (debuff ability id, ms): counts only if the player DID get that debuff in that time before it
    # (Gloombomb: a death from the bomb they were marked for).
    after_marked: tuple = ()
    # (debuff ability id, earliest ms, latest ms): counts only from earliest to latest ms after that debuff landed
    # on anyone in the pull (Gloombomb: the blast opens about 5 s after the marks, 4.9 to 5.2 s in every stored
    # wave, while Gravebound from a frontal lands at any other time).
    wave: tuple = ()
    # ((stored ability id, ms before, ms after), ...): an event doesn't count when the same player has a record of
    # that ability in the pull from that long before to that long after it, whatever their role and whether that
    # record counts (Gloombomb: Soul Sever's hit lands Gravebound in the same instant or up to 100 ms later, and
    # Soul Sever is its own column).
    not_with: tuple = ()


BOSS_MECHANICS: dict[str, list[Mechanic]] = {
    "The Coiled Altar": [
        Mechanic("axe-grinder", "Axe Grinder", "P1 — hit by a roaming axe (Axegrinder)",
                 (("damage", 1285017),)),
        Mechanic("sever-p1", "Sever (P1)", "P1 — hit by the frontal Sever",
                 (("damage", 1299684),)),
        # Owner (2026-12-31): any role, and the note says what the death is: Gravebound spawns ghosts that must be
        # walked into; left alone it kills about 11 s after it landed (1297906), or 3 to 6 s after (1308330: both
        # are named Gravebound in the logs). Whichever put it on the player counts: a Gloombomb's mark or blast,
        # Soul Sever, Blighted Sever.
        Mechanic("gravebound-deaths", "Gravebound (deaths)",
                 "P2 onwards — died to Gravebound: didn't walk into the ghosts it spawned, whichever put it on "
                 "you (a Gloombomb's mark or blast, Soul Sever, Blighted Sever). Any role",
                 (("death", 1297906), ("death", 1308330)), exclude_roles=()),
        Mechanic("malevolent-resonance", "Malevolent Resonance",
                 "P2 onwards — got the debuff from your ghost touching another player's ghost",
                 (("debuff", 1310744),)),
        Mechanic("sever-p3", "Sever (P3)", "P3 — hit by the frontal Blighted Sever",
                 (("damage", 1307292),)),
        # Added 2026-10-23 (owner picked from the tier review). Noxious Ground: Fangs' poison puddles,
        # only ticks, 1-2 players at a time (ticks merge into one hit per stand-in). Soul Sever:
        # Malacrass's P2 frontal, 320 of 356 hits were only the tank; its DoT 1312630 isn't counted.
        Mechanic("noxious-ground", "Noxious Ground", "Stood in a poison puddle (Noxious Ground)",
                 (("damage", 1283290),)),
        Mechanic("soul-sever", "Soul Sever", "P2 onwards — hit by the frontal Soul Sever",
                 (("damage", 1286620),)),
        # Owner (2026-12-12): blame per player for the orb wipes, like Ula'tek's egg column. Nothing is
        # fetched for it ("blame" isn't an event kind): on a pull lost to orbs it counts exactly the players
        # blamed (wipe_blames, by hand too, any role: counted_events); there are no other events.
        Mechanic("orb-wipe", "Orbs blew up",
                 "A pull lost to orbs blowing up: the players blamed for it (same as Wipes caused, by hand too). "
                 "A purple the Sever missed (its carrier was hit by the Sever), or walking into a purple carrying a green",
                 (("blame", 1299838),)),
        # Owner (2026-12-31), two columns. Gloombomb 1310881 marks 3-4 players; 5 s later (4.9 to 5.2 s in every
        # stored wave) each marked player gets Gravebound 1286837, and so does anyone within 15 yd (1 Dec kill:
        # five waves of 4 marks and 4 Gravebound, one of 4 and 6; 19 Nov #15: 14 for 4 marks). The marks are
        # stored under the first column so both rules can see them; a mark never counts (it is its own "marked"
        # record). Gravebound also comes from the two frontals, at any other time: Soul Sever's hit 1286620 lands
        # it in the same instant or up to 100 ms later (462 stored pairs), and stage three's Blighted Sever lands
        # it with a debuff of its own that the site doesn't store (239 stored, 192 on tanks). So the blast column
        # counts Gravebound only 4.5 to 5.5 s after a mark on anyone (`wave`) and never beside the player's own
        # Soul Sever hit (`not_with`): Soul Sever is its own column (owner). Tanks count here too (owner): 20 of
        # the blasts before the pulls were lost hit a tank.
        Mechanic("gloombomb-aoe", "Gloombomb (AoE)",
                 "Stood in a Gloombomb's blast: got Gravebound without being marked for one (any role)",
                 (("debuff", 1286837), ("debuff", 1310881)), unless_marked=(1310881, 8_000),
                 wave=(1310881, 4_500, 5_500), not_with=((1286620, 500, 500),), exclude_roles=()),
        Mechanic("gloombomb-death", "Gloombomb (death)",
                 "Marked for a Gloombomb and died from its explosion (any role)",
                 (("death", 1310883),), after_marked=(1310881, 15_000), exclude_roles=()),
    ],
    "Sszorak": [
        # The debuff landing + the tornado's direct hit (not its ~5 s of damage ticks, so a 2nd tornado
        # during the DoT is its own hit). Since 2026-10-23 counted like every other damage mechanic
        # (owner's call): a 2nd tornado on someone already debuffed (WCL logs a stack, not a new
        # debuff) and immune/shielded 0-damage hits count too — 856 vs 785 debuff-only.
        Mechanic("tempest", "Tempest", "Hit by Tempest (one per hit — the damage-over-time ticks don't add up)",
                 (("debuff", 1287083), ("damage", 1287083)), skip_ticks=True),
        # Added 2026-10-23. Caustic Claws: venom landing on circles, 182 of 259 hits on 1 player.
        # Caustic Residue: the puddles it leaves, ticks merge per stand-in. Ravage: tank frontal
        # (516 of 534 hits only the tank) — counts anyone else in the cone.
        Mechanic("caustic-claws", "Caustic Claws", "Hit by venom landing (Caustic Claws circles)",
                 (("damage", 1305998),)),
        Mechanic("caustic-residue", "Caustic Residue", "Stood in a venom puddle (Caustic Residue)",
                 (("damage", 1296667),)),
        Mechanic("ravage", "Ravage", "Hit by the tank frontal Ravage",
                 (("damage", 1277101),)),
    ],
    "Ula'tek": [
        # Owner's rule (2026-10-26): every wave hit counts here, egg or not. A wave that hatched your egg
        # also counts under egg hatched, but a player's total counts that hit once.
        Mechanic("caustic-waves", "Caustic Waves",
                 "Hit by Caustic Waves (if it hatched your egg, it's also an egg hatched; the total counts it once)",
                 (("damage", 1292403),), same_as=("egg-hatched", 1292403)),
        # Blightscale Wretch's Fester Burst: an impact on everyone, then 12 s of ticks on players
        # more than 10 yd from the Wretch. Only the ticks count (positions confirmed: tick-takers
        # stood ~28 yd away, everyone else ~8 yd); 12 ticks merge into one hit per burst.
        # One fail per time the player got it (owner, 2026-12-20), not per tick: a death or an immunity
        # midway cuts the ticks short. Measured on the guild's logs (16,320 ticks): inside one application
        # the ticks come 0.5-1.5 s apart for the debuff's 12 s, and two applications are never under 21 s
        # apart. 10 s lies between, so one application is one hit however long it lasts.
        Mechanic("fester-outside", "Outside Fester Burst",
                 "More than 10 yd from the Blightscale Wretch when Fester Burst went off: one fail per time",
                 (("damage", 1310763),), ticks_only=True, application_gap_ms=10_000),
        # Egg mistakes, one column:
        #  - every hit by Noxious Splash 1307635 — the debuff (your egg cracked) or its direct
        #    damage (a neighbour's egg cracked next to you); its damage-over-time ticks don't
        #    add up. When 2+ players are splashed at once, the detail names who collided.
        #  - Caustic Waves 1292403 hitting someone carrying an egg (Noxious Shell 1307612):
        #    verified, every such hit hatched the egg at that moment.
        # Hits within 3 s merge into one. (Eggs ending normally apply Rancid Yolk — the
        # scheduled hatch, not a mistake.) Owner's rule (2026-10-22), a cracked egg wipes the
        # pull anyway: per pull only the first 2 players hit by Noxious Splash and the first
        # player whose egg Caustic Waves hatched count.
        # The soak: Gore Rattle's slam (logged as the Spectral Coils' cast 1299010, twice ~3.6 s
        # apart) breaks the eggs on purpose. Splashes from 2.5 s before it to 0.5 s after are the
        # soak, not counted (the log's cast trails the on-screen hit by up to ~2 s; the owner
        # checked 10-18 pull 35 against the VOD). Except a collision (owner, 2026-10-26: 2 eggs cracking
        # together is a viper, not the soak — 10-26 pull 17): it counts, a solo splash there doesn't.
        # Owner's rule (2026-10-27): on a pull lost to a viper, this column = exactly the players blamed for
        # it ("wipes caused", by hand too, tanks included) — counted_events. The rules below are for the rest.
        Mechanic("egg-hatched", "Noxious Splash / egg hatched",
                 "On a pull lost to a viper: the players blamed for it (same as Wipes caused, by hand too). "
                 "Other pulls: hit by Noxious Splash (your egg or a neighbour's; first 2 players per pull), or hatched your egg "
                 "by getting hit by Caustic Waves (first player per pull). Later ones don't count (it's a wipe), "
                 "nor do solo splashes at the slam (the soak; a collision there counts).",
                 (("debuff", 1307635), ("damage", 1307635), ("collision", 1307635), ("carrier-hit", 1292403)),
                 carrier_debuff=1307612, skip_ticks=True, first_players=((1307635, 2), (1292403, 1)),
                 soak=(1299010, (1307635,))),
        # Falling Debris: avoidable rocks ~150-165 s into the pull; one player per impact
        # (11 of 12 impacts), no ticks.
        Mechanic("falling-debris", "Falling Debris", "Hit by Falling Debris",
                 (("damage", 1286885),)),
        # Added 2026-10-23: P2 swirlies, 31 of 39 hits on 1 player.
        Mechanic("virulent-spit", "Virulent Spit", "P2 — hit by a Virulent Spit swirly",
                 (("damage", 1302982),)),
    ],
    # Bosses below added 2026-10-23 from the tier review (guides + own logs: each ability hits
    # 1-2 players at a time, i.e. someone stood in it — not raid damage). Nymrissa/Kith'ix skipped
    # (owner: not proper prog bosses).
    "The Twin Fangs": [
        Mechanic("sanguine-storm", "Sanguine Storm", "Hit by a Sanguine Storm swirly (Ithraz's dive)",
                 (("damage", 1306876),)),
        Mechanic("vile-flood", "Vile Flood", "Hit by the spinning beam Vile Flood",
                 (("damage", 1294605),)),
    ],
    "Vashnik the Malignant": [
        Mechanic("plague-wave", "Plague Wave", "Hit by a Plague Froth wave",
                 (("damage", 1295798),)),
        Mechanic("stygian-burst", "Stygian Burst", "Hit by a swirly around a Stygian-infected player",
                 (("damage", 1302489),)),
        Mechanic("umbral-ejection", "Umbral Ejection", "Hit by a swirly from a dying Shrouded Venom add",
                 (("damage", 1286737),)),
    ],
    "The Lost Explorers": [
        Mechanic("evil-eyes", "Evil Eyes", "Hit by an Evil Eyes swirly",
                 (("damage", 1292764),)),
        Mechanic("throw-junk", "Throw Junk", "Hit by a thrown box",
                 (("damage", 1291935), ("damage", 1306127))),
        Mechanic("blast-wave", "Blast Wave", "Hit by the Explosive Surprise shockwave",
                 (("damage", 1305844),)),
    ],
    "Entombed Sentinels": [
        Mechanic("living-venom", "Living Venom", "Hit by venom flying back to the Breath",
                 (("damage", 1284209),)),
    ],
    "Nek'zali the Soulcoiler": [
        Mechanic("soul-transfer", "Soul Transfer", "Intermission — hit by the Soul Transfer line",
                 (("damage", 1295085),)),
    ],
}


# Raid order of each raid, the newest first (owner, 2026-10-23 for The Venomous Abyss; 2026-12-31 for The
# Worldcore): every page lists a raid's bosses in this order. The names are the game's own names of the encounters,
# as Warcraft Logs writes them (docs/the-worldcore.md for the next raid). Bosses not listed go last, by name.
RAID_ORDER = {
    "The Worldcore": ("Azhemoth", "Keth'rezar, Oblivion's Grasp", "Forgewatcher Eccutus", "Vixilath",
                      "Gemellus Prime", "The Oracle", "Echo of Archaedas", "Xal'atath"),
    "The Venomous Abyss": ("Nek'zali the Soulcoiler", "Entombed Sentinels", "The Lost Explorers",
                           "Vashnik the Malignant", "Sszorak", "The Twin Fangs", "The Coiled Altar", "Ula'tek"),
}
BOSS_ORDER = tuple(boss for raid in RAID_ORDER.values() for boss in raid)


# Not imported at all (owner, 2026-10-23: not proper prog bosses) — no pulls, deaths or parses stored.
IGNORED_BOSSES = frozenset({"Nymrissa Wavecaller", "Kith'ix"})


def boss_order_key(name: str) -> tuple:
    return (BOSS_ORDER.index(name) if name in BOSS_ORDER else len(BOSS_ORDER), name)


def death_ability_ids(mechanic: "Mechanic") -> list[int]:
    return [aid for kind, aid in mechanic.sources if kind == "death"]


COLLISION_WINDOW_MS = 500
# The carrier debuff is removed a few ms *before* the hatching hit is logged.
CARRIER_GRACE_MS = 500


def carrier_hits(damage: list[dict], debuff_events: list[dict], carrier_debuff: int) -> list[dict]:
    """Damage events that landed while the target carried `carrier_debuff` (or within
    CARRIER_GRACE_MS after it was removed, since the hit that removes it logs just after)."""
    windows: dict[int, list[list]] = {}
    for e in sorted(debuff_events, key=lambda e: e["timestamp"]):
        if e.get("abilityGameID") != carrier_debuff:
            continue
        if e.get("type") == "applydebuff":
            windows.setdefault(e["targetID"], []).append([e["timestamp"], None])
        elif e.get("type") == "removedebuff" and windows.get(e["targetID"]):
            windows[e["targetID"]][-1][1] = e["timestamp"]
    return [d for d in damage
            if any(a <= d["timestamp"] <= (r + CARRIER_GRACE_MS if r is not None else float("inf"))
                   for a, r in windows.get(d.get("targetID"), []))]


def collisions(events: list[dict], trigger_ids: set[int]) -> list[tuple[int, set[int]]]:
    """Player collisions in one pull: the trigger debuff landing on 2+ players within
    COLLISION_WINDOW_MS of each other. Returns [(time_ms, {actor ids involved}), ...].

    A trigger on a single player isn't a collision we can prove — for Ula'tek's Noxious
    Splash, the other egg carriers were usually 18-50 yd away then (checked via cast
    positions), i.e. the egg cracked some other way.
    """
    triggers = sorted((e["timestamp"], e["targetID"]) for e in events
                      if e.get("abilityGameID") in trigger_ids and e.get("type") == "applydebuff")
    groups: list[tuple[int, set[int]]] = []
    for t, tid in triggers:
        if groups and t - groups[-1][0] <= COLLISION_WINDOW_MS:
            groups[-1][1].add(tid)
        else:
            groups.append((t, {tid}))
    return [(t, involved) for t, involved in groups if len(involved) >= 2]

# Every hit counts, the ticks of a ground effect included: someone standing in one on purpose is hit at
# every tick, 10 a second if that is how often it hits. Only records of the same instant (the same
# millisecond: a tick's damage together with its debuff refresh) are one hit, one hit written down twice.
# (Until 2026-12-20 events under 3 s apart counted once; the owner had that removed.)
SAME_INSTANT_MS = 0
# The window of a mechanic's own rules: `same_as`, `first_players` and `soak` (pull_rules_filter).
RULE_WINDOW_MS = 3_000


def tracked_on(definition, difficulty) -> bool:
    """Does a mechanic's or a wipe trigger's definition count on this difficulty of pull? Unless it names
    difficulties (`difficulties`), it counts on every tracked one (app/difficulty.py)."""
    return not definition.difficulties or difficulty in definition.difficulties


def mechanic_for(boss_name: str, kind: str, ability_id: int, difficulty=None):
    """The boss's mechanic fed by this kind of event for this ability — on pulls of `difficulty`, when given."""
    for m in BOSS_MECHANICS.get(boss_name, []):
        if (kind, ability_id) in m.sources and (difficulty is None or tracked_on(m, difficulty)):
            return m
    return None


def hit_clusters(events: list[tuple], gap_ms: int = SAME_INSTANT_MS) -> list[list[tuple]]:
    """Group (time_ms, ...) events into hits: events less than `gap_ms` after the previous one belong to the
    same hit. By default (SAME_INSTANT_MS) that is events of the same instant only, and ticks count one each,
    however close together; a mechanic with `application_gap_ms` counts one hit per application instead."""
    clusters: list[list[tuple]] = []
    last = None
    for ev in sorted(events, key=lambda e: e[0]):
        if last is None or ev[0] - last > gap_ms:
            clusters.append([])
        clusters[-1].append(ev)
        last = ev[0]
    return clusters


def same_mistake(hit_times, other_times) -> bool:
    """`same_as`: a hit (its event times) with an event from one of the player's counted events of the
    other mechanic (other_times, same pull) to RULE_WINDOW_MS after — already in that column's count."""
    return any(s <= t <= s + RULE_WINDOW_MS for s in other_times for t in hit_times)


def count_hits(times_ms: list[int], gap_ms: int = SAME_INSTANT_MS) -> int:
    """Number of hits in a list of event times: one per instant (hit_clusters), or one per application
    with a mechanic's `application_gap_ms`."""
    return len(hit_clusters([(t,) for t in times_ms], gap_ms))


SOAK_BEFORE_MS = 2_500
SOAK_AFTER_MS = 500


def pull_rules(db, fight_ids, counts):
    """keep(fight_id, mechanic, ability_id, raider_id, time_ms) -> bool, for the per-pull rules:
    `soak` events (around the boss's soak cast) don't count unless they're a collision; for `first_players` only the first
    n players per pull hit by that ability count (anyone's events before the 2nd death, soaks
    left out, decide who was first), each for their first hit alone.
    `counts` is mechanic_cutoff's (fight_id, raider_id, time_ms) -> bool.
    Also answers why(same arguments) -> None | "soak" | "first" | "marked" | "unmarked" | "beside" | "nowave"
    (the most telling reason first: the rule tester says it, app/services/rule_tester.py)."""
    import json
    from app.models import Fight, MechanicEvent
    soak_ids = {(m.key, aid) for ms in BOSS_MECHANICS.values() for m in ms if m.soak for aid in m.soak[1]}
    soaks: dict[int, list[int]] = {}
    if soak_ids and fight_ids:
        soaks = {fid: json.loads(times) for fid, times in db.query(Fight.id, Fight.soak_times)
                 .filter(Fight.id.in_(fight_ids), Fight.soak_times.isnot(None))}

    collided: dict[tuple, list[int]] = {}   # (fight, mechanic, ability, raider) -> collision times
    if soaks:
        for fight_id, key, aid, raider_id, t in (
            db.query(MechanicEvent.fight_id, MechanicEvent.mechanic, MechanicEvent.ability_id,
                     MechanicEvent.raider_id, MechanicEvent.time_ms)
            .filter(MechanicEvent.fight_id.in_(soaks), MechanicEvent.detail.like("collided%"))
        ):
            collided.setdefault((fight_id, key, aid, raider_id), []).append(t)

    def in_soak(fight_id, key, aid, t, raider_id=None) -> bool:
        if (key, aid) not in soak_ids or not any(s - SOAK_BEFORE_MS <= t <= s + SOAK_AFTER_MS
                                                 for s in soaks.get(fight_id, ())):
            return False
        return not any(c <= t <= c + RULE_WINDOW_MS for c in collided.get((fight_id, key, aid, raider_id), ()))

    limits = {(m.key, aid): n for ms in BOSS_MECHANICS.values() for m in ms for aid, n in m.first_players}
    allowed: dict[tuple, int] = {}   # (fight, mechanic, ability, raider) -> events before this time count
    if limits and fight_ids:
        firsts: dict[tuple, dict[int, int]] = {}   # (fight, mechanic, ability) -> {raider: first time}
        for fight_id, key, aid, raider_id, t in (
            db.query(MechanicEvent.fight_id, MechanicEvent.mechanic, MechanicEvent.ability_id,
                     MechanicEvent.raider_id, MechanicEvent.time_ms)
            .filter(MechanicEvent.fight_id.in_(fight_ids), MechanicEvent.mechanic.in_({k for k, _ in limits}))
            .order_by(MechanicEvent.time_ms, MechanicEvent.id)
        ):
            if (key, aid) in limits and counts(fight_id, raider_id, t) and not in_soak(fight_id, key, aid, t, raider_id):
                firsts.setdefault((fight_id, key, aid), {}).setdefault(raider_id, t)
        for (fight_id, key, aid), by_raider in firsts.items():
            for raider_id, t in list(by_raider.items())[:limits[(key, aid)]]:
                allowed[(fight_id, key, aid, raider_id)] = t + SAME_INSTANT_MS

    # The rules that look at the pull's other records: marks on the player (`unless_marked`, `after_marked`), a
    # debuff on anyone (`wave`) and the player's own hits (`not_with`).
    marked_rules = {m.key: m for ms in BOSS_MECHANICS.values() for m in ms
                    if m.unless_marked or m.after_marked or m.wave or m.not_with}
    marks: dict[tuple, list[int]] = {}   # (fight, raider, ability) -> when the player got or was hit by it
    anyones: dict[int, list[int]] = {}   # fight -> when anyone got a `wave` debuff
    if marked_rules and fight_ids:
        wave_ids = {m.wave[0] for m in marked_rules.values() if m.wave}
        look_ids = {mk[0] for m in marked_rules.values() for mk in (m.unless_marked, m.after_marked) if mk} | wave_ids
        look_ids |= {hit[0] for m in marked_rules.values() for hit in m.not_with}
        for fight_id, raider_id, aid, t in (
                db.query(MechanicEvent.fight_id, MechanicEvent.raider_id, MechanicEvent.ability_id, MechanicEvent.time_ms)
                .filter(MechanicEvent.fight_id.in_(fight_ids), MechanicEvent.ability_id.in_(look_ids))):
            marks.setdefault((fight_id, raider_id, aid), []).append(t)
            if aid in wave_ids:
                anyones.setdefault(fight_id, []).append(t)

    def was_marked(fight_id, raider_id, t, mark) -> bool:
        return any(t - mark[1] <= at <= t for at in marks.get((fight_id, raider_id, mark[0]), ()))

    def in_wave(fight_id, t, wave) -> bool:
        """One of that debuff landed on anyone in the pull from that long to that long before (`wave`)."""
        return any(wave[1] <= t - at <= wave[2] for at in anyones.get(fight_id, ()))

    def came_with(fight_id, raider_id, t, hit) -> bool:
        """The player has a record of that ability from that long before to that long after (`not_with`)."""
        return any(t - hit[1] <= at <= t + hit[2] for at in marks.get((fight_id, raider_id, hit[0]), ()))

    def keep(fight_id, key, aid, raider_id, t) -> bool:
        if in_soak(fight_id, key, aid, t, raider_id):
            return False
        m = marked_rules.get(key)
        if m and ((m.unless_marked and was_marked(fight_id, raider_id, t, m.unless_marked))
                  or (m.after_marked and not was_marked(fight_id, raider_id, t, m.after_marked))
                  or (m.wave and not in_wave(fight_id, t, m.wave))
                  or any(came_with(fight_id, raider_id, t, hit) for hit in m.not_with)):
            return False
        if (key, aid) not in limits:
            return True
        return t <= allowed.get((fight_id, key, aid, raider_id), float("-inf"))

    def why(fight_id, key, aid, raider_id, t):
        """Why keep() leaves the event out, when it does."""
        if in_soak(fight_id, key, aid, t, raider_id):
            return "soak"
        m = marked_rules.get(key)
        if m and m.unless_marked and was_marked(fight_id, raider_id, t, m.unless_marked):
            return "marked"
        if m and m.after_marked and not was_marked(fight_id, raider_id, t, m.after_marked):
            return "unmarked"
        if m and any(came_with(fight_id, raider_id, t, hit) for hit in m.not_with):
            return "beside"
        if m and m.wave and not in_wave(fight_id, t, m.wave):
            return "nowave"
        if (key, aid) in limits and not keep(fight_id, key, aid, raider_id, t):
            return "first"
        return None
    return keep, why


def pull_rules_filter(db, fight_ids, counts):
    """`keep` alone, as counted_events uses it (see pull_rules)."""
    return pull_rules(db, fight_ids, counts)[0]


def marked_deaths(db, rows) -> list[bool]:
    """For `rows` ((fight_id, raider_id, time_ms, mechanic), ...), whether each death counts for its
    mechanic's `after_marked`: the player got that debuff at most that long before it (a death from the bomb
    they were marked for). A mechanic without one counts all of its rows."""
    from app.models import MechanicEvent
    marked = [r for r in rows if r[3].after_marked]
    marks: dict[tuple, list[int]] = {}   # (fight, raider, mark ability) -> when the player got it
    if marked:
        for fight_id, raider_id, aid, t in (
                db.query(MechanicEvent.fight_id, MechanicEvent.raider_id, MechanicEvent.ability_id, MechanicEvent.time_ms)
                .filter(MechanicEvent.fight_id.in_({r[0] for r in marked}),
                        MechanicEvent.ability_id.in_({r[3].after_marked[0] for r in marked}))):
            marks.setdefault((fight_id, raider_id, aid), []).append(t)
    out = []
    for fight_id, raider_id, t, m in rows:
        mark = m.after_marked
        out.append(not mark or any(t - mark[1] <= at <= t for at in marks.get((fight_id, raider_id, mark[0]), ())))
    return out


@dataclass(frozen=True)
class WipeTrigger:
    """Something other than deaths that loses a pull: an enemy NPC appearing in given phases — or, with
    `cast_id`, that NPC finishing its `nth_cast`-th cast of an ability (each NPC of the kind counted on
    its own; see cast_trigger_at). The pull counts as lost from that moment (or its 2nd death, if
    earlier) — see pull_lost."""
    key: str                  # stored on Fight.lost_to
    label: str                # e.g. "Viper spawned"
    npc_game_id: int          # the NPC (by game ID, so non-English logs match too)
    phases: tuple             # WCL phase ids in which it loses the pull
    # What made it (optional): the debuff players carry until it ends (an egg), the ability that breaks
    # it if it hits them, the carrier's periodic damage (gives their position), the boss cast that ends
    # the debuffs on purpose (the soak), and enemy casts that turn adds still alive into the NPC.
    carrier_debuff: int = 0
    blame_ability: int = 0
    position_ability: int = 0
    soak_cast: int = 0
    add_cast_ids: tuple = ()
    spawn_spots: tuple = ()  # (x, y) yd where an add that becomes the NPC spawns (it hatches right there)
    break_debuff: int = 0    # a debuff that breaks the carrier's debuff when it lands on them (standing in something)
    add_npc_ids: tuple = ()  # adds (game ids) the NPC hatches from where they stand (positions fetched when needed)
    causes: dict = field(default_factory=dict)   # cause key -> text shown on the pull
    # The Mechanics column for this mistake: on a pull it lost, the column counts exactly the players
    # blamed for it (wipe_blames, by hand too) — see counted_events.
    mechanic: str = ""
    cast_id: int = 0
    nth_cast: int = 0
    # A burst trigger (orb_bursts / orb_pull_lost) instead of an NPC: a raid-wide wave of `burst_debuff`
    # that no `skip_casts` cast and no phase change explains. `swap` = (debuff A, debuff B): a player whose
    # A ends as B starts walked into an orb of the other kind; `pop_debuff`: carriers of it whose carry
    # ended at the skip cast that came `pop_after_ms` (min, max) before the burst.
    burst_debuff: int = 0
    skip_casts: tuple = ()
    swap: tuple = ()
    pop_debuff: int = 0
    pop_after_ms: tuple = ()
    # Orbs on the ground (orb_ground): ((orb cast id, carry debuff id), ...) — every orb, spawned or dropped,
    # is a cast with its position; picking it up is the carry debuff. `deluge_cast`: a cast that blows up the
    # pop_debuff orbs still on the ground. `position_abilities`: players' damage taken that carries positions.
    orb_spawns: tuple = ()
    deluge_cast: int = 0
    position_abilities: tuple = ()
    # `tick_ability`: the raid-wide pulse every orb on the ground deals (one per orb, every orb_spawns period
    # from its landing): proves which orbs are still there (orb_tick_orbs).
    tick_ability: int = 0
    # As with Mechanic.difficulties: the pull-loss rules count on every tracked difficulty unless this
    # says otherwise.
    difficulties: tuple = ()


# Owner's rules (2026-10-24), checked on 20 top-guild kills: none had 2+ vipers, 13 had none, 5 of the
# 7 single vipers came in Stage Three. A viper in Stage One/Two loses the pull; in the intermission
# and Stage Three it doesn't. (Top kills end 15-19 eggs per stage — every egg end gets Rancid Yolk
# 1312150, broken or not — and get no viper from them: they end all 8 together at the slam.)
# Spawn = the viper's first hit, 0.2-1.7 s after its egg broke (players' AoE lands at once; its own first
# attack 3.5-6.6 s after). A viper appears where its egg ended: 0-4 yd from the carrier's last egg tick
# (Noxious Shell 1307617 damage, includeResources). Causes of the pull-ending viper (see pull_lost):
#  - Caustic Waves 1292403 hit the carrier as their egg ended -> the carrier (every such hit hatched the egg)
#  - two eggs ended together where it appeared -> both carriers (their eggs collided; at the slam too,
#    owner 2026-10-26, unless more eggs ended with them)
#  - one egg ended alone where it appeared, no slam -> cause unknown (owner, 2026-10-27: eggs last up to 43 s, so it
#    broke for a reason the log doesn't show, e.g. a wave WCL didn't log, 10-26 #9) — the owner checks the VOD
#  - right after Toxic Incubation with no egg near -> a Blightscale Spawn still alive became it (it
#    appears exactly where a Spawn stood; the raid's add kill, nobody blamed)
#  - Deadly Venom 1297338 (the venom pool around the platform) landed on the carrier as their egg ended
#    -> the carrier (10-18 #36: 49 ms apart; owner saw it on the VOD)
#  - no egg near, where a Blightscale Spawn stood -> its egg was left on the ground (Spawns drop to 1 HP as
#    eggs; 10-22 #7, #13, #18: 0.0 yd; owner saw nobody pick it up on the VOD). Nobody blamed.
#  - Stage Two, no egg near, on a Blightscale Clutch's spawn spot -> that Clutch wasn't killed and
#    hatched (2026-10-27: 10-22 #3 and 10-26 #18 appeared on the same spot to 0.01 yd, its Clutch left
#    at 111k HP; the 5 spots are fixed). The raid's add kill, nobody blamed.
# Eggs ended at a slam (Spectral Coils 1299010, the soak) and anything else: cause unknown. The slam
# ends eggs within 50 ms of its cast (2,006 ends in our logs); eggs ending further from it aren't the slam's.
# In our 2026-10 logs: 51 pulls lost to a viper — Caustic Waves 13, collisions 12, Spawn 6.
WIPE_TRIGGERS: dict[str, list[WipeTrigger]] = {
    "Ula'tek": [
        WipeTrigger("viper", "Viper spawned", npc_game_id=261915, phases=(1, 2),
                    carrier_debuff=1307612, blame_ability=1292403, position_ability=1307617,
                    soak_cast=1299010, add_cast_ids=(1299759, 1299919),
                    spawn_spots=((-80.41, 1612.52), (-81.89, 1608.86), (-76.17, 1612.74), (93.77, 1607.67), (90.31, 1615.62)),
                    causes={"caustic": "Caustic Waves hatched their egg",
                            "collision": "their eggs collided",
                            "add": "a Blightscale Spawn was still alive at Toxic Incubation",
                            "clutch": "a Blightscale Clutch hatched before it died",
                            "venom": "they stepped into the venom",
                            "spawn-egg": "a Blightscale Spawn's egg wasn't picked up",
                            # Set by hand from the VOD only (manual_causes): 10-25 #27, nobody's fault.
                            "carrier-died": "a carrier died with their egg"},
                    break_debuff=1297338, add_npc_ids=(265644, 268121), mechanic="egg-hatched"),
        # Owner's rule (2026-10-25): a Doomscale Warden finishing a 2nd Writhing Gestation 1302950 loses the
        # pull. Its 1st, ~3 s into Stage Two, comes on every kill (12 top-guild kills: both Wardens cast it at
        # 179-187 s and die at 214-224 s, before the 2nd would start at ~226 s). Nobody blamed (DPS check).
        WipeTrigger("warden", "Warden's 2nd Writhing Gestation", npc_game_id=264045, phases=(2,),
                    cast_id=1302950, nth_cast=2,
                    causes={"cast": "a Doomscale Warden lived to cast it again"}),
    ],
    # Owner's rules (2026-12-12). Carried orbs: Volatile Venom 1282419 (green, drops a Coalesced Venom
    # Stalker) and Mutagenic Venom 1310498 (purple, drops a Virulent Mutation, NPC 271982), 5 s each. Every
    # orb that blows up gives the whole raid a Venom Rupture 1299838 stack: a Sever 1299684 / Blighted Sever
    # 1307292 blows up the orbs it hits (fine), the end of Stage One blows up the rest (fine). Any other
    # raid-wide Venom Rupture wave loses the pull (59 in our logs, every one followed by the wipe):
    #  - 9.8-10.5 s after a Sever: a purple the Sever missed popped (owner, VOD 11-19 #3: Halvorn, late, was hit
    #    by the Sever carrying a purple, it dropped and popped 10.06 s after the cast; 5 pulls at 9.97-10.27 s,
    #    all after the 77 s Sever) -> the purple carrier whose carry ended at that Sever (proven), else nobody.
    #    Never the tank (owner).
    #  - a green carrier walked onto a purple: their green ends and a purple starts in the same moment (VOD
    #    11-19 #1: Alderan, 22.09 / 22.10 s, then the wave at 22.24 s; 7 pulls) -> that player.
    #  - a Toxic Deluge 1299960 cast with the wave (≤ 0.3 s): the purples still on the ground blow up (wiki,
    #    Method; 3 pulls, 0-20 ms after the cast) -> nobody (owner, 2026-12-12).
    #  - a carrier within a purple's blast range of another orb: a purple (carried or on the ground) blows up
    #    every orb within 8 yd, 6 yd from the 2026-10-13 hotfix (wiki, Method; owner 2026-12-12). Carriers at the
    #    wave stand 5-8 yd (4.8-5.8 after the hotfix) from the orb: the moment they step into range; players
    #    otherwise stay at 9-10 yd. Orbs on the ground: orb_ground -> every carrier in range.
    #  - anything else: cause unknown, check VOD.
    "The Coiled Altar": [
        WipeTrigger("orb", "Orbs blew up", npc_game_id=271982, phases=(1, 2, 3, 4, 5),
                    burst_debuff=1299838, skip_casts=(1299684, 1307292), swap=(1282419, 1310498),
                    pop_debuff=1310498, pop_after_ms=(9_800, 10_500), carrier_debuff=1310498, mechanic="orb-wipe",
                    orb_spawns=((1282403, 1282419), (1309742, 1310498)), deluge_cast=1299960,
                    position_abilities=(1282288, 1310691, 1299838), tick_ability=1282408,
                    causes={"missed-sever": "a purple orb the Sever missed blew up",
                            "touch": "they walked into a purple orb carrying a green one",
                            "near": "they carried an orb within a purple's blast range of another orb",
                            "deluge": "purple orbs were still on the ground at Toxic Deluge"}),
        # Owner (2026-12-31): Malacrass (NPC 259854) finishing Eternal Nightfall loses the pull: the Veil of
        # Twilight must be broken and the cast kicked. When it finished (26 Nov #47 and #50) the deaths are
        # credited to it. Nobody is blamed by the log: the shield and the kick are the raid's job.
        WipeTrigger("nightfall", "Eternal Nightfall went off", npc_game_id=259854, phases=(1, 2, 3, 4, 5),
                    cast_id=1286918, nth_cast=1,
                    causes={"cast": "its shield wasn't broken in time and the cast finished"}),
    ],
}

# A burst: Venom Rupture applications on at least BURST_PLAYERS players, each within BURST_GAP_MS of the
# previous one. A skip cast up to BURST_AFTER_CAST_MS before it (or BURST_BEFORE_CAST_MS after: log order),
# or a phase start within BURST_PHASE_MS, explains it. The Sever's wave comes 0-1.3 s after its cast.
BURST_PLAYERS, BURST_GAP_MS = 8, 400
BURST_AFTER_CAST_MS, BURST_BEFORE_CAST_MS, BURST_PHASE_MS = 1_500, 300, 1_500
# Stage One's time limit (172.1 s into the pull) blows up every orb at once: 60-99 stacks in our logs, against
# 1-13 for a missed Sever or a touch. A wave this big is that, not anyone's orb.
TIME_LIMIT_STACKS = 30
SWAP_MS = 100              # one debuff ends and the other starts this close together = a swap
SWAP_BEFORE_MS = 2_000     # ... this long before the burst (Alderan: 0.14 s)
POP_CARRY_MS = 150         # a pop_debuff carry ending this close to the skip cast was hit by it


def orb_bursts(trigger: WipeTrigger, debuff_events: list[dict], casts: list[dict], phase_starts: list) -> list[int]:
    """Start times of the burst_debuff waves in one pull that no skip cast or phase change explains."""
    events = sorted((e for e in debuff_events if e.get("abilityGameID") == trigger.burst_debuff
                     and e.get("type") in ("applydebuff", "applydebuffstack", "removedebuff")), key=lambda e: e["timestamp"])
    stacks: dict = {}
    waves, cur = [], None     # [start, last, {player: stacks gained}]
    for e in events:
        who, t = e.get("targetID"), e["timestamp"]
        if e["type"] == "removedebuff":
            stacks[who] = 0
            continue
        gain = e.get("stack", 1) - stacks.get(who, 0)
        stacks[who] = e.get("stack", 1)
        if cur and t - cur[1] <= BURST_GAP_MS:
            cur[1] = t
        else:
            cur = [t, t, {}]; waves.append(cur)
        cur[2][who] = cur[2].get(who, 0) + gain
    cast_times = [e["timestamp"] for e in casts if e.get("abilityGameID") in trigger.skip_casts and e.get("type", "cast") == "cast"]
    out = []
    for t0, _, gained in waves:
        if len(gained) < BURST_PLAYERS:
            continue
        if sorted(gained.values())[len(gained) // 2] >= TIME_LIMIT_STACKS:
            continue   # Stage One ran out of time: every orb blows up at once (a DPS check, nobody's orb)
        if any(-BURST_BEFORE_CAST_MS <= t0 - c <= BURST_AFTER_CAST_MS for c in cast_times):
            continue
        if any(abs(t0 - start) <= BURST_PHASE_MS for _, start in phase_starts):
            continue
        out.append(t0)
    return out


DELUGE_MS = 300           # a burst this close to a deluge_cast is that cast's
BLAST_YD, BLAST_YD_FROM_HOTFIX, BLAST_HOTFIX = 8, 6, "2026-10-13"   # a purple's blast range (hotfix 2026-10-13)
PICK_YD, PICK_POS_MS = 4, 1_200   # a pickup takes the nearest orb of its colour this close (position ≤ this old)
AT_BURST_POS_MS = 120     # a carrier's position at the burst: a sample this close (Venom Rupture's own hit)
SEVER_CONE_DEG = 45       # a Sever hits the ground orbs within this of its facing (half-angle)
ENTER_MS = (700, 1_500)   # a carrier's earlier positions (this long before the burst) must be out of range
                          # (carriers come into range 0.06-0.55 s before the wave: 2026-12-12, 24 pulls)
# Orb pulses (tick_ability): one per orb on the ground, green every 2 s and purple every 1 s from its landing.
# One pulse reaches the raid over a few ms (TICK_SAME_MS); an orb's pulse is the one within TICK_TOL_MS of its
# due time; it's gone after TICK_MISSES missed pulses, and counts TICK_GRACE periods past its last pulse (a
# pulse can be late or lost, and the wave kills the raid before the next one).
TICK_PERIOD_MS = {1282403: 2_000, 1309742: 1_000}
TICK_SAME_MS, TICK_TOL_MS, TICK_MISSES, TICK_GRACE = 15, 30, 2, 3
ORB_POSITIONS_BEFORE_MS = 6_000   # every player's position fetched from this long before a burst (a carry is 5 s)
STALE_AFTER_SEVER_MS = 10_500   # a purple older than a Sever this long ago is gone (hit, or it would have popped)


def blast_yd(report_date) -> int:
    """A purple's blast range on a log's date (str or datetime)."""
    return BLAST_YD if str(report_date)[:10] < BLAST_HOTFIX else BLAST_YD_FROM_HOTFIX


def _position_at(samples: list, t: int, max_ms: int):
    """(x, y) yd of the sample [(ms, x, y), ...] closest to t, or None if none is within max_ms."""
    best = min(samples, key=lambda s: abs(s[0] - t), default=None)
    return best[1:] if best and abs(best[0] - t) <= max_ms else None


def orb_tick_orbs(trigger: WipeTrigger, casts: list[dict], ticks: list[int]) -> list[dict]:
    """Every orb that landed (orb_spawns cast with a position) with its last pulse: [{"c", "x", "y", "t", "per",
    "last": ms or None}]. ticks: the tick_ability's timestamps on the players (any number of players)."""
    moments = []
    for t in sorted(ticks):
        if not moments or t - moments[-1] > TICK_SAME_MS:
            moments.append(t)
    end = moments[-1] if moments else 0
    colour = dict(trigger.orb_spawns)
    out = []
    for e in sorted((e for e in casts if e.get("abilityGameID") in colour and "x" in e), key=lambda e: e["timestamp"]):
        per = TICK_PERIOD_MS.get(e["abilityGameID"], 1_000)
        t0, k, miss, last = e["timestamp"], 1, 0, None
        while t0 + per * k <= end + per:   # each orb on its own: a pulse can be two orbs' (same phase)
            due = t0 + per * k
            i = bisect.bisect_left(moments, due - TICK_TOL_MS)
            if i < len(moments) and moments[i] <= due + TICK_TOL_MS:
                last, miss = due, 0
            else:
                miss += 1
                if miss >= TICK_MISSES:
                    break
            k += 1
        out.append({"c": colour[e["abilityGameID"]], "x": e["x"] / 100, "y": e["y"] / 100, "t": t0, "per": per, "last": last})
    return out


def _ticking(trigger: WipeTrigger, until: int, debuff_events: list[dict], positions: dict, phase_starts: list,
             orbs: list[dict]) -> list[dict]:
    """The orbs (orb_tick_orbs) still pulsing just before `until`: landed before it, pulsed within TICK_GRACE
    periods (or landed that recently), no phase start since; a pickup after an orb's last pulse takes the nearest
    such orb of its colour within PICK_YD."""
    alive = {i: q for i, q in enumerate(orbs)
             if q["t"] < until - 30 and (q["last"] or q["t"]) + TICK_GRACE * q["per"] + TICK_TOL_MS >= until
             and not any(q["t"] < start <= until for _, start in phase_starts)}
    colours = set(dict(trigger.orb_spawns).values())
    for e in sorted((e for e in debuff_events if e.get("abilityGameID") in colours and e.get("type") == "applydebuff"
                     and e["timestamp"] < until - 30), key=lambda e: e["timestamp"]):
        me = _position_at(positions.get(e.get("targetID"), []), e["timestamp"], PICK_POS_MS)
        near = [(math.dist(me, (q["x"], q["y"])), i) for i, q in alive.items() if me and q["c"] == e["abilityGameID"]
                and q["t"] < e["timestamp"] and (q["last"] is None or q["last"] <= e["timestamp"] + 50)]
        near = [n for n in near if n[0] <= PICK_YD]
        if near:
            del alive[min(near)[1]]
    return [{"c": q["c"], "x": q["x"], "y": q["y"], "t": q["t"]} for q in alive.values()]


def orb_ground(trigger: WipeTrigger, until: int, debuff_events: list[dict], casts: list[dict],
               positions: dict, phase_starts: list, ticks: list = None) -> list[dict]:
    """The orbs on the ground just before `until`: [{"c": carry debuff id, "x", "y" (yd), "t": landed}].
    Every orb that lands (spawned or dropped) is an orb_spawns cast with its position; a pickup (the carry
    debuff starting) takes the nearest orb of its colour within PICK_YD; a Sever takes the orbs in its cone; a
    phase start clears them all; a purple (pop_debuff) older than a Sever STALE_AFTER_SEVER_MS ago is gone.
    With `ticks` (the tick_ability's timestamps), every orb still pulsing is on the ground too (_ticking): the
    model above loses orbs (WCL reuses orb NPC instances; the Sever cone has no range), their pulses don't.
    positions: {actor id: [(ms, x yd, y yd), ...]}."""
    colour = dict(trigger.orb_spawns)
    ev = [(e["timestamp"], 0, e) for e in casts if e.get("abilityGameID") in colour and "x" in e]
    ev += [(e["timestamp"], 1, e) for e in debuff_events if e.get("abilityGameID") in colour.values() and e.get("type") == "applydebuff"]
    ev += [(e["timestamp"], 2, e) for e in casts if e.get("abilityGameID") in trigger.skip_casts and "x" in e]
    ev += [(start, 3, None) for _, start in phase_starts]
    ground: dict = {}
    for t, kind, e in sorted((x for x in ev if x[0] < until - 30), key=lambda x: (x[0], x[1])):
        if kind == 0:
            ground[(e.get("sourceID"), e.get("sourceInstance"))] = {   # one orb NPC: its new cast replaces its old spot
                "c": colour[e["abilityGameID"]], "x": e["x"] / 100, "y": e["y"] / 100, "t": t}
        elif kind == 1:
            me = _position_at(positions.get(e.get("targetID"), []), t, PICK_POS_MS)
            near = sorted((math.dist(me, (o["x"], o["y"])), k) for k, o in ground.items()
                          if o["c"] == e["abilityGameID"]) if me else []
            if near and near[0][0] <= PICK_YD:
                del ground[near[0][1]]
        elif kind == 2:
            bx, by, facing = e["x"] / 100, e["y"] / 100, math.degrees(e.get("facing", 0) / 100) + 180
            for k in [k for k, o in ground.items()
                      if abs((math.degrees(math.atan2(o["y"] - by, o["x"] - bx)) - facing + 180) % 360 - 180) <= SEVER_CONE_DEG]:
                del ground[k]
        else:
            ground.clear()
    severs = [e["timestamp"] for e in casts if e.get("abilityGameID") in trigger.skip_casts]
    stale = max((s for s in severs if s < until - STALE_AFTER_SEVER_MS), default=None)
    out = [o for o in ground.values() if not (o["c"] == trigger.pop_debuff and stale is not None and o["t"] < stale)]
    if ticks:
        for o in _ticking(trigger, until, debuff_events, positions, phase_starts, orb_tick_orbs(trigger, casts, ticks)):
            if not any(g["c"] == o["c"] and abs(g["x"] - o["x"]) < 0.5 and abs(g["y"] - o["y"]) < 0.5 for g in out):
                out.append(o)
    return out


def orb_near(trigger: WipeTrigger, burst: int, debuff_events: list[dict], casts: list[dict], positions: dict,
             phase_starts: list, blast: int, ticks: list = None) -> tuple:
    """Carriers at the burst within `blast` yd of an orb on the ground, a purple (pop_debuff) on one side
    or the other (their own drop aside), closest first."""
    colours = set(dict(trigger.orb_spawns).values())
    ground = orb_ground(trigger, burst, debuff_events, casts, positions, phase_starts, ticks)
    open_, carries = {}, []
    for e in sorted(debuff_events, key=lambda e: e["timestamp"]):
        k = (e.get("abilityGameID"), e.get("targetID"))
        if k[0] not in colours:
            continue
        if e.get("type") == "applydebuff":
            open_[k] = e["timestamp"]
        elif e.get("type") == "removedebuff" and k in open_:
            carries.append((k[0], k[1], open_.pop(k), e["timestamp"]))
    carries += [(c, who, t0, burst) for (c, who), t0 in open_.items()]
    found = {}
    for c, who, t0, t1 in carries:
        if not t0 <= burst <= t1 + 60:
            continue
        samples = positions.get(who, [])
        me = _position_at(samples, burst, AT_BURST_POS_MS)
        picked_at = _position_at(samples, t0, PICK_POS_MS)
        # where they stood a moment before (ENTER_MS back, since they picked it up): in range there too
        # means the orb wasn't really there (it would have blown up then), so it isn't theirs
        before = [s for s in samples if max(t0, burst - ENTER_MS[1]) <= s[0] <= burst - ENTER_MS[0]]
        for o in ground if me else ():
            if abs(o["t"] - t1) <= 50 or trigger.pop_debuff not in (c, o["c"]):
                continue
            d = math.dist(me, (o["x"], o["y"]))
            # their own colour where they picked theirs up: the orb (or pile) they took it from
            if o["c"] == c and o["t"] < t0 and math.dist(picked_at or me, (o["x"], o["y"])) <= PICK_YD:
                continue
            if any(s[0] > o["t"] and math.dist(s[1:], (o["x"], o["y"])) <= blast for s in before):
                continue
            if d <= blast and d < found.get(who, 99):
                found[who] = d
    return tuple(sorted(found, key=found.get))


def orb_pull_lost(trigger: WipeTrigger, burst: int, debuff_events: list[dict], casts: list[dict],
                  positions: dict = None, phase_starts: list = (), blast: int = BLAST_YD, ticks: list = None) -> "PullLoss":
    """Why a burst (orb_bursts) lost the pull: see the Coiled Altar rules above WIPE_TRIGGERS.
    positions ({actor id: [(ms, x, y), ...]}) and the casts' positions are needed for "near" only."""
    cast_times = sorted(e["timestamp"] for e in casts if e.get("abilityGameID") in trigger.skip_casts and e.get("type", "cast") == "cast")
    last = max((c for c in cast_times if c < burst), default=None)
    lo, hi = trigger.pop_after_ms
    if last is not None and lo <= burst - last <= hi:
        hit = tuple(dict.fromkeys(e["targetID"] for e in debuff_events
                                  if e.get("abilityGameID") == trigger.pop_debuff and e.get("type") == "removedebuff"
                                  and abs(e["timestamp"] - last) <= POP_CARRY_MS))
        return PullLoss(burst, "missed-sever", hit)
    if trigger.deluge_cast and any(e.get("abilityGameID") == trigger.deluge_cast and abs(burst - e["timestamp"]) <= DELUGE_MS
                                   for e in casts):
        return PullLoss(burst, "deluge")
    a, b = trigger.swap
    ends = [e for e in debuff_events if e.get("abilityGameID") == a and e.get("type") == "removedebuff"
            and 0 <= burst - e["timestamp"] <= SWAP_BEFORE_MS]
    starts = [e for e in debuff_events if e.get("abilityGameID") == b and e.get("type") == "applydebuff"]
    swapped = tuple(dict.fromkeys(e["targetID"] for e in ends
                                  if any(s.get("targetID") == e["targetID"] and 0 <= s["timestamp"] - e["timestamp"] <= SWAP_MS for s in starts)))
    if swapped:
        return PullLoss(burst, "touch", swapped)
    near = orb_near(trigger, burst, debuff_events, casts, positions, phase_starts, blast, ticks) if positions else ()
    if near:
        return PullLoss(burst, "near", near)
    return PullLoss(burst)

# A viper is first hit from 0.5 s before (log order) to 2.5 s after its egg's end is logged
# (3 s for the position rules, which don't rely on the exact moment). Sometimes nobody hits it for longer
# (10-22 #30: 5.2 s after Caustic Waves hatched the egg): up to LATE_HIT_MS when no other egg ended.
BLAME_BEFORE_MS, BLAME_AFTER_MS, NEAR_AFTER_MS, LATE_HIT_MS = 500, 2_500, 3_000, 6_000
BLAME_HIT_MS = 600          # the blame ability lands within this of the carrier debuff ending
NEAR_YD = 8                 # the NPC appears this close to where the debuff ended
TOGETHER_MS = 1_000         # two debuffs ending this close together = one collision
SAME_MOMENT_MS = 200        # more eggs ending this close to a pair's = the slam ending them all
SOAK_BEFORE_SLAM_MS, SOAK_AFTER_SLAM_MS = 100, 100   # an end in this window around a soak cast is the soak
ADD_CAST_WINDOW_MS = 6_000  # the NPC appears within this after an add cast
SPAWN_SPOT_YD = 3           # the NPC appears this close to a spawn_spot = that add hatched
ADD_SPOT_YD = 1             # ... or this close to an add's last position (0.0 yd in all 4 seen; an egg 1.4 yd
                            # off was still being hit 0.5 s later, so it hadn't hatched: 10-18 #3)
ADD_POSITIONS_BEFORE_MS = 45_000   # add positions fetched from this long before the NPC's first hit (after Toxic Incubation)


def cast_trigger_at(trigger: WipeTrigger, casts: list[dict], actor_ids) -> "int | None":
    """When the first of the trigger's NPCs finished its nth_cast-th cast of cast_id in one pull, or None.
    NPCs of one kind share an actor id: they're told apart by sourceInstance."""
    count: dict[tuple, int] = {}
    for e in sorted(casts, key=lambda e: e["timestamp"]):
        if e.get("type", "cast") != "cast" or e.get("abilityGameID") != trigger.cast_id or e.get("sourceID") not in actor_ids:
            continue
        who = (e["sourceID"], e.get("sourceInstance"))
        count[who] = count.get(who, 0) + 1
        if count[who] == trigger.nth_cast:
            return e["timestamp"]
    return None


def phase_id_at(phase_starts: list, time_ms: int):
    """WCL phase id active at time_ms, from [[phase_id, start_ms], ...] (1 before the first)."""
    current = 1
    for pid, start in sorted(phase_starts, key=lambda p: p[1]):
        if start <= time_ms:
            current = pid
    return current


@dataclass(frozen=True)
class PullLoss:
    lost_at: int             # ms since report start
    cause: str = None        # a key of WipeTrigger.causes, or None = cause unknown
    blamed: tuple = ()       # actor ids put on the record (only verified causes)


def pull_lost(trigger: WipeTrigger, first_hit, phase_starts: list, carrier_events: list[dict],
              blame_hits: list[dict], positions: list[dict] = (), soak_casts: list[int] = (),
              add_casts: list[int] = (), break_events: list[dict] = (), add_positions: list[dict] = ()):
    """How the trigger lost the pull — or None if it didn't.

    first_hit: (ms, (x, y) yd or None) of the NPC's first hit this pull, or None (never appeared).
    carrier_events: the pull's `carrier_debuff` events; blame_hits: `blame_ability` damage;
    positions: `position_ability` damage on carriers with x/y (WCL hundredths of a yard); soak_casts /
    add_casts: cast times. break_events: `break_debuff` applications on players; add_positions: damage
    on `add_npc_ids` with x/y (pass them only for a pull still without a cause: they're fetched then). lost_at is the first hit, or the cause's debuff end if that was logged earlier
    (so the hit that caused it still counts as a mechanic hit).
    """
    if first_hit is None:
        return None
    t, pos = first_hit
    if phase_id_at(phase_starts, t) not in trigger.phases:
        return None
    ends = [e for e in carrier_events if e.get("type") == "removedebuff" and e.get("abilityGameID") == trigger.carrier_debuff]
    near_in_time = lambda e, events: any(h.get("targetID") == e["targetID"] and abs(h["timestamp"] - e["timestamp"]) <= BLAME_HIT_MS
                                         for h in events)
    broke = lambda e: "caustic" if near_in_time(e, blame_hits) else "venom" if near_in_time(e, break_events) else None
    hit = lambda e: broke(e) is not None
    at_soak = lambda e: any(-SOAK_BEFORE_SLAM_MS <= e["timestamp"] - s <= SOAK_AFTER_SLAM_MS for s in soak_casts)
    # 1. Every egg that ended around the first hit was broken by the blame ability or debuff (timing alone)
    # -> all their carriers (one Caustic Waves hatching two eggs blames both, owner 2026-10-27). If none
    # ended in that window, look further back for broken ones (a viper nobody hit at once).
    # Eggs the slam ended (not hit) don't count: the slam ends them without a viper.
    timed = [e for e in ends if -BLAME_BEFORE_MS <= t - e["timestamp"] <= BLAME_AFTER_MS and (hit(e) or not at_soak(e))]
    if not timed:
        timed = [e for e in ends if -BLAME_BEFORE_MS <= t - e["timestamp"] <= LATE_HIT_MS and (hit(e) or not at_soak(e))]
    if timed and all(hit(e) for e in timed):
        timed.sort(key=lambda e: e["timestamp"])
        return PullLoss(min(t, timed[0]["timestamp"]), broke(timed[0]), tuple(e["targetID"] for e in timed))
    if pos is None:
        return PullLoss(t)
    # 2. Eggs that ended where the NPC appeared (carrier's last position before the end).
    def where(e):
        before = [p for p in positions if p.get("targetID") == e["targetID"] and "x" in p
                  and p["timestamp"] <= e["timestamp"] + 200]
        last = max(before, key=lambda p: p["timestamp"]) if before else None
        return (last["x"] / 100, last["y"] / 100) if last else None
    # (An egg the slam ended after the first hit can't have made the NPC.)
    near = [e for e in ends if -BLAME_BEFORE_MS <= t - e["timestamp"] <= NEAR_AFTER_MS
            and not (e["timestamp"] > t and at_soak(e) and not hit(e)) and (w := where(e)) and ((w[0] - pos[0]) ** 2 + (w[1] - pos[1]) ** 2) ** 0.5 <= NEAR_YD]
    if near and not any(hit(e) for e in near):
        first_end = min(e["timestamp"] for e in near)
        # Two eggs ending together are a collision, even at the slam (owner, 2026-10-26) — unless more
        # eggs ended at that same moment (the slam ending them all; a collision just before it ends first).
        # (Without a slam, other eggs ending then elsewhere don't matter: 10-25 #27.)
        if len(near) == 2 and abs(near[0]["timestamp"] - near[1]["timestamp"]) <= TOGETHER_MS \
                and not (any(at_soak(e) for e in near)
                         and any(e not in near and abs(e["timestamp"] - first_end) <= SAME_MOMENT_MS for e in ends)):
            return PullLoss(min(t, first_end), "collision", tuple(e["targetID"] for e in near))
        if len(near) == 1 and not at_soak(near[0]):   # its egg, cause unknown (cut from its end)
            return PullLoss(min(t, first_end))
    # 3. No egg near, right after an add cast: an add still alive became it.
    if not near and any(0 <= t - c <= ADD_CAST_WINDOW_MS for c in add_casts):
        return PullLoss(t, "add")
    # 4. No egg near, on an add's spawn spot: that add hatched.
    if not near and any(((x - pos[0]) ** 2 + (y - pos[1]) ** 2) ** 0.5 <= SPAWN_SPOT_YD for x, y in trigger.spawn_spots):
        return PullLoss(t, "clutch")
    # 5. No egg near, where an add stood (its last position): it hatched there.
    last: dict = {}
    for e in add_positions:
        if "x" in e and e["timestamp"] <= t + BLAME_HIT_MS:
            k = (e.get("targetID"), e.get("targetInstance"))
            if k not in last or e["timestamp"] >= last[k]["timestamp"]:
                last[k] = e
    if not near and any(((e["x"] / 100 - pos[0]) ** 2 + (e["y"] / 100 - pos[1]) ** 2) ** 0.5 <= ADD_SPOT_YD for e in last.values()):
        return PullLoss(t, "spawn-egg")
    return PullLoss(t)


# Several NPCs first hit within this of the first one appeared together (10-18 #29: 3 vipers in 0.09 s, one
# from Garrowind's egg, one from Perrin and Dellaris colliding 19 yd away). Owner, 2026-10-27: each is
# judged on its own (pull_lost) and every proven cause is blamed (merge_losses).
NPCS_TOGETHER_MS = 1_000


def merge_losses(losses) -> "PullLoss | None":
    """One PullLoss from those of NPCs that appeared together: lost at the earliest, every blamed player,
    causes joined with "," in NPC order ("unknown" for one without a cause, unless none has one: None)."""
    losses = [l for l in losses if l]
    if not losses:
        return None
    causes = list(dict.fromkeys(l.cause or "unknown" for l in losses))
    return PullLoss(min(l.lost_at for l in losses), None if causes == ["unknown"] else ",".join(causes),
                    tuple(dict.fromkeys(a for l in losses for a in l.blamed)))


def cause_keys(cause) -> list:
    """Fight.lost_cause as its cause keys (merge_losses joins several)."""
    return cause.split(",") if cause else []


# What a pull lost to an unknown cause shows (owner, 2026-10-27): those go to the VOD.
UNKNOWN_TEXT = "cause unknown, check VOD"


def cause_text(trigger, cause):
    """What a stored lost_cause says, e.g. "their eggs collided; cause unknown, check VOD"; None = cause unknown."""
    if not cause:
        return None
    causes = trigger.causes if trigger else {}
    return "; ".join(UNKNOWN_TEXT if k == "unknown" else causes.get(k, k) for k in cause_keys(cause))


def trigger_losses(db, fight_ids, limit=DEFAULT_DEATH_LIMIT) -> dict[int, int]:
    """{fight id: Fight.lost_at_ms} for the pulls lost to a wipe trigger at this wipe limit."""
    from app.models import Fight
    if not fight_ids:
        return {}
    return dict(db.query(Fight.id, Fight.lost_at_ms).filter(Fight.id.in_(fight_ids), trigger_counts(limit)))


def pull_cutoffs(db, fight_ids, limit=DEFAULT_DEATH_LIMIT) -> dict[int, int]:
    """{fight id: ms} — when each pull counts as lost: its limit-th death (stored death_order == limit,
    app/death_limit.py) or a wipe trigger that came before it (Fight.lost_at_ms), whichever came first.
    Nothing after it counts. Pulls with neither aren't in the dict."""
    from app.models import Death
    if not fight_ids:
        return {}
    cutoff = dict(db.query(Death.fight_id, Death.time_ms)
                  .filter(Death.fight_id.in_(fight_ids), Death.death_order == limit).all())
    for fid, lost in trigger_losses(db, fight_ids, limit).items():
        cutoff[fid] = min(cutoff.get(fid, lost), lost)
    return cutoff


# WCL logs the hit that lost the pull (the Noxious Splash of collided eggs, the Caustic Waves that hatched
# an egg) 1-98 ms after the egg's end, which is lost_at. The blamed players' own hits up to this long
# after it still count (owner, 2026-10-25); nobody else's.
BLAMED_HIT_GRACE_MS = 500


def mechanic_cutoff(db, fight_ids, limit=DEFAULT_DEATH_LIMIT):
    """counts(fight_id, raider_id, time_ms) -> bool: whether a mechanic event is before its pull's
    cutoff (pull_cutoffs), with BLAMED_HIT_GRACE_MS for players blamed for a wipe trigger that set it."""
    from app.models import WipeBlame
    cutoff = pull_cutoffs(db, fight_ids, limit)
    lost = {fid for fid, t in trigger_losses(db, fight_ids, limit).items() if cutoff.get(fid) == t}
    blamed = {(fid, rid): cutoff[fid] + BLAMED_HIT_GRACE_MS
              for fid, rid in db.query(WipeBlame.fight_id, WipeBlame.raider_id).filter(WipeBlame.fight_id.in_(lost))} if lost else {}

    def counts(fight_id, raider_id, t) -> bool:
        return t <= blamed.get((fight_id, raider_id), cutoff.get(fight_id, float("inf")))
    return counts


@dataclass(frozen=True)
class CountedEvent:
    fight_id: int
    raider_id: int
    mechanic: str
    ability_id: int
    time_ms: int
    amount: int = None       # damage, None for a debuff
    detail: str = None
    blamed: bool = False     # stands for a wipe blame: counts whatever role they played that pull


def scrubbed_mechanics(db, fight_ids) -> set[tuple[int, str]]:
    """(fight id, mechanic key) pairs the owner took off a pull by hand (ScrubbedMechanic): not counted for anyone."""
    from app.models import Fight, Report, ScrubbedMechanic
    return {(fid, key) for fid, key in (db.query(Fight.id, ScrubbedMechanic.mechanic)
                                         .join(Report, Report.id == Fight.report_id)
                                         .join(ScrubbedMechanic, (ScrubbedMechanic.report_code == Report.wcl_code)
                                               & (ScrubbedMechanic.wcl_fight_id == Fight.wcl_fight_id))
                                         .filter(Fight.id.in_(list(fight_ids))))}


def one_hit_per_collision(events: list[CountedEvent]) -> list[CountedEvent]:
    """A collision is stored as a "collided with ..." row for every player in it, next to each of those
    players' own raw events of it, which can be up to COLLISION_WINDOW_MS later (collisions() groups the
    events within that). Those raw rows are the same hit written down again: they go, and the row that says
    who they collided with stays. Hits stopped merging on 2026-12-20, so this is where they are joined."""
    collided: dict[tuple, list[int]] = {}
    for e in events:
        if e.detail and e.detail.startswith("collided"):
            collided.setdefault((e.fight_id, e.raider_id, e.mechanic), []).append(e.time_ms)
    return [e for e in events
            if (e.detail and e.detail.startswith("collided")) or not any(
                c <= e.time_ms <= c + COLLISION_WINDOW_MS
                for c in collided.get((e.fight_id, e.raider_id, e.mechanic), ()))]


def counted_events(db, fight_ids, raider_id=None, limit=DEFAULT_DEATH_LIMIT) -> list[CountedEvent]:
    """The mechanic events every page counts (Mechanics page, raider tab, dashboard): before the pull's
    cutoff (mechanic_cutoff) and through pull_rules_filter. Roles aren't applied here (callers do,
    except for `blamed` events).

    One rule with "wipes caused" (owner, 2026-10-27): on a pull lost to a wipe trigger with a `mechanic`
    (Ula'tek's viper -> egg hatched), that column counts exactly the players blamed for it (wipe_blames,
    by hand too), whatever their role, and nobody else. A blamed player's own events of it from
    BLAME_BEFORE_MS before the loss stand for the hit (damage, detail); without any, one event at the loss."""
    from app.models import Fight, MechanicEvent, WipeBlame
    fight_ids = list(fight_ids)
    if not fight_ids:
        return []
    counts = mechanic_cutoff(db, fight_ids, limit)
    keep = pull_rules_filter(db, fight_ids, counts)
    cutoff = pull_cutoffs(db, fight_ids, limit)
    lost: dict[int, tuple] = {}   # fight -> (trigger, lost_at, cause)
    for fid, boss, key, at, cause in (db.query(Fight.id, Fight.boss_name, Fight.lost_to, Fight.lost_at_ms, Fight.lost_cause)
                                      .filter(Fight.id.in_(fight_ids), trigger_counts(limit))):
        t = next((t for t in WIPE_TRIGGERS.get(boss, []) if t.key == key), None)
        if t and t.mechanic and cutoff.get(fid) == at:
            lost[fid] = (t, at, cause)
    blames: dict[int, dict] = {}  # fight -> {raider: "by hand" note or None}
    if lost:
        q = db.query(WipeBlame.fight_id, WipeBlame.raider_id, WipeBlame.manual, WipeBlame.note).filter(WipeBlame.fight_id.in_(lost))
        if raider_id is not None:
            q = q.filter(WipeBlame.raider_id == raider_id)
        for fid, rid, manual, note in q:
            blames.setdefault(fid, {})[rid] = (f"blamed by hand: {note}" if note else "blamed by hand") if manual else None

    scrubbed = scrubbed_mechanics(db, fight_ids)
    q = (db.query(MechanicEvent.fight_id, MechanicEvent.raider_id, MechanicEvent.mechanic, MechanicEvent.ability_id,
                  MechanicEvent.time_ms, MechanicEvent.amount, MechanicEvent.detail)
         .filter(MechanicEvent.fight_id.in_(fight_ids)))
    if raider_id is not None:
        q = q.filter(MechanicEvent.raider_id == raider_id)
    out: list[CountedEvent] = []
    own: dict[tuple, list] = {}   # (fight, raider) -> their events of the blamed mechanic at the loss
    for fid, rid, key, aid, t, amount, detail in q.order_by(MechanicEvent.time_ms, MechanicEvent.id):
        if (fid, key) in scrubbed:
            continue
        if fid in lost and key == lost[fid][0].mechanic:
            if rid in blames.get(fid, {}) and t >= lost[fid][1] - BLAME_BEFORE_MS and counts(fid, rid, t):
                own.setdefault((fid, rid), []).append(CountedEvent(fid, rid, key, aid, t, amount, detail, True))
            continue
        if counts(fid, rid, t) and keep(fid, key, aid, rid, t):
            out.append(CountedEvent(fid, rid, key, aid, t, amount, detail))
    out = one_hit_per_collision(out)
    for fid, who in blames.items():
        trigger, at, cause = lost[fid]
        aid = next((trigger.blame_ability if k == "caustic" else trigger.break_debuff for k in cause_keys(cause)
                    if k in ("caustic", "venom")), trigger.carrier_debuff)
        for rid, by_hand in who.items():
            reason = by_hand or cause_text(trigger, cause)
            # Own events without a detail show the pull's cause (10-22 #16: Fenwick died to the splash
            # before its debuff landed, so no "collided with" was stored for Dellaris's).
            mine = [e if any(o.detail for o in own[(fid, rid)]) else replace(e, detail=reason)
                    for e in one_hit_per_collision(list(own.get((fid, rid), ())))]
            out.extend(mine or [CountedEvent(fid, rid, trigger.mechanic, aid, at, None, reason, True)])
    out.sort(key=lambda e: (e.fight_id, e.time_ms))
    return out


def hits_in_pulls(db, fight_ids, boss_name: str, limit: int = DEFAULT_DEATH_LIMIT, mechanics=None) -> dict:
    """How the Mechanics page counts hits in a boss's pulls (app/routers/mechanics.py: _mechanic_rows; the
    rule tester shows it for one pull, app/services/rule_tester.py). Events after a pull's limit-th death are
    ignored, the pull is lost by then. `mechanics` are the boss's definitions (BOSS_MECHANICS of this module
    unless a caller hands over its own, as the page does). Returns:
      pull_role      {(raider id, fight id): the role played in that pull}
      pulls          {raider id: pulls played}
      hits           {(raider id, mechanic key): hits}
      avoidable      {raider id: damage of the counted hits}
      damage_by      {(raider id, mechanic key): the same, per mechanic}
      blamed         {(raider id, mechanic key, fight id)}: a hit that stands for a wipe blame (its role isn't judged)
      twice, twice_damage  {raider id: hits (their damage) counted in two columns (a mechanic's `same_as`)}
      event_raiders  {raider id}: the players with a counted record."""
    from app.models import Death, Fight, FightPlayer, Raider
    fight_ids = list(fight_ids)
    # Who played which role in each pull (players swap roles between nights).
    pull_role: dict[tuple, Optional[str]] = {}
    pulls: dict[int, int] = {}
    for raider_id, fight_id, role in (db.query(FightPlayer.raider_id, FightPlayer.fight_id, FightPlayer.role)
                                      .filter(FightPlayer.fight_id.in_(fight_ids)).all()):
        pull_role[(raider_id, fight_id)] = role
        pulls[raider_id] = pulls.get(raider_id, 0) + 1

    times: dict[tuple, list[int]] = {}   # (raider, mechanic, fight) -> event times
    damage: dict[tuple, int] = {}         # (raider, mechanic, fight) -> damage taken
    events: dict[tuple, list] = {}        # (raider, mechanic, fight) -> (time, amount)
    by_ability: dict[tuple, list] = {}    # (raider, mechanic, ability, fight) -> (time, amount)
    blamed: set[tuple] = set()            # (raider, mechanic, fight) standing for a wipe blame: role not judged
    # limit-th death or a wipe trigger, whichever came first; per-pull rules; wipe blames (counted_events).
    for e in counted_events(db, fight_ids, limit=limit):
        k = (e.raider_id, e.mechanic, e.fight_id)
        times.setdefault(k, []).append(e.time_ms)
        damage[k] = damage.get(k, 0) + (e.amount or 0)
        events.setdefault(k, []).append((e.time_ms, e.amount or 0))
        by_ability.setdefault((e.raider_id, e.mechanic, e.ability_id, e.fight_id), []).append((e.time_ms, e.amount or 0))
        if e.blamed:
            blamed.add(k)

    mechanics = BOSS_MECHANICS.get(boss_name, []) if mechanics is None else mechanics
    by_key = {m.key: m for m in mechanics}
    main_role = {r_id: role for r_id, role in (db.query(Raider.id, Raider.role)
                                                .filter(Raider.id.in_(list(set(pulls) | {rid for rid, _, _ in times})),
                                                        Raider.is_active == True))}

    def role_in(raider_id: int, fight_id: int):
        return pull_role.get((raider_id, fight_id)) or main_role.get(raider_id)

    def judged(raider_id: int, m, fight_id: int) -> bool:
        return (raider_id, m.key, fight_id) in blamed or role_in(raider_id, fight_id) not in m.exclude_roles

    # A mechanic only counts in pulls where the player's role there isn't excluded
    # (e.g. Sever for whoever tanked that pull) — except a wipe blame.
    hits: dict[tuple, int] = {}
    avoidable: dict[int, int] = {}   # raider -> damage taken from counted mechanic hits
    damage_by: dict[tuple, int] = {}  # (raider, mechanic) -> the same, per mechanic
    for (raider_id, mechanic, fight_id), ts in times.items():
        m = by_key.get(mechanic)
        if m and m.sources[0][0] != "death" and judged(raider_id, m, fight_id):
            hits[(raider_id, mechanic)] = hits.get((raider_id, mechanic), 0) + count_hits(ts, m.application_gap_ms)
            avoidable[raider_id] = avoidable.get(raider_id, 0) + damage[(raider_id, mechanic, fight_id)]
            damage_by[(raider_id, mechanic)] = damage_by.get((raider_id, mechanic), 0) + damage[(raider_id, mechanic, fight_id)]

    # `same_as`: a hit also counted in another column (a Caustic Waves hit that hatched an egg) shows in
    # both, but the total and the damage total count it once (the other column's events are the same
    # WCL damage events, so their damage is the copy left out).
    twice: dict[int, int] = {}          # raider -> hits counted in two columns
    twice_damage: dict[int, int] = {}   # raider -> damage of those hits' copies in the other column
    for (raider_id, mechanic, fight_id), evs in events.items():
        m = by_key.get(mechanic)
        other = m and m.same_as and by_key.get(m.same_as[0])
        if not other or not judged(raider_id, m, fight_id) or not judged(raider_id, other, fight_id):
            continue
        others = by_ability.get((raider_id, other.key, m.same_as[1], fight_id), [])
        copied: set = set()     # the other column's events already left out through an earlier hit
        for hit in hit_clusters(evs):
            matching = [(s, a) for s, a in others if same_mistake([t for t, _ in hit], [s])]
            if matching:
                twice[raider_id] = twice.get(raider_id, 0) + 1
                # Each of the other column's events is one copy: it is left out once, however many of these
                # hits are the same mistake as it.
                fresh = [pair for pair in matching if pair not in copied]
                copied.update(fresh)
                twice_damage[raider_id] = twice_damage.get(raider_id, 0) + sum(a for _, a in fresh)

    # "death" mechanics: one per death whose killing blow was the ability.
    death_mechs = [(m, death_ability_ids(m)) for m in mechanics if death_ability_ids(m)]
    if death_mechs:
        all_ids = {aid for _, ids in death_mechs for aid in ids}
        found = []   # (fight, raider, when, mechanic) of each death a rule takes, before its mark rule
        for raider_id, fight_id, aid, when in (
            db.query(Death.raider_id, Death.fight_id, Death.ability_id, Death.time_ms).join(Fight)
            .filter(Death.fight_id.in_(fight_ids), counted_deaths(limit), Death.ability_id.in_(all_ids)).all()
        ):
            for m, ids in death_mechs:
                if aid in ids and role_in(raider_id, fight_id) not in m.exclude_roles:
                    found.append((fight_id, raider_id, when or 0, m))
        for (fight_id, raider_id, _, m), in_time in zip(found, marked_deaths(db, found)):
            if in_time:
                hits[(raider_id, m.key)] = hits.get((raider_id, m.key), 0) + 1

    return {"pull_role": pull_role, "pulls": pulls, "hits": hits, "avoidable": avoidable, "damage_by": damage_by,
            "blamed": blamed, "twice": twice, "twice_damage": twice_damage, "event_raiders": {rid for rid, _, _ in times}}


def avoidable_mechanics(boss_name: str) -> list:
    """The boss's never-correct mistakes, usable on any guild's log: plain damage mechanics (standing in
    something), not ones that depend on a strategy or an assignment (soaks, first players, carrying)."""
    return [m for m in BOSS_MECHANICS.get(boss_name, [])
            if not m.soak and not m.first_players and not m.carrier_debuff and all(k == "damage" for k, _ in m.sources)]


def avoidable_hits(boss_name: str, events: list[dict]) -> int:
    """Hits (the mechanic's rules applied: one per instant, or one per application where it says so) from
    avoidable_mechanics in one player's damage-taken events."""
    times: dict[str, list[int]] = {}
    gaps: dict[str, int] = {}
    for m in avoidable_mechanics(boss_name):
        ids = {aid for _, aid in m.sources}
        for e in events:
            if e.get("abilityGameID") in ids and not (m.ticks_only and not e.get("tick")) and not (m.skip_ticks and e.get("tick")):
                times.setdefault(m.key, []).append(e["timestamp"])
                gaps[m.key] = m.application_gap_ms
    return sum(count_hits(ts, gaps[key]) for key, ts in times.items())


def find_mechanic(boss_name: str, key: str):
    return next((m for m in BOSS_MECHANICS.get(boss_name, []) if m.key == key), None)
