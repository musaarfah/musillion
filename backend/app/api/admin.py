"""The admin API: write questions, schedule days, build and fix answer lists. Every route needs the
X-Admin-Token header. /docs is the admin console: click Authorize, paste the token."""
from datetime import date

import psycopg
from psycopg.types.json import Jsonb
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field

from ..catalog import match
from ..catalog.build import BuildBusy, apply_overrides, build_list, start_build
from ..catalog.build.recipe import Recipe
from ..game.schedule import live_day, today_in
from ..settings import DATABASE_URL, EDITIONS, MAX_ANSWER_LENGTH, Edition
from .deps import Conn, get_edition, require_admin

router = APIRouter(prefix="/admin", dependencies=[Depends(require_admin)])

SMALL_LIST = 20  # fewer answers than this: the question is probably too hard or the list incomplete
RECENT_DAYS = 60  # a question repeated within this many days gets a warning


def _list_ids(conn, slugs: list[str]) -> list[int]:
    rows = conn.execute("select id, slug from categories where slug = any(%s)", (slugs,)).fetchall()
    if missing := set(slugs) - {r["slug"] for r in rows}:
        raise HTTPException(422, f"unknown lists: {sorted(missing)}")
    return [r["id"] for r in rows]


def _list_id(conn, slug: str) -> int:
    return _list_ids(conn, [slug])[0]


def _answer_count(conn, list_ids: list[int], countries: list[str]) -> int:
    return conn.execute("""select count(distinct e.id) as n from entities e join category_entities ce on ce.entity_id = e.id
                           where ce.category_id = any(%s) and e.countries && %s""", (list_ids, countries)).fetchone()["n"]


# ---------------------------------------------------------------- questions

class QuestionIn(BaseModel):
    prompt: str = Field(min_length=5, max_length=200)
    lists: list[str] = Field(min_length=1, description="Slugs of the answer lists that count.")
    countries: list[str] = Field(["PK"], min_length=1, description="Only answers tagged with one of these count.")
    notes: str | None = None


QUESTION_ROWS = """
select q.id, q.prompt, q.notes, q.countries, q.created_at,
       array(select c.slug from categories c where c.id = any(q.category_ids) order by c.slug) as lists,
       array(select dq.edition || ' ' || dq.day from day_questions dq where dq.question_id = q.id
             order by dq.day) as days
from questions q"""


@router.get("/questions", tags=["questions"])
def list_questions(search: str | None = None, conn=Conn):
    """Every question ever written, newest first, with the days it ran (or is scheduled)."""
    return conn.execute(QUESTION_ROWS + " where %(s)s::text is null or q.prompt ilike '%%' || %(s)s || '%%' order by q.id desc",
                        {"s": search}).fetchall()


@router.get("/questions/{question_id}", tags=["questions"])
def get_question(question_id: int, conn=Conn):
    row = conn.execute(QUESTION_ROWS + " where q.id = %s", (question_id,)).fetchone()
    if not row:
        raise HTTPException(404, "no such question")
    row["answers"] = _answer_count(conn, *_scope(conn, question_id))
    return row


def _scope(conn, question_id: int) -> tuple[list[int], list[str]]:
    row = conn.execute("select category_ids, countries from questions where id = %s", (question_id,)).fetchone()
    if not row:
        raise HTTPException(404, "no such question")
    return row["category_ids"], row["countries"]


@router.post("/questions", tags=["questions"], status_code=201)
def create_question(body: QuestionIn, conn=Conn):
    try:
        row = conn.execute("""insert into questions (prompt, category_ids, countries, notes) values (%s, %s, %s, %s)
                              returning id""", (body.prompt.strip(), _list_ids(conn, body.lists), body.countries,
                                                body.notes)).fetchone()
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "a question with this prompt already exists") from None
    return get_question(row["id"], conn)


@router.put("/questions/{question_id}", tags=["questions"])
def update_question(question_id: int, body: QuestionIn, conn=Conn):
    """Edit a question. Refused once anyone has played it: results must keep showing what was asked."""
    _scope(conn, question_id)
    if conn.execute("select 1 from play_answers where question_id = %s limit 1", (question_id,)).fetchone():
        raise HTTPException(409, "already played: write a new question instead")
    conn.execute("update questions set prompt = %s, category_ids = %s, countries = %s, notes = %s where id = %s",
                 (body.prompt.strip(), _list_ids(conn, body.lists), body.countries, body.notes, question_id))
    return get_question(question_id, conn)


