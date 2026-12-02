"""
Map NBA team names to the team abbreviations used throughout the project.

The NBA injury report identifies teams by full name (for example
"Boston Celtics"), while the project's datasets use abbreviations
(TEAM_ABBREVIATION, for example "BOS").

The official names come from nba_api's static team table, which is bundled
with the package and works offline. Sources sometimes spell a team
differently (for example "LA Clippers" vs "Los Angeles Clippers"); those
spellings are listed explicitly in TEAM_NAME_ALIASES.

Team names are a closed set of 30, so any unrecognized or missing name
raises a ValueError rather than producing a blank abbreviation.
"""

import pandas as pd
from nba_api.stats.static import teams


# Alternative spellings that differ from nba_api's official full names.
# Add new spellings here if a data source uses one that is not recognized.
TEAM_NAME_ALIASES: dict[str, str] = {
    "LA Clippers": "LAC",  # Used by LeagueGameLog (and likely the injury report)
}


def _normalize_team_name(name: str) -> str:
    """
    Standardize a team name for comparison: casefold, strip, and collapse
    repeated whitespace.

    The leading underscore marks this as an internal helper for this module.
    """

    return " ".join(str(name).casefold().split())


def build_team_lookup() -> dict[str, str]:
    """
    Build a lookup from normalized team name to team abbreviation.

    Combines the 30 official full names from nba_api's static team table
    with the spellings in TEAM_NAME_ALIASES.

    Returns:
        Dictionary of normalized team name -> abbreviation (for example
        "boston celtics" -> "BOS").

    Raises:
        ValueError: If an alias points to an abbreviation that is not an
            official NBA team abbreviation (for example, a typo).
    """

    abbreviation_by_team_name = {
        _normalize_team_name(team["full_name"]): team["abbreviation"]
        for team in teams.get_teams()
    }

    official_abbreviations = set(abbreviation_by_team_name.values())

    for alias, abbreviation in TEAM_NAME_ALIASES.items():
        if abbreviation not in official_abbreviations:
            raise ValueError(
                f"Alias {alias!r} maps to {abbreviation!r}, which is not an "
                f"official NBA team abbreviation."
            )
        abbreviation_by_team_name[_normalize_team_name(alias)] = abbreviation

    return abbreviation_by_team_name


def map_team_names(team_names: pd.Series) -> pd.Series:
    """
    Convert a Series of team names into team abbreviations.

    The returned Series has the same index as the input, so it can be
    assigned directly back to the original DataFrame, for example:

        injuries["TEAM_ABBREVIATION"] = map_team_names(injuries["Team"])

    Args:
        team_names: Team names (full names or known aliases). Matching
            ignores capitalization and extra whitespace.

    Returns:
        Series of team abbreviations named "TEAM_ABBREVIATION".

    Raises:
        ValueError: If any team name is missing or unrecognized. The message
            lists every distinct problem so all of them can be fixed at once.
    """

    abbreviation_by_team_name = build_team_lookup()
    problems = []

    missing_count = int(team_names.isna().sum())
    if missing_count:
        problems.append(f"{missing_count} missing team name(s)")

    present_names = team_names.dropna()

    # Look up each name. Unrecognized names become missing (NaN) here,
    # and are collected into the error message below.
    abbreviations = present_names.map(
        lambda name: abbreviation_by_team_name.get(_normalize_team_name(name))
    )

    unknown_names = sorted(
        set(present_names[abbreviations.isna()].astype(str))
    )
    if unknown_names:
        problems.append(f"unrecognized team name(s): {unknown_names}")

    if problems:
        raise ValueError(
            "Could not map team names to abbreviations: "
            + "; ".join(problems)
            + ". Add new spellings to TEAM_NAME_ALIASES in utils/nba_teams.py."
        )

    return abbreviations.rename("TEAM_ABBREVIATION")
