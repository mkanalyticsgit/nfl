"""
routes/players.py — Player search and statistics endpoints.
"""

from fastapi import APIRouter, HTTPException, Query
from typing import Optional
from data.cache import (
    search_players,
    get_player_info,
    get_player_seasonal_stats,
    get_player_weekly_stats,
)

router = APIRouter()


@router.get("/search")
def player_search(
    q: str = Query(..., min_length=2, description="Player name (partial OK)"),
    limit: int = Query(20, ge=1, le=50),
):
    """
    Search for players by name.

    Example: GET /api/players/search?q=mahomes
    """
    results = search_players(q, limit=limit)
    return {"query": q, "count": len(results), "players": results}


@router.get("/{player_id}")
def player_info(player_id: str):
    """
    Return the most recent roster / biographical info for a player.

    Example: GET /api/players/00-0033873
    """
    info = get_player_info(player_id)
    if not info:
        raise HTTPException(status_code=404, detail=f"Player '{player_id}' not found.")
    return info


@router.get("/{player_id}/stats/seasonal")
def player_seasonal(
    player_id: str,
    seasons: Optional[str] = Query(
        None,
        description="Comma-separated seasons, e.g. 2022,2023,2024",
    ),
):
    """
    Return per-season cumulative stats for a player.

    Example: GET /api/players/00-0033873/stats/seasonal?seasons=2022,2023,2024
    """
    season_list = None
    if seasons:
        try:
            season_list = [int(s.strip()) for s in seasons.split(",")]
        except ValueError:
            raise HTTPException(status_code=422, detail="Invalid seasons format.")

    rows = get_player_seasonal_stats(player_id, seasons=season_list)
    if not rows:
        raise HTTPException(status_code=404, detail="No seasonal stats found.")
    return {"player_id": player_id, "seasons": season_list, "stats": rows}


@router.get("/{player_id}/stats/weekly")
def player_weekly(
    player_id: str,
    season: Optional[int] = Query(None, description="Filter to a specific season"),
    last: Optional[int] = Query(None, ge=1, le=52, description="Most recent N weeks"),
):
    """
    Return weekly stats for a player.

    Example: GET /api/players/00-0033873/stats/weekly?season=2024&last=8
    """
    rows = get_player_weekly_stats(player_id, season=season, last_n_weeks=last)
    if not rows:
        raise HTTPException(status_code=404, detail="No weekly stats found.")
    return {"player_id": player_id, "season": season, "last_n": last, "stats": rows}