@router.get("/questions/{question_id}/tiers", tags=["questions"])
def tiers(question_id: int, conn=Conn):
    """Every answer to this question with its place by fame and the points it would score, most famous
    first: the manual pass before publishing."""
    rows = match.answer_tiers(conn, *_scope(conn, question_id))
    counts = {}
    for r in rows:
        counts[r["points"]] = counts.get(r["points"], 0) + 1
    return {"answers": len(rows), "per_tier": dict(sorted(counts.items())), "rows": rows}


class TryIn(BaseModel):
    answer: str = Field(min_length=1, max_length=MAX_ANSWER_LENGTH)


@router.post("/questions/{question_id}/try", tags=["questions"])
def try_answer(question_id: int, body: TryIn, conn=Conn):
    """How an answer would be judged, with every close name it was weighed against."""
    return match.explain(conn, *_scope(conn, question_id), body.answer)


# ---------------------------------------------------------------- days

class DayIn(BaseModel):
    question_ids: list[int] = Field(min_length=1, description="In order: position 1 first.")
    notes: str | None = None


def _day(conn, edition: Edition, day: date) -> dict:
    row = conn.execute("""select d.edition, d.day, d.status, d.published_at, d.notes,
                                 (select count(*) from plays p where p.edition = d.edition and p.day = d.day) as plays
                          from days d where d.edition = %s and d.day = %s""", (edition.id, day)).fetchone()
    if not row:
        raise HTTPException(404, "no such day")
    row["questions"] = conn.execute("""select dq.position, q.id, q.prompt from day_questions dq
                                       join questions q on q.id = dq.question_id
                                       where dq.edition = %s and dq.day = %s order by dq.position""",
                                    (edition.id, day)).fetchall()
    return row


@router.get("/days", tags=["days"])
def list_days(edition: Edition = Depends(get_edition), conn=Conn):
    """Every day of the edition, newest first, plus which one is live right now."""
    days = conn.execute("""select d.day, d.status, d.published_at,
                                  (select count(*) from day_questions dq where dq.edition = d.edition and dq.day = d.day) as questions,
                                  (select count(*) from plays p where p.edition = d.edition and p.day = d.day) as plays
                           from days d where d.edition = %s order by d.day desc""", (edition.id,)).fetchall()
    return {"today": today_in(edition), "live": live_day(conn, edition), "days": days}


@router.get("/days/{day}", tags=["days"])
def get_day(day: date, edition: Edition = Depends(get_edition), conn=Conn):
    return _day(conn, edition, day)


@router.put("/days/{day}", tags=["days"])
def set_day(day: date, body: DayIn, edition: Edition = Depends(get_edition), conn=Conn):
    """Create or replace a day's questions (as a draft if new). Refused once anyone has played it."""
    if conn.execute("select 1 from plays where edition = %s and day = %s", (edition.id, day)).fetchone():
        raise HTTPException(409, "already played: this day's questions can't change")
    found = {r["id"] for r in conn.execute("select id from questions where id = any(%s)", (body.question_ids,))}
    if missing := [q for q in body.question_ids if q not in found]:
        raise HTTPException(422, f"unknown questions: {missing}")
    conn.execute("""insert into days (edition, day, notes) values (%s, %s, %s)
                    on conflict (edition, day) do update set notes = excluded.notes""", (edition.id, day, body.notes))
    conn.execute("delete from day_questions where edition = %s and day = %s", (edition.id, day))
    for position, qid in enumerate(body.question_ids, 1):
        conn.execute("insert into day_questions values (%s, %s, %s, %s)", (edition.id, day, position, qid))
    return _day(conn, edition, day)


def check_day(conn, edition: Edition, day: date) -> dict:
    """Problems that block publishing (errors) and things worth a second look (warnings)."""
    d = _day(conn, edition, day)
    errors, warnings = [], []
    if len(d["questions"]) != edition.questions_per_day:
        errors.append(f"{len(d['questions'])} questions; the edition needs {edition.questions_per_day}")
    ids = [q["id"] for q in d["questions"]]
    if len(set(ids)) != len(ids):
        errors.append("the same question is in the day twice")
    for q in d["questions"]:
        n = _answer_count(conn, *_scope(conn, q["id"]))
        q["answers"] = n
        if n == 0:
            errors.append(f"Q{q['position']} has no answers: build its lists first")
        elif n < SMALL_LIST:
            warnings.append(f"Q{q['position']} has only {n} answers")
        recent = conn.execute("""select day from day_questions where question_id = %s and edition = %s and day <> %s
                                 and abs(day - %s) <= %s order by day""",
                              (q["id"], edition.id, day, day, RECENT_DAYS)).fetchall()
        if recent:
            warnings.append(f"Q{q['position']} also runs on {', '.join(str(r['day']) for r in recent)}")
    return {"ok": not errors, "errors": errors, "warnings": warnings, "questions": d["questions"]}


