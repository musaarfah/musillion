"""The public game API, used by the Next.js frontend (proxied as /api/*)."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ..game import play
from ..settings import MAX_ANSWER_LENGTH, Edition
from .deps import Conn, ensure_client_id, get_edition, read_client_id

router = APIRouter(prefix="/api/play", tags=["game"])


class AnswerIn(BaseModel):
    """{"answer": "fawad khan"}, or after a "did you mean": {"confirm": true | false}."""
    answer: str | None = Field(None, max_length=MAX_ANSWER_LENGTH)
    confirm: bool | None = None


@router.post("")
def start(request: Request, response: Response, conn=Conn, edition: Edition = Depends(get_edition)):
    """Start or resume this browser's play of the live set: the current question (serving the next one if
    needed) or done."""
    client_id = ensure_client_id(request, response)
    try:
        return play.start_or_resume(conn, edition, client_id)
    except play.NoGame:
        raise HTTPException(404, "no game published yet") from None


@router.post("/answer")
def answer(body: AnswerIn, request: Request, conn=Conn, edition: Edition = Depends(get_edition)):
    client_id = read_client_id(request)
    if not client_id:
        raise HTTPException(400, "no player cookie: start a play first")
    try:
        result = play.answer(conn, edition, client_id, body.answer, body.confirm)
    except play.NoGame:
        raise HTTPException(404, "no game published yet") from None
    if result is None:
        raise HTTPException(409, "no question waiting for an answer")
    return result


@router.get("/results")
def results(request: Request, conn=Conn, edition: Edition = Depends(get_edition)):
    """The finished play's answers; 404 if this browser hasn't finished the live set."""
    client_id = read_client_id(request)
    try:
        rows = play.results(conn, edition, client_id) if client_id else None
    except play.NoGame:
        rows = None
    if rows is None:
        raise HTTPException(404, "no finished play")
    return rows
