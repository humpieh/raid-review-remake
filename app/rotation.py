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
from typing import Optional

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


def _row(label, kind, mine, ref_vals, direction, unit, fmt="{:.0f}", min_abs: float = 0):
    """One metric: our median vs the references' middle half, with its label. `min_abs`: the smallest
    difference worth a verdict, on top of the usual (e.g. 1 for counts of casts)."""
    s = _spread(ref_vals)
    if mine is None or not s:
        return None
    q1, med, q3 = s
    outside_by = max(q1 - mine, mine - q3, 0)
    if med and (q3 - q1) > TOO_SPREAD * abs(med):
        verdict = "spread"
    elif outside_by < max(min_abs, MIN_GAP_POINTS if unit == "%" else MIN_GAP_SHARE * abs(med or 0)) or outside_by == 0:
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


HORIZON_STEP_MS = 30_000      # horizons rounded down to 30 s: the top players' windows (WCL tables) are refetched only when
                              # it moves a whole step, not each time a 10 s median drifts (that cost ~75 points a time)


def phase_horizon(windows: list[dict]) -> int:
    """How long our raider's pulls typically last in a phase (median, rounded down to HORIZON_STEP_MS): the top
    players are compared over the same first stretch of that phase, so both face the same part of it. 0 when
    fewer than MIN_PULLS pulls reached it — not compared, so nothing is fetched for it."""
    lengths = [w["ms"] for w in windows if w["ms"] >= MIN_WINDOW_MS]
    if len(lengths) < MIN_PULLS:
        return 0
    return max(HORIZON_STEP_MS, int(median(lengths)) // HORIZON_STEP_MS * HORIZON_STEP_MS)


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
    healer = any("healing" in w for w in refs)
    add("overall", None if healer else _row("Damage per second, all targets", "dps", med_of(lambda w: 1000 * w["damage"] / w["ms"], mine),
                        [1000 * w["damage"] / w["ms"] for w in refs], +1, "", "{:,.0f}"))
    add("overall", None if healer else _row("Damage per second, bosses", "boss_dps", med_of(lambda w: 1000 * w["boss_damage"] / w["ms"], mine),
                        [1000 * w["boss_damage"] / w["ms"] for w in refs], +1, "", "{:,.0f}"))
    if any("healing" in w for w in refs):
        add("overall", _row("Healing per second (effective)", "hps", med_of(lambda w: 1000 * w.get("healing", 0) / w["ms"], mine),
                            [1000 * w.get("healing", 0) / w["ms"] for w in refs], +1, "", "{:,.0f}"))
        overheal = lambda w: 100 * w["overheal"] / (w["healing"] + w["overheal"]) if w.get("healing", 0) + w.get("overheal", 0) else None
        add("overall", _row("Overheal", "overheal", med_of(overheal, [w for w in mine if overheal(w) is not None]),
                            [v for v in (overheal(w) for w in refs) if v is not None], -1, "%"))
        with_mana = [w for w in refs if w.get("mana")]
        if with_mana and any(w.get("mana") for w in mine):
            add("overall", _row("Average mana", "mana", med_of(lambda w: w["mana"]["avg_pct"], [w for w in mine if w.get("mana")]),
                                [w["mana"]["avg_pct"] for w in with_mana], 0, "%"))
            add("overall", _row("Mana spent per minute", "mana_spent", med_of(lambda w: w["mana"]["spent_per_min"], [w for w in mine if w.get("mana")]),
                                [w["mana"]["spent_per_min"] for w in with_mana], 0, "", "{:,.0f}"))
    with_energy = [w for w in refs if w.get("energy")]
    if with_energy and any(w.get("energy") for w in mine) and not healer:     # a Resto Druid's energy is only cat form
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


# --- Cooldown windows (owner, 2026-10-24): what they press while their major cooldowns are up vs outside ---

CD_FALLBACK_MS = 10_000       # a cooldown that leaves no aura: the 10 s after the cast


def aura_spans(events: list[dict], keep=lambda e: True) -> dict[int, list[tuple]]:
    """{aura id: [(start, end), ...]} from apply/remove events (united over targets; open at the end:
    up to the last event seen + nothing — callers clip to their window)."""
    open_, spans = {}, {}
    for e in sorted(events, key=lambda e: e["timestamp"]):
        if not keep(e):
            continue
        key = (e.get("abilityGameID"), e.get("targetID"), e.get("targetInstance", 0))
        if e["type"] in ("applybuff", "applydebuff"):
            open_.setdefault(key, e["timestamp"])
        elif e["type"] in ("removebuff", "removedebuff") and key in open_:
            spans.setdefault(key[0], []).append((open_.pop(key), e["timestamp"]))
    for key, t in open_.items():
        spans.setdefault(key[0], []).append((t, float("inf")))
    return spans


def _unite(spans, start, end) -> list[tuple]:
    out = []
    for s, t in sorted((max(s, start), min(t, end)) for s, t in spans):
        if t <= s:
            continue
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], t))
        else:
            out.append((s, t))
    return out


