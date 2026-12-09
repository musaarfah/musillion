"""Shared request plumbing: a database connection per request, the edition, the player's cookie, admin auth."""
import secrets
import uuid

from fastapi import Depends, HTTPException, Request, Response, Security
from fastapi.security import APIKeyHeader

from ..db import pool
from ..settings import ADMIN_TOKEN, DEFAULT_EDITION, EDITIONS, Edition


def get_conn():
    """One pooled connection per request; committed when the request succeeds, rolled back if it raises."""
    with pool.connection() as conn:
        yield conn


def get_edition(edition: str = DEFAULT_EDITION) -> Edition:
    if edition not in EDITIONS:
        raise HTTPException(404, f"unknown edition {edition!r}")
    return EDITIONS[edition]


COOKIE = "mid"


# shortcut: a browser cookie is the player's identity (clearing it allows a replay); upgrade to accounts
# or device fingerprinting if leaderboards make replays worth preventing.
def read_client_id(request: Request) -> str | None:
    value = request.cookies.get(COOKIE)
    try:
        return str(uuid.UUID(value)) if value else None
    except ValueError:
        return None


def ensure_client_id(request: Request, response: Response) -> str:
    """The browser's id, creating the cookie on its first visit."""
    if existing := read_client_id(request):
        return existing
    new = str(uuid.uuid4())
    response.set_cookie(COOKIE, new, max_age=60 * 60 * 24 * 365, httponly=True, samesite="lax",
                        secure=request.url.scheme == "https", path="/")
    return new


_admin_header = APIKeyHeader(name="X-Admin-Token", auto_error=False, description="The ADMIN_TOKEN from backend/.env")


def require_admin(token: str | None = Security(_admin_header)):
    if not ADMIN_TOKEN or not token or not secrets.compare_digest(token, ADMIN_TOKEN):
        raise HTTPException(401, "admin token missing or wrong")


Conn = Depends(get_conn)
