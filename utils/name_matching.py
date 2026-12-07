"""
Standardize NBA player names so names from different sources can be compared.

The NBA injury report lists players as "Last, First" (for example
"Udeh, Jr., Ernest"), while player registries such as nba_api use
"First Last" (for example "Ernest Udeh Jr."). These functions convert both
formats into the same normalized form so they can be matched.

Normalization:
    - lowercases (casefold) the name
    - removes commas and periods ("P.J." -> "pj", "Jr." -> "jr")
    - removes accents (for example "Jokić" -> "jokic")
    - collapses repeated whitespace
    - drops a generational suffix (Jr, Sr, II, III, IV) at the end of
      names with three or more words ("Jimmy Butler III" -> "jimmy butler")

Periods and suffixes are ignored because sources disagree on them: the
injury report has printed "Butler, Jimmy" for "Jimmy Butler III", and
"Shannon Jr., Terrence" for "Terrence Shannon Jr". If two current players
end up with the same name this way, matching marks them "ambiguous"
instead of guessing. Hyphens and apostrophes are kept.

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

# Generational suffixes, ignored when comparing names (after periods are
# removed, so "Jr." is already "jr").
GENERATIONAL_SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}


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

    Examples:
        "  Nikola   Jokić " -> "nikola jokic"
        "Jimmy Butler III"  -> "jimmy butler"
        "P.J. Washington"   -> "pj washington"

    Args:
        name: Player name in any format. Missing values (None or NaN)
            are accepted.

    Returns:
        The normalized name, or an empty string for missing values.
    """

    if pd.isna(name):
        return ""

    name = str(name).strip().casefold()
    name = name.replace(",", "").replace(".", "")
    name = _remove_accents(name)

    # Splitting on whitespace also collapses repeated spaces:
    # "nikola   jokic" -> ["nikola", "jokic"].
    words = name.split()

    # Only names of 3+ words lose a suffix, so a 2-word name such as
    # "J.R. Smith" ("jr smith") is never cut down to one word.
    if len(words) > 2 and words[-1] in GENERATIONAL_SUFFIXES:
        words = words[:-1]

    return " ".join(words)


def normalize_injury_report_name(name: str | None) -> str:
    """
    Convert a player name as printed in the NBA injury report
    ("Last, First") into "First Last" order, then normalize it.

    Supported formats:
        "Tatum, Jayson"     -> "jayson tatum"
        "Udeh, Jr., Ernest" -> "ernest udeh"  (suffix dropped when normalizing)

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


# Helper column holding the normalized name used for matching. The leading
# underscore marks it as temporary: it never appears in the output.
MATCH_NAME_COLUMN = "_MATCH_NAME"


def _require_columns(
    table: pd.DataFrame,
    required_columns: list[str],
    table_label: str,
) -> None:
    """Raise a ValueError naming any required columns missing from a table."""

    missing_columns = [
        column for column in required_columns if column not in table.columns
    ]

    if missing_columns:
        raise ValueError(
            f"{table_label} is missing required columns: {missing_columns}"
        )


def _prepare_registry_players(registry: pd.DataFrame) -> pd.DataFrame:
    """
    Return a copy of the registry ready for matching.

    - Keeps only the ID, name, and team columns.
    - Stores PERSON_ID as a nullable integer (Int64), so IDs never turn
      into decimals such as 1630173.0.
    - Adds the normalized name used for matching, and drops players whose
      name is empty.
    - Treats a blank team as missing (players without a team), so those
      players can only be found by the league-wide search.
    """

    registry_players = registry[
        [REGISTRY_ID_COLUMN, REGISTRY_NAME_COLUMN, TEAM_COLUMN]
    ].copy()

    registry_players[REGISTRY_ID_COLUMN] = (
        registry_players[REGISTRY_ID_COLUMN].astype("Int64")
    )
    registry_players[MATCH_NAME_COLUMN] = (
        registry_players[REGISTRY_NAME_COLUMN].map(normalize_player_name)
    )
    registry_players = registry_players[
        registry_players[MATCH_NAME_COLUMN] != ""
    ]

    team = registry_players[TEAM_COLUMN]
    has_team = team.notna() & team.astype(str).str.strip().ne("")
    registry_players[TEAM_COLUMN] = team.where(has_team).astype(object)

    return registry_players


def _count_matches(
    registry_players: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Count how many registry players share each name, two ways.

    Why count first ("aggregate before merging"): merging injuries straight
    onto a registry with duplicate names would duplicate injury rows, one
    per same-name player. Counting first gives exactly one row per name,
    so the merge can never add rows.

    Returns:
        same_team_matches: one row per (name, team), with
            _SAME_TEAM_MATCH_COUNT and, for use when the count is 1,
            _SAME_TEAM_MATCH_ID and _SAME_TEAM_MATCH_NAME.
        league_wide_matches: one row per name (any team), with
            _LEAGUE_MATCH_COUNT, _LEAGUE_MATCH_ID and _LEAGUE_MATCH_NAME.
    """

    same_team_matches = (
        registry_players
        .dropna(subset=[TEAM_COLUMN])
        .groupby([MATCH_NAME_COLUMN, TEAM_COLUMN])
        .agg(
            _SAME_TEAM_MATCH_COUNT=(REGISTRY_ID_COLUMN, "size"),
            _SAME_TEAM_MATCH_ID=(REGISTRY_ID_COLUMN, "first"),
            _SAME_TEAM_MATCH_NAME=(REGISTRY_NAME_COLUMN, "first"),
        )
        .reset_index()
    )

    league_wide_matches = (
        registry_players
        .groupby(MATCH_NAME_COLUMN)
        .agg(
            _LEAGUE_MATCH_COUNT=(REGISTRY_ID_COLUMN, "size"),
            _LEAGUE_MATCH_ID=(REGISTRY_ID_COLUMN, "first"),
            _LEAGUE_MATCH_NAME=(REGISTRY_NAME_COLUMN, "first"),
        )
        .reset_index()
    )

    return same_team_matches, league_wide_matches