def _inside(t, spans) -> bool:
    return any(s <= t <= e for s, e in spans)


def cd_window_stats(casts: list[dict], auras: dict[int, list[tuple]], cooldowns: dict[int, int], names: dict,
                    window: tuple) -> dict:
    """One pull (or the same stretch of a top player's kill): each major cooldown's windows — while the
    aura it applies is up (same id, else same name: on them or on a boss), else CD_FALLBACK_MS after the
    cast — and, inside any window vs outside: ms, casts per ability, casts made energy-capped; energy when
    each cooldown is pressed (pooling); for each cooldown press, which other cooldowns were already up."""
    start, end = window
    casts = [c for c in casts if start <= c["timestamp"] <= end]
    by_name = {}
    for aid in auras:
        by_name.setdefault(names.get(aid), []).append(aid)
    per_cd = {}
    for aid in cooldowns:
        ids = [aid] if aid in auras else [a for a in by_name.get(names.get(aid), []) if names.get(aid)]
        spans = [x for a in ids for x in auras.get(a, [])]
        if not spans:
            spans = [(c["timestamp"], c["timestamp"] + CD_FALLBACK_MS) for c in casts if c["abilityGameID"] == aid]
        per_cd[aid] = _unite(spans, start, end)
    inside = _unite([x for sp in per_cd.values() for x in sp], start, end)
    in_ms = sum(e - s for s, e in inside)
    energy = lambda c: next(((r["amount"], r["max"]) for r in (c.get("classResources") or []) if r.get("type") == 3 and r.get("max")), None)
    in_casts, out_casts, capped, n_in = {}, {}, 0, 0
    for c in casts:
        side = in_casts if _inside(c["timestamp"], inside) else out_casts
        side[c["abilityGameID"]] = side.get(c["abilityGameID"], 0) + 1
        if side is in_casts:
            n_in += 1
            en = energy(c)
            capped += bool(en and en[0] >= CAPPED_AT * en[1])
    pool, stacked = {}, {}
    for c in casts:
        aid = c["abilityGameID"]
        if aid not in cooldowns:
            continue
        en = energy(c)
        if en:
            pool.setdefault(aid, []).append(en[0])
        up = [o for o in cooldowns if o != aid and _inside(c["timestamp"], per_cd[o])]
        st = stacked.setdefault(aid, {"presses": 0})
        st["presses"] += 1
        for o in up:
            st[o] = st.get(o, 0) + 1
    return {"ms": end - start, "in_ms": in_ms, "in_casts": in_casts, "out_casts": out_casts,
            "capped_in": capped / n_in if n_in else None, "pool": pool, "stacked": stacked}


