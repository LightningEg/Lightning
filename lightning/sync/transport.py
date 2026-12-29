"""The encrypted local link between a PC and its phone (multiple devices, tasks 09 and 10).

The phone (home) listens on the local network over TLS 1.3 with its device certificate. A PC pins that
certificate's SHA-256 at pairing and refuses any other. Every connection starts with the phone's `Hello`
challenge; a paired PC answers with `Authenticate`, its signature over the challenge and the certificate it
sees, so a relay or a replayed answer fails. Then one request, one answer (plus the ledger bytes after
`Checkpoint` or `ReturnBegin`), and the connection closes.

Pairing is the one request without a signature: both screens show the same number, worked out from the certificate the
PC sees (`identity.transcript`, `passkey`), and the phone answers only after its person tapped Yes; the reply is sealed
with the key both sides then share. Moving a profile types two digits instead, proven bit by bit in passkey-entry
rounds; a failed or broken try gives new digits.

Bounded everywhere: 16 KB per message, the declared file size, 30 s per read, four connections at once.
Nothing about the ledger is logged.
"""
from __future__ import annotations

import hashlib
import secrets
import select
import socket
import ssl
import threading
import time
from dataclasses import dataclass, field
from typing import BinaryIO, Callable, Iterable

from .copies import CHUNK, CopyRejected
from .domain import (MAX_MESSAGE_BYTES, Accepted, Authenticate, BorrowActivated, BorrowCancel, BorrowGrant,
                     BorrowRequest, Cancelled, Checkpoint, Error, Hello, Message, MoveBegin, MoveDone, PairReply,
                     PairRequest, Prefetch,
                     Received, Released, ReleaseHome, ReturnBegin, ReturnStatus, Status, StatusReply, decode_message, encode_message)
from .identity import DEFAULT_PORT, DeviceIdentity, certificate_key, transcript, verify_signature
from .passkey import (COMPARE_MARKER, V2_MARKER, PasskeyMismatch, compare_initiator, compare_responder, new_passkey,
                      normalize_passkey, run_initiator, run_responder, seal)
from .service import HomeNode, LinkDown, copy_stream
from .state import ProtocolError

TIMEOUT = 30
CONNECT_TIMEOUT = 5      # an address that nobody has any more is not worth half a minute (BT-4O)
FIRST_TIMEOUT = 5        # seconds to finish the handshake and say who it is (review S1)
MAX_CONNECTIONS = 16
MAX_PER_ADDRESS = 4      # one device on the Wi-Fi cannot take every slot (review S1)
PAIRING_TOTAL = 20       # failed tries from all devices before pairing closes (review S2)
PAIRING_MINUTES = 10
PAIRING_TRIES = 3
ANSWER_SECONDS = 120     # how long the phone's question waits for Yes or Not mine


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def move_transcript(request: MoveBegin, home_fingerprint: str) -> bytes:
    """A move's proof covers who sends, to which certificate, and exactly which ledger and key file."""
    key_file_hash = hashlib.sha256(request.key_file.encode("utf-8")).hexdigest()
    return transcript(request.pairing_id, home_fingerprint, request.device_id, request.public_key) + (
        f"\n{request.profile_id}\n{request.sha256}\n{request.size}\n{key_file_hash}\n{request.key_id}"
        f"\n{request.ledger_schema}").encode("ascii")


OLD_UNPAIRED = "This PC is not paired with the phone."  # what a home from before BT-4O answers; never reuse the words


def _auth_data(nonce: str, home_fingerprint: str, profile_id: str = "") -> bytes:
    """What a paired PC signs. It names the profile it asks for (BT-4O): one phone can hold several profiles of the
    same PC, and the device alone does not say which. Without a profile it is the first version's answer."""
    if not profile_id:
        return f"lightning-auth-v1\n{nonce}\n{home_fingerprint}".encode("ascii")
    return f"lightning-auth-v2\n{nonce}\n{home_fingerprint}\n{profile_id}".encode("ascii")


def _device_auth(nonce: str, home_fingerprint: str) -> bytes:
    """What a device signs to send a profile to a device it paired with before, about no profile there (NF-4O)."""
    return f"lightning-device-v1\n{nonce}\n{home_fingerprint}".encode("ascii")


def _exact(stream, size: int) -> bytes:
    data = bytearray()
    while len(data) < size:
        block = stream.recv(min(CHUNK, size - len(data)))
        if not block:
            raise ConnectionError("The connection closed early")
        data += block
    return bytes(data)


def send_message(stream, message: Message) -> None:
    data = encode_message(message)
    stream.sendall(len(data).to_bytes(4, "big") + data)


