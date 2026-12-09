"""Applies backend/migrations/*.sql in name order, each once, each in its own transaction."""
import psycopg

from .settings import DATABASE_URL, ROOT


def migrate() -> list[str]:
    applied = []
    with psycopg.connect(DATABASE_URL) as conn:
        conn.execute("create table if not exists schema_migrations (name text primary key, applied_at timestamptz not null default now())")
        conn.commit()
        done = {r[0] for r in conn.execute("select name from schema_migrations")}
        for path in sorted((ROOT / "migrations").glob("*.sql")):
            if path.name in done:
                continue
            with conn.transaction():
                conn.execute(path.read_text())
                conn.execute("insert into schema_migrations (name) values (%s)", (path.name,))
            applied.append(path.name)
    return applied
