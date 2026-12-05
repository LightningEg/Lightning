"""r62 (owner, 2026-12-05), IV-11AD: onboarding on the PC is friendlier. O1: no profile yet opens a warm first screen,
the Nile at this hour, one promise and three ways in as picture tiles. O2: the profile is made in three short steps,
name, password (the suggested words as a chip you tap) and security question, with progress dots. O3: the recovery
key is a key tag with Copy and Print and one plain warning, and the page shows no file path. O4: the first home greets
you by name over the scene, with the three steps to your first answer and the account kinds as tiles."""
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


def test_no_profile_yet_is_a_warm_first_screen_with_three_ways_in(tmp_path):
    with _start(tmp_path) as browser:
        html = browser.get("/profiles").text
        assert 'class="gate-hello"' in html and 'class="gate-scene is-' in html and '<g class="boat">' in html
        assert '<h1 id="page-title">Welcome to Lightning</h1>' in html
        tiles = re.findall(r'<a class="gate-tile[^"]*" href="([^"]+)">.*?<strong>([^<]+)</strong>', html, re.S)
        assert tiles == [("/profiles/new", "Start fresh"), ("/profiles/open-file", "Open a saved copy"),
                         ("/profiles/connect", "Bring it from my phone")]
        assert "Available profiles" not in html  # no empty list to read past


def test_the_profile_is_three_short_steps_with_the_password_as_a_chip(tmp_path):
    with _start(tmp_path) as browser:
        html = browser.get("/profiles/new").text
        steps = re.findall(r'<fieldset class="setup-step" data-step="(\d)">\s*<legend>([^<]+)</legend>', html)
        assert steps == [("1", "What should we call this profile?"), ("2", "Choose a password"), ("3", "A question only you can answer")]
        assert re.findall(r"<li[^>]*><b>\d</b><span>([^<]+)</span></li>", html) == ["Name", "Password", "Security question"]
        assert re.search(r'<label class="pw-chip"><input type="checkbox" name="use_suggestion" value="yes" data-use-suggestion><span class="pw-chip-words">\w+ \w+ \w+ \w+</span>', html)
        assert html.count('type="submit"') == 1  # one form, posted once; Next and Back only move between steps


def test_the_recovery_key_is_a_key_tag_without_a_file_path(tmp_path):
    with _start(tmp_path) as browser:
        csrf = _csrf(browser.get("/profiles/new").text)
        html = browser.post("/profiles/new", data={"csrf": csrf, "name": "Mohab", "currency": "EGP", "password": PASSWORD,
                                                   "confirm": PASSWORD, "question": "First school?", "answer": "Dummy"}).text
        assert re.search(r'<div class="key-tag".*?<bdi>Mohab</bdi>.*?aria-label="Recovery key">\d{4}-\d{4}-\d{4}</div>', html, re.S)
        assert "data-copy-key" in html and "data-print-key" in html and "window.print()" in html
        assert "Will create" not in html and ".db" not in html and "Back to profiles" not in html
        assert "key-warning" not in html  # one plain sentence, not a red box


def test_the_first_home_greets_you_with_three_steps_and_tiles(tmp_path):
    with _start(tmp_path) as browser:
        csrf = _csrf(browser.get("/profiles/new").text)
        page = browser.post("/profiles/new", data={"csrf": csrf, "name": "Mohab", "currency": "EGP", "password": PASSWORD,
                                                   "confirm": PASSWORD, "question": "First school?", "answer": "Dummy"})
        key = re.search(r'aria-label="Recovery key">([0-9-]+)<', page.text).group(1)
        browser.post("/profiles/confirm", data={"csrf": _csrf(page.text), "recovery": key})
        html = browser.get("/").text
        assert "pc-welcome-scene is-" in html and re.search(r'<p class="page-hello">Good (morning|afternoon|evening), <b><bdi>Mohab</bdi></b></p>', html)
        assert re.findall(r'<li(?: class="is-now")?><b>([^<]+)</b>', html) == ["The account your salary lands in", "Your salary", "See what is safe to spend"]
        assert 'class="first-ring"' in html and 'aria-label="Step 1 of 3"' in html
        assert re.findall(r'<a class="setup-row account-kind-tile[^"]*" data-popup-open href="/accounts/new\?type=(\w+)"', html) == [
            "BANK", "CASH", "DEPOSIT", "BROKERAGE", "PHYSICAL_ASSET"]
