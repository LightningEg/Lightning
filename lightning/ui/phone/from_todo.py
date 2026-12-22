"""A job opened from To do ends back on To do (IV-11AP): the row carries ``return_to=/todo``, the page's arrow says To do,
and the save that finishes the job returns there with its message. The job is finished when one of the rows that open that
page has left To do, so a row that covers several things (bank messages, an import) stays open until the last one."""
from __future__ import annotations

import re
from urllib.parse import parse_qs, urlencode, urlsplit

from fastapi import FastAPI, Request
from markupsafe import Markup, escape

TODO = "/todo"
_ARROW = re.compile(r'(<a class="phone-back" href=")[^"]*(".*?<span>).*?(</span>)', re.S)


def back_label(arrow, back: str, word: str):
    """The page's own arrow, pointed at To do when the person came from there."""
    if urlsplit(back).path != TODO:
        return arrow
    return Markup(_ARROW.sub(lambda m: m[1] + str(escape(back)) + m[2] + str(escape(word)) + m[3], str(arrow), count=1))  # not money


def jobs(c, page: str) -> set[tuple[str, str]]:
    """The To do rows that open this page, by what they are about: a count or an address in them may change on the way."""
    from lightning.core.dates import today
    from lightning.ui.phone.screens import todo as screen
    return {(row.kind, row.subject) for row in screen.build(c, today()).rows if urlsplit(row.href).path == page}


def landing(came_from: str, location: str, finished: bool) -> str:
    """Where a save goes: To do when it finished a job opened there, else where the save itself says, with the way back."""
    came, to = urlsplit(came_from), urlsplit(location)
    if to.path == TODO or to.path.startswith("/__") or "popup" in parse_qs(to.query):
        return location
    if came.path != TODO:
        if not finished:
            if to.path in ("/", "/home") or "return_to" in parse_qs(to.query):
                return location
            query = f"{to.query}&" if to.query else ""
            return f"{to.path}?{query}{urlencode({'return_to': TODO})}" + (f"#{to.fragment}" if to.fragment else "")  # not money
    message = parse_qs(to.query).get("msg")
    return TODO + ("?" + urlencode({"msg": message[0]}) if message else "")  # not money


def install(app: FastAPI) -> None:
    from lightning.ui.web import container

    @app.middleware("http")
    async def back_to_todo(request: Request, call_next):
        came_from = request.headers.get("referer", "")
        came = urlsplit(came_from)
        if (request.method != "POST" or not getattr(request.state, "phone", False)
                or came.path != TODO and parse_qs(came.query).get("return_to") != [TODO]):
            return await call_next(request)
        before = jobs(container(request), came.path)
        response = await call_next(request)
        if response.status_code == 303:
            finished = bool(before - jobs(container(request), came.path))  # not money
            response.headers["location"] = landing(came_from, response.headers["location"], finished)
        return response
