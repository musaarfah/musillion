"""Command line for jobs that don't need the API running.

  python -m app.cli migrate              apply new migrations
  python -m app.cli build music films    rebuild lists from their recipes
  python -m app.cli build --all          rebuild every list
  python -m app.cli pageviews            fill missing Wikipedia pageviews
"""
import sys

import psycopg

from .catalog.build import build_list
from .catalog.build.wikipedia import fetch_pageviews
from .migrate import migrate
from .settings import DATABASE_URL


def main(args: list[str]):
    if not args:
        sys.exit(__doc__)
    cmd, rest = args[0], args[1:]
    if cmd == "migrate":
        print("applied:", migrate() or "nothing new")
    elif cmd == "build":
        if rest == ["--all"]:
            with psycopg.connect(DATABASE_URL) as conn:
                rest = [r[0] for r in conn.execute("select slug from categories order by id")]
        for slug in rest:
            run = build_list(slug)
            with psycopg.connect(DATABASE_URL) as conn:
                added, removed = conn.execute("select added, removed from build_runs where id = %s", (run,)).fetchone()
            print(f"   +{len(added)} -{len(removed)}", (added[:10], removed[:10]))
    elif cmd == "pageviews":
        with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
            fetch_pageviews(conn)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
