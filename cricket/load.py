"""Load Pakistan men's international matches from Cricsheet into Postgres (schema `cricket`).

    .venv/bin/python cricket/load.py            # load new or revised matches from the cached download
    .venv/bin/python cricket/load.py --refresh  # re-download from Cricsheet first (after new matches are played)

Safe to re-run: a match already loaded at the same Cricsheet revision is skipped.
"""
import csv
import json
import os
import sys
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from explore import DATA, load_zip

DB = os.environ.get("CRICKET_DB", "dbname=musillion")
BUNDLE = "pakistan_male"
REGISTERS = ("people", "venues", "venue_names")
HERE = Path(__file__).parent


def refresh():
    import urllib.request
    for name in REGISTERS:
        req = urllib.request.Request(f"https://cricsheet.org/register/{name}.csv",
                                     headers={"User-Agent": "musillion-research/0.1"})
        (DATA / f"{name}.csv").write_bytes(urllib.request.urlopen(req, timeout=120).read())
    (DATA / f"{BUNDLE}_json.zip").unlink(missing_ok=True)  # load_zip downloads it again


def read_csv(name):
    if not (DATA / f"{name}.csv").exists():
        refresh()
    with open(DATA / f"{name}.csv", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_registers(cur):
    rows = []
    for r in read_csv("people"):
        other = {k: v for k, v in r.items() if k.startswith("key_") and k != "key_cricinfo" and v}
        rows.append((r["identifier"], r["name"], r["unique_name"], r["key_cricinfo"] or None, Jsonb(other)))
    cur.executemany("""INSERT INTO people VALUES (%s, %s, %s, %s, %s) ON CONFLICT (id) DO UPDATE
                       SET name = excluded.name, unique_name = excluded.unique_name,
                           cricinfo_id = excluded.cricinfo_id, other_keys = excluded.other_keys""", rows)
    venues = read_csv("venues")
    cur.executemany("""INSERT INTO venues VALUES (%s, %s, %s) ON CONFLICT (id) DO UPDATE
                       SET name = excluded.name, cricinfo_id = excluded.cricinfo_id""",
                    [(v["identifier"], v["name"], v["key_cricinfo"] or None) for v in venues])
    # Every spelling a match file may use for a venue -> venue id
    names = {v["name"]: v["identifier"] for v in venues}
    names.update({v["name"].strip(): v["identifier"] for v in read_csv("venue_names")})
    return names


def load_match(cur, mid, m, venue_ids):
    info, reg = m["info"], m["info"]["registry"]["people"]
    # Register any person this match names that the people.csv snapshot lacks, so foreign keys hold
    cur.executemany("INSERT INTO people (id, name) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                    [(pid, name) for name, pid in reg.items()])
    out, by, ev, toss = info["outcome"], info["outcome"].get("by", {}), info.get("event", {}), info["toss"]
    cur.execute("""INSERT INTO matches (id, revision, match_type, match_type_number, gender, team_type, season,
                       start_date, end_date, event_name, event_stage, event_match_number, event_group, venue,
                       venue_id, city, team1, team2, toss_winner, toss_decision, winner, result, by_runs,
                       by_wickets, by_innings, method, eliminator, bowl_out, overs, balls_per_over,
                       player_of_match, raw)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (mid, m["meta"]["revision"], info["match_type"], info.get("match_type_number"), info["gender"],
                 info["team_type"], str(info["season"]), info["dates"][0], info["dates"][-1], ev.get("name"),
                 ev.get("stage"), ev.get("match_number"), ev.get("group"), info["venue"],
                 venue_ids.get(info["venue"]), info.get("city"), *info["teams"], toss.get("winner"),
                 toss.get("decision"), out.get("winner"), out.get("result"), by.get("runs"), by.get("wickets"),
                 "innings" in by, out.get("method"), out.get("eliminator"), out.get("bowl_out"),
                 info.get("overs"), info["balls_per_over"],
                 [reg[p] for p in info.get("player_of_match", [])], Jsonb(m)))
    cur.executemany("INSERT INTO match_players VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                    [(mid, team, reg[n], n) for team, names in info["players"].items() for n in names])
    cur.executemany("INSERT INTO match_officials VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                    [(mid, role, reg.get(n), n) for role, names in info.get("officials", {}).items() for n in names])

    deliveries, wickets = [], []
    for no, inn in enumerate(m["innings"], 1):
        tgt = inn.get("target", {})
        cur.execute("INSERT INTO innings VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (mid, no, inn["team"], inn.get("super_over", False), inn.get("declared", False),
                     inn.get("forfeited", False), tgt.get("runs"), tgt.get("overs"), inn.get("absent_hurt"),
                     Jsonb(inn["penalty_runs"]) if "penalty_runs" in inn else None,
                     Jsonb(inn["powerplays"]) if "powerplays" in inn else None,
                     Jsonb(inn["miscounted_overs"]) if "miscounted_overs" in inn else None))
        for over in inn["overs"]:
            legal = 0
            for seq, d in enumerate(over["deliveries"], 1):
                ex, r = d.get("extras", {}), d["runs"]
                legal += "wides" not in ex and "noballs" not in ex
                deliveries.append((mid, no, over["over"], seq, legal, reg[d["batter"]], reg[d["bowler"]],
                                   reg[d["non_striker"]], r["batter"], r["extras"], r["total"],
                                   r.get("non_boundary", False), ex.get("wides", 0), ex.get("noballs", 0),
                                   ex.get("byes", 0), ex.get("legbyes", 0), ex.get("penalty", 0),
                                   json.dumps(d["review"]) if "review" in d else None,
                                   json.dumps(d["replacements"]) if "replacements" in d else None))
                for wseq, w in enumerate(d.get("wickets", []), 1):
                    fielders = [dict(f, id=reg.get(f.get("name"))) for f in w.get("fielders", [])]
                    wickets.append((mid, no, over["over"], seq, wseq, reg[w["player_out"]], w["kind"],
                                    json.dumps(fielders) if fielders else None))
    with cur.copy("COPY deliveries FROM STDIN") as cp:
        for row in deliveries:
            cp.write_row(row)
    with cur.copy("COPY wickets FROM STDIN") as cp:
        for row in wickets:
            cp.write_row(row)


def main():
    if "--refresh" in sys.argv:
        refresh()
    z = load_zip(BUNDLE)
    with psycopg.connect(DB) as conn, conn.cursor() as cur:
        cur.execute((HERE / "schema.sql").read_text())
        venue_ids = load_registers(cur)
        cur.execute("SELECT id, revision FROM matches")
        have = dict(cur.fetchall())
        conn.commit()

        new = changed = 0
        for f in z.namelist():
            if not f.endswith(".json"):
                continue
            mid, m = int(f.removesuffix(".json")), json.loads(z.read(f))
            if have.get(mid) == m["meta"]["revision"]:
                continue
            if mid in have:
                cur.execute("DELETE FROM matches WHERE id = %s", (mid,))  # cascades to every child table
                changed += 1
            else:
                new += 1
            load_match(cur, mid, m, venue_ids)
            conn.commit()  # one match per transaction: an interrupted run keeps what it finished
        print(f"{new} new, {changed} revised, {len(have) - changed} unchanged")


if __name__ == "__main__":
    main()
