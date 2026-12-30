"""Paid themes unlocked on this computer: signed store licences, verified offline against the pinned store keys.

A redeemed licence is kept in two places: beside the profiles (Documents/Lightning/cosmetics/licenses.json, the
instant cache on this computer) and in the open profile's own settings under `store_licence.<item>`, which sync to
every device of the profile. So one code unlocks a theme once per profile: the profile's other devices verify the
synced envelope themselves and need no code. Losing the file loses nothing. Nothing here touches money, calculations
or roles.

Each licence names one profile: the store binds it to the profile's own stable id (the same on every device that
profile lives on), so a licence is worn only while that profile is open. The same computer may hold licences for
several profiles; each wears only its own. One purchase per person (NF-10H): one website purchase or one Google Play
purchase mints a licence for each profile of the buyer, up to 5, at no charge. A Play buyer reaches their website
account by linking the profile once (`link_profile`, NF-10H6).
"""
from __future__ import annotations

import base64
import json
import os
import tempfile
from functools import lru_cache
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

STORE = Path(__file__).resolve().parents[1] / "security" / "store_keys.json"
REGISTRY = Path(__file__).parent / "static" / "themes.generated.json"


# The website's marketplace: the one outside page the app opens (in the system browser), in the page's language. The
# PC window (desktop/window.py) and the phone (MainActivity.java) allow exactly these paths (BT-8U6).
MARKETPLACE_HOST = "lightningeg.com"
MARKETPLACE_PATHS = {"en": "/marketplace.html", "ar": "/ar/marketplace.html"}


# The update block's two outside pages (NF-9B4): the website's existing Downloads hub and release log (owner pick,
# 2026-11-07). Like the marketplace they open in the system browser, and the PC window allows exactly these paths.
UPDATE_PATHS = {"download": {"en": "/current-status.html", "ar": "/ar/current-status.html"},
                "releases": {"en": "/release-log.html", "ar": "/ar/release-log.html"},
                # The privacy notice (IV-11H, NF-11B4): Settings opens its App section in the browser.
                "privacy": {"en": "/privacy.html", "ar": "/ar/privacy.html"}}
OUTSIDE_PATHS = frozenset(MARKETPLACE_PATHS.values()) | {p for pages in UPDATE_PATHS.values() for p in pages.values()}


def outside_url(page: str, locale: str = "en") -> str:
    """Address of an outside page ("download", "releases" or "privacy") in the page's language."""
    return f"https://{MARKETPLACE_HOST}{UPDATE_PATHS[page].get(locale, UPDATE_PATHS[page]['en'])}"


def marketplace_url(locale: str = "en") -> str:
    """The marketplace page for this language, without query or fragment: pages add ?from=app and the item."""
    return f"https://{MARKETPLACE_HOST}{MARKETPLACE_PATHS.get(locale, MARKETPLACE_PATHS['en'])}"


class UnlockError(ValueError):
    """A message the person can act on."""


@lru_cache(maxsize=1)
def store() -> dict:
    data = json.loads(STORE.read_text())
    keys = {kid: base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)) for kid, raw in data.get("keys", {}).items()}  # not money: key padding
    return {"keys": keys, "redeem_url": data.get("redeem_url", ""), "play_redeem_url": data.get("play_redeem_url", ""),
            "link_url": data.get("link_url", "")}


@lru_cache(maxsize=1)
def _registry() -> tuple[dict, ...]:
    """The bundled theme registry: built with the app, read once."""
    return tuple(json.loads(REGISTRY.read_text()))


@lru_cache(maxsize=1)
def paid_themes() -> dict[str, int]:
    """Each paid store item this app version carries, at the exact version a licence must name. A theme's other mode
    (Dendera's night) names its item and rides on that item's licence: one purchase, both modes."""
    return {t.get("item", t["id"]): t["version"] for t in _registry() if t.get("paid")}


def store_themes(mine: frozenset[str] | None = None) -> list[dict]:
    """The paid themes for Settings, in registry order: id, name and whether this computer holds its licence. A page
    passes the `owned()` it already worked out, so licences are verified once per request."""
    mine = owned() if mine is None else mine
    return [{"id": t["id"], "name": t["name"], "owned": t["id"] in mine}
            for t in _registry() if t.get("paid") and "item" not in t]


