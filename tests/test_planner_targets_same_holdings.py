"""IV-11AJ4 (owner, 2026-12-18: investments only): Planner and Targets count the same holdings, the same sum, and
say so in the same Counted line, on the PC and the phone. The family flat stays in What you own and in neither."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.samples import load_mohab_2026
from lightning.ui.phone.router import mount_phone
from lightning.ui.web import create_app


@pytest.fixture
def mohab(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTNING_PRICES_OFFLINE", "1")
    c = build(tmp_path / "t.db")
    load_mohab_2026(c)
    yield c
    c.db.close()


def _client(c, phone: bool):
    app = create_app(c)
    if not phone:
        return TestClient(app)
    mount_phone(app)

    async def as_phone(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        await app(scope, receive, send)
    return TestClient(as_phone)


COUNTED = re.compile(r"Counted: the ([\d,]+) you own across (\d+) investments\.")


@pytest.mark.parametrize("phone", [False, True])
def test_planner_and_targets_name_the_same_holdings(mohab, phone):
    client = _client(mohab, phone)
    planner = client.get("/investments/planner", params={"amount": "10000"}).text
    targets = client.get("/investments/targets").text
    on_planner, on_targets = COUNTED.search(planner), COUNTED.search(targets)
    assert on_planner and on_targets
    assert on_planner.groups() == on_targets.groups()
    rows = targets.split("Counted:", 1)[0].split("<main", 1)[-1]   # the page itself, not the sidebar's account list
    assert "Family flat" not in rows
    assert int(on_planner.group(1).replace(",", "")) < 400_000  # the flat's 400,000 is not in the sum
