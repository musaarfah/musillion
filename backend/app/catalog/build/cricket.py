"""Answers from our own cricket tables (schema `cricket`: international matches, complete since 2009).
A recipe's SQL returns (person_id, team); names come from Wikipedia via Wikidata's ESPNcricinfo-id property,
and the scorecard name ("JR Hazlewood") is kept as an alias."""
import psycopg

TEAM_COUNTRY = {"Pakistan": "PK", "India": "IN", "Australia": "AU", "England": "GB", "South Africa": "ZA",
                "New Zealand": "NZ", "Sri Lanka": "LK", "Bangladesh": "BD", "West Indies": "WI", "Zimbabwe": "ZW",
                "Afghanistan": "AF", "Ireland": "IE", "Scotland": "GB", "Netherlands": "NL", "Nepal": "NP",
                "United States of America": "US", "Canada": "CA", "Namibia": "NA", "Hong Kong": "HK",
                "United Arab Emirates": "AE", "Oman": "OM", "ICC World XI": "XI"}


def cricket_rows(dsn: str, sql: str) -> list[tuple]:
    """(cricinfo_id, scorecard name, team) for the recipe's SQL, run read-only on its own connection:
    the SQL is admin-written, so it must not be able to change anything."""
    with psycopg.connect(dsn) as conn:
        conn.execute("set transaction read only")
        return conn.execute(f"""select p.cricinfo_id, p.name, x.team from ({sql}) x(person_id, team)
                                join cricket.people p on p.id = x.person_id""").fetchall()
