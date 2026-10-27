"""Bosses page: progression and wipe analysis."""
import json
import re
from datetime import datetime

from fastapi.testclient import TestClient

from app.database import get_db
from app.main import app
from app.models import Death, EncounterPhase, Fight, FightPlayer, Raider, Report, Tier
from app.routers.bosses import boss_report, phase_at, phase_path


def test_phase_at():
    starts = [[1, 0], [2, 60_000], [3, 120_000]]
    assert phase_at(starts, 30_000) == 1
    assert phase_at(starts, 60_000) == 2
    assert phase_at(starts, 500_000) == 3
    assert phase_at([], 10) is None


def _seed(db):
    tier = Tier(name="Zone", wcl_zone_id=1, is_current=True)
    db.add(tier)
    db.flush()
    r1 = Report(wcl_code="A" * 16, tier_id=tier.id, report_date=datetime(2026, 10, 1), ingested_at=datetime.utcnow())
    r2 = Report(wcl_code="B" * 16, tier_id=tier.id, report_date=datetime(2026, 10, 8), ingested_at=datetime.utcnow())
    db.add_all([r1, r2])
    db.add_all([EncounterPhase(encounter_id=9, phase_id=1, name="Stage One"),
                EncounterPhase(encounter_id=9, phase_id=2, name="Stage Two")])
    db.flush()
    ph = lambda *s: json.dumps([[i + 1, t] for i, t in enumerate(s)])
    f = lambda rep, n, pct, phase, kill=False, starts=ph(0): Fight(
        report_id=rep.id, wcl_fight_id=n, boss_name="Boss", pull_number=n, encounter_id=9, fight_pct=pct,
        last_phase=phase, is_kill=kill, start_time_ms=n * 1000, duration_ms=60_000, phase_starts=starts)
    fights = [f(r1, 1, 80.0, 1), f(r1, 2, 45.5, 2, starts=ph(0, 30_000)), f(r2, 1, 30.0, 2, starts=ph(0, 30_000)),
              f(r2, 2, 0.0, 2, kill=True, starts=ph(0, 30_000))]
    a, b = Raider(name="Alice"), Raider(name="Bob")
    db.add_all(fights + [a, b])
    db.flush()
    db.add_all([FightPlayer(fight_id=x.id, raider_id=r.id) for x in fights for r in (a, b)])
    d = lambda fight, r, order, t, ab: Death(fight_id=fight.id, raider_id=r.id, report_code="x", death_order=order,
                                            time_ms=t, ability_name=ab, ability_id=1)
    db.add_all([d(fights[0], a, 1, 10_000, "Slam"), d(fights[0], b, 2, 20_000, "Slam"),
                d(fights[1], a, 1, 40_000, "Slam"),            # in Stage Two
                d(fights[2], b, 1, 50_000, "Beam"),
                d(fights[3], b, 1, 50_000, "Beam")])            # kill pull: not a wipe, ignored
    db.commit()
    return tier


def test_boss_report(db):
    tier = _seed(db)
    s = boss_report(db, tier.id, "Boss")
    assert (s["pulls"], s["kills"], s["best"], s["furthest"], s["wipes"]) == (4, 1, 0.0, "Stage Two", 3)
    assert s["first_kill"] == "2026-10-08 (pull 2)"
    assert [(n["night"], n["pulls"], n["best"], n["kills"]) for n in s["nights"]] == [
        ("2026-10-01", 2, 45.5, 0), ("2026-10-08", 2, 0.0, 1)]
    assert s["end_phase"] == [("Stage One", 1), ("Stage Two", 2)]
    assert s["deaths_by_phase"] == [("Stage One", 2), ("Stage Two", 2)]
    assert [(f["ability"], f["count"]) for f in s["first_deaths"]] == [("Slam", 2), ("Beam", 1)]
    # Who dies first: 1st or 2nd death of a wipe (Bob was 2nd on pull 1 and 1st on night 2's wipe).
    assert sorted((p["raider"].name, p["count"], p["wipe_pulls"]) for p in s["first_dyers"]) == [("Alice", 2, 3), ("Bob", 2, 3)]
    assert len(s["chart"]["points"]) == 4 and len(s["chart"]["nights"]) == 2
    # Two phases: two equal bands, P1 on top.
    b1, b2 = s["chart"]["bands"]
    assert (b1["label"], b1["name"], b2["label"], b2["name"]) == ("P1", "Stage One", "P2", "Stage Two")
    assert b1["h"] == b2["h"] and b2["y"] == round(b1["y"] + b1["h"], 1)


