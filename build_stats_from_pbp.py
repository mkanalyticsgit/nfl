"""
build_stats_from_pbp.py — Generate player stats from play-by-play data.

Creates weekly and seasonal stats for seasons where nflverse stats aren't available.
Prefer data/refresh.py; this produces approximate stats from play_by_play_<season>.csv files.

Usage:
    python build_stats_from_pbp.py 2025 path/to/folder_with_pbp_csvs
"""

import sys
from pathlib import Path

# Add backend to path
BACKEND_DIR = Path(__file__).resolve().parent / "backend"
sys.path.insert(0, str(BACKEND_DIR))

import pandas as pd
import duckdb

DATA_DIR = Path(".")
DB_PATH = BACKEND_DIR / "data" / "nfl.duckdb"


def get_connection():
    return duckdb.connect(str(DB_PATH))


def build_weekly_stats(season: int) -> pd.DataFrame:
    """Build weekly player stats from play-by-play data."""
    pbp_file = DATA_DIR / f"play_by_play_{season}.csv"
    if not pbp_file.exists():
        print(f"  ⚠ No play-by-play file found: {pbp_file}")
        return pd.DataFrame()
    
    print(f"  Loading play-by-play data for {season}...")
    df = pd.read_csv(pbp_file, low_memory=False)
    
    # Filter to regular season and playoffs only
    df = df[df['season_type'].isin(['REG', 'POST'])]
    
    stats_list = []
    
    # --- Passing Stats ---
    print("  Computing passing stats...")
    pass_plays = df[df['passer_player_id'].notna()].copy()
    passing = pass_plays.groupby(['passer_player_id', 'passer_player_name', 'posteam', 'defteam', 'week']).agg({
        'pass_attempt': 'sum',
        'complete_pass': 'sum',
        'passing_yards': 'sum',
        'pass_touchdown': 'sum',
        'interception': 'sum',
        'sack': 'sum',
        'air_yards': 'sum',
    }).reset_index()
    passing.columns = ['player_id', 'player_name', 'recent_team', 'opponent_team', 'week',
                       'attempts', 'completions', 'passing_yards', 'passing_tds',
                       'interceptions', 'sacks', 'passing_air_yards']
    passing['position_group'] = 'QB'
    stats_list.append(passing)
    
    # --- Rushing Stats ---
    print("  Computing rushing stats...")
    rush_plays = df[df['rusher_player_id'].notna()].copy()
    rushing = rush_plays.groupby(['rusher_player_id', 'rusher_player_name', 'posteam', 'defteam', 'week']).agg({
        'rush_attempt': 'sum',
        'rushing_yards': 'sum',
        'rush_touchdown': 'sum',
    }).reset_index()
    rushing.columns = ['player_id', 'player_name', 'recent_team', 'opponent_team', 'week',
                       'carries', 'rushing_yards', 'rushing_tds']
    rushing['position_group'] = 'RB'
    stats_list.append(rushing)
    
    # --- Receiving Stats ---
    print("  Computing receiving stats...")
    rec_plays = df[(df['receiver_player_id'].notna()) & (df['complete_pass'] == 1)].copy()
    receiving = rec_plays.groupby(['receiver_player_id', 'receiver_player_name', 'posteam', 'defteam', 'week']).agg({
        'complete_pass': 'sum',
        'receiving_yards': 'sum',
        'pass_touchdown': 'sum',  # receiving TDs
        'air_yards': 'sum',
        'yards_after_catch': 'sum',
    }).reset_index()
    receiving.columns = ['player_id', 'player_name', 'recent_team', 'opponent_team', 'week',
                         'receptions', 'receiving_yards', 'receiving_tds',
                         'receiving_air_yards', 'receiving_yards_after_catch']
    receiving['position_group'] = 'WR'
    
    # Also count targets (all pass attempts to receiver)
    targets = df[df['receiver_player_id'].notna()].groupby(
        ['receiver_player_id', 'week']
    )['pass_attempt'].sum().reset_index()
    targets.columns = ['player_id', 'week', 'targets']
    receiving = receiving.merge(targets, on=['player_id', 'week'], how='left')
    stats_list.append(receiving)
    
    # Combine all stats
    print("  Merging player stats...")
    
    # For each player-week, we need to combine their stats across positions
    # First, let's create a unified structure
    all_stats = pd.concat(stats_list, ignore_index=True)
    
    # Group by player_id and week, taking the first non-null values
    weekly = all_stats.groupby(['player_id', 'week']).agg({
        'player_name': 'first',
        'recent_team': 'first',
        'opponent_team': 'first',
        'position_group': 'first',
        # Passing
        'attempts': 'sum',
        'completions': 'sum',
        'passing_yards': 'sum',
        'passing_tds': 'sum',
        'interceptions': 'sum',
        'sacks': 'sum',
        'passing_air_yards': 'sum',
        # Rushing
        'carries': 'sum',
        'rushing_yards': 'sum',
        'rushing_tds': 'sum',
        # Receiving
        'receptions': 'sum',
        'receiving_yards': 'sum',
        'receiving_tds': 'sum',
        'targets': 'sum',
        'receiving_air_yards': 'sum',
        'receiving_yards_after_catch': 'sum',
    }).reset_index()
    
    # Fill NaN with 0 for numeric columns
    numeric_cols = weekly.select_dtypes(include=['number']).columns
    weekly[numeric_cols] = weekly[numeric_cols].fillna(0).astype(int)
    
    # Add season column
    weekly['season'] = season
    
    # Calculate fantasy points (PPR)
    weekly['fantasy_points_ppr'] = (
        weekly['passing_yards'] * 0.04 +
        weekly['passing_tds'] * 4 +
        weekly['interceptions'] * -2 +
        weekly['rushing_yards'] * 0.1 +
        weekly['rushing_tds'] * 6 +
        weekly['receptions'] * 1 +
        weekly['receiving_yards'] * 0.1 +
        weekly['receiving_tds'] * 6
    )
    
    return weekly


