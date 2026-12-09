"""Explore one Cricsheet match: what fields exist, plus a scorecard built from ball-by-ball data.

    python cricket/explore.py                                   # 2019 World Cup final
    python cricket/explore.py icc_mens_cricket_world_cup_male 2023-11-19
"""
import io
import json
import sys
import urllib.request
import zipfile
from collections import defaultdict
from pathlib import Path

DATA = Path(__file__).parent / "data"
NOT_BOWLER_WICKETS = {"run out", "retired hurt", "retired out", "obstructing the field"}


def load_zip(name):
    """Download a Cricsheet bundle once and cache it (Cricsheet asks people not to re-download needlessly)."""
    path = DATA / f"{name}_json.zip"
    if not path.exists():
        DATA.mkdir(exist_ok=True)
        req = urllib.request.Request(f"https://cricsheet.org/downloads/{name}_json.zip",
                                     headers={"User-Agent": "musillion-research/0.1"})
        path.write_bytes(urllib.request.urlopen(req, timeout=120).read())
    return zipfile.ZipFile(io.BytesIO(path.read_bytes()))


def find_match(z, date):
    for f in z.namelist():
        if f.endswith(".json"):
            m = json.loads(z.read(f))
            if date in m["info"]["dates"]:
                return f, m
    sys.exit(f"no match on {date}")


def scorecard(inn):
    bat = defaultdict(lambda: dict(runs=0, balls=0, fours=0, sixes=0, out="not out"))
    bowl = defaultdict(lambda: dict(balls=0, runs=0, wickets=0))
    extras, total, wkts, fow = defaultdict(int), 0, 0, []
    for over in inn["overs"]:
        legal = 0
        for d in over["deliveries"]:
            ex, r = d.get("extras", {}), d["runs"]
            legal += "wides" not in ex and "noballs" not in ex
            b = bat[d["batter"]]
            bat[d["non_striker"]]  # so a non-striker who never faced still shows
            b["runs"] += r["batter"]
            if "wides" not in ex:
                b["balls"] += 1
            b["fours"] += r["batter"] == 4 and not d["runs"].get("non_boundary")
            b["sixes"] += r["batter"] == 6
            w = bowl[d["bowler"]]
            w["runs"] += r["total"] - ex.get("byes", 0) - ex.get("legbyes", 0) - ex.get("penalty", 0)
            if "wides" not in ex and "noballs" not in ex:
                w["balls"] += 1
            for k, v in ex.items():
                extras[k] += v
            total += r["total"]
            for wk in d.get("wickets", []):
                wkts += 1
                fielders = ", ".join(f.get("name", "sub") for f in wk.get("fielders", []))
                bowled_by = "" if wk["kind"] in NOT_BOWLER_WICKETS else f" b {d['bowler']}"
                bat[wk["player_out"]]["out"] = wk["kind"] + bowled_by + (f" (c/f {fielders})" if fielders else "")
                if wk["kind"] not in NOT_BOWLER_WICKETS:
                    w["wickets"] += 1
                fow.append(f"{total}-{wkts} ({wk['player_out']}, {over['over']}.{legal})")
    # self-check: batters' runs + extras must equal the innings total
    assert sum(b["runs"] for b in bat.values()) + sum(extras.values()) == total, "scorecard doesn't add up"
    return bat, bowl, dict(extras), total, wkts, fow


def main():
    bundle, date = (sys.argv[1:] + ["icc_mens_cricket_world_cup_male", "2019-07-14"][len(sys.argv[1:]):])[:2]
    fname, m = find_match(load_zip(bundle), date)
    info = m["info"]

    print(f"=== {fname} ===\nTop-level keys: {list(m)}\ninfo keys: {list(info)}\n")
    for k in ("event", "match_type", "gender", "season", "dates", "venue", "city", "teams", "toss",
              "outcome", "player_of_match", "officials", "overs", "balls_per_over"):
        if k in info:
            print(f"{k:16} {info[k]}")
    print(f"{'players':16} {info['players']}")
    print(f"{'registry':16} {len(info['registry']['people'])} people with Cricsheet IDs, e.g. "
          f"{dict(list(info['registry']['people'].items())[:2])}")

    first = m["innings"][0]["overs"][0]["deliveries"][0]
    print(f"\nOne raw delivery (first ball of the match):\n{json.dumps(first, indent=2)}")
    print(f"Innings keys: {list(m['innings'][0])}")

    for inn in m["innings"]:
        bat, bowl, extras, total, wkts, fow = scorecard(inn)
        tag = " (SUPER OVER)" if inn.get("super_over") else ""
        print(f"\n--- {inn['team']}{tag}: {total}/{wkts} ---")
        print(f"{'Batter':24}{'R':>5}{'B':>5}{'4s':>4}{'6s':>4}{'SR':>8}  How out")
        for name, b in bat.items():
            sr = 100 * b["runs"] / b["balls"] if b["balls"] else 0
            print(f"{name:24}{b['runs']:>5}{b['balls']:>5}{b['fours']:>4}{b['sixes']:>4}{sr:>8.1f}  {b['out']}")
        print(f"Extras {sum(extras.values())} {extras}")
        print(f"{'Bowler':24}{'O':>6}{'R':>5}{'W':>4}")
        for name, w in bowl.items():
            print(f"{name:24}{w['balls'] // 6}.{w['balls'] % 6:<4}{w['runs']:>5}{w['wickets']:>4}")
        print("Fall of wickets:", "; ".join(fow) or "none")
        if "powerplays" in inn:
            print("Powerplays:", inn["powerplays"])


if __name__ == "__main__":
    main()
