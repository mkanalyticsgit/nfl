"""Tests for data/season_data.py. Run from the backend folder: python -m unittest discover tests"""

import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import duckdb
import pandas as pd

from data import season_data
from data.season_data import replace_season, shape_seasonal, shape_weekly, validate


def make_db() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(":memory:")
    con.execute("CREATE TABLE rosters (season INTEGER, player_id VARCHAR, player_name VARCHAR, team VARCHAR, position VARCHAR)")
    con.execute("CREATE TABLE schedules (game_id VARCHAR, season BIGINT, week BIGINT, home_team VARCHAR, away_team VARCHAR)")
    con.execute(
        "CREATE TABLE weekly_stats (player_id VARCHAR, position VARCHAR, recent_team VARCHAR, season INTEGER, "
        "week INTEGER, season_type VARCHAR, opponent_team VARCHAR, interceptions DOUBLE, dakota DOUBLE)"
    )
    con.execute("CREATE TABLE seasonal_stats (player_id VARCHAR, season INTEGER, games BIGINT, wopr_x DOUBLE)")
    con.execute("INSERT INTO rosters VALUES (2025, 'p1', 'Old', 'KC', 'QB'), (2026, 'stale', 'Stale', 'KC', 'QB')")
    con.execute("INSERT INTO schedules VALUES ('2025_01_KC_BUF', 2025, 1, 'BUF', 'KC')")
    con.execute("INSERT INTO weekly_stats VALUES ('p1', 'QB', 'KC', 2025, 1, 'REG', 'BUF', 1, 0.1)")
    con.execute("INSERT INTO seasonal_stats VALUES ('p1', 2025, 1, 0.5)")
    return con


def frames(season: int = 2026) -> dict[str, pd.DataFrame]:
    return {
        "rosters": pd.DataFrame({"season": [season], "player_id": ["p1"], "player_name": ["New"], "team": ["KC"], "position": ["QB"]}),
        "schedules": pd.DataFrame({"game_id": [f"{season}_01_KC_BUF"], "season": [season], "week": [1], "home_team": ["BUF"], "away_team": ["KC"]}),
        "weekly_stats": pd.DataFrame({
            "player_id": ["p1"], "position": ["QB"], "recent_team": ["KC"], "season": [season], "week": [1],
            "season_type": ["REG"], "opponent_team": ["BUF"], "interceptions": [2.0], "new_only": [9],
        }),
        "seasonal_stats": pd.DataFrame({"player_id": ["p1"], "season": [season], "games": [1]}),
    }


def rows(con, table: str) -> list[tuple]:
    return con.execute(f"SELECT * FROM {table} ORDER BY ALL").fetchall()


class ReplaceSeasonTests(unittest.TestCase):
    def test_replaces_only_target_season_and_reports_unfilled_columns(self):
        con = make_db()
        unfilled = replace_season(con, 2026, frames())
        self.assertEqual(rows(con, "rosters"), [(2025, "p1", "Old", "KC", "QB"), (2026, "p1", "New", "KC", "QB")])
        self.assertEqual(
            rows(con, "weekly_stats"),
            [("p1", "QB", "KC", 2025, 1, "REG", "BUF", 1.0, 0.1), ("p1", "QB", "KC", 2026, 1, "REG", "BUF", 2.0, None)],
        )
        self.assertEqual(unfilled["weekly_stats"], ["dakota"])
        self.assertEqual(unfilled["seasonal_stats"], ["wopr_x"])

    def test_rejects_invalid_data_without_changes(self):
        cases = {
            "empty": lambda f: f.update(schedules=f["schedules"].iloc[0:0]),
            "missing column": lambda f: f.update(weekly_stats=f["weekly_stats"].drop(columns="opponent_team")),
            "wrong season": lambda f: f.update(seasonal_stats=f["seasonal_stats"].assign(season=2025)),
            "duplicate key": lambda f: f.update(seasonal_stats=pd.concat([f["seasonal_stats"]] * 2)),
            "missing id": lambda f: f.update(rosters=f["rosters"].assign(player_id=[None])),
            "missing table": lambda f: f.pop("rosters"),
        }
        for name, corrupt in cases.items():
            with self.subTest(name):
                con = make_db()
                before = {t: rows(con, t) for t in ("rosters", "schedules", "weekly_stats", "seasonal_stats")}
                data = frames()
                corrupt(data)
                with self.assertRaisesRegex(ValueError, {
                    "empty": "no rows", "missing column": "missing columns", "wrong season": "outside season",
                    "duplicate key": "duplicate", "missing id": "without player_id", "missing table": "Expected tables",
                }[name]):
                    replace_season(con, 2026, data)
                self.assertEqual({t: rows(con, t) for t in before}, before)

    def test_rolls_back_every_table_when_a_later_insert_fails(self):
        con = make_db()
        before = {t: rows(con, t) for t in ("rosters", "schedules", "weekly_stats", "seasonal_stats")}
        data = frames()
        data["seasonal_stats"]["games"] = ["not a number"]
        with self.assertRaises(duckdb.Error):
            replace_season(con, 2026, data)
        self.assertEqual({t: rows(con, t) for t in before}, before)


