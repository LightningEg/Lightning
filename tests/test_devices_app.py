"""Milestone 1 through the screens: a phone app and a PC app, each a real profile app with its own data.

The phone pairs a PC, the PC borrows the ledger, edits it while the phone only reads, and hands it back; then
the phone goes away and the PC keeps its changes sealed."""
import re
import time

from fastapi.testclient import TestClient

from lightning.runtime.app import profile_app
from lightning.runtime.devices import Devices
from lightning.runtime.http import Credentials

from test_profile_app import PASSWORD, create, token



def app_for(tmp_path, name, port):
    cfg = Credentials(f"http://127.0.0.1:{port}")
    devices = Devices(tmp_path / f"{name}-appdata", port=0, host="127.0.0.1")
    app = profile_app(cfg, tmp_path / f"{name}-docs", devices=devices)
    client = TestClient(app, base_url=cfg.origin, headers={"Origin": cfg.origin})
    return client, app, cfg, devices


def add_account(browser, name):
    page = browser.get("/accounts/new")
    return browser.post("/accounts/new", data={"__session": token(page.text, "__session"), "name": name,
                                               "account_type": "CASH", "currency": "EGP", "opening_balance": "0",
                                               "opening_date": "2026-09-30"})


DIGITS = re.compile(r'aria-label="Pairing digits"[^>]*>(?:<strong[^>]*>)?(\d{2})<')


NUMBER = re.compile(r'class="(?:pair-number|recovery-value)"[^>]*aria-label="The number on both"[^>]*>(\d{2})<')


def ask_phone(phone, pc, phone_devices, pc_devices, *, phone_name="My phone", pc_name="Office PC", **form):
    """The PC asks to connect: both screens show one number, and the phone waits for its person."""
    phone_devices.identity(phone_name)
    pc_devices.identity(pc_name)
    phone.post("/profiles/devices/pair", data={"csrf": token(phone.get("/profiles/devices").text)})
    form = form or {"address": f"127.0.0.1:{phone_devices.server.port}"}
    page = pc.post("/profiles/connect", data={"csrf": token(pc.get("/profiles/connect").text), **form})
    assert page.url.path == "/profiles/connect/wait", page.text[-1500:]
    for _ in range(100):
        asking = phone.get("/profiles/devices").text
        if NUMBER.search(asking):
            break
        time.sleep(0.05)
    assert NUMBER.search(asking).group(1) == NUMBER.search(page.text).group(1)
    assert f"{pc_name} wants to connect" in asking
    return asking


def answer(phone, pc, asking, yes=True):
    """The person's tap, and where the PC lands."""
    after = phone.post("/profiles/devices/answer", data={"csrf": token(asking), "yes": "yes" if yes else "no",
                                                         "asked": re.search(r'name="asked" value="([0-9a-f]+)"', asking).group(1)})
    for _ in range(100):
        if pc.get("/profiles/connect/state").json()["state"] != "waiting":
            break
        time.sleep(0.05)
    return after, pc.get("/profiles/connect/wait")


def connect(phone, pc, phone_devices, pc_devices, **names):
    after, page = answer(phone, pc, ask_phone(phone, pc, phone_devices, pc_devices, **names))
    assert page.url.path == "/profiles/borrowed", page.text[-1500:]
    return after, page


