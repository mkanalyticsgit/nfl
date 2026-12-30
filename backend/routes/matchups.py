"""
routes/matchups.py — Upcoming opponent / matchup analysis endpoints.
"""

from fastapi import APIRouter, HTTPException, Query
from typing import Optional
from data.cache import (
    get_upcoming_games,
    get_opponent_defense_stats,
    get_opponent_defense_games,
    get_player_info,
    get_player_career_vs_opponent,
)

router = APIRouter()


@router.get("/upcoming/{team}")
def upcoming_games(
    team: str,
    season: int = Query(..., description="NFL season year, e.g. 2024"),
    week: int = Query(..., ge=1, le=22, description="Current week number"),
    n: int = Query(3, ge=1, le=8, description="Number of upcoming games to return"),
):
    """
    Return the next N scheduled games for a team.

    Example: GET /api/matchups/upcoming/KC?season=2024&week=10&n=3
    """
    games = get_upcoming_games(team.upper(), season, week, n=n)
    if not games:
        raise HTTPException(
            status_code=404,
            detail=f"No upcoming games found for {team} in {season} from week {week}.",
        )
    return {"team": team.upper(), "season": season, "from_week": week, "games": games}


@router.get("/defense/{opponent_team}")
def opponent_defense(
    opponent_team: str,
    position: str = Query(..., description="Position to analyse, e.g. WR, RB, QB, TE"),
    season: int = Query(..., description="NFL season year"),
):
    """
    Return aggregate defensive stats allowed to a specific position by an opponent
    in the given season.

    Example: GET /api/matchups/defense/DAL?position=WR&season=2024
    """
    position = position.upper()
    valid_positions = {"QB", "RB", "WR", "TE", "K"}
    if position not in valid_positions:
        raise HTTPException(
            status_code=422,
            detail=f"Position must be one of {sorted(valid_positions)}.",
        )

    stats = get_opponent_defense_stats(opponent_team.upper(), season, position)
    if stats.get("weeks_sampled", 0) == 0:
        raise HTTPException(
            status_code=404,
            detail=f"No defensive data found for {opponent_team} vs {position} in {season}.",
        )
    return stats


@router.get("/defense/{opponent_team}/games")
def opponent_defense_games(
    opponent_team: str,
    position: str = Query(..., description="Position to analyse, e.g. WR, RB, QB, TE"),
    season: int = Query(..., description="NFL season year"),
):
    """
    Return individual player-game rows for every game where opponent_team
    faced the given position.  Used for hit-rate calculations.

    Example: GET /api/matchups/defense/DAL/games?position=WR&season=2024
    """
    position = position.upper()
    rows = get_opponent_defense_games(opponent_team.upper(), season, position)
    return {"opponent": opponent_team.upper(), "position": position, "season": season, "games": rows}


@router.get("/player/{player_id}/vs/{opponent_team}")
def player_career_vs_opponent(
    player_id: str,
    opponent_team: str,
):
    """
    Return a player's career stats against a specific opponent.

    Example: GET /api/matchups/player/00-0033873/vs/DEN
    """
    stats = get_player_career_vs_opponent(player_id, opponent_team.upper())
    if stats.get("games", 0) == 0:
        raise HTTPException(
            status_code=404,
            detail=f"No games found for player vs {opponent_team}.",
        )
    return stats


@router.get("/player/{player_id}/matchup")
def player_matchup(
    player_id: str,
    season: int = Query(...),
    week: int = Query(..., ge=1, le=22),
):
    """
    Given a player and upcoming week, return the opponent's defensive profile
    against the player's position — one-stop matchup check.

    Example: GET /api/matchups/player/00-0033873/matchup?season=2024&week=12
    """
    info = get_player_info(player_id)
    if not info:
        raise HTTPException(status_code=404, detail=f"Player '{player_id}' not found.")

    team = info.get("team") or info.get("recent_team")
    position = info.get("position")
    if not team or not position:
        raise HTTPException(status_code=422, detail="Player team/position not available.")

    # Find next game
    games = get_upcoming_games(team, season, week, n=1)
    if not games:
        raise HTTPException(
            status_code=404,
            detail=f"No game found for {team} in week {week}.",
        )

    game = games[0]
    opponent = game["away_team"] if game["home_team"] == team else game["home_team"]

    defense = get_opponent_defense_stats(opponent, season, position)

    return {
        "player_id": player_id,
        "player_name": info.get("player_name"),
        "team": team,
        "position": position,
        "week": week,
        "opponent": opponent,
        "game": game,
        "opponent_defense_vs_position": defense,
    }