def build_seasonal_stats(weekly: pd.DataFrame) -> pd.DataFrame:
    """Aggregate weekly stats into seasonal totals."""
    if weekly.empty:
        return pd.DataFrame()
    
    seasonal = weekly.groupby(['player_id', 'season']).agg({
        'player_name': 'first',
        'recent_team': 'last',  # Most recent team
        'position_group': 'first',
        # Passing
        'attempts': 'sum',
        'completions': 'sum',
        'passing_yards': 'sum',
        'passing_tds': 'sum',
        'interceptions': 'sum',
        'sacks': 'sum',
        'passing_air_yards': 'sum',
        # Rushing
        'carries': 'sum',
        'rushing_yards': 'sum',
        'rushing_tds': 'sum',
        # Receiving
        'receptions': 'sum',
        'receiving_yards': 'sum',
        'receiving_tds': 'sum',
        'targets': 'sum',
        'receiving_air_yards': 'sum',
        'receiving_yards_after_catch': 'sum',
        # Fantasy
        'fantasy_points_ppr': 'sum',
        # Games played
        'week': 'count',
    }).reset_index()
    
    seasonal = seasonal.rename(columns={'week': 'games'})
    
    return seasonal


def insert_stats(season: int, weekly: pd.DataFrame, seasonal: pd.DataFrame):
    """Insert stats into DuckDB, replacing existing data for this season."""
    con = get_connection()
    
    # Insert weekly stats
    if not weekly.empty:
        con.execute("DELETE FROM weekly_stats WHERE season = ?", [season])
        # Match schema - add missing columns as NULL
        existing_cols = [col[0] for col in con.execute("DESCRIBE weekly_stats").fetchall()]
        for col in existing_cols:
            if col not in weekly.columns:
                weekly[col] = None
        weekly = weekly[existing_cols]  # Reorder columns
        con.execute("INSERT INTO weekly_stats SELECT * FROM weekly")
        count = con.execute("SELECT COUNT(*) FROM weekly_stats WHERE season = ?", [season]).fetchone()[0]
        print(f"  ✓ weekly_stats: {count} rows for {season}")
    
    # Insert seasonal stats
    if not seasonal.empty:
        con.execute("DELETE FROM seasonal_stats WHERE season = ?", [season])
        existing_cols = [col[0] for col in con.execute("DESCRIBE seasonal_stats").fetchall()]
        for col in existing_cols:
            if col not in seasonal.columns:
                seasonal[col] = None
        seasonal = seasonal[existing_cols]
        con.execute("INSERT INTO seasonal_stats SELECT * FROM seasonal")
        count = con.execute("SELECT COUNT(*) FROM seasonal_stats WHERE season = ?", [season]).fetchone()[0]
        print(f"  ✓ seasonal_stats: {count} rows for {season}")
    
    con.close()


def main(season: int = 2025):
    print(f"\n{'='*50}")
    print(f"  Building Player Stats from Play-by-Play — {season}")
    print('='*50 + '\n')
    
    weekly = build_weekly_stats(season)
    if weekly.empty:
        print("No data to process.")
        return
    
    seasonal = build_seasonal_stats(weekly)
    
    print(f"\n  Generated {len(weekly)} weekly stat rows")
    print(f"  Generated {len(seasonal)} seasonal stat rows")
    
    insert_stats(season, weekly, seasonal)
    
    print("\nDone!")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("Usage: python build_stats_from_pbp.py <season> <folder with play_by_play_<season>.csv>")
    DATA_DIR = Path(sys.argv[2]).resolve()
    main(int(sys.argv[1]))
