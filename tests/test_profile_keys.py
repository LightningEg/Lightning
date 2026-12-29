"""What opens a profile and what changes it (owner, 2026-10-05 and 2026-12-29).

The password opens. Four numbers the person picks set a new password, with a hidden half that stays on the device; a
profile made before them uses its written 12-digit key and security answer. Wrong tries wait, never lock.
"""
from __future__ import annotations

import json
import re

import pytest
from fastapi.testclient import TestClient

from lightning.runtime.devices import Devices
from lightning.runtime.session import FREE_TRIES, AttemptGuard, ProfileError, ProfileSession, key_file_copy, publish_keys, read_keys
from lightning.security.device_credentials import DeviceCredentialError
from lightning.security.four_numbers import QUESTION, HiddenKeys, pick_four, read_four
from lightning.security.keys import create_key_file, new_recovery_key

PASSWORD = "mango river taxi falcon"
FOUR = "4071"
OLD_QUESTION, OLD_ANSWER = "What was the name of your first school?", "El Orman"


def _created(tmp_path):
    session = ProfileSession(tmp_path / "Documents" / "Lightning", hidden=tmp_path / "app" / "recovery")
    session.create("Home", PASSWORD, PASSWORD, FOUR)
    session.container.settings.set("marker", "mine")
    return session, str(session.paths.db_path)


def _made_the_old_way(session):
    """The open profile's key file as a version before the four numbers wrote it; returns its written key."""
    written = new_recovery_key()
    publish_keys(session.paths, create_key_file(session.container.db.copy_key(), PASSWORD, written, OLD_QUESTION, OLD_ANSWER))
    return written


class Vault:
    """A device that seals: what it protected opens only here, and only for the same purpose."""
    name = "test-vault"

    def __init__(self):
        self.kept = {}

    def protect(self, data, aad):
        self.kept[token := str(len(self.kept)).encode()] = (data, aad)
        return token

    def unprotect(self, data, aad):
        kept, bound = self.kept.get(data, (b"", b""))
        if not kept or bound != aad:
            raise DeviceCredentialError("not this device")
        return kept


def test_the_four_numbers_are_read_in_any_script_and_easy_ones_are_refused():
    assert read_four("4071") == read_four("٤٠٧١") == read_four(" 4 0 7 1 ") == pick_four("۴۰۷۱") == FOUR
    for wrong in ("", "407", "40711", "407a", None):
        with pytest.raises(ValueError, match="Type 4 numbers"):
            read_four(wrong)
    for easy in ("0000", "7777", "1234", "4321", "7890", "0987", "1212", "2580"):
        with pytest.raises(ValueError, match="Too easy"):
            pick_four(easy)


def test_a_new_profile_keeps_the_hidden_half_on_the_device_and_out_of_the_profile(tmp_path):
    session = ProfileSession(tmp_path / "Documents" / "Lightning", hidden=tmp_path / "app" / "recovery")
    with pytest.raises(ProfileError, match="Too easy"):
        session.create("Home", "x", "x", "1111")
    assert not session.root.exists()
    made = session.create("Home", "x", "x", FOUR)      # any length of password is allowed
    keys = json.loads(session.paths.keys_path.read_text())
    assert keys["version"] == 2 and keys["question"] == QUESTION and json.loads(key_file_copy(session.paths).read_text()) == keys
    assert session.hidden.get(keys) == made.recovery.replace("-", "") and session.recovery_state() == ("four", "")
    for file in (path for path in session.root.rglob("*") if path.is_file()):
        assert made.recovery.replace("-", "").encode() not in file.read_bytes(), file
    session.close()


def test_a_forgotten_password_is_replaced_with_the_four_numbers(tmp_path):
    session, path = _created(tmp_path)
    session.close()
    with pytest.raises(ProfileError, match="not your 4 numbers"):
        session.recover(path, "4072", "new one", "new one")
    session.recover(path, "٤٠٧١", "new one", "new one")
    session.unlock(path, "new one")
    assert session.container.settings.get("marker") == "mine"
    session.close()


def test_guessing_the_four_numbers_waits_like_a_wrong_password(tmp_path):
    session, path = _created(tmp_path)
    session.close()
    for guess in range(FREE_TRIES):
        with pytest.raises(ProfileError, match="not your 4 numbers"):
            session.recover(path, f"500{guess}", "new", "new")
    with pytest.raises(ProfileError, match="Too many wrong tries"):
        session.recover(path, FOUR, "new", "new")


