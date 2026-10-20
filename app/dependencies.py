from fastapi import Request


def flash(request: Request, message: str, category: str = "info") -> None:
    msgs = request.session.setdefault("flash_messages", [])
    msgs.append({"message": message, "category": category})


def pop_flash(request: Request) -> list[dict]:
    return request.session.pop("flash_messages", [])
