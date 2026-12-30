"""Themes sold through Google Play Billing in the Play build (NF-11B3).

The Play build's Settings shows Play's price and Buy, and no website price or link; a purchase Play reports becomes the
store's signed licence through redeem-play, kept exactly like a website code's. The GitHub APK and the PC are
unchanged. A real Ed25519 key stands in for the store's; Play and the store are fakes. No network, no real keys."""
import base64
import json
import re
import threading
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi.testclient import TestClient

from lightning.runtime.app import profile_app
from lightning.runtime.devices import Devices
from lightning.runtime.http import Credentials
from lightning.ui import entitlements, play_store

from test_profile_app import create, token

ROOT = Path(__file__).resolve().parents[1]
PROFILE = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


class FakePlay:
    def __init__(self, purchases=(), prices=None):
        self.bought, self.list, self.result, self.trouble, self.asked = [], list(purchases), "", "QT", 0
        self.price = {"papyrus": "EGP 99.99", "dendera": "EGP 149.99", "nile": "EGP 79.99", "cotton": "EGP 79.99",
                      "christmas01": "EGP 200.00"} \
            if prices is None else prices

    def problem(self):
        return self.trouble

    def prices(self, ids):
        self.asked += 1
        return {i: self.price[i] for i in ids if i in self.price}

    def buy(self, product, profile_id):
        self.bought.append((product, profile_id))
        return True

    def purchases(self):
        return self.list

    def take_result(self):
        result, self.result = self.result, ""
        return result


def settle(play):
    """One full round of the desk: ask, wait for the thread, keep. (unlocked, pending, messages)"""
    desk = play_store.PlayDesk(play)
    desk.ask()
    desk.wait()
    desk.collect()
    return desk.unlocked, desk.pending, desk._messages


def desk_offers(play):
    desk = play_store.PlayDesk(play)
    desk.ask()
    desk.wait()
    return desk.offers()


def redeem_play(product, token, opener):
    """Ask the store and keep the licence, as the desk does in two halves."""
    return entitlements.keep(*entitlements.fetch_play(product, token, entitlements.profile_id(), opener=opener))


def _desk(browser):
    """The app's desk, behind its guard and gate (None on the PC and in the GitHub APK)."""
    app = browser.app
    while not hasattr(app, "state"):
        app = getattr(app, "gate", None) or app.app
    return app.state.play_store


def settings(browser):
    """The library (Settings › Theme) with Google Play's answer in: the first page never waits for it (BT-12BA)."""
    browser.get("/settings/themes")
    if _desk(browser) is not None:
        _desk(browser).wait()
    return browser.get("/settings/themes").text


def shown(page):
    """What the library's page holds for library.js."""
    return json.loads(re.search(r'<script nonce="[^"]*" type="application/json" id="lx-data">(.*?)</script>', page, re.S).group(1))


@pytest.fixture
def store(tmp_path, monkeypatch):
    key = Ed25519PrivateKey.generate()
    public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    monkeypatch.setenv("LIGHTNING_LICENSE_DIR", str(tmp_path))
    monkeypatch.delenv("LIGHTNING_THEME_REVIEW", raising=False)
    monkeypatch.setattr(entitlements, "store", lambda: {"keys": {"test-1": public}, "redeem_url": "https://store.example/redeem",
                                                        "play_redeem_url": "https://store.example/redeem-play"})
    monkeypatch.setattr(entitlements, "_PROFILE", lambda: PROFILE)

    def sign(item, profile=PROFILE):
        payload = json.dumps({"issuer": "lightning-store", "schema_version": 1, "account_id": "11111111-1111-4111-8111-111111111111",
                              "profile_id": profile, "items": [{"item_id": item, "asset_version": 1, "deliveries": []}]})
        return {"algorithm": "Ed25519", "key_id": "test-1", "payload": payload,
                "signature": base64.urlsafe_b64encode(key.sign(payload.encode())).rstrip(b"=").decode()}
    return sign