@router.get("/days/{day}/check", tags=["days"])
def check(day: date, edition: Edition = Depends(get_edition), conn=Conn):
    return check_day(conn, edition, day)


@router.post("/days/{day}/publish", tags=["days"])
def publish(day: date, edition: Edition = Depends(get_edition), conn=Conn):
    """Publish a day once its check has no errors. It goes live on its date (or now, if the date has passed
    and no later day is published)."""
    result = check_day(conn, edition, day)
    if not result["ok"]:
        raise HTTPException(422, {"errors": result["errors"]})
    conn.execute("""update days set status = 'published', published_at = coalesce(published_at, now())
                    where edition = %s and day = %s""", (edition.id, day))
    return _day(conn, edition, day) | {"warnings": result["warnings"]}


@router.post("/days/{day}/unpublish", tags=["days"])
def unpublish(day: date, edition: Edition = Depends(get_edition), conn=Conn):
    if _day(conn, edition, day)["plays"]:
        raise HTTPException(409, "already played: it stays published")
    conn.execute("update days set status = 'draft', published_at = null where edition = %s and day = %s",
                 (edition.id, day))
    return _day(conn, edition, day)



# ---------------------------------------------------------------- tiers (the manual pass)

def _slot(conn, edition: Edition, day: date, position: int) -> dict:
    row = conn.execute("""select q.id, q.prompt, q.category_ids, q.countries from day_questions dq
                          join questions q on q.id = dq.question_id
                          where dq.edition = %s and dq.day = %s and dq.position = %s""",
                       (edition.id, day, position)).fetchone()
    if not row:
        raise HTTPException(404, "no question at that position on that day")
    return row


@router.get("/days/{day}/questions/{position}/tiers", tags=["tiers"])
def day_tiers(day: date, position: int, edition: Edition = Depends(get_edition), conn=Conn):
    """Every answer to this day's question with its tier: `auto` by position, `pinned` if you set one,
    `points` is what a player scores. Most famous first."""
    q = _slot(conn, edition, day, position)
    pins = {r["entity_id"]: r["points"] for r in conn.execute(
        "select entity_id, points from tier_pins where edition = %s and day = %s and position = %s",
        (edition.id, day, position))}
    rows = match.answer_tiers(conn, q["category_ids"], q["countries"], pins)
    counts = {}
    for r in rows:
        counts[r["points"]] = counts.get(r["points"], 0) + 1
    return {"question": q["prompt"], "answers": len(rows), "pins": len(pins),
            "per_tier": dict(sorted(counts.items())), "rows": rows}


class PinIn(BaseModel):
    entity_id: int
    points: int = Field(description="10 Mamooli, 30 Maroof, 60 Nadir, 85 Nayab, 100 Yakta")
    note: str | None = None


@router.put("/days/{day}/questions/{position}/pins", tags=["tiers"])
def pin_tier(day: date, position: int, body: PinIn, edition: Edition = Depends(get_edition), conn=Conn):
    """Set one answer's tier on this day's question. Answers already given keep their points."""
    if body.points not in (10, 30, 60, 85, 100):
        raise HTTPException(422, "points must be 10, 30, 60, 85 or 100")
    q = _slot(conn, edition, day, position)
    if not any(r["id"] == body.entity_id for r in match.answer_tiers(conn, q["category_ids"], q["countries"])):
        raise HTTPException(422, "that entity is not an answer to this question")
    conn.execute("""insert into tier_pins (edition, day, position, entity_id, points, note) values (%s, %s, %s, %s, %s, %s)
                    on conflict (edition, day, position, entity_id)
                    do update set points = excluded.points, note = excluded.note, created_at = now()""",
                 (edition.id, day, position, body.entity_id, body.points, body.note))
    return {"ok": True}


@router.delete("/days/{day}/questions/{position}/pins/{entity_id}", tags=["tiers"])
def unpin_tier(day: date, position: int, entity_id: int, edition: Edition = Depends(get_edition), conn=Conn):
    """Back to the position tier."""
    conn.execute("delete from tier_pins where edition = %s and day = %s and position = %s and entity_id = %s",
                 (edition.id, day, position, entity_id))
    return {"ok": True}


# ---------------------------------------------------------------- lists

class ListIn(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9_]{2,40}$")
    name: str = Field(min_length=3, max_length=120)
    recipe: Recipe