def receive_message(stream) -> Message:
    size = int.from_bytes(_exact(stream, 4), "big")
    if size > MAX_MESSAGE_BYTES:
        raise ProtocolError("BAD_REQUEST", "Message too large")
    return decode_message(_exact(stream, size))


class _SocketFile:
    """A socket read as a file of known length, for copy_stream."""

    def __init__(self, stream):
        self.stream = stream

    def read(self, size: int) -> bytes:
        return self.stream.recv(size)


def _send_file(stream, source: BinaryIO, size: int) -> None:
    left = size
    while left:
        block = source.read(min(CHUNK, left))
        if not block:
            raise ConnectionError("The file is shorter than declared")
        stream.sendall(block)
        left -= len(block)


# ==================================================================== the phone: pairing desk and server

@dataclass
class Asking:
    """The question on the phone: is this the PC in front of you?"""
    name: str
    number: str
    id: str = field(default_factory=lambda: secrets.token_hex(8))  # a tap answers the question it was shown with
    yes: bool = False
    done: threading.Event = field(default_factory=threading.Event)


@dataclass
class PendingPairing:
    node: HomeNode | None      # None while the phone waits for a PC to move a profile here
    code: str                  # the two digits the phone shows; new ones after every failed try
    home_name: str
    profile_name: str
    expires: float
    tries: int = 0             # failed tries from every address
    misses: dict = field(default_factory=dict)  # failed tries per address: three, then that address is refused
    busy: bool = False         # a try is under way (the rounds, or a move's file arriving)
    paired_name: str = ""      # set when a PC paired: what the phone shows
    digits: str = ""
    asking: Asking | None = None  # a PC waits for the person's Yes
    receive: Callable | None = None  # for a move: stores the ledger, returns (home_id, lineage_id)


