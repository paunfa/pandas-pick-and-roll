"""
Tests for scripts/data_collection/get_injury_report.py.

All tests run offline and without Java: the nbainjuries package is replaced
with a fake (tests/injury_report_fakes.py + the use_fake_injury_module
fixture in tests/conftest.py), and files go to pytest's temporary folder
(tmp_path), so the real data/ folder is never touched.
"""

import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from scripts.data_collection import get_injury_report
from scripts.data_collection.get_injury_report import (
    find_latest_available_slot,
    injury_report_path,
    parse_requested_time,
    recent_report_slots,
    save_injury_report,
)
from tests.injury_report_fakes import make_fake_injury_module, make_report, report_row


# A fixed "now" (naive = US Eastern), so results never depend on the clock.
FIXED_NOW = datetime(2026, 12, 4, 17, 40)


def make_raw_report() -> pd.DataFrame:
    """One real player row plus one placeholder row (team not submitted)."""
    return make_report(
        [
            report_row("Tatum, Jayson"),
            report_row(None, status=None, reason="NOT YET SUBMITTED"),
        ]
    )


# --------------------------------------------------
# File names and slots
# --------------------------------------------------

def test_file_name_uses_date_and_24_hour_time(tmp_path):
    path = injury_report_path(datetime(2026, 12, 4, 17, 30), tmp_path)

    assert path == tmp_path / "injury_report_2026-12-04_1730.csv"


def test_file_names_sort_in_time_order(tmp_path):
    slots = [
        datetime(2026, 12, 4, 9, 0),
        datetime(2026, 12, 4, 17, 30),
        datetime(2026, 12, 5, 8, 15),
    ]
    file_names = [injury_report_path(slot, tmp_path).name for slot in slots]

    assert sorted(file_names) == file_names


def test_recent_report_slots_are_newest_first_and_15_minutes_apart():
    assert recent_report_slots(FIXED_NOW, 4) == [
        datetime(2026, 12, 4, 17, 30),
        datetime(2026, 12, 4, 17, 15),
        datetime(2026, 12, 4, 17, 0),
        datetime(2026, 12, 4, 16, 45),
    ]


# --------------------------------------------------
# Looking back for the latest published report
# --------------------------------------------------

def test_latest_slot_is_used_when_published(use_fake_injury_module):
    use_fake_injury_module(make_fake_injury_module(is_valid=True))

    assert find_latest_available_slot(FIXED_NOW) == datetime(2026, 12, 4, 17, 30)


def test_looks_back_when_latest_slot_is_not_published_yet(use_fake_injury_module):
    use_fake_injury_module(
        make_fake_injury_module(available_slots={datetime(2026, 12, 4, 17, 0)})
    )

    assert find_latest_available_slot(FIXED_NOW) == datetime(2026, 12, 4, 17, 0)


def test_no_published_report_raises_and_names_the_time_window(use_fake_injury_module):
    use_fake_injury_module(make_fake_injury_module(is_valid=False))

    with pytest.raises(ValueError, match="2026-12-04 16:45:00 and 2026-12-04 17:30:00"):
        find_latest_available_slot(FIXED_NOW)


# --------------------------------------------------
# Saving
# --------------------------------------------------

def test_report_is_saved_exactly_as_received(use_fake_injury_module, tmp_path):
    use_fake_injury_module(make_fake_injury_module(report_data=make_raw_report()))

    saved_path = save_injury_report(datetime(2026, 12, 4, 17, 30), tmp_path)

    saved_report = pd.read_csv(saved_path)
    assert len(saved_report) == 2  # the placeholder row is kept (raw)
    assert saved_report["Player Name"].tolist()[0] == "Tatum, Jayson"


def test_already_saved_report_is_not_downloaded_again(use_fake_injury_module, tmp_path):
    fake = use_fake_injury_module(make_fake_injury_module(report_data=make_raw_report()))
    existing_file = injury_report_path(datetime(2026, 12, 4, 17, 30), tmp_path)
    existing_file.write_text("already here")

    saved_path = save_injury_report(datetime(2026, 12, 4, 17, 30), tmp_path)

    assert saved_path == existing_file
    assert fake.downloaded == []
    assert existing_file.read_text() == "already here"


def test_missing_folder_is_created(use_fake_injury_module, tmp_path):
    use_fake_injury_module(make_fake_injury_module(report_data=make_raw_report()))
    new_folder = tmp_path / "injury_reports"

    saved_path = save_injury_report(datetime(2026, 12, 4, 17, 30), new_folder)

    assert saved_path.exists()


# --------------------------------------------------
# The --at option
# --------------------------------------------------

def test_requested_time_is_read_from_text():
    assert parse_requested_time(" 2025-01-15 17:30 ") == datetime(2025, 1, 15, 17, 30)


@pytest.mark.parametrize("bad_text", ["2025-01-15", "15/01/2025 17:30", "yesterday"])
def test_badly_formatted_time_raises_with_an_example(bad_text):
    with pytest.raises(ValueError, match="2025-01-15 17:30"):
        parse_requested_time(bad_text)


# --------------------------------------------------
# main (whole script)
# --------------------------------------------------

@pytest.fixture
def run_in_temporary_folder(monkeypatch, tmp_path):
    """Point the script at tmp_path and freeze "now" at FIXED_NOW."""
    monkeypatch.setattr(get_injury_report, "INJURY_REPORTS_DIR", tmp_path)
    monkeypatch.setattr(get_injury_report, "current_time", lambda: FIXED_NOW)
    return tmp_path


def test_main_saves_the_latest_published_report(
    use_fake_injury_module, run_in_temporary_folder
):
    use_fake_injury_module(
        make_fake_injury_module(
            report_data=make_raw_report(),
            available_slots={datetime(2026, 12, 4, 17, 15)},
        )
    )

    get_injury_report.main([])

    saved_files = [path.name for path in run_in_temporary_folder.iterdir()]
    assert saved_files == ["injury_report_2026-12-04_1715.csv"]


def test_main_with_at_saves_that_exact_slot(
    use_fake_injury_module, run_in_temporary_folder
):
    fake = use_fake_injury_module(make_fake_injury_module(report_data=make_raw_report()))

    get_injury_report.main(["--at", "2025-01-15 17:30"])

    # Hourly era: 17:30 belongs to the 17:00 report.
    saved_files = [path.name for path in run_in_temporary_folder.iterdir()]
    assert saved_files == ["injury_report_2025-01-15_1700.csv"]
    assert fake.downloaded == [datetime(2025, 1, 15, 17, 0)]


def test_expected_error_shows_a_clean_message_not_a_traceback():
    # Runs the real command in a fresh Python process, exactly as you would
    # in the terminal. A bad --at value fails before any download, so this
    # needs no internet or Java.
    project_root = Path(__file__).resolve().parent.parent

    result = subprocess.run(
        [sys.executable, "-m", "scripts.data_collection.get_injury_report",
         "--at", "yesterday"],
        cwd=project_root,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 1  # 1 = failure
    assert "Error: Could not read the time 'yesterday'" in result.stderr
    assert "Traceback" not in result.stderr