@router.get("/lists", tags=["lists"])
def all_lists(conn=Conn):
    return conn.execute("""
        select c.slug, c.name, (select count(*) from category_entities ce where ce.category_id = c.id) as answers,
               b.status as last_build, b.finished_at as last_built
        from categories c
        left join lateral (select status, finished_at from build_runs where category_id = c.id
                           order by started_at desc limit 1) b on true
        order by c.slug""").fetchall()


@router.get("/lists/{slug}", tags=["lists"])
def get_list(slug: str, conn=Conn):
    row = conn.execute("select id, slug, name, recipe, created_at from categories where slug = %s", (slug,)).fetchone()
    if not row:
        raise HTTPException(404, "no such list")
    row["builds"] = conn.execute("""select id, status, started_at, finished_at, total, cardinality(added) as added,
                                           cardinality(removed) as removed, error
                                    from build_runs where category_id = %s order by started_at desc limit 10""",
                                 (row["id"],)).fetchall()
    return row


@router.post("/lists", tags=["lists"], status_code=201)
def create_list(body: ListIn, conn=Conn):
    """A new, empty list. Build it to fill it."""
    try:
        conn.execute("insert into categories (slug, name, recipe) values (%s, %s, %s)",
                     (body.slug, body.name, Jsonb(body.recipe.model_dump(exclude_defaults=True))))
    except psycopg.errors.UniqueViolation:
        raise HTTPException(409, "a list with this slug exists") from None
    return get_list(body.slug, conn)


@router.put("/lists/{slug}", tags=["lists"])
def update_list(slug: str, body: ListIn, conn=Conn):
    """Change a list's name or recipe (the slug in the body must match). Takes effect at the next build."""
    if body.slug != slug:
        raise HTTPException(422, "slugs can't be renamed")
    _list_id(conn, slug)
    conn.execute("update categories set name = %s, recipe = %s where slug = %s",
                 (body.name, Jsonb(body.recipe.model_dump(exclude_defaults=True)), slug))
    return get_list(slug, conn)


@router.get("/lists/{slug}/answers", tags=["lists"])
def list_answers(slug: str, search: str | None = None, limit: int = 200, conn=Conn):
    """The list's answers, most famous first, with every name each is known by."""
    lid = _list_id(conn, slug)
    return conn.execute("""
        select e.id, e.name, e.description, e.pageviews, e.countries, ce.source,
               array(select a.alias from aliases a where a.entity_id = e.id order by a.alias) as aliases
        from category_entities ce join entities e on e.id = ce.entity_id
        where ce.category_id = %(lid)s
          and (%(s)s::text is null or exists (select 1 from aliases a where a.entity_id = e.id
                                              and a.alias_norm like '%%' || mus_norm(%(s)s) || '%%'))
        order by e.pageviews desc nulls last, e.name limit %(limit)s""",
                        {"lid": lid, "s": search, "limit": min(limit, 2000)}).fetchall()


def _run_build(slug: str, run_id: int):
    try:
        build_list(slug, run_id)
    except Exception:
        pass  # recorded on the run; see GET /admin/builds/{id}


@router.post("/lists/{slug}/build", tags=["lists"], status_code=202)
def build(slug: str, background: BackgroundTasks, conn=Conn):
    """Rebuild the list from its recipe in the background (Wikipedia crawls can take minutes).
    Follow it with GET /admin/builds/{id}."""
    lid = _list_id(conn, slug)
    # shortcut: builds run inside the API process; move them to a worker queue if several admins build at once
    with psycopg.connect(DATABASE_URL, autocommit=True) as own:
        try:
            run_id = start_build(own, lid)
        except BuildBusy:
            raise HTTPException(409, "this list is already building") from None
    background.add_task(_run_build, slug, run_id)
    return {"build_id": run_id}


@router.get("/builds/{build_id}", tags=["lists"])
def get_build(build_id: int, conn=Conn):
    """A build's status and exactly which answers it added and removed."""
    row = conn.execute("""select b.*, c.slug from build_runs b join categories c on c.id = b.category_id
                          where b.id = %s""", (build_id,)).fetchone()
    if not row:
        raise HTTPException(404, "no such build")
    return row


# ---------------------------------------------------------------- hand fixes

class OverrideIn(BaseModel):
    action: str = Field(pattern="^(add|remove)$")
    entity_id: int | None = Field(None, description="An existing answer (see /lists/{slug}/answers or /entities).")
    name: str | None = Field(None, max_length=120, description="To add something not in the catalog: its name...")
    aliases: list[str] = Field([], description="...and other spellings people type.")
    countries: list[str] = ["PK"]
    note: str | None = None


