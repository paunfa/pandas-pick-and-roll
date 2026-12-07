"""
Save an official NBA injury report to disk, exactly as received.

By default, saves the latest published report. If the newest report slot
is not published yet, it looks back up to an hour for the most recent one.
Optionally, --at saves the report for one specific past time.

Each report is saved once, as one CSV per report slot. Running the script
again for a slot that is already saved does nothing (no re-download).
The files are raw: nothing is cleaned or removed. Cleaning happens when
the reports are processed later.

How to run (from the project root; needs internet AND Java):
    .venv\\Scripts\\python.exe -m scripts.data_collection.get_injury_report
    .venv\\Scripts\\python.exe -m scripts.data_collection.get_injury_report --at "2025-01-15 17:30"

When to run:
    Whenever you want a record of the current injury report, for example
    before games or before setting a fantasy lineup.

Creates:
    data/raw/injury_reports/injury_report_YYYY-MM-DD_HHMM.csv
    (US Eastern time, 24-hour clock; this folder is not tracked in Git)
"""

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

from utils.nba_injuries import (
    REPORT_INTERVAL_MINUTES,
    REPORT_TIMEZONE,
    download_injury_report,
    is_report_available,
    latest_report_slot,
    round_to_report_slot,
)
from utils.paths import INJURY_REPORT_FILE_NAME_FORMAT, INJURY_REPORTS_DIR


# How many slots to try, newest first: the latest + 3 earlier = one hour.
# The newest report can take a few minutes to appear on NBA.com.
SLOTS_TO_LOOK_BACK = 4

# The format expected by --at.
REQUESTED_TIME_FORMAT = "%Y-%m-%d %H:%M"


def current_time() -> datetime:
    """
    Return the current time in US Eastern time.

    A separate function so tests can replace "now" with a fixed time.
    """

    return datetime.now(REPORT_TIMEZONE)


def injury_report_path(report_slot: datetime, folder: Path) -> Path:
    """
    Return where the report for a slot is saved.

    Example:
        2026-12-04 17:30 -> folder / "injury_report_2026-12-04_1730.csv"
    """

    return folder / report_slot.strftime(INJURY_REPORT_FILE_NAME_FORMAT)


def recent_report_slots(now: datetime, count: int) -> list[datetime]:
    """
    List the most recent report slots, newest first, 15 minutes apart.

    Example (count=3, now=17:40):
        [17:30, 17:15, 17:00]
    """

    newest_slot = latest_report_slot(now)
    slot_length = timedelta(minutes=REPORT_INTERVAL_MINUTES)

    return [newest_slot - slot_length * steps_back for steps_back in range(count)]


def find_latest_available_slot(now: datetime) -> datetime:
    """
    Find the newest report slot that NBA.com has actually published.

    Args:
        now: The current time (time-zone-aware, or naive US Eastern).

    Returns:
        The newest published report slot within the last hour.

    Raises:
        ValueError: If none of the recent slots has a published report.
    """

    candidate_slots = recent_report_slots(now, SLOTS_TO_LOOK_BACK)

    for report_slot in candidate_slots:
        if is_report_available(report_slot):
            return report_slot

    raise ValueError(
        f"No injury report found between {candidate_slots[-1]} and "
        f"{candidate_slots[0]} (US Eastern). It may not be published yet, "
        "or there may be no internet connection. Try again in a few minutes."
    )


def save_injury_report(report_slot: datetime, folder: Path) -> Path:
    """
    Download and save the report for a slot, unless it is already saved.

    Skipping already-saved slots makes the script safe to run repeatedly:
    running it twice has the same result as running it once.

    Args:
        report_slot: The report slot to save.
        folder: Where to save it (created if it does not exist).

    Returns:
        The path of the saved file.
    """

    output_path = injury_report_path(report_slot, folder)

    if output_path.exists():
        print(f"Already saved, skipping download: {output_path}")
        return output_path

    downloaded_report = download_injury_report(report_slot)

    folder.mkdir(parents=True, exist_ok=True)
    downloaded_report.to_csv(output_path, index=False)

    return output_path


def parse_requested_time(text: str) -> datetime:
    """
    Turn the --at text into a datetime (US Eastern).

    Example:
        "2025-01-15 17:30" -> datetime(2025, 1, 15, 17, 30)

    Raises:
        ValueError: If the text is not in "YYYY-MM-DD HH:MM" format.
    """

    try:
        return datetime.strptime(text.strip(), REQUESTED_TIME_FORMAT)
    except ValueError:
        raise ValueError(
            f"Could not read the time {text!r}. Use the format "
            '"YYYY-MM-DD HH:MM" in US Eastern time, for example '
            '"2025-01-15 17:30".'
        ) from None


def read_command_line(arguments: list[str] | None) -> argparse.Namespace:
    """
    Read the command-line options.

    Args:
        arguments: The options to read. None means "use the real command
            line"; tests pass a list instead, e.g. ["--at", "2025-01-15 17:30"].
    """

    parser = argparse.ArgumentParser(
        description="Save an official NBA injury report as a raw CSV."
    )
    parser.add_argument(
        "--at",
        metavar='"YYYY-MM-DD HH:MM"',
        help="Save the report for this US Eastern time instead of the latest.",
    )

    return parser.parse_args(arguments)


def main(arguments: list[str] | None = None) -> None:
    """Save the latest injury report, or the one for --at."""

    options = read_command_line(arguments)

    if options.at:
        # You asked for a specific time, so use exactly that slot
        # (no looking back to an earlier one).
        report_slot = round_to_report_slot(parse_requested_time(options.at))
    else:
        report_slot = find_latest_available_slot(current_time())

    print(f"Injury report slot: {report_slot} (US Eastern)")

    saved_path = save_injury_report(report_slot, INJURY_REPORTS_DIR)

    saved_report = pd.read_csv(saved_path)
    players_listed = saved_report["Player Name"].notna().sum()

    print(
        "\n======================================"
        f"\nRows in report:  {len(saved_report)}"
        f"\nPlayers listed:  {players_listed}"
        f"\nSaved to: {saved_path}"
        "\n======================================"
    )


if __name__ == "__main__":
    # Expected problems (no report published yet, a badly typed --at time)
    # raise ValueError with a message saying what to do. Show just that
    # message and exit with code 1 (failure). Any other error is a bug, so
    # it still shows the full traceback needed to fix it.
    try:
        main()
    except ValueError as error:
        sys.exit(f"Error: {error}")
