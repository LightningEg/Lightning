"""Find the phone that has Pair a PC open, so nobody types an address (NF-4M, owner 2026-11-12).

The PC asks the local network "is a phone pairing?"; a phone answers only while its pairing screen is open, with its
name, its TLS port and what it is waiting for. Nothing secret is in either packet and nothing here is trusted: the
answer only says where to connect. The two digits, proven in the passkey rounds over TLS, decide who pairs.

The question goes to every broadcast address of this PC and also, one packet each, to every address of its /24 networks,
because many phones drop broadcasts while the screen is on another app and Lightning holds no multicast lock.
Answers are accepted from private addresses only; the responder answers at most 64 packets a second.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import socket
import threading
import time
from typing import Callable

NEARBY_PORT = 47515
SEARCH_SECONDS = 1.5
_ASK, _HERE = "lightning-pairing-ask", "lightning-pairing-here"
_WHERE, _THERE = "lightning-device-ask", "lightning-device-here"
MAX_PACKET = 1024
MAX_ANSWER = 4096
MAX_NETWORKS = 4


def _private(host: str) -> bool:
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return (address.is_private or address.is_link_local or address.is_loopback) and not (
        address.is_unspecified or address.is_multicast)


def _routed_address(towards: str) -> list[str]:
    try:  # a UDP connect sends nothing; it only picks the adapter
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect((towards, 9))
            return [probe.getsockname()[0]]
        finally:
            probe.close()
    except OSError:
        return []


def _own_addresses() -> list[str]:
    """This device's private addresses, the likeliest home network first (BT-4O): the adapter that reaches the internet,
    then the usual home ranges. A PC with a VPN, WSL or Hyper-V has several, and sorting them by number used to leave the
    Wi-Fi out of the search."""
    found = _routed_address("192.0.2.1") + _routed_address("192.168.1.1") + _routed_address("10.255.255.255")
    try:
        listed = {info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError:
        listed = set()
    found += sorted(listed, key=lambda a: (not a.startswith("192.168."), not a.startswith("10."), a))
    return [a for a in dict.fromkeys(found) if _private(a) and not a.startswith(("127.", "169.254."))]


def destinations() -> list[str]:
    """Broadcast addresses, then every host of each /24 this device is on (at most `MAX_NETWORKS`)."""
    own = _own_addresses()
    networks = list(dict.fromkeys(ipaddress.ip_network(f"{a}/24", strict=False) for a in own))[:MAX_NETWORKS]
    hosts = ["255.255.255.255"] + [str(n.broadcast_address) for n in networks]
    for network in networks:
        hosts += [str(h) for h in network.hosts() if str(h) not in own]
    return list(dict.fromkeys(hosts))


def address_prefix() -> str:
    """A suggestion for the folded manual form; discovery and trust still use the full address."""
    addresses = _own_addresses()
    return addresses[0].rsplit(".", 1)[0] + "." if addresses else ""


def _parse(wire: bytes) -> dict | None:
    if len(wire) > MAX_PACKET:
        return None
    try:
        data = json.loads(wire.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


class NearbyResponder:
    """On the device that waits. `state()` returns None, or (name, tls_port, mode) while a pairing screen is open.
    `me()` returns (TLS port, what paired devices know it by) and answers only a device that already knows one of those."""

    def __init__(self, state: Callable[[], tuple[str, int, str] | None], *, host: str = "0.0.0.0", port: int = NEARBY_PORT,
                 me: Callable[[], tuple[int, tuple[str, ...]]] | None = None):
        self.state, self.me = state, me
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        if os.name != "nt":  # on Windows this would let two programs share the port and lose each other's packets
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.socket.bind((host, port))
        self.socket.settimeout(1.0)
        self.port = self.socket.getsockname()[1]
        self._stopping = threading.Event()
        self._window, self._packets = 0.0, 0
        self.thread = threading.Thread(target=self._serve, name="lightning-pairing-nearby", daemon=True)

    def start(self) -> "NearbyResponder":
        self.thread.start()
        return self

    def stop(self) -> None:
        self._stopping.set()
        self.socket.close()
        self.thread.join(3)

    def _reply(self, ask: dict, nonce: str) -> dict | None:
        if ask.get("type") == _WHERE and self.me is not None:
            port, secrets_ = self.me()
            if any(ask.get("tag") == device_tag(nonce, secret) for secret in secrets_):
                return dict(type=_THERE, nonce=nonce, port=port)
        if ask.get("type") != _ASK:
            return None
        state = self.state()
        if state is None:
            return None
        name, tls_port, mode = state
        return dict(type=_HERE, nonce=nonce, name=name[:60], port=tls_port, mode=mode)

    def _serve(self) -> None:
        while not self._stopping.is_set():
            try:
                wire, address = self.socket.recvfrom(MAX_PACKET + 1)
            except TimeoutError:
                continue
            except OSError:
                if self._stopping.is_set() or self.socket.fileno() < 0:
                    return
                time.sleep(0.01)  # Windows: an earlier answer reached a closed port; keep listening
                continue
            now = time.monotonic()
            if now - self._window >= 1:
                self._window, self._packets = now, 0
            self._packets += 1
            if self._packets > 64 or not _private(address[0]):
                continue
            ask = _parse(wire)
            nonce = ask.get("nonce") if ask else None
            if not ask or not isinstance(nonce, str) or len(nonce) != 32 or not nonce.isascii():
                continue
            try:
                reply = self._reply(ask, nonce)
            except Exception:  # noqa: BLE001 - a question about pairing never takes the listener down
                reply = None
            if reply is None:
                continue
            try:
                self.socket.sendto(json.dumps(reply).encode("utf-8"), address)
            except OSError:
                continue


def ask_around(ask: bytes, port: int, heard: Callable[[bytes, str], None], *, targets: list[str], timeout: float,
               enough: Callable[[], bool] = lambda: False) -> None:
    """Send `ask` to every target three times within `timeout` (one datagram on a busy Wi-Fi may be lost) and give each
    answer from a private address to `heard`. Ends early once `enough()`.

    On Windows a computer or router that answers "nothing listens here" makes the *next* receive on this socket fail with
    a connection reset. That is news about one address, not the end of the search (BT-4O): the search used to stop there,
    a few milliseconds in, before any phone could answer."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        try:  # room for a refusal from every address as well as the answers
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 19)
        except OSError:
            pass
        sock.bind(("0.0.0.0", 0))
        start = time.monotonic()
        for attempt in range(1, 4):
            for host in targets:
                try:
                    sock.sendto(ask, (host, port))
                except OSError:
                    continue
            until = start + timeout * attempt / 3
            while (left := until - time.monotonic()) > 0:
                sock.settimeout(left)
                try:
                    wire, address = sock.recvfrom(MAX_ANSWER + 1)
                except TimeoutError:
                    break
                except OSError:
                    time.sleep(0.001)
                    continue
                if len(wire) <= MAX_ANSWER and _private(address[0]):
                    heard(wire, address[0])
                if enough():
                    return
    finally:
        sock.close()


