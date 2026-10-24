"""Improve tab, milestone 2 — rotation, uptime, cooldowns, energy and damage per phase vs the top players.

Pure functions (fetching is in app/services/improve_rotation.py). A *window* is one pull's phase, up to
the moment the pull was lost (pull_cutoffs) for our raid, or one phase of a reference kill. Its stats:
  {"ms": window length, "active_ms": WCL active time, "casts": {ability id: n}, "names": {id: name},
   "damage": total, "boss_damage": to targets WCL types as Boss, "buffs": {id: ms up}, "dots": {id: ms up on
   a boss}, "energy": {"avg": mean energy at casts, "capped": share of casts at >= 95% of max}}
Our raider is judged on their median window per phase; the references' middle half (25th-75th) is the
normal range. Labels follow the owner's rule (2026-10-24): better/worse only where the right direction is
known (active time, uptimes, cooldown use, damage, time energy-capped), "different" otherwise (casts per
minute, average energy), hidden when the top players themselves are spread too wide.
"""
from statistics import median, quantiles

MIN_WINDOW_MS = 20_000        # a phase shorter than this in a pull isn't judged
MIN_CD_MS = 30_000            # a cooldown: an ability top players never cast twice within this
TOP_SHARE = 0.6               # ability / buff used by at least this share of the top players to be compared
MIN_UPTIME = 0.2              # buffs / DoTs: only those up at least this much for the top players
TOO_SPREAD = 0.5              # middle half wider than this share of the median: no verdict
CAPPED_AT = 0.95
MIN_PULLS = 3                 # a phase needs at least this many of their pulls to be judged
# Outside the top players' middle half by less than this isn't a difference worth a verdict (the top
# players can be very consistent: Rupture 97-98% up): percentage points for % metrics, else a share of the median.
MIN_GAP_POINTS, MIN_GAP_SHARE = 2.0, 0.05


def window_from_json(w: dict) -> dict:
    """A window read back from JSON: its ability-id keys are strings again."""
    as_int = lambda d: {int(k): v for k, v in (d or {}).items()}
    return {**w, "casts": as_int(w.get("casts")), "buffs": as_int(w.get("buffs")), "dots": as_int(w.get("dots"))}


def intervals_up(events: list[dict], window: tuple, keep=lambda e: True, per_target: bool = False) -> dict[int, int]:
    """Ms each aura (ability id) was up inside window (start, end) — apply/remove pairs per target and
    instance, then united across targets; with per_target, the most it was up on any one target instead
    (a DoT's uptime on the boss it was kept on — WCL's number for that boss — not "on some boss").
    Auras already up at the start / still up at the end count to the window's edge."""
    start, end = window
    open_, spans = {}, {}
    for e in sorted(events, key=lambda e: e["timestamp"]):
        if not keep(e):
            continue
        key = (e.get("abilityGameID"), e.get("targetID"), e.get("targetInstance", 0))
        t = e["timestamp"]
        if per_target:
            key = (key, e.get("targetID"))
        if e["type"] in ("applybuff", "applydebuff"):
            open_.setdefault(key, t)
        elif e["type"] in ("removebuff", "removedebuff"):
            # Removed without an apply seen: it was already up when the log started.
            spans.setdefault(key, []).append((open_.pop(key, start), t))
        elif e["type"] in ("refreshbuff", "refreshdebuff", "applybuffstack", "applydebuffstack") and key not in open_:
            open_[key] = start            # was up before the log saw it applied
    for key, s in open_.items():
        spans.setdefault(key, []).append((s, end))
    # Unite per aura (or per aura + target), then the aura's figure: united over targets, or the best target.
    by_aura: dict = {}
    for key, ss in spans.items():
        aura = key[0][0] if per_target else key[0]
        group = key[1] if per_target else None
        by_aura.setdefault(aura, {}).setdefault(group, []).extend(ss)
    out = {}
    for aid, groups in by_aura.items():
        best = 0
        for ss in groups.values():
            best = max(best, _united(ss, start, end))
        if best:
            out[aid] = best
    return out


def _united(ss: list[tuple], start: int, end: int) -> int:
    """Total ms covered by the spans, clipped to (start, end), overlaps counted once."""
    total, cur = 0, None
    for s, t in sorted((max(s, start), min(t, end)) for s, t in ss):
        if t <= s:
            continue
        if cur and s <= cur[1]:
            cur = (cur[0], max(cur[1], t))
        else:
            if cur:
                total += cur[1] - cur[0]
            cur = (s, t)
    if cur:
        total += cur[1] - cur[0]
    return total


