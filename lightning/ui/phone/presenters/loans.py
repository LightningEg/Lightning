"""Loans on the phone: the page leads with What you owe, the figure Money opened it from, and its parts."""
from lightning.core.dates import today
from lightning.ui.phone.screens.money import owe_page


def present(request, c, context: dict) -> dict:
    return {"owe": owe_page(c, today())}