class PairingDesk:
    """At most one open pairing on the phone, for ten minutes, one try at a time, three failed tries per PC, used once."""

    def __init__(self, on_paired: Callable[[object], None] = lambda peer: None):
        self.pending: PendingPairing | None = None
        self.on_paired = on_paired  # told of every device that proved the digits
        self._lock = threading.Lock()

    def open(self, node: HomeNode, *, home_name: str, profile_name: str) -> PendingPairing:
        with self._lock:
            self.pending = PendingPairing(node, new_passkey(), home_name, profile_name,
                                          time.monotonic() + PAIRING_MINUTES * 60)
            return self.pending

    def open_move(self, receive: Callable, *, home_name: str) -> PendingPairing:
        """Wait for a PC to move one of its profiles here (task 17). `receive(message, source)` keeps it."""
        with self._lock:
            self.pending = PendingPairing(None, new_passkey(), home_name, "",
                                          time.monotonic() + PAIRING_MINUTES * 60, receive=receive)
            return self.pending

    def close(self) -> None:
        with self._lock:
            pending, self.pending = self.pending, None
        if pending is not None and pending.asking is not None:
            pending.asking.done.set()  # the PC that waits hears No at once

    def answer(self, asked: str, yes: bool) -> bool:
        """The person's tap. It counts only for the question it was shown with, never for a later one."""
        with self._lock:
            asking = self.pending.asking if self.pending is not None else None
            if asking is None or asking.done.is_set() or not secrets.compare_digest(asking.id, asked):
                return False
            asking.yes = yes
            asking.done.set()
            return True

    def _ask(self, pending: PendingPairing, name: str, number: str, address: str, waiting: Callable[[], bool]) -> None:
        """Show the question and wait for the person. Anything but their Yes refuses this PC."""
        asking = Asking(name, number)
        with self._lock:
            pending.asking = asking
        until = min(time.monotonic() + ANSWER_SECONDS, pending.expires)
        while not asking.done.wait(0.25) and time.monotonic() < until and waiting():
            pass
        with self._lock:
            answered, yes = asking.done.is_set(), asking.yes and self.pending is pending
            asking.done.set()
            pending.asking = None
            if yes:
                return
            pending.busy = False
            self._wrong(pending, address)
        raise ProtocolError("PAIRING_FAILED", "The phone said this is not its PC. Nothing was shared." if answered else
                            "Nobody tapped Yes on the phone. Try again.")

    def _begin(self, pending: PendingPairing | None, marker: str, address: str = "", *, expected: str = V2_MARKER) -> str:
        """Under the lock: may this PC try now? Returns the digits for this try and marks the desk busy."""
        if marker != expected:
            raise ProtocolError("PAIRING_FAILED", "Update Lightning on this PC to the phone's version, then pair again.")
        if pending is None or pending.paired_name or time.monotonic() >= pending.expires:
            raise ProtocolError("PAIRING_FAILED", "On the phone, open Your PC and tap Connect a PC again.")
        if pending.busy:
            raise ProtocolError("PAIRING_FAILED", "The phone is pairing another device. Try again in a moment.")
        if pending.misses.get(address, 0) >= PAIRING_TRIES:
            raise ProtocolError("PAIRING_FAILED", "Three tries from this PC did not match. On the phone, start again.")
        pending.busy = True
        return pending.code

    def _rounds(self, pending: PendingPairing, passkey: str, data: bytes, send, receive, address: str) -> bytes:
        """The passkey-entry rounds, without the lock. Any failure, a wrong bit or a dropped link, counts as a
        failed try and gives the phone new digits, so nothing a failed try revealed is ever used again."""
        try:
            return run_responder(send, receive, passkey, data)
        except BaseException as error:
            with self._lock:
                pending.busy = False
                self._wrong(pending, address)
            if isinstance(error, PasskeyMismatch):
                raise ProtocolError("PAIRING_FAILED", "Those digits are not the ones on the phone. The phone now "
                                    "shows new digits: type those.") from None
            raise

    def _wrong(self, pending: PendingPairing, address: str) -> None:
        """Failed tries count per address, so another device on the Wi-Fi cannot close the owner's pairing."""
        pending.misses[address] = pending.misses.get(address, 0) + 1
        pending.tries += 1
        pending.code = new_passkey()
        if pending.tries >= PAIRING_TOTAL and self.pending is pending:
            self.pending = None

    def handle_move(self, request: MoveBegin, home_fingerprint: str, source, address: str = "", *,
                    send: Callable = lambda message: None, receive: Callable = lambda: None) -> MoveDone:
        """Prove the digits, keep the ledger, and answer with this phone as its home. The desk is not held while the
        rounds run or the file arrives (review S3)."""
        with self._lock:
            pending = self.pending
            if pending is not None and pending.receive is None:
                raise ProtocolError("PAIRING_FAILED", "The phone is pairing a PC, not waiting for a profile. On the "
                                    "phone, choose Bring a profile from your PC.")
            passkey = self._begin(pending, request.proof, address)
        data = move_transcript(request, home_fingerprint)
        key = self._rounds(pending, passkey, data, send, receive, address)
        try:
            home_id, lineage_id = pending.receive(request, source)
        finally:
            pending.busy = False
        self._tell(request)
        with self._lock:
            pending.paired_name, pending.profile_name, pending.digits = request.device_name, request.profile_name, passkey
            done_data = data + f"\n{home_id}\n{lineage_id}".encode("ascii")
            return MoveDone(request.pairing_id, home_id, pending.home_name, lineage_id, seal(key, "phone-move", done_data))

    def _tell(self, request: PairRequest | MoveBegin) -> None:
        from .control import Peer
        self.on_paired(Peer(request.device_id, request.device_name, request.public_key, "", ""))

    def handle(self, request: PairRequest, home_fingerprint: str, address: str = "", *,
               send: Callable = lambda message: None, receive: Callable = lambda: None,
               waiting: Callable[[], bool] = lambda: True) -> PairReply:
        """Show the number both sides worked out, and answer once the person tapped Yes. `waiting()` says whether the
        PC is still there."""
        from .control import Peer
        with self._lock:
            pending = self.pending
            if pending is not None and pending.node is None:
                raise ProtocolError("PAIRING_FAILED", "The phone is waiting for a profile to move to it, not to pair. "
                                    "On the PC, unlock that profile and choose Profile settings, Move to your phone.")
            if pending is not None and pending.node.bridge.key() is None:
                raise ProtocolError("UNLOCK_NEEDED", "Unlock Lightning on your phone.")
            self._begin(pending, request.proof, address, expected=COMPARE_MARKER)
        data = transcript(request.pairing_id, home_fingerprint, request.device_id, request.public_key)
        data += b"\n" + _digest(request.device_name).encode("ascii")  # the name on the phone's question is the PC's own
        try:
            number, key = compare_responder(send, receive, data)
        except BaseException as error:
            with self._lock:
                pending.busy = False
                self._wrong(pending, address)
            if isinstance(error, PasskeyMismatch):
                raise ProtocolError("PAIRING_FAILED", "The connection was changed on the way. Try again.") from None
            raise
        self._ask(pending, request.device_name, number, address, waiting)
        with self._lock:
            pending.busy = False
            if self.pending is not pending or pending.paired_name:
                raise ProtocolError("PAIRING_FAILED", "On the phone, open Your PC and tap Connect a PC again.")
            node = pending.node
            if node.bridge.key() is None:
                raise ProtocolError("UNLOCK_NEEDED", "Unlock Lightning on your phone.")
            node.pair(Peer(request.device_id, request.device_name, request.public_key, "", ""))
            self._tell(request)
            home = node.model
            pending.paired_name, pending.digits = request.device_name, number
            key_file = (node.live.parent / "keys.json").read_text(encoding="utf-8")
            reply_data = data + f"\n{home.profile_id}\n{_digest(key_file)}".encode("ascii")
            return PairReply(request.pairing_id, home.profile_id, pending.profile_name, home.home_id,
                             pending.home_name, home.lineage_id, key_file, home.compatibility.key_id,
                             seal(key, "phone", reply_data))


