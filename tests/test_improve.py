"""Improve tab, milestone 1: the build check vs top players, the item-level bracket, talent data, the
background job (on request only, waits for imports) and the tab's endpoints."""
import json
from datetime import datetime
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.improve import bracket_for, clean_play_flags, compare_build
from app.models import Fight, FightPlayer, ImproveAnalysis, ImproveReference, Raider, Report, Tier
from app.services import game_data
from app.services.game_data import Talent
from app.services.improve import ImproveQueue, main_spec, run_analysis

# A tiny spec: class talents 1-3, spec talent 4 (2 ranks), hero trees A (talents 10, 11) and B (20).
TALENTS = {
    1: Talent(1, "Sprint", 101, 1, "class", None), 2: Talent(2, "Shiv", 102, 2, "class", None),
    3: Talent(3, "Blind", 103, 3, "class", None), 4: Talent(4, "Lethal Dose", 104, 4, "spec", None),
    90: Talent(90, "Fatebound", None, 9, "subtree", "Fatebound"), 91: Talent(91, "Deathstalker", None, 9, "subtree", "Deathstalker"),
    10: Talent(10, "Deal Fate", 110, 10, "hero", "Fatebound"), 11: Talent(11, "Tempted Fate", 111, 11, "hero", "Fatebound"),
    20: Talent(20, "Darkest Night", 120, 20, "hero", "Deathstalker"),
}


def build(talents, effects=(), stats=(1000, 1000, 1000, 1000)):
    return {"talents": dict(talents), "effects": list(effects), "stats": dict(zip(("Crit", "Haste", "Mastery", "Versatility"), stats))}


def test_bracket_matches_wcl_numbering():
    zone = {"min": 272, "max": 344, "bucket": 3}
    assert bracket_for(333, zone) == 21 and bracket_for(332, zone) == 21 and bracket_for(335, zone) == 22
    assert bracket_for(200, zone) == 1


def test_flags_only_what_at_least_60_percent_of_top_players_agree_on():
    fate = {1: 1, 4: 2, 90: 1, 10: 1, 11: 1}
    refs = ([build(fate, effects=("Arcanoweave Lining",))] * 7            # 7 of 10: Fatebound, Sprint, Lethal Dose 2
            + [build({1: 1, 2: 1, 4: 2, 91: 1, 20: 1})] * 3)               # 3 of 10: Deathstalker, + Shiv
    me = build({3: 1, 4: 1, 91: 1, 20: 1})                                # Deathstalker, Blind, Lethal Dose 1
    got = compare_build(me, refs, TALENTS)
    status = {t["name"]: (t["status"], t["takers"], t["of"]) for t in got["talents"]}
    assert status["Sprint"] == ("missing", 10, 10)
    assert status["Blind"] == ("extra", 0, 10)
    assert status["Lethal Dose"] == ("fewer", 10, 10)
    assert "Shiv" not in status                                          # 3 of 10: a split, not flagged
    assert {"key": "Arcanoweave Lining", "n": 7, "mine": False} in got["effects"]
    assert "trinkets" not in got and "findings" not in got
    # Hero talents only against top players on their own hero tree (3 Deathstalkers < 5: not judged).
    assert not any(t["tree"] == "hero" for t in got["talents"])
    assert got["hero"] == {"mine": "Deathstalker", "counts": [("Fatebound", 7), ("Deathstalker", 3)]}


def test_a_choice_node_picked_the_other_way_shares_a_row():
    choice = {**TALENTS, 30: Talent(30, "Thistle Tea", 301, 7, "class", None), 31: Talent(31, "Thistle Tea", 302, 7, "class", None),
              32: Talent(32, "Cold Blood", 303, 8, "class", None), 33: Talent(33, "Echoing Reprimand", 304, 8, "class", None)}
    refs = [build({30: 1, 33: 1})] * 9 + [build({31: 1, 32: 1})]
    # Talent swaps: choice nodes paired (common pick next to theirs), per tree.
    swaps = compare_build(build({31: 1, 32: 1, 3: 1}), refs, choice)["swaps"]
    assert [t["tree"] for t in swaps] == ["class"]
    rows = [(r["common"]["name"] if r["common"] else None, r["yours"]["name"] if r["yours"] else None, r["choice"]) for r in swaps[0]["rows"]]
    assert sorted(rows, key=str) == sorted([("Echoing Reprimand", "Cold Blood", True), ("Thistle Tea", "Thistle Tea", True),
                                            (None, "Blind", False)], key=str)


def test_stats_outside_the_middle_half_are_different_not_worse():
    refs = [build({1: 1}, stats=(1000 + 10 * i, 1000, 1000, 1000)) for i in range(10)]
    got = compare_build(build({1: 1}, stats=(400, 2000, 800, 800)), refs, TALENTS)
    crit = next(s for s in got["stats"] if s["stat"] == "Crit")
    assert crit["outside"] and round(crit["mine"]) == 10


