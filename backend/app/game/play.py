"""The server owns the game: it serves one question at a time, keeps the clock and checks every answer.
The browser never sees answers, or a question before it is served. A play belongs to one browser (client id)
and one set (plays.day = the set's day), so a set that stays live for two days is still played once."""
from ..catalog.match import check_answer
from ..settings import GRACE_SECONDS, Edition
from .schedule import day_questions, live_day
from .scoring import points_for


class NoGame(Exception):
    """No published set yet for this edition."""


def _find_play(conn, edition: Edition, client_id: str, create: bool):
    day = live_day(conn, edition)
    if day is None:
        raise NoGame
    if create:
        conn.execute("insert into plays (edition, day, client_id) values (%s, %s, %s) on conflict do nothing",
                     (edition.id, day, client_id))
    row = conn.execute("select id, day from plays where edition = %s and day = %s and client_id = %s",
                       (edition.id, day, client_id)).fetchone()
    return row


ROWS = """
select pa.position, pa.status, pa.points, q.prompt, e.name as suggestion,
       greatest(0, %s - extract(epoch from now() - pa.served_at))::float as seconds_left
from play_answers pa
join questions q on q.id = pa.question_id
left join entities e on e.id = pa.suggested_entity_id
where pa.play_id = %s
order by pa.position"""


def start_or_resume(conn, edition: Edition, client_id: str) -> dict:
    """The current state for this browser, starting the play and serving the next question as needed."""
    play = _find_play(conn, edition, client_id, create=True)
    questions = day_questions(conn, edition, play["day"])
    total = len(questions)
    for _ in range(2):
        rows = conn.execute(ROWS, (edition.seconds_per_question, play["id"])).fetchall()
        current = next((r for r in rows if r["status"] in ("pending", "maybe")), None)
        history = [{"points": r["points"], "status": r["status"]} for r in rows if r is not current]
        if current:
            return {"done": False, "total": total, "position": current["position"], "prompt": current["prompt"],
                    "secondsLeft": current["seconds_left"],
                    "suggestion": current["suggestion"] if current["status"] == "maybe" else None,
                    "history": history}
        if len(rows) >= total:
            return {"done": True, "total": total, "history": history}
        # Serve the next question now, so its clock starts when the player sees it. A concurrent request
        # may serve it first; the conflict is ignored and the loop re-reads.
        conn.execute("insert into play_answers (play_id, position, question_id) values (%s, %s, %s) on conflict do nothing",
                     (play["id"], len(rows) + 1, questions[len(rows)]["id"]))
    raise RuntimeError("could not serve the next question")


def answer(conn, edition: Edition, client_id: str, text: str | None, confirm: bool | None) -> dict | None:
    """Answer (or confirm a "did you mean") the current question. None: no question is waiting."""
    with conn.transaction():
        play = _find_play(conn, edition, client_id, create=False)
        if not play:
            return None
        cur = conn.execute("""
            select pa.position, pa.status, pa.suggested_entity_id, pa.suggested_points, q.category_ids, q.countries,
                   extract(epoch from now() - pa.served_at)::float as elapsed
            from play_answers pa join questions q on q.id = pa.question_id
            where pa.play_id = %s and pa.status in ('pending', 'maybe')
            for update of pa""", (play["id"],)).fetchone()
        if not cur:
            return None
        text = (text or "").strip() or None

        def finish(status: str, points: int, entity_id: int | None) -> dict:
            row = conn.execute("""
                update play_answers set status = %s, points = %s, entity_id = %s, answer = coalesce(%s, answer),
                       answered_at = now()
                where play_id = %s and position = %s
                returning (select name from entities where id = %s) as name""",
                (status, points, entity_id, text, play["id"], cur["position"], entity_id)).fetchone()
            return {"status": status, "points": points, "name": row["name"]}

        if cur["elapsed"] > edition.seconds_per_question + GRACE_SECONDS:
            return finish("timeout", 0, None)
        if cur["status"] == "maybe":
            if confirm is True:
                return finish("correct", cur["suggested_points"], cur["suggested_entity_id"])
            if confirm is False:
                return finish("wrong", 0, None)
            return finish("timeout", 0, None)  # the timer ran out before Haan/Nahi
        if not text:
            return finish("timeout", 0, None)  # the browser sends an empty answer when its timer runs out

        def points(m) -> int:  # a pin for this answer on this day's question wins over its position
            pin = conn.execute("""select points from tier_pins where edition = %s and day = %s and position = %s
                                  and entity_id = %s""", (edition.id, play["day"], cur["position"], m.entity_id)).fetchone()
            return pin["points"] if pin else points_for(m.position, m.pool_size)

        verdict = check_answer(conn, cur["category_ids"], cur["countries"], text)
        if verdict["status"] == "correct":
            m = verdict["match"]
            return finish("correct", points(m), m.entity_id)
        if verdict["status"] == "wrong":
            return finish("wrong", 0, None)
        match = verdict["match"]
        conn.execute("""update play_answers set status = 'maybe', answer = %s, suggested_entity_id = %s, suggested_points = %s
                        where play_id = %s and position = %s""",
                     (text, match.entity_id, points(match), play["id"], cur["position"]))
        return {"status": "maybe", "suggestion": match.name}


def results(conn, edition: Edition, client_id: str) -> list[dict] | None:
    """The finished play's answers, or None if this set's play isn't finished (or never started)."""
    play = _find_play(conn, edition, client_id, create=False)
    if not play:
        return None
    total = len(day_questions(conn, edition, play["day"]))
    rows = conn.execute("""
        select q.prompt, pa.answer, e.name, pa.points, pa.status
        from play_answers pa join questions q on q.id = pa.question_id left join entities e on e.id = pa.entity_id
        where pa.play_id = %s order by pa.position""", (play["id"],)).fetchall()
    if len(rows) < total or any(r["status"] in ("pending", "maybe") for r in rows):
        return None
    return rows
