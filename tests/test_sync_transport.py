"""Tasks 09 and 10 over real sockets on this machine: pairing, the pinned TLS link and the whole lend cycle."""
from __future__ import annotations

import json
import socket
import ssl
import threading
import time
import uuid

import pytest

from lightning.runtime.paths import borrowed_profile
from lightning.security.keys import unwrap_key
from lightning.sync.domain import Accepted, Hello, Status
from lightning.sync.identity import load_or_create
from lightning.sync.passkey import normalize_passkey
from lightning.sync.service import LinkDown
from lightning.sync.state import BorrowerState, HomeState, ProtocolError
from lightning.sync.transport import (HomeServer, PairingDesk, TlsLink, join_home, link_to_home, pair, receive_message)

from test_sync_lend import KEY, Pair


class Phone:
    def __init__(self, tmp):
        self.pair = Pair(tmp)  # a phone ledger with its home node (and one in-process PC we ignore here)
        self.identity = load_or_create(tmp / "phone-id", "Mohab's phone")
        self.desk = PairingDesk()
        self.server = HomeServer(self.identity, lambda: [self.pair.home], self.desk, host="127.0.0.1", port=0).start()
        self.endpoint = f"127.0.0.1:{self.server.port}"

    def open_pairing(self):
        return self.desk.open(self.pair.home, home_name="Mohab's phone", profile_name="Mohab")


@pytest.fixture
def phone(tmp_path):
    phone = Phone(tmp_path)
    yield phone
    phone.server.stop()


def pair_with(phone, identity, *, yes=True, shown=None):
    """Pair, with the person comparing the two numbers and tapping on the phone."""
    seen, desk = [], phone.desk

    def person():
        for _ in range(200):
            asking = desk.pending.asking if desk.pending is not None else None
            if asking is not None and seen:
                assert asking.number == seen[0] and asking.name == identity.name
                desk.answer(asking.id, yes)
                return
            time.sleep(0.02)
    tap = threading.Thread(target=person)
    tap.start()
    try:
        return pair(phone.endpoint, identity, on_number=seen.append)
    finally:
        tap.join(5)


def join(phone, tmp_path, name="Office PC"):
    pending = phone.open_pairing()
    pc_id = load_or_create(tmp_path / f"pc-id-{name}", name)
    paired = pair_with(phone, pc_id)
    assert len(paired.digits) == 2 and paired.digits.isdigit()
    assert paired.digits == pending.digits and pending.paired_name == name
    node = join_home(paired, endpoint=phone.endpoint, identity=pc_id, borrowed_profile=borrowed_profile,
                     root=tmp_path / f"pc-data-{name}")
    return node, pc_id


def test_pair_then_lend_edit_and_hand_back_over_tls(phone, tmp_path):
    node, pc_id = join(phone, tmp_path)
    from lightning.runtime.roundtrip import PASSWORD
    key = unwrap_key(json.loads(node.paths.keys_path.read_text()), PASSWORD)
    assert key == KEY  # the PC opens the profile with the same password as the phone
    link = link_to_home(node, pc_id)
    assert link.status(Status(pc_id.device_id)).state == "AT_HOME"
    node.fetch(link, key)
    node.borrow(link, key)
    assert phone.pair.home.model.state is HomeState.LENT and phone.pair.bridge.mode == "reader"
    from lightning.bootstrap import build
    container = build(node.paths.working_path, key=key)
    try:
        account = container.accounts.list()[0]
        food = container.categories.get_by_code("EXP.PERSONAL.FOOD").id
        container.transactions.record_outflow("2026-06-30", account.id, "321", food, counterparty="PC")
    finally:
        container.db.close()
    assert isinstance(node.hand_back(link), Accepted)
    assert node.model.state is BorrowerState.HANDED_BACK and phone.pair.home.model.state is HomeState.AT_HOME
    from test_sync_lend import counterparties
    assert counterparties(phone.pair.live) == ["PC"]


def test_not_mine_shares_nothing_and_three_of_them_close_this_pc(phone, tmp_path):
    pending = phone.open_pairing()
    pc_id = load_or_create(tmp_path / "pc", "Office PC")
    for _ in range(3):
        with pytest.raises(ProtocolError) as refused:
            pair_with(phone, pc_id, yes=False)
        assert refused.value.code == "PAIRING_FAILED" and "Nothing was shared" in str(refused.value)
        assert not pending.busy and pending.asking is None  # the next try may start
    with pytest.raises(ProtocolError) as closed:
        pair(phone.endpoint, pc_id)
    assert "Three tries" in str(closed.value)
    assert pc_id.device_id not in phone.pair.home.model.paired_devices


def test_pairing_happens_once_and_needs_an_unlocked_phone(phone, tmp_path):
    phone.open_pairing()
    phone.pair.bridge.unlocked = False
    with pytest.raises(ProtocolError) as locked:
        pair(phone.endpoint, load_or_create(tmp_path / "a", "A"))
    assert locked.value.code == "UNLOCK_NEEDED"
    phone.pair.bridge.unlocked = True
    pair_with(phone, load_or_create(tmp_path / "b", "B"))
    with pytest.raises(ProtocolError):
        pair(phone.endpoint, load_or_create(tmp_path / "c", "C"))


