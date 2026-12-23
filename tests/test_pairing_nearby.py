"""NF-4M: the PC finds a phone with a pairing screen open, so nobody types its address."""
from __future__ import annotations

import json
import socket
import time

from lightning.sync.nearby import NearbyResponder, destinations, find_phones


def test_manual_prefix_uses_own_interface_and_is_empty_when_offline(monkeypatch):
    from lightning.sync import nearby
    monkeypatch.setattr(nearby, '_own_addresses', lambda: ['10.12.34.9'])
    assert nearby.address_prefix() == '10.12.34.'
    monkeypatch.setattr(nearby, '_own_addresses', lambda: [])
    assert nearby.address_prefix() == ''


def responder(state):
    return NearbyResponder(state, host="127.0.0.1", port=0).start()


def test_a_phone_answers_only_while_pairing_is_open():
    state = {"open": None}
    phone = responder(lambda: state["open"])
    try:
        assert find_phones(timeout=0.3, port=phone.port, targets=["127.0.0.1"]) == []
        state["open"] = ("Mohab's phone", 47513, "pair")
        assert find_phones(timeout=0.6, port=phone.port, targets=["127.0.0.1"]) == [
            {"name": "Mohab's phone", "endpoint": "127.0.0.1:47513", "mode": "pair"}]
        state["open"] = ("Mohab's phone", 47513, "move")
        assert find_phones(timeout=0.6, port=phone.port, targets=["127.0.0.1"])[0]["mode"] == "move"
    finally:
        phone.stop()


def test_garbage_and_wrong_answers_are_ignored():
    phone = responder(lambda: ("Phone", 47513, "pair"))
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.settimeout(0.3)
            for wire in (b"\xff" * 2000, b"not json", json.dumps({"type": "lightning-pairing-ask", "nonce": "short"}).encode()):
                probe.sendto(wire, ("127.0.0.1", phone.port))
            try:
                probe.recvfrom(2048)
                answered = True
            except TimeoutError:
                answered = False
        assert not answered
        assert find_phones(timeout=0.6, port=phone.port, targets=["127.0.0.1"])  # still answers a real question
    finally:
        phone.stop()


def test_a_reply_with_a_bad_port_or_mode_is_not_listed():
    phone = responder(lambda: ("Phone", 80, "pair"))
    try:
        assert find_phones(timeout=0.3, port=phone.port, targets=["127.0.0.1"]) == []
    finally:
        phone.stop()


def test_the_question_reaches_every_address_of_up_to_four_networks(monkeypatch):
    from lightning.sync import nearby
    monkeypatch.setattr(nearby, "_own_addresses", lambda: ["192.168.1.7", "10.8.0.2", "172.20.0.1", "192.168.56.1", "10.9.9.9"])
    hosts = destinations()
    assert hosts[0] == "255.255.255.255" and len(hosts) == len(set(hosts)) == 1 + 4 * 254
    assert {"192.168.1.1", "192.168.1.255", "10.8.0.254", "192.168.56.9"} <= set(hosts)
    assert not {"192.168.1.7", "10.9.9.1"} & set(hosts)  # itself, and a fifth network


def test_the_home_wifi_is_searched_before_virtual_adapters(monkeypatch):
    """BT-4O: a PC with WSL, Hyper-V or a VPN has many addresses; the one that reaches the internet goes first."""
    from lightning.sync import nearby
    monkeypatch.setattr(nearby, "_routed_address", lambda towards: ["192.168.1.7"] if towards == "192.0.2.1" else [])
    monkeypatch.setattr(nearby.socket, "getaddrinfo", lambda *a, **k: [
        (0, 0, 0, "", (ip, 0)) for ip in ("172.27.0.1", "10.5.0.1", "192.168.1.7", "127.0.0.1", "169.254.3.3")])
    assert nearby._own_addresses() == ["192.168.1.7", "10.5.0.1", "172.27.0.1"]


def test_a_refused_packet_does_not_end_the_search(monkeypatch):
    """BT-4O: on Windows every computer that answers "nothing listens here" makes the next receive fail with a connection
    reset (WinError 10054). The search used to end at the first one, before any phone could answer."""
    from lightning.sync import nearby
    phone = responder(lambda: ("Mohab's phone", 47513, "pair"))
    real, resets = socket.socket, []

    class WindowsSocket(real):
        def recvfrom(self, *args):
            if self is not phone.socket and len(resets) < 40:
                resets.append(1)
                raise ConnectionResetError(10054, "An existing connection was forcibly closed by the remote host")
            return super().recvfrom(*args)
    monkeypatch.setattr(nearby.socket, "socket", WindowsSocket)
    try:
        found = find_phones(timeout=1.5, port=phone.port, targets=["127.0.0.1"], first=True)
        assert len(resets) == 40 and [item["name"] for item in found] == ["Mohab's phone"]
    finally:
        monkeypatch.undo()
        phone.stop()


def test_a_paired_device_is_found_again_and_only_by_who_knows_it():
    """BT-4O: the Wi-Fi gave the phone a new address. Its PC asks for it by its certificate; nobody else learns it is here."""
    from lightning.sync.nearby import locate
    phone = NearbyResponder(lambda: None, host="127.0.0.1", port=0, me=lambda: (47599, ("ab" * 32,))).start()
    try:
        assert locate("ab" * 32, timeout=1, port=phone.port, targets=["127.0.0.1"]) == "127.0.0.1:47599"
        assert locate("cd" * 32, timeout=0.3, port=phone.port, targets=["127.0.0.1"]) is None
        assert find_phones(timeout=0.3, port=phone.port, targets=["127.0.0.1"]) == []
    finally:
        phone.stop()


def test_the_search_goes_on_so_a_late_phone_appears_by_itself():
    from lightning.sync.nearby import Searcher
    state = {"open": None}
    phone = responder(lambda: state["open"])
    search = Searcher(lambda: find_phones(timeout=0.2, port=phone.port, targets=["127.0.0.1"]))
    try:
        assert search.results() == []
        state["open"] = ("Late phone", 47513, "move")
        until = time.monotonic() + 5
        while not (seen := search.results()) and time.monotonic() < until:
            time.sleep(0.05)
        assert [item["name"] for item in seen] == ["Late phone"]
    finally:
        phone.stop()
