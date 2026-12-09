"""Wikipedia parsing: no network or database."""
from app.catalog.build.wikipedia import parse_cabinet, parse_members, strip_qualifier


wikitext = """{{Infobox musical artist
| name = Entity Paradigm
| current_members = {{hlist|[[Ahmed Ali Butt]]|[[Fawad Khan|Fawad Afzal Khan]] (vocals)|Salman Albert}}
| past_members = Xulfi<br />[[Bass guitar|bass]]<ref>source</ref>
}}"""


def test_members():
    assert strip_qualifier("Strings (band)") == "Strings"
    linked, unlinked = parse_members(wikitext)
    assert linked == [("Ahmed Ali Butt", "Ahmed Ali Butt"), ("Fawad Khan", "Fawad Afzal Khan")], linked
    assert unlinked == ["Salman Albert", "Xulfi"], unlinked
    assert parse_members("{{Infobox person|name=X}}") == ([], [])


# Both table layouts the caretaker pages use: portfolio-first with links, minister-first with plain text.
cabinet = """{| class="toccolours"
|[[President of Pakistan|President]]
|[[Ghulam Ishaq Khan]]
|-
| [[Ministry of Defence (Pakistan)|Ministry of Defence]]
| [[Hazar Khan Bijarani]]
|-
| [[Ministry of Railways (Pakistan)|Ministry of Railways]] and Communications
| Ahmad Faruque
|}
{| class="wikitable sortable"
! Minister
! Portfolio
|-
| [[Syeda Abida Hussain|Abida Hussain]]<ref>x</ref>
| Foreign Affairs
|}"""


def test_cabinet():
    linked, unlinked = parse_cabinet(cabinet)
    assert ("Hazar Khan Bijarani", "Hazar Khan Bijarani") in linked and ("Syeda Abida Hussain", "Abida Hussain") in linked
    assert "Ghulam Ishaq Khan" not in [t for t, _ in linked]  # the President row is skipped
    assert unlinked == ["Ahmad Faruque"], unlinked  # "Foreign Affairs" is a portfolio, not a person