def cd_window_compare(mine: list[dict], refs: list[dict], cooldowns: dict[int, int], names: dict) -> dict:
    """Their pulls vs the top players: share of time inside a cooldown window; per ability, casts per
    minute inside and outside the windows (different = outside the top players' middle half inside the
    windows); energy when each cooldown is pressed (different — pooling has no fixed right amount);
    casts made energy-capped inside windows (worse if higher); and which cooldowns they stack."""
    mine = [m for m in mine if m["ms"] >= MIN_WINDOW_MS]
    refs = [r for r in refs if r["ms"] >= MIN_WINDOW_MS]
    if len(mine) < MIN_PULLS or len(refs) < 4:
        return {}
    # Same-name abilities once per press (one Mutilate logs a cast per weapon) — as merge_by_name.
    merged = merge_by_name([{**w, "casts": w["in_casts"], "buffs": w["out_casts"], "dots": {}} for w in mine + refs], names)
    both = [{**w, "in_casts": m["casts"], "out_casts": m["buffs"]} for w, m in zip(mine + refs, merged)]
    mine, refs = both[:len(mine)], both[len(mine):]
    med = lambda f, ws: median(v for v in (f(w) for w in ws) if v is not None) if any(f(w) is not None for w in ws) else None
    rate = lambda counts, aid, ms: 60000 * counts.get(aid, 0) / ms if ms > 0 else None
    out = {"share": _row("Time inside a cooldown window", "share", med(lambda w: 100 * w["in_ms"] / w["ms"], mine),
                         [100 * w["in_ms"] / w["ms"] for w in refs], 0, "%"),
           "capped": _row("Casts made energy-capped inside windows", "capped_in", med(lambda w: None if w["capped_in"] is None else 100 * w["capped_in"], mine),
                          [100 * w["capped_in"] for w in refs if w["capped_in"] is not None], -1, "%"),
           "abilities": [], "pool": [], "stacked": []}
    n = len(refs)
    used = {a for w in refs for a in w["in_casts"]} | {a for w in mine for a in w["in_casts"]}
    for aid in used - set(cooldowns):
        if sum(1 for w in refs if w["in_casts"].get(aid)) < TOP_SHARE * n and not any(w["in_casts"].get(aid) for w in mine):
            continue
        inside = _row(names.get(aid, f"#{aid}"), "in", med(lambda w: rate(w["in_casts"], aid, w["in_ms"]), mine),
                      [v for v in (rate(w["in_casts"], aid, w["in_ms"]) for w in refs) if v is not None], 0, "/min", "{:.1f}")
        outside = _row(names.get(aid, f"#{aid}"), "out", med(lambda w: rate(w["out_casts"], aid, w["ms"] - w["in_ms"]), mine),
                       [v for v in (rate(w["out_casts"], aid, w["ms"] - w["in_ms"]) for w in refs) if v is not None], 0, "/min", "{:.1f}")
        if inside and outside:
            # Flag the row when either side is outside the top players' middle half, and say which.
            side = next((x for x in (inside, outside) if x["verdict"] == "different"), None)
            out["abilities"].append({"label": inside["label"], "ability": aid, "inside": inside, "outside": outside,
                                     "verdict": "different" if side else inside["verdict"],
                                     "where": side["kind"] if side else None, "gap": (side or inside)["gap"]})
    out["abilities"].sort(key=lambda r: (r["verdict"] != "different", -abs(r["gap"])))
    for aid in cooldowns:
        p = _row(names.get(aid, f"#{aid}"), "pool", med(lambda w: median(w["pool"][aid]) if w["pool"].get(aid) else None, mine),
                 [median(w["pool"][aid]) for w in refs if w["pool"].get(aid)], 0, "")
        if p:
            out["pool"].append({**p, "ability": aid})
        for other in cooldowns:
            if other == aid:
                continue
            share = lambda w: 100 * w["stacked"][aid].get(other, 0) / w["stacked"][aid]["presses"] if (w["stacked"].get(aid) or {}).get("presses") else None
            vals = [v for v in (share(w) for w in refs) if v is not None]
            if not vals or median(vals) < 30:
                continue             # top players don't usually stack these two
            r = _row(f"{names.get(aid, f'#{aid}')} pressed while {names.get(other, f'#{other}')} is up", "stack",
                     med(share, mine), vals, 0, "%")
            if r:
                out["stacked"].append({**r, "ability": aid, "with": other})
    return out


# --- Healers (owner, 2026-10-24): ramp before the raid's big hits, and the healer basics ---

