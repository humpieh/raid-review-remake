"""Improve tab: compare one raider with the top players of their spec on a boss (owner's spec, 2026-10-24).

Milestone 1 — the build check: talents and hero tree, trinkets, embellishments / gear effects and the
secondary-stat split, against the reference group (the 20 best recent parses of that spec on that boss
in the raider's item-level bracket, app/services/improve.py). Rule: a build choice is flagged only when
at least AGREE (60%) of the top players agree on it and the raider differs; build choices have no fixed
right direction, so they're "different", never "worse". When the top players are split, it's shown,
not flagged.

Players and references here are plain dicts:
  {"talents": {entry id: points}, "trinkets": [item id, ...], "items": {item id: name},
   "effects": [effect name, ...], "stats": {"Crit": rating, "Haste": ..., "Mastery": ..., "Versatility": ...}}
"""
from collections import Counter
from statistics import quantiles

AGREE = 0.6
SECONDARY = ("Crit", "Haste", "Mastery", "Versatility")
TRINKET_SLOTS = (12, 13)
MIN_STAT_REFS = 5
TOP_FINDINGS = 6


DROP_AT_FLAGS = 2     # owner's rule (2026-10-24): one bad signal can be a strategy difference; two is a pattern


def _q(values: list, which: int) -> float:
    """Quartile `which` (1 = 25th, 2 = median, 3 = 75th percentile); fewer than 2 values: the value itself."""
    vals = sorted(values)
    if len(vals) < 2:
        return vals[0] if vals else 0
    return quantiles(vals, n=4, method="inclusive")[which - 1]


def clean_play_flags(cands: list[dict]) -> list[list[str]]:
    """Why each top parse may not be good play, judged against the other candidates (owner, 2026-10-24:
    "playing bad isn't only dying" — no single signal decides). Each candidate:
      {"died": bool, "avoidable_hits": int, "off_boss_pct": float or None (healers), "external_buffs": int,
       "raid_deaths": int (others' deaths in that kill), "utility": int (interrupts + dispels)}
    A signal counts only when it's clearly worse than the group, not just below the top."""
    group = lambda key: [c[key] for c in cands if c.get(key) is not None]
    hits, off, buffs, raid, util = group("avoidable_hits"), group("off_boss_pct"), group("external_buffs"), group("raid_deaths"), group("utility")
    out = []
    for c in cands:
        f = []
        if c.get("died"):
            f.append("died in the kill")
        if hits and c["avoidable_hits"] > _q(hits, 3) and c["avoidable_hits"] >= max(2, 2 * _q(hits, 2)):
            f.append(f"{c['avoidable_hits']} avoidable hits (top players' median {_q(hits, 2):.0f})")
        if off and c.get("off_boss_pct") is not None and c["off_boss_pct"] > _q(off, 3) + 10:
            f.append(f"{c['off_boss_pct']:.0f}% of their damage off the boss (most top players up to {_q(off, 3):.0f}%)")
        if buffs and c["external_buffs"] > _q(buffs, 3) and c["external_buffs"] >= max(2, 2 * _q(buffs, 2)):
            f.append(f"{c['external_buffs']} external buffs received (median {_q(buffs, 2):.0f})")
        if raid and c["raid_deaths"] > _q(raid, 3) and c["raid_deaths"] >= max(2, 2 * _q(raid, 2)):
            f.append(f"their raid had {c['raid_deaths']} deaths in the kill (median {_q(raid, 2):.0f})")
        if util and _q(util, 2) >= 3 and c["utility"] <= _q(util, 2) / 3:
            f.append(f"{c['utility']} interrupts/dispels (median {_q(util, 2):.0f})")
        out.append(f)
    return out


