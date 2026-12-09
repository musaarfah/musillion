# Musillion

**Saat sawal, saat jawab.** A Pakistani pop-culture naming game: seven hand-written questions a day, one
answer each, 25 seconds each. Any correct answer counts, and the rarer it is the more it scores, from
*Mamooli* (10) to *Yakta* (100). Niche but valid answers, like a forgotten band member or a 1970s
Lollywood film, are exactly what the game is built to accept.

- Questions in English, every UI word in Roman Urdu, a truck-art look.
- A catalog of answers built from Wikipedia, Wikidata and Cricsheet, with typo- and spelling-tolerant
  matching (Fawaad = Fawad, "meezan" = Meezan Bank) and a "Matlab…?" prompt when an answer is close.
- Results show only your own answers. Answers never reach the browser.

```
backend/   FastAPI + Postgres: game API, admin API, answer matching, list builders
web/       Next.js 16: the screens; /api/* is proxied to the backend
cricket/   Cricsheet loader for Pakistan men's international cricket (schema `cricket`)
```

## Setup

Needs Postgres 17 (with the `pg_trgm`, `unaccent` and `fuzzystrmatch` extensions, which ship with it),
Python 3.14 and Node 24.

```sh
createdb musillion
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
cp backend/.env.example backend/.env        # set ADMIN_TOKEN to a long random string
(cd web && npm install)

cd backend
../.venv/bin/python -m app.cli migrate      # creates every table, loads the list recipes
../.venv/bin/python ../cricket/load.py --refresh   # cricket data (only cricket lists need it)
../.venv/bin/python -m app.cli build --all  # fills every answer list from its sources (slow: Wikipedia
                                            # rate-limits; safe to stop and re-run per list)
```

## Run

```sh
./dev.sh    # backend on http://localhost:8010, frontend on http://localhost:3000; Ctrl+C stops both
```

## Running the game day to day

Everything is done in the admin console at **http://localhost:8010/docs**: click **Authorize** and paste
`ADMIN_TOKEN`.

1. **Write questions.** `POST /admin/questions` with a prompt and the answer lists that count
   (`GET /admin/lists` shows them all). Try answers against it with `POST /admin/questions/{id}/try`:
   it shows the verdict and every close name it weighed.
2. **Need a new list?** `POST /admin/lists` with a recipe (below), then `POST /admin/lists/{slug}/build`.
   `GET /admin/builds/{id}` shows its progress, then exactly which answers were added and removed.
3. **Schedule a day.** `PUT /admin/days/{date}` with the seven question ids in order, `GET …/check`, then
   `POST …/publish`. The check blocks wrong counts and empty lists, and warns about small lists and
   questions repeated within 60 days.
4. **Fix a wrong verdict.** `POST /admin/lists/{slug}/overrides` adds a missing answer or removes a wrong
   one; `POST /admin/entities/{id}/aliases` teaches another spelling. Fixes survive every rebuild. Then add
   the case to `backend/tests/test_golden.py`.

**What players see:** the latest published day up to today, Karachi time. If tomorrow isn't published,
today's set stays up, and anyone who already played it sees their results. Nothing is generated or picked
at random. Once a day has been played, its questions are locked, and every question and day is kept.

## Live site

**https://musillion.vercel.app**. Three pieces, all on free plans:

| Piece | Where | Notes |
|---|---|---|
| Frontend (`web/`) | Vercel project `musillion` | `BACKEND_URL=https://musillion-api.vercel.app` |
| Backend (`backend/`) | Vercel project `musillion-api` | `DATABASE_URL` (Neon, pooled) and `ADMIN_TOKEN` |
| Database | Neon project `solitary-frost-93903809` | Singapore, Postgres 18 |

Both Vercel projects run in Singapore (`sin1`), next to the database, and redeploy on every push to
`main`. After a quiet spell the first request takes about a second to wake up.

- **Live admin:** https://musillion-api.vercel.app/docs, Authorize with the `ADMIN_TOKEN` in
  `backend/.env.production` (not your local one). Write, schedule, pin and publish there as locally.
- **Build lists into the live database** from the laptop (builds crawl for minutes, longer than Vercel
  allows; the cricket tables are read from the local database, `CRICKET_DATABASE_URL`):
  `cd backend && env $(grep ^DATABASE_URL= .env.production) ../.venv/bin/python -m app.cli build <slug>`
- **Schema changes:** add a migration, then run it on Neon the same way with `... -m app.cli migrate`,
  before pushing code that needs it.
