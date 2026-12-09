"""Judging an answer: the question's answers that look closest (SQL), then the verdict rules (pure Python).
Every signal is measured on the normalized answer (mus_norm) against each name, both in full and with generic
words dropped (mus_core: "mezan bank" -> "mezan"), keeping the best per entity."""
from dataclasses import asdict, dataclass

from ..game.scoring import points_for

ACCEPT = 0.6  # whole-name similarity good enough to count as correct...
CLEAR_LEAD = 0.1  # ...if it beats the next name by this much
SUGGEST = 0.4  # whole-name similarity worth a "did you mean"
PART_SUGGEST = 0.6  # part-of-name similarity worth a "did you mean"
MIN_FUZZY_LENGTH = 4  # shorter answers are never accepted fuzzily


@dataclass
class Candidate:
    entity_id: int
    name: str
    exact: bool = False  # the answer IS one of its names (in full or without generic words)
    edits: int = 99  # fewest letter edits between the answer and one of its names
    full: float = 0.0  # best trigram similarity to a whole name, 0..1
    part: float = 0.0  # best similarity to some part of a name ("nusrat fatah" in "nusrat fateh ali khan")
    word: bool = False  # the answer is whole word(s) of a name ("atif" in "atif aslam")
    rank: float | None = 0.5  # fame among the question's answers: 0 = most famous .. 1; None = no article
    position: int | None = None  # place among the question's answers, 1 = most famous; None = no article
    pool_size: int | None = None  # how many of the question's answers have a place


def allowed_edits(length: int) -> int:
    """Letter edits forgiven automatically: 1 from 5 letters, 2 from 8. Fewer letters must be spelled right."""
    return 2 if length >= 8 else 1 if length >= 5 else 0


def _fame(c: Candidate) -> float:
    return 2 if c.rank is None else c.rank


def _most_famous(cs: list[Candidate]) -> Candidate:
    return min(cs, key=_fame)


def decide(candidates: list[Candidate], answer_length: int) -> dict:
    """Rules in order; the first that applies decides. A partial name is never accepted without asking.
    Returns {"status": "correct" | "maybe", "match": Candidate} or {"status": "wrong"}."""
    exact = [c for c in candidates if c.exact]
    if exact:
        return {"status": "correct", "match": _most_famous(exact)}

    # A small typo of one specific name. Two names equally close: ask about the more famous.
    allowed = allowed_edits(answer_length)
    typos = [c for c in candidates if c.edits <= allowed]
    if allowed > 0 and typos:
        fewest = min(c.edits for c in typos)
        closest = [c for c in typos if c.edits == fewest]
        return {"status": "correct" if len(closest) == 1 else "maybe", "match": _most_famous(closest)}

    by_full = sorted(candidates, key=lambda c: (-c.full, _fame(c)))
    top = by_full[0] if by_full else None
    lead = top.full - (by_full[1].full if len(by_full) > 1 else 0) if top else 0
    if top and answer_length >= MIN_FUZZY_LENGTH and top.full >= ACCEPT and lead >= CLEAR_LEAD:
        return {"status": "correct", "match": top}

    # First or last name only ("atif", "state bank"): ask about the most famous name containing it.
    # Checked before loose look-alikes: the answer is literally in these names.
    words = [c for c in candidates if c.word]
    if words:
        return {"status": "maybe", "match": _most_famous(words)}
    if top and top.full >= SUGGEST:
        return {"status": "maybe", "match": top}

    # A misspelt part of a longer name ("nusrat fatah"): ask.
    parts = sorted((c for c in candidates if c.part >= PART_SUGGEST), key=lambda c: (-c.part, _fame(c)))
    if parts:
        return {"status": "maybe", "match": parts[0]}
    return {"status": "wrong"}


# Every name among the question's answers (its lists, limited to its countries) scored against the answer,
# best per entity, with each entity's fame rank among those same answers. Fame = Wikipedia pageviews, then
# the number of names an article is known by. No article: rank null (rarest). A question has a few thousand
# names at most, so scoring all of them per answer is cheap.
# The question's answers (its lists, limited to its countries) and each one's place by fame. Shared by
# matching and the admin tier view so both rank identically.
POOL = """pool as (
  select e.id, e.name, e.description, e.pageviews, e.wiki_pageid,
         (select count(*) from aliases a2 where a2.entity_id = e.id) as n_aliases
  from entities e
  where e.countries && %(countries)s::text[]
    and exists (select 1 from category_entities ce where ce.entity_id = e.id and ce.category_id = any(%(lists)s::int[]))
),
ranked as (
  select id, percent_rank() over w as rank, row_number() over w as position, count(*) over () as pool_size
  from pool where wiki_pageid is not null
  window w as (order by pageviews desc nulls last, n_aliases desc, id)
)"""

