"""The Postgres connection pool. Use `with pool.connection() as conn:` — it commits on success."""
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .settings import DATABASE_URL

# prepare_threshold=None: no server-side prepared statements, so a transaction-mode pooler (Neon's pooled
# URL, used in production on Vercel) is safe; every query already runs fast without them.
pool = ConnectionPool(DATABASE_URL, min_size=1, max_size=10,
                      kwargs={"row_factory": dict_row, "prepare_threshold": None}, open=False)


def open_pool():
    pool.open(wait=True)
