"""The Postgres connection pool. Use `with pool.connection() as conn:` — it commits on success."""
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .settings import DATABASE_URL

pool = ConnectionPool(DATABASE_URL, min_size=1, max_size=10, kwargs={"row_factory": dict_row}, open=False)


def open_pool():
    pool.open(wait=True)
