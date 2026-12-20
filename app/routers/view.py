"""What every page shows besides the guild: the difficulty of the pulls (app/difficulty.py)."""
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app import difficulty

router = APIRouter()


class DifficultyRequest(BaseModel):
    difficulty: int


@router.post("/view/difficulty")
def show_difficulty(body: DifficultyRequest, request: Request):
    """Show Heroic or Mythic pulls from now on, for this visitor (kept in their session, as the guild is)."""
    if not difficulty.is_tracked(body.difficulty):
        raise HTTPException(status_code=400, detail="Only Heroic and Mythic pulls are tracked.")
    difficulty.select(body.difficulty, request.session)
    return {"ok": True, "difficulty": int(body.difficulty), "name": difficulty.name(body.difficulty)}
