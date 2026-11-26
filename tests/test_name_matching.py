"""
Tests for utils.name_matching.

These tests lock in the current behaviour of the name normalization
functions. Tests marked "documents current behaviour" record behaviour
that may change in future (for example, keeping periods); changing it
should be a deliberate decision that updates both the code and the test.
"""

import pandas as pd
import pytest

from utils.name_matching import normalize_injury_name, normalize_name


# --------------------------------------------------
# normalize_name
# --------------------------------------------------

@pytest.mark.parametrize(
    "raw_name, expected",
    [
        ("LeBron James", "lebron james"),
        ("  LeBron   James  ", "lebron james"),
        ("Ernest Udeh, Jr.", "ernest udeh jr."),
    ],
)
def test_normalize_name_basics(raw_name, expected):
    assert normalize_name(raw_name) == expected


@pytest.mark.parametrize(
    "raw_name, expected",
    [
        ("Luka Dončić", "luka doncic"),
        ("Egor Dëmin", "egor demin"),
        ("Pacôme Dadiet", "pacome dadiet"),
        ("Kasparas Jakučionis", "kasparas jakucionis"),
    ],
)
def test_normalize_name_removes_accents(raw_name, expected):
    assert normalize_name(raw_name) == expected


@pytest.mark.parametrize(
    "raw_name, expected",
    [
        ("Shai Gilgeous-Alexander", "shai gilgeous-alexander"),
        ("De'Aaron Fox", "de'aaron fox"),
        # Documents current behaviour: periods are kept, so "P.J." and
        # "PJ" do not normalize to the same value.
        ("P.J. Washington", "p.j. washington"),
    ],
)
def test_normalize_name_keeps_hyphens_apostrophes_and_periods(raw_name, expected):
    assert normalize_name(raw_name) == expected


@pytest.mark.parametrize("missing_value", [None, float("nan"), pd.NA])
def test_normalize_name_missing_values_return_empty_string(missing_value):
    assert normalize_name(missing_value) == ""


# --------------------------------------------------
# normalize_injury_name
# --------------------------------------------------

@pytest.mark.parametrize(
    "raw_name, expected",
    [
        # "Last, First"
        ("Bridges, Mikal", "mikal bridges"),
        ("JAMES, LEBRON", "lebron james"),
        ("Dončić, Luka", "luka doncic"),
        # Suffix attached to the last name: "Last Suffix, First"
        ("Jackson Jr., Jaren", "jaren jackson jr."),
        ("Smith III, Dennis", "dennis smith iii"),
        # Suffix as its own part: "Last, Suffix, First"
        ("Udeh, Jr., Ernest", "ernest udeh jr."),
        ("Porter, Jr., Michael", "michael porter jr."),
        # Missing space after a comma
        ("Nance, Jr.,Larry", "larry nance jr."),
    ],
)
def test_normalize_injury_name_formats(raw_name, expected):
    assert normalize_injury_name(raw_name) == expected


def test_normalize_injury_name_without_comma_is_not_reordered():
    assert normalize_injury_name("Nikola Jokić") == "nikola jokic"


def test_normalize_injury_name_with_too_many_parts_is_not_reordered():
    # Documents current behaviour: names with more than two commas are
    # normalized as-is (commas removed) without reordering.
    assert normalize_injury_name("A, B, C, D") == "a b c d"


@pytest.mark.parametrize("missing_value", [None, float("nan"), pd.NA])
def test_normalize_injury_name_missing_values_return_empty_string(missing_value):
    assert normalize_injury_name(missing_value) == ""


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
        normalize_injury_name(injury_report_name)
        == normalize_name(registry_name)
    )
