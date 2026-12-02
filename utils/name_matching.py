"""
Standardize NBA player names so names from different sources can be compared.

The NBA injury report lists players as "Last, First" (for example
"Udeh, Jr., Ernest"), while player registries such as nba_api use
"First Last" (for example "Ernest Udeh Jr."). These functions convert both
formats into the same normalized form so they can be matched.

Normalization:
    - lowercases (casefold) the name
    - removes commas
    - removes accents (for example "Jokić" -> "jokic")
    - collapses repeated whitespace

Periods, hyphens, and apostrophes are kept, so "P.J." and "PJ" do not
currently normalize to the same value.

match_injuries_to_players() uses these functions to link injury report rows
to NBA player IDs, matching on name and team and flagging anything it
cannot match with certainty instead of guessing.
"""

import unicodedata

import numpy as np
import pandas as pd


# Match statuses produced by match_injuries_to_players().
MATCHED = "matched"              # exactly one player with this name on this team
TEAM_MISMATCH = "team_mismatch"  # name unique league-wide, but on another team
AMBIGUOUS = "ambiguous"          # 2+ players could be this person; no ID assigned
UNMATCHED = "unmatched"          # no player with this name

# Column names used for matching.
INJURY_NAME_COLUMN = "Player Name"
TEAM_COLUMN = "TEAM_ABBREVIATION"
REGISTRY_ID_COLUMN = "PERSON_ID"
REGISTRY_NAME_COLUMN = "DISPLAY_FIRST_LAST"


def _remove_accents(text: str) -> str:
    """
    Remove accents from letters, for example "Jokić" -> "Jokic".

    How it works: Unicode "NFKD" normalization splits each accented letter
    into its base letter plus a separate accent mark ("ć" -> "c" + "´").
    The accent marks ("combining" characters) are then dropped.
    """

    letters_and_accent_marks = unicodedata.normalize("NFKD", text)

    return "".join(
        character
        for character in letters_and_accent_marks
        if not unicodedata.combining(character)
    )


def normalize_player_name(name: str | None) -> str:
    """
    Standardize a player name so the same player's name from different
    sources compares as equal.

    Example:
        "  Nikola   Jokić " -> "nikola jokic"

    Args:
        name: Player name in any format. Missing values (None or NaN)
            are accepted.

    Returns:
        The normalized name, or an empty string for missing values.
    """

    if pd.isna(name):
        return ""

    name = str(name).strip().casefold()
    name = name.replace(",", "")
    name = _remove_accents(name)

    # Collapse repeated spaces into one: "Nikola   Jokic" -> "Nikola Jokic".
    return " ".join(name.split())


def normalize_injury_report_name(name: str | None) -> str:
    """
    Convert a player name as printed in the NBA injury report
    ("Last, First") into "First Last" order, then normalize it.

    Supported formats:
        "Tatum, Jayson"     -> "jayson tatum"
        "Udeh, Jr., Ernest" -> "ernest udeh jr."

    Names with no comma, or with more than two commas, are normalized
    without reordering.

    Args:
        name: Player name as printed in the NBA injury report. Missing
            values (None or NaN) are accepted.

    Returns:
        The normalized name, or an empty string for missing values.
    """

    if pd.isna(name):
        return ""

    name = str(name).strip()
    name_parts = [part.strip() for part in name.split(",")]

    if len(name_parts) == 2:
        # "Tatum, Jayson" -> "Jayson Tatum"
        last_name, first_name = name_parts
        name = f"{first_name} {last_name}"

    elif len(name_parts) == 3:
        # "Udeh, Jr., Ernest" -> "Ernest Udeh Jr."
        last_name, suffix, first_name = name_parts
        name = f"{first_name} {last_name} {suffix}"

    return normalize_player_name(name)


def _require_columns(frame: pd.DataFrame, required: list[str], label: str) -> None:
    """Raise a ValueError naming any required columns missing from a frame."""

    missing = [column for column in required if column not in frame.columns]

    if missing:
        raise ValueError(f"{label} is missing required columns: {missing}")