def energy_stats(casts: list[dict], window: tuple, resource_type: int = 3) -> dict:
    """Energy (WCL resource type 3) at each cast in the window: the mean, and the share of casts made
    at >= CAPPED_AT of max (pooling at the cap wastes regeneration)."""
    vals = [(r["amount"], r["max"]) for e in casts if window[0] <= e["timestamp"] <= window[1]
            for r in (e.get("classResources") or []) if r.get("type") == resource_type and r.get("max")]
    if not vals:
        return {}
    return {"avg": sum(a for a, _ in vals) / len(vals), "capped": sum(1 for a, m in vals if a >= CAPPED_AT * m) / len(vals)}


def infer_cooldowns(cast_times: list[dict]) -> dict[int, int]:
    """{ability id: cooldown ms} from the top players' own logs: an ability cast at least twice by at
    least TOP_SHARE of them, whose shortest gap between casts is (for the median player) >= MIN_CD_MS.
    The cooldown is that median shortest gap — what the top players show is possible."""
    n = len(cast_times)
    gaps: dict[int, list[int]] = {}
    for per_player in cast_times:
        for aid, ts in per_player.items():
            ts = sorted(ts)
            if len(ts) >= 2:
                gaps.setdefault(int(aid), []).append(min(b - a for a, b in zip(ts, ts[1:])))
    return {aid: int(median(g)) for aid, g in gaps.items() if len(g) >= TOP_SHARE * n and median(g) >= MIN_CD_MS}


def _spread(vals):
    if len(vals) < 4:
        return None
    q1, med, q3 = quantiles(sorted(vals), n=4, method="inclusive")
    return q1, med, q3


def _row(label, kind, mine, ref_vals, direction, unit, fmt="{:.0f}"):
    """One metric: our median vs the references' middle half, with its label."""
    s = _spread(ref_vals)
    if mine is None or not s:
        return None
    q1, med, q3 = s
    outside_by = max(q1 - mine, mine - q3, 0)
    if med and (q3 - q1) > TOO_SPREAD * abs(med):
        verdict = "spread"
    elif outside_by < (MIN_GAP_POINTS if unit == "%" else MIN_GAP_SHARE * abs(med or 0)) or outside_by == 0:
        verdict = "normal"
    elif direction == 0:
        verdict = "different"
    else:
        verdict = "better" if (mine > q3) == (direction > 0) else "worse"
    gap = (mine - med) / med if med else 0
    return {"label": label, "kind": kind, "mine": mine, "low": q1, "median": med, "high": q3, "verdict": verdict,
            "unit": unit, "fmt": fmt, "gap": gap}


def merge_by_name(windows: list[dict], names: dict) -> list[dict]:
    """Abilities / auras sharing a name counted as one, under the lowest id — the larger count, not the
    sum: one Mutilate press logs a cast for each weapon (1329 and 27576), so summing would double it."""
    first: dict[str, int] = {}
    for aid in sorted({a for w in windows for sec in ("casts", "buffs", "dots") for a in w.get(sec, {})}):
        first.setdefault(names.get(aid, f"#{aid}"), aid)
    canon = lambda aid: first.get(names.get(aid, f"#{aid}"), aid)
    out = []
    for w in windows:
        m = dict(w)
        for sec in ("casts", "buffs", "dots"):
            d: dict[int, int] = {}
            for aid, v in w.get(sec, {}).items():
                k = canon(aid)
                d[k] = max(d.get(k, 0), v)
            m[sec] = d
        out.append(m)
    return out


def cooldown_rows(pulls: list[dict], refs: list[dict], cooldowns: dict[int, int], names: dict) -> list[dict]:
    """Cooldown use over the whole pull (a cooldown used in Stage One is still cooling down in Stage
    Two, so per phase would mislead). pulls: [{"ms", "casts"}] per pull up to where it was lost; refs:
    [{"start", "cast_times"}] per top player, judged over the first `horizon` ms of their kill — the
    median length of the raider's pulls, so both had the same time to use them."""
    if len(pulls) < MIN_PULLS or len(refs) < 4:
        return []
    horizon = median(p["ms"] for p in pulls)
    possible = lambda ms, aid: ms // cooldowns[aid] + 1
    rows = []
    for aid, cd in cooldowns.items():
        mine = median(100 * min(1, p["casts"].get(aid, 0) / possible(p["ms"], aid)) for p in pulls)
        ref_vals = [100 * min(1, sum(1 for t in r["cast_times"].get(aid, []) if t - r["start"] <= horizon) / possible(horizon, aid))
                    for r in refs]
        row = _row(names.get(aid, f"#{aid}"), "cd", mine, ref_vals, +1, "%")
        if row:
            rows.append({**row, "ability": aid, "cooldown_s": cd / 1000})
    rows.sort(key=lambda r: (r["verdict"] != "worse", -abs(r["gap"])))
    return rows


