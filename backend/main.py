"""
main.py — FastAPI application entry point.

Run with:
    uvicorn main:app --reload --port 8000
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import os
from dotenv import load_dotenv

load_dotenv()

from routes.players import router as players_router
from routes.matchups import router as matchups_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: verify the database exists; warn if not
    from pathlib import Path
    db = Path(__file__).parent / "data" / "nfl.duckdb"
    if not db.exists():
        print(
            "WARNING: nfl.duckdb not found. "
            "Run `python data/fetch.py` to populate the database."
        )
    yield
    # Shutdown — nothing to clean up (DuckDB connections are per-request)


app = FastAPI(
    title="NFL Player Analytics API",
    version="0.1.0",
    description="Free NFL analytics tool powered by nflverse data.",
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# CORS — allow the React dev server and any deployed frontend
# ---------------------------------------------------------------------------
origins = [
    "http://localhost:3000",   # React dev server (CRA / Vite default)
    "http://localhost:5173",   # Vite alternative port
    "http://127.0.0.1:3000",
    "http://127.0.0.1:5173",
]

# Allow any additional origin from env (e.g. deployed Netlify URL)
extra_origin = os.getenv("FRONTEND_ORIGIN")
if extra_origin:
    origins.append(extra_origin)

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------
app.include_router(players_router,  prefix="/api/players",  tags=["Players"])
app.include_router(matchups_router, prefix="/api/matchups", tags=["Matchups"])


@app.get("/", tags=["Health"])
def health():
    return {"status": "ok", "message": "NFL Analytics API is running."}
