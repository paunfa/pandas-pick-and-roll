"""
Load, time-align, and clean official NBA injury reports.

The NBA publishes injury reports as PDFs named by US Eastern time
(for example "Injury-Report_2026-11-26_05_30PM.pdf"). The nbainjuries
package downloads and parses them.

Key term, "report slot": the publication time that identifies a report,
written as a naive datetime in US Eastern time.
    - Since 2025-12-22 09:00, reports come every 15 minutes
      (:00, :15, :30, :45), for example 2026-11-26 17:30.
    - Before that, reports came once an hour (on the hour), for example
      2025-01-15 17:00.

Design notes:
    - nbainjuries starts a Java virtual machine (JVM) when it is imported,
      so it is imported lazily inside _import_injury_module(). Importing
      this module therefore does not require Java; only fetching a report
      does.
    - round_to_report_slot() converts any timestamp into the report slot
      that nbainjuries expects.
    - download_injury_report() returns a report exactly as received (raw);
      clean_injury_report() removes placeholder rows; load_injury_report()
      does both.
    - clean_injury_report() is a pure function, so it can be tested
      without downloading anything.
"""

from datetime import datetime
from types import ModuleType

import pandas as pd

from utils.nba_season import NBA_TIMEZONE


# NBA injury reports are published in US Eastern time.
REPORT_TIMEZONE = NBA_TIMEZONE

# Reports are published every 15 minutes (on :00, :15, :30, :45)...
REPORT_INTERVAL_MINUTES = 15

# ...starting from this moment (US Eastern). Earlier reports were hourly.
FIFTEEN_MINUTE_REPORTS_START = datetime(2025, 12, 22, 9, 0)

EXPECTED_COLUMNS = [
    "Game Date",
    "Game Time",
    "Matchup",
    "Team",
    "Player Name",
    "Current Status",
    "Reason",
]

# Placeholder text for teams that have not submitted their report yet.
NOT_SUBMITTED_REASON = "NOT YET SUBMITTED"


def round_to_report_slot(timestamp: datetime) -> datetime:
    """
    Convert any timestamp into the report slot nbainjuries expects.

    - Time-zone-aware timestamps are converted to US Eastern time
      (daylight saving time is handled automatically).
    - Naive timestamps (no time zone) are assumed to already be in
      US Eastern time.
    - The result is rounded DOWN to the most recent slot, with seconds and
      microseconds set to zero: to 15 minutes from 2025-12-22 09:00, and to
      the hour before that, when reports were hourly. Rounding down never
      asks for a report from the future.

    Args:
        timestamp: Any datetime, naive or time-zone-aware.

    Returns:
        A naive datetime in US Eastern time on a report slot. It is
        naive because nbainjuries compares it with naive datetimes, and
        Python cannot compare naive and aware datetimes.

    Example:
        2026-11-26 17:40          -> 2026-11-26 17:30
        2026-11-26 22:40 UTC      -> 2026-11-26 17:30  (EST, UTC-5)
        2026-07-15 22:40 UTC      -> 2026-07-15 18:30  (EDT, UTC-4)
        2025-01-15 17:40          -> 2025-01-15 17:00  (hourly era)
    """

    if timestamp.tzinfo is not None:
        timestamp = timestamp.astimezone(REPORT_TIMEZONE).replace(tzinfo=None)

    if timestamp < FIFTEEN_MINUTE_REPORTS_START:
        # Hourly era: the report for 5:40 is the 5:00 report.
        return timestamp.replace(minute=0, second=0, microsecond=0)

    # Round the minute down to a multiple of 15. "//" divides and drops the
    # remainder, for example 40 // 15 = 2, and 2 * 15 = 30, so 5:40 -> 5:30.
    slot_minute = (
        timestamp.minute // REPORT_INTERVAL_MINUTES * REPORT_INTERVAL_MINUTES
    )

    return timestamp.replace(minute=slot_minute, second=0, microsecond=0)


def latest_report_slot(now: datetime | None = None) -> datetime:
    """
    Return the most recent report slot (the one at or just before "now").

    Args:
        now: The moment to use as "now". Defaults to the current time in
            US Eastern time. Pass a fixed value in tests so results are
            deterministic.

    Returns:
        A naive US Eastern datetime on a report slot.
    """

    if now is None:
        now = datetime.now(REPORT_TIMEZONE)

    return round_to_report_slot(now)