def match_injuries_to_players(
    injuries: pd.DataFrame,
    registry: pd.DataFrame,
) -> pd.DataFrame:
    """
    Link injury report rows to NBA player IDs using name and team.

    Each injury row gets a MATCH_STATUS. Rules are checked in order and the
    first one that applies wins:

        1. Exactly 1 player with this name on this team     -> "matched"
        2. 2+ players with this name on this team           -> "ambiguous"
        3. Exactly 1 player with this name league-wide      -> "team_mismatch"
        4. 2+ players with this name league-wide            -> "ambiguous"
        5. No player with this name                         -> "unmatched"

    PLAYER_ID and PLAYER_NAME are filled in only for "matched" and
    "team_mismatch". Ambiguous rows never get a guessed ID: a wrong ID is
    worse than a blank one.

    Args:
        injuries: Injury rows with "Player Name" (as printed in the report,
            "Last, First") and "TEAM_ABBREVIATION".
        registry: Current-season players with "PERSON_ID",
            "DISPLAY_FIRST_LAST", and "TEAM_ABBREVIATION" (blank for players
            without a team).

    Returns:
        A copy of injuries with PLAYER_ID (nullable integer), PLAYER_NAME,
        and MATCH_STATUS columns added. Row count, order, and index are
        unchanged.

    Raises:
        ValueError: If either input is missing a required column.
    """

    _require_columns(injuries, [INJURY_NAME_COLUMN, TEAM_COLUMN], "Injuries")
    _require_columns(
        registry,
        [REGISTRY_ID_COLUMN, REGISTRY_NAME_COLUMN, TEAM_COLUMN],
        "Registry",
    )

    # --- Prepare registry candidates (on a copy) ---
    candidates = registry[
        [REGISTRY_ID_COLUMN, REGISTRY_NAME_COLUMN, TEAM_COLUMN]
    ].copy()
    candidates[REGISTRY_ID_COLUMN] = candidates[REGISTRY_ID_COLUMN].astype("Int64")
    candidates["_MATCH_NAME"] = candidates[REGISTRY_NAME_COLUMN].map(normalize_player_name)
    candidates = candidates[candidates["_MATCH_NAME"] != ""]

    # Treat blank team abbreviations (players without a team) as missing.
    team = candidates[TEAM_COLUMN]
    has_team = team.notna() & team.astype(str).str.strip().ne("")
    candidates[TEAM_COLUMN] = team.where(has_team).astype(object)

    # --- Aggregate BEFORE merging, so every lookup key is unique ---
    # Merging straight onto a registry with duplicate names would duplicate
    # injury rows (one per candidate). Counting candidates per key instead
    # keeps exactly one lookup row per key.
    by_name_and_team = (
        candidates.dropna(subset=[TEAM_COLUMN])
        .groupby(["_MATCH_NAME", TEAM_COLUMN])
        .agg(
            _TEAM_COUNT=(REGISTRY_ID_COLUMN, "size"),
            _TEAM_ID=(REGISTRY_ID_COLUMN, "first"),
            _TEAM_PLAYER=(REGISTRY_NAME_COLUMN, "first"),
        )
        .reset_index()
    )

    by_name = (
        candidates
        .groupby("_MATCH_NAME")
        .agg(
            _NAME_COUNT=(REGISTRY_ID_COLUMN, "size"),
            _NAME_ID=(REGISTRY_ID_COLUMN, "first"),
            _NAME_PLAYER=(REGISTRY_NAME_COLUMN, "first"),
        )
        .reset_index()
    )

    # --- Look up every injury row (left merges keep every row, in order) ---
    lookup = pd.DataFrame(
        {
            "_MATCH_NAME": injuries[INJURY_NAME_COLUMN]
            .map(normalize_injury_report_name)
            .astype(object),
            TEAM_COLUMN: injuries[TEAM_COLUMN].astype(object),
        }
    ).reset_index(drop=True)

    merged = (
        lookup
        .merge(
            by_name_and_team,
            on=["_MATCH_NAME", TEAM_COLUMN],
            how="left",
            validate="many_to_one",
        )
        .merge(
            by_name,
            on="_MATCH_NAME",
            how="left",
            validate="many_to_one",
        )
    )
    merged.index = injuries.index

    # --- Apply the rules in order: the first condition that is true wins ---
    team_count = merged["_TEAM_COUNT"].fillna(0)
    name_count = merged["_NAME_COUNT"].fillna(0)

    status = pd.Series(
        np.select(
            [team_count == 1, team_count > 1, name_count == 1, name_count > 1],
            [MATCHED, AMBIGUOUS, TEAM_MISMATCH, AMBIGUOUS],
            default=UNMATCHED,
        ),
        index=injuries.index,
        dtype=object,
    )

    is_matched = status == MATCHED
    is_team_mismatch = status == TEAM_MISMATCH

    player_id = (
        merged["_TEAM_ID"]
        .where(is_matched, merged["_NAME_ID"].where(is_team_mismatch))
        .astype("Int64")
    )
    player_name = merged["_TEAM_PLAYER"].where(
        is_matched, merged["_NAME_PLAYER"].where(is_team_mismatch)
    )

    result = injuries.copy()
    result["PLAYER_ID"] = player_id
    result["PLAYER_NAME"] = player_name
    result["MATCH_STATUS"] = status

    return result
