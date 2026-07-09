from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.dependencies import require_auth

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


@router.get("/guide", response_class=HTMLResponse)
def guide(request: Request, _=Depends(require_auth)):
    return templates.TemplateResponse("guide.html", {"request": request, "flash_messages": []})
