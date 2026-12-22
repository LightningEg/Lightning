"""Import on the phone (IV-11AM3): a file still being checked is the card at the top, so the history lists only what was
brought in, undone or discarded, and counts it once."""


def present(request, c, context: dict) -> dict:
    waiting = {row["batch_id"] for row in context["waiting"]}
    rows = [batch for batch in context["batches"] if batch["id"] not in waiting]
    live = [batch["live"] for batch in rows if batch["live"]]
    return {"history": {"rows": rows, "files": len(live), "entries": sum(live)}}  # not money: a count