_FOLDER: Path | None = None
_PROFILE = None  # a callable giving the open profile's id, or None when no profile is open


_SETTINGS = None  # a callable giving the open profile's settings store, or None when no profile is open
LICENCE_KEY = "store_licence."  # one profile setting per item: the signed envelope as compact JSON (well under 4000 chars)


def use_profile(provider, settings=None) -> None:
    """The runtime names how to read the open profile's id and settings (lightning/runtime/session.py)."""
    global _PROFILE, _SETTINGS
    _PROFILE = provider
    _SETTINGS = settings


def _profile_settings():
    try:
        return _SETTINGS() if _SETTINGS else None
    except Exception:  # a profile that cannot give its settings shares nothing
        return None


def profile_id() -> str | None:
    try:
        return _PROFILE() if _PROFILE else None
    except Exception:  # a profile that cannot say who it is simply owns nothing paid
        return None


def use_folder(folder: Path) -> None:
    """The runtime names the folder beside the profiles (Documents/Lightning/cosmetics) when it opens the root."""
    global _FOLDER
    _FOLDER = Path(folder)


def licence_file() -> Path:
    folder = os.environ.get("LIGHTNING_LICENSE_DIR")
    if folder:
        return Path(folder) / "licenses.json"
    if _FOLDER is not None:
        return _FOLDER / "licenses.json"
    from lightning.bootstrap import DEFAULT_DATA_DIR  # the single-database and sample modes
    return DEFAULT_DATA_DIR / "cosmetics" / "licenses.json"


def _verifier():
    """The licence check needs cryptography, which a plain install may lack: then nothing paid unlocks."""
    try:
        from lightning.security.cosmetic_license import InvalidCosmeticLicense, verify_license
    except ImportError:
        return None
    return InvalidCosmeticLicense, verify_license


def _envelopes() -> list[dict]:
    try:
        data = json.loads(licence_file().read_text())
    except (OSError, ValueError):
        return []
    return [e for e in data.get("licenses", []) if isinstance(e, dict)] if isinstance(data, dict) else []


def _synced_envelopes() -> list[dict]:
    """The envelopes the profile's other devices (or this one, earlier) stored in the synced settings."""
    settings, found = _profile_settings(), []
    if settings is None:
        return found
    for item in paid_themes():
        try:
            envelope = json.loads(settings.get(LICENCE_KEY + item) or "null")  # not money: a settings key
        except Exception:  # unreadable or missing setting: ignored like any invalid licence
            continue
        if isinstance(envelope, dict):
            found.append(envelope)
    return found


def owned() -> frozenset[str]:
    """Paid theme ids the open profile has a valid licence for. A licence for another profile, an invalid one or an
    unsupported one unlocks nothing and harms nothing."""
    keys, supported, ids, check, profile = store()["keys"], paid_themes(), set(), _verifier(), profile_id()
    if check is None or profile is None:
        return frozenset()
    InvalidCosmeticLicense, verify_license = check
    for envelope in _envelopes() + _synced_envelopes():  # not money: list glue
        try:
            ids.update(name for name, _ in verify_license(envelope, keys, supported, expected_profile=profile).items)
        except InvalidCosmeticLicense:
            continue
    return frozenset(ids)


def wearable(theme: str, mine: frozenset[str] | None = None) -> bool:
    # LIGHTNING_THEME_REVIEW=1 is for maintainers reviewing themes before release (tools/theme_shots.py); the app
    # is open source, so this is a convenience, not a lock. Ownership is the store's signed licence.
    item = next((t.get("item", t["id"]) for t in _registry() if t["id"] == theme), theme)
    return item not in paid_themes() or os.environ.get("LIGHTNING_THEME_REVIEW") == "1" \
        or item in (owned() if mine is None else mine)


