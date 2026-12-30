import json as _json
from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import case, func
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.death_limit import DEFAULT_DEATH_LIMIT, counted_casts, counted_deaths, death_limit, trigger_counts
from app.templating import templates
from app.dependencies import flash, pop_flash
from app.mechanics import (BOSS_MECHANICS, boss_order_key, counted_events, death_ability_ids, find_mechanic, marked_deaths,
                           hit_clusters, same_mistake)
from app.models import (CastEvent, Death, Fight, FightPlayer, KillParse, MechanicEvent, Raider, RaiderNote, RaiderStatus,
                        Report, Tier, WipeBlame, ImproveAnalysis, ImprovePullStats)

router = APIRouter()


def _deep_link(report_code: str, wcl_fight_id: int, time_ms: int, window: int = 5000) -> str:
    start = max(0, time_ms - window)
    end = time_ms + window
    return f"https://www.warcraftlogs.com/reports/{report_code}#fight={wcl_fight_id}&start={start}&end={end}"


def _tier_data(tier: Optional[Tier]) -> Optional[dict]:
    """A tier as plain data: what the filter bar lists and the JSON endpoints send."""
    return {"id": tier.id, "name": tier.name, "is_current": bool(tier.is_current)} if tier else None


def _raid_night(report_date: Optional[datetime]) -> Optional[date]:
    """The night a pull belongs to: a report's date without its time (a date, which is YYYY-MM-DD as JSON)."""
    return report_date.date() if isinstance(report_date, datetime) else report_date


