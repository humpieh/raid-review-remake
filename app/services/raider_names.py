"""Name changes: one player under an old and a new character name. The import files the old name's data under
the new name, and merge_renamed folds raiders already stored under an old name into the new one (at startup
and when a rename is added). Kept per guild in raider_renames (edited on the app's Guilds page)."""
from sqlalchemy.orm import Session

from app.models import (CastEvent, Death, FightPlayer, ImproveAnalysis, ImprovePullStats, KillParse, ManualBlame,
                        MechanicEvent, Raider, RaiderNote, RaiderRename, RaiderStatus, UtilityEvent, WipeBlame)

# Rows moved to the new raider. Unique per raider (+ boss / fight): kept from the new name when both have one.
_MOVED = (CastEvent, Death, MechanicEvent, UtilityEvent)
_UNIQUE = {FightPlayer: "fight_id", KillParse: "fight_id", WipeBlame: "fight_id", RaiderNote: "boss_name",
           ImproveAnalysis: "boss_name", ImprovePullStats: None, RaiderStatus: None}


def load_renames(db: Session) -> dict[str, str]:
    """old name -> current name, for this guild."""
    return {o: n for o, n in db.query(RaiderRename.old_name, RaiderRename.new_name)}


def current_name(name: str, renames: dict[str, str]) -> str:
    return renames.get(name, name)


def merge_renamed(db: Session) -> None:
    """Move every row of a raider stored under an old name to the current one, then delete the old raider."""
    for old_name, new_name in load_renames(db).items():
        old = db.query(Raider).filter_by(name=old_name).first()
        if not old:
            continue
        new = db.query(Raider).filter_by(name=new_name).first()
        if not new:
            old.name = new_name
            continue
        for model in _MOVED:
            db.query(model).filter_by(raider_id=old.id).update({"raider_id": new.id})
        for model, key in _UNIQUE.items():
            if key is None:   # one per raider (status) or derived (Improve stats, recomputed): the new name's wins
                if model is RaiderStatus and not db.query(model).filter_by(raider_id=new.id).first():
                    db.query(model).filter_by(raider_id=old.id).update({"raider_id": new.id})
                else:
                    db.query(model).filter_by(raider_id=old.id).delete()
                continue
            taken = {k for (k,) in db.query(getattr(model, key)).filter_by(raider_id=new.id)}
            for row in db.query(model).filter_by(raider_id=old.id):
                if getattr(row, key) in taken:
                    db.delete(row)
                else:
                    row.raider_id = new.id
        db.query(ManualBlame).filter_by(raider_name=old_name).update({"raider_name": new_name})
        db.flush()
        db.delete(old)
    db.commit()
