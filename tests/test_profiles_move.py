"""Where a profile lives (NF-4O): it can move in every direction, leave a device's list and come back, and the list never
shows a profile that cannot be opened. Real apps over the real link, on this machine."""
import itertools
import json
import os
import re
import time
import urllib.parse
from datetime import timedelta
from uuid import uuid4

import pytest
from lightning.runtime import homes, removed
from test_devices_app import DIGITS, add_account, app_for
from test_profile_app import PASSWORD, create, token

PORT = itertools.count(12000 + (os.getpid() % 500) * 20)


class Device:
    def __init__(self, tmp, name, shown):
        self.name, self.shown, self.docs = name, shown, tmp / f"{name}-docs"
        self.b, self.app, self.cfg, self.devices = app_for(tmp, name, next(PORT))

    def __enter__(self):
        self.b.__enter__()
        self.b.get("/__launch", params={"code": self.cfg.launch_code})
        return self

    def __exit__(self, *exc):
        return self.b.__exit__(*exc)

    def list(self):
        return self.b.get("/profiles").text

    def here(self):
        """The profiles kept on this device, by folder name."""
        return [urllib.parse.unquote(x) for x in re.findall(r'class="start-pick" href="/profiles/unlock\?db=([^"]+)"', self.list())]

    def away(self):
        return re.findall(r'class="start-pick" href="/profiles/borrowed\?id=([0-9a-f-]{36})"', self.list())

    def unlock(self, name="Mohab"):
        db = next(x for x in self.here() if f"/{name}_" in x)
        return self.b.post("/profiles/unlock", data={"csrf": token(self.list()), "db": db, "password": PASSWORD})

    def lock(self):
        return self.b.post("/profiles/lock", data={"csrf": token(self.list())})

    def create(self, name="Mohab", account="Wallet"):
        create(self.b, name)
        assert add_account(self.b, account).status_code == 200
        self.lock()

    def has(self, *accounts):
        text = self.b.get("/accounts").text
        return all(account in text for account in accounts)

    def wait_for_a_profile(self):
        page = self.b.get("/profiles/receive")
        self.b.post("/profiles/receive", data={"csrf": token(page.text), "phone_name": self.shown})
        return DIGITS.search(self.b.get("/profiles/receive").text).group(1)

    def send(self, to, name="Mohab", *, keep=False, digits=True, **extra):
        """⋯ › Move to another device, on a locked profile."""
        db = next(x for x in self.here() if f"/{name}_" in x)
        form = {"csrf": token(self.list()), "db": db, "password": PASSWORD, "keep": "yes" if keep else "no", "pc_name": self.shown}
        if digits:
            form.update(code=to.wait_for_a_profile(), address=f"127.0.0.1:{to.devices.server.port}")
        else:
            form.update(to=to.devices.identity().device_id)
        return self.b.post("/profiles/send", data={**form, **extra})

    def bring(self, profile_id, *, keep=False):
        """⋯ › Move to this PC, on a profile that lives elsewhere."""
        return self.b.post("/profiles/send", data={"csrf": token(self.list()), "id": profile_id, "password": PASSWORD,
                                                   "keep": "yes" if keep else "no"})

    def borrow(self, profile_id, **extra):
        return self.b.post("/profiles/borrowed", data={"csrf": token(self.list()), "id": profile_id, "password": PASSWORD, **extra})


@pytest.fixture(autouse=True)
def quiet_network(monkeypatch):
    """No test asks the machine's real network; a paired device is reached at its saved address."""
    from lightning.sync import nearby
    monkeypatch.setattr(nearby, "destinations", lambda *a, **k: [])


@pytest.fixture
def pc(tmp_path):
    with Device(tmp_path, "pc", "Home PC") as device:
        yield device


@pytest.fixture
def phone(tmp_path):
    with Device(tmp_path, "phone", "My phone") as device:
        yield device


@pytest.fixture
def other(tmp_path):
    with Device(tmp_path, "other", "Study PC") as device:
        yield device


def soon(true, seconds=5.0):
    """The other device finishes its side in its own time, a moment after it answered."""
    until = time.monotonic() + seconds
    while not true() and time.monotonic() < until:
        time.sleep(0.02)
    return true()