def _question(kind: str, **more) -> tuple[str, bytes]:
    nonce = os.urandom(16).hex()
    return nonce, json.dumps(dict(type=kind, nonce=nonce, **more)).encode("utf-8")


def _answered(wire: bytes, kind: str, nonce: str) -> dict | None:
    reply = _parse(wire)
    if (not reply or reply.get("type") != kind or reply.get("nonce") != nonce
            or type(reply.get("port")) is not int or not 1024 <= reply["port"] <= 65535):
        return None
    return reply


def find_phones(*, timeout: float | None = None, port: int | None = None, targets: list[str] | None = None,
                first: bool = False) -> list[dict]:
    """The devices that have a pairing screen open, as dicts with name, endpoint and mode ("pair" or "move").
    `first`: stop at the first answer instead of listening for the whole `timeout`."""
    targets = destinations() if targets is None else targets
    nonce, ask = _question(_ASK)
    found: dict[str, dict] = {}

    def heard(wire: bytes, host: str) -> None:
        reply = _answered(wire, _HERE, nonce)
        if reply is None or reply.get("mode") not in ("pair", "move") or not isinstance(reply.get("name"), str):
            return
        name = " ".join(reply["name"].split())[:60] or "Phone"
        endpoint = f"{host}:{reply['port']}"
        found[endpoint] = dict(name=name, endpoint=endpoint, mode=reply["mode"])

    ask_around(ask, NEARBY_PORT if port is None else port, heard, targets=targets,
               timeout=SEARCH_SECONDS if timeout is None else timeout, enough=lambda: first and bool(found))
    return sorted(found.values(), key=lambda item: (item["name"], item["endpoint"]))[:8]


def device_tag(nonce: str, secret: str) -> str:
    """How a paired device is asked for by name without naming it to the rest of the network."""
    return hashlib.sha256(f"{_WHERE}\n{nonce}\n{secret}".encode("ascii")).hexdigest()


def locate(secret: str, *, timeout: float = 1.2, port: int | None = None, targets: list[str] | None = None) -> str | None:
    """Where a paired device is now ("host:port"), by its saved certificate fingerprint or public key: a home Wi-Fi hands
    out new addresses all the time (BT-4O). Only a hint, like every answer here: the connection checks its certificate."""
    nonce = os.urandom(16).hex()
    ask = json.dumps(dict(type=_WHERE, nonce=nonce, tag=device_tag(nonce, secret))).encode("utf-8")
    found: list[str] = []

    def heard(wire: bytes, host: str) -> None:
        reply = _answered(wire, _THERE, nonce)
        if reply is not None:
            found.append(f"{host}:{reply['port']}")

    ask_around(ask, NEARBY_PORT if port is None else port, heard, timeout=timeout,
               targets=destinations() if targets is None else targets, enough=lambda: bool(found))
    return found[0] if found else None


class Searcher:
    """Keeps looking while a find screen is open, off the app's request lock: each look at `results` returns at once and
    keeps the search going a few seconds more, so a phone that opens its screen late still appears by itself."""

    LINGER = 6.0      # seconds the search goes on after the last look
    FORGET = 5.0      # seconds a device stays listed after its last answer

    def __init__(self, *searches: Callable[[], list[dict]]):
        self.searches = searches
        self._seen: dict[tuple, tuple[float, dict]] = {}
        self._looked = 0.0
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def results(self) -> list[dict]:
        now = time.monotonic()
        with self._lock:
            self._looked = now
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="lightning-nearby-search", daemon=True)
                self._thread.start()
            return sorted((item for at, item in self._seen.values() if now - at < self.FORGET),
                          key=lambda item: (item["name"], str(item.get("endpoint", ""))))

    def _run(self) -> None:
        while True:
            with self._lock:
                if time.monotonic() - self._looked > self.LINGER:
                    self._thread = None
                    self._seen.clear()
                    return
            for search in self.searches:
                try:
                    items = search()
                except Exception:  # noqa: BLE001 - no network now: look again in a moment
                    items = []
                    time.sleep(0.5)
                with self._lock:
                    for item in items:
                        self._seen[(item["mode"], item["endpoint"])] = (time.monotonic(), item)
