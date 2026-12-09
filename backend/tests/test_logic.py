"""Pure rules: the verdict, points, the day boundary."""
from datetime import datetime, timezone

from app.catalog.match import Candidate, decide
from app.game.schedule import today_in
from app.game.scoring import points_for
from app.settings import EDITIONS


def c(name, **kw):
    return Candidate(entity_id=len(name), name=name, **kw)


def verdict(cs, length):
    v = decide(cs, length)
    return "wrong" if v["status"] == "wrong" else f"{v['status']}:{v['match'].name}"


def test_exact_prefers_the_more_famous_namesake():
    assert verdict([c("Bol", exact=True)], 3) == "correct:Bol"
    assert verdict([c("Ali (rare)", exact=True, rank=0.9), c("Ali (famous)", exact=True, rank=0.1)], 3) == "correct:Ali (famous)"


def test_typos():
    assert verdict([c("Plassey", edits=1)], 7) == "correct:Plassey"  # one letter forgiven from 5 letters
    assert verdict([c("Ahmed", edits=1, rank=0.8), c("Ahmad", edits=1, rank=0.2)], 5) == "maybe:Ahmad"  # tie: ask
    assert verdict([c("Asif", edits=1, full=0.25)], 4) == "wrong"  # short answers must be spelled right


def test_whole_name_similarity():
    assert verdict([c("Fawad Khan", full=0.7), c("Fawad Ali", full=0.4)], 9) == "correct:Fawad Khan"
    assert verdict([c("Fawad Khan", full=0.7), c("Fawad Ali", full=0.65)], 9) == "maybe:Fawad Khan"


def test_partial_names_ask():
    atif = [c("Asif", edits=1), c("Atif Aslam", word=True, rank=0.1), c("Atif Ahmed", word=True, rank=0.7)]
    assert verdict(atif, 4) == "maybe:Atif Aslam"
    assert verdict([c("Nusrat Fateh Ali Khan", full=0.35, part=0.7)], 11) == "maybe:Nusrat Fateh Ali Khan"


def test_rejects():
    assert verdict([c("Strings", full=0.3, part=0.4)], 6) == "wrong"
    assert verdict([], 6) == "wrong"


def test_points_by_position():
    # the top 5 are Mamooli in any list; past that, tiers by share of the list
    assert [points_for(p, 400) for p in (1, 5, 6, 60, 61, 160, 161, 300, 301, 400)] == \
        [10, 10, 30, 30, 60, 60, 85, 85, 100, 100]
    assert points_for(5, 6) == 10 and points_for(6, 6) == 100  # a tiny list: top 5, then the rest
    assert points_for(41, 173) == 60  # Jofra Archer among Babar's dismissers: Nadir, no longer Mamooli
    assert points_for(10, 400) == 30  # In the Name of God among pre-2010 films: Maroof
    assert points_for(None, 400) == 100  # no Wikipedia article: rarest


def test_day_flips_at_karachi_midnight():
    pk = EDITIONS["pk"]
    assert str(today_in(pk, datetime(2026, 1, 1, 18, 59, tzinfo=timezone.utc))) == "2026-01-01"
    assert str(today_in(pk, datetime(2026, 1, 1, 19, 0, tzinfo=timezone.utc))) == "2026-01-02"
