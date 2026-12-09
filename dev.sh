#!/bin/sh
# Runs the backend (http://localhost:8010, admin console at /docs) and the frontend (http://localhost:3000).
# Ctrl+C stops both.
cd "$(dirname "$0")"
(cd backend && ../.venv/bin/python -m app.cli migrate && ../.venv/bin/uvicorn app.main:app --port 8010 --reload) &
trap 'kill 0' INT TERM EXIT  # stop everything this script started
cd web && npm run dev
