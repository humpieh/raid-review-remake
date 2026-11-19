"""Blames the owner adds by hand to a pull lost to a wipe trigger (Bosses page), for causes the log can't
prove — e.g. a Wild Charge into another egg carrier that broke only their egg (owner, 2026-10-25).

Stored as ManualBlame (log code, WCL fight id, player name) so a re-import keeps them, and copied into
wipe_blames (manual=True) so every page that counts blames counts them. A row with `removed` takes an automatic
blame off instead (owner, 2026-11-19: 10-25 pull 27); there's no button for that yet.
"""
from typing import Optional

from sqlalchemy.orm import Session

from app.models import Fight, ManualBlame, ManualCause, Raider, Report, WipeBlame
from app.services.raider_names import current_name, load_renames


def sync_manual_blames(db: Session, report_code: Optional[str] = None) -> None:
    """Make wipe_blames' manual rows match manual_blames (for one log, or all). Doesn't commit."""
    fq = db.query(Fight.id, Fight.wcl_fight_id, Report.wcl_code).join(Report).filter(Fight.lost_at_ms.isnot(None))
    mq = db.query(ManualBlame)
    if report_code:
        fq, mq = fq.filter(Report.wcl_code == report_code), mq.filter(ManualBlame.report_code == report_code)
    fights = {(code, wcl_id): fid for fid, wcl_id, code in fq}
    raiders = {r.name: r.id for r in db.query(Raider.name, Raider.id)}
    renames = load_renames(db)
    wanted, removed = {}, set()
    for m in mq:
        fid, rid = fights.get((m.report_code, m.wcl_fight_id)), raiders.get(current_name(m.raider_name, renames))
        if fid and rid:
            if m.removed:
                removed.add((fid, rid))
            else:
                wanted[(fid, rid)] = m.note
    have = {(b.fight_id, b.raider_id): b for b in db.query(WipeBlame).filter(WipeBlame.fight_id.in_(set(fights.values())))}
    for key, b in have.items():
        if key in removed or (b.manual and key not in wanted):   # removed: an automatic blame taken off by hand
            db.delete(b)
        elif b.manual:
            b.note = wanted[key]
    for (fid, rid), note in wanted.items():
        if (fid, rid) not in have:   # an automatic blame for the same player stays automatic
            db.add(WipeBlame(fight_id=fid, raider_id=rid, manual=True, note=note))
    cq = db.query(ManualCause)
    if report_code:
        cq = cq.filter(ManualCause.report_code == report_code)
    for c in cq:   # a cause set by hand from the VOD
        if (fid := fights.get((c.report_code, c.wcl_fight_id))):
            db.get(Fight, fid).lost_cause = c.cause
    db.flush()


def _key(db: Session, fight_id: int):
    fight = db.get(Fight, fight_id)
    if not fight or fight.lost_at_ms is None:
        raise ValueError("Only a pull lost to a wipe trigger can be blamed by hand.")
    return fight, db.get(Report, fight.report_id).wcl_code


def add_blames(db: Session, fight_id: int, raider_ids: list[int], note: str = "") -> None:
    fight, code = _key(db, fight_id)
    note = (note or "").strip()[:200] or None
    for r in db.query(Raider).filter(Raider.id.in_(raider_ids)):
        m = (db.query(ManualBlame).filter_by(report_code=code, wcl_fight_id=fight.wcl_fight_id, raider_name=r.name).first()
             or ManualBlame(report_code=code, wcl_fight_id=fight.wcl_fight_id, raider_name=r.name))
        m.note, m.removed = note, False
        db.add(m)
    db.flush()
    sync_manual_blames(db, code)
    db.commit()


def remove_blame(db: Session, fight_id: int, raider_id: int) -> None:
    fight, code = _key(db, fight_id)
    raider = db.get(Raider, raider_id)
    if raider:
        db.query(ManualBlame).filter_by(report_code=code, wcl_fight_id=fight.wcl_fight_id, raider_name=raider.name).delete()
    sync_manual_blames(db, code)
    db.commit()
