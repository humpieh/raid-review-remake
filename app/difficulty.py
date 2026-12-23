"""The difficulty of the pulls the app shows: Heroic and Mythic.

Pulls are imported for every difficulty in TRACKED (until 2026-12-20 for Mythic alone). A mechanic tracked
for a boss (app/mechanics.py) is tracked on each of them unless its definition names difficulties of its own
(`difficulties`), so a new ability's numbers come in for both from the day it is tracked.

The pages show one difficulty at a time: the one the visitor picked in the sidebar's switch, kept in their
session as the guild is. A page's database session doesn't see the other difficulty's pulls at all
(only_the_shown_difficulty, which get_db switches on), so no page has to ask for it and none can forget to.
Imports and background work use sessions of their own and see everything.
"""
from contextvars import ContextVar, Token
from typing import Optional

from sqlalchemy import event, func
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, with_loader_criteria

from app.models import Fight, Report, Tier

# Warcraft Logs' difficulty ids for a raid (the `difficulty` of each of a report's fights).
MYTHIC = 5
HEROIC = 4
TRACKED = (HEROIC, MYTHIC)        # imported, and in this order on the switch
NAMES = {3: "Normal", HEROIC: "Heroic", MYTHIC: "Mythic"}   # said by name, never by number
DEFAULT = MYTHIC                  # looked at until the visitor picks
SESSION_KEY = "difficulty"

_request_view: ContextVar[Optional[int]] = ContextVar("raidreview_difficulty", default=None)


def name(difficulty: Optional[int]) -> str:
    return NAMES.get(difficulty, f"difficulty {difficulty}")


def is_tracked(value) -> bool:
    try:
        return int(value) in TRACKED
    except (TypeError, ValueError):
        return False


def of_pulls(pulls) -> str:
    """'3 Mythic pulls', '5 Heroic pulls', '2 Heroic, 3 Mythic pulls' for fights as Warcraft Logs sends them
    (dicts) or as they are stored (Fight rows). A stand-in without a difficulty stands for a Mythic pull."""
    counts: dict[int, int] = {}
    for pull in pulls:
        got = pull.get("difficulty") if isinstance(pull, dict) else getattr(pull, "difficulty", None)
        counts[got or MYTHIC] = counts.get(got or MYTHIC, 0) + 1
    listed = [f"{counts[d]} {name(d)}" for d in TRACKED if counts.get(d)]
    return ", ".join(listed or [str(len(list(pulls)))]) + " pulls"


# --- What the visitor looks at -----------------------------------------------------------------------------------

def use(view: Optional[int]) -> Token:
    """Make this difficulty the shown one until forget. Returns the token forget needs."""
    return _request_view.set(int(view) if is_tracked(view) else None)


def forget(token: Token) -> None:
    _request_view.reset(token)


def current_id() -> int:
    """The difficulty this request shows."""
    return _request_view.get() or DEFAULT


def select(difficulty: int, session) -> None:
    """Show this difficulty from now on, for this visitor."""
    session[SESSION_KEY] = int(difficulty)


@event.listens_for(Session, "do_orm_execute")
def only_the_shown_difficulty(state) -> None:
    """A session told which difficulty to show (a page's; get_db tells it) doesn't see the other's pulls:
    the condition goes onto every select that involves fights, joins and subqueries included."""
    shown = state.session.info.get("difficulty_view")
    if shown and state.is_select:
        state.statement = state.statement.options(
            with_loader_criteria(Fight, Fight.difficulty == shown, include_aliases=True))


def shown(db: Session) -> Optional[int]:
    """The difficulty this session shows, or None when it sees every difficulty (imports, the desktop's
    background work). For queries that don't load Fight rows (a boss list, a night list), where
    only_the_shown_difficulty's loader criteria has nothing to go on."""
    return db.info.get("difficulty_view")


def _pull_counts(db: Session) -> dict[int, int]:
    """Pulls per difficulty in the guild's current tier, counting every difficulty whatever the session is
    shown (a page's session sees one: only_the_shown_difficulty)."""
    shown, db.info["difficulty_view"] = db.info.get("difficulty_view"), None
    try:
        tier = db.query(Tier).filter(Tier.is_current == True).first()   # noqa: E712
        if not tier:
            return {}
        return dict(db.query(Fight.difficulty, func.count(Fight.id))
                    .join(Report, Report.id == Fight.report_id)
                    .filter(Report.tier_id == tier.id, Fight.difficulty.in_(TRACKED))
                    .group_by(Fight.difficulty).all())
    finally:
        db.info["difficulty_view"] = shown


def nav(db: Optional[Session] = None) -> dict:
    """The switch in the sidebar: the difficulty shown, and how many pulls each difficulty has in the shown
    guild's current tier. Counted with the page's session when it is given, else with a session of its own;
    a guild whose database isn't there yet shows no counts."""
    counts: dict[int, int] = {}
    try:
        if db is not None:
            counts = _pull_counts(db)
        else:
            from app import guilds
            from app.database import session_for
            if guilds.current_id():
                with session_for(guilds.current_id()) as own:
                    counts = _pull_counts(own)
    except SQLAlchemyError:
        counts = {}
    shown = current_id()
    return {"current": shown, "name": name(shown),
            "options": [{"id": d, "name": name(d), "pulls": counts.get(d, 0)} for d in TRACKED]}
