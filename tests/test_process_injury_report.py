"""
Tests for scripts/data_processing/process_injury_report.py.

All tests run offline: reports are small hand-made tables
(tests/injury_report_fakes.py), and files go to pytest's temporary folder
(tmp_path), so the real data/ folder is never touched.
"""

from datetime import datetime

import pandas as pd
import pytest

from scripts.data_processing import process_injury_report as script
from scripts.data_processing.process_injury_report import (
    OUTPUT_COLUMNS,
    find_latest_raw_report,
    process_injury_report,
    report_slot_from_path,
)
from tests.injury_report_fakes import make_report, report_row
from utils.name_matching import MATCHED, TEAM_MISMATCH, UNMATCHED


REPORT_SLOT = datetime(2026, 11, 26, 17, 30)


def make_registry() -> pd.DataFrame:
    """A tiny player registry, shaped like player_registry.csv."""
    return pd.DataFrame(
        {
            "PERSON_ID": [1628369, 1630202, 203999],
            "DISPLAY_FIRST_LAST": ["Jayson Tatum", "Payton Pritchard", "Nikola Jokić"],
            "TEAM_ID": [1610612738, 1610612738, 1610612743],
            "TEAM_ABBREVIATION": ["BOS", "BOS", "DEN"],
            "ROSTERSTATUS": [1, 1, 1],
            "SEASON": ["2026-27"] * 3,
            "DOWNLOADED_AT": ["2026-12-04T11:36:15-05:00"] * 3,
        }
    )


def process(rows: list[dict]) -> pd.DataFrame:
    """Process a hand-made report against the tiny registry."""
    return process_injury_report(make_report(rows), make_registry(), REPORT_SLOT)


def row_for(processed: pd.DataFrame, report_name: str) -> pd.Series:
    """The processed row for a player, by the name printed in the report."""
    return processed[processed["REPORT_PLAYER_NAME"] == report_name].iloc[0]


# --------------------------------------------------
# Finding the report and its slot
# --------------------------------------------------

def test_latest_raw_report_is_the_newest_file(tmp_path):
    for name in [
        "injury_report_2026-12-04_0900.csv",
        "injury_report_2026-12-04_1730.csv",
        "injury_report_2025-01-15_1700.csv",
    ]:
        (tmp_path / name).write_text("")

    latest = find_latest_raw_report(tmp_path)

    assert latest.name == "injury_report_2026-12-04_1730.csv"


def test_no_saved_reports_raises_and_says_what_to_run(tmp_path):
    with pytest.raises(ValueError, match="get_injury_report"):
        find_latest_raw_report(tmp_path)


def test_report_slot_is_read_from_the_file_name(tmp_path):
    path = tmp_path / "injury_report_2026-12-04_1645.csv"

    assert report_slot_from_path(path) == datetime(2026, 12, 4, 16, 45)


def test_unexpected_file_name_raises(tmp_path):
    with pytest.raises(ValueError, match="Unexpected injury report file name"):
        report_slot_from_path(tmp_path / "injury_report_latest.csv")


# --------------------------------------------------
# Processing
# --------------------------------------------------

def test_placeholder_rows_are_removed():
    processed = process(
        [
            report_row("Tatum, Jayson"),
            report_row(None, status=None, reason="NOT YET SUBMITTED"),
        ]
    )

    assert processed["REPORT_PLAYER_NAME"].tolist() == ["Tatum, Jayson"]


def test_matched_row_gets_team_abbreviation_and_player_id():
    processed = process([report_row("Tatum, Jayson")])

    tatum = row_for(processed, "Tatum, Jayson")
    assert tatum["TEAM_ABBREVIATION"] == "BOS"
    assert tatum["PLAYER_ID"] == 1628369
    assert tatum["PLAYER_NAME"] == "Jayson Tatum"
    assert tatum["MATCH_STATUS"] == MATCHED


def test_rows_that_cannot_be_matched_are_kept_and_flagged():
    processed = process(
        [
            # Listed by Boston, but the registry has him on Denver.
            report_row("Jokic, Nikola"),
            # Not in the registry at all.
            report_row("Nobody, Some"),
        ]
    )

    jokic = row_for(processed, "Jokic, Nikola")
    assert jokic["MATCH_STATUS"] == TEAM_MISMATCH
    assert jokic["PLAYER_ID"] == 203999  # ID kept: the name is unique

    nobody = row_for(processed, "Nobody, Some")
    assert nobody["MATCH_STATUS"] == UNMATCHED
    assert pd.isna(nobody["PLAYER_ID"])  # never guessed


def test_output_has_the_expected_columns_and_provenance():
    processed = process([report_row("Tatum, Jayson")])

    assert processed.columns.tolist() == OUTPUT_COLUMNS
    assert processed.loc[0, "REPORT_SLOT"] == REPORT_SLOT
    assert processed.loc[0, "GAME_DATE"] == pd.Timestamp(2026, 11, 26)
    assert processed.loc[0, "INJURY_STATUS"] == "Out"


def test_row_order_does_not_depend_on_the_input_order():
    rows = [
        report_row("Tatum, Jayson"),
        report_row("Pritchard, Payton"),
        report_row("Nobody, Some"),
    ]

    forwards = process(rows)
    backwards = process(list(reversed(rows)))

    pd.testing.assert_frame_equal(forwards, backwards)
    assert forwards["REPORT_PLAYER_NAME"].tolist() == [
        "Nobody, Some",
        "Pritchard, Payton",
        "Tatum, Jayson",
    ]


def test_report_with_only_placeholders_gives_an_empty_table():
    # Early in the day, no team may have submitted yet.
    processed = process([report_row(None, status=None, reason="NOT YET SUBMITTED")])

    assert processed.empty
    assert processed.columns.tolist() == OUTPUT_COLUMNS


def test_raw_report_passed_in_is_not_changed():
    raw_report = make_report([report_row("Tatum, Jayson")])
    original = raw_report.copy()

    process_injury_report(raw_report, make_registry(), REPORT_SLOT)

    pd.testing.assert_frame_equal(raw_report, original)


# --------------------------------------------------
# main (whole script)
# --------------------------------------------------

def test_main_processes_the_newest_saved_report(monkeypatch, tmp_path):
    raw_folder = tmp_path / "injury_reports"
    raw_folder.mkdir()
    make_report([report_row("Tatum, Jayson")]).to_csv(
        raw_folder / "injury_report_2026-12-04_1645.csv", index=False
    )
    registry_path = tmp_path / "player_registry.csv"
    make_registry().to_csv(registry_path, index=False)
    output_path = tmp_path / "processed" / "injury_report_pro.csv"

    monkeypatch.setattr(script, "INJURY_REPORTS_DIR", raw_folder)
    monkeypatch.setattr(script, "PLAYER_REGISTRY_PATH", registry_path)
    monkeypatch.setattr(script, "PROCESSED_INJURY_REPORT_PATH", output_path)

    script.main()

    saved = pd.read_csv(output_path)
    assert saved.columns.tolist() == OUTPUT_COLUMNS
    assert saved.loc[0, "PLAYER_ID"] == 1628369
    assert saved.loc[0, "REPORT_SLOT"] == "2026-12-04 16:45:00"