class HomeServer:
    """Listens for paired PCs. `nodes` lists the home nodes this phone serves (one per profile)."""

    def __init__(self, identity: DeviceIdentity, nodes: Callable[[], Iterable[HomeNode]], desk: PairingDesk, *,
                 host: str = "0.0.0.0", port: int = DEFAULT_PORT,
                 on_authenticated: Callable[[HomeNode], None] | None = None,
                 arriving: Callable[[HomeNode], bool] = lambda node: False,
                 known: Callable[[str], str] = lambda device_id: "",
                 receive_known: Callable | None = None,
                 on_released: Callable[[HomeNode, ReleaseHome, str], None] = lambda node, message, address: None):
        self.identity, self.nodes, self.desk = identity, nodes, desk
        self.known, self.receive_known, self.on_released = known, receive_known, on_released
        self.on_authenticated, self.arriving = on_authenticated, arriving
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.minimum_version = ssl.TLSVersion.TLSv1_3
        identity.load_cert_chain(self.context)
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            self.listener.bind((host, port))
            self.listener.listen(8)
        except OSError:
            self.listener.close()
            raise
        self.port = self.listener.getsockname()[1]
        self._slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
        self._per_address: dict[str, int] = {}
        self._count_lock = threading.Lock()
        self._stopping = threading.Event()
        self.thread = threading.Thread(target=self._serve, name="lightning-sync-listener", daemon=True)

    def start(self) -> "HomeServer":
        self.thread.start()
        return self

    def stop(self) -> None:
        self._stopping.set()
        try:
            self.listener.shutdown(socket.SHUT_RDWR)  # wakes accept() on Linux and Android
        except OSError:
            pass
        self.listener.close()
        self.thread.join(5)

    def _serve(self) -> None:
        self.listener.settimeout(1.0)  # also notice stop() where shutdown does not wake accept()
        while not self._stopping.is_set():
            try:
                raw, peer_address = self.listener.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            address = str(peer_address[0])
            with self._count_lock:
                crowded = self._per_address.get(address, 0) >= MAX_PER_ADDRESS
                if not crowded:
                    self._per_address[address] = self._per_address.get(address, 0) + 1
            if crowded:
                raw.close()
                continue
            if not self._slots.acquire(blocking=False):
                self._leave(address)
                raw.close()  # busy: the PC retries
                continue
            threading.Thread(target=self._connection, args=(raw, address), name="lightning-sync-peer",
                             daemon=True).start()

    def _leave(self, address: str) -> None:
        with self._count_lock:
            left = self._per_address.get(address, 1) - 1
            if left > 0:
                self._per_address[address] = left
            else:
                self._per_address.pop(address, None)

    def _paired_nodes(self, device_id: str) -> list[HomeNode]:
        found = []
        for node in self.nodes():
            try:
                peer = node.store.peer(device_id)
                if peer is not None and not peer.revoked and device_id in node.model.paired_devices:
                    found.append(node)
            except Exception:  # noqa: BLE001 - one damaged record must not cut off the other profiles (review M9)
                continue
        return found

    def _node_for(self, device_id: str) -> HomeNode | None:
        """For a PC from before BT-4O, which does not say which profile it asks for. A profile still arriving by a
        move counts only when it is the PC's only one here: the PC that moved it confirms it by connecting (review H3)."""
        found = self._paired_nodes(device_id)
        settled = [node for node in found if not self.arriving(node)]
        return (settled or found or [None])[0]

    def _authenticated(self, first: Authenticate, nonce: str) -> HomeNode | None:
        """The profile this PC proved it is paired with: the one its signature names, else the first version's rule.
        The same profile can be here twice after it moved here again; the one still arriving is the one the PC means."""
        def signed(node: HomeNode, profile_id: str = "") -> bool:
            peer = node.store.peer(first.device_id)
            return peer is not None and not peer.revoked and verify_signature(
                peer.public_key, _auth_data(nonce, self.identity.fingerprint, profile_id), first.signature)
        named = [node for node in self._paired_nodes(first.device_id) if signed(node, node.profile_id)]
        if named:
            return next((node for node in named if self.arriving(node)), named[0])
        node = self._node_for(first.device_id)
        return node if node is not None and signed(node) else None

    def _connection(self, raw: socket.socket, address: str = "") -> None:
        try:
            raw.settimeout(FIRST_TIMEOUT)  # a silent client lets its slot go quickly (review S1)
            with self.context.wrap_socket(raw, server_side=True) as stream:
                try:
                    self._exchange(stream, address)
                except ProtocolError as refused:
                    self._refuse(stream, Error(refused.code, str(refused)[:300]))
                except CopyRejected as rejected:
                    self._refuse(stream, Error("NEEDS_REPAIR", str(rejected)[:300]))
                except (ValueError, KeyError):
                    self._refuse(stream, Error("BAD_REQUEST", "The request was not understood."))
        except (OSError, ssl.SSLError, ConnectionError):
            pass  # the PC sees LinkDown and retries
        finally:
            raw.close()
            self._slots.release()
            self._leave(address)

    @staticmethod
    def _refuse(stream, error: Error) -> None:
        """Answer, then read what the PC is still sending before closing: closing with unread data resets
        the connection, and the PC would see "dropped" instead of the reason (seen on Windows)."""
        send_message(stream, error)
        stream.settimeout(2)
        deadline = time.monotonic() + 10
        try:
            while time.monotonic() < deadline and stream.recv(CHUNK):
                pass
        except (OSError, ssl.SSLError):
            pass

    def _exchange(self, stream, address: str = "") -> None:
        nonce = secrets.token_hex(32)
        send_message(stream, Hello(nonce))
        first = receive_message(stream)
        stream.settimeout(TIMEOUT)
        rounds = dict(send=lambda message: send_message(stream, message), receive=lambda: receive_message(stream))
        if isinstance(first, PairRequest):
            send_message(stream, self.desk.handle(first, self.identity.fingerprint, address, **rounds,
                                                  waiting=lambda: _silent(stream)))
            return
        if isinstance(first, MoveBegin):
            send_message(stream, self.desk.handle_move(first, self.identity.fingerprint, _SocketFile(stream),
                                                       address, **rounds))
            return
        if not isinstance(first, Authenticate):
            raise ProtocolError("UNAUTHORIZED", "Pair this PC first.")
        key = self.known(first.device_id)
        if key and self.receive_known is not None and verify_signature(
                key, _device_auth(nonce, self.identity.fingerprint), first.signature):
            self._receive_from_known(stream, first.device_id, key)
            return
        node = self._authenticated(first, nonce)
        if node is None:
            raise ProtocolError("UNAUTHORIZED", "This device is not paired with that profile any more.")
        device = first.device_id
        if self.on_authenticated is not None:
            self.on_authenticated(node)
        request = receive_message(stream)
        if isinstance(request, ReleaseHome):
            done = node.release(request, peer=device)
            self.on_released(node, request, address)
            send_message(stream, done)
            return
        node._require_home()
        if isinstance(request, Status):
            send_message(stream, node.status(request, peer=device))
        elif isinstance(request, Prefetch):
            header, path = node.prefetch(request, peer=device)
            with open(path, "rb") as source:
                send_message(stream, header)
                _send_file(stream, source, header.size)
        elif isinstance(request, BorrowRequest):
            send_message(stream, node.borrow(request, peer=device))
        elif isinstance(request, BorrowActivated):
            send_message(stream, node.activate(request, peer=device))
        elif isinstance(request, BorrowCancel):
            send_message(stream, node.cancel(request, peer=device))
        elif isinstance(request, ReturnBegin):
            send_message(stream, node.receive_return(request, _SocketFile(stream), peer=device))
        elif isinstance(request, ReturnStatus):
            send_message(stream, node.return_status(request, peer=device))
        else:
            raise ProtocolError("BAD_REQUEST", "Unexpected request")


    def _receive_from_known(self, stream, device_id: str, key: str) -> None:
        """A device this one paired with before sends a profile here, no digits needed: its signature stands for them."""
        request = receive_message(stream)
        if not isinstance(request, MoveBegin):
            raise ProtocolError("BAD_REQUEST", "Unexpected request")
        if (request.device_id, request.public_key) != (device_id, key):
            raise ProtocolError("UNAUTHORIZED", "Pair these devices first.")
        home_id, lineage_id = self.receive_known(request, _SocketFile(stream))
        data = move_transcript(request, self.identity.fingerprint)
        send_message(stream, MoveDone(request.pairing_id, home_id, self.identity.name, lineage_id,
                                      _known_proof(data, home_id, lineage_id)))