def play_answer(envelope=None, status=200, seen=None):
    def opener(request, timeout):
        assert request.full_url == "https://store.example/redeem-play" and request.get_method() == "POST"
        sent = json.loads(request.data)
        assert set(sent) == {"package_name", "product_id", "purchase_token", "items", "profile_id"}
        assert sent["package_name"] == "com.lightningeg" and sent["profile_id"] == PROFILE
        if seen is not None:
            seen.append(sent)
        if status != 200:
            raise HTTPError(request.full_url, status, "no", {}, BytesIO(b"{}"))
        return BytesIO(json.dumps(envelope).encode())
    return opener


def test_the_shipped_store_names_the_play_function():
    shipped = json.loads(entitlements.STORE.read_text())
    assert shipped["play_redeem_url"].startswith("https://") and shipped["play_redeem_url"].endswith("/functions/v1/redeem-play")


def test_a_play_purchase_becomes_the_same_signed_licence(store):
    seen = []
    assert redeem_play("papyrus", "token-abcdefghijkl", opener=play_answer(store("papyrus"), seen=seen)) == "papyrus"
    assert entitlements.owned() == frozenset({"papyrus"}) and seen[0]["purchase_token"] == "token-abcdefghijkl"


def test_christmas_is_sold_as_christmas01_and_its_night_comes_with_it(store, monkeypatch):
    """Play Console names the product christmas01 and never renames one (owner, 2026-12-30): Google and the store are
    asked for that name, while the price, the licence and what is worn stay the theme's, night mode included."""
    assert "christmas" in entitlements.paid_themes() and "christmas-night" not in entitlements.paid_themes()
    play = FakePlay()
    assert desk_offers(play)["christmas"] == "EGP 200.00" and "christmas01" not in desk_offers(play)
    seen = []
    monkeypatch.setattr(play_store, "fetch_play", lambda theme, token, profile: entitlements.fetch_play(
        theme, token, profile, opener=play_answer(store("christmas"), seen=seen)))
    play.list = [{"product": "christmas01", "token": "token-abcdefghijkl", "state": "pending"}]
    assert settle(play)[1] == ["christmas"] and not seen
    play.list[0]["state"] = "purchased"
    assert settle(play)[0] == ["christmas"] and seen[0]["product_id"] == "christmas01"
    assert {"item_id": "christmas", "asset_version": entitlements.paid_themes()["christmas"]} in seen[0]["items"]
    assert entitlements.wearable("christmas") and entitlements.wearable("christmas-night")
    assert settle(play)[0] == [] and len(seen) == 1, "an owned theme is not redeemed again"


def test_buying_opens_the_product_play_console_names(tmp_path):
    play = FakePlay()
    browser = _phone(tmp_path, play)
    try:
        page = settings(browser)
        for theme in ("christmas", "nile"):
            browser.post("/settings/theme/buy", data={"theme": theme, "__session": token(page, "__session")})
        assert [product for product, _ in play.bought] == ["christmas01", entitlements.play_product("nile")]
        assert len(set(map(entitlements.play_product, entitlements.paid_themes()))) == len(entitlements.paid_themes())
    finally:
        browser.__exit__(None, None, None)


@pytest.mark.parametrize("status,words", [(410, "refunded"), (409, "5 profiles"), (402, "not finished"),
                                          (400, "does not know")])
def test_the_store_refusals_are_said_plainly(store, status, words):
    with pytest.raises(entitlements.UnlockError, match=words):
        redeem_play("papyrus", "token-abcdefghijkl", opener=play_answer(status=status))
    assert entitlements.owned() == frozenset()


def test_a_licence_for_another_profile_is_refused(store):
    with pytest.raises(entitlements.UnlockError, match="did not verify"):
        redeem_play("papyrus", "token-abcdefghijkl",
                    opener=play_answer(store("papyrus", profile="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")))


def test_settle_unlocks_paid_purchases_once_and_waits_for_pending(store, monkeypatch):
    calls = []
    monkeypatch.setattr(play_store, "fetch_play", lambda product, token, profile: calls.append(product) or entitlements.fetch_play(
        product, token, profile, opener=play_answer(store(product))))
    play = FakePlay([{"product": "papyrus", "token": "t-papyrus-123", "state": "purchased"},
                     {"product": "nile", "token": "t-nile-12345", "state": "pending"},
                     {"product": "not-a-theme", "token": "t-other-1234", "state": "purchased"}])
    unlocked, pending, messages = settle(play)
    assert unlocked == ["papyrus"] and pending == ["nile"] and messages == [] and calls == ["papyrus"]
    assert settle(play)[0] == [] and calls == ["papyrus"], "an owned theme is not redeemed again"