def test_talent_data_names_entries_and_hero_trees(tmp_path, monkeypatch):
    data = [{"className": "Rogue", "specName": "Assassination",
             "classNodes": [{"id": 1, "entries": [{"id": 112509, "name": "Lethal Dose", "spellId": 381640}]}],
             "specNodes": [], "heroNodes": [{"id": 5, "subTreeId": 52, "entries": [{"id": 117000, "name": "Deal Fate", "spellId": 1}]}],
             "subTreeNodes": [{"id": 9, "entries": [{"id": 123371, "name": "Fatebound", "traitSubTreeId": 52},
                                                   {"id": 123375, "name": "Deathstalker", "traitSubTreeId": 53}]}]}]
    (tmp_path / "talents.json").write_text(json.dumps(data))
    monkeypatch.setattr(game_data, "FOLDER", tmp_path)
    monkeypatch.setattr(game_data, "_cache", {})
    t = game_data.talents_for("Rogue", "Assassination")
    assert t[112509].name == "Lethal Dose" and t[112509].tree == "class"
    assert (t[117000].tree, t[117000].hero_tree) == ("hero", "Fatebound")
    assert (t[123375].tree, t[123375].hero_tree) == ("subtree", "Deathstalker")


def _raider_with_pull(db, role="dps"):
    tier = Tier(name="Zone", wcl_zone_id=1, is_current=True)
    db.add(tier)
    db.flush()
    rep = Report(wcl_code="I" * 16, tier_id=tier.id, report_date=datetime(2026, 10, 22))
    db.add(rep)
    db.flush()
    f = Fight(report_id=rep.id, wcl_fight_id=3, boss_name="Ula'tek", encounter_id=3492, pull_number=3, start_time_ms=0)
    r = Raider(name="Dellaris", class_name="Rogue", spec_name="Assassination", role=role)
    db.add_all([f, r])
    db.flush()
    db.add(FightPlayer(fight_id=f.id, raider_id=r.id, role=role, spec="Assassination"))
    db.commit()
    return r, f


def _clean(**k):
    return {"died": False, "avoidable_hits": 0, "off_boss_pct": 20.0, "external_buffs": 1, "raid_deaths": 2, "utility": 4, **k}


def test_clean_play_signals_count_only_when_clearly_worse_than_the_group():
    group = [_clean() for _ in range(9)]
    flags = clean_play_flags(group + [_clean(died=True, avoidable_hits=4, off_boss_pct=45.0, external_buffs=5,
                                             raid_deaths=9, utility=0)])
    assert flags[:9] == [[]] * 9
    assert flags[9] == ["died in the kill", "4 avoidable hits (top players' median 0)",
                        "45% of their damage off the boss (most top players up to 20%)",
                        "5 external buffs received (median 1)", "their raid had 9 deaths in the kill (median 2)",
                        "0 interrupts/dispels (median 4)"]
    # 1 avoidable hit isn't "clearly worse"; nor is interrupting less for a spec that barely interrupts.
    mild = clean_play_flags([_clean(utility=1) for _ in range(9)] + [_clean(avoidable_hits=1, utility=0)])
    assert mild[9] == []


