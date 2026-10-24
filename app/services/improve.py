"""Improve tab — fetching and the background job (owner's rules, 2026-10-24).

Runs only when the owner picks a boss on a raider's Improve tab (or presses Update): never on a timer,
never from imports. One analysis at a time on its own thread, at most IN_FLIGHT WCL requests at once,
and it waits while an import is running. Only summaries are stored (improve_references /
improve_analyses, one row per group / per raider + boss): no raw events are kept.

Reference group: the REF_COUNT best parses of the raider's spec on that boss (Mythic kills) from the
last REF_DAYS days, in the raider's WCL item-level bracket — DPS rankings for damage dealers, HPS for
healers. Fetched once and reused for REF_REUSE_DAYS by every raider of that spec.
"""
import json
import logging
import threading
import time
from datetime import datetime, timedelta
from typing import Callable, Optional

from app.config import DATA_DIR, settings
from app.database import SessionLocal
from app.improve import TRINKET_SLOTS, bracket_for, compare_build
from app.models import Fight, FightPlayer, ImproveAnalysis, ImproveReference, Raider, Report
from app.services import game_data, wcl_auth
from app.services.wcl import WCLClient
from app.services.wcl_cache import WCLCache

logger = logging.getLogger(__name__)

REF_COUNT = 20
REF_DAYS = 14
REF_REUSE_DAYS = 7
MAX_RANKING_PAGES = 5           # 100 parses a page, 1 WCL point each
MIN_REFS = 8                    # fewer recent parses than this in the bracket: not enough to compare
IN_FLIGHT = 2
IMPORT_WAIT_S = 5

RANKINGS_QUERY = """
query Rankings($encounter: Int!, $className: String!, $specName: String!, $metric: CharacterRankingMetricType, $bracket: Int, $page: Int) {
  worldData {
    encounter(id: $encounter) {
      zone { brackets { min max bucket type } }
      characterRankings(difficulty: 5, className: $className, specName: $specName, metric: $metric,
                        bracket: $bracket, page: $page, includeCombatantInfo: true)
    }
  }
}
"""
BRACKETS_QUERY = """
query Brackets($encounter: Int!) {
  worldData { encounter(id: $encounter) { zone { brackets { min max bucket type } } } }
}
"""
PLAYER_DETAILS_QUERY = """
query Details($code: String!, $fightIds: [Int]!) {
  reportData { report(code: $code) { playerDetails(fightIDs: $fightIds, includeCombatantInfo: true) } }
}
"""

wcl_name = lambda s: (s or "").replace(" ", "")      # "Death Knight" -> "DeathKnight", "Beast Mastery" -> "BeastMastery"


def _secondaries(stats: dict) -> dict:
    return {k: (stats.get(k) or {}).get("min", 0) for k in ("Crit", "Haste", "Mastery", "Versatility")}


def _build(talents, gear, stats=None) -> dict:
    """A player's build in app.improve's shape. talents: [(entry id, points)]; gear: WCL gear list."""
    gear = [{**g, "slot": g.get("slot", i)} for i, g in enumerate(gear or []) if g]
    return {"talents": {int(t): int(p) for t, p in talents if int(p) > 0},
            "trinkets": [int(g["id"]) for g in gear if g["slot"] in TRINKET_SLOTS and g.get("id")],
            "items": {int(g["id"]): g.get("name") for g in gear if g.get("id")},
            "effects": sorted({e for g in gear for e in game_data.gear_effects(g.get("bonusIDs"))}),
            "stats": _secondaries(stats or {})}


def _from_json(build: dict) -> dict:
    """A build read back from JSON (stored reference groups): its dict keys are strings again."""
    return {**build, "talents": {int(t): p for t, p in build["talents"].items()},
            "items": {int(i): n for i, n in build["items"].items()}}


def _player_details(wcl: WCLClient, code: str, fight_id: int, name: str) -> Optional[dict]:
    data = wcl.query(PLAYER_DETAILS_QUERY, {"code": code, "fightIds": [fight_id]}, cache_report=code)
    details = ((data["reportData"]["report"] or {}).get("playerDetails") or {}).get("data", {}).get("playerDetails", {})
    return next((p for group in details.values() for p in group if p.get("name") == name), None)


