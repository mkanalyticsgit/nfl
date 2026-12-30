"""
fetch.py — Rebuild every table from scratch for all seasons.

Downloads everything before touching the database, then replaces all four
tables in one transaction. To add or update a single season, use
data/refresh.py instead.

Usage (from the backend folder): python data/fetch.py [--db path/to/file.duckdb]
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import duckdb
import pandas as pd

from data.season_data import load_player_stats, load_rosters, load_schedules, validate

DB_PATH = Path(__file__).parent / "nfl.duckdb"
FIRST_SEASON = 2019


def current_nfl_season() -> int:
    now = datetime.now()
    return now.year - 1 if now.month < 3 else now.year


def fetch_all(seasons: list[int]) -> dict[str, pd.DataFrame]:
    weekly, seasonal = [], []
    for season in seasons:
        print(f"Fetching player stats for {season}...")
        w, s = load_player_stats(season)
        weekly.append(w)
        seasonal.append(s)
    print("Fetching rosters and schedules...")
    frames = {
        "rosters": load_rosters(seasons),
        "schedules": load_schedules(seasons),
        "weekly_stats": pd.concat(weekly, ignore_index=True),
        "seasonal_stats": pd.concat(seasonal, ignore_index=True),
    }
    for season in seasons:
        validate({t: df[df["season"] == season] for t, df in frames.items()}, season)
    return frames


def store_all(frames: dict[str, pd.DataFrame], db_path: Path = DB_PATH) -> None:
    con = duckdb.connect(str(db_path))
    con.execute("BEGIN TRANSACTION")
    try:
        for table, df in frames.items():
            con.register("incoming", df)
            con.execute(f'CREATE OR REPLACE TABLE "{table}" AS SELECT * FROM incoming')
            con.unregister("incoming")
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def show_tables(db_path: Path = DB_PATH):
    con = duckdb.connect(str(db_path), read_only=True)
    print("\n--- Database Summary ---")
    for (table,) in con.execute("SHOW TABLES").fetchall():
        count = con.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        print(f"{table}: {count} rows")
    con.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Rebuild every table for all seasons")
    parser.add_argument("--db", type=Path, default=DB_PATH, help="DuckDB file to create or replace")
    db_path = parser.parse_args().db.resolve()
    seasons = list(range(FIRST_SEASON, current_nfl_season() + 1))
    print(f"Rebuilding all tables for {seasons[0]}-{seasons[-1]}...")
    store_all(fetch_all(seasons), db_path)
    show_tables(db_path)
    print(f"\nDone! Data stored in {db_path}")