def clean_injury_report(parsed_report: pd.DataFrame) -> pd.DataFrame:
    """
    Validate and clean a parsed NBA injury report.

    This is a pure function: it does not download anything and does not
    modify the DataFrame passed in.

    Steps:
        1. Check that all EXPECTED_COLUMNS are present.
        2. Remove rows with no player name or status (placeholders for
           teams that have not submitted reports).
        3. Remove any remaining "NOT YET SUBMITTED" placeholder rows,
           ignoring capitalization and surrounding spaces.
        4. Reset the index.

    Args:
        parsed_report: Injury report as parsed by nbainjuries.

    Returns:
        A new DataFrame containing only actual player records.

    Raises:
        ValueError: If any expected column is missing.
    """

    missing_columns = [
        column for column in EXPECTED_COLUMNS
        if column not in parsed_report.columns
    ]

    if missing_columns:
        raise ValueError(
            f"Injury report is missing expected columns: {missing_columns}"
        )

    # Remove placeholders for teams that have not submitted reports.
    player_rows = parsed_report.dropna(
        subset=["Player Name", "Current Status"]
    ).copy()

    # Exclude any remaining unsubmitted-report placeholders. Matching ignores
    # capitalization and surrounding spaces, consistent with how nbainjuries
    # itself detects these rows.
    normalized_reason = (
        player_rows["Reason"]
        .fillna("")
        .astype(str)
        .str.strip()
        .str.casefold()
    )

    player_rows = player_rows[
        normalized_reason.ne(NOT_SUBMITTED_REASON.casefold())
    ].copy()

    return player_rows.reset_index(drop=True)


def _import_injury_module() -> ModuleType:
    """
    Import nbainjuries' injury module on demand.

    Importing nbainjuries starts a Java virtual machine, so the import lives
    here instead of at the top of the file. It runs only when a report is
    actually fetched. Python caches imports, so calling this repeatedly
    does not start Java again.

    This function is also a "seam": tests replace it with a fake module so
    load_injury_report() can be tested without Java or network access.
    """

    from nbainjuries import injury

    return injury


def is_report_available(requested_time: datetime) -> bool:
    """
    Check whether NBA.com has published the report for a time's slot,
    without downloading it.

    Note: nbainjuries hides all errors here, so "no internet connection"
    also returns False.

    Args:
        requested_time: Any datetime (naive US Eastern, or time-zone-aware).
            It is rounded down to its report slot.

    Returns:
        True if the report exists, otherwise False.
    """

    report_slot = round_to_report_slot(requested_time)
    injury_module = _import_injury_module()

    return injury_module.check_reportvalid(report_slot)


def download_injury_report(requested_time: datetime) -> pd.DataFrame:
    """
    Download an official NBA injury report exactly as received (raw).

    Nothing is removed or changed, including placeholder rows for teams
    that have not submitted yet. Use load_injury_report() for a cleaned
    report.

    Args:
        requested_time: Any datetime (naive US Eastern, or time-zone-aware).
            It is rounded down to its report slot.

    Returns:
        The report as parsed by nbainjuries.

    Raises:
        ValueError: If no valid report exists for the slot, or if
            nbainjuries does not return a table.
    """

    report_slot = round_to_report_slot(requested_time)
    injury_module = _import_injury_module()

    if not injury_module.check_reportvalid(report_slot):
        raise ValueError(
            f"No valid NBA injury report found for {report_slot} "
            f"(US Eastern)."
        )

    downloaded_report = injury_module.get_reportdata(
        timestamp=report_slot,
        return_df=True,
    )

    if not isinstance(downloaded_report, pd.DataFrame):
        raise ValueError("The injury report did not return a DataFrame.")

    return downloaded_report


def load_injury_report(requested_time: datetime) -> pd.DataFrame:
    """
    Download, validate, and clean an official NBA injury report.

    Args:
        requested_time: Any datetime (naive US Eastern, or time-zone-aware).
            It is rounded down to its report slot.

    Returns:
        A DataFrame containing actual player records, excluding
        placeholder rows for teams that have not submitted reports.

    Raises:
        ValueError: If no valid report exists for the slot, or if the report
            has an unexpected structure.
    """

    return clean_injury_report(download_injury_report(requested_time))
