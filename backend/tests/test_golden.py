"""Real answers players type, with the verdict each should get. Runs on the seeded catalog, so it catches
matcher changes and catalog changes (a rebuild that drops an answer). Add a line whenever a real answer is
judged wrong. Expected: "wrong", or "<status>:<name>"; "a | b" allows either (order depends on fame data)."""
import pytest

from app.catalog.match import check_answer

GOLDEN = [
    ('war or battle', 'kargil', 'correct:Kargil War'),
    ('war or battle', '1965 war', 'correct:India–Pakistan war of 1965'),
    ('war or battle', '1971 war', 'maybe:India–Pakistan war of 1971 | maybe:Bangladesh Liberation War'),  # two 1971 wars: ask
    ('war or battle', 'chawinda', 'correct:Battle of Chawinda'),
    ('war or battle', 'zarb e azb', 'correct:Operation Zarb-e-Azb'),
    ('war or battle', 'siachen', 'correct:Siachen conflict'),
    ('war or battle', 'palassey', 'wrong'),  # Plassey (1757) predates Pakistan
    ('war or battle', 'operation gibraltar', 'wrong'),  # not in the catalog: must not match another "operation"
    ('war or battle', 'pizza', 'wrong'),
    ('bank or finance', 'meeza', 'maybe:Meezan Bank'),
    ('bank or finance', 'meezan', 'correct:Meezan Bank'),
    ('bank or finance', 'meezan bank', 'correct:Meezan Bank'),
    ('bank or finance', 'hbl', 'correct:Habib Bank Limited'),
    ('bank or finance', 'habib bank', 'correct:Habib Bank Limited'),
    ('bank or finance', 'alfalah', 'correct:Bank Alfalah'),
    ('bank or finance', 'askari', 'correct:Askari Bank'),
    ('bank or finance', 'faysal', 'correct:Faysal Bank'),
    ('bank or finance', 'state bank', 'maybe:State Bank of Pakistan'),
    ('bank or finance', 'fawad khan', 'wrong'),
    ('singer, musician', 'atif', 'maybe:Atif Aslam'),  # first name only, found via band members
    ('singer, musician', 'atif aslam', 'correct:Atif Aslam'),
    ('singer, musician', 'nusrat', 'maybe:Nusrat Fateh Ali Khan'),
    ('singer, musician', 'nusrat fatah ali khan', 'correct:Nusrat Fateh Ali Khan'),
    ('singer, musician', 'abida perveen', 'correct:Abida Parveen'),
    ('singer, musician', 'strings', 'correct:Strings'),
    ('singer, musician', 'vital signs', 'correct:Vital Signs'),
    ('singer, musician', 'rahat fateh ali', 'correct:Rahat Fateh Ali Khan'),
    ('singer, musician', 'nazia hassan', 'correct:Nazia Hassan'),
    ('singer, musician', 'jal', 'correct:Jal'),
    ('singer, musician', 'mehdi hassan', 'correct:Mehdi Hassan'),
    ('singer, musician', 'mehdi hasan', 'correct:Mehdi Hassan'),
    ('member of a Pakistani band', 'fawad khan', 'correct:Fawad Khan'),
    ('member of a Pakistani band', 'fawaad khan', 'correct:Fawad Khan'),
    ('member of a Pakistani band', 'faisal kapadia', 'correct:Faisal Kapadia'),
    ('member of a Pakistani band', 'salman ahmad', 'correct:Salman Ahmad'),
    ('member of a Pakistani band', 'xulfi', 'correct:Xulfi Khan'),
    ('Pakistani film', 'bol', 'correct:Bol'),
    ('Pakistani film', 'khuda kay liye', 'correct:In the Name of God'),
    ('Pakistani film', 'maula jatt', 'correct:The Legend of Maula Jatt'),
    ('Pakistani film', 'jawani phir nahi ani', 'correct:Jawani Phir Nahi Ani'),
    ('Pakistani film', 'joyland', 'correct:Joyland'),
    ('Pakistani film', 'pizza', 'wrong'),
    ('TV drama', 'hum tv', 'correct:Hum TV'),
    ('TV drama', 'humsafar', 'correct:Humsafar'),
    ('TV drama', 'mere pass tum ho', 'correct:Meray Paas Tum Ho'),
    ('TV drama', 'ptv', 'correct:Pakistan Television Corporation'),
    ('TV drama', 'ary digital', 'correct:ARY Digital'),
    ('TV drama', 'tanhaiyan', 'correct:Tanhaiyaan'),
    ('tech company', 'systems', 'correct:Systems Limited'),
    ('tech company', 'systems limited', 'correct:Systems Limited'),
    ('leader or Pakistan Movement', 'allama iqbal', 'correct:Muhammad Iqbal'),
    ('leader or Pakistan Movement', 'muhammad ali jinnah', 'correct:Muhammad Ali Jinnah'),
    ('leader or Pakistan Movement', 'mohammad ali jinah', 'correct:Muhammad Ali Jinnah'),
    ('leader or Pakistan Movement', 'quaid e azam', 'correct:Muhammad Ali Jinnah'),
    ('leader or Pakistan Movement', 'jinnah', 'correct:Muhammad Ali Jinnah'),  # his common name: a Wikipedia redirect,
    ('leader or Pakistan Movement', 'liaqat ali khan', 'correct:Liaquat Ali Khan'),
    ('leader or Pakistan Movement', 'fatima jinnah', 'correct:Fatima Jinnah'),
    ('leader or Pakistan Movement', 'imran khan', 'correct:Imran Khan'),
    ('leader or Pakistan Movement', 'benazir', 'correct:Benazir Bhutto'),
]


@pytest.mark.parametrize("question,answer,expected", GOLDEN)
def test_golden(db, question, answer, expected):
    q = db.execute("select category_ids, countries from questions where prompt like %s order by length(prompt) limit 1", (f"%{question}%",)).fetchone()
    v = check_answer(db, q["category_ids"], q["countries"], answer)
    got = "wrong" if v["status"] == "wrong" else f"{v['status']}:{v['match'].name}"
    assert got in expected.split(" | ")