def said(page):
    return re.sub(r"<[^>]+>", " ", " ".join(re.findall(r'(?:role="(?:status|alert)")[^>]*>(.*?)</(?:div|p)>', page.text, re.S)))


# ---------------------------------------------------------------- moving away
def test_two_profiles_move_to_the_same_phone_and_both_open(pc, phone):
    """The second used to stay hidden on the phone for good: it was answered for the first."""
    for name in ("First", "Second"):
        pc.create(name, f"{name} wallet")
        assert f"{name} now lives on My phone" in said(pc.send(phone, name, keep=True))
    assert len(phone.here()) == 2 and pc.here() == [] and len(pc.away()) == 2
    for name in ("First", "Second"):
        assert phone.unlock(name).url.path == "/" and phone.has(f"{name} wallet")
        phone.lock()


def test_a_profile_that_came_back_and_left_again_opens_where_it_lives_now(pc, phone, other, tmp_path):
    """The PC used to open the first phone's old copy for ever."""
    from lightning.runtime.profile_file import read_profile_file
    pc.create()
    pc.send(phone, keep=True)
    phone.unlock()
    saved = tmp_path / "x.lightning"
    saved.write_bytes(phone.b.get("/settings/backup/latest").content)
    read_profile_file(saved, PASSWORD, pc.docs)
    pc.unlock()
    add_account(pc.b, "Newest")
    pc.lock()
    assert "now lives on Study PC" in said(pc.send(other, keep=True))
    assert len(other.here()) == 1
    other.unlock()
    assert pc.borrow(pc.away()[0]).url.path == "/" and pc.has("Newest")


def test_nothing_stays_after_a_move_and_the_old_copy_waits_30_days(pc, phone):
    pc.create()
    done = pc.send(phone)
    assert "Mohab now lives on My phone" in said(done) and "Recently removed" in said(done)
    assert pc.here() == [] and pc.away() == []
    assert len(phone.here()) == 1 and phone.unlock().url.path == "/" and phone.has("Wallet")
    item, = removed.items(pc.devices, pc.docs)
    assert (item.kind, item.device, item.days_left) == ("moved", "My phone", 30)
    # Put back, the old copy only reads: two devices never both keep the records.
    pc.b.post("/profiles/put-back", data={"csrf": token(pc.list()), "key": item.key})
    assert pc.unlock().url.path == "/" and pc.has("Wallet")
    assert add_account(pc.b, "Second home").status_code == 403


def test_a_paired_device_is_sent_a_second_profile_without_digits(pc, phone):
    for name in ("First", "Second"):
        pc.create(name, f"{name} wallet")
    pc.send(phone, "First", keep=True)
    phone.b.post("/profiles/devices/stop-pairing", data={"csrf": token(phone.list())})
    assert "My phone" in [item.name for item in homes.known(pc.devices)]
    done = pc.send(phone, "Second", keep=True, digits=False)
    assert "Second now lives on My phone" in said(done), said(done)
    assert phone.unlock("Second").url.path == "/" and phone.has("Second wallet")


def test_a_stranger_or_a_revoked_device_still_needs_the_digits(pc, phone, other):
    pc.create()
    pc.send(phone, keep=True)
    phone.unlock()
    page = phone.b.get("/profiles/devices").text
    device = re.search(r'name="device" value="([^"]+)"', page).group(1)
    phone.b.post("/profiles/devices/revoke", data={"csrf": token(page), "device": device})
    phone.lock()
    pc.create("Second")
    refused = pc.send(phone, "Second", keep=True, digits=False)
    assert refused.status_code == 400 and "asks for its two digits" in said(refused)
    assert any("/Second_" in item for item in pc.here())


def test_a_newer_profile_is_refused_before_it_arrives_unopenable(pc, phone, monkeypatch):
    import lightning.sync.copies as copies
    from lightning.database.migrator import BUNDLED_LATEST_VERSION
    pc.create()
    monkeypatch.setattr(copies, "schema_version", lambda db: BUNDLED_LATEST_VERSION + 1)
    refused = pc.send(phone)
    assert refused.status_code == 400 and "newer Lightning" in said(refused)
    assert len(pc.here()) == 1 and phone.here() == []


