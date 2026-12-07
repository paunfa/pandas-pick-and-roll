"""
Tests for utils.name_matching.

These tests lock in the current behaviour of the name normalization
functions. Tests marked "documents current behaviour" record behaviour
that may change in future (for example, keeping periods); changing it
should be a deliberate decision that updates both the code and the test.
"""

import pandas as pd
import pytest

from utils.name_matching import (
    AMBIGUOUS,
    MATCHED,
    TEAM_MISMATCH,
    UNMATCHED,
    match_injuries_to_players,
    normalize_injury_report_name,
    normalize_player_name,
)


# --------------------------------------------------
# normalize_player_name
# --------------------------------------------------

@pytest.mark.parametrize(
    "raw_name, expected",
    [
        ("LeBron James", "lebron james"),
        ("  LeBron   James  ", "lebron james"),
        ("Ernest Udeh, Jr.", "ernest udeh"),
    ],
)
def test_normalize_player_name_basics(raw_name, expected):
    assert normalize_player_name(raw_name) == expected


@pytest.mark.parametrize(
    "raw_name, expected",
    [
        ("Luka Dončić", "luka doncic"),
        ("Egor Dëmin", "egor demin"),
        ("Pacôme Dadiet", "pacome dadiet"),
        ("Kasparas Jakučionis", "kasparas jakucionis"),
    ],
)
def test_normalize_player_name_removes_accents(raw_name, expected):
    assert normalize_player_name(raw_name) == expected


@pytest.mark.parametrize(
    "raw_name, expected",
    [
        ("Shai Gilgeous-Alexander", "shai gilgeous-alexander"),
        ("De'Aaron Fox", "de'aaron fox"),
    ],
)
def test_normalize_player_name_keeps_hyphens_and_apostrophes(raw_name, expected):
    assert normalize_player_name(raw_name) == expected


def test_normalize_player_name_ignores_periods():
    # Sources disagree on periods ("Jr." vs "Jr", "P.J." vs "PJ").
    assert normalize_player_name("P.J. Washington") == "pj washington"
    assert normalize_player_name("PJ Washington") == "pj washington"


@pytest.mark.parametrize(
    "raw_name, expected",
    [
        ("Jimmy Butler III", "jimmy butler"),
        ("Jaren Jackson Jr.", "jaren jackson"),
        ("Terrence Shannon Jr", "terrence shannon"),
        ("Marcus Morris Sr.", "marcus morris"),
        ("Gary Payton II", "gary payton"),
    ],
)
def test_normalize_player_name_drops_generational_suffix(raw_name, expected):
    assert normalize_player_name(raw_name) == expected


def test_two_word_names_never_lose_a_word():
    # "J.R." becomes "jr", but a 2-word name is never cut to one word.
    assert normalize_player_name("J.R. Smith") == "jr smith"


@pytest.mark.parametrize("missing_value", [None, float("nan"), pd.NA])
def test_normalize_player_name_missing_values_return_empty_string(missing_value):
    assert normalize_player_name(missing_value) == ""


# --------------------------------------------------
# normalize_injury_report_name
# --------------------------------------------------

@pytest.mark.parametrize(
    "raw_name, expected",
    [
        # "Last, First"
        ("Bridges, Mikal", "mikal bridges"),
        ("JAMES, LEBRON", "lebron james"),
        ("Dončić, Luka", "luka doncic"),
        # Suffix attached to the last name: "Last Suffix, First"
        # (the suffix is dropped when normalizing)
        ("Jackson Jr., Jaren", "jaren jackson"),
        ("Smith III, Dennis", "dennis smith"),
        # Suffix as its own part: "Last, Suffix, First"
        ("Udeh, Jr., Ernest", "ernest udeh"),
        ("Porter, Jr., Michael", "michael porter"),
        # Missing space after a comma
        ("Nance, Jr.,Larry", "larry nance"),
    ],
)
def test_normalize_injury_report_name_formats(raw_name, expected):
    assert normalize_injury_report_name(raw_name) == expected


def test_normalize_injury_report_name_without_comma_is_not_reordered():
    assert normalize_injury_report_name("Nikola Jokić") == "nikola jokic"


def test_normalize_injury_report_name_with_too_many_parts_is_not_reordered():
    # Documents current behaviour: names with more than two commas are
    # normalized as-is (commas removed) without reordering.
    assert normalize_injury_report_name("A, B, C, D") == "a b c d"


@pytest.mark.parametrize("missing_value", [None, float("nan"), pd.NA])
def test_normalize_injury_report_name_missing_values_return_empty_string(missing_value):
    assert normalize_injury_report_name(missing_value) == ""


# --------------------------------------------------
# Both sources must agree
# --------------------------------------------------