RAMP_BEFORE_MS = 15_000       # owner's choice: the 15 s before a big hit is the ramp
ANSWER_AFTER_MS = 5_000       # a cooldown up to 5 s after the hit still answers it
RAID_SHARE = 0.7              # a big hit: one boss ability on at least 70% of the raid ...
HIT_WINDOW_MS = 2_000         # ... within 2 s
EVENT_GAP_MS = 10_000         # its hits less than 10 s apart are one event (a burst of Mephitic Thrash)
MAX_EVENT_MS = 40_000         # longer than this = constant raid damage (Necrotic Vapors' pulses), not a moment to ramp for


def mana_stats(casts: list[dict], window: tuple) -> dict:
    """Mana (WCL resource type 0) at each cast in the window: average % of max, and mana spent per
    minute (the casts' cost)."""
    vals = [(r["amount"], r["max"], r.get("cost") or 0) for e in casts if window[0] <= e["timestamp"] <= window[1]
            for r in (e.get("classResources") or []) if r.get("type") == 0 and r.get("max")]
    if not vals:
        return {}
    ms = window[1] - window[0]
    return {"avg_pct": 100 * sum(a / m for a, m, _ in vals) / len(vals), "spent_per_min": 60000 * sum(c for _, _, c in vals) / ms if ms else 0}


def big_raid_hits(taken: list[dict], players: set, start: int, end: int, skip: set = frozenset()) -> list[tuple]:
    """[(ability id, time of its first hit)] — the raid's big hits in a pull: a boss ability landing on at
    least RAID_SHARE of the players within HIT_WINDOW_MS; its hits under EVENT_GAP_MS apart are one event,
    timed at the first; events lasting over MAX_EVENT_MS are constant damage and left out."""
    need = RAID_SHARE * len(players)
    by: dict[int, list] = {}
    for e in taken:
        if e.get("targetID") in players and start <= e["timestamp"] <= end and (e.get("amount", 0) + e.get("absorbed", 0)) > 0:
            by.setdefault(e["abilityGameID"], []).append((e["timestamp"], e["targetID"]))
    out = []
    for aid, xs in by.items():
        if aid in skip:
            continue
        xs.sort()
        clusters, i = [], 0
        while i < len(xs):
            j = i
            while j < len(xs) and xs[j][0] - xs[i][0] <= HIT_WINDOW_MS:
                j += 1
            if len({t for _, t in xs[i:j]}) >= need:
                clusters.append(xs[i][0])
            i = j
        events = []
        for t in clusters:
            if events and t - events[-1][1] < EVENT_GAP_MS:
                events[-1][1] = t
            else:
                events.append([t, t])
        out += [(aid, a) for a, b in events if b - a <= MAX_EVENT_MS]
    return sorted(out, key=lambda x: x[1])


def active_counts(events: list[dict], times: list[int], keep=lambda e: True) -> dict[int, dict[int, int]]:
    """{time: {aura id: how many targets it was on}} at each time (HoTs / shields out)."""
    open_, spans = {}, []
    for e in sorted(events, key=lambda e: e["timestamp"]):
        if not keep(e):
            continue
        key = (e.get("abilityGameID"), e.get("targetID"), e.get("targetInstance", 0))
        if e["type"] == "applybuff":
            open_.setdefault(key, e["timestamp"])
        elif e["type"] == "removebuff" and key in open_:
            spans.append((key[0], open_.pop(key), e["timestamp"]))
    spans += [(k[0], t, float("inf")) for k, t in open_.items()]
    out = {}
    for t in times:
        c: dict[int, int] = {}
        for aid, s, e in spans:
            if s <= t <= e:
                c[aid] = c.get(aid, 0) + 1
        out[t] = c
    return out


def ramp_stats(casts: list[dict], hots_at: dict, cooldowns: dict, hits: list[tuple]) -> list[dict]:
    """Per big hit: the hit's ability, casts per ability in the RAMP_BEFORE_MS before it, HoTs / shields
    out at impact (per aura and in total), cooldowns pressed from RAMP_BEFORE_MS before to ANSWER_AFTER_MS
    after, and mana (% of max) at impact."""
    out = []
    for aid, t in hits:
        before: dict[int, int] = {}
        for c in casts:
            if t - RAMP_BEFORE_MS <= c["timestamp"] < t:
                before[c["abilityGameID"]] = before.get(c["abilityGameID"], 0) + 1
        cds = sorted({c["abilityGameID"] for c in casts if c["abilityGameID"] in cooldowns
                      and t - RAMP_BEFORE_MS <= c["timestamp"] <= t + ANSWER_AFTER_MS})
        prior = [c for c in casts if c["timestamp"] <= t]
        mana = next(((100 * r["amount"] / r["max"]) for c in reversed(prior) for r in (c.get("classResources") or [])
                     if r.get("type") == 0 and r.get("max")), None)
        out.append({"hit": aid, "casts": before, "hots": hots_at.get(t, {}), "cds": cds, "mana": mana})
    return out


