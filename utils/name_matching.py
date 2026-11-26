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
"""

import unicodedata

import pandas as pd


def normalize_name(name: str | None) -> str:
    """
    Standardize a player name for reliable matching.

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

    # Normalize accented and special characters.
    name = unicodedata.normalize("NFKD", name)
    name = "".join(
        char
        for char in name
        if not unicodedata.combining(char)
    )

    # Remove extra whitespace.
    return " ".join(name.split())


def normalize_injury_name(name: str | None) -> str:
    """
    Convert an injury report name from "Last, First" format into
    "First Last" format, then normalize it.

    Supported formats:
        "Last, First"         -> "first last"
        "Last, Suffix, First" -> "first last suffix"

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
    parts = [part.strip() for part in name.split(",")]

    if len(parts) == 2:
        last_name, first_name = parts
        name = f"{first_name} {last_name}"

    elif len(parts) == 3:
        last_name, suffix, first_name = parts
        name = f"{first_name} {last_name} {suffix}"

    return normalize_name(name)
