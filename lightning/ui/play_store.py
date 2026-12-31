"""Themes sold through Google Play Billing in the Play build (NF-11B3).

The Play build hands `profile_app(billing=…)` an object with this shape (`AndroidBilling` in the Android app's
lightning_android.py, over `BillingBridge.java`); the GitHub APK and the PC hand None and sell on the website. Play
owns the money and the price; the store's redeem-play function turns a purchase into the same signed licence a website
code gives (`entitlements.redeem_play`), so wearing a theme works exactly as before. Nothing here touches money in
the ledger.
"""
from __future__ import annotations

import threading
import time
from typing import Protocol

from .entitlements import UnlockError, fetch_play, keep, owned, paid_themes, play_product, profile_id


class PlayBilling(Protocol):
    def prices(self, ids) -> dict[str, str]: ...          # Play's formatted price per product id
    def problem(self) -> str: ...                         # how the last prices() went, in BillingBridge's codes
    def buy(self, product: str, profile_id: str) -> bool: ...  # opens Play's sheet; False when Play cannot now
    def purchases(self) -> list[dict]: ...                # [{"product", "token", "state": purchased|pending|unknown}]
    def take_result(self) -> str: ...                     # how the last sheet ended: ok, cancelled, error or ""


PASSING = {"C-1", "C2", "C6", "C12", "Q-1", "Q2", "Q6", "Q12"}  # Google: worth asking again at once
PHONE = {"C3", "C-2", "Q3", "Q-2"}  # Google Play itself is old, signed out or not allowed to sell here


def reading(problem: str) -> tuple[str, str]:
    """(why there is no price, a short code for a screenshot) from the bridge's words: "unsold" when Google answered and
    sells none of what was asked, "phone" when its app cannot sell on this phone, else "silent". "Q0 nile=3" is "Q0-3"."""
    step, *missing = problem.split()
    reasons = sorted({part.partition("=")[2] for part in missing})
    why = "unsold" if step == "Q0" else "phone" if step in PHONE else "silent"
    return why, "-".join([step, *reasons])


class PlayDesk:
    """Asks Google Play and the store away from the pages (BT-12BA): Play can take 4 seconds a call and the store 15, and
    every page waits for the one before it. `ask` starts one round in its own thread, which reads no ledger; `collect`
    keeps what came back, on the page's own thread. A round starts when a profile opens, so a purchase is confirmed to
    Google (who refunds an unconfirmed one after 3 days) without anybody opening Settings."""
    FRESH = 60  # seconds an answer is good for; coming back from Play's sheet always asks again
    SETTLE = 600  # seconds after which any page asks again: a cash payment may finish, or a lost connection return, later

    def __init__(self, billing: PlayBilling):
        self.billing = billing
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._forget("")

    def _forget(self, profile: str) -> None:
        self.profile, self.answered_at = profile, None
        self.prices: dict[str, str] = {}
        self.trouble = ("silent", "N")  # why no price came: `reading`; N until Google is asked
        self.pending: list[str] = []
        self._licences: list[tuple[list[str], dict]] = []
        self._messages: list[str] = []
        self.unlocked: list[str] = []
        self._told: set[str] = set()

    @property
    def waiting(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def answered(self) -> bool:
        return self.answered_at is not None

    def wait(self, seconds: float = 20) -> None:
        if self._thread is not None:
            self._thread.join(seconds)

    def tend(self) -> None:
        """Every page of an open profile: keep what came back, and ask for a profile not asked about yet, or not lately.
        Asking once per start left a payment that finished later unconfirmed until Settings was opened, and Google
        refunds it after 3 days."""
        profile = profile_id()
        old = self.answered_at is not None and time.monotonic() - self.answered_at >= self.SETTLE  # not money
        if profile and (profile != self.profile or old):
            self.collect()
            self.ask()
        else:
            self.collect()

    def ask(self, *, again: bool = False) -> None:
        """Start a round for the open profile, unless one is running or the last answer is still fresh."""
        profile, mine = profile_id(), owned()
        if self.waiting or not profile:
            return
        with self._lock:
            if profile != self.profile:
                self._forget(profile)
            elif not again and self.answered_at is not None and time.monotonic() - self.answered_at < self.FRESH:  # not money
                return
        self._thread = threading.Thread(target=self._round, args=(profile, mine), name="play-store", daemon=True)
        self._thread.start()

    def _round(self, profile: str, mine: frozenset[str]) -> None:
        supported = paid_themes()
        licences, pending, messages, got = [], [], [], set(mine)
        try:
            purchases = self.billing.purchases()
        except Exception:  # noqa: BLE001 - Play not answering: nothing to settle now
            purchases = []
        themes = {play_product(name): name for name in supported}
        for purchase in purchases:
            theme = themes.get(purchase.get("product", ""))
            if theme is None or theme in got:
                continue
            if purchase.get("state") == "pending":
                pending.append(theme)
            elif purchase.get("state") == "purchased":
                try:
                    names, envelope = fetch_play(theme, purchase.get("token", ""), profile)
                    licences.append((names, envelope))
                    got.update(names)
                except UnlockError as exc:
                    messages.append(str(exc))
        wanted = [name for name in supported if name not in got]
        prices, trouble = self._ask_prices(wanted)
        if trouble[1] in PASSING:
            prices, trouble = self._ask_prices(wanted)
        with self._lock:
            if profile == self.profile:  # the person may have opened another profile meanwhile
                self._licences.extend(licences)
                self.prices, self.trouble, self.pending, self._messages = prices, trouble, pending, messages
                self.answered_at = time.monotonic()

    def _ask_prices(self, wanted: list[str]) -> tuple[dict[str, str], tuple[str, str]]:
        """Google Play's prices, and why there are none."""
        if not wanted:
            return {}, ("", "")
        try:
            answer = self.billing.prices([play_product(name) for name in wanted])
            prices = {name: answer[play_product(name)] for name in wanted if answer.get(play_product(name))}
            return prices, ("", "") if prices else reading(self.billing.problem() or "?")
        except Exception as broken:  # noqa: BLE001 - no prices: the library says so, with the fault's name
            return {}, ("silent", type(broken).__name__)

    def collect(self) -> None:
        """Keep the licences that came back for the open profile; `unlocked` holds them until Settings says so."""
        with self._lock:
            if profile_id() != self.profile:
                return
            licences, self._licences = self._licences, []
        for names, envelope in licences:
            try:
                self.unlocked.append(keep(names, envelope))
            except OSError:  # no room or no permission: the next round brings the same licence again
                self.answered_at = None

    @property
    def has_message(self) -> bool:
        return any(m not in self._told for m in self._messages)

    def take_news(self) -> tuple[list[str], str]:
        """(themes unlocked, first message) since Settings last asked. A refusal is said once a visit: Play reports the
        same refunded purchase every time it is asked."""
        self.collect()
        unlocked, messages = self.unlocked, [m for m in self._messages if m not in self._told]
        self._told.update(self._messages)
        self.unlocked, self._messages = [], []
        return unlocked, messages[0] if messages else ""

    def offers(self) -> dict[str, str]:
        """Play's price for each paid theme not owned yet; a theme Play has no price for is not offered."""
        mine = owned()
        return {k: v for k, v in self.prices.items() if k not in mine}