@pytest.mark.parametrize(
    "injury_report_name, registry_name",
    [
        ("Udeh, Jr., Ernest", "Ernest Udeh Jr."),
        ("Jokić, Nikola", "Nikola Jokić"),
        ("Smith III, Dennis", "Dennis Smith III"),
        ("Gilgeous-Alexander, Shai", "Shai Gilgeous-Alexander"),
        # Real gaps found on real reports: a period, and a missing suffix.
        ("Shannon Jr., Terrence", "Terrence Shannon Jr"),
        ("Butler, Jimmy", "Jimmy Butler III"),
    ],
)
def test_injury_report_and_registry_names_normalize_identically(
    injury_report_name, registry_name
):
    """
    The purpose of these functions: the same player's name from the
    injury report and from a player registry must produce the same
    normalized value, so the two sources can be matched.
    """
    assert (
        normalize_injury_report_name(injury_report_name)
        == normalize_player_name(registry_name)
    )


# --------------------------------------------------
# match_injuries_to_players
# --------------------------------------------------

def make_registry(rows: list[tuple]) -> pd.DataFrame:
    """Build a registry from (PERSON_ID, DISPLAY_FIRST_LAST, TEAM_ABBREVIATION)."""
    return pd.DataFrame(
        rows, columns=["PERSON_ID", "DISPLAY_FIRST_LAST", "TEAM_ABBREVIATION"]
    )


def make_injuries(rows: list[tuple], index=None) -> pd.DataFrame:
    """Build injury rows from (Player Name, TEAM_ABBREVIATION)."""
    return pd.DataFrame(
        rows, columns=["Player Name", "TEAM_ABBREVIATION"], index=index
    )


def match_one(name: str, team: str, registry: pd.DataFrame) -> pd.Series:
    """Match a single injury row and return the result row."""
    return match_injuries_to_players(make_injuries([(name, team)]), registry).iloc[0]


def test_exact_match():
    registry = make_registry([(1628369, "Jayson Tatum", "BOS")])

    row = match_one("Tatum, Jayson", "BOS", registry)

    assert row["MATCH_STATUS"] == MATCHED
    assert row["PLAYER_ID"] == 1628369
    assert row["PLAYER_NAME"] == "Jayson Tatum"


@pytest.mark.parametrize(
    "injury_name, registry_name",
    [
        ("Udeh, Jr., Ernest", "Ernest Udeh Jr."),
        ("Jokić, Nikola", "Nikola Jokić"),
        ("Smith III, Dennis", "Dennis Smith III"),
        ("Shannon Jr., Terrence", "Terrence Shannon Jr"),
        ("Butler, Jimmy", "Jimmy Butler III"),
    ],
)
def test_suffix_and_accent_formats_match(injury_name, registry_name):
    registry = make_registry([(100, registry_name, "DEN")])

    row = match_one(injury_name, "DEN", registry)

    assert row["MATCH_STATUS"] == MATCHED
    assert row["PLAYER_ID"] == 100


def test_same_name_on_two_teams_is_resolved_by_team():
    registry = make_registry(
        [(111, "Brandon Williams", "POR"), (222, "Brandon Williams", "BOS")]
    )

    row = match_one("Williams, Brandon", "BOS", registry)

    assert row["MATCH_STATUS"] == MATCHED
    assert row["PLAYER_ID"] == 222


def test_near_identical_names_stay_distinct():
    # Real pair: different players whose names differ by one letter,
    # on the same team. No fuzzy matching, so each matches only itself.
    registry = make_registry(
        [(1631114, "Jalen Williams", "OKC"), (1631119, "Jaylin Williams", "OKC")]
    )

    result = match_injuries_to_players(
        make_injuries([("Williams, Jalen", "OKC"), ("Williams, Jaylin", "OKC")]),
        registry,
    )

    assert result["MATCH_STATUS"].tolist() == [MATCHED, MATCHED]
    assert result["PLAYER_ID"].tolist() == [1631114, 1631119]


def test_traded_player_is_team_mismatch_with_id_kept():
    registry = make_registry([(333, "Some Player", "LAL")])

    row = match_one("Player, Some", "MIA", registry)

    assert row["MATCH_STATUS"] == TEAM_MISMATCH
    assert row["PLAYER_ID"] == 333
    assert row["PLAYER_NAME"] == "Some Player"


def test_names_differing_only_by_suffix_are_ambiguous_not_guessed():
    # Safety net for ignoring suffixes: if a father and son were both
    # current players on one team, they would normalize to the same name.
    registry = make_registry(
        [(111, "Gary Payton", "BOS"), (222, "Gary Payton II", "BOS")]
    )

    row = match_one("Payton II, Gary", "BOS", registry)

    assert row["MATCH_STATUS"] == AMBIGUOUS
    assert pd.isna(row["PLAYER_ID"])