def _phone(tmp_path, billing):
    cfg = Credentials("http://127.0.0.1:9866")
    app = profile_app(cfg, tmp_path / "docs", devices=Devices(tmp_path / "app", port=0), phone=True, billing=billing)
    browser = TestClient(app, base_url=cfg.origin, headers={"Origin": cfg.origin})
    browser.__enter__()
    browser.get("/__launch", params={"code": cfg.launch_code})
    create(browser)
    return browser


def test_the_play_build_shows_plays_price_and_buy_and_no_website(tmp_path, monkeypatch):
    play = FakePlay()
    browser = _phone(tmp_path, play)
    try:
        page = settings(browser)
        assert "EGP 99.99" in page and 'action="/settings/theme/buy"' in page and "EGP 200<" in page, "a whole price reads whole"
        assert "marketplace" not in page and "See prices" not in page and "account page" not in page
        outside = {link for link in re.findall(r'href="(https://[^"#?]+)', page)}
        assert outside <= {"https://lightningeg.com/privacy.html"}, f"no website link but the privacy notice: {outside}"
        assert "Unlock a theme you bought" in page, "codes still unlock"
        browser.post("/settings/theme/buy", data={"theme": "papyrus", "__session": token(page, "__session")})
        assert len(play.bought) == 1 and play.bought[0][0] == "papyrus"
        assert re.fullmatch(r"[0-9a-f-]{36}", play.bought[0][1]), "the purchase carries this profile's id"
    finally:
        browser.__exit__(None, None, None)


def test_the_github_apk_and_the_pc_keep_the_website(tmp_path):
    browser = _phone(tmp_path, None)
    try:
        page = settings(browser)
        assert "See prices" in page and "lightningeg.com/marketplace" in page and not shown(page)["play"]
    finally:
        browser.__exit__(None, None, None)


def test_only_the_play_flavour_carries_billing():
    gradle = (ROOT / "android/app/build.gradle.kts").read_text()
    assert '"playImplementation"("com.android.billingclient:billing:' in gradle
    assert 'create("github") { dimension = "store"; isDefault = true }' in gradle
    assert (ROOT / "android/app/src/play/java/org/lightning/app/BillingBridge.java").exists()
    assert not (ROOT / "android/app/src/main/java/org/lightning/app/BillingBridge.java").exists()
    assert "com.android.vending.BILLING" not in (ROOT / "packaging/android-permissions.txt").read_text().split("#")[0]
    bridge = (ROOT / "android/app/src/play/java/org/lightning/app/BillingBridge.java").read_text()
    assert ".setObfuscatedProfileId(profileId)" in bridge


def test_one_purchase_unlocks_a_second_profile_on_the_same_google_account(store, monkeypatch):
    """NF-10H cases 2 and 3: Play reports the theme owned on another profile of the same Google account (or after a
    reinstall); Settings settles it into that profile's own licence, with no second payment and no Buy."""
    second = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
    sent = []
    monkeypatch.setattr(entitlements, "_PROFILE", lambda: second)
    monkeypatch.setattr(play_store, "fetch_play", lambda product, token, profile: entitlements.fetch_play(
        product, token, profile, opener=lambda request, timeout: (sent.append(json.loads(request.data)["profile_id"]),
                                                          BytesIO(json.dumps(store(product, profile=second)).encode()))[1]))
    play = FakePlay([{"product": "papyrus", "token": "t-papyrus-123", "state": "purchased"}])
    assert settle(play)[0] == ["papyrus"] and sent == [second]
    assert entitlements.owned() == frozenset({"papyrus"})
    assert "papyrus" not in desk_offers(play), "no Buy for a theme it wears"


def test_the_play_build_says_one_purchase_covers_every_profile(tmp_path):
    browser = _phone(tmp_path, FakePlay())
    try:
        page = settings(browser)
        assert "every profile on this Google account wears it" in page
    finally:
        browser.__exit__(None, None, None)


