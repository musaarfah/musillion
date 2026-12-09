"""Musillion API. Run: uvicorn app.main:app --reload (from backend/). Admin console: /docs."""
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .api import admin, game
from .db import open_pool, pool


@asynccontextmanager
async def lifespan(app: FastAPI):
    open_pool()
    yield
    pool.close()


app = FastAPI(title="Musillion API", lifespan=lifespan,
              description="Game endpoints (/api/play) for the frontend; admin endpoints (/admin) need the "
                          "X-Admin-Token header: click Authorize.")
app.include_router(game.router)
app.include_router(admin.router)


@app.get("/health", include_in_schema=False)
def health():
    return {"ok": True}