def _save(envelope: dict) -> None:
    path = licence_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    kept = [e for e in _envelopes() if e.get("payload") != envelope.get("payload")] + [envelope]  # not money: list glue
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".licenses-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({"licenses": kept}, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)  # all or nothing: a crash leaves the old file
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _share(item: str, envelope: dict) -> None:
    """Put the envelope in the profile's synced settings so its other devices unlock by themselves."""
    settings = _profile_settings()
    if settings is None:
        return
    try:
        settings.set(LICENCE_KEY + item, json.dumps(envelope, separators=(",", ":")))  # not money: a settings key
    except Exception:  # PendingOnHome (applies once the home confirms) or a read-only refusal: the file still unlocks here
        pass


def shared(theme: str) -> bool:
    """Whether the open profile's synced settings hold this theme's licence, so its other devices unlock by themselves."""
    settings = _profile_settings()
    try:
        return bool(settings is not None and settings.get(LICENCE_KEY + theme))  # not money: a settings key
    except Exception:  # a profile that cannot read its settings shares nothing
        return False


def redeem(code: str, *, opener=None) -> str:
    """Exchange a one-time website code for the signed licence of the theme it was bought for, verify it, keep it on this
    computer and in the profile's settings. Returns the theme id the licence names."""
    supported, conf, check, profile = paid_themes(), store(), _verifier(), profile_id()
    if check is None:
        raise UnlockError("Unlocking opens with the next Lightning update.")
    if profile is None:
        raise UnlockError("Open the profile you want to unlock this on, then try again.")
    code = "".join(code.split()).upper()
    if not (8 <= len(code) <= 64):
        raise UnlockError("Paste the whole code.")  # never names an outside account (Play payments policy, r64)
    if not conf["keys"] or not conf["redeem_url"].startswith("https://"):
        raise UnlockError("Unlocking opens with the next Lightning update.")
    items = [{"item_id": name, "asset_version": version} for name, version in supported.items()]
    body = {"code": code, "items": items, "profile_id": profile}
    return _exchange(conf["redeem_url"], body, profile, {
        409: "This theme already unlocks 5 profiles. Write to hello@lightningeg.com to free one you no longer use.",
    }, "That code is used or expired. Ask for a fresh one where you got it.", opener=opener)


PLAY_PACKAGE = "com.lightningeg"  # the Play build's package name (the GitHub APK is org.lightning.app)
# The products as they are named in Play Console, which never renames one (owner, 2026-12-30): the theme's id
# and 01. The store's redeem-play function holds the same list (Lightning_website, handler.mjs PRODUCTS).
PLAY_PRODUCTS = {"christmas": "christmas01", "dendera": "dendera01", "papyrus": "papyrus01", "cotton": "cotton01", "nile": "nile01"}


def play_product(theme: str) -> str:
    """Google Play's product id for a theme."""
    return PLAY_PRODUCTS[theme]


def fetch_play(theme: str, token: str, profile: str | None, *, opener=None) -> tuple[list[str], dict]:
    """The Play build's purchase (NF-11B3), the part that waits on the network and touches no profile: ask the store for
    the signed licence and check it. `keep` stores it.

    Google Play's purchase token goes to the store's redeem-play function, which asks Google whether it is a paid, not
    refunded purchase of this theme; the licence it returns is this profile's, exactly as a website code's. One purchase
    per person (NF-10H): every profile opened with the buying Google account gets its own licence from the same token,
    up to 5 (owner, 2026-11-11). Returns (theme ids, licence)."""
    supported, conf, check = paid_themes(), store(), _verifier()
    if check is None or not conf["keys"] or not conf["play_redeem_url"].startswith("https://"):
        raise UnlockError("Unlocking opens with the next Lightning update.")
    if profile is None:
        raise UnlockError("Open the profile you want to unlock this on, then try again.")
    if theme not in supported or not (10 <= len(token) <= 1000):
        raise UnlockError("Update Lightning to wear this theme.")
    items = [{"item_id": name, "asset_version": version} for name, version in supported.items()]
    body = {"package_name": PLAY_PACKAGE, "product_id": play_product(theme), "purchase_token": token, "items": items,
            "profile_id": profile}
    return _fetch(conf["play_redeem_url"], body, profile, {
        402: "The payment is not finished yet. It unlocks when Google Play confirms it.",
        409: "This purchase already unlocks 5 profiles.",
        410: "This purchase was refunded or cancelled.",
    }, "Google Play does not know this purchase.", opener=opener)


