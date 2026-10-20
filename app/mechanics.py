"""Boss mechanics shown on the Mechanics page, per boss.

Each mechanic is one or more WCL ability IDs, read either as damage taken
("damage", WCL DamageTaken events) or as a debuff landing ("debuff", WCL Debuffs
applydebuff events). IDs were identified from MyGuild's own logs (2026-10).

Adding/changing a mechanic needs a re-ingest of the affected reports (cheap: the
raw WCL cache only downloads the new queries).
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Mechanic:
    key: str                 # stored on MechanicEvent.mechanic
    label: str               # column header
    note: str                # tooltip: phase / what counts as a hit
    sources: tuple = field(default_factory=tuple)   # ((kind, ability_id), ...)
    exclude_roles: tuple = ()  # roles expected to take it (e.g. tanks soaking a frontal) — not counted


BOSS_MECHANICS: dict[str, list[Mechanic]] = {
    "The Coiled Altar": [
        Mechanic("axe-grinder", "Axe Grinder", "P1 — hit by a roaming axe (Axegrinder)",
                 (("damage", 1285017),)),
        Mechanic("sever-p1", "Sever (P1)", "P1 — hit by the frontal Sever (tanks not counted)",
                 (("damage", 1299684),), exclude_roles=("tank",)),
        Mechanic("gravebound", "Gravebound", "P2 onwards — took Gravebound damage",
                 (("damage", 1297906), ("damage", 1308330))),
        Mechanic("malevolent-resonance", "Malevolent Resonance",
                 "P2 onwards — got the debuff from your ghost touching another player's ghost",
                 (("debuff", 1310744),)),
        Mechanic("sever-p3", "Sever (P3)", "P3 — hit by the frontal Blighted Sever (tanks not counted)",
                 (("damage", 1307292),), exclude_roles=("tank",)),
    ],
}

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