def test_a_crash_in_the_middle_of_a_move_is_undone_in_any_folder(tmp_path):
    from lightning.runtime.devices import MOVING_MARK
    usb = tmp_path / "USB"
    usb.mkdir()
    with Device(tmp_path, "pc", "PC") as pc:
        pc.b.get("/profiles", params={"root": str(usb)})
        pc.create()
        db = next(usb.glob("Mohab_*/Mohab_*.db"))
    (db.parent / MOVING_MARK).write_text(json.dumps({"profile_id": str(uuid4())}))
    os.rename(db, db.with_name(db.stem + ".moving.db"))
    with Device(tmp_path, "pc", "PC") as pc:
        pc.b.get("/profiles", params={"root": str(usb)})
        assert pc.unlock().url.path == "/" and pc.has("Wallet")


# ---------------------------------------------------------------- bringing it here
@pytest.mark.parametrize("keep", [False, True], ids=["nothing stays", "can still open"])
def test_the_pc_takes_a_profile_from_the_phone_without_touching_the_phone(pc, phone, keep):
    pc.create()
    pc.send(phone, keep=True)
    phone.unlock()
    add_account(phone.b, "Made on phone")
    profile_id, = pc.away()
    done = pc.bring(profile_id, keep=keep)
    assert "Mohab now lives on this device" in said(done), said(done)
    assert pc.away() == [] and len(pc.here()) == 1
    assert pc.unlock().url.path == "/" and pc.has("Wallet", "Made on phone")
    assert add_account(pc.b, "Home again").status_code == 200
    assert soon(lambda: phone.app.session.container is None and phone.here() == [])  # it was open there: it closed by itself
    assert len(phone.away()) == (1 if keep else 0)
    assert removed.items(phone.devices, phone.docs)[0].kind == "moved"
    if keep:  # the old home borrows it like any paired device
        opened = phone.borrow(profile_id)
        assert opened.url.path == "/" and phone.has("Home again"), said(opened)
        add_account(phone.b, "Phone again")
        phone.b.post("/sync/hand-back", data={"__session": token(phone.b.get("/accounts").text, "__session")})
        assert pc.has("Phone again")


def test_it_can_go_round_all_devices_and_every_change_travels(pc, phone, other):
    pc.create()
    pc.send(phone, keep=True)
    profile_id, = pc.away()
    phone.unlock(), add_account(phone.b, "On phone"), phone.lock()
    assert len(phone.here()) == 1
    sent = phone.send(other)
    assert "now lives on Study PC" in said(sent), said(sent)
    other.unlock(), add_account(other.b, "On study PC"), other.lock()
    sent = other.send(pc, keep=True)
    assert "now lives on Home PC" in said(sent), said(sent)
    assert pc.away() == [] and len(pc.here()) == 1  # the stale record of the phone gave way
    pc.unlock()
    assert pc.has("Wallet", "On phone", "On study PC")
    assert other.away() == [profile_id]
    assert "now lives on this device" in said(other.bring(profile_id))
    other.unlock()
    assert other.has("Wallet", "On phone", "On study PC")


def test_a_lost_answer_never_makes_two_homes(pc, phone, monkeypatch):
    """The phone stepped down but its answer did not arrive: the records stay borrowed here and the move finishes later."""
    from lightning.sync.service import LinkDown
    from lightning.sync.transport import TlsLink
    pc.create()
    pc.send(phone, keep=True)
    profile_id, = pc.away()
    phone.unlock()
    real = TlsLink.release

    def lost(self, message):
        real(self, message)
        raise LinkDown("cut")
    monkeypatch.setattr(TlsLink, "release", lost)
    assert pc.bring(profile_id).status_code == 400
    assert pc.here() == [] and pc.away() == [profile_id] and soon(lambda: phone.here() == [])
    monkeypatch.setattr(TlsLink, "release", real)
    assert "now lives on this device" in said(pc.bring(profile_id))
    assert pc.unlock().url.path == "/" and pc.has("Wallet")


def test_a_phone_out_of_reach_changes_nothing(pc, phone):
    pc.create()
    pc.send(phone, keep=True)
    phone.devices.stop()
    profile_id, = pc.away()
    refused = pc.bring(profile_id)
    assert refused.status_code == 400 and "did not answer" in said(refused)
    assert pc.away() == [profile_id] and pc.here() == []


