"""mus_norm(): the one spelling rule set, in Postgres."""
import pytest

SAME = [("Fawaad Khan", "Fawad Khan"), ("Hussein", "Husain"), ("Husain", "Hussain"), ("Mohammad Ali", "Muhammad Ali"),
        ("Md. Ali", "Muhammad Ali"), ("The Strings", "Strings")]


@pytest.mark.parametrize("a,b", SAME)
def test_same(db, a, b):
    assert db.execute("select mus_norm(%s) = mus_norm(%s) as same", (a, b)).fetchone()["same"]


@pytest.mark.parametrize("raw,norm", [("Nusrat Fateh Ali Khan", "nusrat fateh ali khan"),
                                      ("  Beyoncé & Co. ", "beyonce and co"), ("نصرت", ""), (None, "")])
def test_norm(db, raw, norm):
    assert db.execute("select mus_norm(%s::text) as n", (raw,)).fetchone()["n"] == norm


def test_core_drops_generic_words(db):
    assert db.execute("select mus_core(mus_norm('Meezan Bank Limited')) as c").fetchone()["c"] == "mezan"
