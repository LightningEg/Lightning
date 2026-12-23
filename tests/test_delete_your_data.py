"""Settings › Delete your data (owner, 2026-12-23): the row was only words about Android's settings. It now asks once and removes
the open profile, for 30 days or for good."""
import pytest

from lightning.runtime import removed
from test_devices_app import add_account
from test_profile_app import PASSWORD, create, token
from test_profiles_move import Device


@pytest.fixture(params=["phone", "pc"])
def device(tmp_path, request):
    with Device(tmp_path, request.param, "Mine") as one:
        create(one.b, "Mohab")
        assert add_account(one.b, "Wallet").status_code == 200
        yield one


def csrf(device, address="/settings"):
    page = device.b.get(address).text
    assert 'data-sheet-open="delete-sheet"' in page and "Clear Lightning" not in page and "Delete Mohab?" in page
    return token(page.split('id="delete-sheet"', 1)[1])


def test_delete_closes_the_open_profile_and_undo_brings_it_all_back(device):
    done = device.b.post("/profiles/delete", data={"csrf": csrf(device)})
    assert "Mohab is off this list" in done.text and device.here() == []
    assert device.b.get("/accounts", follow_redirects=False).headers["location"] == "/profiles"
    device.b.post("/profiles/put-back", data={"csrf": token(done.text), "key": done.url.params["removed"]})
    device.unlock()
    assert device.has("Wallet")


def test_for_good_needs_the_password_and_leaves_nothing(device):
    refused = device.b.post("/profiles/delete", data={"csrf": csrf(device), "how": "now", "password": "not it"})
    assert "The password is incorrect." in refused.text and "data-sheet-show" in refused.text and device.has("Wallet")
    done = device.b.post("/profiles/delete", data={"csrf": csrf(device), "how": "now", "password": PASSWORD})
    assert done.status_code == 200 and device.here() == [] and removed.items(device.devices, device.docs) == []
    assert not [path for path in device.docs.rglob("*") if path.suffix in (".db", ".lightning") or path.name.startswith("keys")]


def test_a_stale_form_deletes_nothing(device):
    assert device.b.post("/profiles/delete", data={"csrf": "old"}).status_code == 403
    assert device.has("Wallet")