def _post(url: str, body: dict, refusals: dict[int, str], refused: str, *, opener=None):
    """POST JSON to the store and read its JSON answer, wording each refusal for the person."""
    request = Request(url, data=json.dumps(body).encode(), method="POST", headers={"Content-Type": "application/json"})
    try:
        with (opener or urlopen)(request, timeout=15) as response:
            return json.loads(response.read(200_000))
    except HTTPError as exc:
        if exc.code in refusals:
            raise UnlockError(refusals[exc.code]) from exc
        if exc.code == 422:
            raise UnlockError("Update Lightning to wear this theme.") from exc
        if exc.code == 429:
            raise UnlockError("Too many tries. Wait a minute, then try again.") from exc
        if exc.code >= 500:
            raise UnlockError("The Lightning store is not answering right now. Try again in a few minutes.") from exc
        raise UnlockError(refused) from exc
    except (URLError, OSError, ValueError) as exc:
        raise UnlockError("Could not reach the Lightning store. Check the connection and try again.") from exc


def link_profile(code: str, *, opener=None) -> int:
    """Add the open profile to the website account that issued this one-time link code (NF-10H6, the account page's
    "Link the app"). The store then lists every theme a Google Play purchase unlocked on this profile under that
    account, owned through Play: the site wears it and gives codes for the buyer's other profiles. Nothing changes on
    this computer. Returns how many themes reached the account. The Play build never offers this (it never names the
    website)."""
    conf, profile = store(), profile_id()
    if profile is None:
        raise UnlockError("Open the profile you want to unlock this on, then try again.")
    code = "".join(code.split()).upper()
    if not (8 <= len(code) <= 64):
        raise UnlockError("Paste the whole code.")  # never names an outside account (Play payments policy, r64)
    if not conf.get("link_url", "").startswith("https://"):
        raise UnlockError("Unlocking opens with the next Lightning update.")
    answer = _post(conf["link_url"], {"code": code, "profile_id": profile}, {
        409: "This profile is linked to another website account.",
    }, "That code is used or expired. Get a fresh one from your account page.", opener=opener)
    items = answer.get("items") if isinstance(answer, dict) else None
    if not isinstance(answer, dict) or answer.get("linked") is not True or not isinstance(items, list):
        raise UnlockError("The Lightning store is not answering right now. Try again in a few minutes.")
    return len(items)


def _exchange(url: str, body: dict, profile: str, refusals: dict[int, str], refused: str, *, opener=None) -> str:
    """Ask the store for this profile's licence, check it, keep it. Returns the theme id it names."""
    return keep(*_fetch(url, body, profile, refusals, refused, opener=opener))


def _fetch(url: str, body: dict, profile: str, refusals: dict[int, str], refused: str, *, opener=None) -> tuple[list[str], dict]:
    """POST to the store and verify the signed licence it returns for this profile. Reads no ledger and keeps nothing,
    so it can run away from the page that asked. `refusals` words the store's own refusals; `refused` is any other 4xx."""
    supported, conf = paid_themes(), store()
    InvalidCosmeticLicense, verify_license = _verifier()
    envelope = _post(url, body, refusals, refused, opener=opener)
    try:
        names = [name for name, _ in verify_license(envelope, conf["keys"], supported, expected_profile=profile).items]
    except InvalidCosmeticLicense as exc:
        if str(exc).startswith("Update Lightning: unsupported"):  # signed, but names an item this app does not carry
            raise UnlockError("Update Lightning to wear this theme.") from exc
        raise UnlockError("The store’s answer did not verify. Update Lightning and try again.") from exc
    names = [n for n in names if n in supported]
    if not names:
        raise UnlockError("Update Lightning to wear this theme.")
    return names, envelope


def keep(names: list[str], envelope: dict) -> str:
    """Keep a checked licence on this device and in the open profile's settings. Returns the theme id it names."""
    _save(envelope)
    for name in names:
        _share(name, envelope)
    return names[0]
