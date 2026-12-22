"""Licences on the phone (IV-11H): the parts the routes list, and Chaquopy, which runs Python inside the Android app."""
from __future__ import annotations

CHAQUOPY = {"name": "Chaquopy", "version": "", "licence": "MIT"}


def present(request, c, context: dict) -> dict:
    return {"licence_rows": sorted([*context["licence_rows"], CHAQUOPY], key=lambda row: row["name"].casefold())}
