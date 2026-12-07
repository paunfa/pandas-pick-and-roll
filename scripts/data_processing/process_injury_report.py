"""
Turn the latest saved injury report into a clean table linked to player IDs.

Takes the newest raw report in data/raw/injury_reports/ (saved by
get_injury_report.py) and:
    1. removes placeholder rows (teams that have not submitted yet),
    2. converts team names to abbreviations ("Boston Celtics" -> "BOS"),
    3. links each player to an NBA PLAYER_ID using player_registry.csv,
    4. records which report the rows came from (REPORT_SLOT).

Rows that cannot be matched with certainty are kept and flagged in
MATCH_STATUS (never guessed), and the script lists them when it finishes.

How to run (from the project root; no internet or Java needed):
    .venv\\Scripts\\python.exe -m scripts.data_processing.process_injury_report

When to run:
    After saving a new injury report with get_injury_report.py.

Reads:
    data/raw/injury_reports/injury_report_YYYY-MM-DD_HHMM.csv (newest one)
    data/raw/player_registry.csv

Creates:
    data/processed/injury_report_pro.csv (overwritten each run; not tracked
    in Git, because it is rebuilt from the untracked raw reports)
"""

import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

from utils.name_matching import MATCHED, match_injuries_to_players
from utils.nba_injuries import clean_injury_report
from utils.nba_teams import map_team_names
from utils.paths import (
    INJURY_REPORT_FILE_NAME_FORMAT,
    INJURY_REPORTS_DIR,
    PLAYER_REGISTRY_PATH,
    PROCESSED_INJURY_REPORT_PATH,
)


# Raw report columns -> project-style names (UPPER_SNAKE_CASE, like the
# other processed datasets). "Game Time" and the full "Team" name are not
# needed once TEAM_ABBREVIATION is added.
COLUMN_NAMES = {
    "Game Date": "GAME_DATE",
    "Matchup": "MATCHUP",
    "Player Name": "REPORT_PLAYER_NAME",
    "Current Status": "INJURY_STATUS",
    "Reason": "INJURY_REASON",
}

# The columns of the processed report, in order.
OUTPUT_COLUMNS = [
    "REPORT_SLOT",         # which report the row came from (US Eastern)
    "GAME_DATE",
    "MATCHUP",
    "TEAM_ABBREVIATION",
    "PLAYER_ID",           # blank unless the match is certain enough
    "PLAYER_NAME",         # spelling from the player registry
    "REPORT_PLAYER_NAME",  # spelling as printed in the report ("Last, First")
    "INJURY_STATUS",
    "INJURY_REASON",
    "MATCH_STATUS",
]

# Game dates in the report look like "01/16/2025".
GAME_DATE_FORMAT = "%m/%d/%Y"

# Rows are sorted by these, so the same report always gives the same file.
SORT_COLUMNS = ["GAME_DATE", "TEAM_ABBREVIATION", "REPORT_PLAYER_NAME"]


def find_latest_raw_report(folder: Path) -> Path:
    """
    Return the newest saved raw injury report in a folder.

    File names start with the date and use a 24-hour clock, so the last
    name in sorted order is the newest report.

    Raises:
        ValueError: If the folder has no saved injury reports.
    """

    saved_reports = sorted(folder.glob("injury_report_*.csv"))

    if not saved_reports:
        raise ValueError(
            f"No saved injury reports in {folder}. Run "
            "scripts.data_collection.get_injury_report first."
        )

    return saved_reports[-1]


def report_slot_from_path(path: Path) -> datetime:
    """
    Read the report slot from a raw injury report's file name.

    Example:
        injury_report_2026-12-04_1645.csv -> datetime(2026, 12, 4, 16, 45)

    Raises:
        ValueError: If the file name does not follow the expected pattern.
    """

    try:
        return datetime.strptime(path.name, INJURY_REPORT_FILE_NAME_FORMAT)
    except ValueError:
        raise ValueError(
            f"Unexpected injury report file name {path.name!r}. Expected a "
            "name like 'injury_report_2026-12-04_1730.csv'."
        ) from None


