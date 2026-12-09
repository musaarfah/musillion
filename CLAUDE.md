# Musillion

A Pakistani pop-culture naming game: 7 hand-written questions a day, one answer each, 25 seconds each,
rarer correct answers score more. The answer catalog is the product: niche but valid answers must be
accepted (that's why this exists), wrong ones rejected.

## Layout

- `backend/` FastAPI + Postgres. Owns everything: game API (`/api/play`), admin API (`/admin`, token
  header), answer matching, list builders. Python venv is at the repo root: `.venv/`.
- `web/` Next.js 16 frontend only. `/api/*` is proxied to the backend (`next.config.ts`). Before touching
  Next code read `web/AGENTS.md`: this Next version differs from training data; docs are in
  `web/node_modules/next/dist/docs/`.
- `cricket/` the user's own Cricsheet loader and schema (`cricket.*` tables). Read it, don't restructure it.

## Commands

```sh
./dev.sh                                             # backend :8010 + frontend :3000
cd backend && ../.venv/bin/python -m pytest -q       # all backend tests (uses the real local DB)
cd backend && ../.venv/bin/python -m app.cli migrate | build <slug> | build --all | pageviews
cd web && npx tsc --noEmit && npm run lint && npm run build
```

Admin console: http://localhost:8010/docs (Authorize with `ADMIN_TOKEN` from `backend/.env`).

## Rules of the product

- Questions are written by the user, by hand. Never generate or randomly pick questions. The live set is
  the latest published day up to today (Karachi time); an unpublished day leaves the previous set up.
- A day or question that anyone has played is history: never edit it (the API refuses; keep it that way).
- Questions are in English. Every UI word is Roman Urdu, in `web/config/copy.ts`. Tiers: Mamooli 10,
  Maroof 30, Nadir 60, Nayab 85, Yakta 100, Sifar 0.
- Results show only the player's own answers, never the correct ones. Answers never reach the browser.
- Design is truck-art, deliberately not generic; the user cares a lot about it. Ask before restyling.

## Data and matching

- Schema changes: add a new numbered file in `backend/migrations/` (never edit an applied one).
- `mus_norm()` (Postgres) is the only spelling rule set; `mus_core()` drops generic words. Change matching
  rules in `app/catalog/match.py` and prove them in `tests/test_golden.py` (real answers + expected verdicts).
- The matching query must run with `prepare=False`: a prepared statement switches to a generic plan
  that's ~10x slower.
- Lists are filled from a recipe (`app/catalog/build/recipe.py`). Hand fixes go in `list_overrides`, never
  as direct edits to `category_entities` (a rebuild would undo them).
- Tiers: position by fame (`app/game/scoring.py`), overridden per day's question by `tier_pins`. Fix a
  wrong tier with a pin, not by changing scoring for everyone.
- Tests write only to the throwaway edition `zz` and `zz`-prefixed rows, and clean up. Keep it that way.

## Sources

- Wikipedia/Wikidata APIs rate-limit hard (429s); builders honour Retry-After. Be patient, don't hammer.
- Never scrape ESPNcricinfo (it blocks bots, and its terms forbid it). Cricket comes from Cricsheet
  (`cricket/`). A one-off ESPN lookup, if ever needed, is pasted in by the user.

## Live

- Live: Vercel projects `musillion` (web) and `musillion-api` (backend), both region `sin1`, and Neon
  (Singapore). Pushing to `main` deploys both. Secrets are in `backend/.env.production`; never print them.
- The live database is the source of truth for questions, days and plays. Builds and migrations for it
  run from the laptop with `env $(grep ^DATABASE_URL= backend/.env.production)`; ask before writing to it.

## Gotchas

- Port 8000 is used by another app on this machine: the backend runs on 8010.
- Other dev servers may be running: never `pkill` by broad patterns; stop only processes you started.
- `git` identity and SSH key are set per repo in `.git/config` (personal GitHub); never change global git
  or `~/.ssh/config`.
