"""IV-11AJ: phone setup asks for the person's own password first and the security question beside the recovery key.
The key file is made in two parts (keys.complete_key_file); both locks open the same key. Dummy data only."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from lightning.runtime.app import profile_app
from lightning.runtime.devices import Devices
from lightning.runtime.http import Credentials
from lightning.security import keys
from test_profile_app import PASSWORD, recovery_shown, token

QUESTION = "What was the name of your first school?"


def test_a_key_file_made_in_two_parts_opens_with_either_lock():
    key = keys.new_data_key()
    recovery = keys.new_recovery_key()
    document = keys.complete_key_file(key, keys.wrap_key(key, PASSWORD), recovery, QUESTION, "El Orman")
    keys.validate_key_file(document)
    assert keys.unwrap_key(document, PASSWORD) == key
    assert keys.open_with_recovery(document, recovery, " el  orman ") == key


@pytest.fixture
def phone(tmp_path, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-11-20")
    cfg = Credentials("http://127.0.0.1:9868")
    app = profile_app(cfg, tmp_path / "docs", devices=Devices(tmp_path / "app", port=0), phone=True)
    with TestClient(app, base_url=cfg.origin, headers={"Origin": cfg.origin}) as client:
        client.get("/__launch", params={"code": cfg.launch_code})
        yield client, tmp_path / "docs"


def test_step_one_is_a_name_and_one_password(phone):
    client, _ = phone
    page = client.get("/profiles/new").text
    assert 'name="password"' in page and 'name="confirm"' not in page and "data-show-password" in page
    assert 'name="question"' not in page and 'name="answer"' not in page


def test_the_question_comes_beside_the_recovery_key_and_is_required(phone):
    client, docs = phone
    page = client.get("/profiles/new")
    page = client.post("/profiles/new", data={"csrf": token(page.text), "name": "Home", "password": PASSWORD})
    assert page.status_code == 200 and 'id="security-answer"' in page.text and "Save or share" in page.text
    recovery = recovery_shown(page.text)
    missing = client.post("/profiles/confirm", data={"csrf": token(page.text), "question": QUESTION, "answer": ""})
    assert missing.status_code == 400 and 'id="security-answer"' in missing.text
    assert not list(docs.rglob("*.key.json")) and not list(docs.rglob("*.lightning-key"))
    done = client.post("/profiles/confirm", data={"csrf": token(missing.text), "question": "",
                                                  "question_own": "My first car?", "answer": "Fiat 128"})
    assert done.status_code == 200 and done.url.path == "/start/account"
    files = [f for f in docs.rglob("*") if f.is_file() and f.suffix == ".json"]
    document = next(json.loads(f.read_text()) for f in files if "recovery" in f.read_text())
    assert keys.unwrap_key(document, PASSWORD) == keys.open_with_recovery(document, recovery, "fiat 128")