def _look_up_injuries(
    injuries: pd.DataFrame,
    same_team_matches: pd.DataFrame,
    league_wide_matches: pd.DataFrame,
) -> pd.DataFrame:
    """
    Attach the match counts to every injury row.

    Uses left merges, which keep every injury row in its original order.
    validate="many_to_one" makes pandas raise an error if a lookup key is
    ever duplicated, as a guard against accidentally adding rows.

    Returns:
        One row per injury row, with the same index as injuries.
    """

    injury_lookup = pd.DataFrame(
        {
            MATCH_NAME_COLUMN: injuries[INJURY_NAME_COLUMN]
            .map(normalize_injury_report_name)
            .astype(object),
            TEAM_COLUMN: injuries[TEAM_COLUMN].astype(object),
        }
    ).reset_index(drop=True)

    lookup_results = (
        injury_lookup
        .merge(
            same_team_matches,
            on=[MATCH_NAME_COLUMN, TEAM_COLUMN],
            how="left",
            validate="many_to_one",
        )
        .merge(
            league_wide_matches,
            on=MATCH_NAME_COLUMN,
            how="left",
            validate="many_to_one",
        )
    )

    # Merging creates a fresh 0, 1, 2... index; restore the original one.
    lookup_results.index = injuries.index

    return lookup_results


def _decide_match_status(lookup_results: pd.DataFrame) -> pd.Series:
    """
    Apply the matching rules in order; the first rule that is true wins.
    Rows where no rule is true are "unmatched" (rule 5).
    """

    # Names with no match have no count (NaN); treat that as 0.
    same_team_count = lookup_results["_SAME_TEAM_MATCH_COUNT"].fillna(0)
    league_count = lookup_results["_LEAGUE_MATCH_COUNT"].fillna(0)

    rules = [
        (same_team_count == 1, MATCHED),      # Rule 1: one player, this team
        (same_team_count > 1, AMBIGUOUS),     # Rule 2: several, this team
        (league_count == 1, TEAM_MISMATCH),   # Rule 3: one player, other team
        (league_count > 1, AMBIGUOUS),        # Rule 4: several, other teams
    ]
    conditions = [condition for condition, _status in rules]
    statuses = [status for _condition, status in rules]

    return pd.Series(
        np.select(conditions, statuses, default=UNMATCHED),
        index=lookup_results.index,
        dtype=object,
    )


def _fill_player_details(
    lookup_results: pd.DataFrame,
    match_status: pd.Series,
) -> tuple[pd.Series, pd.Series]:
    """
    Fill in PLAYER_ID and PLAYER_NAME for rows with a single clear player.

    Every row starts blank. Then:
        - "matched" rows get the player found on the same team.
        - "team_mismatch" rows get the player found league-wide.
    "ambiguous" and "unmatched" rows stay blank, so no ID is ever guessed.
    """

    is_matched = match_status == MATCHED
    is_team_mismatch = match_status == TEAM_MISMATCH

    player_id = pd.Series(pd.NA, index=lookup_results.index, dtype="Int64")
    player_id[is_matched] = lookup_results.loc[is_matched, "_SAME_TEAM_MATCH_ID"]
    player_id[is_team_mismatch] = lookup_results.loc[
        is_team_mismatch, "_LEAGUE_MATCH_ID"
    ]

    player_name = pd.Series(np.nan, index=lookup_results.index, dtype=object)
    player_name[is_matched] = lookup_results.loc[
        is_matched, "_SAME_TEAM_MATCH_NAME"
    ]
    player_name[is_team_mismatch] = lookup_results.loc[
        is_team_mismatch, "_LEAGUE_MATCH_NAME"
    ]

    return player_id, player_name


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

    registry_players = _prepare_registry_players(registry)
    same_team_matches, league_wide_matches = _count_matches(registry_players)
    lookup_results = _look_up_injuries(
        injuries, same_team_matches, league_wide_matches
    )
    match_status = _decide_match_status(lookup_results)
    player_id, player_name = _fill_player_details(lookup_results, match_status)

    matched_injuries = injuries.copy()
    matched_injuries["PLAYER_ID"] = player_id
    matched_injuries["PLAYER_NAME"] = player_name
    matched_injuries["MATCH_STATUS"] = match_status

    return matched_injuries
