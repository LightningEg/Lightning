"""Every phone page opens while the phone's own parts fail (BT-11AE, after Play rejected 1344 for crashing).

The phone app is built as on the phone: the SMS reader, Play billing, the recent-apps switch, the file saver and the
backup folder are the real Python adapters of ``lightning_android.py`` over a Java bridge that throws on every call,
as a refused permission, a missing Play Store or a closed system sheet would. On Mohab's year, every page reached by
a link from Home is opened, Settings and From SMS included: none may answer with a server error, because on the phone
a page that fails is all a reviewer sees.
"""
from __future__ import annotations

import importlib
import re
import sys
from collections import deque
from html import unescape
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import pytest
from fastapi.testclient import TestClient

from lightning.runtime.app import profile_app
from lightning.runtime.devices import Devices
from lightning.runtime.http import Credentials
from test_profile_app import create, token

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 1500  # a safety stop; the crawl ends by itself well before it
SKIP = re.compile(r"^/(__|profiles/(lock|close|switch|delete)|static/|logout)|\.(csv|zip|xlsx|pdf|ics|db|json|png|svg|jpg|webp|woff2?)$")


class Refusing:
    """A Java bridge that throws on every call, the way Chaquopy surfaces a Java exception into Python."""

    def __getattr__(self, name):
        def call(*args, **kwargs):
            raise RuntimeError(f"java.lang.IllegalStateException: {name} refused")
        return call


@pytest.fixture
def phone(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-11-20")
    monkeypatch.syspath_prepend(str(ROOT / "android" / "app" / "src" / "main" / "python"))
    sys.modules.pop("lightning_android", None)
    android = importlib.import_module("lightning_android")
    bridge = Refusing()
    cfg = Credentials("http://127.0.0.1:9868")
    app = profile_app(cfg, tmp_path / "docs", devices=Devices(tmp_path / "app", port=0), phone=True,
                      sms=android.AndroidSms(bridge), recents=android.AndroidRecents(bridge),
                      billing=android.AndroidBilling(bridge),
                      files=android.AndroidFiles(bridge, tmp_path / "outgoing"))
    with TestClient(app, base_url=cfg.origin, headers={"Origin": cfg.origin}, raise_server_exceptions=False) as client:
        client.get("/__launch", params={"code": cfg.launch_code})
        yield client
    sys.modules.pop("lightning_android", None)


def links(origin: str, here: str, text: str):
    for href in re.findall(r'href="([^"#]+)', text):
        target = urljoin(origin + here, unescape(href))
        parts = urlsplit(target)
        if f"{parts.scheme}://{parts.netloc}" != origin:
            continue
        path = parts.path + (f"?{parts.query}" if parts.query else "")
        if not SKIP.search(parts.path):
            yield path


def test_every_phone_page_opens_while_the_phones_parts_refuse(phone):
    client = phone
    page = create(client, setup=True)
    for step in ("account", "salary", "cash", "phone"):
        page = client.post("/start/skip", data={"__session": token(page.text, "__session"), "step": step})
    page = client.get("/")  # IV-11AU: setup ends on Ready, which leads here
    loaded = client.post("/sample/mohab-2026", data={"__session": token(page.text, "__session")})
    assert loaded.status_code == 200, loaded.text[:500]
    origin = "http://127.0.0.1:9868"
    kinds: dict[str, int] = {}
    seen, queue, failed = set(), deque(["/", "/home", "/settings", "/sms", "/money", "/budget", "/plan", "/activity"]), []
    while queue and len(seen) < LIMIT:
        path = queue.popleft()
        kind = re.sub(r"\d+", "N", path.split("?", 1)[0])  # /t/12 and /t/13 are one kind of page
        if path in seen or kinds.get(kind, 0) >= 3:
            continue  # three of each kind, with their query variants, are enough
        seen.add(path)
        kinds[kind] = kinds.get(kind, 0) + 1
        response = client.get(path)
        if response.status_code >= 500:
            failed.append((path, response.status_code, response.text[:300]))
            continue
        if "text/html" in response.headers.get("content-type", ""):
            queue.extend(link for link in links(origin, response.url.path, response.text) if link not in seen)
    assert not failed, failed
    assert len(kinds) > 80, f"only {len(kinds)} kinds of page were reached (about 98 on 2026-12-11): the crawl lost its way"
    assert {"/sms", "/settings"} <= seen