def test_silence_or_a_pc_that_left_ends_the_question(phone, tmp_path, monkeypatch):
    from lightning.sync import transport
    pending, known = phone.open_pairing(), phone.pair.home.model.paired_devices
    monkeypatch.setattr(transport, "ANSWER_SECONDS", 0.6)
    with pytest.raises(ProtocolError) as silent:
        pair(phone.endpoint, load_or_create(tmp_path / "a", "A"))
    assert "Nobody tapped Yes" in str(silent.value)
    monkeypatch.setattr(transport, "ANSWER_SECONDS", 60)
    numbers = []
    with pytest.raises(ProtocolError):
        pair(phone.endpoint, load_or_create(tmp_path / "b", "B"), on_number=numbers.append, stopped=lambda: bool(numbers))
    for _ in range(100):
        if pending.asking is None:
            break
        time.sleep(0.05)
    assert pending.asking is None and not pending.paired_name
    assert phone.pair.home.model.paired_devices == known


def test_a_device_in_the_middle_cannot_choose_the_number():
    """The PC is bound to its nonce before it sees the phone's, and another certificate gives another number."""
    from queue import Queue
    from lightning.sync.domain import PasskeyReveal
    from lightning.sync.passkey import PasskeyMismatch, compare_initiator, compare_responder

    def run(pc_transcript, phone_transcript, change=lambda message: message):
        to_phone, to_pc, answers = Queue(), Queue(), {}

        def pc():
            answers["pc"] = compare_initiator(lambda m: to_phone.put(change(m)), lambda: to_pc.get(timeout=5), pc_transcript)
        side = threading.Thread(target=pc)
        side.start()
        try:
            answers["phone"] = compare_responder(to_pc.put, lambda: to_phone.get(timeout=5), phone_transcript)
        finally:
            side.join(5)
        return answers["pc"], answers["phone"]

    pc, home = run(b"same", b"same")
    assert pc == home and len(pc[0]) == 2
    with pytest.raises(PasskeyMismatch):  # a nonce chosen after the phone's was seen
        run(b"same", b"same", lambda m: PasskeyReveal(0, "11" * 32) if isinstance(m, PasskeyReveal) else m)
    with pytest.raises(PasskeyMismatch):  # another certificate in between
        run(b"one", b"two")


def test_another_device_at_the_phones_address_is_refused(phone, tmp_path):
    node, pc_id = join(phone, tmp_path)
    impostor = load_or_create(tmp_path / "impostor", "Impostor")
    fake = HomeServer(impostor, lambda: [phone.pair.home], PairingDesk(), host="127.0.0.1", port=0).start()
    try:
        home = node.store.peer(node.model.home_id)
        link = TlsLink(f"127.0.0.1:{fake.port}", home.certificate_sha256, pc_id)
        with pytest.raises(ProtocolError) as refused:
            link.status(Status(pc_id.device_id))
        assert refused.value.code == "UNAUTHORIZED"
    finally:
        fake.stop()


@pytest.mark.parametrize("protected", [False, True], ids=["native-default", "injected-protection"])
def test_unpaired_or_revoked_pc_and_forged_signature_are_refused(phone, tmp_path, protected):
    node, pc_id = join(phone, tmp_path)
    from test_device_credentials import TestProtector
    stranger = load_or_create(tmp_path / "stranger", "Stranger",
                              protector=TestProtector() if protected else None)
    home = node.store.peer(node.model.home_id)
    with pytest.raises(ProtocolError) as unknown:
        TlsLink(phone.endpoint, home.certificate_sha256, stranger).status(Status(stranger.device_id))
    assert unknown.value.code == "UNAUTHORIZED"
    # Lie on the wire while signing with the stranger's intact identity. Changing
    # DeviceIdentity.device_id also changes its OS key binding and fails locally.
    from types import SimpleNamespace
    forged = SimpleNamespace(device_id=pc_id.device_id, sign=stranger.sign)
    with pytest.raises(ProtocolError) as invalid_signature:
        TlsLink(phone.endpoint, home.certificate_sha256, forged).status(Status(pc_id.device_id))
    assert invalid_signature.value.code == "UNAUTHORIZED"
    assert link_to_home(node, pc_id).status(Status(pc_id.device_id)).state == "AT_HOME"
    phone.pair.home.revoke(pc_id.device_id)
    with pytest.raises(ProtocolError):
        link_to_home(node, pc_id).status(Status(pc_id.device_id))


def test_phone_out_of_reach_is_link_down(phone, tmp_path):
    node, pc_id = join(phone, tmp_path)
    phone.server.stop()
    with pytest.raises(LinkDown):
        link_to_home(node, pc_id).status(Status(pc_id.device_id))


def test_oversized_or_garbage_frames_are_refused_without_harm(phone):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    with context.wrap_socket(socket.create_connection(("127.0.0.1", phone.server.port), timeout=5)) as stream:
        assert isinstance(receive_message(stream), Hello)
        stream.sendall((10_000_000).to_bytes(4, "big"))
        answer = receive_message(stream)
    assert answer.code == "BAD_REQUEST"
    assert phone.pair.home.model.state is HomeState.AT_HOME


def test_digits_are_typed_forgivingly():
    assert normalize_passkey(" 0 7 ") == "07" and normalize_passkey("٤٢") == "42" and normalize_passkey("۰۹") == "09"
    for bad in ("7", "123", "ab", "", "4-2x"):
        with pytest.raises(ValueError):
            normalize_passkey(bad)


def test_codes_from_the_wrong_screen_say_which_screen_to_use(phone, tmp_path):
    phone.desk.open_move(lambda message, source: ("", ""), home_name="My phone")
    with pytest.raises(ProtocolError) as refused:
        pair(phone.endpoint, load_or_create(tmp_path / "pc", "Office PC"))
    assert "Move to your phone" in str(refused.value)
