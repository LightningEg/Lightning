"""The phone's From SMS is one list of what still needs a person (owner, 2026-12-22): each row opens its own sheet."""
from lightning.core.dates import today
from lightning.sms_imports import READS
from lightning.ui import sms_queue


def present(request, c, context):
    recent = c.sms_imports.saved_recently(today())
    return {"items": sms_queue.items(c), "skipped": sms_queue.skipped(c), "reads": list(READS), "sms_counts": c.sms_imports.review_counts(),
            "saved_count": recent or len(context["saved"]), "saved_recent": bool(recent)}
