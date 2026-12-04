"""
Shared pytest fixtures.

pytest loads this file automatically, so any test in tests/ can use these
fixtures just by naming them as a test argument; no import needed.
Plain helper functions live in normal modules instead
(for example tests/injury_report_fakes.py).
"""

import pytest

from utils import nba_injuries


@pytest.fixture
def use_fake_injury_module(monkeypatch):
    """
    Swap the nbainjuries package for a fake built by the test.

    Replaces the lazy-import seam (_import_injury_module), so no Java,
    no network. The swap is undone automatically after each test.

    Usage:
        fake = use_fake_injury_module(make_fake_injury_module(...))
    """

    def install_fake_module(fake):
        monkeypatch.setattr(nba_injuries, "_import_injury_module", lambda: fake)
        return fake

    return install_fake_module
