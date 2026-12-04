"""The net-worth trend reads each month-end with PositionService.net_worth_at: the same figures as a full Position,
for a fraction of the reads (the phone's Money tab drew twelve full Positions, about 240 reads)."""
from __future__ import annotations

from datetime import date

import pytest

from lightning.core.memo import request_cache
from lightning.samples import load_mohab_2026
from lightning.ui.visuals import month_ends


@pytest.fixture
def mohab(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-12-04")
    load_mohab_2026(c)
    return c


@pytest.mark.parametrize("in_request", [False, True])
def test_every_month_end_matches_the_full_position(mohab, in_request):
    ends = [end for _, end in month_ends(date(2026, 12, 4), 14, mohab.reporting.first_activity_date())]
    assert len(ends) > 6
    def compare():
        for end in ends:
            full, light = mohab.position.at(end), mohab.position.net_worth_at(end)
            assert (light.net_worth, light.what_you_own, light.what_you_owe, light.unvalued) == \
                (full.net_worth, full.what_you_own, full.what_you_owe, full.unvalued), end
    if in_request:
        with request_cache(mohab.db):
            compare()
    else:
        compare()