def ramp_compare(mine: list[dict], refs: list[list[dict]], names: dict, cooldowns: dict) -> list[dict]:
    """Per big-hit ability (in at least MIN_PULLS of their hits and 4 top players' kills): HoTs/shields
    out at impact (total — more ready is better; and the main auras), casts in the ramp (different),
    how often each cooldown is used for it (different), mana at impact (different)."""
    out = []
    hits = {h["hit"] for h in mine}
    for aid in hits:
        me = [h for h in mine if h["hit"] == aid]
        per_ref = [[h for h in r if h["hit"] == aid] for r in refs]
        per_ref = [r for r in per_ref if r]
        if len(me) < MIN_PULLS or len(per_ref) < 4:
            continue
        ref_med = lambda f: [median(f(h) for h in r) for r in per_ref]      # one value per top player
        rows = []
        r = _row("HoTs / shields out at impact", "hots", median(sum(h["hots"].values()) for h in me),
                 ref_med(lambda h: sum(h["hots"].values())), +1, "", "{:.0f}", min_abs=1)
        if r:
            rows.append(r)
        auras = {a for rr in per_ref for h in rr for a in h["hots"]}
        for a in auras:
            r = _row(f"{names.get(a, f'#{a}')} out at impact", "aura", median(h["hots"].get(a, 0) for h in me),
                     ref_med(lambda h: h["hots"].get(a, 0)), +1, "", "{:.0f}", min_abs=1)
            if r and r["median"] >= 1:
                rows.append({**r, "ability": a})
        used = {c for rr in per_ref for h in rr for c in h["casts"]}
        for c in used:
            r = _row(f"{names.get(c, f'#{c}')} cast in the 15 s before", "ramp_cast", median(h["casts"].get(c, 0) for h in me),
                     ref_med(lambda h: h["casts"].get(c, 0)), 0, "", "{:.1f}", min_abs=1)
            if r and r["median"] >= 0.5:
                rows.append({**r, "ability": c})
        for cd in cooldowns:
            share = lambda hs: 100 * sum(1 for h in hs if cd in h["cds"]) / len(hs)
            vals = [share(rr) for rr in per_ref]
            if median(vals) < 20 and share(me) < 20:
                continue
            r = _row(f"{names.get(cd, f'#{cd}')} used for it", "ramp_cd", share(me), vals, 0, "%")
            if r:
                rows.append({**r, "ability": cd})
        mana_me = [h["mana"] for h in me if h["mana"] is not None]
        mana_ref = [median(h["mana"] for h in rr if h["mana"] is not None) for rr in per_ref if any(h["mana"] is not None for h in rr)]
        r = _row("Mana at impact", "mana", median(mana_me) if mana_me else None, mana_ref, 0, "%")
        if r:
            rows.append(r)
        rows.sort(key=lambda x: (x["kind"] != "hots", x["verdict"] not in ("worse", "better", "different"), -abs(x["gap"])))
        out.append({"hit": aid, "label": names.get(aid, f"#{aid}"), "mine_hits": len(me), "refs": len(per_ref), "rows": rows})
    out.sort(key=lambda x: -x["mine_hits"])
    return out


# --- DoT drops (owner, 2026-10-24): *when* a DoT falls off the boss, vs the top players ---

DOT_GAP_MS = 3_000            # owner's choice: a DoT down at least 3 s is a drop (shorter = a refresh blip)
DOT_BIN_MS = 5_000            # the timeline is read in 5 s steps
DOT_MORE_SHARE = 0.3          # a drop is shown where it's down in at least 30% more of their pulls than of the top kills ...
DOT_TOP_DOWN = 0.25           # ... and in at most 25% of the top kills (owner: only where the top players keep it up)
DOT_PRESENT_MS = 20_000       # a boss unit = DoTed in the pull's first 20 s (WCL types adds like Gore Rattle as Boss too)
REFRESH_BEFORE_MS = 15_000    # the top players' refresh: their last cast of it in the 15 s before the drop