# ---------------------------------------------------------------- off the list and back
def test_a_profile_is_removed_from_the_list_and_put_back(pc):
    pc.create()
    done = pc.b.post("/profiles/remove", data={"csrf": token(pc.list()), "db": pc.here()[0]})
    assert "Mohab is off this list" in done.text and "Undo" in done.text and pc.here() == []
    key = done.url.params["removed"]
    assert "Mohab" in pc.b.get("/profiles/removed").text
    pc.b.post("/profiles/put-back", data={"csrf": token(done.text), "key": key})
    assert pc.unlock().url.path == "/" and pc.has("Wallet")
    assert add_account(pc.b, "After").status_code == 200


def test_a_pc_forgets_a_profile_its_phone_no_longer_shares(pc, phone):
    pc.create()
    pc.send(phone, keep=True)
    profile_id, = pc.away()
    done = pc.b.post("/profiles/remove", data={"csrf": token(pc.list()), "id": profile_id})
    assert pc.away() == [] and len(phone.here()) == 1
    pc.b.post("/profiles/put-back", data={"csrf": token(done.text), "key": done.url.params["removed"]})
    phone.unlock()
    assert pc.borrow(profile_id).url.path == "/" and pc.has("Wallet")


def test_a_lent_profile_keeps_its_record_through_a_removal(pc, phone):
    pc.create()
    pc.send(phone, keep=True)
    profile_id, = pc.away()
    phone.unlock()
    assert pc.borrow(profile_id).url.path == "/"
    phone.lock()
    done = phone.b.post("/profiles/remove", data={"csrf": token(phone.list()), "db": phone.here()[0]})
    assert phone.here() == []
    phone.b.post("/profiles/put-back", data={"csrf": token(done.text), "key": done.url.params["removed"]})
    add_account(pc.b, "While away")
    pc.b.post("/sync/hand-back", data={"__session": token(pc.b.get("/accounts").text, "__session")})
    phone.unlock()
    assert soon(lambda: phone.has("While away"))


def test_after_30_days_it_is_deleted_and_never_before(pc, monkeypatch):
    from lightning.core.dates import wall_now
    pc.create()
    pc.b.post("/profiles/remove", data={"csrf": token(pc.list()), "db": pc.here()[0]})
    item, = removed.items(pc.devices, pc.docs)
    monkeypatch.setattr(removed, "wall_now", lambda tz=None: wall_now(tz) + timedelta(days=29, hours=23))
    pc.list()
    assert item.payload.is_dir()
    monkeypatch.setattr(removed, "wall_now", lambda tz=None: wall_now(tz) + timedelta(days=30, minutes=1))
    pc.list()
    assert not item.folder.exists()


def test_a_damaged_note_never_deletes_a_profile(pc):
    pc.create()
    pc.b.post("/profiles/remove", data={"csrf": token(pc.list()), "db": pc.here()[0]})
    item, = removed.items(pc.devices, pc.docs)
    (item.folder / "removed.json").write_text("{", encoding="utf-8")
    pc.list()
    assert item.payload.is_dir()


def test_only_a_listed_profile_can_be_removed_and_never_an_open_one(pc, tmp_path):
    from lightning.runtime.instance import InstanceLock
    from lightning.runtime.paths import resolve_profile
    pc.create()
    db = pc.here()[0]
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "x.db").write_bytes(b"")
    assert pc.b.post("/profiles/remove", data={"csrf": token(pc.list()), "db": str(outside / "x.db")}).status_code == 400
    assert (outside / "x.db").exists()
    form = {"csrf": token(pc.list()), "db": str(outside / "x.db"), "password": PASSWORD, "to": "new"}
    assert [pc.b.post(f"/profiles/{act}", data=form).status_code for act in ("copy", "send")] == [400, 400]
    assert [path.name for path in outside.iterdir()] == ["x.db"]  # no lock, key or backup folder was made beside it
    with InstanceLock(resolve_profile(db_path=db).lock_path):
        held = pc.b.post("/profiles/remove", data={"csrf": token(pc.list()), "db": db})
    assert held.status_code == 400 and "another Lightning window" in said(held) and pc.here() == [db]