@router.get("/lists/{slug}/overrides", tags=["fixes"])
def overrides(slug: str, conn=Conn):
    return conn.execute("""select o.id, o.action, o.entity_id, e.name, o.note, o.created_at
                           from list_overrides o join entities e on e.id = o.entity_id
                           where o.category_id = %s order by o.created_at desc""", (_list_id(conn, slug),)).fetchall()


@router.post("/lists/{slug}/overrides", tags=["fixes"], status_code=201)
def add_override(slug: str, body: OverrideIn, conn=Conn):
    """Add a missing answer or remove a wrong one. Applies now and after every rebuild."""
    lid = _list_id(conn, slug)
    entity_id = body.entity_id
    if entity_id is None:
        if not body.name or body.action != "add":
            raise HTTPException(422, "give entity_id, or a name to add a new answer")
        entity_id = conn.execute("""insert into entities (name, countries) values (%s, %s)
                                    on conflict (lower(name)) where wiki_pageid is null do update set name = excluded.name
                                    returning id""", (body.name.strip(), body.countries)).fetchone()["id"]
        for alias in {body.name.strip(), *body.aliases}:
            conn.execute("""insert into aliases (entity_id, alias, source) values (%s, %s, 'manual')
                            on conflict do nothing""", (entity_id, alias.strip()))
    elif not conn.execute("select 1 from entities where id = %s", (entity_id,)).fetchone():
        raise HTTPException(404, "no such entity")
    conn.execute("""insert into list_overrides (category_id, entity_id, action, note) values (%s, %s, %s, %s)
                    on conflict (category_id, entity_id) do update set action = excluded.action, note = excluded.note""",
                 (lid, entity_id, body.action, body.note))
    with conn.cursor() as cur:
        apply_overrides(cur, lid)
    return overrides(slug, conn)


@router.delete("/overrides/{override_id}", tags=["fixes"])
def delete_override(override_id: int, conn=Conn):
    """Undo a hand fix. An undone 'add' leaves the list now; an undone 'remove' comes back at the next build."""
    row = conn.execute("delete from list_overrides where id = %s returning category_id, entity_id, action",
                       (override_id,)).fetchone()
    if not row:
        raise HTTPException(404, "no such override")
    if row["action"] == "add":
        conn.execute("delete from category_entities where category_id = %s and entity_id = %s and source = 'manual'",
                     (row["category_id"], row["entity_id"]))
    return {"deleted": override_id}


class AliasIn(BaseModel):
    alias: str = Field(min_length=2, max_length=120)


@router.get("/entities", tags=["fixes"])
def search_entities(search: str, conn=Conn):
    """Find any answer in the catalog by any of its names, with the lists it's in."""
    return conn.execute("""
        select e.id, e.name, e.description, e.countries,
               array(select c.slug from category_entities ce join categories c on c.id = ce.category_id
                     where ce.entity_id = e.id order by c.slug) as lists,
               array(select a.alias from aliases a where a.entity_id = e.id order by a.alias) as aliases
        from entities e
        where exists (select 1 from aliases a where a.entity_id = e.id and a.alias_norm %% mus_norm(%(s)s))
           or e.name ilike '%%' || %(s)s || '%%'
        order by e.pageviews desc nulls last limit 50""",
                        {"s": search}).fetchall()


@router.post("/entities/{entity_id}/aliases", tags=["fixes"], status_code=201)
def add_alias(entity_id: int, body: AliasIn, conn=Conn):
    """Teach the catalog another name for an answer (a nickname, a common misspelling)."""
    if not conn.execute("select 1 from entities where id = %s", (entity_id,)).fetchone():
        raise HTTPException(404, "no such entity")
    conn.execute("insert into aliases (entity_id, alias, source) values (%s, %s, 'manual') on conflict do nothing",
                 (entity_id, body.alias.strip()))
    return conn.execute("select alias, source from aliases where entity_id = %s order by alias", (entity_id,)).fetchall()


@router.post("/cleanup", tags=["fixes"])
def cleanup(conn=Conn):
    """Delete answers that are in no list, have no hand fix and were never given by a player."""
    n = conn.execute("""
        delete from entities e
        where not exists (select 1 from category_entities ce where ce.entity_id = e.id)
          and not exists (select 1 from list_overrides o where o.entity_id = e.id)
          and not exists (select 1 from play_answers pa where e.id in (pa.entity_id, pa.suggested_entity_id))""").rowcount
    return {"deleted": n}


@router.get("/editions", tags=["days"])
def editions():
    return list(EDITIONS.values())
