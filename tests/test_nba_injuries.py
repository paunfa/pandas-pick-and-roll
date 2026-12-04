"""
Tests for utils.nba_injuries.

All tests run offline and without Java:
    - Time handling and cleaning are pure functions tested with fixed inputs.
    - Downloading is tested with a fake injury module swapped in through
      the _import_injury_module() seam (see tests/injury_report_fakes.py
      and the use_fake_injury_module fixture in tests/conftest.py).
    - A separate-process test guards the lazy import.
"""

import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from tests.injury_report_fakes import (
    make_fake_injury_module,
    make_report,
    report_row,
)
from utils.nba_injuries import (
    FIFTEEN_MINUTE_REPORTS_START,
    clean_injury_report,
    download_injury_report,
    is_report_available,
    latest_report_slot,
    load_injury_report,
    round_to_report_slot,
)


PROJECT_ROOT = Path(__file__).resolve().parent.parent


# --------------------------------------------------
# round_to_report_slot
# --------------------------------------------------

@pytest.mark.parametrize(
    "timestamp, expected",
    [
        # Naive input: assumed Eastern, rounded down to the 15-minute slot.
        (datetime(2026, 11, 26, 17, 40), datetime(2026, 11, 26, 17, 30)),
        (datetime(2026, 11, 26, 17, 45), datetime(2026, 11, 26, 17, 45)),
        (datetime(2026, 11, 26, 17, 59, 59, 999), datetime(2026, 11, 26, 17, 45)),
        (datetime(2026, 11, 26, 0, 5), datetime(2026, 11, 26, 0, 0)),
        # Aware UTC input in winter: EST is UTC-5.
        (
            datetime(2026, 11, 26, 22, 40, tzinfo=timezone.utc),
            datetime(2026, 11, 26, 17, 30),
        ),
        # Aware UTC input in summer: EDT is UTC-4 (daylight saving time).
        (
            datetime(2026, 7, 15, 22, 40, tzinfo=timezone.utc),
            datetime(2026, 7, 15, 18, 30),
        ),
    ],
)
def test_round_to_report_slot(timestamp, expected):
    assert round_to_report_slot(timestamp) == expected


@pytest.mark.parametrize(
    "timestamp",
    [
        datetime(2026, 11, 26, 17, 40),
        datetime(2026, 11, 26, 22, 40, tzinfo=timezone.utc),
    ],
)
def test_round_to_report_slot_returns_naive_slot(timestamp):
    result = round_to_report_slot(timestamp)

    assert result.tzinfo is None
    assert result.minute % 15 == 0
    assert result.second == 0
    assert result.microsecond == 0


@pytest.mark.parametrize(
    "timestamp, expected",
    [
        # Hourly era (before 2025-12-22 09:00): round down to the hour.
        (datetime(2025, 1, 15, 17, 40), datetime(2025, 1, 15, 17, 0)),
        (datetime(2025, 1, 15, 17, 0), datetime(2025, 1, 15, 17, 0)),
        (datetime(2025, 12, 22, 8, 59), datetime(2025, 12, 22, 8, 0)),
        # From 2025-12-22 09:00: 15-minute slots.
        (datetime(2025, 12, 22, 9, 0), datetime(2025, 12, 22, 9, 0)),
        (datetime(2025, 12, 22, 9, 20), datetime(2025, 12, 22, 9, 15)),
    ],
)
def test_reports_before_the_switch_round_to_the_hour(timestamp, expected):
    assert FIFTEEN_MINUTE_REPORTS_START == datetime(2025, 12, 22, 9, 0)
    assert round_to_report_slot(timestamp) == expected


# --------------------------------------------------
# latest_report_slot
# --------------------------------------------------

def test_latest_report_slot_with_fixed_now():
    fixed_now = datetime(2026, 11, 26, 22, 40, tzinfo=timezone.utc)

    assert latest_report_slot(now=fixed_now) == datetime(2026, 11, 26, 17, 30)


def test_latest_report_slot_default_returns_naive_slot():
    result = latest_report_slot()

    assert result.tzinfo is None
    assert result.minute % 15 == 0
    assert result.second == 0


# --------------------------------------------------
# clean_injury_report
# --------------------------------------------------

def test_clean_keeps_valid_rows():
    report = make_report([report_row("Tatum, Jayson"), report_row("Brown, Jaylen")])

    cleaned = clean_injury_report(report)

    assert cleaned["Player Name"].tolist() == ["Tatum, Jayson", "Brown, Jaylen"]


def test_clean_drops_rows_missing_name_or_status():
    report = make_report(
        [
            report_row("Tatum, Jayson"),
            report_row(None),
            report_row("Brown, Jaylen", status=None),
        ]
    )

    cleaned = clean_injury_report(report)

    assert cleaned["Player Name"].tolist() == ["Tatum, Jayson"]