def process_injury_report(
    raw_report: pd.DataFrame,
    registry: pd.DataFrame,
    report_slot: datetime,
) -> pd.DataFrame:
    """
    Clean a raw injury report and link its rows to teams and player IDs.

    This is a pure function: it reads and writes no files, and does not
    modify the DataFrames passed in.

    Args:
        raw_report: An injury report exactly as saved by get_injury_report.
        registry: The player registry (player_registry.csv).
        report_slot: The report's slot, recorded in REPORT_SLOT.

    Returns:
        One row per listed player, with OUTPUT_COLUMNS in order, sorted by
        game date, team and player.

    Raises:
        ValueError: If the report is missing columns or has a team name
            that cannot be converted to an abbreviation.
    """

    injuries = clean_injury_report(raw_report)
    injuries["TEAM_ABBREVIATION"] = map_team_names(injuries["Team"])
    injuries = match_injuries_to_players(injuries, registry)

    injuries = injuries.rename(columns=COLUMN_NAMES)
    injuries["REPORT_SLOT"] = report_slot
    injuries["GAME_DATE"] = pd.to_datetime(
        injuries["GAME_DATE"], format=GAME_DATE_FORMAT
    )

    return (
        injuries[OUTPUT_COLUMNS]
        .sort_values(SORT_COLUMNS, kind="stable")
        .reset_index(drop=True)
    )


def print_summary(
    processed_report: pd.DataFrame,
    report_path: Path,
    registry: pd.DataFrame,
    output_path: Path,
) -> None:
    """Print what was processed, and list every row that isn't "matched"."""

    registry_downloaded_at = registry["DOWNLOADED_AT"].iloc[0]
    status_counts = processed_report["MATCH_STATUS"].value_counts()

    print(
        "\n======================================"
        f"\nReport:               {report_path.name}"
        f"\nRegistry downloaded:  {registry_downloaded_at}"
        f"\nPlayers listed:       {len(processed_report)}"
        "\n\nMatch status:"
    )
    print(status_counts.to_string())

    # Shown so problems are visible: a trade the registry hasn't caught up
    # with yet (team_mismatch), or a name it can't find (unmatched).
    flagged_rows = processed_report[processed_report["MATCH_STATUS"] != MATCHED]

    if flagged_rows.empty:
        print("\nEvery player was matched.")
    else:
        print("\nNot matched with certainty:")
        print(
            flagged_rows[
                ["REPORT_PLAYER_NAME", "TEAM_ABBREVIATION", "MATCH_STATUS"]
            ].to_string(index=False)
        )

    print(f"\nSaved to: {output_path}\n======================================")


def main() -> None:
    """Process the newest saved injury report and save the result."""

    report_path = find_latest_raw_report(INJURY_REPORTS_DIR)
    report_slot = report_slot_from_path(report_path)

    raw_report = pd.read_csv(report_path)

    # keep_default_na=False keeps blank team abbreviations as "" (players
    # without a team) instead of turning them into missing values.
    registry = pd.read_csv(PLAYER_REGISTRY_PATH, keep_default_na=False)

    processed_report = process_injury_report(raw_report, registry, report_slot)

    PROCESSED_INJURY_REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    processed_report.to_csv(PROCESSED_INJURY_REPORT_PATH, index=False)

    print_summary(
        processed_report, report_path, registry, PROCESSED_INJURY_REPORT_PATH
    )


if __name__ == "__main__":
    # Expected problems (no saved reports, an unknown team name) raise
    # ValueError with a message saying what to do. Show just that message
    # and exit with code 1 (failure). Any other error is a bug, so it still
    # shows the full traceback needed to fix it.
    try:
        main()
    except ValueError as error:
        sys.exit(f"Error: {error}")