def dot_gaps(debuffs: list[dict], casts: list[dict], units: dict[int, tuple], window: tuple) -> dict:
    """One pull (or the same stretch of a top player's kill): for each DoT on each boss unit, the stretches it
    was down at least DOT_GAP_MS after it was first applied, and the casts of the same ability — all in ms from
    the window's start. units = {actor id: (game id, name)}: a boss is matched across logs by its game id; only
    units they DoT in the first DOT_PRESENT_MS count (bosses there from the pull, not adds that spawn later).
    Returns {"ms": window length, "dots": {"<aura>:<game id>": {"gaps": [(s, e)], "casts": [t]}}, "names": {game id: name}}."""
    start, end = window
    first = {}
    for e in debuffs:
        if e.get("targetID") in units and e["type"] == "applydebuff":
            first[e["targetID"]] = min(first.get(e["targetID"], e["timestamp"]), e["timestamp"])
    units = {tid: u for tid, u in units.items() if tid in first and first[tid] - start <= DOT_PRESENT_MS}
    by_unit: dict = {}
    open_ = {}
    for e in sorted(debuffs, key=lambda e: e["timestamp"]):
        tid = e.get("targetID")
        if tid not in units:
            continue
        key = (e.get("abilityGameID"), tid, e.get("targetInstance", 0))
        if e["type"] == "applydebuff":
            open_.setdefault(key, e["timestamp"])
        elif e["type"] == "removedebuff" and key in open_:
            by_unit.setdefault((key[0], units[tid][0]), []).append((open_.pop(key), e["timestamp"]))
    for key, t in open_.items():
        by_unit.setdefault((key[0], units[key[1]][0]), []).append((t, end))
    cast_at = {}
    for c in casts:
        if start <= c["timestamp"] <= end:
            cast_at.setdefault(c["abilityGameID"], []).append(c["timestamp"] - start)
    dots = {}
    for (aid, gid), ss in by_unit.items():
        up = _unite(ss, start, end)
        if not up:
            continue
        gaps = [(a[1] - start, b[0] - start) for a, b in zip(up, up[1:]) if b[0] - a[1] >= DOT_GAP_MS]
        if end - up[-1][1] >= DOT_GAP_MS:
            gaps.append((up[-1][1] - start, end - start))
        dots[f"{aid}:{gid}"] = {"gaps": gaps, "casts": cast_at.get(aid, [])}
    return {"ms": end - start, "dots": dots, "names": {str(gid): name for gid, name in units.values()}}


def _down_at(w: dict, key: str, t: int) -> Optional[tuple]:
    """The drop covering moment t in this window, if any."""
    return next((g for g in (w["dots"].get(key) or {}).get("gaps", []) if g[0] <= t < g[1]), None)


