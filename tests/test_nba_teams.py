"""
Tests for utils.nba_teams.

These tests run offline: nba_api's static team table is bundled with the
package and does not require network access.
"""

import pandas as pd
import pytest
from nba_api.stats.static import teams

from utils import nba_teams
from utils.nba_teams import build_team_lookup, map_team_names


# --------------------------------------------------
# build_team_lookup
# --------------------------------------------------

def test_lookup_contains_all_teams_and_aliases():
    lookup = build_team_lookup()

    # 30 official names + 1 alias ("LA Clippers").
    assert len(lookup) == 31
    # Every key maps to one of exactly 30 distinct abbreviations.
    assert len(set(lookup.values())) == 30


def test_alias_with_unknown_abbreviation_raises(monkeypatch):
    # Simulate a typo in TEAM_NAME_ALIASES ("LAX" instead of "LAC").
    monkeypatch.setattr(nba_teams, "TEAM_NAME_ALIASES", {"LA Clippers": "LAX"})

    with pytest.raises(ValueError, match="LAX"):
        build_team_lookup()


# --------------------------------------------------
# map_team_names: successful mapping
# --------------------------------------------------

@pytest.mark.parametrize(
    "team",
    teams.get_teams(),
    ids=lambda team: team["abbreviation"],
)
def test_every_official_team_name_maps(team):
    result = map_team_names(pd.Series([team["full_name"]]))

    assert result.tolist() == [team["abbreviation"]]


@pytest.mark.parametrize("clippers_name", ["LA Clippers", "Los Angeles Clippers"])
def test_both_clippers_spellings_map_to_lac(clippers_name):
    assert map_team_names(pd.Series([clippers_name])).tolist() == ["LAC"]


@pytest.mark.parametrize(
    "raw_name",
    ["  boston   CELTICS ", "BOSTON CELTICS", "boston celtics"],
)
def test_capitalization_and_whitespace_are_ignored(raw_name):
    assert map_team_names(pd.Series([raw_name])).tolist() == ["BOS"]


def test_index_is_preserved():
    team_names = pd.Series(
        ["Boston Celtics", "LA Clippers", "Utah Jazz"],
        index=[10, 20, 30],
    )

    result = map_team_names(team_names)

    assert result.index.tolist() == [10, 20, 30]
    assert result.tolist() == ["BOS", "LAC", "UTA"]


def test_result_can_be_assigned_back_to_dataframe():
    injuries = pd.DataFrame(
        {"Team": ["Miami Heat", "Denver Nuggets"]},
        index=[5, 7],
    )

    injuries["TEAM_ABBREVIATION"] = map_team_names(injuries["Team"])

    assert injuries["TEAM_ABBREVIATION"].tolist() == ["MIA", "DEN"]


def test_empty_series_returns_empty_series():
    result = map_team_names(pd.Series([], dtype=object))

    assert result.empty


# --------------------------------------------------
# map_team_names: failing loudly
# --------------------------------------------------

def test_unknown_team_raises_with_name_in_message():
    with pytest.raises(ValueError, match="Seattle SuperSonics"):
        map_team_names(pd.Series(["Boston Celtics", "Seattle SuperSonics"]))


def test_multiple_unknown_teams_are_each_listed_once():
    team_names = pd.Series(
        ["Seattle SuperSonics", "Vancouver Grizzlies", "Seattle SuperSonics"]
    )

    with pytest.raises(ValueError) as error:
        map_team_names(team_names)

    message = str(error.value)
    assert message.count("Seattle SuperSonics") == 1
    assert "Vancouver Grizzlies" in message


@pytest.mark.parametrize("missing_value", [None, float("nan")])
def test_missing_team_name_raises(missing_value):
    with pytest.raises(ValueError, match="missing"):
        map_team_names(pd.Series(["Boston Celtics", missing_value]))