def test_analysis_fetches_references_once_and_reuses_them(db, monkeypatch):
    raider, _ = _raider_with_pull(db)
    monkeypatch.setattr(game_data, "talents_for", lambda *a, **k: TALENTS)
    monkeypatch.setattr(game_data, "gear_effects", lambda bonus_ids: [])
    monkeypatch.setattr("app.services.improve._rotation", lambda *a, **k: None)    # rotation: tests/test_rotation.py
    ranking = lambda i: {"name": f"Top{i}", "server": {"name": "S", "region": "EU"}, "amount": 500_000 - i, "bracketData": 333,
                         "duration": 600_000, "startTime": 4_000_000_000_000, "report": {"code": f"R{i:015d}", "fightID": 1},
                         "talents": [{"talentID": 1, "points": 1}, {"talentID": 4, "points": 2}], "gear": [],
                         "externalBuffs": []}
    details = lambda name: {"reportData": {"report": {"playerDetails": {"data": {"playerDetails": {"dps": [
        {"name": name, "id": 5, "maxItemLevel": 333, "combatantInfo": {"stats": {"Item Level": {"min": 333}, "Crit": {"min": 900}},
                                                              "talentTree": [{"id": 4, "rank": 1}], "gear": []}}]}}}}}}

    def query(gql, variables=None, cache_report=None):
        if "rateLimitData" in gql:
            return {"rateLimitData": {"limitPerHour": 3600, "pointsSpentThisHour": 0, "pointsResetIn": 600}}
        if "characterRankings" in gql:
            return {"worldData": {"encounter": {"characterRankings": {"rankings": [ranking(i) for i in range(25)], "hasMorePages": False}}}}
        if "brackets" in gql:
            return {"worldData": {"encounter": {"zone": {"brackets": {"min": 272, "max": 344, "bucket": 3}}}}}
        return details("Dellaris" if variables["code"] == "I" * 16 else f"Top{int(variables['code'][1:])}")
    wcl = MagicMock()
    wcl.query.side_effect = query
    # Top3 died and stood in Caustic Waves 3 times: two signals, left out. Top5 only died: kept (one signal).
    events = lambda q, v: (({"Top3": [{"targetID": 5}], "Top5": [{"targetID": 5}]}.get(f"Top{int(v['code'][1:])}", []))
                           if "CleanDeaths" in q else
                           [{"abilityGameID": 1292403, "timestamp": t} for t in (1000, 9000, 20000)]
                           if "CleanTaken" in q and v["code"] == f"R{3:015d}" else [])
    wcl._query_many.side_effect = lambda code, qs: [
        {"reportData": {"report": {"table": {"data": {"entries": [{"type": "Boss", "total": 80}, {"type": "NPC", "total": 20}]}}}}}
        if "CleanTargets" in q else {"reportData": {"report": {"events": {"data": events(q, v)}}}} for q, v in qs]

    got = run_analysis(db, raider.id, "Ula'tek", wcl=wcl)
    assert len(got["references"]) == 20 and got["bracket"] == [332, 334] and got["pool"] == 25
    assert [d["name"] for d in got["dropped"]] == ["Top3"] and got["dropped"][0]["flags"][0] == "died in the kill"
    assert "Top3" not in [r["name"] for r in got["references"]]
    assert next(r for r in got["references"] if r["name"] == "Top5")["flags"] == ["died in the kill"]
    # Read back from the stored reference group (JSON): talent ids must still match the player's.
    assert sorted((t["name"], t["status"]) for t in got["build"]["talents"]) == [("Lethal Dose", "fewer"), ("Sprint", "missing")]
    ranking_calls = sum(1 for c in wcl.query.call_args_list if "characterRankings" in c.args[0])
    run_analysis(db, raider.id, "Ula'tek", wcl=wcl)                    # second raider/run: reference group reused
    assert sum(1 for c in wcl.query.call_args_list if "characterRankings" in c.args[0]) == ranking_calls == 1
    assert db.query(ImproveReference).count() == 1


def test_analysis_refuses_without_enough_wcl_points(db):
    raider, _ = _raider_with_pull(db)
    wcl = MagicMock()
    wcl.query.return_value = {"rateLimitData": {"limitPerHour": 3600, "pointsSpentThisHour": 3300, "pointsResetIn": 1500}}
    try:
        run_analysis(db, raider.id, "Ula'tek", wcl=wcl)     # no reference group yet: needs up to ~400
        assert False
    except ValueError as exc:
        assert "300 of 3600 left" in str(exc) and "reset in 26 min" in str(exc)
    assert wcl.query.call_count == 1 and not wcl._query_many.called    # nothing else fetched


def test_tanks_are_analysed_on_dps_with_the_spec_they_played_most(db, monkeypatch):
    raider, f = _raider_with_pull(db)
    # Two later pulls tanking as another spec: played most, so that's the one analysed (on DPS rankings).
    for n in (4, 5):
        g = Fight(report_id=f.report_id, wcl_fight_id=n, boss_name="Ula'tek", encounter_id=3492, pull_number=n, start_time_ms=n)
        db.add(g)
        db.flush()
        db.add(FightPlayer(fight_id=g.id, raider_id=raider.id, role="tank", spec="Outlaw"))
    db.commit()
    seen = {}

    def stop(db, wcl, encounter_id, class_name, spec, metric):
        seen.update(spec=spec, metric=metric)
        raise ValueError("stop")
    monkeypatch.setattr("app.services.improve._check_points", stop)
    try:
        run_analysis(db, raider.id, "Ula'tek", wcl=MagicMock())
    except ValueError:
        pass
    assert seen == {"spec": "Outlaw", "metric": "dps"}


def test_main_spec_is_the_most_played_ties_to_the_latest():
    assert main_spec(["Guardian", "Balance", "Balance", None]) == "Balance"
    assert main_spec(["Guardian", "Balance"]) == "Guardian"
    assert main_spec([None]) is None


