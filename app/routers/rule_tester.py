"""The rule tester's answers for the Angular app's page (admin-only on the hosted site: app/main.py).
app/services/rule_tester.py does the work: an imported report and pull come from the shown guild's own
session (one that sees every difficulty); anything else is read straight from Warcraft Logs with the
site's key, which costs points (owner, 2026-12-25: fine, it is done on non-raid days)."""
import logging
from datetime import datetime, timezone
from typing import Optional
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from app import guilds
from app.database import session_for
from app.death_limit import death_limit
from app.models import Report
from app.services import rule_tester
from app.services.guild_logs import client_for
from app.services.wcl import WCLRateLimited, WCLTimeoutError

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/rule-tester")

STOCKHOLM = ZoneInfo("Europe/Stockholm")

NOT_A_REPORT = "That is not the address of a Warcraft Logs report."
NO_REPORT = "Warcraft Logs has no report with that code."
NOT_A_CODE = "That is not a report code."
NO_SUCH_PULL = "Warcraft Logs has no such pull in that report."
NO_ANSWER = "Warcraft Logs did not answer."


def _session():
    """A session of the shown guild that sees every difficulty (a page's own session sees one)."""
    return session_for(guilds.current_id())


def _client():
    return client_for()


def _ask(read):
    """A read from Warcraft Logs, with its refusals as answers the page can show (the client doesn't sit out a
    rate limit inside a request: it raises). A refusal says why in `detail`, like every refusal of the site."""
    try:
        return read()
    except WCLRateLimited as waiting:
        until = datetime.fromtimestamp(waiting.until, tz=timezone.utc)
        raise HTTPException(
            status_code=429,
            detail=f"Warcraft Logs allows requests again at {until.astimezone(STOCKHOLM):%H:%M}.")
    except WCLTimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc) or "Warcraft Logs took too long to answer.")
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise HTTPException(status_code=404, detail=NO_REPORT)
        logger.warning("Rule tester: Warcraft Logs answered %s", exc.response.status_code)
        raise HTTPException(status_code=502, detail=NO_ANSWER)
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail=NO_ANSWER)
    except ValueError as exc:   # a GraphQL error: no such report, or a question Warcraft Logs refuses
        logger.warning("Rule tester: %s", exc)
        raise HTTPException(status_code=502, detail=f"Warcraft Logs refused that request: {str(exc)[:300]}")


def _kept(code: str, fight: int) -> Optional[dict]:
    with _session() as db:
        return rule_tester.kept_pull(db, code, fight)


def _keep(code: str, fight: int, data: dict) -> dict:
    with _session() as db:
        return rule_tester.keep_pull(db, code, fight, data)


def _live(code: str, fight: int, again: bool = False) -> dict:
    """A pull read straight from Warcraft Logs: the read the site keeps, else one made now and kept
    (rule_tester.read_pull). `again` reads now, in place of the kept read. The Warcraft Logs read runs
    between two short sessions, so it holds no database connection while it waits."""
    if rule_tester.report_code(code) != code:
        raise HTTPException(status_code=400, detail=NOT_A_CODE)
    if not again:
        found = _kept(code, fight)
        if found is not None:
            return found
    data = _ask(lambda: rule_tester.read_pull(_client(), code, fight))
    if data is None:
        raise HTTPException(status_code=404, detail=NO_SUCH_PULL)
    return _keep(code, fight, data)


def _abilities(data: dict) -> dict:
    return {"pull": data["pull"], "abilities": rule_tester.live_abilities(data),
            "events": len(data["events"]), "deaths": len(data["deaths"]), "read_at": data["read_at"],
            "rules": [rule_tester.mechanic_data(m) for m in rule_tester.rules_of(data["pull"]["boss"])]}


class PullRequest(BaseModel):
    code: str
    fight: int


@router.get("/report")
def report(q: str = Query("")):
    """The report at an address: its pulls from the site's own rows if it is imported, else straight from
    Warcraft Logs. `fight` is the pull the address opens, when it names one."""
    code = rule_tester.report_code(q)
    if not code:
        raise HTTPException(status_code=400, detail=NOT_A_REPORT)
    with _session() as db:
        stored = db.query(Report).filter(Report.wcl_code == code).first()
        answer = rule_tester.stored_report(db, stored) if stored is not None else None
    if stored is None:
        answer = _ask(lambda: rule_tester.live_report(_client(), code))
        if answer is None:
            raise HTTPException(status_code=404, detail=NO_REPORT)
    answer["fight"] = rule_tester.fight_in_link(q)
    return answer


@router.get("/pull")
def pull(fight: int, request: Request):
    """An imported pull with the rule's verdict on every record the site holds of it (at the wipe limit of
    the filter bar)."""
    with _session() as db:
        answer = rule_tester.stored_pull(db, fight, death_limit(request))
    if answer is None:
        raise HTTPException(status_code=404, detail="The site holds no such pull.")
    return answer


@router.get("/live")
def live(code: str, fight: int):
    """A pull's abilities, read straight from Warcraft Logs: everything that hit the players in it. The read
    is kept until removed from the page, so opening the pull again asks Warcraft Logs for nothing."""
    return _abilities(_live(code, fight))


@router.post("/live/read")
def read_again(body: PullRequest):
    """Read the pull from Warcraft Logs now, in place of the kept read (costs points)."""
    return _abilities(_live(body.code, body.fight, again=True))


@router.post("/live/remove")
def remove(body: PullRequest):
    """Take the kept read away. → the reads still kept, newest first."""
    if rule_tester.report_code(body.code) != body.code:
        raise HTTPException(status_code=400, detail=NOT_A_CODE)
    with _session() as db:
        removed = rule_tester.remove_pull(db, body.code, body.fight)
        reads = rule_tester.kept_reads(db)
    return {"ok": True, "removed": removed, "reads": reads}


@router.get("/reads")
def reads():
    """Every read the site keeps, newest first."""
    with _session() as db:
        return {"reads": rule_tester.kept_reads(db)}


@router.get("/ability")
def ability(code: str, fight: int, kind: str, ability_id: int, request: Request):
    """One ability's records in a pull read from Warcraft Logs, with what the site's counting does with each."""
    if kind not in ("damage", "debuff"):
        raise HTTPException(status_code=400, detail="An ability is damage or a debuff.")
    return rule_tester.live_records(_live(code, fight), kind, ability_id, death_limit(request))