def test_intermission_gets_its_own_band(db):
    tier = _seed(db)
    db.query(EncounterPhase).filter(EncounterPhase.phase_id == 2).delete()
    db.add_all([EncounterPhase(encounter_id=9, phase_id=2, name="Intermission: Break", is_intermission=True),
                EncounterPhase(encounter_id=9, phase_id=3, name="Stage Two")])
    db.commit()
    bands = boss_report(db, tier.id, "Boss")["chart"]["bands"]
    assert [(b["label"], b["cls"]) for b in bands] == [("P1", 1), ("Intermission", "int"), ("P2", 2)]


def test_dots_sit_in_the_phase_they_ended_in(db):
    # Same % left, different phases: an intermission wipe and a P3 wipe at about the same HP land in their own band.
    tier = _seed(db)
    db.add(EncounterPhase(encounter_id=9, phase_id=3, name="Stage Three"))
    rep = db.query(Report).first()
    path = lambda *ids: json.dumps([[pid, i] for i, pid in enumerate(ids)])
    db.add_all([Fight(report_id=rep.id, wcl_fight_id=20 + i, boss_name="Boss", pull_number=20 + i, encounter_id=9,
                      fight_pct=pct, last_phase=1, start_time_ms=100_000 + i, duration_ms=1, phase_starts=ps)
                for i, (pct, ps) in enumerate([(40.0, path(1, 2)), (34.0, path(1, 2, 3)), (31.0, path(1, 2, 3))])])
    db.commit()
    c = boss_report(db, tier.id, "Boss")["chart"]
    assert c["by_phase"]
    band = lambda y: next(b["label"] for b in c["bands"] if b["y"] <= y <= b["y"] + b["h"])
    pts = {(p["night"], p["pull"]): p for p in c["points"]}
    assert band(pts[("2026-10-01", 20)]["y"]) == "P2" and band(pts[("2026-10-01", 21)]["y"]) == "P3"
    assert pts[("2026-10-01", 21)]["y"] < pts[("2026-10-01", 22)]["y"]          # 34% above 31% within P3
    assert pts[("2026-10-08", 2)]["y"] == c["bottom"]                           # the kill at the very bottom


def test_phase_path_uses_transitions_not_last_phase():
    # WCL lastPhase skips intermissions: Stage Three = 3, but its phase id is 4.
    f = Fight(last_phase=3, phase_starts=json.dumps([[1, 0], [3, 90], [2, 50], [4, 120]]))
    assert phase_path(f) == [1, 2, 3, 4]
    assert phase_path(Fight(last_phase=1, phase_starts="[]")) == [1]
    assert phase_path(Fight(last_phase=0, phase_starts=None)) == []


def test_repeated_phases_are_numbered(db):
    tier = _seed(db)
    rep = db.query(Report).first()
    db.add(Fight(report_id=rep.id, wcl_fight_id=9, boss_name="Boss", pull_number=9, encounter_id=9, fight_pct=20.0,
                 last_phase=2, start_time_ms=0, duration_ms=1, phase_starts=json.dumps([[1, 0], [2, 1], [1, 2], [2, 3]])))
    db.commit()
    s = boss_report(db, tier.id, "Boss")
    assert s["furthest"] == "Stage Two #2"


def test_bosses_page_renders(db):
    _seed(db)
    app.dependency_overrides[get_db] = lambda: db
    try:
        html = TestClient(app).get("/bosses").text
    finally:
        app.dependency_overrides.clear()
    assert re.findall(r'rr-section-title mb-0">([^<]+)<', html) == ["Boss"]
    assert html.count('class="pull"') == 3 and html.count('class="kill"') == 1 and "Killed" in html