def test_a_play_that_does_not_answer_is_said_once(tmp_path):
    """r64: with no price from Play (products not active for the account, or Play signed out), the reviewer reads one
    quiet line, not the same sentence under every theme."""
    browser = _phone(tmp_path, FakePlay(prices={}))
    try:
        page = settings(browser)
        assert page.count("Google Play is not answering") == 1 and not any(i["price"] for i in shown(page)["items"])
    finally:
        browser.__exit__(None, None, None)


@pytest.mark.parametrize("trouble,words,code", [
    ("Q0 christmas=3 nile=3", "These themes are not on sale right now.", "Q0-3"),
    ("Q0 christmas=3 nile=4", "These themes are not on sale right now.", "Q0-3-4"),
    ("C3", "Google Play can’t sell on this phone.", "C3"),
    ("QT", "Google Play is not answering.", "QT"),
    ("C12", "Google Play is not answering.", "C12")])
def test_no_price_says_why_with_a_code_a_screenshot_carries(tmp_path, trouble, words, code):
    """2026-12-30: one line hid every cause, so a report could not tell a theme switched off in Play from a lost connection."""
    play = FakePlay(prices={})
    play.trouble = trouble
    browser = _phone(tmp_path, play)
    try:
        page = settings(browser)
        assert words in page and f">{code}</small>" in page
        assert play.asked == (2 if trouble == "C12" else 1), "only a passing fault is asked again at once"
    finally:
        browser.__exit__(None, None, None)


def test_a_fault_in_the_billing_part_is_named():
    class Broken(FakePlay):
        def prices(self, ids):
            raise ValueError("no")
    desk = play_store.PlayDesk(Broken())
    assert desk._ask_prices(["nile"]) == ({}, ("silent", "ValueError"))
    assert desk._ask_prices([]) == ({}, ("", ""))


def test_the_code_field_names_no_outside_account():
    """r64 (Play's payments policy): the unlock-code field takes website codes, and its error names no outside account."""
    source = (Path(__file__).parents[1] / "lightning/ui/entitlements.py").read_text(encoding="utf-8")
    redeem = source[source.index("def redeem("):source.index("def fetch_play(")]
    assert "account page" not in redeem, "the code field's answers name no outside account"


def test_the_library_leaves_out_what_google_play_does_not_sell_and_keeps_what_you_have():
    """A theme switched off in Play has no price, so it is not offered; Christmas ends on 19 January, and whoever has it keeps it."""
    from datetime import date
    from lightning.ui.library import shelves
    ids = lambda *a: [i["id"] for k in shelves(*a) for i in k["items"]]
    day, later = date(2027, 1, 19), date(2027, 1, 20)
    assert ids(day, frozenset(), None, []) == ["christmas", "dendera", "papyrus", "cotton", "nile"]
    assert ids(day, frozenset({"cotton"}), {"papyrus": "EGP 99.99"}, ["nile"]) == ["papyrus", "cotton", "nile"]
    assert "christmas" not in ids(later, frozenset(), None, []) and "christmas" in ids(later, frozenset({"christmas"}), None, [])
    assert len(ids(day, frozenset(), {}, [])) == 5, "Play not answering hides nothing"


class SlowPlay(FakePlay):
    """Google Play that answers only when it is let go (BT-12BA)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.go = threading.Event()

    def purchases(self):
        self.go.wait(20)
        return super().purchases()


def test_settings_never_waits_for_google_play(tmp_path):
    play = SlowPlay()
    browser = _phone(tmp_path, play)
    try:
        page = browser.get("/settings/themes").text
        assert shown(page)["waiting"] and "Google Play is not answering" not in page, "still asking is not a failure"
        assert browser.get("/settings/play").status_code == 204
        play.go.set()
        _desk(browser).wait()
        assert browser.get("/settings/play").status_code == 200
        page = browser.get("/settings/themes").text
        assert "EGP 99.99" in page and not shown(page)["waiting"]
    finally:
        play.go.set()
        browser.__exit__(None, None, None)


def _bought(monkeypatch, refused=""):
    """A paid purchase Play reports for whichever profile is open; `refused` is the store's answer instead of a licence."""
    asked = []

    def fetch(product, token, profile):
        asked.append(profile)
        if refused:
            raise entitlements.UnlockError(refused)
        return [product], {"payload": f"{product} for {profile}"}
    monkeypatch.setattr(play_store, "fetch_play", fetch)
    return asked, SlowPlay([{"product": "papyrus", "token": "t-papyrus-123", "state": "purchased"}])


