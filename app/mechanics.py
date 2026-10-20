"""Boss mechanics shown on the Mechanics page, per boss.

Each mechanic is one or more WCL ability IDs, read as one of:
  "damage" — damage taken (WCL DamageTaken events, stored in mechanic_events)
  "debuff" — a debuff landing (WCL Debuffs applydebuff events, stored in mechanic_events)
  "death"  — a death whose killing blow was that ability (from the deaths table, so
             like all deaths: first 2 per pull, wipe-wipe cascades excluded)
IDs were identified from MyGuild's own logs (2026-10).

Adding/changing a damage/debuff mechanic needs a re-ingest of the affected reports
(cheap: the raw WCL cache only downloads the new queries); death mechanics don't.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Mechanic:
    key: str                 # stored on MechanicEvent.mechanic
    label: str               # column header
    note: str                # tooltip: phase / what counts as a hit
    sources: tuple = field(default_factory=tuple)   # ((kind, ability_id), ...)
    # Roles not counted (judged per pull). Tanks by default: they take frontals, waves and
    # axes on purpose. Pass exclude_roles=() to count a mechanic for tanks too.
    exclude_roles: tuple = ("tank",)


BOSS_MECHANICS: dict[str, list[Mechanic]] = {
    "The Coiled Altar": [
        Mechanic("axe-grinder", "Axe Grinder", "P1 — hit by a roaming axe (Axegrinder)",
                 (("damage", 1285017),)),
        Mechanic("sever-p1", "Sever (P1)", "P1 — hit by the frontal Sever",
                 (("damage", 1299684),)),
        Mechanic("gravebound-deaths", "Gravebound (deaths)", "P2 onwards — died to Gravebound (killing blow)",
                 (("death", 1297906), ("death", 1308330))),
        Mechanic("malevolent-resonance", "Malevolent Resonance",
                 "P2 onwards — got the debuff from your ghost touching another player's ghost",
                 (("debuff", 1310744),)),
        Mechanic("sever-p3", "Sever (P3)", "P3 — hit by the frontal Blighted Sever",
                 (("damage", 1307292),)),
    ],
    "Ula'tek": [
        Mechanic("caustic-waves", "Caustic Waves", "Hit by Caustic Waves",
                 (("damage", 1292403),)),
        # Two players carrying Noxious Shell (the egg) touch: the shell cracks and both get
        # Noxious Splash — verified: every Splash coincides with a Shell ending.
        Mechanic("egg-cracked", "Egg cracked (Noxious Splash)",
                 "Ran into another egg carrier and cracked the egg — Noxious Splash debuff",
                 (("debuff", 1307635),)),
    ],
}


def death_ability_ids(mechanic: "Mechanic") -> list[int]:
    return [aid for kind, aid in mechanic.sources if kind == "death"]

# Events on the same player closer together than this count as one hit
# (ticking ground effects / repeated debuff applications while standing in something).
HIT_MERGE_MS = 3_000


def mechanic_for(boss_name: str, kind: str, ability_id: int):
    for m in BOSS_MECHANICS.get(boss_name, []):
        if (kind, ability_id) in m.sources:
            return m
    return None


def hit_clusters(events: list[tuple]) -> list[list[tuple]]:
    """Group (time_ms, ...) events into hits: an event less than HIT_MERGE_MS after the
    previous one belongs to the same hit (ticks while standing in something)."""
    clusters: list[list[tuple]] = []
    last = None
    for ev in sorted(events, key=lambda e: e[0]):
        if last is None or ev[0] - last >= HIT_MERGE_MS:
            clusters.append([])
        clusters[-1].append(ev)
        last = ev[0]
    return clusters


def count_hits(times_ms: list[int]) -> int:
    """Number of hits in a list of event times, merging events within HIT_MERGE_MS."""
    return len(hit_clusters([(t,) for t in times_ms]))


def find_mechanic(boss_name: str, key: str):
    return next((m for m in BOSS_MECHANICS.get(boss_name, []) if m.key == key), None)
