"""
Tests for utils.fantasy_scoring.calculate_fantasy_points.

These tests run offline and use small in-code stat lines, so they verify
the scoring logic without depending on collected data files.
"""

import pandas as pd
import pytest

from config.scoring import YAHOO_SCORING
from utils.fantasy_scoring import calculate_fantasy_points


# 20 PTS, 10 REB, 5 AST, 2 STL, 1 BLK, 3 TOV
SAMPLE_STAT_LINE = {
    "PTS": 20,
    "REB": 10,
    "AST": 5,
    "STL": 2,
    "BLK": 1,
    "TOV": 3,
}

# 20*1.0 + 10*1.2 + 5*1.5 + 2*3.0 + 1*3.0 + 3*(-1.0)
SAMPLE_YAHOO_POINTS = 45.5


def test_known_stat_line_yahoo_scoring():
    result = calculate_fantasy_points(SAMPLE_STAT_LINE, YAHOO_SCORING)

    assert result == pytest.approx(SAMPLE_YAHOO_POINTS)


def test_dict_and_series_inputs_match():
    from_dict = calculate_fantasy_points(SAMPLE_STAT_LINE, YAHOO_SCORING)
    from_series = calculate_fantasy_points(
        pd.Series(SAMPLE_STAT_LINE), YAHOO_SCORING
    )

    assert from_dict == pytest.approx(from_series)


def test_missing_stat_counts_as_zero():
    stat_line_without_blocks = {
        stat: value
        for stat, value in SAMPLE_STAT_LINE.items()
        if stat != "BLK"
    }

    result = calculate_fantasy_points(stat_line_without_blocks, YAHOO_SCORING)

    # Removing 1 BLK removes 3.0 fantasy points.
    assert result == pytest.approx(SAMPLE_YAHOO_POINTS - 3.0)


def test_empty_scoring_config_returns_zero():
    # ESPN_SCORING and CUSTOM_SCORING are currently empty dictionaries.
    result = calculate_fantasy_points(SAMPLE_STAT_LINE, {})

    assert result == 0.0


def test_vectorized_formula_matches_utility():
    """
    process_player_game_logs.py computes FANTASY_POINTS with an inline
    vectorized formula. This test repeats that formula on a small DataFrame
    and checks it agrees with the row-by-row utility.

    Limitation: the formula is duplicated here, so a change to the script
    would not be detected by this test.
    """
    player_game_logs = pd.DataFrame(
        [
            SAMPLE_STAT_LINE,
            {"PTS": 0, "REB": 0, "AST": 0, "STL": 0, "BLK": 0, "TOV": 0},
            {"PTS": 31, "REB": 4, "AST": 9, "STL": 1, "BLK": 0, "TOV": 6},
        ]
    )

    vectorized_points = sum(
        player_game_logs[stat] * weight
        for stat, weight in YAHOO_SCORING.items()
    )

    row_by_row_points = player_game_logs.apply(
        calculate_fantasy_points,
        axis=1,
        scoring=YAHOO_SCORING,
    )

    pd.testing.assert_series_equal(
        vectorized_points,
        row_by_row_points,
        check_names=False,
    )