def dot_drop_compare(mine: list[dict], refs: list[dict], names: dict, skip: set = frozenset()) -> list[dict]:
    """Where their DoTs are down that the top players' aren't: per DoT the top players keep on a boss unit
    (TOP_SHARE of them; `skip`: major cooldowns like Kingsbane, which drop by design), each 5 s step of the
    timeline where it's down in at most DOT_TOP_DOWN of the kills and DOT_MORE_SHARE more of their pulls (that
    lasted that long); neighbouring steps are one drop. Each drop: when it typically
    falls off and comes back (medians), in how many pulls, and when the top players refresh it before then."""
    if len(mine) < MIN_PULLS or len(refs) < 4:
        return []
    n = len(refs)
    units = {gid: nm for w in mine + refs for gid, nm in (w.get("names") or {}).items()}
    out = []
    keys = {k for w in refs for k in w["dots"]}
    for key in keys:
        if int(key.split(":")[0]) in skip or sum(1 for w in refs if key in w["dots"]) < TOP_SHARE * n:
            continue
        horizon = max(w["ms"] for w in mine)
        steps = []
        for t in range(0, horizon, DOT_BIN_MS):
            mid = t + DOT_BIN_MS // 2
            me = [w for w in mine if w["ms"] >= t + DOT_BIN_MS and key in w["dots"]]
            top = [w for w in refs if w["ms"] >= t + DOT_BIN_MS]
            if len(me) < MIN_PULLS or len(top) < 4:
                continue
            share = lambda ws: sum(1 for w in ws if _down_at(w, key, mid)) / len(ws)
            if share(top) <= DOT_TOP_DOWN and share(me) - share(top) >= DOT_MORE_SHARE:
                steps.append(t)
        drops = []
        for t in steps:
            if drops and t == drops[-1][1]:
                drops[-1][1] = t + DOT_BIN_MS
            else:
                drops.append([t, t + DOT_BIN_MS])
        aid, gid = (int(x) for x in key.split(":"))
        rows = []
        for s, e in drops:
            hit = lambda w: next((g for g in (w["dots"].get(key) or {}).get("gaps", []) if g[0] < e and g[1] > s), None)
            reached = lambda ws: [w for w in ws if w["ms"] >= s + DOT_BIN_MS and key in w["dots"]]
            mine_gaps = [g for g in (hit(w) for w in reached(mine)) if g]
            top_in = reached(refs)
            top_gaps = [g for g in (hit(w) for w in top_in) if g]
            if not mine_gaps:
                continue
            drop_at = median(g[0] for g in mine_gaps)
            refresh = [max(c for c in w["dots"][key]["casts"] if drop_at - REFRESH_BEFORE_MS <= c <= drop_at)
                       for w in top_in if any(drop_at - REFRESH_BEFORE_MS <= c <= drop_at for c in w["dots"][key]["casts"])]
            rows.append({"drop_s": round(drop_at / 1000), "back_s": round(median(g[1] for g in mine_gaps) / 1000),
                         "mine": len(mine_gaps), "of": len(reached(mine)), "top": len(top_gaps), "top_of": len(top_in),
                         "refresh": {"low": round(min(refresh) / 1000), "high": round(max(refresh) / 1000),
                                     "median": round(median(refresh) / 1000), "n": len(refresh)} if refresh else None})
        if rows:
            out.append({"ability": aid, "label": names.get(aid, f"#{aid}"), "target": units.get(str(gid), f"#{gid}"), "drops": rows})
    out.sort(key=lambda d: -max(r["mine"] / r["of"] for r in d["drops"]))
    return out


# --- Tanks (owner, 2026-11-02): active mitigation up while tanking ---

TANK_SWING_MS = 3_000         # an enemy melee swing on them (hit, dodge, parry...) = tanking for the next 3 s
MIN_TANK_MS = 10_000          # a pull with less tanking than this isn't judged on AM uptime
# The buff that *is* each tank spec's active mitigation (their own buff on themselves): {buff id: (name,
# casts that give it)}. The casts matter because a buff kept up from before the pull logs no event at all when
# it's extended (Shield of the Righteous: 130 casts, 0 buff events in a top kill) — see am_stats.
ACTIVE_MITIGATION = {
    ("Paladin", "Protection"): {132403: ("Shield of the Righteous", (53600,))},
    ("Death Knight", "Blood"): {195181: ("Bone Shield", (195182, 195292))},          # Marrowrend, Death's Caress
    ("Druid", "Guardian"): {192081: ("Ironfur", (192081,))},
    ("Warrior", "Protection"): {132404: ("Shield Block", (2565,)), 190456: ("Ignore Pain", (190456,))},
    ("Monk", "Brewmaster"): {215479: ("Shuffle", (121253, 205523))},                # Keg Smash, Blackout Kick
    ("Demon Hunter", "Vengeance"): {203819: ("Demon Spikes", (203720,))},
}


