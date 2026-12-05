"""r62 (owner, 2026-12-05): when something goes wrong the user never sees a bare page of text. Every error page, in the
app on the PC and the phone, and the runtime's own refusal page (a form that expired, a profile that changed), is a calm
card with a felucca drifted off course, a plain title, one sentence, and Go back first with Home beside it, in the
language the app last showed."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from lightning.bootstrap import build
from lightning.runtime.http import refusal_page
from lightning.ui.web import create_app

PHONE = {"User-Agent": "Mozilla/5.0 (Linux; Android 14) Mobile"}


@pytest.fixture
def client(tmp_path):
    c = build(tmp_path / "t.db")
    yield c, TestClient(create_app(c))
    c.db.close()


def _actions(html: str) -> list[tuple[str, str]]:
    block = html[html.index('class="adrift-actions"'):]
    block = block[:block.index("</div>")]
    return re.findall(r'<a class="(btn[^"]*)" href="([^"]*)">', block)


@pytest.mark.parametrize("headers", [{}, PHONE], ids=["pc", "phone"])
def test_a_missing_page_is_the_felucca_with_go_back_first(client, headers):
    _, app = client
    response = app.get("/no-such-page", headers={**headers, "Referer": "http://testserver/budget"})
    assert response.status_code == 404
    html = response.text
    assert 'class="adrift-scene"' in html and "This page sailed away" in html
    assert _actions(html)[:2] == [("btn primary", "/budget"), ("btn", "/")]  # Go back to where you were, then Home
    assert "Your records are safe" in html


def test_go_back_never_points_at_the_broken_page_itself(client):
    _, app = client
    html = app.get("/no-such-page", headers={"Referer": "http://testserver/no-such-page"}).text
    assert _actions(html)[0] == ("btn primary", "/")


def test_the_arabic_error_page_is_arabic(client):
    c, app = client
    c.settings.set("locale", "ar")
    html = app.get("/no-such-page").text
    assert "This page sailed away" not in html and 'class="adrift-scene"' in html


@pytest.mark.parametrize("locale, title, back", [("en", "That did not go through", "Go back"),
                                                 ("ar", "الطلب ده ما اتنفذش", "ارجع")])
def test_an_expired_form_is_a_calm_page_in_the_last_language(locale, title, back):
    page = refusal_page("This form expired. Reload the page and try again.", "/budget?x=<b>", locale)
    assert 'class="adrift-scene"' in page and f"<h1>{title}</h1>" in page
    assert f"<a class='go-back' href='/budget?x=&lt;b&gt;'>{back}</a>" in page  # escaped, first
    assert "<a class='go-home' href='/'>" in page
    assert ("dir='rtl'" in page) == (locale == "ar")
    assert ("This form expired" in page) == (locale == "en")


def test_the_app_remembers_its_language_for_the_runtime(client):
    c, app = client
    assert app.get("/").cookies.get("lightning_lang") == "en"
    c.settings.set("locale", "ar")
    assert app.get("/").cookies.get("lightning_lang") == "ar"
