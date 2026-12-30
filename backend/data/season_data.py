"""
season_data.py — Load NFL data from nflverse releases and replace one season in
DuckDB.

Player stats come from the nflverse `stats_player` release, rosters from the
`rosters` release, and schedules from nfldata's games.csv.
"""

import io
import time
import urllib.error
import urllib.request

import duckdb
import pandas as pd

STATS_URL = (
    "https://github.com/nflverse/nflverse-data/releases/download/"
    "stats_player/stats_player_{kind}_{season}.parquet"
)
ROSTER_URL = "https://github.com/nflverse/nflverse-data/releases/download/rosters/roster_{season}.parquet"
GAMES_URL = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"

# stats_player renamed these columns relative to the existing tables.
RENAMED_STATS = {
    "team": "recent_team",
    "passing_interceptions": "interceptions",
    "sacks_suffered": "sacks",
    "sack_yards_lost": "sack_yards",
}

# stats_player includes defensive and special-teams players; keep offensive participants.
OFFENSIVE_ACTIVITY = [
    "attempts", "completions", "passing_yards", "sacks", "sack_fumbles",
    "passing_2pt_conversions", "carries", "rushing_yards", "rushing_fumbles",
    "rushing_2pt_conversions", "targets", "receptions", "receiving_yards",
    "receiving_fumbles", "receiving_2pt_conversions", "special_teams_tds",
]

REQUIRED_COLUMNS = {
    "rosters": ["season", "player_id", "player_name", "team", "position"],
    "schedules": ["season", "game_id", "week", "home_team", "away_team"],
    "weekly_stats": ["season", "week", "season_type", "player_id", "recent_team", "opponent_team", "position"],
    "seasonal_stats": ["season", "player_id", "games"],
}
ID_COLUMN = {
    "rosters": "player_id",
    "schedules": "game_id",
    "weekly_stats": "player_id",
    "seasonal_stats": "player_id",
}
UNIQUE_KEYS = {
    "schedules": ["game_id"],
    "weekly_stats": ["player_id", "week", "season_type"],
    "seasonal_stats": ["player_id"],
}


def _download(url: str, attempts: int = 4) -> bytes:
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(url, timeout=120) as response:
                return response.read()
        except (TimeoutError, urllib.error.URLError, ConnectionError) as e:
            # 404 means the file doesn't exist; retrying won't help.
            if attempt == attempts or getattr(e, "code", None) == 404:
                raise
            print(f"  Download failed ({e}); retrying {url}")
            time.sleep(5 * attempt)


def shape_weekly(raw: pd.DataFrame) -> pd.DataFrame:
    """Rename stats_player weekly columns and keep offensive participants."""
    df = raw.rename(columns=RENAMED_STATS)
    active = df[OFFENSIVE_ACTIVITY].fillna(0).ne(0).any(axis=1)
    return df[active].reset_index(drop=True)


def shape_seasonal(raw: pd.DataFrame, weekly: pd.DataFrame) -> pd.DataFrame:
    """Rename stats_player regular-season columns and align games with weekly_stats."""
    df = raw.rename(columns=RENAMED_STATS)
    # The release counts defensive/special-teams appearances; per-game averages use offensive games.
    games = weekly[weekly["season_type"] == "REG"].groupby("player_id").size()
    df = df[df["player_id"].isin(games.index)].copy()
    df["games"] = df["player_id"].map(games).astype("int64")
    return df.reset_index(drop=True)


def load_player_stats(season: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (weekly_stats, seasonal_stats) frames for one season."""
    weekly_raw = pd.read_parquet(io.BytesIO(_download(STATS_URL.format(kind="week", season=season))))
    seasonal_raw = pd.read_parquet(io.BytesIO(_download(STATS_URL.format(kind="reg", season=season))))
    weekly = shape_weekly(weekly_raw)
    return weekly, shape_seasonal(seasonal_raw, weekly)


def load_schedules(seasons: list[int]) -> pd.DataFrame:
    games = pd.read_csv(io.BytesIO(_download(GAMES_URL)), low_memory=False)
    return games[games["season"].isin(seasons)].reset_index(drop=True)


def load_rosters(seasons: list[int]) -> pd.DataFrame:
    """End-of-season rosters, matching nfl_data_py.import_seasonal_rosters output."""
    df = pd.concat(
        [pd.read_parquet(io.BytesIO(_download(ROSTER_URL.format(season=s)))) for s in seasons],
        ignore_index=True,
    )
    df = df.rename(columns={"gsis_id": "player_id", "full_name": "player_name"})
    df["birth_date"] = pd.to_datetime(df["birth_date"])
    season_start = pd.to_datetime(df["season"].astype(str) + "-09-01")
    df["age"] = season_start.dt.year - df["birth_date"].dt.year + (
        (season_start.dt.month > df["birth_date"].dt.month).astype(int) - 1
    )
    df.columns = df.columns.str.lower()
    return df.dropna(subset=["player_id"]).reset_index(drop=True)


def load_season(season: int) -> dict[str, pd.DataFrame]:
    """Download every table's data for one season."""
    weekly, seasonal = load_player_stats(season)
    return {
        "rosters": load_rosters([season]),
        "schedules": load_schedules([season]),
        "weekly_stats": weekly,
        "seasonal_stats": seasonal,
    }


def validate(frames: dict[str, pd.DataFrame], season: int) -> None:
    """Raise ValueError if any table's data is unusable for the season."""
    if set(frames) != set(REQUIRED_COLUMNS):
        raise ValueError(f"Expected tables {sorted(REQUIRED_COLUMNS)}, got {sorted(frames)}")
    for table, df in frames.items():
        if df.empty:
            raise ValueError(f"{table}: no rows for {season}")
        missing = [c for c in REQUIRED_COLUMNS[table] if c not in df.columns]
        if missing:
            raise ValueError(f"{table}: missing columns {missing}")
        if df["season"].ne(season).any():
            raise ValueError(f"{table}: contains rows outside season {season}")
        if df[ID_COLUMN[table]].isna().any():
            raise ValueError(f"{table}: has rows without {ID_COLUMN[table]}")
        keys = UNIQUE_KEYS.get(table)
        if keys and df.duplicated(keys).any():
            raise ValueError(f"{table}: duplicate rows for {keys}")


def replace_season(
    con: duckdb.DuckDBPyConnection, season: int, frames: dict[str, pd.DataFrame]
) -> dict[str, list[str]]:
    """
    Replace one season in every table in a single transaction; other seasons are
    untouched. Returns, per table, existing columns the source did not supply.
    """
    validate(frames, season)
    plan = []
    for table, df in frames.items():
        columns = [
            row[0]
            for row in con.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = ? ORDER BY ordinal_position",
                [table],
            ).fetchall()
        ]
        if not columns:
            raise ValueError(f"Table {table} does not exist")
        shared = [c for c in columns if c in df.columns]
        plan.append((table, df, shared, [c for c in columns if c not in df.columns]))

    con.execute("BEGIN TRANSACTION")
    try:
        for table, df, shared, _ in plan:
            names = ", ".join(f'"{c}"' for c in shared)
            con.register("incoming", df)
            con.execute(f'DELETE FROM "{table}" WHERE season = ?', [season])
            con.execute(f'INSERT INTO "{table}" ({names}) SELECT {names} FROM incoming')
            con.unregister("incoming")
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return {table: unfilled for table, _, _, unfilled in plan}