def buff_spans(events: list[dict], window: tuple, keep=lambda e: True) -> dict[int, list[tuple]]:
    """{aura id: united spans up inside window} — like intervals_up (an aura already up at the pull, seen
    only by its refresh / stack / remove, counts from the window's start), but the spans themselves."""
    start, end = window
    open_, spans = {}, {}
    for e in sorted(events, key=lambda e: e["timestamp"]):
        if not keep(e):
            continue
        key, t = (e.get("abilityGameID"), e.get("targetID"), e.get("targetInstance", 0)), e["timestamp"]
        if e["type"] in ("applybuff", "applydebuff"):
            open_.setdefault(key, t)
        elif e["type"] in ("removebuff", "removedebuff"):
            spans.setdefault(key[0], []).append((open_.pop(key, start), t))
        elif e["type"] in ("refreshbuff", "refreshdebuff", "applybuffstack", "applydebuffstack", "removebuffstack") and key not in open_:
            open_[key] = start
    for key, s in open_.items():
        spans.setdefault(key[0], []).append((s, end))
    return {aid: _unite(ss, start, end) for aid, ss in spans.items()}


def tanking_spans(melee: list[dict], window: tuple) -> list[tuple]:
    """When they were tanking: each enemy melee swing on them (any outcome) covers the next TANK_SWING_MS."""
    return _unite([(e["timestamp"], e["timestamp"] + TANK_SWING_MS) for e in melee if e.get("type") == "damage"], *window)


def _overlap(a: list[tuple], b: list[tuple]) -> int:
    """Ms covered by both lists of united spans."""
    total, i, j = 0, 0, 0
    while i < len(a) and j < len(b):
        s, e = max(a[i][0], b[j][0]), min(a[i][1], b[j][1])
        total += max(0, e - s)
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return total


def am_stats(buffs: list[dict], casts: list[dict], actor: int, melee: list[dict], window: tuple, am: dict) -> dict:
    """One pull (or the same stretch of a top tank's kill): ms tanking, and per AM buff the ms it was up while
    tanking. am = {buff id: (name, cast ids)}. A buff with no event in the whole fight although they cast what
    gives it was never applied nor removed: up from before the pull to the end."""
    tank = tanking_spans(melee, window)
    mine = lambda b: b.get("targetID") == actor and b.get("sourceID") == actor
    up = buff_spans(buffs, window, keep=mine)
    seen = {b.get("abilityGameID") for b in buffs if mine(b)}
    cast = {c["abilityGameID"] for c in casts}
    for aid, (_, gives) in am.items():
        if aid not in seen and cast & set(gives):
            up[aid] = [window]
    am_ids = am
    return {"ms": window[1] - window[0], "tank_ms": sum(e - s for s, e in tank),
            "up": {aid: _overlap(tank, up.get(aid, [])) for aid in am_ids}}


def am_compare(mine: list[dict], refs: list[dict], names: dict) -> dict:
    """Their pulls vs the top tanks: share of the pull spent tanking (no right amount: tank assignments
    differ) and each AM buff's uptime while tanking (better = higher). Pulls tanking < MIN_TANK_MS aren't judged;
    when fewer than MIN_PULLS are left, only {"too_little": their median seconds tanking} (the top tanks permitting)."""
    all_mine = mine
    mine = [m for m in mine if m["tank_ms"] >= MIN_TANK_MS]
    refs = [r for r in refs if r["tank_ms"] >= MIN_TANK_MS]
    if len(refs) < 4 or not all_mine:
        return {}
    if len(mine) < MIN_PULLS:
        return {"too_little": round(median(m["tank_ms"] for m in all_mine) / 1000), "of": len(all_mine)}
    share = lambda w: 100 * w["tank_ms"] / w["ms"]
    tanking = _row("Time tanking (share of the pull)", "tanking", median(share(w) for w in mine), [share(w) for w in refs], 0, "%")
    if tanking:
        tanking["verdict"] = "info"         # context, not a verdict: who tanks what is the raid's plan
    rows = [tanking]
    for aid in sorted({a for w in refs for a in w["up"]}):
        up = lambda w: 100 * w["up"].get(int(aid), w["up"].get(str(aid), 0)) / w["tank_ms"]
        r = _row(f"{names.get(int(aid), f'#{aid}')} up while tanking", "am", median(up(w) for w in mine), [up(w) for w in refs], +1, "%")
        if r:
            rows.append({**r, "ability": int(aid)})
    return {"pulls": len(mine), "refs": len(refs), "rows": [r for r in rows if r]}
