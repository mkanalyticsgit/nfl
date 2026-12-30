"""
cache.py — DuckDB query helpers.

All functions return plain Python dicts/lists (JSON-serialisable) so routes
only need to call these helpers without touching SQL or pandas directly.
"""

import duckdb
import pandas as pd
import json
from pathlib import Path
from typing import Optional

DB_PATH = Path(__file__).parent / "nfl.duckdb"


def _to_records(df: pd.DataFrame) -> list[dict]:
    """Convert a DataFrame to JSON-safe records (NaN → null)."""
    return json.loads(df.to_json(orient="records"))


def _con() -> duckdb.DuckDBPyConnection:
    """Return a read-only connection to the local DuckDB file."""
    return duckdb.connect(str(DB_PATH), read_only=True)


# ---------------------------------------------------------------------------
# Players
# ---------------------------------------------------------------------------

def search_players(query: str, limit: int = 20) -> list[dict]:
    """
    Search for players by full or partial name.
    Returns a deduplicated list of {player_id, player_name, position, team}.
    """
    q = f"%{query.lower()}%"
    sql = """
        SELECT DISTINCT
            player_id,
            player_name,
            position,
            team
        FROM rosters
        WHERE lower(player_name) LIKE ?
          AND position IN ('QB', 'RB', 'FB', 'WR', 'TE')
        ORDER BY player_name
        LIMIT ?
    """
    con = _con()
    rows = con.execute(sql, [q, limit]).fetchdf()
    con.close()
    return _to_records(rows)


def get_player_seasonal_stats(player_id: str, seasons: Optional[list[int]] = None) -> list[dict]:
    """
    Return per-season aggregated stats for a single player.
    """
    con = _con()
    if seasons:
        placeholders = ", ".join(["?" for _ in seasons])
        sql = f"""
            SELECT *
            FROM seasonal_stats
            WHERE player_id = ?
              AND season IN ({placeholders})
            ORDER BY season DESC
        """
        rows = con.execute(sql, [player_id] + seasons).fetchdf()
    else:
        sql = """
            SELECT *
            FROM seasonal_stats
            WHERE player_id = ?
            ORDER BY season DESC
        """
        rows = con.execute(sql, [player_id]).fetchdf()
    con.close()
    return _to_records(rows)


def get_player_weekly_stats(
    player_id: str,
    season: Optional[int] = None,
    last_n_weeks: Optional[int] = None,
) -> list[dict]:
    """
    Return weekly stats for a player, optionally filtered by season
    and/or capped to the most recent N weeks.
    """
    con = _con()
    params: list = [player_id]

    season_filter = "AND season = ?" if season else ""
    if season:
        params.append(season)

    sql = f"""
        SELECT *
        FROM weekly_stats
        WHERE player_id = ?
          {season_filter}
        ORDER BY season DESC, week DESC
    """
    if last_n_weeks:
        sql += f" LIMIT {int(last_n_weeks)}"

    rows = con.execute(sql, params).fetchdf()
    con.close()
    return _to_records(rows)


def get_player_info(player_id: str) -> Optional[dict]:
    """
    Return the most recent roster entry for a player (name, team, position, etc.).
    """
    sql = """
        SELECT *
        FROM rosters
        WHERE player_id = ?
        ORDER BY season DESC
        LIMIT 1
    """
    con = _con()
    rows = con.execute(sql, [player_id]).fetchdf()
    con.close()
    if rows.empty:
        return None
    return _to_records(rows)[0]


# ---------------------------------------------------------------------------
# Teams & Schedules
# ---------------------------------------------------------------------------

def get_team_schedule(team: str, season: int) -> list[dict]:
    """
    Return all games (home or away) for a team in a given season.
    """
    sql = """
        SELECT *
        FROM schedules
        WHERE (home_team = ? OR away_team = ?)
          AND season = ?
        ORDER BY week
    """
    con = _con()
    rows = con.execute(sql, [team, team, season]).fetchdf()
    con.close()
    return _to_records(rows)


def get_upcoming_games(team: str, season: int, current_week: int, n: int = 3) -> list[dict]:
    """
    Return the next N scheduled games for a team from the given week onward.
    """
    sql = """
        SELECT *
        FROM schedules
        WHERE (home_team = ? OR away_team = ?)
          AND season = ?
          AND week >= ?
        ORDER BY week
        LIMIT ?
    """
    con = _con()
    rows = con.execute(sql, [team, team, season, current_week, n]).fetchdf()
    con.close()
    return _to_records(rows)