def _silent(stream) -> bool:
    """The PC says nothing while the phone asks: anything to read is its goodbye."""
    try:
        return not stream.pending() and not select.select([stream], [], [], 0)[0]
    except (OSError, ValueError):
        return False


def _known_proof(data: bytes, home_id: str, lineage_id: str) -> str:
    """Between paired devices the pinned certificate already proves who answers; this only ties the answer to the request."""
    return hashlib.sha256(data + f"\n{home_id}\n{lineage_id}".encode("ascii")).hexdigest()


# ==================================================================== the PC: link and pairing

def _client_context() -> ssl.SSLContext:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE  # trust comes from the pinned fingerprint, checked below
    return context


def _split(endpoint: str) -> tuple[str, int]:
    host, _, port = endpoint.strip().rpartition(":")
    if not host:
        host, port = endpoint.strip(), str(DEFAULT_PORT)
    if not port.isdecimal() or not 0 < int(port) < 65536 or not host or len(host) > 253:
        raise ValueError("Type the phone's address as shown, like 192.168.1.20:47513.")
    return host.strip("[]"), int(port)


def _open(endpoint: str, timeout: float = TIMEOUT):
    host, port = _split(endpoint)
    try:
        raw = socket.create_connection((host, port), timeout=min(timeout, CONNECT_TIMEOUT))
        raw.settimeout(timeout)
    except OSError as exc:
        raise LinkDown("The phone did not answer. Open Lightning on it, on the same Wi-Fi.") from exc
    try:
        stream = _client_context().wrap_socket(raw)
    except (OSError, ssl.SSLError) as exc:
        raw.close()
        raise LinkDown("The phone did not answer securely.") from exc
    return stream


