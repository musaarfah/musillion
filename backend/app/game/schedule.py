"""Which set of questions is live. The live set is the latest PUBLISHED day up to today in the edition's
timezone: if today's set isn't published yet, the previous one stays up. Nothing is ever picked at random."""
from datetime import date, datetime
from zoneinfo import ZoneInfo

from ..settings import Edition


def today_in(edition: Edition, now: datetime | None = None) -> date:
    return (now or datetime.now(ZoneInfo("UTC"))).astimezone(ZoneInfo(edition.timezone)).date()


def live_day(conn, edition: Edition) -> date | None:
    row = conn.execute("""select day from days where edition = %s and status = 'published' and day <= %s
                          order by day desc limit 1""", (edition.id, today_in(edition))).fetchone()
    return row["day"] if row else None


def day_questions(conn, edition: Edition, day: date) -> list[dict]:
    return conn.execute("""select q.id, q.prompt, q.category_ids, q.countries
                           from day_questions dq join questions q on q.id = dq.question_id
                           where dq.edition = %s and dq.day = %s order by dq.position""", (edition.id, day)).fetchall()