# ---------------------------------------------------------------- the start page
def test_a_wrong_password_stays_in_its_own_card(pc):
    for name in ("First", "Second"):
        pc.create(name)
    first = next(x for x in pc.here() if "/First_" in x)
    page = pc.b.post("/profiles/unlock", data={"csrf": token(pc.list()), "db": first, "password": "wrong", "from": "start"})
    assert page.status_code == 400 and "/profiles/remove" in page.text
    card = re.search(r'<article class="start-card is-open".*?</article>', page.text, re.S).group(0)
    assert "The password is incorrect" in card and "First" in card
    opened = pc.b.post("/profiles/unlock", data={"csrf": token(page.text), "db": first, "password": PASSWORD, "from": "start"})
    assert opened.url.path == "/"


def test_a_locked_profile_saves_a_copy_that_opens_elsewhere(pc, phone, tmp_path):
    from lightning.runtime.profile_file import read_profile_file
    pc.create()
    form = {"csrf": token(pc.list()), "db": pc.here()[0]}
    assert pc.b.post("/profiles/copy", data={**form, "password": "wrong"}).status_code == 400
    saved = pc.b.post("/profiles/copy", data={**form, "password": PASSWORD})
    assert "attachment" in saved.headers["content-disposition"]
    (tmp_path / "copy.lightning").write_bytes(saved.content)
    assert read_profile_file(tmp_path / "copy.lightning", PASSWORD, phone.docs).name == "Mohab"


def test_the_phones_new_address_is_found_without_pairing_again(pc, phone, monkeypatch):
    """BT-4O: the router gave the phone another address since they paired."""
    from dataclasses import replace
    from lightning.sync import nearby
    pc.create()
    pc.send(phone, keep=True)
    phone.unlock()
    item = pc.devices.borrowed()[0]
    now = f"127.0.0.1:{phone.devices.server.port}"
    item.node.store.save_peer(replace(item.node.store.peer(item.node.model.home_id), endpoint="127.0.0.1:9"))
    monkeypatch.setattr(nearby, "locate", lambda secret, **_: now if secret == phone.devices.identity().fingerprint else None)
    opened = pc.b.post("/profiles/borrowed", data={"csrf": token(pc.list()), "id": pc.away()[0], "password": PASSWORD})
    assert opened.url.path == "/", said(opened)
    assert item.node.store.peer(item.node.model.home_id).endpoint == now


def test_an_old_copy_from_before_a_move_never_opens_by_a_typed_address(pc, phone):
    """Two writable homes would be two different records: the copy a move left behind only opens as an old backup."""
    pc.create()
    folder = next(pc.docs.glob("Mohab_*"))
    pc.send(phone, keep=True)
    old = next(folder.glob("*.moved-to-phone.db"))
    page = pc.b.post("/profiles/unlock", data={"csrf": token(pc.list()), "db": str(old), "password": PASSWORD})
    assert pc.app.session.container is None and page.status_code == 400


def test_opening_a_profile_does_not_count_as_changing_it(pc):
    """The start page says when a profile last changed; a look inside is not a change."""
    pc.create()
    db = next(next(pc.docs.glob("Mohab_*")).glob("Mohab_*.db"))
    then = time.time() - 3 * 86400
    os.utime(db, (then, then))
    assert "changed today" not in pc.list()
    pc.unlock()
    pc.lock()
    assert "changed today" not in pc.list()


def test_the_find_screen_keeps_looking_and_names_what_it_found(pc, phone, monkeypatch):
    pc.create()
    db = pc.here()[0]
    phone.wait_for_a_profile()
    shown = dict(name=phone.shown, endpoint=f"127.0.0.1:{phone.devices.server.port}", mode="move")
    monkeypatch.setattr("lightning.sync.nearby.find_phones", lambda **_: [shown])
    until = time.monotonic() + 5
    while phone.shown not in (part := pc.b.get("/profiles/nearby", params={"route": "send", "mode": "move", "db": db}).text):
        assert time.monotonic() < until, part
        time.sleep(0.05)
    assert 'name="code"' in part and "<html" not in part and shown["endpoint"] in part


@pytest.mark.parametrize("where", ["pc", "phone"])
def test_removing_the_only_profile_still_shows_the_way_back(where, request):
    """The welcome screen is for a device that never had a profile, not for one whose profile waits in Recently removed."""
    device = request.getfixturevalue(where)
    device.create()
    done = device.b.post("/profiles/remove", data={"csrf": token(device.list()), "db": device.here()[0]})
    assert "Undo" in done.text
    later = device.list()
    assert 'href="/profiles/removed"' in later and "From another device" in later