def _answer(stream, expected: type) -> Message:
    reply = receive_message(stream)
    if isinstance(reply, Error):
        raise ProtocolError(reply.code, reply.message)
    if not isinstance(reply, expected):
        raise ProtocolError("BAD_REQUEST", "The phone gave an unexpected answer.")
    return reply


@dataclass(frozen=True)
class Paired:
    reply: PairReply
    fingerprint: str
    digits: str
    public_key: str = ""


def _passkey_rounds(stream, passkey: str, data: bytes) -> bytes:
    """The PC's side of the rounds; the phone's refusal (an Error) reads as itself."""
    def receive():
        message = receive_message(stream)
        if isinstance(message, Error):
            raise ProtocolError(message.code, message.message)
        return message
    try:
        return run_initiator(lambda message: send_message(stream, message), receive, passkey, data)
    except PasskeyMismatch:
        raise ProtocolError("PAIRING_FAILED", "Those digits are not the ones on the phone. The phone now shows new "
                            "digits: type those.") from None


def pair(endpoint: str, identity: DeviceIdentity, *, on_number: Callable[[str], None] = lambda number: None,
         stopped: Callable[[], bool] = lambda: False) -> Paired:
    """Pair this PC with the phone at `endpoint`. `on_number` gets the number to show beside the phone's; this returns
    once the person tapped Yes there. `stopped()` gives up the wait."""
    import uuid
    stream = _open(endpoint)
    try:
        certificate = stream.getpeercert(binary_form=True)
        fingerprint = hashlib.sha256(certificate).hexdigest()
        _answer(stream, Hello)
        pairing_id = str(uuid.uuid4())
        data = transcript(pairing_id, fingerprint, identity.device_id, identity.public_key)
        data += b"\n" + _digest(identity.name).encode("ascii")
        send_message(stream, PairRequest(pairing_id, identity.device_id, identity.name, identity.public_key, COMPARE_MARKER))

        def receive():
            message = receive_message(stream)
            if isinstance(message, Error):
                raise ProtocolError(message.code, message.message)
            return message
        try:
            number, key = compare_initiator(lambda message: send_message(stream, message), receive, data)
        except PasskeyMismatch:
            raise ProtocolError("PAIRING_FAILED", "The phone gave an unexpected answer.") from None
        on_number(number)
        until = time.monotonic() + ANSWER_SECONDS + 10
        while not stream.pending() and not select.select([stream], [], [], 0.25)[0]:
            if stopped():
                raise ProtocolError("PAIRING_FAILED", "Stopped. Nothing was shared.")
            if time.monotonic() >= until:
                raise LinkDown("The phone did not answer. Try again.")
        reply = _answer(stream, PairReply)
    except (OSError, ConnectionError) as exc:
        raise LinkDown("The connection to the phone dropped. Try again.") from exc
    finally:
        stream.close()
    reply_data = data + f"\n{reply.profile_id}\n{_digest(reply.key_file)}".encode("ascii")
    if reply.pairing_id != pairing_id or not secrets.compare_digest(seal(key, "phone", reply_data), reply.proof):
        raise ProtocolError("PAIRING_FAILED", "The device that answered is not the phone showing this number.")
    return Paired(reply, fingerprint, number, certificate_key(certificate))


@dataclass(frozen=True)
class Moved:
    done: MoveDone
    fingerprint: str
    digits: str
    public_key: str = ""