def fetch_reference(wcl: WCLClient, encounter_id: int, class_name: str, spec: str, metric: str, bracket: int,
                    progress: Callable[[str], None] = lambda m: None) -> list[dict]:
    """The reference group: the best parses from the last REF_DAYS days (WCL lists them best first),
    each with its build. Stats need each log's player details (one light query per reference)."""
    since = (time.time() - REF_DAYS * 86400) * 1000
    picked = []
    for page in range(1, MAX_RANKING_PAGES + 1):
        data = wcl.query(RANKINGS_QUERY, {"encounter": encounter_id, "className": wcl_name(class_name),
                                          "specName": wcl_name(spec), "metric": metric, "bracket": bracket, "page": page})
        ranks = (data["worldData"]["encounter"] or {}).get("characterRankings") or {}
        for r in ranks.get("rankings") or []:
            if r.get("startTime", 0) >= since and len(picked) < REF_COUNT:
                picked.append(r)
        if len(picked) >= REF_COUNT or not ranks.get("hasMorePages"):
            break
    refs = []
    for i, r in enumerate(picked, 1):
        progress(f"Reading top players' builds ({i}/{len(picked)})")
        code, fid = r["report"]["code"], r["report"]["fightID"]
        try:
            details = _player_details(wcl, code, fid, r["name"])
        except Exception as exc:          # a private/removed log: keep the reference without stats
            logger.warning("Player details for %s %s#%s failed: %s", r["name"], code, fid, exc)
            details = None
        stats = ((details or {}).get("combatantInfo") or {}).get("stats")
        refs.append({"name": r["name"], "server": (r.get("server") or {}).get("name"),
                     "region": (r.get("server") or {}).get("region"), "amount": r.get("amount"),
                     "item_level": r.get("bracketData"), "duration": r.get("duration"), "start_time": r.get("startTime"),
                     "report": code, "fight": fid,
                     "build": _build([(t["talentID"], t["points"]) for t in r.get("talents") or []], r.get("gear"), stats)})
    return refs


def run_analysis(db, raider_id: int, boss: str, progress: Callable[[str], None] = lambda m: None,
                 wcl: Optional[WCLClient] = None) -> dict:
    """The tab's result for one raider on one boss (milestone 1: the build check). Raises ValueError
    with a message for the tab when it can't be done (tank, no pulls, too few top parses)."""
    raider = db.get(Raider, raider_id)
    row = (db.query(Fight, FightPlayer, Report).join(FightPlayer, FightPlayer.fight_id == Fight.id)
           .join(Report, Report.id == Fight.report_id)
           .filter(FightPlayer.raider_id == raider_id, Fight.boss_name == boss)
           .order_by(Report.report_date.desc(), Fight.start_time_ms.desc()).first())
    if not row:
        raise ValueError(f"{raider.name} has no pulls on {boss}.")
    fight, fp, report = row
    role, spec = fp.role or raider.role, fp.spec or raider.spec_name
    if role == "tank":
        raise ValueError("Tanks aren't analysed.")
    if not (spec and raider.class_name and fight.encounter_id):
        raise ValueError("Their spec isn't known for that pull.")
    metric = "hps" if role == "healer" else "dps"
    wcl = wcl or WCLClient(settings.wcl_client_id, settings.wcl_client_secret, user_token=wcl_auth.get_user_token(),
                           cache=WCLCache(DATA_DIR / "wcl_cache.db"), max_in_flight=IN_FLIGHT)

    progress("Reading their build")
    me = _player_details(wcl, report.wcl_code, fight.wcl_fight_id, raider.name)
    if not me or not me.get("combatantInfo"):
        raise ValueError("Warcraft Logs has no talents/gear for them in their latest pull.")
    ci = me["combatantInfo"]
    item_level = (ci.get("stats") or {}).get("Item Level", {}).get("min") or me.get("maxItemLevel")
    player = _build([(t["id"], t["rank"]) for t in ci.get("talentTree") or []], ci.get("gear"), ci.get("stats"))

    brackets = wcl.query(BRACKETS_QUERY, {"encounter": fight.encounter_id})["worldData"]["encounter"]["zone"]["brackets"]
    bracket = bracket_for(item_level, brackets)
    lo = brackets["min"] + (bracket - 1) * brackets["bucket"]
    ref_row = (db.query(ImproveReference).filter_by(encounter_id=fight.encounter_id, class_name=raider.class_name,
                                                    spec=spec, metric=metric, bracket=bracket).first())
    if not ref_row or ref_row.fetched_at < datetime.utcnow() - timedelta(days=REF_REUSE_DAYS):
        progress("Finding the top players")
        refs = fetch_reference(wcl, fight.encounter_id, raider.class_name, spec, metric, bracket, progress)
        if not ref_row:
            ref_row = ImproveReference(encounter_id=fight.encounter_id, class_name=raider.class_name, spec=spec,
                                       metric=metric, bracket=bracket)
            db.add(ref_row)
        ref_row.fetched_at, ref_row.refs = datetime.utcnow(), json.dumps(refs)
        db.commit()
    refs = [{**r, "build": _from_json(r["build"])} for r in json.loads(ref_row.refs)]
    if len(refs) < MIN_REFS:
        raise ValueError(f"Only {len(refs)} top {spec} {raider.class_name} parses on {boss} in the last {REF_DAYS} days "
                         f"at item level {lo}–{lo + brackets['bucket'] - 1}: too few to compare.")

    needed = set(player["talents"]) | {t for r in refs for t in r["build"]["talents"]}
    talents = game_data.talents_for(raider.class_name, spec, needed)
    build = compare_build(player, [r["build"] for r in refs], talents)
    return {"boss": boss, "class": raider.class_name, "spec": spec, "metric": metric, "item_level": item_level,
            "bracket": [lo, lo + brackets["bucket"] - 1], "ref_days": REF_DAYS, "refs_fetched": ref_row.fetched_at.isoformat(timespec="minutes"),
            "from_pull": {"night": str(report.report_date.date()) if report.report_date else "", "pull": fight.pull_number},
            "references": [{k: r[k] for k in ("name", "server", "region", "amount", "item_level", "report", "fight", "start_time")}
                           for r in refs],
            "build": build}