def test_job_waits_for_imports_and_stores_the_result(db):
    raider, fight = _raider_with_pull(db)
    fight_id = fight.id
    busy = iter([True, False])
    q = ImproveQueue(session_factory=lambda guild: db, analyse=lambda db, rid, boss, progress: {"ok": boss},
                     import_busy=lambda: next(busy, False))
    db.add(ImproveAnalysis(raider_id=raider.id, boss_name="Ula'tek", status="queued", updated_at=datetime.utcnow()))
    db.commit()
    with patch("app.services.improve.time.sleep") as sleep:
        q.run_one("main", raider.id, "Ula'tek")
    sleep.assert_called_once()                                     # waited one round for the import
    row = db.query(ImproveAnalysis).one()
    assert (row.status, json.loads(row.result), row.last_fight_id) == ("done", {"ok": "Ula'tek"}, fight_id)


def test_tab_reads_state_without_starting_anything(db):
    from app.database import get_db
    from app.main import app
    raider, fight = _raider_with_pull(db)
    app.dependency_overrides[get_db] = lambda: db
    try:
        with patch("app.routers.improve.improve_queue") as queue:
            assert TestClient(app).get(f"/raiders/{raider.id}/improve", params={"boss": "Ula'tek"}).json() == {"status": "none"}
            queue.enqueue.assert_not_called()
        refs = [build({1: 1, 4: 2})] * 10
        result = {"boss": "Ula'tek", "class": "Rogue", "spec": "Assassination", "metric": "dps", "item_level": 333,
                  "bracket": [332, 334], "ref_days": 14, "refs_fetched": "x", "from_pull": {"night": "2026-10-22", "pull": 3},
                  "references": [{"name": "Top", "server": "S", "region": "EU", "amount": 5e5, "item_level": 333,
                                  "report": "R" * 16, "fight": 1, "start_time": 0}],
                  "build": compare_build(build({4: 2}), refs, TALENTS)}
        db.add(ImproveAnalysis(raider_id=raider.id, boss_name="Ula'tek", status="done", updated_at=datetime.utcnow(),
                               last_fight_id=fight.id - 1, result=json.dumps(result)))
        db.commit()
        st = TestClient(app).get(f"/raiders/{raider.id}/improve", params={"boss": "Ula'tek"}).json()
        got = TestClient(app).get(f"/api/raiders/{raider.id}/improve/result", params={"boss": "Ula'tek"}).json()
    finally:
        app.dependency_overrides.clear()
    # The tab's state says the analysis is done and that one pull came since; the result is the JSON route's.
    assert st["status"] == "done" and st["new_pulls"] == 1 and "html" not in st
    assert got["status"] == "done" and got["new_pulls"] == 1 and got["result"] == result and "html" not in got


def test_analyses_cut_off_by_closing_the_app_are_marked_interrupted(db):
    from app.services.improve import interrupted_improve_analyses
    raider, _ = _raider_with_pull(db)
    db.add_all([ImproveAnalysis(raider_id=raider.id, boss_name=b, status=s, updated_at=datetime.utcnow())
                for b, s in (("Ula'tek", "running"), ("Sszorak", "queued"), ("Coiled", "done"))])
    db.commit()
    assert interrupted_improve_analyses(db) == 2
    got = {a.boss_name: (a.status, a.message) for a in db.query(ImproveAnalysis)}
    assert got["Ula'tek"][0] == got["Sszorak"][0] == "failed" and "Interrupted" in got["Ula'tek"][1]
    assert got["Coiled"][0] == "done"


def test_a_result_in_an_older_format_is_answered_as_stored(db):
    """A result saved before the analysis's shape changed is sent as it was stored, and the state route
    still says it is done: nothing here judges its shape. The app's Improve tab says it can't show such a
    result and offers Update (web/src/app/raider/improve/)."""
    from app.database import get_db
    from app.main import app
    raider, fight = _raider_with_pull(db)
    old = {"boss": "Ula'tek", "build": {}, "rotation": {"phases": [], "cooldowns": {"Pillar of Frost": 45}}}   # before cooldown rows
    db.add(ImproveAnalysis(raider_id=raider.id, boss_name="Ula'tek", status="done", updated_at=datetime.utcnow(),
                           last_fight_id=fight.id, result=json.dumps(old)))
    db.commit()
    app.dependency_overrides[get_db] = lambda: db
    try:
        st = TestClient(app).get(f"/raiders/{raider.id}/improve", params={"boss": "Ula'tek"}).json()
        got = TestClient(app).get(f"/api/raiders/{raider.id}/improve/result", params={"boss": "Ula'tek"}).json()
    finally:
        app.dependency_overrides.clear()
    assert set(st) == {"status", "message", "updated_at", "new_pulls"} and (st["status"], st["new_pulls"]) == ("done", 0)
    assert got["status"] == "done" and got["result"] == old and got["new_pulls"] == 0