def test_a_copied_profile_opens_with_its_password_but_not_with_the_four_numbers(tmp_path):
    session, path = _created(tmp_path)
    session.close()
    other = ProfileSession(tmp_path / "Documents" / "Lightning", hidden=tmp_path / "other-device")
    assert other.recovery_state(path) == ("elsewhere", "")
    with pytest.raises(ProfileError, match="only on the device where you picked them"):
        other.recover(path, FOUR, "new", "new")
    assert AttemptGuard(tmp_path / "x").wait_left() == 0
    other.unlock(path, PASSWORD)                         # the password works anywhere, and sets four of its own
    with pytest.raises(ProfileError, match="incorrect"):
        other.set_four("a guess", "9305")
    other.set_four(PASSWORD, "9305")
    assert other.recovery_state() == ("four", "")
    other.close()
    other.recover(path, "9305", "new", "new")
    assert session.recovery_state(path) == ("elsewhere", "")   # the first device's half no longer fits, and says so


def test_new_four_numbers_replace_the_old_ones_and_their_hidden_half(tmp_path):
    session, path = _created(tmp_path)
    old = read_keys(session.paths)
    session.set_four(PASSWORD, "9305")
    assert session.hidden.get(old) is None and len(list(session.hidden.folder.iterdir())) == 1
    session.change_password("9305", "second", "second")
    with pytest.raises(ProfileError, match="not your 4 numbers"):
        session.change_password(FOUR, "third", "third")
    session.close()
    session.recover(path, "9305", "fourth", "fourth")    # a new password leaves the four and their half alone
    session.unlock(path, "fourth")
    session.close()


def test_a_profile_made_the_old_way_keeps_its_way_back_until_four_are_picked(tmp_path):
    session, path = _created(tmp_path)
    written = _made_the_old_way(session)
    assert session.recovery_state() == ("question", OLD_QUESTION)
    session.change_password("EL ORMAN", PASSWORD, PASSWORD)
    session.change_password(written, PASSWORD, PASSWORD)
    with pytest.raises(ProfileError, match="not your security answer or your recovery key"):
        session.change_password("a guess", "x", "x")
    session.close()
    with pytest.raises(ProfileError, match="do not open"):
        session.recover(path, "Another school", "new", "new", recovery=written)
    session.recover(path, "el orman", "new", "new", recovery=written)
    session.unlock(path, "new")
    session.set_four("new", FOUR)
    session.close()
    with pytest.raises(ProfileError):
        session.recover(path, "el orman", "newer", "newer", recovery=written)
    session.recover(path, FOUR, "newer", "newer")


def test_the_hidden_half_is_sealed_by_the_device_and_bound_to_its_lock(tmp_path):
    vault = Vault()
    hidden = HiddenKeys(tmp_path / "recovery", protector=lambda: vault)
    first, second = (create_key_file(bytes([n]) * 32, "x", "1234-5678-9012", QUESTION, FOUR) for n in (1, 2))
    hidden.put(first, "1234-5678-9012")
    [file] = hidden.folder.iterdir()
    assert b"123456789012" not in file.read_bytes() and hidden.get(first) == "123456789012" and hidden.get(second) is None
    file.rename(hidden._path(second))
    assert hidden.get(second) is None                    # another lock's file is refused
    hidden.put(first, "1234-5678-9012")
    assert HiddenKeys(hidden.folder, protector=Vault).get(first) is None        # as on another device
    hidden._path(first).write_text("123456789012")
    assert hidden.get(first) is None                     # an unsealed file is never accepted where the device can seal


def test_a_device_that_cannot_seal_still_gets_its_profile_and_settings_says_so(tmp_path):
    def broken():
        raise DeviceCredentialError("no keystore")
    session = ProfileSession(tmp_path / "Documents" / "Lightning")
    session.hidden = HiddenKeys(tmp_path / "recovery", protector=broken)
    session.create("Home", PASSWORD, PASSWORD, FOUR)
    before = session.paths.keys_path.read_bytes()
    assert session.recovery_state() == ("elsewhere", "")
    with pytest.raises(ProfileError, match="could not keep your 4 numbers"):
        session.set_four(PASSWORD, "9305")
    assert session.paths.keys_path.read_bytes() == before
    session.close()


def test_a_deleted_or_damaged_key_file_comes_back_from_its_copy(tmp_path):
    session, path = _created(tmp_path)
    keys = session.paths.keys_path
    session.close()
    keys.write_text("{}")
    session.unlock(path, PASSWORD)
    assert json.loads(keys.read_text())["version"] == 2  # repaired from the copy
    session.close()
    keys.unlink()
    session.recover(path, FOUR, "fresh", "fresh")
    assert keys.is_file()


