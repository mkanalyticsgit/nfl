"""
data/refresh.py — Replace one season's data without touching other seasons.

Downloads rosters, schedules, weekly and seasonal stats for the season, validates
them, and replaces that season in all four tables in one transaction. If any
download or check fails, the database is left unchanged.

Usage (from the Player Stats Tool folder, with its .venv interpreter):
    python data/refresh.py                     # Current season
    python data/refresh.py --season 2026       # Specific season
    python data/refresh.py --season 2026 --db backend/data/staging.duckdb
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND_DIR))

import duckdb

from data.season_data import load_season, replace_season

DB_PATH = BACKEND_DIR / "data" / "nfl.duckdb"


def _current_nfl_season() -> int:
    """Jan-Feb games belong to the season that started the previous September."""
    now = datetime.now()
    return now.year - 1 if now.month < 3 else now.year


def refresh_season(season: int, db_path: Path = DB_PATH) -> None:
    if not db_path.exists():
        sys.exit(f"ERROR: {db_path} not found. Run backend/data/fetch.py first.")

    print(f"Downloading {season} data...")
    frames = load_season(season)
    for table, df in frames.items():
        print(f"  {table}: {len(df)} rows")
    print(f"  weekly weeks: {frames['weekly_stats']['week'].min()}-{frames['weekly_stats']['week'].max()}")

    con = duckdb.connect(str(db_path))
    try:
        unfilled = replace_season(con, season, frames)
        print(f"\nReplaced season {season} in {db_path}")
        for table, columns in unfilled.items():
            if columns:
                print(f"  {table}: source has no {columns}; left null")
        print("\n--- Rows per table ---")
        for table in frames:
            total, in_season = con.execute(
                f'SELECT COUNT(*), COUNT(*) FILTER (WHERE season = ?) FROM "{table}"', [season]
            ).fetchone()
            print(f"  {table}: {total} total, {in_season} in {season}")
    finally:
        con.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Replace one NFL season's data")
    parser.add_argument("--season", type=int, default=None, help="Season (default: current)")
    parser.add_argument("--db", type=Path, default=DB_PATH, help="DuckDB file to update")
    args = parser.parse_args()
    refresh_season(args.season or _current_nfl_season(), args.db.resolve())
