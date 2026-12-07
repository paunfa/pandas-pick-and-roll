"""
Download the current season's NBA player registry (who plays for which team).

The registry links injury report names to NBA player IDs
(see utils/name_matching.py: match_injuries_to_players). It comes from the
live CommonAllPlayers endpoint on NBA.com, so it reflects today's rosters,
including recent signings and trades.

Why not data/raw/active_players.csv? That list is bundled inside the nba_api
package, so it is frozen at the package's release date and has no team
column.

How to run (from the project root):
    .venv\\Scripts\\python.exe -m scripts.data_collection.get_player_registry

When to re-run:
    Before processing injury reports, whenever rosters may have changed
    (trades, signings, waivers). Requires an internet connection.

Creates:
    data/raw/player_registry.csv
"""

import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
from nba_api.stats.endpoints import commonallplayers

from utils.nba_season import NBA_TIMEZONE, determine_target_season
from utils.paths import PLAYER_REGISTRY_PATH


# Columns kept from the NBA.com response, in output order.
COLUMNS_TO_KEEP = [
    "PERSON_ID",
    "DISPLAY_FIRST_LAST",
    "TEAM_ID",
    "TEAM_ABBREVIATION",
    "ROSTERSTATUS",
]

# Stop waiting for NBA.com after this many seconds instead of hanging.
DOWNLOAD_TIMEOUT_SECONDS = 60


def download_player_registry(season: str) -> pd.DataFrame:
    """
    Download this season's players from NBA.com (needs internet).

    This is the only function in the script that uses the network, so
    everything else can be tested offline.

    Args:
        season: NBA season in "YYYY-YY" format, for example "2026-27".

    Returns:
        The registry exactly as NBA.com sends it.
    """

    response = commonallplayers.CommonAllPlayers(
        # 1 = only players on this season's rosters. 0 would return every
        # player in history, and retired namesakes would make real
        # matches ambiguous.
        is_only_current_season=1,
        league_id="00",  # "00" = NBA
        season=season,
        timeout=DOWNLOAD_TIMEOUT_SECONDS,
    )

    return response.get_data_frames()[0]


def _check_required_columns(downloaded_registry: pd.DataFrame) -> None:
    """Raise a ValueError if NBA.com's response is missing a column we need."""

    missing_columns = [
        column
        for column in COLUMNS_TO_KEEP
        if column not in downloaded_registry.columns
    ]

    if missing_columns:
        raise ValueError(
            f"Player registry is missing required columns: {missing_columns}. "
            "NBA.com may have changed its response format."
        )


def _check_not_empty(downloaded_registry: pd.DataFrame) -> None:
    """Raise a ValueError if NBA.com returned no players."""

    # NBA.com can reply "successfully" with zero rows, for example when the
    # season has not been set up yet. Saving that would erase the registry.
    if downloaded_registry.empty:
        raise ValueError(
            "Player registry download contained no players. "
            "Check the season and try again later."
        )


def _check_unique_player_ids(downloaded_registry: pd.DataFrame) -> None:
    """Raise a ValueError if any PERSON_ID appears more than once."""

    player_ids = downloaded_registry["PERSON_ID"]
    duplicate_ids = sorted(player_ids[player_ids.duplicated()].unique().tolist())

    if duplicate_ids:
        raise ValueError(
            f"Player registry has duplicate PERSON_IDs: {duplicate_ids}. "
            "The NBA.com response may be malformed; try again later."
        )


def clean_player_registry(
    downloaded_registry: pd.DataFrame,
    season: str,
    downloaded_at: datetime,
) -> pd.DataFrame:
    """
    Validate and tidy a downloaded registry.

    This is a pure function: no network, no files, and the input is not
    modified, so it can be tested with small hand-made tables.

    Steps:
        1. Check the required columns exist, the download is not empty,
           and every PERSON_ID is unique.
        2. Keep only COLUMNS_TO_KEEP, with PERSON_ID as a whole number.
        3. Give players without a team a blank TEAM_ABBREVIATION ("").
        4. Record where the data came from: SEASON and DOWNLOADED_AT.
        5. Sort by PERSON_ID, so re-running the script on unchanged rosters
           produces an identical file (and small, readable Git diffs).

    Args:
        downloaded_registry: The registry as returned by NBA.com.
        season: The season that was downloaded, for example "2026-27".
        downloaded_at: When the download happened.

    Returns:
        The cleaned registry.

    Raises:
        ValueError: If a required column is missing, there are no players,
            or a PERSON_ID is duplicated.
    """

    _check_required_columns(downloaded_registry)
    _check_not_empty(downloaded_registry)
    _check_unique_player_ids(downloaded_registry)

    registry = downloaded_registry[COLUMNS_TO_KEEP].copy()
    registry["PERSON_ID"] = registry["PERSON_ID"].astype(int)

    registry["TEAM_ABBREVIATION"] = (
        registry["TEAM_ABBREVIATION"].fillna("").astype(str).str.strip()
    )

    registry["SEASON"] = season
    registry["DOWNLOADED_AT"] = downloaded_at.isoformat(timespec="seconds")

    return registry.sort_values("PERSON_ID").reset_index(drop=True)


def save_player_registry(registry: pd.DataFrame, output_path: Path) -> None:
    """Write the registry to a CSV file (without pandas' row numbers)."""

    registry.to_csv(output_path, index=False)


def main() -> None:
    """Download, clean, and save the current season's player registry."""

    season = determine_target_season()
    print(f"Downloading NBA player registry for {season}...")

    downloaded_registry = download_player_registry(season)
    registry = clean_player_registry(
        downloaded_registry,
        season=season,
        downloaded_at=datetime.now(NBA_TIMEZONE),
    )
    save_player_registry(registry, PLAYER_REGISTRY_PATH)

    players_with_team = registry[registry["TEAM_ABBREVIATION"] != ""]
    players_without_team = len(registry) - len(players_with_team)

    print(
        "\n======================================"
        f"\nPlayers saved:          {len(registry)}"
        f"\nTeams:                  {players_with_team['TEAM_ABBREVIATION'].nunique()}"
        f"\nPlayers without a team: {players_without_team}"
        f"\nSaved to: {PLAYER_REGISTRY_PATH}"
        "\n======================================"
    )


if __name__ == "__main__":
    # Expected problems (an empty or malformed download from NBA.com) raise
    # ValueError with a message saying what to do. Show just that message
    # and exit with code 1 (failure). Any other error is a bug, so it still
    # shows the full traceback needed to fix it.
    try:
        main()
    except ValueError as error:
        sys.exit(f"Error: {error}")