def test_pair_borrow_edit_hand_back_and_seal_through_the_screens(tmp_path, monkeypatch):
    phone, phone_app, phone_cfg, phone_devices = app_for(tmp_path, "phone", 9871)
    pc, pc_app, pc_cfg, pc_devices = app_for(tmp_path, "pc", 9872)
    with phone, pc:
        phone.get("/__launch", params={"code": phone_cfg.launch_code})
        pc.get("/__launch", params={"code": pc_cfg.launch_code})
        create(phone, "Mohab")
        assert add_account(phone, "Phone wallet").status_code == 200

        # The PC finds the phone by itself, both show one number, and Yes on the phone connects them (3.3): nothing is typed.
        from lightning.sync import nearby
        page = phone.get("/profiles/devices")
        assert "Connect a PC" in page.text and 'name="phone_name"' not in page.text
        assert pc.get("/profiles/connect").text.count('name="endpoint"') == 0  # no phone is pairing yet
        phone_devices.identity("My phone")
        page = phone.post("/profiles/devices/pair", data={"csrf": token(page.text)})
        assert 'data-refresh-seconds="2"' in page.text  # the question shows without a tap
        monkeypatch.setattr(nearby, "NEARBY_PORT", phone_devices.nearby.port)
        page = pc.get("/profiles/connect")
        assert "My phone" in page.text and 'name="code"' not in page.text
        assert pc.get("/profiles/receive").url.path == "/profiles/connect"  # From another device leads here too
        endpoint = re.search(r'name="endpoint" value="([^"]+)"', page.text).group(1)
        assert endpoint == f"127.0.0.1:{phone_devices.server.port}"
        after, page = answer(phone, pc, ask_phone(phone, pc, phone_devices, pc_devices, endpoint=endpoint, phone_name="My phone"))
        assert "Paired with Office PC" in after.text
        assert page.url.path == "/profiles/borrowed" and 'type="password"' in page.text

        # The PC borrows: it edits, the phone reads.
        listing = pc.get("/profiles").text
        assert "Lives on My phone" in listing
        profile_id = re.search(r'name="id" value="([0-9a-f-]{36})"', listing).group(1)
        page = pc.get("/profiles/borrowed", params={"id": profile_id})
        opened = pc.post("/profiles/borrowed", data={"csrf": token(page.text), "id": profile_id,
                                                     "password": PASSWORD})
        assert opened.url.path == "/", opened.text[-1500:]
        assert "Borrowed from My phone" in pc.get("/accounts").text
        assert add_account(pc, "PC wallet").status_code == 200
        accounts = phone.get("/accounts").text
        assert "Lent to Office PC · read only" in accounts and "Phone wallet" in accounts
        refused = add_account(phone, "Not allowed")
        assert refused.status_code == 403

        # Hand back: the phone has the PC's account and writes again.
        page = pc.get("/accounts")
        done = pc.post("/sync/hand-back", data={"__session": token(page.text, "__session")})
        assert "is back on My phone" in done.text, done.text[-1500:]
        accounts = phone.get("/accounts").text
        assert "PC wallet" in accounts and "Lent to" not in accounts
        assert add_account(phone, "After").status_code == 200

        # Borrow again, then the phone goes away: closing the PC keeps the lend sealed here.
        page = pc.get("/profiles/borrowed", params={"id": profile_id})
        pc.post("/profiles/borrowed", data={"csrf": token(page.text), "id": profile_id, "password": PASSWORD})
        assert "After" in pc.get("/accounts").text
        add_account(pc, "Offline edit")
        phone_devices.stop()
        page = pc.get("/accounts")
        sealed = pc.post("/sync/hand-back", data={"__session": token(page.text, "__session")})
        assert "did not answer" in sealed.text
        assert "On this PC, not handed back" in pc.get("/profiles").text
        page = pc.get("/profiles/borrowed", params={"id": profile_id})
        form = {"csrf": token(page.text), "id": profile_id, "duplicate": "pc"}
        assert pc.post("/profiles/borrowed", data={**form, "password": "incorrect"}).status_code == 400
        duplicate = pc.post("/profiles/borrowed", data={**form, "password": PASSWORD})
        assert duplicate.url.path == "/profiles/unlock", duplicate.text[-2000:]
        selected = duplicate.url.params["db"]
        pc.post("/profiles/unlock", data={"csrf": token(duplicate.text), "password": PASSWORD, "db": selected})
        assert "Offline edit" in pc.get("/accounts").text
        assert add_account(pc, "Only in independent copy").status_code == 200
        pc.post("/profiles/lock", data={"csrf": token(pc.get("/profiles").text)})
        page = pc.get("/profiles/borrowed", params={"id": profile_id})
        reopened = pc.post("/profiles/borrowed", data={"csrf": token(page.text), "id": profile_id,
                                                       "password": PASSWORD})
        assert reopened.url.path == "/" and "Offline edit" in pc.get("/accounts").text
        assert "Only in independent copy" not in pc.get("/accounts").text
        manage = pc.get("/profiles")
        assert "Create an independent PC copy" in manage.text
        copied = pc.post("/profiles/borrowed", data={"id": profile_id, "csrf": token(manage.text),
                                                     "password": PASSWORD, "duplicate": "pc"})
        assert "Your PC copy is ready" in copied.text


def test_not_mine_and_an_old_question_connect_nothing(tmp_path):
    phone, phone_app, phone_cfg, phone_devices = app_for(tmp_path, "phone", 9873)
    pc, pc_app, pc_cfg, pc_devices = app_for(tmp_path, "pc", 9874)
    with phone, pc:
        phone.get("/__launch", params={"code": phone_cfg.launch_code})
        pc.get("/__launch", params={"code": pc_cfg.launch_code})
        create(phone, "Mohab")
        asking = ask_phone(phone, pc, phone_devices, pc_devices)
        after, page = answer(phone, pc, asking, yes=False)
        assert page.status_code == 400 and "not its PC" in page.text
        assert "Now open Lightning on the PC" in after.text or "Now open Lightning on the other PC" in after.text
        # A second PC asks: a Yes meant for the first question does not answer this one.
        again = ask_phone(phone, pc, phone_devices, pc_devices)
        old = re.search(r'name="asked" value="([0-9a-f]+)"', asking).group(1)
        phone.post("/profiles/devices/answer", data={"csrf": token(again), "yes": "yes", "asked": old})
        assert pc.get("/profiles/connect/state").json()["state"] == "waiting"
        pc.post("/profiles/connect/stop", data={"csrf": token(pc.get("/profiles/connect/wait").text)})
        for _ in range(100):
            if phone_devices.desk.pending.asking is None:
                break
            time.sleep(0.05)
        assert phone_devices.desk.pending.asking is None and not phone_devices.desk.pending.paired_name
        assert not pc_devices.borrowed()