def bracket_for(item_level: float, brackets: dict) -> int:
    """WCL item-level bracket number: zone brackets {min, bucket} — e.g. min 272, bucket 3: 332-334 is 21."""
    return max(1, int((item_level - brackets["min"]) // brackets["bucket"]) + 1)


def stat_shares(stats: dict) -> dict:
    """Each secondary stat's share (%) of the four together."""
    total = sum(stats.get(s, 0) for s in SECONDARY)
    return {s: 100 * stats.get(s, 0) / total for s in SECONDARY} if total else {}


def _of(n, total):
    return f"{n} of {total}"


TREE_ORDER = ("class", "spec", "hero", "?")


def talent_swaps(rows: list[dict]) -> list[dict]:
    """Per talent tree: the common picks they skip next to what they take instead. Entries of the same
    choice node are paired on one row (they picked the other side); the rest of each side is listed
    in order (no 1:1 swap outside a choice node — just where the points went instead)."""
    out = []
    for tree in TREE_ORDER:
        missing = [r for r in rows if r["tree"] == tree and r["status"] == "missing"]
        extra = [r for r in rows if r["tree"] == tree and r["status"] == "extra"]
        fewer = [r for r in rows if r["tree"] == tree and r["status"] == "fewer"]
        if not (missing or extra or fewer):
            continue
        pairs = []
        for m in list(missing):
            e = next((x for x in extra if x["node"] is not None and x["node"] == m["node"]), None)
            if e:
                pairs.append({"common": m, "yours": e, "choice": True})
                missing.remove(m)
                extra.remove(e)
        rest = [{"common": missing[i] if i < len(missing) else None, "yours": extra[i] if i < len(extra) else None, "choice": False}
                for i in range(max(len(missing), len(extra)))]
        out.append({"tree": tree, "rows": pairs + rest, "fewer": fewer})
    return out


def compare_build(player: dict, refs: list[dict], talents: dict) -> dict:
    """The build check. `talents`: {entry id: game_data.Talent} for the spec. Returns the tab's data:
    findings (ranked, top first) and the full talent / trinket / effect / stat comparisons."""
    n = len(refs)
    findings = []
    name = lambda tid: talents[tid].name if tid in talents else f"Talent {tid}"

    # --- Hero tree: the subtree choice each player took. ---
    def hero_of(p):
        trees = {talents[t].hero_tree for t in p["talents"] if t in talents and talents[t].tree in ("subtree", "hero")}
        trees.discard(None)
        return next(iter(trees)) if len(trees) == 1 else None
    my_hero = hero_of(player)
    hero_counts = Counter(hero_of(r) for r in refs)
    hero_counts.pop(None, None)
    top_hero, top_hero_n = hero_counts.most_common(1)[0] if hero_counts else (None, 0)
    if my_hero and top_hero and top_hero != my_hero and top_hero_n >= AGREE * n:
        findings.append({"area": "Hero tree", "strength": top_hero_n / n, "agree": _of(top_hero_n, n),
                         "text": f"Most top players play {top_hero} ({_of(top_hero_n, n)}); you play {my_hero}."})

    # --- Talents (hero talents only against references on the player's own hero tree). ---
    same_hero = [r for r in refs if hero_of(r) == my_hero]
    talent_rows, same = [], 0
    ids = set(player["talents"]) | {t for r in refs for t in r["talents"]}
    for tid in sorted(ids, key=lambda t: (talents[t].tree if t in talents else "~", name(t))):
        info = talents.get(tid)
        if info and info.tree == "subtree":
            continue
        group = same_hero if info and info.tree == "hero" else refs
        if info and info.tree == "hero" and len(group) < MIN_STAT_REFS:
            continue                                  # too few on their hero tree to judge its talents
        g = len(group)
        mine = player["talents"].get(tid, 0)
        takers = [r["talents"][tid] for r in group if r["talents"].get(tid, 0) > 0]
        usual_points, usual_n = Counter(takers).most_common(1)[0] if takers else (0, 0)
        status = None
        if not mine and len(takers) >= AGREE * g:
            status, text = "missing", f"Most top players take {name(tid)} ({_of(len(takers), g)}); you don't."
        elif mine and len(takers) <= (1 - AGREE) * g:
            status, text = "extra", f"You take {name(tid)}; only {_of(len(takers), g)} top players do."
        elif mine and usual_points > mine and usual_n >= AGREE * g:
            status, text = "fewer", f"{name(tid)}: you have {mine} point{'s' if mine != 1 else ''}; {_of(usual_n, g)} top players have {usual_points}."
        if status:
            strength = (len(takers) if status == "missing" else g - len(takers) if status == "extra" else usual_n) / g
            findings.append({"area": "Talent", "strength": strength, "agree": _of(round(strength * g), g), "text": text,
                             "node": info.node_id if info else None, "status": status, "name": name(tid), "takers": len(takers), "of": g})
            talent_rows.append({"name": name(tid), "spell_id": info.spell_id if info else None,
                                "tree": info.tree if info else "?", "node": info.node_id if info else None,
                                "mine": mine, "takers": len(takers), "of": g, "usual_points": usual_points, "status": status})
        elif mine or takers:
            same += 1
    # A choice node where they picked one entry and most top players the other: one finding, not two.
    by_node: dict = {}
    for f in findings:
        if f.get("node") is not None and f["status"] in ("missing", "extra"):
            by_node.setdefault(f["node"], {})[f["status"]] = f
    for pair in by_node.values():
        if "missing" in pair and "extra" in pair:
            theirs, yours = pair["missing"], pair["extra"]
            findings.remove(yours)
            theirs["text"] = (f"{theirs['name']}: you picked the other version of this choice; {_of(theirs['takers'], theirs['of'])} top players pick this one."
                              if theirs["name"] == yours["name"] else
                              f"You picked {yours['name']}; most top players pick {theirs['name']} instead ({_of(theirs['takers'], theirs['of'])}).")

    # --- Trinkets and gear effects: popularity among the references. ---
    def popularity(key, label, noun):
        counts = Counter(x for r in refs for x in set(r[key]))
        mine = set(player[key])
        rows = [{"key": x, "n": c, "mine": x in mine} for x, c in counts.most_common()]
        rows += [{"key": x, "n": 0, "mine": True} for x in mine if x not in counts]
        for x, c in counts.most_common():
            if x not in mine and c >= AGREE * n:
                findings.append({"area": label, "strength": c / n, "agree": _of(c, n),
                                 "text": f"Most top players {noun} {label_of(key, x)} ({_of(c, n)}); you don't."})
        return rows
    label_of = lambda key, x: (player["items"].get(x) or next((r["items"].get(x) for r in refs if x in r["items"]), f"item {x}")
                               if key == "trinkets" else x)
    trinkets = popularity("trinkets", "Trinket", "use")
    for row in trinkets:
        row["name"] = label_of("trinkets", row["key"])
    effects = popularity("effects", "Gear effect", "have")

    # --- Secondary stats: share of each, vs the references' middle half. ---
    stats = []
    mine_shares = stat_shares(player["stats"])
    ref_shares = [stat_shares(r["stats"]) for r in refs if r.get("stats")]
    ref_shares = [s for s in ref_shares if s]
    if mine_shares and len(ref_shares) >= MIN_STAT_REFS:
        for s in SECONDARY:
            vals = sorted(r[s] for r in ref_shares)
            q1, med, q3 = quantiles(vals, n=4)
            outside = not (q1 <= mine_shares[s] <= q3)
            stats.append({"stat": s, "mine": mine_shares[s], "low": q1, "median": med, "high": q3, "outside": outside})
            if outside:
                findings.append({"area": "Stats", "strength": 0.5, "agree": f"middle half of {len(vals)}",
                                 "text": f"{s} is {mine_shares[s]:.0f}% of your secondary stats; top players {q1:.0f}–{q3:.0f}%."})

    # Top findings: the hero tree first, then the clearest talent / trinket / gear differences, stats last.
    findings.sort(key=lambda f: (0 if f["area"] == "Hero tree" else 2 if f["area"] == "Stats" else 1, -f["strength"]))
    return {"n_refs": n, "findings": findings[:TOP_FINDINGS], "all_findings": len(findings), "swaps": talent_swaps(talent_rows),
            "hero": {"mine": my_hero, "counts": hero_counts.most_common()},
            "talents": talent_rows, "talents_same": same, "trinkets": trinkets, "effects": effects, "stats": stats}