def move_profile(endpoint: str, code: str, identity: DeviceIdentity, *, profile_id: str, profile_name: str,
                 key_file: str, key_id: str, ledger_schema: int, ledger: str,
                 trusts: Callable[[str, str], bool] | None = None) -> Moved:
    """Send this PC's profile to the phone showing the two digits `code`. `ledger` is the closed encrypted database
    file. It is sent only after the rounds proved the phone holds the same digits for this certificate and file.

    With `trusts` (certificate fingerprint, public key) the other device was paired before: no digits, this device
    signs instead, and nothing is sent to a certificate `trusts` does not know."""
    import os
    import uuid
    from .copies import sha256_file
    code = normalize_passkey(code) if trusts is None else ""
    size, digest = os.path.getsize(ledger), sha256_file(ledger)
    stream = _open(endpoint)
    try:
        certificate = stream.getpeercert(binary_form=True)
        fingerprint, public_key = hashlib.sha256(certificate).hexdigest(), certificate_key(certificate)
        if trusts is not None and not trusts(fingerprint, public_key):
            raise LinkDown("Another device answered at that address. Nothing moved.")
        hello = _answer(stream, Hello)
        request = MoveBegin(str(uuid.uuid4()), identity.device_id, identity.name, identity.public_key, profile_id,
                            profile_name, key_file, key_id, ledger_schema, digest, size, V2_MARKER)
        data = move_transcript(request, fingerprint)
        if trusts is not None:
            send_message(stream, Authenticate(identity.device_id, identity.sign(_device_auth(hello.nonce, fingerprint))))
        send_message(stream, request)
        key = _passkey_rounds(stream, code, data) if trusts is None else b""
        with open(ledger, "rb") as source:
            _send_file(stream, source, size)
        done = _answer(stream, MoveDone)
    except (OSError, ConnectionError) as exc:
        raise LinkDown("The connection to the phone dropped. Nothing moved; try again.") from exc
    finally:
        stream.close()
    done_data = data + f"\n{done.home_id}\n{done.lineage_id}".encode("ascii")
    expected = (seal(key, "phone-move", done_data) if trusts is None else _known_proof(data, done.home_id, done.lineage_id))
    if done.pairing_id != request.pairing_id or not secrets.compare_digest(expected, done.proof):
        raise ProtocolError("PAIRING_FAILED", "The device that answered is not the phone showing these digits.")
    return Moved(done, fingerprint, code, public_key)


