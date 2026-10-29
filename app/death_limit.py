"""Wipe limit: how many deaths lose a pull. The agreed rule is 2 (docs/data-rules.md); the owner can view
the stats at 1-5 from the filter bar (owner, 2026-10-29), kept in a session cookie. The import stores
the first MAX_DEATH_LIMIT deaths and the defensives up to that many death events, so every limit is
cut at query time with the filters below."""
from fastapi import Request
from sqlalchemy import and_, func, or_

from app.models import CastEvent, Death, Fight

DEFAULT_DEATH_LIMIT = 2
MAX_DEATH_LIMIT = 5
DEATH_LIMITS = range(1, MAX_DEATH_LIMIT + 1)
COOKIE = "rr_deaths"


def death_limit(request: Request) -> int:
    """FastAPI dependency: the limit picked in the filter bar (cookie), else the agreed 2."""
    raw = request.cookies.get(COOKIE, "")
    return int(raw) if raw.isdigit() and int(raw) in DEATH_LIMITS else DEFAULT_DEATH_LIMIT


def _lost_from():
    return func.coalesce(Fight.lost_from_deaths, 1)   # none stored: the trigger counts at every limit


def trigger_counts(limit: int):
    """Fight filter: lost to a wipe trigger at this limit (it came before the limit-th death)."""
    return and_(Fight.lost_at_ms.isnot(None), _lost_from() <= limit)


def _before_trigger(time_col, limit: int):
    return or_(Fight.lost_at_ms.is_(None), _lost_from() > limit, time_col <= Fight.lost_at_ms)


def counted_deaths(limit: int):
    """Death filter (Fight joined): the deaths that count at this limit. Not wipe-wipes / raid-wipe
    mechanics, among the first `limit` (a Spirit of Redemption only before the limit-th death), and
    not after a wipe trigger that lost the pull first."""
    return and_(Death.is_wipe_wipe == False, Death.counts_from <= limit, _before_trigger(Death.time_ms, limit))


def counted_casts(limit: int):
    """CastEvent filter (Fight joined): defensives / pots up to the limit-th death *event* (a battle-rezzed
    player dying again counts twice: the defensives cutoff, kept on purpose) and a wipe trigger."""
    return and_(CastEvent.deaths_before < limit, _before_trigger(CastEvent.time_ms, limit))