class ImproveQueue:
    """One analysis at a time, on request. Waits while an import runs (imports come first)."""

    def __init__(self, session_factory: Callable = SessionLocal, analyse: Callable = run_analysis,
                 import_busy: Optional[Callable[[], bool]] = None):
        self._session_factory = session_factory
        self._analyse = analyse
        self._import_busy = import_busy
        self._pending: list[tuple[int, str]] = []
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._worker: Optional[threading.Thread] = None

    def enqueue(self, db, raider_id: int, boss: str) -> ImproveAnalysis:
        row = db.query(ImproveAnalysis).filter_by(raider_id=raider_id, boss_name=boss).first()
        if row and row.status in ("queued", "running"):
            return row
        if not row:
            row = ImproveAnalysis(raider_id=raider_id, boss_name=boss)
            db.add(row)
        row.status, row.message, row.updated_at = "queued", "Waiting to start", datetime.utcnow()
        db.commit()
        with self._lock:
            self._pending.append((raider_id, boss))
            if not self._worker or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._run, name="improve", daemon=True)
                self._worker.start()
        self._wake.set()
        return row

    def _busy(self) -> bool:
        if self._import_busy:
            return self._import_busy()
        from app.services.import_queue import import_queue
        return import_queue.active()

    def _run(self) -> None:
        while True:
            with self._lock:
                job = self._pending.pop(0) if self._pending else None
                if job is None:
                    self._worker = None
                    return
            self.run_one(*job)

    def run_one(self, raider_id: int, boss: str) -> None:
        db = self._session_factory()
        try:
            row = db.query(ImproveAnalysis).filter_by(raider_id=raider_id, boss_name=boss).one()

            def progress(msg: str) -> None:
                row.status, row.message, row.updated_at = "running", msg, datetime.utcnow()
                db.commit()
            while self._busy():
                progress("Waiting for an import to finish")
                time.sleep(IMPORT_WAIT_S)
            progress("Starting")
            last_fight = (db.query(Fight.id).join(FightPlayer, FightPlayer.fight_id == Fight.id)
                          .filter(FightPlayer.raider_id == raider_id, Fight.boss_name == boss)
                          .order_by(Fight.id.desc()).first())
            try:
                result = self._analyse(db, raider_id, boss, progress)
                row.status, row.message, row.result = "done", None, json.dumps(result)
                row.last_fight_id = last_fight[0] if last_fight else None
            except ValueError as exc:
                row.status, row.message = "failed", str(exc)
            except Exception as exc:
                logger.exception("Improve analysis of raider %s on %s failed", raider_id, boss)
                db.rollback()
                row = db.query(ImproveAnalysis).filter_by(raider_id=raider_id, boss_name=boss).one()
                row.status, row.message = "failed", f"Something went wrong: {exc}"
            row.updated_at = datetime.utcnow()
            db.commit()
        finally:
            db.close()


improve_queue = ImproveQueue()
