"""The game and admin APIs end to end, on the throwaway edition 'zz' (2 questions a day)."""
from datetime import timedelta

from app.game.schedule import today_in


def make_question(client, admin, prompt, lists):
    r = client.post("/admin/questions", json={"prompt": prompt, "lists": lists}, headers=admin)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def publish_today(client, admin, zz, question_ids):
    day = today_in(zz)
    r = client.put(f"/admin/days/{day}?edition=zz", json={"question_ids": question_ids}, headers=admin)
    assert r.status_code == 200, r.text
    r = client.post(f"/admin/days/{day}/publish?edition=zz", headers=admin)
    assert r.status_code == 200, r.text
    return day


def test_admin_needs_the_token(client):
    assert client.get("/admin/lists").status_code == 401
    assert client.get("/admin/lists", headers={"X-Admin-Token": "nope"}).status_code == 401


def test_no_game_until_a_day_is_published(client, zz):
    assert client.post("/api/play?edition=zz").status_code == 404


def test_a_full_play(client, admin, zz, db):
    q1 = make_question(client, admin, "zz Name a Pakistani film", ["films"])
    q2 = make_question(client, admin, "zz Name a Pakistani TV drama", ["television"])
    day = publish_today(client, admin, zz, [q1, q2])

    state = client.post("/api/play?edition=zz").json()
    assert state == state | {"done": False, "total": 2, "position": 1, "prompt": "zz Name a Pakistani film"}
    r = client.post("/api/play/answer?edition=zz", json={"answer": "Bol"}).json()
    assert r["status"] == "correct" and r["name"] == "Bol" and r["points"] in (10, 30, 60, 85, 100)

    state = client.post("/api/play?edition=zz").json()
    assert state["position"] == 2 and state["history"] == [{"points": r["points"], "status": "correct"}]
    assert client.get("/api/play/results?edition=zz").status_code == 404  # not finished yet

    r = client.post("/api/play/answer?edition=zz", json={"answer": "humsafr"}).json()  # a typo of 7 letters
    assert r["status"] in ("correct", "maybe")
    if r["status"] == "maybe":
        r = client.post("/api/play/answer?edition=zz", json={"confirm": True}).json()
    assert r["status"] == "correct"

    assert client.post("/api/play?edition=zz").json()["done"] is True
    rows = client.get("/api/play/results?edition=zz").json()
    assert [row["status"] for row in rows] == ["correct", "correct"]
    assert client.post("/api/play/answer?edition=zz", json={"answer": "x"}).status_code == 409  # nothing waiting

    # Once played, a day and its questions are history.
    assert client.put(f"/admin/days/{day}?edition=zz", json={"question_ids": [q2, q1]}, headers=admin).status_code == 409
    assert client.post(f"/admin/days/{day}/unpublish?edition=zz", headers=admin).status_code == 409
    body = {"prompt": "zz Name a Pakistani film!", "lists": ["films"]}
    assert client.put(f"/admin/questions/{q1}", json=body, headers=admin).status_code == 409


def test_the_last_published_set_stays_live(client, admin, zz):
    q1 = make_question(client, admin, "zz Name a band member", ["band_members"])
    q2 = make_question(client, admin, "zz Name a bank", ["finance_companies"])
    yesterday = today_in(zz) - timedelta(days=1)
    client.put(f"/admin/days/{yesterday}?edition=zz", json={"question_ids": [q1, q2]}, headers=admin)
    client.post(f"/admin/days/{yesterday}/publish?edition=zz", headers=admin)
    # today: drafted only, so yesterday's set is still the game
    client.put(f"/admin/days/{today_in(zz)}?edition=zz", json={"question_ids": [q2, q1]}, headers=admin)
    days = client.get("/admin/days?edition=zz", headers=admin).json()
    assert days["live"] == str(yesterday)
    assert client.post("/api/play?edition=zz").json()["prompt"] == "zz Name a band member"


def test_day_check_blocks_bad_days(client, admin, zz):
    q = make_question(client, admin, "zz Name a bank", ["finance_companies"])
    day = today_in(zz) + timedelta(days=1)
    client.put(f"/admin/days/{day}?edition=zz", json={"question_ids": [q]}, headers=admin)
    check = client.get(f"/admin/days/{day}/check?edition=zz", headers=admin).json()
    assert not check["ok"] and "1 questions; the edition needs 2" in check["errors"]
    assert client.post(f"/admin/days/{day}/publish?edition=zz", headers=admin).status_code == 422


def test_hand_fixes_survive_and_apply(client, admin, zz, db):
    r = client.post("/admin/lists", json={"slug": "zz_list", "name": "zz test list", "recipe": {}}, headers=admin)
    assert r.status_code == 201, r.text
    q = make_question(client, admin, "zz Name a test thing", ["zz_list"])
    try_ = lambda a: client.post(f"/admin/questions/{q}/try", json={"answer": a}, headers=admin).json()["verdict"]
    assert try_("Zz Gidh Wala") == "wrong"

    added = client.post("/admin/lists/zz_list/overrides", headers=admin,
                        json={"action": "add", "name": "Zz Gidh Wala", "aliases": ["Zz Giddh"]}).json()
    assert try_("zz giddh") == "correct"
    entity = added[0]["entity_id"]

    client.post("/admin/lists/zz_list/overrides", headers=admin, json={"action": "remove", "entity_id": entity})
    assert try_("Zz Gidh Wala") == "wrong"
    assert client.get("/admin/lists/zz_list/answers", headers=admin).json() == []


def test_recipes_are_validated(client, admin, zz):
    bad = {"slug": "zz_bad", "name": "zz bad", "recipe": {"rootz": {"X": 1}}}
    assert client.post("/admin/lists", json=bad, headers=admin).status_code == 422


def test_a_pin_sets_one_answers_tier_on_one_question(client, admin, zz, db):
    # Zardari answers both: famous as a leader (Mamooli by position), pinned Nayab as a caretaker minister
    q1 = make_question(client, admin, "zz Name a Pakistani leader", ["history_leaders"])
    q2 = make_question(client, admin, "zz Name a caretaker minister", ["caretaker_ministers"])
    day = publish_today(client, admin, zz, [q1, q2])
    zardari = db.execute("select id from entities where name = 'Asif Ali Zardari'").fetchone()["id"]
    pins = f"/admin/days/{day}/questions/2/pins?edition=zz"
    assert client.put(pins, json={"entity_id": zardari, "points": 50}, headers=admin).status_code == 422
    not_an_answer = db.execute("select id from entities where name = 'Arshad Nadeem'").fetchone()["id"]
    assert client.put(pins, json={"entity_id": not_an_answer, "points": 85}, headers=admin).status_code == 422
    assert client.put(pins, json={"entity_id": zardari, "points": 85}, headers=admin).status_code == 200

    rows = client.get(f"/admin/days/{day}/questions/2/tiers?edition=zz", headers=admin).json()["rows"]
    row = next(r for r in rows if r["id"] == zardari)
    assert (row["auto"], row["pinned"], row["points"]) == (10, 85, 85)

    client.post("/api/play?edition=zz")
    assert client.post("/api/play/answer?edition=zz", json={"answer": "Asif Ali Zardari"}).json()["points"] == 10
    client.post("/api/play?edition=zz")
    r = client.post("/api/play/answer?edition=zz", json={"answer": "Asif Ali Zardari"}).json()
    assert r.get("points") == 85, r