- **Secrets:** `backend/.env.production` (live database and admin token) and the root `.env.local`
  (from `neon init`) are gitignored. Never commit or share them.

## API

| | Endpoint | |
|---|---|---|
| Game | `POST /api/play` | start or resume: the current question, or done |
| | `POST /api/play/answer` | `{"answer": "..."}`, or `{"confirm": true}` after a "Matlab…?" |
| | `GET /api/play/results` | the finished play |
| Admin | `/admin/questions` | write, edit (until played), search, try answers |
| | `/admin/days` | schedule, check, publish, history; which day is live |
| | `/admin/days/{day}/questions/{n}/tiers`, `.../pins` | every answer's tier for that day's question; set or clear a hand-picked tier |
| | `/admin/lists` | recipes, builds and their change reports, browse answers |
| | `/admin/lists/{slug}/overrides`, `/admin/entities` | hand fixes and extra spellings |
| | `POST /admin/cleanup` | delete answers no list or play uses any more |

Every endpoint is documented, with request forms, at `/docs`.

## Answer lists and recipes

A question accepts answers from one or more lists. Each list has a recipe saying where its answers come
from; sources can be combined (all fields in `backend/app/catalog/build/recipe.py`):

| Field | Example | Takes |
|---|---|---|
| `roots` | `{"Pakistani films": 3}` | articles in Wikipedia categories, N subcategory levels deep |
| `pages` | `["Gohar Ejaz"]` | specific articles |
| `keep` | `"pakistan\|kashmir"` | ...only pages whose title or description matches |
| `subset_of` + `in_categories` | `"films"`, `["^Category:(19\|200)\\d\\d films$"]` | another list's articles filed under matching categories |
| `links_to` + `within` | `"Mehmood Aslam"`, `"television"` | another list's articles that link to an article |
| `members_from` + `bands_in` | `"music"`, `"disestablished"` | band members from the infoboxes of another list's bands |
| `cabinets` | `["Kakar caretaker government"]` | people in a cabinet page's tables |
| `cricket` | `select person_id, team from ...` | players from the cricket tables (run read-only), named via Wikidata |
| `countries` | `["PK"]` | country tags for everything found (default PK) |

From the command line: `cd backend && ../.venv/bin/python -m app.cli build <slug> [...]`, `build --all`,
`pageviews` (fill missing fame data) or `migrate`.

## How it works

- **Data** (`backend/migrations/`, applied in order): `entities` are real things (mostly Wikipedia
  articles), `aliases` every name each is known by, `categories` the answer lists (with recipes) joined
  through `category_entities`. `questions` point at lists; `days` and `day_questions` schedule them per
  edition. `list_overrides` and `build_runs` record hand fixes and every build, `tier_pins` hand-set tiers; `plays` and
  `play_answers` record each browser's game.
- **Matching** (`backend/app/catalog/match.py`): Postgres' `mus_norm()` is the one spelling rule set, and
  `mus_core()` drops generic words (Bank, Battle of, TV). The verdict rules run in order: exact name →
  small typo → clearly the closest → first or last name only (asks "Matlab…?") → wrong.
- **Scoring:** a correct answer's place among the question's own answers by Wikipedia pageviews. The top
  5 are Mamooli in any list; then up to 15% Maroof, 40% Nadir, 75% Nayab, the rest Yakta. Answers without
  an article count as rarest (`backend/app/settings.py`; tier names and colours in `web/config/tiers.ts`).
  **Manual pass:** before publishing, read each question's tiers and pin the ones that are wrong for that
  question (Zardari is famous, but not as a caretaker minister). A pin (`tier_pins`) applies to one answer
  on one day's question only, and wins over the position tier.
- **Countries and editions:** an answer counts only if its countries overlap the question's, so
  subcontinent questions can come later. Editions (timezone, size, timer) are in `backend/app/settings.py`.
- **The server owns the game:** it serves one question at a time and keeps the clock (25 s plus 3 s grace).
  One play per browser per set, tracked by an http-only cookie.

## Tests

```sh
cd backend && ../.venv/bin/python -m pytest -q     # rules, spellings, parsers, ~60 real answers, game + admin APIs
cd web && npx tsc --noEmit && npm run lint
```

Backend tests run against the local `musillion` database. They write only to a throwaway edition (`zz`)
and clean up after themselves.

## Credits

Answer data from Wikipedia and Wikidata (CC BY-SA / CC0) and Cricsheet (ODC-BY). Home-screen photo by
Baharwassan (CC BY-SA 4.0).
