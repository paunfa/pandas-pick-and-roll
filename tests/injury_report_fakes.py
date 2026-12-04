"""
Shared stand-ins for injury report tests.

These build small, hand-made injury reports and a fake version of the
nbainjuries package, so tests run offline and without Java.

Used by:
    tests/test_nba_injuries.py
    tests/test_get_injury_report.py

The fixture that installs the fake module lives in tests/conftest.py.
"""

from types import SimpleNamespace

import pandas as pd

from utils.nba_injuries import EXPECTED_COLUMNS


def make_report(rows: list[dict]) -> pd.DataFrame:
    """Build a small injury report with every expected column."""
    return pd.DataFrame(rows, columns=EXPECTED_COLUMNS)


def report_row(player_name, status="Out", reason="Injury/Illness - Ankle") -> dict:
    """Build one injury report row; pass None as the name for a placeholder."""
    return {
        "Game Date": "11/26/2026",
        "Game Time": "07:30 (ET)",
        "Matchup": "BOS@NYK",
        "Team": "Boston Celtics",
        "Player Name": player_name,
        "Current Status": status,
        "Reason": reason,
    }


def make_fake_injury_module(is_valid=True, report_data=None, available_slots=None):
    """
    Build a stand-in for nbainjuries' injury module.

    Args:
        is_valid: What check_reportvalid returns for every slot.
        report_data: What get_reportdata returns.
        available_slots: If given, only these slots are "published", and
            is_valid is ignored. Used to test looking back for a report.

    The fake records every timestamp it receives in `received`, and every
    download in `downloaded`, so tests can check what was asked for.
    """
    received = []
    downloaded = []

    def check_reportvalid(timestamp):
        received.append(timestamp)
        if available_slots is not None:
            return timestamp in available_slots
        return is_valid

    def get_reportdata(timestamp, return_df):
        received.append(timestamp)
        downloaded.append(timestamp)
        return report_data

    return SimpleNamespace(
        check_reportvalid=check_reportvalid,
        get_reportdata=get_reportdata,
        received=received,
        downloaded=downloaded,
    )