def phase_horizon(windows: list[dict]) -> int:
    """How long our raider's pulls typically last in a phase (median, rounded down to 10 s): the top
    players are compared over the same first stretch of that phase, so both face the same part of it."""
    lengths = [w["ms"] for w in windows if w["ms"] >= MIN_WINDOW_MS]
    return max(MIN_WINDOW_MS, int(median(lengths)) // 10_000 * 10_000) if lengths else 0


def compare_rotation(mine: list[dict], refs: list[dict], names: dict, skip: set = frozenset()) -> dict:
    """One phase: our raider's windows vs the references' windows (one per top player). Returns rows by
    section and the findings (worse first, biggest gap first; then different). `skip`: abilities left out
    of casts per minute (cooldowns: judged over the whole pull instead)."""
    mine = [w for w in mine if w["ms"] >= MIN_WINDOW_MS]
    refs = [w for w in refs if w["ms"] >= MIN_WINDOW_MS]
    if len(mine) < MIN_PULLS or len(refs) < 4:
        return {}
    both = merge_by_name(mine + refs, names)
    mine, refs = both[:len(mine)], both[len(mine):]
    per_min = lambda w, aid: 60000 * w["casts"].get(aid, 0) / w["ms"]
    med_of = lambda f, ws: median([f(w) for w in ws]) if ws else None
    rows = {"overall": [], "abilities": [], "buffs": [], "dots": []}

    def add(section, row):
        if row:
            rows[section].append(row)
    add("overall", _row("Active time", "active", med_of(lambda w: 100 * w["active_ms"] / w["ms"], mine),
                        [100 * w["active_ms"] / w["ms"] for w in refs], +1, "%"))
    add("overall", _row("Damage per second, all targets", "dps", med_of(lambda w: 1000 * w["damage"] / w["ms"], mine),
                        [1000 * w["damage"] / w["ms"] for w in refs], +1, "", "{:,.0f}"))
    add("overall", _row("Damage per second, bosses", "boss_dps", med_of(lambda w: 1000 * w["boss_damage"] / w["ms"], mine),
                        [1000 * w["boss_damage"] / w["ms"] for w in refs], +1, "", "{:,.0f}"))
    with_energy = [w for w in refs if w.get("energy")]
    if with_energy and any(w.get("energy") for w in mine):
        mine_e = [w for w in mine if w.get("energy")]
        add("overall", _row("Average energy", "energy", med_of(lambda w: w["energy"]["avg"], mine_e),
                            [w["energy"]["avg"] for w in with_energy], 0, ""))
        add("overall", _row("Casts made energy-capped", "capped", med_of(lambda w: 100 * w["energy"]["capped"], mine_e),
                            [100 * w["energy"]["capped"] for w in with_energy], -1, "%"))

    n = len(refs)
    used = {aid for w in refs for aid in w["casts"]} | {aid for w in mine for aid in w["casts"]}
    for aid in used - set(skip):
        users = sum(1 for w in refs if w["casts"].get(aid))
        if users >= TOP_SHARE * n or any(w["casts"].get(aid) for w in mine):
            r = _row(names.get(aid, f"#{aid}"), "cpm", med_of(lambda w: per_min(w, aid), mine), [per_min(w, aid) for w in refs], 0, "/min", "{:.1f}")
            if r and (users >= TOP_SHARE * n or r["mine"] > 0):
                add("abilities", {**r, "ability": aid, "users": users, "of": n})
    for section in ("buffs", "dots"):
        auras = {aid for w in refs for aid in w[section]}
        for aid in auras:
            share = lambda w: 100 * w[section].get(aid, 0) / w["ms"]
            ref_vals = [share(w) for w in refs]
            if sum(1 for v in ref_vals if v > 0) < TOP_SHARE * n or median(ref_vals) < 100 * MIN_UPTIME:
                continue
            r = _row(names.get(aid, f"#{aid}"), section, med_of(share, mine), ref_vals, +1, "%")
            if r:
                add(section, {**r, "ability": aid})
    for section in rows:
        rows[section].sort(key=lambda r: (r["verdict"] not in ("worse", "better", "different"), -abs(r["gap"])))
    findings = [r for sec in rows.values() for r in sec if r["verdict"] in ("worse", "different")]
    findings.sort(key=lambda r: (r["verdict"] != "worse", -abs(r["gap"])))
    return {"pulls": len(mine), "refs": n, "rows": rows, "findings": findings}