class TlsLink:
    """A paired PC's `Link` to its phone for one profile, pinned to the phone's certificate."""

    def __init__(self, endpoint: str, fingerprint: str, identity: DeviceIdentity, profile_id: str = ""):
        self.endpoint, self.fingerprint, self.identity = endpoint, fingerprint, identity
        self.profile_id = profile_id
        self.relocate: Callable[[], str | None] | None = None  # finds the device again when its address changed
        self.timeout = TIMEOUT

    def _request(self, message: Message, expected: type | tuple, *, upload: tuple[BinaryIO, int] | None = None,
                 download: BinaryIO | None = None) -> Message:
        start = upload[0].tell() if upload is not None else 0
        try:
            return self._ask(message, expected, self.profile_id, upload=upload, download=download)
        except ProtocolError as refused:
            if not self.profile_id or refused.code != "UNAUTHORIZED" or str(refused) != OLD_UNPAIRED:
                raise
        # An older phone does not know the profile's name in the signature. It answers for the first profile this PC
        # is paired with, so ask which one that is before anything else goes to it.
        seen = self._ask(Status(self.identity.device_id), StatusReply, "")
        if seen.profile_id != self.profile_id:
            raise ProtocolError("INCOMPATIBLE", "Update Lightning on the other device: its version can share only one "
                                "profile with this one.")
        if isinstance(message, Status):
            return seen
        if upload is not None:
            upload[0].seek(start)
        return self._ask(message, expected, "", upload=upload, download=download)

    def _connect(self):
        """Open the saved address; when the home is not there (a new address from the Wi-Fi, or another device on the
        old one), look for it once by its certificate (BT-4O)."""
        def is_home(stream) -> bool:
            return secrets.compare_digest(hashlib.sha256(stream.getpeercert(binary_form=True)).hexdigest(),
                                          self.fingerprint)
        failure, stream = None, None
        try:
            stream = _open(self.endpoint, self.timeout)
            if self.relocate is None or is_home(stream):
                return stream
        except LinkDown as exc:
            failure = exc
        found = self.relocate() if self.relocate is not None else None
        if found and found != self.endpoint:
            if stream is not None:
                stream.close()
            self.endpoint = found
            return _open(found, self.timeout)
        if failure is not None:
            raise failure
        return stream

    def _ask(self, message: Message, expected: type | tuple, profile_id: str, *,
             upload: tuple[BinaryIO, int] | None = None, download: BinaryIO | None = None) -> Message:
        stream = self._connect()
        try:
            seen = hashlib.sha256(stream.getpeercert(binary_form=True)).hexdigest()
            if not secrets.compare_digest(seen, self.fingerprint):
                raise ProtocolError("UNAUTHORIZED", "Another device answered at the phone's address.")
            hello = _answer(stream, Hello)
            send_message(stream, Authenticate(self.identity.device_id,
                                              self.identity.sign(_auth_data(hello.nonce, seen, profile_id))))
            send_message(stream, message)
            if upload is not None:
                _send_file(stream, *upload)
            reply = _answer(stream, expected)
            if download is not None:
                copy_stream(_SocketFile(stream), download, reply.size)
            return reply
        except (OSError, ConnectionError) as exc:
            raise LinkDown("The connection to the phone dropped. It will try again.") from exc
        finally:
            stream.close()

    def status(self, message: Status) -> StatusReply:
        return self._request(message, StatusReply)

    def prefetch(self, message: Prefetch, sink: BinaryIO) -> Checkpoint:
        return self._request(message, Checkpoint, download=sink)

    def borrow(self, request: BorrowRequest) -> BorrowGrant:
        return self._request(request, BorrowGrant)

    def activate(self, message: BorrowActivated) -> BorrowGrant:
        return self._request(message, BorrowGrant)

    def cancel(self, message: BorrowCancel) -> Cancelled:
        return self._request(message, Cancelled)

    def send_return(self, begin: ReturnBegin, source: BinaryIO) -> Received | Accepted:
        return self._request(begin, (Received, Accepted), upload=(source, begin.candidate_size))

    def return_status(self, message: ReturnStatus) -> Received | Accepted:
        return self._request(message, (Received, Accepted))

    def release(self, message: ReleaseHome) -> Released:
        return self._request(message, Released)

    def home_key(self) -> str:
        """The home's public key, read from its pinned certificate."""
        stream = self._connect()
        try:
            certificate = stream.getpeercert(binary_form=True)
        finally:
            stream.close()
        if hashlib.sha256(certificate).hexdigest() != self.fingerprint:
            raise ProtocolError("UNAUTHORIZED", "Another device answered at the phone's address.")
        return certificate_key(certificate)


__all__ = ["HomeServer", "Moved", "PairingDesk", "Paired", "TlsLink", "move_profile", "pair"]


# ==================================================================== the PC: keeping a pairing

def join_home(paired: Paired, *, endpoint: str, identity: DeviceIdentity, borrowed_profile, root=None):
    """Keep a new pairing on this PC: the borrowed profile's folder, the profile's key file (opened with the same
    password as on the phone), the phone's pinned certificate and address, and a borrower record. Returns its
    BorrowerNode. ``borrowed_profile`` is ``lightning.runtime.paths.borrowed_profile``, passed in because sync
    sits below runtime (9K)."""
    import json
    from lightning.security.keys import validate_key_file
    from .control import ControlStore, Peer
    from .service import BorrowerNode
    from .state import BorrowerModel

    reply = paired.reply
    try:
        validate_key_file(json.loads(reply.key_file))
    except (TypeError, ValueError) as exc:
        raise ProtocolError("PAIRING_FAILED", "The phone sent a damaged key file. Try again.") from exc
    paths = borrowed_profile(reply.profile_id, root=root)
    paths.prepare()
    slot = paths.keys_path.with_suffix(".part")
    slot.write_text(reply.key_file, encoding="utf-8")
    slot.replace(paths.keys_path)
    (paths.data_dir / "profile.json").write_text(json.dumps({"name": reply.profile_name}), encoding="utf-8")
    store = ControlStore(paths.data_dir)
    if store.role() is None:  # `Devices.follow` has set aside a record of an earlier home (BT-4O)
        store.create(BorrowerModel(profile_id=reply.profile_id, home_id=reply.home_id, lineage_id=reply.lineage_id,
                                   device_id=identity.device_id))
    store.save_peer(Peer(reply.home_id, reply.home_name, "", endpoint, paired.fingerprint))
    return BorrowerNode(paths)


def link_to_home(node, identity: DeviceIdentity) -> TlsLink:
    """The pinned link to the phone this borrowed profile belongs to."""
    model = node.model
    home = node.store.peer(model.home_id)
    if home is None or home.revoked:
        raise ProtocolError("UNAUTHORIZED", "Pair this PC with the phone again.")
    return TlsLink(home.endpoint, home.certificate_sha256, identity, model.profile_id)