def test_same_name_on_same_team_is_ambiguous():
    registry = make_registry([(111, "John Smith", "BOS"), (222, "John Smith", "BOS")])

    row = match_one("Smith, John", "BOS", registry)

    assert row["MATCH_STATUS"] == AMBIGUOUS
    assert pd.isna(row["PLAYER_ID"])
    assert pd.isna(row["PLAYER_NAME"])


def test_same_name_elsewhere_in_league_is_ambiguous():
    registry = make_registry(
        [(111, "Brandon Williams", "POR"), (222, "Brandon Williams", "BOS")]
    )

    row = match_one("Williams, Brandon", "MIA", registry)

    assert row["MATCH_STATUS"] == AMBIGUOUS
    assert pd.isna(row["PLAYER_ID"])


def test_unknown_name_is_unmatched():
    registry = make_registry([(1628369, "Jayson Tatum", "BOS")])

    row = match_one("Nobody, Unknown", "BOS", registry)

    assert row["MATCH_STATUS"] == UNMATCHED
    assert pd.isna(row["PLAYER_ID"])
    assert pd.isna(row["PLAYER_NAME"])


@pytest.mark.parametrize("missing_team", [None, "", "   "])
def test_registry_player_without_team_is_team_mismatch(missing_team):
    registry = make_registry([(444, "Free Agent", missing_team)])

    row = match_one("Agent, Free", "BOS", registry)

    assert row["MATCH_STATUS"] == TEAM_MISMATCH
    assert row["PLAYER_ID"] == 444


def test_rows_are_never_added_or_reordered():
    # Duplicate registry names would duplicate rows in a naive merge.
    registry = make_registry(
        [
            (111, "John Smith", "BOS"),
            (222, "John Smith", "BOS"),
            (333, "John Smith", "MIA"),
            (1628369, "Jayson Tatum", "BOS"),
        ]
    )
    injuries = make_injuries(
        [
            ("Tatum, Jayson", "BOS"),
            ("Smith, John", "BOS"),
            ("Smith, John", "MIA"),
            ("Nobody, Unknown", "BOS"),
        ],
        index=[40, 10, 30, 20],
    )

    result = match_injuries_to_players(injuries, registry)

    assert len(result) == len(injuries)
    assert result.index.tolist() == [40, 10, 30, 20]
    assert result["Player Name"].tolist() == injuries["Player Name"].tolist()
    assert result["MATCH_STATUS"].tolist() == [MATCHED, AMBIGUOUS, MATCHED, UNMATCHED]


def test_inputs_are_not_modified():
    registry = make_registry([(1628369, "Jayson Tatum", "BOS"), (444, "Free Agent", "")])
    injuries = make_injuries([("Tatum, Jayson", "BOS")])
    registry_before = registry.copy()
    injuries_before = injuries.copy()

    match_injuries_to_players(injuries, registry)

    pd.testing.assert_frame_equal(registry, registry_before)
    pd.testing.assert_frame_equal(injuries, injuries_before)


def test_player_id_is_nullable_integer_not_float():
    registry = make_registry([(1630173, "Precious Achiuwa", "SAC")])
    injuries = make_injuries([("Achiuwa, Precious", "SAC"), ("Nobody, Unknown", "SAC")])

    result = match_injuries_to_players(injuries, registry)

    assert str(result["PLAYER_ID"].dtype) == "Int64"
    assert result["PLAYER_ID"].iloc[0] == 1630173
    assert pd.isna(result["PLAYER_ID"].iloc[1])


def test_missing_injury_column_raises():
    registry = make_registry([(1, "A Player", "BOS")])
    injuries = make_injuries([("Player, A", "BOS")]).drop(columns=["TEAM_ABBREVIATION"])

    with pytest.raises(ValueError, match="TEAM_ABBREVIATION"):
        match_injuries_to_players(injuries, registry)


def test_missing_registry_column_raises():
    registry = make_registry([(1, "A Player", "BOS")]).drop(columns=["PERSON_ID"])
    injuries = make_injuries([("Player, A", "BOS")])

    with pytest.raises(ValueError, match="PERSON_ID"):
        match_injuries_to_players(injuries, registry)


def test_empty_injuries_returns_empty_frame_with_new_columns():
    registry = make_registry([(1628369, "Jayson Tatum", "BOS")])

    result = match_injuries_to_players(make_injuries([]), registry)

    assert result.empty
    for column in ["PLAYER_ID", "PLAYER_NAME", "MATCH_STATUS"]:
        assert column in result.columns
