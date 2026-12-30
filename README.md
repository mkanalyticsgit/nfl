# NFL Player Analytics Tool

A local NFL player statistics and matchup analysis application. Search for players, explore weekly and seasonal statistics, set over/under thresholds, and compare performance against opposing defenses. Player comparison and AI features are not part of the current application.

## Project Status

- The React/Vite frontend and FastAPI/DuckDB backend are implemented.
- The database contains 2019-2026 stats, rosters, and schedules; the app defaults to 2026. A fresh build loads complete nflverse stats, including playoffs, for every season.
- This copy's existing local database has play-by-play-derived 2025 stats that stop at week 15; `data/refresh.py --season 2025` replaces them.
- The frontend builds, but its lint check currently reports three errors. See `TASKS.md` for follow-up work.
- Deployment configuration exists for Render and Vercel; current deployment status has not been verified.

## Setup

Requires Python 3.11+ and Node.js 20+. From this project folder, run once:

```powershell
.\scripts\setup.ps1        # Windows
```

```bash
bash scripts/setup.sh      # macOS/Linux
```

This creates `.venv`, installs backend and frontend dependencies, and builds `backend/data/nfl.duckdb` from nflverse if it doesn't exist (several minutes; the database is not committed). No API keys are needed. Don't copy `.venv` or `node_modules` between machines or folders; rerun setup instead.

### Copying to Another Repo or Machine

The project is self-contained; nothing outside this folder is required.

1. Copy this folder, **excluding** `.venv`, `frontend/node_modules`, `frontend/dist`, and any `.duckdb` files. These are machine-specific or generated, and `.gitignore` already excludes them from commits. A copied `.venv` contains absolute paths to its original location and will not work.
2. From the new project folder, run `.\scripts\setup.ps1` (Windows) or `bash scripts/setup.sh` (macOS/Linux). Python 3.11+ and Node.js 20+ must be installed.
3. Start the app from the project folder with `.\start-local.ps1` (Windows) or the manual commands below. Scripts must be run from the project folder, not a parent folder.

## Run Locally

On Windows, from this project folder:

```powershell
.\start-local.ps1
```

The script opens the frontend at `http://localhost:5173` and the backend at `http://localhost:8000`; API documentation is at `http://localhost:8000/docs`. Close the opened server windows to stop them.

For manual startup (any OS), use separate terminals from the project folder:

```powershell
cd backend
../.venv/Scripts/python -m uvicorn main:app --reload --port 8000   # macOS/Linux: ../.venv/bin/python
```

```powershell
cd frontend
npm run dev
```

## Data

The database is `backend/data/nfl.duckdb`. To add or update a season during the year, stop the backend, back up the database, and run from this folder:

```powershell
& ".\.venv\Scripts\python.exe" data\refresh.py --season 2026
```

It downloads and validates every dataset before replacing that season in one transaction; other seasons are untouched, and a failed download changes nothing. `backend/data/fetch.py` rebuilds every table from 2019 to the current season. After adding a new season, list it in `frontend/src/seasons.js`. `build_stats_from_pbp.py <season> <folder>` produces approximate stats from local `play_by_play_<season>.csv` files; use it only if nflverse stats are unavailable.

## Checks

From `frontend`, run `npm run build` and `npm run lint`. From `backend`, run `..\.venv\Scripts\python.exe -m unittest discover tests` for the data-loader tests. Backend routes are under `backend/routes`. Read `CLAUDE.md` for technical context and `TASKS.md` for the current backlog; verify older historical notes against the code.