def raider_context(db: Session, raider_id: int, tier_id: Optional[int] = None,
                   limit: int = DEFAULT_DEATH_LIMIT) -> Optional[dict]:
    """What the raider page shows, every tab, as plain data: the page's template (raider.html) and
    GET /api/raiders/{raider_id} read this same dict. None: no raider has that id.

    `db` is the page's session (get_db): it holds the guild the visitor picked and sees one difficulty
    only (app/difficulty.py). `limit` is the wipe limit (app/death_limit.py)."""
    raider = db.query(Raider).filter(Raider.id == raider_id).first()
    if not raider:
        return None

    all_tiers = db.query(Tier).order_by(Tier.id).all()
    current_tier = (
        db.query(Tier).filter(Tier.id == tier_id).first()
        if tier_id else db.query(Tier).filter(Tier.is_current == True).first()
    )

    # All distinct raid nights for this tier (dropdown options)
    raid_nights: list[str] = []
    if current_tier:
        night_rows = (
            db.query(func.date(Report.report_date).label("night"))
            .filter(Report.tier_id == current_tier.id)
            .distinct()
            .order_by(func.date(Report.report_date).desc())
            .all()
        )
        raid_nights = [str(r.night) for r in night_rows]

    # --- Boss summary table (bulk queries — replaces per-boss N+1 loop) ---
    boss_summary: list[dict] = []
    if current_tier:
        # Pulls this raider was actually in, per boss and per boss+night (from fight_players).
        played_rows = (
            db.query(Fight.boss_name, func.date(Report.report_date).label("night"), func.count(Fight.id),
                     func.sum(case((Fight.is_kill == False, 1), else_=0)))
            .join(FightPlayer, FightPlayer.fight_id == Fight.id)
            .join(Report, Fight.report_id == Report.id)
            .filter(Report.tier_id == current_tier.id, FightPlayer.raider_id == raider_id)
            .group_by(Fight.boss_name, func.date(Report.report_date))
            .all()
        )
        pulls_by_boss: dict[str, int] = {}
        pulls_by_boss_night: dict[str, dict[str, int]] = {}
        wipes_by_boss: dict[str, int] = {}             # deaths/pull divides by wipe pulls
        wipes_by_boss_night: dict[str, dict[str, int]] = {}
        for bn, night, cnt, wipes in played_rows:
            pulls_by_boss[bn] = pulls_by_boss.get(bn, 0) + cnt
            pulls_by_boss_night.setdefault(bn, {})[str(night)] = cnt
            wipes_by_boss[bn] = wipes_by_boss.get(bn, 0) + (wipes or 0)
            wipes_by_boss_night.setdefault(bn, {})[str(night)] = wipes or 0

        # Raider deaths per boss, and per boss+night (for client-side night filtering)
        boss_death_rows = (
            db.query(
                Fight.boss_name,
                func.date(Report.report_date).label("night"),
                func.count(Death.id).label("deaths"),
            )
            .join(Death, Death.fight_id == Fight.id)
            .join(Report, Fight.report_id == Report.id)
            .filter(
                Report.tier_id == current_tier.id,
                Death.raider_id == raider_id,
                counted_deaths(limit),
                Fight.is_kill == False,   # same rule as the dashboard: wipes only
            )
            .group_by(Fight.boss_name, func.date(Report.report_date))
            .all()
        )
        deaths_by_boss: dict[str, int] = {}
        deaths_by_boss_night: dict[str, dict[str, int]] = {}
        for bn, night, cnt in boss_death_rows:
            deaths_by_boss[bn] = deaths_by_boss.get(bn, 0) + cnt
            deaths_by_boss_night.setdefault(bn, {})[str(night)] = cnt

        # Raid average deaths per wipe pull per boss (all active raiders) — the yardstick
        # for this raider's own rate.
        raid_deaths = dict(
            db.query(Fight.boss_name, func.count(Death.id)).join(Death, Death.fight_id == Fight.id)
            .join(Report, Fight.report_id == Report.id)
            .filter(Report.tier_id == current_tier.id, counted_deaths(limit), Fight.is_kill == False)
            .group_by(Fight.boss_name).all())
        raid_wipe_pulls = dict(
            db.query(Fight.boss_name, func.count(FightPlayer.id)).join(FightPlayer, FightPlayer.fight_id == Fight.id)
            .join(Report, Fight.report_id == Report.id)
            .filter(Report.tier_id == current_tier.id, Fight.is_kill == False)
            .group_by(Fight.boss_name).all())

        # Pulls lost to a wipe trigger this raider caused (verified causes only), per boss and night.
        caused_by_boss: dict[str, int] = {}
        caused_by_boss_night: dict[str, dict[str, int]] = {}
        for bn, night, cnt in (
            db.query(Fight.boss_name, func.date(Report.report_date), func.count(Fight.id))
            .join(WipeBlame, WipeBlame.fight_id == Fight.id).join(Report, Fight.report_id == Report.id)
            .filter(Report.tier_id == current_tier.id, WipeBlame.raider_id == raider_id, trigger_counts(limit))
            .group_by(Fight.boss_name, func.date(Report.report_date)).all()
        ):
            caused_by_boss[bn] = caused_by_boss.get(bn, 0) + cnt
            caused_by_boss_night.setdefault(bn, {})[str(night)] = cnt

        # Only bosses they pulled; nights = the nights they were in it.
        for bn in sorted(pulls_by_boss, key=boss_order_key):
            boss_summary.append({
                "boss_name": bn,
                "pulls": pulls_by_boss[bn],
                "night_pulls": pulls_by_boss_night[bn],
                "wipes": wipes_by_boss[bn],
                "night_wipes": wipes_by_boss_night[bn],
                "raid_rate": (raid_deaths.get(bn, 0) / raid_wipe_pulls[bn]) if raid_wipe_pulls.get(bn) else 0,
                "deaths": deaths_by_boss.get(bn, 0),
                "night_deaths": deaths_by_boss_night.get(bn, {}),
                "caused": caused_by_boss.get(bn, 0),
                "night_caused": caused_by_boss_night.get(bn, {}),
                "nights": sorted(pulls_by_boss_night[bn], reverse=True),
            })

    # --- Parses tab: their Warcraft Logs parse on each Mythic kill, per boss, oldest first ---
    parse_rows: list[dict] = []
    if current_tier:
        by_boss: dict[str, list[dict]] = {}
        for kp, boss, night, code, wcl_fid in (
            db.query(KillParse, Fight.boss_name, func.date(Report.report_date), Report.wcl_code, Fight.wcl_fight_id)
            .join(Fight, KillParse.fight_id == Fight.id).join(Report, Fight.report_id == Report.id)
            .filter(Report.tier_id == current_tier.id, KillParse.raider_id == raider_id)
            .order_by(Report.report_date, Fight.start_time_ms).all()
        ):
            by_boss.setdefault(boss, []).append({
                "parse": kp.parse_pct, "ilvl_parse": kp.ilvl_parse_pct, "amount": kp.amount, "metric": kp.metric,
                "spec": kp.spec, "night": str(night),
                "link": f"https://www.warcraftlogs.com/reports/{code}#fight={wcl_fid}&type={'healing' if kp.metric == 'hps' else 'damage-done'}",
            })
        if by_boss:     # every boss they pulled; one without a kill shows "no kill"
            parse_rows = [{"boss_name": b["boss_name"], "nights": b["nights"], "kills": by_boss.get(b["boss_name"], [])}
                          for b in boss_summary]

    # --- Death timeline ---
    death_timeline: list[dict] = []
    if current_tier:
        deaths = (
            db.query(Death)
            .options(joinedload(Death.fight).joinedload(Fight.report))
            .join(Fight)
            .join(Report)
            .filter(Report.tier_id == current_tier.id, Death.raider_id == raider_id, counted_deaths(limit))
            .order_by(Report.report_date, Fight.start_time_ms, Death.time_ms)
            .all()
        )

        raw_casts = (
            db.query(CastEvent.fight_id, CastEvent.ability_name, CastEvent.time_ms)
            .join(Fight, CastEvent.fight_id == Fight.id)
            .join(Report, Fight.report_id == Report.id)
            .filter(
                Report.tier_id == current_tier.id,
                CastEvent.raider_id == raider_id,
                CastEvent.event_type == "defensive_cd",
                counted_casts(limit),
            )
            .all()
        )
        casts_by_fight: dict[int, list[tuple]] = {}
        for fight_id, ability_name, time_ms in raw_casts:
            casts_by_fight.setdefault(fight_id, []).append((ability_name, time_ms))

        _SURVIVAL_WINDOW_MS = 30_000

        for d in deaths:
            fight = d.fight
            report = fight.report
            pre_death_casts = [
                (aname, (cast_ms - d.time_ms) / 1000)
                for aname, cast_ms in casts_by_fight.get(fight.id, [])
                if d.time_ms - _SURVIVAL_WINDOW_MS <= cast_ms <= d.time_ms
            ]
            pre_death_casts.sort(key=lambda x: x[1], reverse=True)
            last_hits = None
            if d.last_hits:
                try:
                    last_hits = _json.loads(d.last_hits)
                except Exception:
                    pass

            death_timeline.append({
                "date": _raid_night(report.report_date),
                "boss": fight.boss_name,
                "pull": fight.pull_number,
                "is_kill": fight.is_kill,
                "ability": d.ability_name,
                "ability_id": d.ability_id,
                "last_hits": last_hits,
                "link": _deep_link(d.report_code, fight.wcl_fight_id, d.time_ms),
                "survival_abilities": pre_death_casts,
            })

    # --- Mechanics timeline: one row per hit (same counting rules as the Mechanics page) ---
    mechanic_timeline: list[dict] = []
    if current_tier:
        # The pulls they were in, and the same counted events as the Mechanics page (counted_events).
        theirs = (db.query(FightPlayer.fight_id).filter(FightPlayer.raider_id == raider_id)
                  .union(db.query(MechanicEvent.fight_id).filter(MechanicEvent.raider_id == raider_id)))
        pull_info = {f.id: (f, rp) for f, rp in (
            db.query(Fight, Report).join(Report, Fight.report_id == Report.id)
            .filter(Report.tier_id == current_tier.id, Fight.id.in_(theirs)).all())}
        # Role they played in each pull (falls back to their main role).
        pull_role = dict(db.query(FightPlayer.fight_id, FightPlayer.role)
                         .filter(FightPlayer.fight_id.in_(pull_info), FightPlayer.raider_id == raider_id).all()) if pull_info else {}
        groups: dict[tuple, list] = {}
        for e in counted_events(db, pull_info, raider_id, limit):
            groups.setdefault((e.fight_id, e.mechanic), []).append(e)
        judged = lambda m, fight_id, evs: any(e.blamed for e in evs) or (pull_role.get(fight_id) or raider.role) not in m.exclude_roles
        for (fight_id, key), evs in groups.items():
            f, rp = pull_info[fight_id]
            mechanic = find_mechanic(f.boss_name, key)
            if not mechanic or not judged(mechanic, fight_id, evs):
                continue
            # `same_as`: a hit also counted in another column shows in both, but totals count it once.
            other = mechanic.same_as and find_mechanic(f.boss_name, mechanic.same_as[0])
            other_evs = groups.get((fight_id, other.key), []) if other else []
            others = ([e for e in other_evs if e.ability_id == mechanic.same_as[1]]
                      if other and judged(other, fight_id, other_evs) else [])
            copied: set[int] = set()   # the other column's events already left out through an earlier hit
            for hit in hit_clusters([(e.time_ms, e) for e in evs], mechanic.application_gap_ms):
                copies = [e for e in others if same_mistake([t for t, _ in hit], [e.time_ms])]
                # Each of the other column's events is one copy: its damage is left out once, however many
                # of these hits are the same mistake as it.
                fresh = [e for e in copies if id(e) not in copied]
                copied.update(id(e) for e in fresh)
                start_ms = hit[0][0]
                amounts = [e.amount for _, e in hit if e.amount is not None]
                offset = max(0, (start_ms - (f.start_time_ms or 0)) // 1000)
                mechanic_timeline.append({
                    "date": _raid_night(rp.report_date),
                    "boss": f.boss_name,
                    "pull": f.pull_number,
                    "key": key,
                    "mechanic": mechanic.label,
                    "note": mechanic.note,
                    "ability_id": hit[0][1].ability_id,
                    "at": f"{offset // 60}:{offset % 60:02d}",
                    "damage": sum(amounts) if amounts else None,
                    # One hit can be several records at the same instant: show "collided with ..." first.
                    "detail": next((e.detail for _, e in hit if e.detail and e.detail.startswith("collided")),
                                   next((e.detail for _, e in hit if e.detail), None)),
                    "link": _deep_link(rp.wcl_code, f.wcl_fight_id, start_ms),
                    # Also in the other column: totals skip the hit and its copy's damage there.
                    "twice": bool(copies), "copy_damage": sum(e.amount or 0 for e in fresh),
                    "_sort": (str(rp.report_date or ""), f.start_time_ms or 0, start_ms),
                })

        # "death" mechanics: this raider's deaths whose killing blow was the ability.
        death_mechs = {aid: (boss, m) for boss, ms in BOSS_MECHANICS.items() for m in ms for aid in death_ability_ids(m)}
        if death_mechs:
            mech_deaths = (
                db.query(Death, Fight, Report)
                .join(Fight, Death.fight_id == Fight.id).join(Report, Fight.report_id == Report.id)
                .filter(Report.tier_id == current_tier.id, Death.raider_id == raider_id,
                        counted_deaths(limit), Death.ability_id.in_(death_mechs))
                .all()
            )
            death_roles = dict(db.query(FightPlayer.fight_id, FightPlayer.role).filter(
                FightPlayer.raider_id == raider_id, FightPlayer.fight_id.in_({f.id for _, f, _ in mech_deaths})).all())
            taken = [row for row in mech_deaths
                     if row[1].boss_name == death_mechs[row[0].ability_id][0]
                     and (death_roles.get(row[1].id) or raider.role) not in death_mechs[row[0].ability_id][1].exclude_roles]
            marked = marked_deaths(db, [(f.id, d.raider_id, d.time_ms or 0, death_mechs[d.ability_id][1])
                                        for d, f, _ in taken])
            for (d, f, rp), in_time in zip(taken, marked):
                boss, mechanic = death_mechs[d.ability_id]
                if not in_time:
                    continue
                offset = max(0, (d.time_ms - (f.start_time_ms or 0)) // 1000)
                mechanic_timeline.append({
                    "date": _raid_night(rp.report_date), "boss": f.boss_name, "pull": f.pull_number,
                    "key": mechanic.key, "mechanic": mechanic.label, "note": mechanic.note,
                    "ability_id": d.ability_id, "at": f"{offset // 60}:{offset % 60:02d}",
                    "ticks": 1, "damage": None, "detail": None,
                    "link": _deep_link(d.report_code, f.wcl_fight_id, d.time_ms),
                    "_sort": (str(rp.report_date or ""), f.start_time_ms or 0, d.time_ms),
                })
        mechanic_timeline.sort(key=lambda m: m["_sort"])
    for hit in mechanic_timeline:
        hit.pop("_sort", None)     # only ever the sort key above

    # Grouped per (boss, mechanic) for the tab's summary rows; boss/mechanic order as
    # in app/mechanics.py. Each group's hits stay chronological for the drill-down.
    mechanic_groups: list[dict] = []
    by_group: dict[tuple, dict] = {}
    for hit in mechanic_timeline:
        g = by_group.get((hit["boss"], hit["key"]))
        if g is None:
            g = by_group[(hit["boss"], hit["key"])] = {
                "boss": hit["boss"], "key": hit["key"], "mechanic": hit["mechanic"], "note": hit["note"],
                "ability_id": hit["ability_id"], "hits": [],
            }
            mechanic_groups.append(g)
        g["hits"].append(hit)
    mech_rank = {(b, m.key): i for b, ms in BOSS_MECHANICS.items() for i, m in enumerate(ms)}
    mechanic_groups.sort(key=lambda g: (boss_order_key(g["boss"]), mech_rank.get((g["boss"], g["key"]), 99)))
    for g in mechanic_groups:
        g["damage"] = sum(h["damage"] or 0 for h in g["hits"])

    # --- Trend: per raid night (pulls, deaths per wipe pull, mechanic hits/damage per pull) ---
    night_trend: list[dict] = []
    if current_tier:
        per_night: dict[str, dict] = {}
        for night, pulls, wipes in (
            db.query(func.date(Report.report_date), func.count(Fight.id), func.sum(case((Fight.is_kill == False, 1), else_=0)))
            .join(FightPlayer, FightPlayer.fight_id == Fight.id).join(Report, Fight.report_id == Report.id)
            .filter(Report.tier_id == current_tier.id, FightPlayer.raider_id == raider_id)
            .group_by(func.date(Report.report_date)).all()
        ):
            per_night[str(night)] = {"night": str(night), "pulls": pulls, "wipes": wipes or 0,
                                     "deaths": 0, "hits": 0, "damage": 0}
        for night, cnt in (
            db.query(func.date(Report.report_date), func.count(Death.id)).join(Fight, Death.fight_id == Fight.id)
            .join(Report, Fight.report_id == Report.id)
            .filter(Report.tier_id == current_tier.id, Death.raider_id == raider_id,
                    counted_deaths(limit), Fight.is_kill == False)
            .group_by(func.date(Report.report_date)).all()
        ):
            if str(night) in per_night:
                per_night[str(night)]["deaths"] = cnt
        for hit in mechanic_timeline:
            n = hit["date"].strftime("%Y-%m-%d") if hit["date"] else None
            if n in per_night:
                per_night[n]["hits"] += 0 if hit.get("twice") else 1
                per_night[n]["damage"] += (hit["damage"] or 0) - hit.get("copy_damage", 0)
        for n in sorted(per_night):
            row = per_night[n]
            row["death_rate"] = row["deaths"] / row["wipes"] if row["wipes"] else None
            row["hit_rate"] = row["hits"] / row["pulls"] if row["pulls"] else None
            row["damage_rate"] = row["damage"] / row["pulls"] if row["pulls"] else None
            night_trend.append(row)
        top_rate = max((r["death_rate"] or 0 for r in night_trend), default=0) or 1
        for row in night_trend:
            row["bar"] = (row["death_rate"] or 0) / top_rate

    # --- Header stats (whole tier) ---
    header = None
    if current_tier:
        tier_q = lambda q: q.join(Report, Fight.report_id == Report.id).filter(Report.tier_id == current_tier.id)
        my_pulls, my_wipes = tier_q(db.query(func.count(FightPlayer.id), func.sum(case((Fight.is_kill == False, 1), else_=0)))
                                    .join(Fight, FightPlayer.fight_id == Fight.id)
                                    .filter(FightPlayer.raider_id == raider_id)).one()
        my_deaths = tier_q(db.query(func.count(Death.id)).join(Fight, Death.fight_id == Fight.id)
                           .filter(Death.raider_id == raider_id, counted_deaths(limit), Fight.is_kill == False)).scalar()
        raid_deaths = tier_q(db.query(func.count(Death.id)).join(Fight, Death.fight_id == Fight.id)
                             .filter(counted_deaths(limit), Fight.is_kill == False)).scalar()
        raid_wipes = tier_q(db.query(func.count(FightPlayer.id)).join(Fight, FightPlayer.fight_id == Fight.id)
                            .filter(Fight.is_kill == False)).scalar()
        my_defs = tier_q(db.query(func.count(CastEvent.id)).join(Fight, CastEvent.fight_id == Fight.id)
                         .filter(CastEvent.raider_id == raider_id, CastEvent.event_type == "defensive_cd", counted_casts(limit))).scalar()
        rate = my_deaths / my_wipes if my_wipes else None
        raid_rate = raid_deaths / raid_wipes if raid_wipes else None
        header = {
            "pulls": my_pulls or 0,
            "death_rate": rate, "raid_rate": raid_rate,
            "tone": "" if rate is None or raid_rate is None else
                    "good" if rate <= raid_rate else "warn" if rate <= raid_rate * 1.5 else "bad",
            "hits_per_pull": sum(not h.get("twice") for h in mechanic_timeline) / my_pulls if my_pulls else None,
            "defs_per_pull": my_defs / my_pulls if my_pulls else None,
        }

    # --- Cast event timeline ---
    cast_timeline: list[dict] = []
    if current_tier:
        # Individual events (not pre-aggregated) so multi-use rows (e.g. 2 healthstones
        # in one pull) can be expanded to show each instance's own heal amount + link.
        raw_rows = (
            db.query(
                Report.report_date,
                Fight.boss_name,
                Fight.pull_number,
                Fight.wcl_fight_id,
                CastEvent.ability_name,
                CastEvent.ability_id,
                CastEvent.event_type,
                CastEvent.report_code,
                CastEvent.time_ms,
                CastEvent.heal_amount,
            )
            .join(Fight, CastEvent.fight_id == Fight.id)
            .join(Report, Fight.report_id == Report.id)
            .filter(Report.tier_id == current_tier.id, CastEvent.raider_id == raider_id, counted_casts(limit))
            .order_by(Report.report_date, Fight.start_time_ms, CastEvent.ability_name, CastEvent.time_ms)
            .all()
        )

        def _fmt_heal(n):
            if not n:
                return None
            if n >= 1_000_000:
                return f"{n/1_000_000:.1f}M"
            if n >= 1_000:
                return f"{n/1_000:.0f}K"
            return str(int(n))

        groups: dict[tuple, dict] = {}
        group_order: list[tuple] = []
        for (report_date, boss_name, pull_number, wcl_fight_id,
             ability_name, ability_id, event_type, report_code,
             time_ms, heal_amount) in raw_rows:
            key = (report_date, boss_name, pull_number, ability_name, event_type)
            if key not in groups:
                groups[key] = {
                    "date": _raid_night(report_date),
                    "boss": boss_name,
                    "pull": pull_number,
                    "type": event_type,
                    "ability": ability_name or "Unknown",
                    "ability_id": ability_id,
                    "instances": [],
                }
                group_order.append(key)
            groups[key]["instances"].append({
                "time_ms": time_ms,
                "heal_amount_raw": heal_amount,
                "link": _deep_link(report_code, wcl_fight_id, time_ms),
            })

        for key in group_order:
            g = groups[key]
            insts = g.pop("instances")
            count = len(insts)
            g["count"] = count
            g["link"] = insts[0]["link"]
            if count == 1:
                raw = insts[0]["heal_amount_raw"]
                g["heal_amount"] = _fmt_heal(raw)
                g["is_overheal"] = raw == 0
                g["instances"] = []
            else:
                # "Matched a heal event" (raw is not None) is what qualifies an
                # ability for the drill-down — a 0 (overheal) still counts as matched,
                # only a never-matched ability (pure defensive) is excluded.
                heal_values = [i["heal_amount_raw"] for i in insts if i["heal_amount_raw"] is not None]
                if heal_values:
                    # Only offer the per-cast drill-down for abilities that actually
                    # heal — a pure defensive (Dark Pact, Aspect of the Turtle, etc.)
                    # cast multiple times just shows its count, nothing to expand into.
                    total = sum(heal_values)
                    g["heal_amount"] = _fmt_heal(total)
                    g["is_overheal"] = total == 0
                    g["instances"] = [
                        {
                            "heal_amount": _fmt_heal(i["heal_amount_raw"]),
                            "is_overheal": i["heal_amount_raw"] == 0,
                            "link": i["link"],
                        }
                        for i in insts
                    ]
                else:
                    g["heal_amount"] = None
                    g["is_overheal"] = False
                    g["instances"] = []
            cast_timeline.append(g)

    # --- Deaths per week for trend chart ---
    week_deaths: dict[str, int] = {}
    for entry in death_timeline:
        if entry["date"]:
            week_key = entry["date"].strftime("%Y-W%V")
            week_deaths[week_key] = week_deaths.get(week_key, 0) + 1
    chart_labels = sorted(week_deaths)
    chart_data = [week_deaths[w] for w in chart_labels]

    return {
        "raider": {"id": raider.id, "name": raider.name, "role": raider.role, "class_name": raider.class_name,
                   "spec_name": raider.spec_name, "is_active": raider.is_active},
        "tier": _tier_data(current_tier),
        "boss_summary": boss_summary,
        "parse_rows": parse_rows,
        "death_timeline": death_timeline,
        "mechanic_groups": mechanic_groups,
        "night_trend": night_trend,
        "header": header,
        "cast_timeline": cast_timeline,
        "chart_labels": chart_labels,
        "chart_data": chart_data,
        "raid_nights": raid_nights,
        "boss_names": [b["boss_name"] for b in boss_summary],
        "boss_nights": {b["boss_name"]: b["nights"] for b in boss_summary},
        "all_tiers": [_tier_data(t) for t in all_tiers],
        "selected_tier_id": current_tier.id if current_tier else None,
    }


@router.get("/raiders/{raider_id}", response_class=HTMLResponse)
def raider_view(
    raider_id: int,
    request: Request,
    db: Session = Depends(get_db),
    tier_id: Optional[int] = Query(default=None),
    limit: int = Depends(death_limit),
):
    context = raider_context(db, raider_id, tier_id, limit)
    if context is None:
        flash(request, "Raider not found.", "danger")
        return RedirectResponse(url="/dashboard", status_code=302)
    return templates.TemplateResponse(request, "raider.html", {
        "request": request,
        "flash_messages": pop_flash(request),
        **context,
    })


@router.get("/api/raiders/{raider_id}")
def raider_json(
    raider_id: int,
    db: Session = Depends(get_db),
    tier_id: Optional[int] = Query(default=None),
    limit: int = Depends(death_limit),
):
    """The raider page's data as JSON, with the page's query parameters: everything its template is
    given for all its tabs (raider_context), minus what belongs to a server-rendered page (the request,
    flash messages). 404 for an unknown raider."""
    context = raider_context(db, raider_id, tier_id, limit)
    if context is None:
        raise HTTPException(status_code=404, detail="Raider not found.")
    return context


@router.post("/raiders/{raider_id}/hide")
def hide_raider(
    raider_id: int,
    request: Request,
    db: Session = Depends(get_db),
):
    raider = db.query(Raider).filter(Raider.id == raider_id).first()
    if not raider:
        flash(request, "Raider not found.", "danger")
        return RedirectResponse(url="/dashboard", status_code=302)
    raider.is_active = False
    db.commit()
    flash(request, f"{raider.name} is now hidden from the dashboard.", "success")
    return RedirectResponse(url=f"/raiders/{raider_id}", status_code=302)


@router.post("/raiders/{raider_id}/reactivate")
def reactivate_raider(
    raider_id: int,
    request: Request,
    db: Session = Depends(get_db),
):
    raider = db.query(Raider).filter(Raider.id == raider_id).first()
    if not raider:
        flash(request, "Raider not found.", "danger")
        return RedirectResponse(url="/dashboard", status_code=302)
    raider.is_active = True
    db.commit()
    flash(request, f"{raider.name} is back on the dashboard.", "success")
    return RedirectResponse(url=f"/raiders/{raider_id}", status_code=302)


@router.post("/raiders/{raider_id}/delete")
def delete_raider(
    raider_id: int,
    request: Request,
    db: Session = Depends(get_db),
):
    raider = db.query(Raider).filter(Raider.id == raider_id).first()
    if not raider:
        flash(request, "Raider not found.", "danger")
        return RedirectResponse(url="/dashboard", status_code=302)
    name = raider.name
    db.query(Death).filter(Death.raider_id == raider_id).delete()
    db.query(WipeBlame).filter(WipeBlame.raider_id == raider_id).delete()
    db.query(ImprovePullStats).filter(ImprovePullStats.raider_id == raider_id).delete()
    db.query(ImproveAnalysis).filter(ImproveAnalysis.raider_id == raider_id).delete()
    db.query(CastEvent).filter(CastEvent.raider_id == raider_id).delete()
    db.query(RaiderNote).filter(RaiderNote.raider_id == raider_id).delete()
    db.query(RaiderStatus).filter(RaiderStatus.raider_id == raider_id).delete()
    db.delete(raider)
    db.commit()
    flash(request, f"{name} has been removed.", "success")
    return RedirectResponse(url="/dashboard", status_code=302)


@router.post("/raiders/{raider_id}/update")
def update_raider(
    raider_id: int,
    request: Request,
    role: str = Form(""),
    spec_name: str = Form(""),
    db: Session = Depends(get_db),
):
    raider = db.query(Raider).filter(Raider.id == raider_id).first()
    if not raider:
        flash(request, "Raider not found.", "danger")
        return RedirectResponse(url="/dashboard", status_code=302)
    if role.strip():
        raider.role = role.strip()
    if spec_name.strip():
        raider.spec_name = spec_name.strip()
    db.commit()
    flash(request, "Raider updated.", "success")
    return RedirectResponse(url=f"/raiders/{raider_id}", status_code=302)
