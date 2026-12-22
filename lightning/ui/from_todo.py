"""A job opened from To do ends back on To do (IV-11AP): the row carries ``return_to=/todo``, the page's arrow says To do,
and the save that finishes the job returns there with its message. The job is finished when one of the rows that open that
page has left To do, so a row that covers several things (bank messages, an import) stays open until the last one."""
from __future__ import annotations

import re
from urllib.parse import parse_qs, parse_qsl, urlencode, urlsplit

from fastapi import FastAPI, Request
from markupsafe import Markup, escape

TODO = "/todo"
CARDS = "/todo/cards"       # the same rows one at a time (IV-11AR)
_ARROW = re.compile(r'(<a class="phone-back" href=")[^"]*(".*?<span>).*?(</span>)', re.S)


def is_todo(address: str) -> bool:
    return urlsplit(address).path in (TODO, CARDS)


def asked_from(came_from: str) -> str:
    """The To do page a job was opened from: the page itself for a popup or a row's own answer, else the job page's
    ``return_to``; empty when the person did not come from To do."""
    came = urlsplit(came_from)
    if is_todo(came_from):
        kept = [(key, value) for key, value in parse_qsl(came.query) if key in ("i", "s")]
        return came.path + ("?" + urlencode(kept) if kept else "")  # not money: a link
    back = parse_qs(came.query).get("return_to", [""])[0]
    return back if back.startswith("/") and is_todo(back) else ""


def back_label(arrow, back: str, word: str):
    """The page's own arrow, pointed at To do when the person came from there."""
    if not is_todo(back):
        return arrow
    return Markup(_ARROW.sub(lambda m: m[1] + str(escape(back)) + m[2] + str(escape(word)) + m[3], str(arrow), count=1))  # not money


def jobs(c, page: str) -> set[tuple[str, str]]:
    """The To do rows that open this page, by what they are about: a count or an address in them may change on the way."""
    from lightning.core.dates import today
    from lightning.workflows import todo
    return {(row.kind, row.subject) for row in todo.build(c, today()).rows if urlsplit(row.href).path == page}


def landing(home: str, in_place: bool, location: str, finished: bool) -> str:
    """Where a save goes: back to ``home`` (To do or its card) when it finished a job opened there, else where the save
    itself says, with the way back."""
    to = urlsplit(location)
    if is_todo(location) or to.path.startswith("/__") or "popup" in parse_qs(to.query):
        return location
    if not in_place and not finished:
        if to.path in ("/", "/home") or "return_to" in parse_qs(to.query):
            return location
        query = f"{to.query}&" if to.query else ""
        return f"{to.path}?{query}{urlencode({'return_to': home})}" + (f"#{to.fragment}" if to.fragment else "")  # not money
    message = parse_qs(to.query).get("msg")
    return home + (("&" if "?" in home else "?") + urlencode({"msg": message[0]}) if message else "")  # not money


def install(app: FastAPI) -> None:
    from lightning.ui.web import container

    @app.middleware("http")
    async def back_to_todo(request: Request, call_next):
        came_from = request.headers.get("referer", "")
        home = asked_from(came_from) if request.method == "POST" else ""
        if not home:
            return await call_next(request)
        in_place, page = is_todo(came_from), urlsplit(came_from).path
        before = set() if in_place else jobs(container(request), page)
        response = await call_next(request)
        if response.status_code == 303:
            try:
                finished = not in_place and bool(before - jobs(container(request), page))  # not money
            except ValueError:   # the save itself worked; a list that cannot be read now must not turn it into an error
                finished = False
            response.headers["location"] = landing(home, in_place, response.headers["location"], finished)
        return response
