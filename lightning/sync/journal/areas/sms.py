"""SMS capture actions. Captured messages are staged as ordinary bank-import batches."""
from datetime import datetime

from .spec import INT, JSON, TEXT, Command, optional, ref

TABLES = ()  # Settings and bank-import rows are owned by their respective areas.


def _encode_read(adapter, values):
    messages = []
    for item in values["messages"]:
        sender, text, received, *extra = item
        when = received if isinstance(received, datetime) else datetime.fromisoformat(received)
        if not adapter.c.sms_imports.can_sync(sender, text, when, inbox=bool(extra)):
            continue
        messages.append([sender, text, received.isoformat() if isinstance(received, datetime) else str(received), *extra])
    return values | {"messages": messages}


def _decode_read(adapter, values):
    messages = []
    for sender, text, received, *extra in values["messages"]:
        messages.append((sender, text, datetime.fromisoformat(received), *extra))
    return values | {"messages": messages}


def _encode_answers(adapter, values):
    """{ending: local account id} -> {ending: account UUID}: row ids differ between devices."""
    return values | {"answers": {str(e): adapter.uid("accounts", int(a)) for e, a in values["answers"].items()}}


def _decode_answers(adapter, values):
    return values | {"answers": {str(e): int(adapter.local("accounts", a)) for e, a in values["answers"].items()}}


COMMANDS = {
    # Assignment updates the portable account-ending map and stages all waiting rows atomically.
    "sms_imports.assign": Command("sms_imports.assign", dict(ending=TEXT, account_id=ref("accounts"))),
    # From SMS answers every waiting ending in one form (IV-3AU): one command, staged together.
    "sms_imports.assign_many": Command("sms_imports.assign_many", dict(answers=JSON),
                                       encode=_encode_answers, decode=_decode_answers),
    # A message entered by hand on the Add sheet is marked read, so the phone's inbox does not offer it again (3AN5).
    "sms_imports.mark_seen": Command("sms_imports.mark_seen", dict(text_fingerprint=TEXT)),
    # NF-7AO2: take back a message that saved itself; its entry is deleted and the row waits on its review again.
    "sms_imports.undo_saved": Command("sms_imports.undo_saved", dict(ref=TEXT)),
    # What From SMS remembers of a message it did not take: amount, day, shop and why, never the message (NF-12AU).
    "sms_imports.note_skipped": Command("sms_imports.note_skipped", dict(items=JSON)),
    # Pasted/shared messages arrive as tuples with a local timestamp; the wire carries an ISO timestamp.
    "sms_imports.read": Command("sms_imports.read", dict(messages=JSON, cursor_ms=optional(INT)),
                                 encode=_encode_read, decode=_decode_read),
}