@pytest.mark.parametrize(
    "placeholder_reason",
    [
        "NOT YET SUBMITTED",
        # Matching ignores capitalization and surrounding spaces.
        "not yet submitted",
        "Not Yet Submitted",
        "  NOT YET SUBMITTED  ",
    ],
)
def test_clean_drops_not_yet_submitted_rows(placeholder_reason):
    report = make_report(
        [
            report_row("Tatum, Jayson"),
            report_row("Placeholder, Team", reason=placeholder_reason),
        ]
    )

    cleaned = clean_injury_report(report)

    assert cleaned["Player Name"].tolist() == ["Tatum, Jayson"]


def test_clean_keeps_rows_with_missing_reason():
    report = make_report([report_row("Tatum, Jayson", reason=None)])

    cleaned = clean_injury_report(report)

    assert len(cleaned) == 1


def test_clean_raises_when_column_missing():
    report = make_report([report_row("Tatum, Jayson")]).drop(columns=["Team"])

    with pytest.raises(ValueError, match="Team"):
        clean_injury_report(report)


def test_clean_resets_index():
    report = make_report(
        [report_row(None), report_row("Tatum, Jayson"), report_row("Brown, Jaylen")]
    )

    cleaned = clean_injury_report(report)

    assert cleaned.index.tolist() == [0, 1]


def test_clean_does_not_modify_input():
    report = make_report([report_row("Tatum, Jayson"), report_row(None)])
    original = report.copy()

    clean_injury_report(report)

    pd.testing.assert_frame_equal(report, original)


# --------------------------------------------------
# Downloading (with a fake injury module)
# --------------------------------------------------

def test_download_returns_report_as_received(use_fake_injury_module):
    # Raw means raw: placeholder rows are kept; cleaning happens later.
    raw_report = make_report([report_row("Tatum, Jayson"), report_row(None)])
    use_fake_injury_module(make_fake_injury_module(report_data=raw_report))

    result = download_injury_report(datetime(2026, 11, 26, 17, 30))

    pd.testing.assert_frame_equal(result, raw_report)


def test_download_raises_when_report_invalid(use_fake_injury_module):
    use_fake_injury_module(make_fake_injury_module(is_valid=False))

    with pytest.raises(ValueError, match="No valid NBA injury report"):
        download_injury_report(datetime(2026, 11, 26, 17, 30))


@pytest.mark.parametrize("is_valid", [True, False])
def test_is_report_available_checks_the_rounded_slot(use_fake_injury_module, is_valid):
    fake = use_fake_injury_module(make_fake_injury_module(is_valid=is_valid))

    assert is_report_available(datetime(2026, 11, 26, 17, 40)) is is_valid
    assert fake.received == [datetime(2026, 11, 26, 17, 30)]
    assert fake.downloaded == []


def test_load_raises_when_report_invalid(use_fake_injury_module):
    use_fake_injury_module(make_fake_injury_module(is_valid=False))

    with pytest.raises(ValueError, match="No valid NBA injury report"):
        load_injury_report(datetime(2026, 11, 26, 17, 30))


def test_load_returns_cleaned_report(use_fake_injury_module):
    raw_report = make_report([report_row("Tatum, Jayson"), report_row(None)])
    use_fake_injury_module(make_fake_injury_module(report_data=raw_report))

    result = load_injury_report(datetime(2026, 11, 26, 17, 30))

    assert result["Player Name"].tolist() == ["Tatum, Jayson"]


def test_load_sends_rounded_slot_to_package(use_fake_injury_module):
    raw_report = make_report([report_row("Tatum, Jayson")])
    fake = use_fake_injury_module(make_fake_injury_module(report_data=raw_report))

    load_injury_report(datetime(2026, 11, 26, 17, 40))

    # Both the validity check and the download received the 17:30 slot.
    assert fake.received == [datetime(2026, 11, 26, 17, 30)] * 2


def test_load_raises_when_package_returns_non_dataframe(use_fake_injury_module):
    use_fake_injury_module(make_fake_injury_module(report_data='{"json": true}'))

    with pytest.raises(ValueError, match="DataFrame"):
        load_injury_report(datetime(2026, 11, 26, 17, 30))


# --------------------------------------------------
# Lazy-import guard
# --------------------------------------------------

def test_importing_module_does_not_load_nbainjuries_or_java():
    """
    Guards a design decision: importing utils.nba_injuries must not import
    nbainjuries (which starts Java). Runs in a fresh Python process so
    nothing imported by other tests can affect the result.
    """
    check = (
        "import sys; "
        f"sys.path.insert(0, {str(PROJECT_ROOT)!r}); "
        "import utils.nba_injuries; "
        "loaded = [m for m in ('nbainjuries', 'jpype') if m in sys.modules]; "
        "print(','.join(loaded))"
    )

    result = subprocess.run(
        [sys.executable, "-c", check],
        capture_output=True,
        text=True,
        check=True,
    )

    assert result.stdout.strip() == ""