class ShapeTests(unittest.TestCase):
    def raw_weekly(self) -> pd.DataFrame:
        stats = ["attempts", "completions", "passing_yards", "sacks_suffered", "sack_fumbles",
                 "passing_2pt_conversions", "carries", "rushing_yards", "rushing_fumbles",
                 "rushing_2pt_conversions", "targets", "receptions", "receiving_yards",
                 "receiving_fumbles", "receiving_2pt_conversions", "special_teams_tds"]
        df = pd.DataFrame(0, index=range(4), columns=stats)
        df["player_id"] = ["qb", "qb", "lb", "wr"]
        df["week"] = [1, 19, 1, 1]
        df["season_type"] = ["REG", "POST", "REG", "REG"]
        df["team"] = "KC"
        df["passing_interceptions"] = [1, 0, 0, 0]
        df["sack_yards_lost"] = 0
        df.loc[[0, 1], "attempts"] = 30
        df.loc[3, "targets"] = None
        df.loc[3, "special_teams_tds"] = 1
        return df

    def test_weekly_renames_columns_and_keeps_offensive_participants(self):
        weekly = shape_weekly(self.raw_weekly())
        self.assertEqual(weekly["player_id"].tolist(), ["qb", "qb", "wr"])
        for column in ("recent_team", "interceptions", "sacks", "sack_yards"):
            self.assertIn(column, weekly.columns)
        self.assertNotIn("team", weekly.columns)

    def test_seasonal_games_counts_regular_season_offensive_weeks(self):
        weekly = shape_weekly(self.raw_weekly())
        raw = pd.DataFrame({"player_id": ["qb", "wr", "lb"], "season": 2026, "games": [17, 17, 17], "team": "KC"})
        seasonal = shape_seasonal(raw, weekly)
        self.assertEqual(dict(zip(seasonal["player_id"], seasonal["games"])), {"qb": 1, "wr": 1})
        self.assertIn("recent_team", seasonal.columns)

    def test_validate_accepts_good_frames(self):
        validate(frames(), 2026)


class DownloadTests(unittest.TestCase):
    def response(self, body: bytes):
        r = mock.MagicMock()
        r.__enter__.return_value.read.return_value = body
        return r

    @mock.patch.object(season_data.time, "sleep")
    def test_retries_transient_failures(self, _sleep):
        with mock.patch.object(season_data.urllib.request, "urlopen",
                               side_effect=[TimeoutError(), urllib.error.URLError("reset"), self.response(b"ok")]) as urlopen:
            self.assertEqual(season_data._download("https://example.test/x"), b"ok")
        self.assertEqual(urlopen.call_count, 3)

    @mock.patch.object(season_data.time, "sleep")
    def test_does_not_retry_missing_file(self, _sleep):
        missing = urllib.error.HTTPError("https://example.test/x", 404, "Not Found", None, None)
        with mock.patch.object(season_data.urllib.request, "urlopen", side_effect=missing) as urlopen:
            with self.assertRaises(urllib.error.HTTPError):
                season_data._download("https://example.test/x")
        self.assertEqual(urlopen.call_count, 1)


if __name__ == "__main__":
    unittest.main()