CANDIDATES = """
with n as (select mus_norm(%(answer)s) as v),
-- v: the answer normalized; c: the same without generic words ("operation gibraltar" -> "gibraltar")
q as (select v, coalesce(mus_core(v), v) as c from n),
""" + POOL + """,
scored as (
  -- Whole-name signals compare the forms without generic words on both sides, so a shared
  -- "operation" or "bank" can't make two different names look alike.
  select a.entity_id,
         bool_or(a.alias_norm = q.v or coalesce(a.alias_core, a.alias_norm) = q.c) as exact,
         min(least(
           case when length(a.alias_norm) <= 100 then levenshtein(a.alias_norm, q.v) else 999 end,
           case when length(coalesce(a.alias_core, a.alias_norm)) <= 100
                then levenshtein(coalesce(a.alias_core, a.alias_norm), q.c) else 999 end)) as edits,
         max(similarity(coalesce(a.alias_core, a.alias_norm), q.c)) as full_sim,
         max(word_similarity(q.v, a.alias_norm)) as part_sim,
         bool_or(position(' ' || q.v || ' ' in ' ' || a.alias_norm || ' ') > 0) as word
  from aliases a join pool p on p.id = a.entity_id, q
  where q.v <> ''
    -- every number in the answer must be in the name: "1971 war" is not the 1947 war
    and not exists (select 1 from regexp_split_to_table(q.v, ' ') t
                    where t ~ '^[0-9]+$' and position(' ' || t || ' ' in ' ' || a.alias_norm || ' ') = 0)
  group by a.entity_id
),
-- Keep the best few by EACH signal (ties broken by fame), so every rule in decide() sees its own leaders.
leaders as (
  select p.id, p.name, s.*, r.rank, r.position, r.pool_size,
         row_number() over (order by s.exact desc, r.rank nulls last) as by_exact,
         row_number() over (order by s.edits, r.rank nulls last) as by_edits,
         row_number() over (order by s.full_sim desc, r.rank nulls last) as by_full,
         row_number() over (order by s.word desc, r.rank nulls last) as by_word,
         row_number() over (order by s.part_sim desc, r.rank nulls last) as by_part
  from scored s join pool p on p.id = s.entity_id left join ranked r on r.id = p.id
)
select id, name, exact, edits, full_sim, part_sim, word, rank, position, pool_size
from leaders"""


def candidates(conn, list_ids: list[int], countries: list[str], answer: str) -> tuple[list[Candidate], int]:
    # prepare=False: a prepared statement soon switches to Postgres' generic plan, ~10x slower for this query
    rows = conn.execute(CANDIDATES, {"answer": answer, "lists": list_ids, "countries": countries},
                        prepare=False).fetchall()
    length = conn.execute("select length(mus_norm(%s)) as n", (answer,)).fetchone()["n"]
    cs = [Candidate(entity_id=r["id"], name=r["name"], exact=r["exact"], edits=int(r["edits"]),
                    full=float(r["full_sim"]), part=float(r["part_sim"]), word=r["word"],
                    rank=None if r["rank"] is None else float(r["rank"]),
                    position=r["position"], pool_size=r["pool_size"]) for r in rows]
    return cs, length


def check_answer(conn, list_ids: list[int], countries: list[str], answer: str) -> dict:
    return decide(*candidates(conn, list_ids, countries, answer))


def explain(conn, list_ids: list[int], countries: list[str], answer: str) -> dict:
    """For the admin: the verdict plus every candidate it was chosen from."""
    cs, length = candidates(conn, list_ids, countries, answer)
    verdict = decide(cs, length)
    return {"verdict": verdict["status"], "match": verdict.get("match") and asdict(verdict["match"]),
            "normalized_length": length, "candidates": [asdict(c) for c in cs]}


def answer_tiers(conn, list_ids: list[int], countries: list[str], pins: dict[int, int] | None = None) -> list[dict]:
    """Every answer to a question with its place and the points it scores, most famous first. pins
    (entity id -> points, from tier_pins) override the position tier; `auto` keeps the position tier."""
    rows = conn.execute("with " + POOL + """
        select p.id, p.name, p.description, p.pageviews, r.position, r.pool_size
        from pool p left join ranked r on r.id = p.id
        order by r.position nulls last, p.name""", {"lists": list_ids, "countries": countries},
                        prepare=False).fetchall()
    for r in rows:
        r["auto"] = points_for(r["position"], r["pool_size"])
        r["pinned"] = (pins or {}).get(r["id"])
        r["points"] = r["pinned"] or r["auto"]
    return rows
