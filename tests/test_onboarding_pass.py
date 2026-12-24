"""r62 (owner, 2026-12-05), IV-11AD and IV-11AU (owner, 2026-12-23): onboarding on the PC sails down the Nile. No profile
yet opens the river at night with one promise, Get started and Skip to setup; the three ways in come next. The profile is
made in three short steps, name, password (the suggested words are one switch) and security question. The recovery key
has Copy and Print and no file path. After it comes the morning with your name, then the first home, which greets you by
name over the scene, with the three steps to your first answer and the account kinds as tiles."""
from __future__ import annotations

import re

from fastapi.testclient import TestClient

from lightning.runtime.app import profile_app
from lightning.runtime.http import Credentials

PASSWORD = "a correct long passphrase"


def _start(tmp_path):
    cfg = Credentials("http://127.0.0.1:9876")
    browser = TestClient(profile_app(cfg, tmp_path / "Documents" / "Lightning"), base_url=cfg.origin, headers={"Origin": cfg.origin})
    browser.get("/__launch", params={"code": cfg.launch_code})
    return browser


def _csrf(text):
    return re.search(r'name="csrf" value="([^"]+)"', text).group(1)


def test_no_profile_yet_is_the_river_and_then_three_ways_in(tmp_path):
    with _start(tmp_path) as browser:
        html = browser.get("/profiles").text
        assert 'data-stop="hello"' in html and 'href="/profiles/tour"' in html and 'href="/profiles?begin=1"' in html
        assert "Everything stays on this computer." in html and "Your profiles" not in html  # no empty list to read past
        html = browser.get("/profiles?begin=1").text
        doors = re.findall(r'<a class="nile-door[^"]*" href="([^"]+)">.*?<span>([^<]+)</span>', html, re.S)
        assert doors == [("/profiles/new", "Start fresh"), ("/profiles/open-file", "Open a saved copy"),
                         ("/profiles/connect", "Bring it from my phone")]
        assert 'name="root"' in html and 'name="db"' in html   # another folder, or a database file
        assert 'data-stop="start"' in browser.get("/profiles?root=" + str(tmp_path)).text  # a folder with nothing in it


def test_the_tour_on_the_pc_goes_on_to_the_three_ways_in(tmp_path):
    with _start(tmp_path) as browser:
        assert 'href="/profiles?begin=1"' in browser.get("/profiles/tour?card=5").text
        assert "drop in a statement" in browser.get("/profiles/tour?card=2").text   # a PC reads no bank texts


def test_the_profile_is_three_short_steps_with_the_password_as_a_switch(tmp_path):
    with _start(tmp_path) as browser:
        html = browser.get("/profiles/new").text
        assert re.findall(r'data-step="(\w+)"', html) == ["name", "pass", "ask"]
        assert re.search(r'name="use_suggestion" value="yes" data-use-suggestion>.*?<b class="suggestion-words" dir="ltr">\w+ \w+ \w+ \w+</b>', html)
        form = html[html.index("<form method=\"post\" action=\"/profiles/new\""):]
        assert form[:form.index("</form>")].count('type="submit"') == 1  # posted once; Continue only moves between steps


def test_the_recovery_key_shows_no_file_path(tmp_path):
    with _start(tmp_path) as browser:
        csrf = _csrf(browser.get("/profiles/new").text)
        html = browser.post("/profiles/new", data={"csrf": csrf, "name": "Mohab", "currency": "EGP", "password": PASSWORD,
                                                   "confirm": PASSWORD, "question": "First school?", "answer": "Dummy"}).text
        assert re.search(r'<div class="nile-key" id="recovery-text" aria-label="Recovery key">\d{4}-\d{4}-\d{4}</div>', html)
        assert "data-copy-key" in html and "data-print-key" in html
        assert "Will create" not in html and ".db" not in html and "Back to profiles" not in html


def test_the_first_home_greets_you_with_three_steps_and_tiles(tmp_path):
    with _start(tmp_path) as browser:
        csrf = _csrf(browser.get("/profiles/new").text)
        page = browser.post("/profiles/new", data={"csrf": csrf, "name": "Mohab", "currency": "EGP", "password": PASSWORD,
                                                   "confirm": PASSWORD, "question": "First school?", "answer": "Dummy"})
        key = re.search(r'aria-label="Recovery key">([0-9-]+)<', page.text).group(1)
        ready = browser.post("/profiles/confirm", data={"csrf": _csrf(page.text), "recovery": key})
        assert ready.url.path == "/profiles/ready" and "Ready, <bdi>Mohab</bdi>." in ready.text
        html = browser.get("/").text
        assert "pc-welcome-scene is-" in html and re.search(r'<p class="page-hello">Good (morning|afternoon|evening), <b><bdi>Mohab</bdi></b></p>', html)
        assert re.findall(r'<li(?: class="is-now")?><b>([^<]+)</b>', html) == ["The account your salary lands in", "Your salary", "See what is safe to spend"]
        assert 'class="first-ring"' in html and 'aria-label="Step 1 of 3"' in html
        assert re.findall(r'<a class="setup-row account-kind-tile[^"]*" data-popup-open href="/accounts/new\?type=(\w+)"', html) == [
            "BANK", "CASH", "DEPOSIT", "BROKERAGE", "PHYSICAL_ASSET"]


def test_arabic_chosen_on_the_first_screen_stays_in_the_new_profile(tmp_path):
    """The PC's new profile opened in English whatever its first screen had shown (found 2026-12-24)."""
    with _start(tmp_path) as browser:
        browser.cookies.set("lightning_ui_locale", "ar")
        page = browser.post("/profiles/new", data={"csrf": _csrf(browser.get("/profiles/new").text), "name": "Mohab",
                                                   "currency": "EGP", "password": PASSWORD, "confirm": PASSWORD,
                                                   "question": "First school?", "answer": "Dummy"})
        key = re.search(r'id="recovery-text"[^>]*>([0-9-]+)<', page.text).group(1)
        browser.post("/profiles/confirm", data={"csrf": _csrf(page.text), "recovery": key})
        assert '<html lang="ar-EG" dir="rtl"' in browser.get("/").text