def get_opponent_defense_stats(opponent_team: str, season: int, position: str) -> dict:
    """
    Return aggregate defensive stats allowed to a specific position by an opponent
    in the given season — used for matchup analysis.

    Returns averages across all weeks where that opponent appeared.
    """
    # Determine whether opponent was home or away and get the other side's stats
    sql = """
        SELECT
            w.player_id,
            w.player_name,
            w.position,
            w.season,
            w.week,
            w.fantasy_points,
            w.fantasy_points_ppr,
            w.passing_yards,
            w.passing_tds,
            w.rushing_yards,
            w.rushing_tds,
            w.receiving_yards,
            w.receiving_tds,
            w.receptions,
            w.targets
        FROM weekly_stats w
        JOIN schedules s
          ON w.season = s.season AND w.week = s.week
        WHERE w.position = ?
          AND w.season = ?
          AND (
                (s.home_team = ? AND w.recent_team = s.away_team)
             OR (s.away_team = ? AND w.recent_team = s.home_team)
          )
    """
    con = _con()
    rows = con.execute(sql, [position, season, opponent_team, opponent_team]).fetchdf()
    con.close()

    if rows.empty:
        return {"opponent": opponent_team, "position": position, "weeks_sampled": 0}

    numeric = rows.select_dtypes(include="number")
    avg = numeric.mean().to_dict()
    # Replace NaN with None for JSON serialization
    avg = {k: (None if pd.isna(v) else v) for k, v in avg.items()}
    avg["opponent"] = opponent_team
    avg["position"] = position
    avg["weeks_sampled"] = len(rows["week"].unique())
    return avg


def get_opponent_defense_games(opponent_team: str, season: int, position: str) -> list[dict]:
    """
    Return individual game rows (one per player-game) where ``opponent_team``
    was the defence facing ``position`` in ``season``.

    Used by the frontend to compute per-game hit rates.
    """
    sql = """
        SELECT
            w.player_id,
            w.player_name,
            w.season,
            w.week,
            w.recent_team   AS team,
            w.passing_yards,
            w.passing_tds,
            w.completions,
            w.attempts,
            w.interceptions,
            w.rushing_yards,
            w.rushing_tds,
            w.carries,
            w.receiving_yards,
            w.receiving_tds,
            w.receptions,
            w.targets
        FROM weekly_stats w
        JOIN schedules s
          ON w.season = s.season AND w.week = s.week
        WHERE w.position = ?
          AND w.season   = ?
          AND (
                (s.home_team = ? AND w.recent_team = s.away_team)
             OR (s.away_team = ? AND w.recent_team = s.home_team)
          )
        ORDER BY w.week, w.player_name
    """
    con = _con()
    rows = con.execute(sql, [position, season, opponent_team, opponent_team]).fetchdf()
    con.close()
    return _to_records(rows)


def get_player_career_vs_opponent(player_id: str, opponent_team: str) -> dict:
    """
    Return career stats for a player vs a specific opponent across all seasons.
    Aggregates totals and computes per-game averages.
    """
    sql = """
        SELECT
            w.player_id,
            w.player_name,
            w.season,
            w.week,
            w.passing_yards,
            w.passing_tds,
            w.completions,
            w.attempts,
            w.interceptions,
            w.rushing_yards,
            w.rushing_tds,
            w.carries,
            w.receiving_yards,
            w.receiving_tds,
            w.receptions,
            w.targets,
            w.fantasy_points_ppr
        FROM weekly_stats w
        WHERE w.player_id = ?
          AND w.opponent_team = ?
        ORDER BY w.season DESC, w.week DESC
    """
    con = _con()
    rows = con.execute(sql, [player_id, opponent_team]).fetchdf()
    con.close()

    if rows.empty:
        return {"player_id": player_id, "opponent": opponent_team, "games": 0}

    games = len(rows)
    numeric = rows.select_dtypes(include="number")
    totals = numeric.sum().to_dict()
    # Replace NaN with None
    totals = {k: (None if pd.isna(v) else v) for k, v in totals.items()}
    
    return {
        "player_id": player_id,
        "opponent": opponent_team,
        "games": games,
        "seasons": sorted(rows["season"].unique().tolist(), reverse=True),
        **totals,
    }