def test_wrong_tries_wait_longer_but_never_lock_for_good(tmp_path):
    now = [1_000_000.0]
    guard = AttemptGuard(tmp_path / "attempts.json", clock=lambda: now[0])
    for _ in range(FREE_TRIES):
        guard.check()
        guard.failed()
    with pytest.raises(ProfileError, match="1 minute"):
        guard.check()
    now[0] += 60
    guard.check()
    guard.failed()
    with pytest.raises(ProfileError, match="5 minutes"):
        guard.check()
    for wait in (300, 900, 3600, 3600):
        now[0] += wait
        guard.check()
        guard.failed()
    with pytest.raises(ProfileError, match="1 hour"):
        guard.check()
    now[0] += 3600
    guard.succeeded()
    guard.check()


def test_wrong_passwords_wait_even_for_the_right_one(tmp_path, monkeypatch):
    session, path = _created(tmp_path)
    session.close()
    for _ in range(FREE_TRIES):
        with pytest.raises(ProfileError, match="incorrect"):
            session.unlock(path, "wrong")
    with pytest.raises(ProfileError, match="Too many wrong tries"):
        session.unlock(path, PASSWORD)
    import time
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 61)
    session.unlock(path, PASSWORD)
    session.close()


@pytest.mark.parametrize("phone", [False, True])
def test_the_pages_pick_four_open_with_four_and_warn_when_there_is_no_way_back(tmp_path, phone):
    from lightning.runtime.app import profile_app
    from lightning.runtime.http import Credentials

    cfg = Credentials("http://127.0.0.1:9876")
    app = profile_app(cfg, tmp_path / "Documents" / "Lightning", devices=Devices(tmp_path / "app", port=0), phone=phone)
    browser = TestClient(app, base_url=cfg.origin, headers={"Origin": cfg.origin})

    def csrf(text):
        return re.search(r'name="csrf" value="([^"]+)"', text).group(1)

    with browser:
        browser.get("/__launch", params={"code": cfg.launch_code})
        page = browser.get("/profiles/new").text
        suggestion = re.search(r'name="suggestion" value="([^"]+)"', page).group(1)
        assert len(suggestion.split()) == 4 and 'name="four"' in page and "Security question" not in page
        form = {"csrf": csrf(page), "name": "Home", "suggestion": suggestion, "use_suggestion": "yes"}
        refused = browser.post("/profiles/new", data={**form, "four": "1234"})
        assert refused.status_code == 400 and "Too easy to guess" in refused.text and app.session.container is None
        done = browser.post("/profiles/new", data={**form, "four": FOUR})
        assert done.status_code == 200 and app.session.container is not None and done.url.path.startswith("/start" if phone else "/profiles/ready")
        assert not re.search(r"\d{4}-\d{4}-\d{4}", done.text)       # the 12 digits are never shown
        manage = browser.get("/profiles").text
        assert "Change password" in manage and "Your 4 numbers" in manage and "Security question" not in manage
        assert "is-warn" not in manage and "Pick your 4 numbers here" not in browser.get("/settings").text
        path = str(app.session.paths.db_path)

        browser.portal.call(lambda: _made_the_old_way(app.session))
        assert "is-warn" in browser.get("/profiles").text
        if phone:
            assert "Pick your 4 numbers here" in browser.get("/settings").text
        saved = browser.post("/profiles/four", data={"csrf": csrf(manage), "password": PASSWORD, "four": FOUR})
        assert "Your 4 numbers are set" in saved.text and "is-warn" not in saved.text

        browser.post("/profiles/lock", data={"csrf": csrf(manage)})
        page = browser.get("/profiles/recover", params={"db": path}).text
        assert "Type your 4" in page and 'name="recovery"' not in page and 'name="confirm"' not in page
        opened = browser.post("/profiles/recover", data={"csrf": csrf(page), "db": path, "four": FOUR, "password": "short"})
        assert opened.status_code == 200 and app.session.container is not None and opened.url.path.startswith("/start" if phone else "/")

        browser.post("/profiles/lock", data={"csrf": csrf(browser.get("/profiles").text)})
        app.session.hidden.drop(read_keys(app.session._select(path)))
        page = browser.get("/profiles/recover", params={"db": path}).text
        assert "Your 4 numbers are on your other device" in page and 'name="four"' not in page