def test_a_purchase_is_confirmed_when_the_profile_opens(tmp_path, monkeypatch):
    """Google refunds a purchase nobody confirmed for 3 days; it used to wait until Settings was opened."""
    monkeypatch.setenv("LIGHTNING_LICENSE_DIR", str(tmp_path / "licences"))
    asked, play = _bought(monkeypatch)
    bought, play.list = play.list, []
    play.go.set()
    browser = _phone(tmp_path, play)
    try:
        settings(browser)
        play.list = bought
        _desk(browser)._forget("")  # the app closed with Play's sheet still open, and started again
        browser.get("/")
        _desk(browser).wait()
        assert len(asked) == 1 and re.fullmatch(r"[0-9a-f-]{36}", asked[0])
        browser.get("/")
        assert "papyrus for" in (tmp_path / "licences" / "licenses.json").read_text(), "kept on the next page, Settings unopened"
        assert "is unlocked for this profile" in browser.get("/settings").text
        assert "is unlocked for this profile" not in browser.get("/settings").text, "said once"
    finally:
        browser.__exit__(None, None, None)


def test_a_payment_that_finishes_later_is_confirmed_without_settings(tmp_path, monkeypatch):
    """A cash payment stays pending for hours. The app asked Play once per start, so it stayed unconfirmed."""
    monkeypatch.setenv("LIGHTNING_LICENSE_DIR", str(tmp_path / "licences"))
    asked, play = _bought(monkeypatch)
    play.list[0]["state"] = "pending"
    play.go.set()
    browser = _phone(tmp_path, play)
    try:
        settings(browser)
        play.list[0]["state"] = "purchased"
        browser.get("/")
        _desk(browser).wait()
        assert asked == [], "not on every page"
        _desk(browser).answered_at -= play_store.PlayDesk.SETTLE
        browser.get("/")
        _desk(browser).wait()
        browser.get("/")
        assert len(asked) == 1 and "papyrus for" in (tmp_path / "licences" / "licenses.json").read_text()
    finally:
        browser.__exit__(None, None, None)


def test_a_refunded_purchase_is_said_once_and_settings_still_opens(tmp_path, monkeypatch):
    """Play keeps reporting a purchase the store refuses. Settings answered each load with a redirect to itself."""
    asked, play = _bought(monkeypatch, "This purchase was refunded or cancelled.")
    browser = _phone(tmp_path, play)
    try:
        assert "refunded" not in browser.get("/settings").text
        play.go.set()
        _desk(browser).wait()
        page = browser.get("/settings").text
        assert "This purchase was refunded or cancelled." in page and "Language" in page
        browser.get("/settings?play=1")  # asks Play again
        _desk(browser).wait()
        assert "refunded" not in browser.get("/settings").text and len(asked) == 2
    finally:
        play.go.set()
        browser.__exit__(None, None, None)


def test_coming_back_from_plays_sheet_asks_play_again(tmp_path):
    play = SlowPlay()
    play.go.set()
    browser = _phone(tmp_path, play)
    try:
        settings(browser)
        play.go.clear()
        play.list, play.result = [{"product": "papyrus", "token": "t-papyrus-123", "state": "pending"}], "ok"
        assert shown(browser.get("/settings?play=1").text)["waiting"], "Google Play's sheet comes back to the library"
        play.go.set()
        _desk(browser).wait()
        assert browser.get("/settings/play?play=1").status_code == 205, "the page loads again to say how it ended"
        page = browser.get("/settings?play=done").text
        assert "The payment is not finished yet" in page and "Payment pending" in page
    finally:
        play.go.set()
        browser.__exit__(None, None, None)
