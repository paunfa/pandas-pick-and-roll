"""
Tests for scripts/data_collection/get_player_registry.py.

All tests run offline. The NBA.com download is replaced with a small
hand-made table, and files are written to pytest's temporary folder
(tmp_path), so the real data/ folder is never touched.
"""

from datetime import datetime

import numpy as np
import pandas as pd
import pytest

from scripts.data_collection import get_player_registry
from scripts.data_collection.get_player_registry import clean_player_registry
from utils.name_matching import MATCHED, match_injuries_to_players
from utils.nba_injuries import REPORT_TIMEZONE


SEASON = "2026-27"
DOWNLOADED_AT = datetime(2026, 12, 2, 9, 30, tzinfo=REPORT_TIMEZONE)


def make_downloaded_registry(rows: list[tuple]) -> pd.DataFrame:
    """
    Build a fake NBA.com response from
    (PERSON_ID, DISPLAY_FIRST_LAST, TEAM_ABBREVIATION) tuples.

    Includes an extra column we don't keep, like the real response.
    """
    return pd.DataFrame(
        {
            "PERSON_ID": [row[0] for row in rows],
            "DISPLAY_FIRST_LAST": [row[1] for row in rows],
            "TEAM_ID": [1610612738 for _row in rows],
            "TEAM_ABBREVIATION": [row[2] for row in rows],
            "ROSTERSTATUS": [1 for _row in rows],
            "PLAYER_SLUG": ["unused" for _row in rows],
        }
    )


def clean(rows: list[tuple]) -> pd.DataFrame:
    """Clean a fake registry with the standard season and download time."""
    return clean_player_registry(
        make_downloaded_registry(rows), season=SEASON, downloaded_at=DOWNLOADED_AT
    )


# --------------------------------------------------
# clean_player_registry
# --------------------------------------------------

def test_keeps_needed_columns_and_adds_season_and_download_time():
    registry = clean([(1628369, "Jayson Tatum", "BOS")])

    assert registry.columns.tolist() == [
        "PERSON_ID",
        "DISPLAY_FIRST_LAST",
        "TEAM_ID",
        "TEAM_ABBREVIATION",
        "ROSTERSTATUS",
        "SEASON",
        "DOWNLOADED_AT",
    ]
    assert registry.loc[0, "SEASON"] == "2026-27"
    assert registry.loc[0, "DOWNLOADED_AT"] == "2026-12-02T09:30:00-05:00"


@pytest.mark.parametrize("missing_team", [None, np.nan, "", "   "])
def test_players_without_a_team_get_a_blank_team(missing_team):
    registry = clean([(444, "Free Agent", missing_team)])

    assert registry.loc[0, "TEAM_ABBREVIATION"] == ""


def test_rows_are_sorted_by_player_id_with_a_clean_index():
    registry = clean(
        [(300, "Player C", "BOS"), (100, "Player A", "MIA"), (200, "Player B", "LAL")]
    )

    assert registry["PERSON_ID"].tolist() == [100, 200, 300]
    assert registry.index.tolist() == [0, 1, 2]


def test_player_id_is_a_whole_number():
    registry = clean([(1628369, "Jayson Tatum", "BOS")])

    assert pd.api.types.is_integer_dtype(registry["PERSON_ID"])


def test_missing_column_raises_and_names_it():
    downloaded = make_downloaded_registry([(1, "A Player", "BOS")])

    with pytest.raises(ValueError, match="TEAM_ABBREVIATION"):
        clean_player_registry(
            downloaded.drop(columns=["TEAM_ABBREVIATION"]),
            season=SEASON,
            downloaded_at=DOWNLOADED_AT,
        )


def test_empty_download_raises():
    with pytest.raises(ValueError, match="no players"):
        clean([])


def test_duplicate_player_ids_raise_and_name_them():
    with pytest.raises(ValueError, match="777"):
        clean([(777, "Same Id", "BOS"), (777, "Same Id Again", "MIA")])


def test_downloaded_registry_is_not_modified():
    downloaded = make_downloaded_registry(
        [(300, "Player C", None), (100, "Player A", "MIA")]
    )
    downloaded_before = downloaded.copy()

    clean_player_registry(downloaded, season=SEASON, downloaded_at=DOWNLOADED_AT)

    pd.testing.assert_frame_equal(downloaded, downloaded_before)


def test_cleaned_registry_works_with_the_player_matcher():
    """
    Contract test: the registry this script produces must be accepted by
    match_injuries_to_players, the step that uses it next.
    """
    registry = clean([(1628369, "Jayson Tatum", "BOS"), (444, "Free Agent", None)])
    injuries = pd.DataFrame(
        {"Player Name": ["Tatum, Jayson"], "TEAM_ABBREVIATION": ["BOS"]}
    )

    matched_injuries = match_injuries_to_players(injuries, registry)

    assert matched_injuries.loc[0, "MATCH_STATUS"] == MATCHED
    assert matched_injuries.loc[0, "PLAYER_ID"] == 1628369


# --------------------------------------------------
# main (whole script, with the download faked)
# --------------------------------------------------

def test_main_downloads_cleans_and_saves_the_registry(monkeypatch, tmp_path):
    output_path = tmp_path / "player_registry.csv"
    requested_seasons = []

    def fake_download(season):
        requested_seasons.append(season)
        return make_downloaded_registry(
            [(200, "Player B", "LAL"), (100, "Player A", None)]
        )

    monkeypatch.setattr(get_player_registry, "download_player_registry", fake_download)
    monkeypatch.setattr(get_player_registry, "determine_target_season", lambda: SEASON)
    monkeypatch.setattr(get_player_registry, "PLAYER_REGISTRY_PATH", output_path)

    get_player_registry.main()

    saved_registry = pd.read_csv(output_path, keep_default_na=False)
    assert requested_seasons == [SEASON]
    assert saved_registry["PERSON_ID"].tolist() == [100, 200]
    assert saved_registry["TEAM_ABBREVIATION"].tolist() == ["", "LAL"]
    assert (saved_registry["SEASON"] == SEASON).all()
