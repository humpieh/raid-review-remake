"""The rule tester's answers for the Angular app's page (admin-only on the hosted site: app/main.py).
app/services/rule_tester.py does the work: an imported report and pull come from the shown guild's own
session (one that sees every difficulty); anything else is read straight from Warcraft Logs with the
site's key, which costs points (owner, 2026-12-25: fine, it is done on non-raid days)."""
import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, HTTPException, Query, Request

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


def _session():
    """A session of the shown guild that sees every difficulty (a page's own session sees one)."""
    return session_for(guilds.current_id())


def _client():
    return client_for()


def _ask(read):
    """A read from Warcraft Logs, with its refusals as answers the page can show (the client doesn't sit
    out a rate limit inside a request: it raises)."""
    try:
        return read()
    except WCLRateLimited as waiting:
        until = datetime.fromtimestamp(waiting.until, tz=timezone.utc)
        raise HTTPException(status_code=429, detail={
            "waiting_for_wcl": until.isoformat(timespec="seconds"),
            "text": f"Warcraft Logs allows requests again at {until.astimezone(STOCKHOLM):%H:%M}."})
    except WCLTimeoutError as exc:
        raise HTTPException(status_code=504, detail={"text": str(exc) or "Warcraft Logs took too long to answer."})
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise HTTPException(status_code=404, detail={"text": "Warcraft Logs has no report with that code."})
        logger.warning("Rule tester: Warcraft Logs answered %s", exc.response.status_code)
        raise HTTPException(status_code=502, detail={"text": "Warcraft Logs did not answer."})
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail={"text": "Warcraft Logs did not answer."})
    except ValueError as exc:   # a GraphQL error: no such report, or a question Warcraft Logs refuses
        logger.warning("Rule tester: %s", exc)
        raise HTTPException(status_code=502,
                            detail={"text": "Warcraft Logs refused that request.", "error": str(exc)[:400]})


@router.get("/report")
def report(q: str = Query("")):
    """The report at an address: its pulls from the site's own rows if it is imported, else straight from
    Warcraft Logs. `fight` is the pull the address opens, when it names one."""
    code = rule_tester.report_code(q)
    if not code:
        raise HTTPException(status_code=400, detail={"text": "That is not the address of a Warcraft Logs report."})
    with _session() as db:
        stored = db.query(Report).filter(Report.wcl_code == code).first()
        answer = rule_tester.stored_report(db, stored) if stored is not None else None
    if stored is None:
        answer = _ask(lambda: rule_tester.live_report(_client(), code))
    if answer is None:
        raise HTTPException(status_code=404, detail={"text": "Warcraft Logs has no report with that code."})
    answer["fight"] = rule_tester.fight_in_link(q)
    return answer


@router.get("/pull")
def pull(fight: int, request: Request):
    """An imported pull with the rule's verdict on every record the site holds of it (at the wipe limit of
    the filter bar)."""
    with _session() as db:
        answer = rule_tester.stored_pull(db, fight, death_limit(request))
    if answer is None:
        raise HTTPException(status_code=404, detail={"text": "The site holds no such pull."})
    return answer


@router.get("/live")
def live(code: str, fight: int):
    """A pull's abilities, read straight from Warcraft Logs: everything that hit the players in it."""
    if rule_tester.report_code(code) != code:
        raise HTTPException(status_code=400, detail={"text": "That is not a report code."})
    data = _ask(lambda: rule_tester.live_pull(_client(), code, fight))
    if data is None:
        raise HTTPException(status_code=404, detail={"text": "Warcraft Logs has no such pull in that report."})
    return {"pull": data["pull"], "abilities": rule_tester.live_abilities(data),
            "events": len(data["events"]), "deaths": len(data["deaths"])}


@router.get("/ability")
def ability(code: str, fight: int, kind: str, ability_id: int, request: Request):
    """One ability's records in a pull read from Warcraft Logs, with what the site's counting does with each."""
    if rule_tester.report_code(code) != code:
        raise HTTPException(status_code=400, detail={"text": "That is not a report code."})
    if kind not in ("damage", "debuff"):
        raise HTTPException(status_code=400, detail={"text": "An ability is damage or a debuff."})
    data = _ask(lambda: rule_tester.live_pull(_client(), code, fight))
    if data is None:
        raise HTTPException(status_code=404, detail={"text": "Warcraft Logs has no such pull in that report."})
    return rule_tester.live_records(data, kind, ability_id, death_limit(request))
