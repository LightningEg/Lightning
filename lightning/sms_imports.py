"""Bank SMS into the ledger, reviewed (milestone 3).

`parse_sms` reads one bank message into a proposed transaction, or None when it is not one (a one-time code, a
declined payment, an offer). `SmsImportService.read` turns new messages into rows of the reviewed bank import
(`bank_imports.BankImportService.stage`), one batch per account, on the same review screen as a CSV statement, with
its duplicate checks. A message Lightning is sure about saves itself through that review's own post (NF-7AO, owner
2026-11-09), marked and undoable; everything else waits for the owner there.

An account is found by the last four digits the bank names ("…0285"); the first time, the owner says which
account they belong to and Lightning remembers. Messages read before are skipped by their fingerprint. The
patterns follow the owner's CIB and NBE messages (Arabic, `tests/fixtures/bank_sms.json`); each bank is added
from its samples.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Protocol

from lightning.core.dates import now as app_now, today, wall_now
from lightning.core.errors import ValidationError
from lightning.foreign_amounts import pounds

ENDINGS_KEY = "sms_account_endings"   # {"0285": account_id}
SEEN_KEY = "sms_seen"                  # messages already read, newest last: "fp" (text only) or "fp@ms" (inbox)
WAITING_KEY = "sms_waiting"            # parsed messages whose account ending is not known yet
UNREAD_KEY = "sms_unread"              # messages with an amount that no rule could read: never dropped unseen
LAST_READ_KEY = "sms_last_read_ms"     # the phone's inbox is read from here on
QUIET_KEY = "sms_quiet_senders"        # {"Vodafone365": dismissals}: senders whose unreadable messages are offers
STATED_KEY = "sms_stated_balances"     # {account_id: {"date", "balance"}}: the newest balance a bank message stated
BANK_SENDERS_KEY = "sms_bank_senders"  # senders that sent a message a rule read: never made quiet
SKIPPED_KEY = "sms_skipped"            # the last MAX_SKIPPED messages not taken: amount, day, shop and why, never the text
MAX_SKIPPED = 30
SAVED_KEY = "sms_saved"                # the last MAX_SAVED messages that saved themselves (NF-7AO2), newest last
SAVE_MODE_KEY = "sms_save_mode"
SAVE_MODES = ("review", "classified", "known")
MAX_SAVED = 30
SHARED = "Shared"  # the sender of a message another app shared in: it can be anyone, so it is reviewed, never auto-saved
QUIET_AFTER = 2                        # dismissing this many of a sender's unreadable messages quiets it
MAX_UNREAD = 200
OVERLAP_MS = 10 * 60 * 1000            # the inbox is re-read this far before the cursor: late arrivals are not lost
PAIR_MINUTES = 30                      # an own transfer's two messages arrive within this
FIRST_LOOK_DAYS = 30                   # the first read goes this far back
PERSON = re.compile(r"^\+?\d{7,}$")     # a phone number: a person, not a bank's sender name or short code
SALARY_ENDING = "salary"               # the salary message names no account: its own remembered choice
MAX_SEEN = 5000
MAX_TEXT = 1000

# Arabic digits plus the Arabic decimal mark (U+066B) and thousands mark (U+066C) as plain ASCII
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")
_NUM = r"([\d,]+(?:\.\d{1,2})?)"
_CUR = r"(?:EGP|جم|ج\.م\.?|جنيه)"
_AMOUNT = _CUR + r"?\s*" + _NUM + r"\s*" + _CUR + r"?"
# Another currency a message may name (a card used abroad): kept for the person, never read as pounds.
# The second group is read in capitals only: "try 4821" is words and a code, never lira.
_FOREIGN = (r"(?:USD|EUR|GBP|SAR|AED|KWD|QAR|CHF|CAD|(?-i:AUD|BHD|CNY|CZK|DKK|GEL|HKD|HUF|INR|JOD|JPY|KRW|LBP|MAD|MYR|NOK|NZD|"
            r"OMR|PLN|RUB|SEK|SGD|THB|TND|TRY|ZAR))")
# An amount in pounds or in another currency: (currency before, number, currency after); NF-7AK3 card purchases.
_MONEY = r"(?:(" + _CUR + "|" + _FOREIGN + r")\s*)?" + _NUM + r"\s*(" + _CUR + "|" + _FOREIGN + r")?"
_ANY_MONEY = (r"(?:(?P<c1>" + _CUR + "|" + _FOREIGN + r")\s*(?P<n1>[\d,]+(?:\.\d{1,2})?)|(?P<n2>[\d,]+(?:\.\d{1,2})?)\s*(?P<c2>"
              + _CUR + "|" + _FOREIGN + "))")
# What is left after a payment ("Available balance EGP 3,792.36", "رصيدك الحالي 1500 جنيه"): never the payment itself.
_LEFT = re.compile(r"(?:\w*رصيد\S*|المتاح|\bbalance|\bavl\.?\s*bal\.?|\bavailable(?:\s+limit)?)(?:\s+(?:المتاح|الحالي|المتبقي|هو|is|now))*"
                   r"\s*:?\s*(?:" + _CUR + r"\s*-?[\d,]+(?:\.\d+)?|-?[\d,]+(?:\.\d+)?\s*" + _CUR + ")", re.IGNORECASE)
_ENDING = r"(?:(?:المنتهية|المنتهي)\s*ب[ـ]?|رقم)\s*[*•xX]*\s*(\d{4})"
_TIME = r"(\d{1,2}:\d{2}(?:\s*[AaPp][Mm]\b)?)"
_CLOCK = r"(?:\s*(?:الساع[هة])?\s*" + _TIME + r")?"
# A code or password: such a message is never kept, shown or sent, whatever else it says.
_CODE_WORDS = (r"\b(?:o[. -]?t[. -]?p|pin|passcode|password|verification|authentication|cvv|cvc)\b|"
                     r"one[ -]?time|(?:security|confirm(?:ation)?|activation|authori[sz]ation|login|access|validation|verify)[ -]code|"
                     r"\bcode\b.{0,24}\d{4,8}\b|\b\d{4,8}\b.{0,24}\bcode\b|do not share|never share|"
                     r"\b(?:use|enter|type|submit) ?[:-]? ?\d{4,8}\b|\bto (?:approve|verify|authorize|confirm)\b|"
                     r"\b(?:never|do not|don't) disclose\b|(?:استخدم|أدخل|ادخل|اكتب) ?[:-]? ?\d{4,8}\b|"
                     r"لتأكيد (?:عملية|معاملة|الشراء)|للتحقق من|\bstatement is ready\b|كشف حسابك جاهز|"
                     r"كود|رمز|الرقم ?السري|كلم[ةه] ?(?:السر|المرور)|لا ?تشارك")
_DECLINED_WORDS = r"رفض|مرفوض|لم ?تتم|declined|was not|unsuccessful|غير ?ناجح"
_CODE = re.compile(_CODE_WORDS, re.IGNORECASE)
_DECLINED = re.compile(_DECLINED_WORDS, re.IGNORECASE)
_IGNORE = re.compile(_CODE_WORDS + "|" + _DECLINED_WORDS, re.IGNORECASE)
BANK_PHONES = {"19666": "CIB", "19623": "NBE"}


# Shared by the Android provider query and the Python boundary. Exact sender IDs only.
FINANCIAL_SENDERS = (*BANK_PHONES, "CIB", "NBE", "BANK-ALAHLY", "BANKALAHLY", "BANQUE MISR",
                     "QNB", "QNB-AA", "VF-CASH", "VODAFONE CASH", "VODAFONECASH", "ORANGE CASH",
                     "ETISALAT CASH", "E& CASH", "WE PAY", "TELDA")
# The same senders as people know them, for "Banks it reads" on From SMS.
READS = {"CIB": ("CIB", "19666"), "National Bank of Egypt": ("NBE", "BANK-ALAHLY", "BANKALAHLY", "19623"),
         "Banque Misr": ("BANQUE MISR",), "QNB": ("QNB", "QNB-AA"),
         "Vodafone Cash": ("VF-CASH", "VODAFONE CASH", "VODAFONECASH"), "Orange Cash": ("ORANGE CASH",),
         "e& Cash": ("ETISALAT CASH", "E& CASH"), "WE Pay": ("WE PAY",), "Telda": ("TELDA",)}


def financial_sender(sender: str) -> bool:
    return bool(sender and sender.isascii() and sender.upper() in FINANCIAL_SENDERS)


# A bank's own warning at the end of a payment message: "Never share your OTP", "لا تشارك الرقم السري مع أحد".
# These read text whose spaces are already single, so one literal space is enough (and a long run cannot slow them).
_ADVICE = re.compile(r"(?:^|(?<=[.!,،؛;])) ?(?:please |برجاء )?(?:never|do not|don't|لا ?(?:تشارك|تفصح|تعطي?|ترسل)|عدم ?(?:مشاركة|الإفصاح))"
                     r"\b[^.!؛;\d]*(?:[.!؛;]|$)", re.IGNORECASE)
_DONE = re.compile(r"\bcard\b.{0,40}?\bwas (?:charged|used for|debited)|تم ?(?:سحب|خصم|شراء|إضافة|اضافة|تنفيذ)", re.IGNORECASE)
_SHOP_NAME = re.compile(r"(?:\bat|\bin|عند|لدى) (?:(?!https?:)[^.!؛;*%]){1,60}? (?=(?:on|يوم|في|بتاريخ) ?\d)", re.IGNORECASE)
_SHOP_SITE = re.compile(r"(?:(?<=\bat )|(?<=\bin )|(?<=عند )|(?<=لدى ))www\.", re.IGNORECASE)


def _payment_part(flat: str) -> str:
    """A payment that already happened, without the bank's warning after it and with a shop's "www." read as its name.
    A message that could still carry a code comes back whole: a number nothing explains, or no finished payment."""
    if not _DONE.search(flat):
        return flat
    kept = " ".join(_ADVICE.sub(" ", flat).split())
    return flat if _unexplained_number(kept) else _SHOP_SITE.sub("", kept)


def _unexplained_number(flat: str) -> bool:
    """Four digits or more that are no date, time, amount, card ending or the bank's own number: they could be a code."""
    plain = re.sub(r"\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?|\d{1,2}:\d{2}|" + _ANY_MONEY.replace("(?P<c1>", "(?:").replace("(?P<n1>", "(?:")
                   .replace("(?P<n2>", "(?:").replace("(?P<c2>", "(?:") + "|" + _ENDING
                   + r"|(?:ending|no\.?)\s*(?:with|in)?\s*[*xX•]*\s*\d{4}|[*xX•]+\s*\d{4}|" + "|".join(BANK_PHONES), " ",
                   flat.translate(_DIGITS), flags=re.IGNORECASE)
    return bool(re.search(r"\d{4,}", plain))


def _normalized(text: str) -> str:
    """One line without Arabic diacritics and formatting controls, so nothing hides from a check."""
    return " ".join(re.sub(r"[ـ\u064b-\u065f\u200b-\u200f\u202a-\u202e\ufeff]", "", text).split())


def excluded_sms(text: str) -> bool:
    # Check the whole message before any truncation.
    if not text or len(text) > MAX_TEXT:
        return True
    checked = _payment_part(_normalized(text))
    # A finished payment's shop may be called Duty Free or Big Win: only the bank's own words make a message an offer.
    return bool(_IGNORE.search(checked) or is_offer(_SHOP_NAME.sub(" ", " ".join(checked.split())) if _DONE.search(checked) else checked))


@dataclass(frozen=True)
class SmsTransaction:
    kind: str            # "withdrawal" (cash), "purchase", "transfer_out", "transfer_in", "salary"; "money_out" or
                         # "money_in" when only the general rule read it
    amount: Decimal      # positive; `signed` gives the ledger's sign
    ending: str          # the account's or card's last four digits, or SALARY_ENDING
    when: str            # ISO date and time, from the message or when it arrived
    place: str = ""      # merchant, ATM, or who sent or received a transfer
    reference: str = ""
    balance: Decimal | None = None
    bank: str = ""
    sure: bool = True    # False when only the general rule read it: the review says to check it
    text: str = ""       # the message itself, shown beside its row on the review (IV-3AU 3AU2)
    currency: str = ""   # NF-7AK3: the shop's currency when not pounds; `amount` is in it until `read` converts it
    paid: str = ""       # after conversion: what was paid, "USD 12.99"; `amount` is then its pound equivalent

    receipt: str = ""    # distinguishes equal purchases in separate inbox reads

    @property
    def inflow(self) -> bool:
        return self.kind in ("transfer_in", "salary", "money_in")

    @property
    def signed(self) -> Decimal:
        return self.amount if self.inflow else -self.amount


def _amount(text: str | None, *, allow_zero: bool = False) -> Decimal | None:
    try:
        value = Decimal((text or "").replace(",", ""))
    except InvalidOperation:
        return None
    return value if value > 0 or (allow_zero and value == 0) else None


def _when(day: str | None, clock: str | None, received: datetime, *, month_first: bool = False) -> str:
    """dd/mm/yy, dd-mm-yyyy, or mm-dd without a year (NBE's InstaPay), and hh:mm; the arrival time when the
    message has none. A date without a year is the latest one not after the message arrived."""
    hour, minute = received.hour, received.minute
    if clock:
        typed = tuple(int(p) for p in re.findall(r"\d+", clock))
        if typed[0] <= 12 and (half := clock.rstrip()[-2:].lower()) in ("am", "pm"):  # 9:15 PM is 21:15, 12:05 AM is 00:05
            typed = (typed[0] % 12 + (12 if half == "pm" else 0), typed[1])
        if 0 <= typed[0] <= 23 and 0 <= typed[1] <= 59:  # 24:05 is no time: the arrival time instead
            hour, minute = typed
    if day:
        parts = [int(p) for p in re.split(r"[/-]", day)]
        try:
            if len(parts) == 3:
                d, m, y = parts
                moment = datetime(y + 2000 if y < 100 else y, m, d, hour, minute)
                if moment.date() <= received.date() + timedelta(days=1):  # a payment is never dated after its message
                    return moment.isoformat(timespec="minutes")
            if len(parts) == 2:
                m, d = parts if month_first else parts[::-1]
                moment = datetime(received.year, m, d, hour, minute)
                if moment.date() > received.date():
                    moment = moment.replace(year=received.year - 1)
                return moment.isoformat(timespec="minutes")
        except ValueError:
            pass
    return received.replace(hour=hour, minute=minute, second=0, microsecond=0).isoformat(timespec="minutes")


def _currency(before: str | None, after: str | None) -> str:
    """The foreign code a card message names around its amount, or "" for pounds."""
    return next((code.upper() for code in (before, after) if code and re.fullmatch(_FOREIGN, code.upper())), "")


def _place(raw: str | None) -> str:
    """A merchant as the bank pads it ("Uber                  Dow"): the name, without the city code."""
    parts = [p for p in re.split(r"\s{2,}", (raw or "").strip(" ,")) if p]
    if len(parts) > 1 and len(parts[-1]) <= 4:
        parts = parts[:-1]
    return " ".join(" ".join(parts).split())


def _clean(text: str) -> str:
    return " ".join(text.translate(_DIGITS).replace("،", ",").split())


def parse_sms(text: str, *, sender: str = "", received: datetime | None = None) -> SmsTransaction | None:
    """One bank message as a proposed transaction, or None when it moves no money (a code, a declined payment,
    an offer). Patterns: CIB and NBE in Arabic (`tests/fixtures/bank_sms.json` holds a sample of each)."""
    received = received or app_now()
    body = (text or "").translate(_DIGITS).replace("،", ",")[:MAX_TEXT]  # spaces kept: they bound merchants
    flat = " ".join(body.split())
    if not flat or excluded_sms(text):
        return None
    bank = next((name for phone, name in BANK_PHONES.items() if phone in flat), "")
    bank = bank or next((name for name in BANK_PHONES.values() if sender.upper().startswith(name)), "") \
        or ("CIB" if "CIB" in flat.upper() else sender)
    # A credit card's "available limit" is what it may still spend, not money held: never read as a balance.
    balance_match = re.search(r"(?:الرصيد\s*المتاح|المتاح|available\s+balance|avl\.?\s*bal\.?|(?<!limit\s)balance)"
                              r"\s*:?\s*" + _AMOUNT, flat, re.IGNORECASE)
    balance = _amount(balance_match.group(1), allow_zero=True) if balance_match else None
    on = r"(?:في|بتاريخ|يوم)\s*(\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?)" + _CLOCK

    # A debit card. CIB: "تم سحب مبلغ EGP 5000.00 من بطاقة الخصم المباشر المنتهية بـ **1234 من <ATM> في
    # 04/10/26 19:28" (cash). NBE: "تم خصم 147.87 EGP من بطاقة الخصم المباشر رقم 1234 عند <merchant> يوم
    # 06/10/26 الساعه 11:13 المتاح 3792.36EGP" (a purchase).
    # A card used abroad or online names its own currency ("تم خصم مبلغ USD 12.99 …"): NF-7AK3.
    card = re.search(r"تم\s*(سحب|خصم|شراء)\s*(?:مبلغ)?\s*" + _MONEY + r"\s*من\s*بطاقة.*?" + _ENDING +
                     r"\s*(?:(?:من|لدى|في|عند)\s+(.+?))?\s*" + on, body, re.S)
    if card:
        verb, before, raw, after, ending, place, day, clock = card.groups()
        amount = _amount(raw)
        if amount is None:
            return None
        currency = _currency(before, after)
        return SmsTransaction("withdrawal" if verb == "سحب" and not currency else "purchase", amount, ending,
                              _when(day, clock, received), _place(place), balance=balance, bank=bank,
                              sure=not currency, currency=currency)

    # InstaPay, CIB: "تم تنفيذ تحويل لحظي بمبلغ 2000.00 جم من حسابك المنتهي بـ ****1234 برقم مرجعي ab12 بتاريخ
    # 01-10-2026 11:05" (out), "… إلى حسابك المنتهي بـ ****1234 من <name> برقم مرجعي …" (in).
    cib = re.search(r"تحويل\s*لحظي\s*بمبلغ\s*" + _AMOUNT + r"\s*(من|إلى|الى)\s*حسابك\s*" + _ENDING +
                    r"\s*(?:من\s+(.+?)\s+)?(?:برقم\s*مرجعي\s*([0-9A-Za-z]+))?\s*" + on, flat)
    if cib:
        raw, direction, ending, who, reference, day, clock = cib.groups()
        amount = _amount(raw)
        if amount is None:
            return None
        return SmsTransaction("transfer_out" if direction == "من" else "transfer_in", amount, ending,
                              _when(day, clock, received), (who or "").strip(), reference or "",
                              balance, bank)

    # InstaPay, NBE: "تم إضافة تحويل لحظي لحسابكم رقم 1234 بمبلغ 30.00 جم من <name> رقم مرجعي 1586 يوم 10-05
    # الساعة 11:16" (in; the date is month-day), "تم تنفيذ تحويل لحظي من حسابكم رقم 1234 بمبلغ … جم إلى <name> …"
    nbe = re.search(r"تم\s*(إضافة|اضافة|تنفيذ)\s*تحويل\s*لحظي\s*(?:لحساب\S*|من\s*حساب\S*)\s*" + _ENDING +
                    r"\s*بمبلغ\s*" + _AMOUNT + r"\s*(?:من|إلى|الى)\s+(.+?)\s+(?:ب?رقم\s*مرجعي\s*([0-9A-Za-z]+))?\s*"
                    + on, flat)
    if nbe:
        verb, ending, raw, who, reference, day, clock = nbe.groups()
        amount = _amount(raw)
        if amount is None:
            return None
        return SmsTransaction("transfer_out" if verb == "تنفيذ" else "transfer_in", amount, ending,
                              _when(day, clock, received, month_first=True), who.strip(), reference or "",
                              balance, bank)

    # A card in English (NF-7AK1): "Your debit card ending with 1234 was charged EGP 250.00 at TALABAT on 08/11/26
    # at 21:15", "Your credit card ending 5678 was used for EGP 1,250.00 at AMAZON.EG on 08/11 20:01". Common
    # wordings, not yet checked against a real message: read, but marked to check (sure=False) until a sample is.
    english = re.search(r"(debit|credit)?\s*card\s*(?:ending|no\.?)\s*(?:with|in)?\s*[*xX•]*\s*(\d{4})\s*was\s*"
                        r"(?:charged|used\s*for|debited(?:\s*with)?)\s*(?:with\s*)?(EGP|" + _FOREIGN + r")\s*" + _NUM +
                        r"\s*(?:at|in)\s+(.+?)\s+on\s+(\d{1,2}/\d{1,2}(?:/\d{2,4})?)(?:\s*(?:at)?\s*" + _TIME + ")?",
                        flat, re.IGNORECASE)
    if english:
        _card, ending, cur, raw, place, day, clock = english.groups()
        amount = _amount(raw)
        if amount is None:
            return None
        return SmsTransaction("purchase", amount, ending, _when(day, clock, received), _place(place),
                              balance=balance if (_card or "").lower() != "credit" else None, bank=bank, sure=False,
                              currency=_currency(cur, None))

    # Salary, CIB: "عميلنا العزيز لقد تم تحويل مبلغ EGP19,584.66 على حسابكم لدينا من جهة العمل"
    salary = re.search(r"تحويل\s*مبلغ\s*" + _AMOUNT + r"\s*(?:على|الى|إلى)\s*حساب\S*.*?جهة\s*العمل", flat)
    if salary:
        amount = _amount(salary.group(1))
        if amount is None:
            return None
        return SmsTransaction("salary", amount, SALARY_ENDING, _when(None, None, received), "Salary", bank=bank)
    return _general(flat, received, balance, bank, sender)


_OUT_WORDS = (r"(خصم|سحب|شراء|سداد|دفع|مدفوعات|تحويل\s*لحظي\s*من|تحويل\s*من\s*حساب|debited|withdraw\w*|purchase|paid|spent|"
              r"sent|charged|used\s+for)")
_IN_WORDS = r"(إضافة|اضافة|إيداع|ايداع|استلام|استرداد|لحسابكم|إلى\s*حسابك|الى\s*حسابك|credited|received|deposit\w*|refund\w*)"


# A payment taken back ("تم إلغاء عملية خصم", "purchase was reversed"): its words name the payment, so which way the
# money went is the person's to say. Kept on From SMS, never read as spending.
_REVERSED = re.compile(r"عكس|(?:تم|جرى)\s*(?:إلغاء|الغاء)|\breversed\b|\breversal\b|\bcancell?ed\b", re.IGNORECASE)
# An offer, not a payment (owner, 2026-11-01: Nawy and Vodafone offers were kept as bank messages): a link, a dial
# code, or the words offers use. A bank's own payment message carries none of these; a known pattern still reads it.
_AR_START = r"(?<![\u0600-\u06FF])(?:و|ب|ل|ف)?(?:ال)?"  # an Arabic word's start, with its usual prefixes: not inside معرض
_PROMO = re.compile(r"(https?://|www\.|\.link/|\*\d{2,}#|\boffers?\b|\bpromo|\brefer\b|\binvite|limited time|\bwin\b|"
                    r"\bfree\b|cashback|" + _AR_START + r"(?:عرض|عروض|باق[ةه]|باقتك|اشتراك|اشترك|اشحن|شحن\s*رصيد|هدي[ةه]|"
                    r"بلاش|مجان|اربح|كوبون|اكسب|استمتع)|خصم\s*\d+\s*%|\d+\s*%\s*خصم)", re.IGNORECASE)
# Something that says money moved in an account, a card or a wallet.
_ACCOUNTISH = re.compile(_OUT_WORDS + "|" + _IN_WORDS + r"|حساب|بطاق[ةه]|محفظ|الرصيد|رصيدك|عملية|account|card|wallet|"
                         r"balance|transaction|" + "|".join(BANK_PHONES), re.IGNORECASE)


def is_offer(text: str) -> bool:
    return bool(_PROMO.search(_clean(text or "")))


def looks_like_money(text: str) -> bool:
    """A message the owner should see even when no rule reads it: an amount with a currency, said about an account,
    a card or a wallet, and not an offer. Codes, declined payments, adverts and bundles are not money."""
    if excluded_sms(text):
        return False
    flat = _clean(text)
    return bool(re.search(_ANY_MONEY, flat) and _ACCOUNTISH.search(flat))


def financial_message(sender: str, text: str, received: datetime) -> bool:
    """Allow only financial content into a review or a paired profile's command."""
    if looks_like_money(text):
        return True
    try:
        return parse_sms(text, sender=sender, received=received) is not None
    except (ValueError, ArithmeticError, IndexError, OverflowError):
        return False


def prefill(text: str) -> dict:
    """What a kept message (one no rule read) can still fill on the Add sheet: its first amount with a currency,
    which way the money went when the words say, the message's own date and the shop after "at / عند / لدى". The
    currency is "" for pounds and its code for another known one. The person checks the rest; nothing is saved."""
    flat = _clean(text or "")
    money = re.search(_ANY_MONEY, _LEFT.sub(" ", flat)) or re.search(_ANY_MONEY, flat)
    amount = currency = ""
    if money:
        try:
            amount = format(Decimal((money.group("n1") or money.group("n2")).replace(",", "")), "f")
        except (InvalidOperation, AttributeError):
            amount = ""
        code = (money.group("c1") or money.group("c2") or "").upper()
        currency = code if re.fullmatch(_FOREIGN, code) else ""
    inflow = bool(re.search(_IN_WORDS, flat, re.IGNORECASE)) and not re.search(_OUT_WORDS, flat, re.IGNORECASE)
    day = re.search(r"(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})(?:\D{0,12}?(\d{1,2}:\d{2}))?", flat)
    date = ""
    if day:
        try:
            date = _when(day.group(1), day.group(2), app_now())[:10]
        except ValueError:
            date = ""
    place = re.search(r"(?:عند|لدى|\bat)\s+(.+?)(?=\s+(?:يوم|في|on|using|with your|بتاريخ|\d)|$)", flat)
    return {"amount": amount, "kind": "in" if inflow else "out", "currency": currency, "date": date,
            "counterparty": _place(place.group(1)) if place else ""}


def skipped_facts(text: str, received: datetime, *, reason: str = "") -> dict | None:
    """What From SMS may remember about a message it did not take: its amount, day, shop and why, never its text. None
    when it carries (or could carry) a code or password, or names no amount. ``reason``: known already ("read")."""
    if not text or len(text) > MAX_TEXT:
        return None
    flat = " ".join(_ADVICE.sub(" ", _normalized(text)).split())  # the bank's own "never share your OTP" is not a code
    if _CODE.search(flat) or not reason and _unexplained_number(flat):
        return None
    found = prefill(flat)
    if not found["amount"]:
        return None
    why = reason or ("declined" if _DECLINED.search(flat) else "offer" if is_offer(flat) else "unclear")
    who = "" if re.search(r"\d{4}", found["counterparty"]) else found["counterparty"][:40]
    return {"id": fingerprint(text), "why": why, "who": who, "amount": found["amount"], "currency": found["currency"],
            "kind": found["kind"], "date": found["date"] or received.date().isoformat()}


_SKIPPED_SHAPE = {"id": r"[0-9a-f]{32}", "why": r"declined|offer|unclear|read", "who": r"(?!.*\d{4}).{0,40}",
                  "amount": r"\d{1,12}(?:\.\d{1,2})?", "currency": r"[A-Z]{0,3}", "kind": r"in|out",
                  "date": r"\d{4}-\d{2}-\d{2}"}


WALLET_PREFIX = "wallet-"
_WALLET_BRANDS = ((r"فودافون\s*كاش|vodafone\s*cash", "vodafonecash"), (r"اتصالات\s*كاش|etisalat\s*cash|e&\s*cash", "etisalatcash"),
                  (r"اورنج\s*كاش|أورنج\s*كاش|orange\s*cash", "orangecash"), (r"\btelda\b", "telda"), (r"\bwe\s*pay\b", "wepay"))


def wallet_key(flat: str, sender: str) -> str | None:
    """NF-7AK2: a wallet names no card ending, so the wallet itself is the key, asked once like an ending: its sender,
    else (a pasted message) the brand the words name. None when the message is not about a wallet."""
    if not re.search(r"محفظ|wallet|using\s+your\s+\w+\s+card", flat, re.IGNORECASE):
        return None
    slug = re.sub(r"[^a-z0-9]", "", (sender or "").lower())[:24]
    if len(slug) >= 2 and not PERSON.match(sender or ""):  # one wallet, one sender: its messages share the key
        return WALLET_PREFIX + slug
    for pattern, brand in _WALLET_BRANDS:  # pasted with no sender: the brand the words name
        if re.search(pattern, flat, re.IGNORECASE):
            return WALLET_PREFIX + brand
    return None


def wallet_name(key: str) -> str:
    """How a wallet key reads on screen: its brand, else the sender as it came."""
    names = {"vodafonecash": "Vodafone Cash", "etisalatcash": "e& cash", "orangecash": "Orange Cash", "telda": "Telda",
             "wepay": "WE Pay"}
    slug = key.removeprefix(WALLET_PREFIX)
    return names.get(slug, slug.upper())


def _general(flat: str, received: datetime, balance: Decimal | None, bank: str,
             sender: str = "") -> SmsTransaction | None:
    """The general rule, for a wording no bank pattern knows yet: an amount with its currency, an account or
    card ending, and words that say which way the money went. All three, or nothing."""
    pounds_in = re.compile(_CUR + r"\s*" + _NUM + r"|" + _NUM + r"\s*" + _CUR)
    paid = _LEFT.sub(" ", flat)
    money = pounds_in.search(paid)
    if money is None:  # the only pounds are the balance: in another currency the person enters what was paid
        found = re.search(_ANY_MONEY, paid)
        money = None if found and _currency(found.group("c1"), found.group("c2")) else pounds_in.search(flat)
    ending = re.search(r"(?:رقم|المنتهي\S*\s*ب[ـ]?|ending(?:\s*(?:with|in))?|[*xX•]{2,})\s*[*xX•]*\s*(\d{4})\b", flat,
                       re.IGNORECASE)
    out_word = re.search(_OUT_WORDS, flat, re.IGNORECASE)
    in_word = re.search(_IN_WORDS, flat, re.IGNORECASE)
    key = ending.group(1) if ending else wallet_key(flat, sender)
    if not money or not key or bool(out_word) == bool(in_word) or _PROMO.search(flat) or _REVERSED.search(flat):
        return None
    amount = _amount(money.group(1) or money.group(2))
    if amount is None:
        return None
    day = re.search(r"(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})(?:\D{0,12}?(\d{1,2}:\d{2}))?", flat)
    place = re.search(r"(?:عند|لدى|\bat|(?:الى|إلى)\s*التاجر)\s+(.+?)(?=\s+(?:يوم|في|on|using|with your|بتاريخ|\d)|\.|$)", flat)
    return SmsTransaction("money_in" if in_word else "money_out", amount, key,
                          _when(day.group(1) if day else None, day.group(2) if day else None, received),
                          place.group(1).strip() if place else "", balance=balance, bank=bank, sure=False)


def fingerprint(text: str) -> str:
    return hashlib.sha256(_clean(text or "").encode("utf-8")).hexdigest()[:32]


KIND_NOTES = {"withdrawal": "Cash withdrawal", "purchase": "Card purchase", "transfer_out": "InstaPay sent",
              "transfer_in": "InstaPay received", "salary": "Salary", "money_out": "Money out", "money_in": "Money in"}


class SmsSource(Protocol):
    """Where bank messages come from on a phone (the Android app's `SmsBridge`); tests use a fake."""

    def permission(self) -> str: ...            # "granted", "not_granted" or "unavailable"
    def request(self) -> None: ...              # show the system's permission question
    def since(self, after_ms: int) -> list[tuple[str, str, int]]: ...  # (sender, body, received ms), oldest first
    def take_shared(self) -> list[str]: ...     # texts shared into Lightning since last asked


class SmsImportService:
    """Reads bank messages into the bank import's review, one batch per account."""

    def __init__(self, db, settings, accounts, bank_imports, transactions=None):
        self.db, self.settings, self.accounts, self.bank_imports = db, settings, accounts, bank_imports
        self.transactions = transactions

    def _json(self, key: str, empty):
        try:
            value = json.loads(self.settings.get(key) or "null")
        except ValueError:
            return empty
        if key in (UNREAD_KEY, WAITING_KEY) and isinstance(value, list):
            # Hide old authentication messages immediately and drop them on the next queue write.
            return [row for row in value if isinstance(row, dict) and (not row.get("text") or not excluded_sms(row["text"]))]
        return value if isinstance(value, type(empty)) else empty

    def _hidden_rows(self) -> bool:
        """Whether a queue still stores a row that ``_json`` leaves out: an old login code goes with the next write."""
        for key in (UNREAD_KEY, WAITING_KEY):
            try:
                stored = json.loads(self.settings.get(key) or "[]")
            except ValueError:
                continue
            if isinstance(stored, list) and len(stored) != len(self._json(key, [])):
                return True
        return False

    @staticmethod
    def can_sync(sender, text, received, *, inbox):
        """Pasted and shared text have no authenticated sender. Inbox records must match the provider list."""
        if (inbox or sender not in ("", SHARED)) and not financial_sender(sender):
            return False
        return financial_message(sender, text, received)

    def endings(self) -> dict[str, int]:
        """Resolve saved account codes and legacy local ids to this database's ids."""
        result = {}
        for ending, value in self._json(ENDINGS_KEY, {}).items():
            text = str(value)
            account_id = int(text) if text.isdigit() else self.db.scalar("SELECT id FROM accounts WHERE code=?", (text,))
            if account_id is not None:
                result[str(ending)] = int(account_id)
        return result

    def account_for(self, ending: str) -> int | None:
        """The account a card or account ending was told to be (once, by the person), if it is still usable."""
        account_id = self.endings().get(ending)
        if account_id is None:
            return None
        usable = {a.id for a in self.accounts.list(active_only=True) if a.currency == "EGP"}
        return account_id if account_id in usable else None

    def facts_of_skipped(self, messages: list[tuple]) -> list[dict]:
        """Of messages about to be read, the ones that will not be taken, each with why. Ask before ``read``: after it
        every message is one read before."""
        seen = {mark.split("@")[0] for mark in self._json(SEEN_KEY, [])}
        found = []
        for sender, text, received, *extra in messages:
            again = fingerprint(text) in seen
            if again and extra:
                continue  # the inbox is read twice around its cursor: that is no missing message
            if again or not financial_message(sender, text, received):
                facts = skipped_facts(text, received, reason="read" if again else "")
                if facts:
                    found.append(facts)
        return found

    def note_skipped(self, items: list[dict]) -> None:
        """Remember them for "Something missing?", newest last. Only the listed facts, each in its exact shape."""
        good = [{part: str(item[part]) for part in _SKIPPED_SHAPE} for item in items if isinstance(item, dict)
                and all(re.fullmatch(shape, str(item.get(part, ""))) for part, shape in _SKIPPED_SHAPE.items())]
        if not good:
            return
        ids = {item["id"] for item in good}
        kept = [item for item in self._json(SKIPPED_KEY, []) if item.get("id") not in ids]
        rows = list({item["id"]: item for item in kept + good}.values())[-MAX_SKIPPED:]
        if rows != self._json(SKIPPED_KEY, []):
            self.settings.set(SKIPPED_KEY, json.dumps(rows, ensure_ascii=False))

    def skipped(self) -> list[dict]:
        """The messages not taken, newest first. One read before carries the ref of the transaction it became."""
        rows = []
        for item in reversed(self._json(SKIPPED_KEY, [])):
            ref = item["why"] == "read" and self.db.scalar(
                "SELECT t.ref FROM bank_import_rows r JOIN transactions t ON t.id=r.transaction_id AND t.status='POSTED' "
                "WHERE substr(json_extract(r.raw_json,'$.raw.\"SMS receipt\"'),1,32)=? ORDER BY r.id DESC LIMIT 1", (item["id"],))
            rows.append(item | {"ref": ref or "", "amount": Decimal(item["amount"])})
        return rows

    def mark_seen(self, text_fingerprint: str) -> None:
        """A message entered by hand on the Add sheet is read: the phone's inbox must not offer it again."""
        if not re.fullmatch(r"[0-9a-f]{32}(?:@[0-9]{1,19})?", text_fingerprint or ""):
            return
        seen = self._json(SEEN_KEY, [])
        kept = self._json(UNREAD_KEY, [])
        left = [m for m in kept if m.get("id") != text_fingerprint]
        known = text_fingerprint in seen or any(key.startswith(text_fingerprint + "@") for key in seen)
        missed = self._json(SKIPPED_KEY, [])
        still = [m for m in missed if m.get("id") != text_fingerprint]
        if not known or len(left) != len(kept) or len(still) != len(missed):
            with self.db.transaction():  # a kept message entered by hand leaves From SMS (it said: until you enter it)
                if len(still) != len(missed):
                    self.settings.set(SKIPPED_KEY, json.dumps(still, ensure_ascii=False))
                if not known:
                    self.settings.set(SEEN_KEY, json.dumps((seen + [text_fingerprint])[-MAX_SEEN:]))
                if len(left) != len(kept):
                    self.settings.set(UNREAD_KEY, json.dumps(left))

    def waiting(self) -> list[dict]:
        """Messages read whose account is not known yet, grouped by ending: [{"ending", "count", "total"}]."""
        groups: dict[str, dict] = {}
        for item in self._json(WAITING_KEY, []):
            group = groups.setdefault(item["ending"], {"ending": item["ending"], "count": 0, "kinds": set(),
                                                       "banks": set()})
            group["count"] += 1
            group["kinds"].add(item["kind"])
            if item.get("bank"):
                group["banks"].add(str(item["bank"]))
        return [dict(g, kinds=sorted(g["kinds"]), banks=sorted(g["banks"])) for g in groups.values()]

    def waiting_messages(self) -> list[dict]:
        """The same messages one by one, each with its signed amount and a key that names it until its account is said."""
        found = []
        for item in self._json(WAITING_KEY, []):
            message = _from_json(item)
            named = "\0".join(str(item.get(part, "")) for part in ("text", "when", "amount", "receipt"))
            found.append(item | {"key": hashlib.sha256(named.encode("utf-8")).hexdigest()[:20],
                                 "signed": message.signed, "inflow": message.inflow})
        return found

    def choices(self) -> list:
        """The accounts an ending can be: active EGP bank accounts first, then wallets (a bank's card is never cash
        at hand, so that is left out)."""
        usable = [a for a in self.accounts.list(active_only=True) if a.currency == "EGP"
                  and (a.account_type.value == "BANK" or (a.account_type.value == "CASH" and not a.cash_at_hand))]
        return sorted(usable, key=lambda a: a.account_type.value != "BANK")

    def guess(self, ending: str, banks: list[str]) -> int | None:
        """The account an ending most likely is, offered ready on From SMS and confirmed by one tap (never posted
        unasked): the one whose saved last four digits are the ending, else the only bank account of the bank
        that sent the messages, else (no bank named) the only bank account there is."""
        options = self.choices()
        same = [a.id for a in options if (a.last4 or "").strip()[-4:] == ending and ending != SALARY_ENDING]
        if len(same) == 1:
            return same[0]
        bank_accounts = [a for a in options if a.account_type.value == "BANK"]
        names = {b.casefold() for b in banks if b}
        if names:
            of_bank = [a.id for a in bank_accounts if any(n in f"{a.institution} {a.name}".casefold().split()
                                                          or n == (a.institution or "").casefold() for n in names)]
            return of_bank[0] if len(of_bank) == 1 else None  # another bank's card is never guessed as this one
        return bank_accounts[0].id if len(bank_accounts) == 1 else None

    @staticmethod
    def _remember_balance(stated, account_id, found):
        if found.balance is None or found.kind == "salary" or re.search(r"limit|الحد", found.text, re.IGNORECASE):
            return
        prior = stated.get(str(account_id), {})
        if found.when >= prior.get("when", prior.get("date", "")):
            stated[str(account_id)] = {"date": found.when[:10], "when": found.when,
                                       "balance": format(found.balance, "f")}

    def balance_gaps(self) -> list[dict]:
        """Accounts whose ledger balance, on the day of the newest bank message that stated one, differs from it by
        more than a piastre: [{account_id, name, date, stated, ledger, difference}] (NF-7AP). Nothing is adjusted. An
        account with rows still waiting in a statement review is left out: the gap may be those rows."""
        waiting = {int(b["account_id"]) for b in self.bank_imports.waiting_all()}
        names = {a.id: a.name for a in self.accounts.list(active_only=True)}
        found = []
        for key, value in self._json(STATED_KEY, {}).items():
            if not str(key).isdigit() or int(key) not in names or int(key) in waiting or not isinstance(value, dict):
                continue
            try:
                stated = Decimal(str(value["balance"]))
                day = str(value["date"])
            except (KeyError, InvalidOperation):
                continue
            total = self.db.scalar(
                "SELECT COALESCE(SUM(le.quantity_e6),0) FROM ledger_entries le JOIN transactions t ON t.id=le.transaction_id "
                "WHERE le.account_id=? AND le.date<=? AND t.status='POSTED' "
                "AND le.asset_id IN (SELECT id FROM financial_assets WHERE is_cash=1)", (int(key), day))
            ledger = Decimal(total or 0) / Decimal(1_000_000)
            if abs(stated - ledger) > Decimal("0.01"):
                found.append({"account_id": int(key), "name": names[int(key)], "date": day, "stated": stated,
                              "ledger": ledger, "difference": stated - ledger})
        return found

    def read(self, messages: list[tuple], cursor_ms: int | None = None) -> dict:
        """New messages (sender, text, received[, inbox ms]) into review. Returns counts: staged rows by account,
        waiting, skipped (not money, or read before). A pasted or shared message is known by its text; an inbox
        one (with its ms) by text and time, so two equal purchases are both read. Staging, what was seen and the
        inbox cursor commit together: a crash leaves nothing half-done to stage twice."""
        seen = self._json(SEEN_KEY, [])
        before = list(seen)
        exact = set(seen)
        texts = {e for e in seen if "@" not in e}
        stamped = {e.split("@")[0] for e in seen if "@" in e}
        endings = self.endings()
        # The current SMS patterns read EGP amounts only. A saved mapping must never turn pounds into
        # dollars merely because a foreign account was selected (or an old mapping became unusable).
        usable = {a.id for a in self.accounts.list(active_only=True) if a.currency == "EGP"}
        endings = {ending: account_id for ending, account_id in endings.items() if account_id in usable}
        waiting = self._json(WAITING_KEY, [])
        by_account: dict[int, list[SmsTransaction]] = {}
        stated = self._json(STATED_KEY, {})
        skipped = 0
        unread = self._json(UNREAD_KEY, [])
        banks = set(self._json(BANK_SENDERS_KEY, []))
        quiet = self.quiet_senders()
        shared: set[int] = set()  # rows another app handed in: always reviewed, never saved by themselves (r64)
        for sender, text, received, *extra in messages:
            if (extra and not financial_sender(sender)) or excluded_sms(text):
                skipped += 1
                continue
            fp = fingerprint(text)
            mark = f"{fp}@{extra[0]}" if extra and extra[0] is not None else fp
            if mark != fp and fp in texts:
                # A paste accounts for one inbox receipt, not every later purchase with the same text.
                texts.remove(fp)
                seen.remove(fp)
                exact.discard(fp)
                if mark not in exact:
                    seen.append(mark)
                    exact.add(mark)
                stamped.add(fp)
                skipped += 1
                continue
            if mark in exact or (mark == fp and fp in stamped):
                skipped += 1
                continue
            exact.add(mark)
            (texts if mark == fp else stamped).add(fp)
            seen.append(mark)
            try:  # one message the patterns cannot read must never stop every later read (review B1)
                found = parse_sms(text, sender=sender, received=received)
                if found is not None:
                    found = replace(found, text=" ".join(text.split())[:MAX_TEXT], receipt=mark)
                if found is not None and found.currency:  # NF-7AK3: pounds at the purchase day's rate, dollars kept
                    converted = pounds(self.db, found.currency, found.amount, found.when[:10])
                    # No rate near that day: kept for the person to enter, as before (IV-7AJ).
                    found = None if converted is None else replace(
                        found, amount=converted[0], paid=f"{found.currency} {format(found.amount, 'f')}", sure=False)
            except (ValueError, ArithmeticError, IndexError):
                unread.append({"id": mark, "sender": sender[:40], "text": text[:MAX_TEXT],
                               "received": received.isoformat(timespec="minutes")})
                continue
            if found is not None and sender:
                banks.add(sender[:40])
            if found is None:
                if looks_like_money(text) and sender[:40] not in quiet:  # kept for the owner to enter or dismiss
                    unread.append({"id": mark, "sender": sender[:40], "text": text[:MAX_TEXT],
                                   "received": received.isoformat(timespec="minutes")})
                else:
                    skipped += 1
                continue
            account_id = endings.get(found.ending)  # never guessed: the first message of an ending asks once
            if account_id is not None:
                self._remember_balance(stated, account_id, found)
            if account_id is None:
                waiting.append(_to_json(found))
            else:
                by_account.setdefault(account_id, []).append(found)
                if sender == SHARED:
                    shared.add(id(found))
        if seen == before and cursor_ms is None and not self._hidden_rows():
            # Every message was read before, as the newest one is on each visit to Home: a write would change
            # nothing and empty the figures kept for the next tab (core/memo.py).
            return {"staged": {}, "waiting": len(waiting), "skipped": skipped, "unread": len(unread), "saved": 0}
        with self.db.transaction():
            transfers = self._pair_transfers(by_account, unread)
            staged = {account_id: self._stage(account_id, rows, transfers, shared) for account_id, rows in by_account.items()
                      if rows}
            saved = self._save_sure(staged)
            self.settings.set(SEEN_KEY, json.dumps(seen[-MAX_SEEN:]))
            self.settings.set(WAITING_KEY, json.dumps(waiting))
            self.settings.set(STATED_KEY, json.dumps(stated))
            self.settings.set(UNREAD_KEY, json.dumps(unread[-MAX_UNREAD:]))
            self.settings.set(BANK_SENDERS_KEY, json.dumps(sorted(banks)[:200]))
            if cursor_ms is not None:
                self.settings.set(LAST_READ_KEY, str(cursor_ms))
        return {"staged": staged, "waiting": len(waiting), "skipped": skipped, "unread": len(unread), "saved": saved}

    def read_source(self, source: SmsSource, now: datetime | None = None) -> dict | None:
        """New messages from the phone: shared ones, and the inbox since the last read when allowed (from
        OVERLAP_MS before the cursor, which only moves forward). Messages from phone numbers are people, never
        read. Returns `read`'s counts, or None when there was nothing."""
        received_now = now or app_now()
        # The inbox cursor follows actual device receipts, even when the profile's business day is pinned.
        # An explicitly supplied replay/test clock still controls both shared messages and the first look.
        inbox_now = now or wall_now()
        shared = [(SHARED, text, received_now) for text in source.take_shared()]
        missed = self.facts_of_skipped(shared)
        messages = [message for message in shared if financial_message(*message)]
        newest = None
        if source.permission() == "granted":
            stored = self.settings.get(LAST_READ_KEY)
            if self.last_read() is None:
                stored = ""
            after = int(stored) if stored.isdigit() else int((inbox_now - timedelta(days=FIRST_LOOK_DAYS)).timestamp() * 1000)
            rows = source.since(max(0, after - OVERLAP_MS) if stored.isdigit() else after)
            # The bridge caps a page at 500. A busy overlap can otherwise hide every newer receipt forever.
            if len(rows) == 500 and stored.isdigit() and rows[-1][2] <= after:
                rows = rows + source.since(after)
            for sender, body, received_ms in rows:
                try:
                    stamp = int(received_ms)
                    received = datetime.fromtimestamp(stamp / 1000)
                except (ValueError, TypeError, OverflowError, OSError):
                    continue
                newest = max(newest or 0, stamp)
                if not financial_sender(sender):
                    continue
                if financial_message(sender, body, received):
                    messages.append((sender, body, received, stamp))
                else:
                    missed += self.facts_of_skipped([(sender, body, received, stamp)])
            if newest is None and not stored.isdigit():
                newest = after  # the first look found nothing: start from there next time
            if newest is not None and stored.isdigit():
                newest = max(newest, after)  # never backwards
            if newest == after and stored.isdigit():
                newest = None  # unchanged
        self.note_skipped(missed)
        if messages:
            return self.read(messages, newest)
        if newest is not None:
            with self.db.transaction():
                self.settings.set(LAST_READ_KEY, str(newest))
        return None

    def last_read(self) -> datetime | None:
        stored = self.settings.get(LAST_READ_KEY)
        try:
            return datetime.fromtimestamp(int(stored) / 1000) if stored.isdigit() else None
        except (ValueError, OverflowError, OSError):
            return None

    def pending(self) -> tuple[int, int]:
        """Only count messages that are visible on the SMS screen."""
        return len(self._json(WAITING_KEY, [])), len(self.unread())

    def follow_accounts(self, codes: dict[int, str]) -> None:
        """Every record was replaced: point what this phone knows about bank messages at the same accounts, by code.
        ``codes``: {account id: code} before the change. What no longer has an account or a record is let go."""
        ids = {row["code"]: row["id"] for row in self.db.all("SELECT id, code FROM accounts")}
        endings = {}
        for ending, value in self._json(ENDINGS_KEY, {}).items():
            code = codes.get(int(value), "") if str(value).isdigit() else str(value)
            if code in ids:
                endings[ending] = code
        self.settings.set(ENDINGS_KEY, json.dumps(endings))
        stated = {str(ids[codes[int(key)]]): value for key, value in self._json(STATED_KEY, {}).items()
                  if str(key).isdigit() and codes.get(int(key)) in ids}
        self.settings.set(STATED_KEY, json.dumps(stated))
        refs = {row["ref"] for row in self.db.all("SELECT ref FROM transactions")}
        saved = [item for item in self._json(SAVED_KEY, []) if isinstance(item, dict) and item.get("ref") in refs]
        self.settings.set(SAVED_KEY, json.dumps(saved, ensure_ascii=False))

    def reminder_ids(self, on) -> tuple[list[str], list[str], list[str]]:
        """One id a message: to choose an account for, kept unread, and saved this week. Message content stays out."""
        def ids(rows):
            return ["sms:" + hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()[:16] for row in rows]

        return ids(self._json(WAITING_KEY, [])), ids(self.unread()), ids(self._recent_refs(on, 7))

    def quiet_senders(self) -> set[str]:
        """Senders whose unreadable messages are not shown any more: the owner dismissed QUIET_AFTER of them and the
        sender never sent a message a rule read (a bank's sender is never quieted)."""
        banks = set(self._json(BANK_SENDERS_KEY, []))
        return {sender for sender, count in self._json(QUIET_KEY, {}).items()
                if count >= QUIET_AFTER and sender not in banks}

    def unread(self) -> list[dict]:
        """Messages with an amount that no rule could read, newest first. An offer kept before the offer filter
        (2026-11-01), or a message from a sender quieted since, is left out."""
        messages = self._json(UNREAD_KEY, [])
        if not messages:
            return []
        quiet = self.quiet_senders()
        return [m for m in reversed(messages)
                if m.get("reason") or (m.get("sender", "") not in quiet and not is_offer(m.get("text", "")))]

    def dismiss(self, message_id: str) -> None:
        """Remove a kept message. Its sender counts towards being quieted, unless it is a bank's."""
        kept = self._json(UNREAD_KEY, [])
        gone = next((m for m in kept if m.get("id") == message_id), None)
        counts = self._json(QUIET_KEY, {})
        sender = "" if gone is None or gone.get("reason") else gone.get("sender", "")  # a held transfer half: a bank's
        if sender:
            counts[sender] = counts.get(sender, 0) + 1
        with self.db.transaction():
            self.settings.set(UNREAD_KEY, json.dumps([m for m in kept if m.get("id") != message_id]))
            if sender:
                self.settings.set(QUIET_KEY, json.dumps(dict(sorted(counts.items(), key=lambda kv: -kv[1])[:200])))

    def get_save_mode(self) -> str:
        value = self.settings.get(SAVE_MODE_KEY)
        return value if value in SAVE_MODES else "classified"

    def _save_sure(self, staged: dict[int, int]) -> int:
        """NF-7AO1/3: the staged rows Lightning is sure about post themselves through the review's own post
        (`bank_imports.confirm`, as "Post them" does); the rest wait for the owner. Sure means all of: a named bank
        pattern read it (never the general rule); its ending was already assigned (only those reach `staged`);
        the review placed it (`_ready`: a category by rule, the payee's habit, or its kind for salary and
        transfers; no new payee to name; no possible duplicate); it was never voided before. A sure message that
        matches one entry already typed by hand (same account and amount within the link window) is linked to
        it instead of posted (7AO3). A synchronized profile reads messages only on its home (`sms_imports.read`
        is a journal command), so this posts once. Returns how many saved themselves."""
        mode = self.get_save_mode()
        if mode == "review":
            return 0
        count = 0
        for account_id, batch_id in staged.items():
            sure = {row["id"] for row in self.db.all("SELECT id, raw_json FROM bank_import_rows WHERE batch_id=?",
                                                      (batch_id,))
                    if (json.loads(row["raw_json"]).get("raw") or {}).get("Read") == "sure"}
            _, rows = self.bank_imports.preview(batch_id)
            decisions = {}
            for row in rows:
                if row["_import_row_id"] not in sure or row["_status"] != "REVIEW" or row.get("_errors") \
                        or row.get("_voided_earlier") or row.get("_balance_row"):
                    continue
                if row["_ready"] or (mode == "known" and row["_known_purchase_without_category"]):
                    decision = {"match": "new"}
                    if row["_whom"] and not row["_transfer_target"]:
                        decision.update(counterparty=row["_whom"], counterparty_id=row["_counterparty_id"])
                    decisions[row["_import_row_id"]] = decision
                elif _typed_by_hand(row):
                    decisions[row["_import_row_id"]] = {"match": row["_default_match"]}
            if not decisions:
                continue
            result = self.bank_imports.confirm(batch_id, decisions)
            if result.get("errors"):  # one refused row rolls the batch back: post the others, it waits for the owner
                decisions = {k: v for k, v in decisions.items() if k not in result["errors"]}
                if not decisions or self.bank_imports.confirm(batch_id, decisions).get("errors"):
                    continue
            by_id = {row["_import_row_id"]: row for row in rows}
            records = self._json(SAVED_KEY, [])
            for row_id in decisions:
                done = self.db.one("SELECT r.status, r.transaction_id, t.ref, t.updated_at FROM bank_import_rows r "
                                   "LEFT JOIN transactions t ON t.id=r.transaction_id WHERE r.id=?", (row_id,))
                if not done or done["status"] not in ("POSTED", "LINKED"):
                    continue
                self.db.execute(
                    "UPDATE bank_import_rows SET raw_json=json_set(raw_json, '$.sms_auto_ref', ?, "
                    "'$.sms_auto_updated', ?) WHERE id=?", (done["ref"], done["updated_at"], row_id))
                row = by_id[row_id]
                # Keyed by the entry's ref: row ids differ between synchronized devices, refs do not.
                records.append({"ref": done["ref"], "account": self.accounts.get(account_id).code,
                                "linked": done["status"] == "LINKED",
                                "date": row["Date"], "amount": str(row["Amount"]),
                                "who": row["_whom"] or row["Counterparty"] or row["Notes"], "text": row.get("_message", "")[:MAX_TEXT],
                                "at": today().isoformat()})
                count += 1
            self.settings.set(SAVED_KEY, json.dumps(records[-MAX_SAVED:], ensure_ascii=False))
        return count

    def saved(self) -> list[dict]:
        """The messages that saved themselves, newest first, with what became of each (NF-7AO2)."""
        return list(reversed(self._json(SAVED_KEY, [])))

    def review_counts(self):
        """Outcomes for retained SMS import rows from versions that record automatic decisions."""
        return dict(self.db.one(
            "SELECT COUNT(*) AS total, COUNT(*) - COUNT(auto_ref) AS needed_review, "
            "COUNT(auto_ref) AS automatic, COUNT(CASE WHEN auto_ref IS NOT NULL AND "
            "(auto_ref IS NOT ref OR auto_updated IS NOT updated_at OR status='VOID') THEN 1 END) AS changed "
            "FROM (SELECT json_extract(r.raw_json,'$.sms_auto_ref') AS auto_ref, "
            "json_extract(r.raw_json,'$.sms_auto_updated') AS auto_updated, t.ref, t.updated_at, t.status "
            "FROM bank_import_rows r JOIN bank_import_batches b ON b.id=r.batch_id "
            "LEFT JOIN transactions t ON t.id=r.transaction_id WHERE b.file_name LIKE 'SMS %' "
            "AND json_extract(r.raw_json,'$.raw.SMS kind') IS NOT NULL)"))

    def _recent_refs(self, on, days):
        since = (on - timedelta(days=days)).isoformat()
        return [item.get("ref") for item in self._json(SAVED_KEY, [])
                if isinstance(item, dict) and since < str(item.get("at", "")) <= on.isoformat()]

    def saved_recently(self, on, days: int = 7) -> int:
        """Messages saved in the last days up to and including the review date."""
        return len(self._recent_refs(on, days))

    def undo_saved(self, ref: str) -> tuple[int, int]:
        """Take back one message that saved itself: its entry is deleted (a link to an entry typed by hand is
        only undone; that entry stays), and the message waits on its review like any other. Returns (account,
        batch) for the review."""
        records = self._json(SAVED_KEY, [])
        record = next((item for item in records if item.get("ref") == ref), None)
        row = record and self.db.one(
            "SELECT r.id, r.batch_id, r.account_id, r.status, r.transaction_id FROM bank_import_rows r "
            "JOIN bank_import_batches b ON b.id=r.batch_id AND b.file_name LIKE 'SMS %' "
            "JOIN transactions t ON t.id=r.transaction_id WHERE t.ref=? AND r.status IN ('POSTED','LINKED') "
            "ORDER BY r.id DESC LIMIT 1", (ref,))
        if record is None or row is None:
            with self.db.transaction():
                self.settings.set(SAVED_KEY, json.dumps([item for item in records if item.get("ref") != ref],
                                                        ensure_ascii=False))
            raise ValidationError("That message is no longer in the saved list.", "ref")
        with self.db.transaction():
            if row["status"] == "POSTED" and self.transactions is not None:
                self.transactions.void(int(row["transaction_id"]), "Undone: saved from a bank SMS")
            self.db.execute("UPDATE bank_import_rows SET status='REVIEW', transaction_id=NULL WHERE id=?", (row["id"],))
            self.db.execute("UPDATE bank_import_batches SET status='REVIEW', posted_at=NULL WHERE id=?",
                            (row["batch_id"],))
            self.settings.set(SAVED_KEY, json.dumps([item for item in records if item is not record],
                                                    ensure_ascii=False))
        return int(row["account_id"]), int(row["batch_id"])

    def assign(self, ending: str, account_id: int) -> int | None:
        """The owner says which account an ending is: remember it and send its waiting messages to review."""
        return self.assign_many({ending: account_id}).get(ending)

    def assign_many(self, answers: dict[str, int]) -> dict[str, int]:
        """Several endings answered at once (From SMS asks them together): remember each and send their waiting
        messages to review, one batch per account. Returns {ending: batch id} for endings that had messages."""
        accounts = {}
        for ending, account_id in answers.items():
            if not (re.fullmatch(r"\d{4}", ending) or ending == SALARY_ENDING
                    or re.fullmatch(re.escape(WALLET_PREFIX) + r"[a-z0-9]{2,24}", ending)):
                raise ValidationError("Choose the account for these messages.", "ending")
            account = self.accounts.require_usable(account_id)
            if account.currency != "EGP":
                raise ValidationError("Bank SMS are in EGP. Choose an EGP account.", "account_id")
            accounts[ending] = account
        # Account codes are unique and survive checkpoint replication, unlike SQLite row ids.
        # Accept old id-valued settings and normalize every mapping as soon as it is edited.
        saved = self._json(ENDINGS_KEY, {})
        endings = {}
        for old_ending, old_value in saved.items():
            old_text = str(old_value)
            old_id = int(old_text) if old_text.isdigit() else self.db.scalar(
                "SELECT id FROM accounts WHERE code=?", (old_text,))
            code = self.db.scalar("SELECT code FROM accounts WHERE id=?", (old_id,)) if old_id is not None else None
            if code:
                endings[str(old_ending)] = code
        for ending, account in accounts.items():
            endings[ending] = account.code
        waiting = self._json(WAITING_KEY, [])
        rows: dict[int, list[SmsTransaction]] = {}
        for item in waiting:
            if item["ending"] in accounts:
                rows.setdefault(int(accounts[item["ending"]].id), []).append(_from_json(item))
        rest = [item for item in waiting if item["ending"] not in accounts]
        with self.db.transaction():  # staging and leaving the waiting list commit together
            stated = self._json(STATED_KEY, {})
            for account_id, mine in rows.items():
                for message in mine:
                    self._remember_balance(stated, account_id, message)
            self.settings.set(STATED_KEY, json.dumps(stated))
            held = self._json(UNREAD_KEY, [])
            transfers = self._pair_transfers(rows, held)
            batches = {account_id: self._stage(account_id, mine, transfers)
                       for account_id, mine in rows.items() if mine}
            self.settings.set(UNREAD_KEY, json.dumps(held[-MAX_UNREAD:]))
            self.settings.set(ENDINGS_KEY, json.dumps(endings))
            self.settings.set(WAITING_KEY, json.dumps(rest))
        return {ending: batches[int(account.id)] for ending, account in accounts.items() if int(account.id) in batches}

    def _cash_account_name(self) -> str:
        """Where an ATM withdrawal's cash went: the one cash-at-hand wallet, else the only wallet, else the wallet
        that took most money from your bank accounts in the last year. Empty when nothing says (the review asks)."""
        cash = [a for a in self.accounts.list(active_only=True)
                if a.account_type.value == "CASH" and a.currency == "EGP"]
        at_hand = [a for a in cash if a.cash_at_hand]
        if len(at_hand) == 1 or len(cash) == 1:
            return (at_hand or cash)[0].name
        if not cash:
            return ""
        ids = {a.id: a.name for a in cash}
        since = (today() - timedelta(days=365)).isoformat()
        marks = ",".join("?" * len(ids))
        row = self.db.one(
            "SELECT inn.account_id, COUNT(*) AS n FROM ledger_entries inn "
            "JOIN transactions t ON t.id = inn.transaction_id "
            "JOIN ledger_entries out ON out.transaction_id = t.id AND out.amount_e6 < 0 "
            "JOIN accounts b ON b.id = out.account_id AND b.account_type = 'BANK' "
            f"WHERE t.type = 'TRF' AND t.status = 'POSTED' AND t.date >= ? AND inn.amount_e6 > 0 "
            f"AND inn.account_id IN ({marks}) GROUP BY inn.account_id ORDER BY n DESC, inn.account_id LIMIT 1",
            (since, *ids))
        return ids.get(int(row[0]), "") if row else ""

    def _pair_transfers(self, by_account: dict[int, list[SmsTransaction]], held: list[dict]) -> dict[int, str]:
        """Money that left one of your accounts and arrived in another (two banks, two messages, one transfer):
        the sending row becomes a transfer to the other account, and the arriving message is held on From SMS
        as its other side, so it is never posted twice and never dropped unseen. Same amount, at most
        PAIR_MINUTES apart. Returns {id(sending row): receiving account's name}."""
        names = {a.id: a.name for a in self.accounts.list(active_only=True)}
        # Include unposted halves from earlier reads, never rewrite a posted entry.
        # Keep the original review id for a pending debit. An earlier credit is held
        # visibly in From SMS and skipped through the normal review operation.
        prior = {}
        candidates = {account: list(rows) for account, rows in by_account.items()}
        kinds = {"transfer_in", "money_in", "transfer_out", "money_out"}
        if any(row.kind in kinds for rows in by_account.values() for row in rows):
            for saved in self.db.all(
                    "SELECT r.id,r.account_id,r.batch_id,r.raw_json FROM bank_import_rows r "
                    "JOIN bank_import_batches b ON b.id=r.batch_id WHERE b.file_name LIKE 'SMS %' "
                    "AND r.status='REVIEW' AND b.status='REVIEW' ORDER BY r.id"):
                record = json.loads(saved["raw_json"])
                raw, parsed = record["raw"], record["parsed"]
                if (saved["account_id"] not in names or raw.get("SMS kind") not in kinds
                        or parsed.get("Category") or not raw.get("SMS time") or parsed.get("_errors")):
                    continue
                try:
                    stamp = datetime.fromisoformat(raw["SMS time"])
                    if stamp.tzinfo is not None:
                        continue
                    old = SmsTransaction(raw["SMS kind"], abs(Decimal(parsed["Amount"])), raw["SMS ending"],
                                         raw["SMS time"], parsed["Counterparty"], parsed["Reference"])
                except (KeyError, TypeError, ValueError, InvalidOperation):
                    continue
                prior[id(old)] = saved, record
                candidates.setdefault(saved["account_id"], []).append(old)
        arrivals = {}
        departures = {}
        for account_id, rows in candidates.items():
            for row in rows:
                if row.kind in kinds:
                    sides = arrivals if row.inflow else departures
                    sides.setdefault(row.amount, []).append((account_id, row))

        def compatible(left_id, left, right_id, right):
            if left_id == right_id or (id(left) in prior and id(right) in prior):
                return False
            gap = datetime.fromisoformat(left.when) - datetime.fromisoformat(right.when)
            return abs(gap) <= timedelta(minutes=PAIR_MINUTES)

        paired: dict[int, str] = {}
        for account_id, rows in candidates.items():
            for row in rows:
                if row.kind not in ("transfer_out", "money_out"):
                    continue
                matches = [(key, item) for key, item in arrivals.get(row.amount, ())
                           if compatible(account_id, row, key, item)]
                if len(matches) != 1:
                    continue
                other_id, other = matches[0]
                # Both directions must have a single answer. Leave ambiguous rows for review.
                if sum(compatible(key, item, other_id, other) for key, item in departures[row.amount]) != 1:
                    continue
                if id(other) in prior:
                    saved, _ = prior[id(other)]
                    result = self.bank_imports.confirm(saved["batch_id"], {saved["id"]: {"match": "skip"}})
                    if result.get("errors"):
                        continue
                else:
                    by_account[other_id].remove(other)
                if id(row) in prior:
                    saved, record = prior[id(row)]
                    parsed = record["parsed"]
                    parsed.update(Category="Transfer", Counterparty="",
                                  Notes=parsed["Notes"] + f" · transfer to {names[other_id]}")
                    self.db.execute("UPDATE bank_import_rows SET raw_json=? WHERE id=? AND status='REVIEW'",
                                    (json.dumps(record, ensure_ascii=False), saved["id"]))
                else:
                    paired[id(row)] = names[other_id]
                held.append({"id": fingerprint(f"pair {other.ending} {other.amount} {other.when} {other.reference}"),
                             "sender": other.bank, "received": other.when,
                             "text": f"{KIND_NOTES[other.kind]} {format(other.amount, 'f')} into …{other.ending}"
                                     + (f" from {other.place}" if other.place else ""),
                             "reason": f"Held as the other side of the transfer from {names.get(account_id, '')}. "
                                       "Dismiss it once that transfer is posted; enter it only if it was not one."})
        return paired

    def _stage(self, account_id: int, rows: list[SmsTransaction], transfers: dict[int, str] | None = None,
               shared: set[int] = frozenset()) -> int:
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["Date", "Amount", "Counterparty", "Category", "Notes", "Reference", "Message",
                         "Read", "Foreign", "SMS kind", "SMS time", "SMS ending", "SMS receipt"])
        cash = self._cash_account_name()
        for row in sorted(rows, key=lambda r: r.when):
            notes = KIND_NOTES[row.kind] + (f" · {row.place}" if row.place and row.kind != "salary" else "")
            if row.paid:  # NF-7AK3: the bank's pound debit settles it later; until then the dated rate
                notes += f" · {row.paid}, in pounds at the day’s rate until the bank’s debit"
            elif not row.sure:
                notes = "Check this: read by the general rule · " + notes
            category, counterparty = "", row.place if row.kind in ("purchase", "transfer_in", "money_out", "money_in") else ""
            if row.kind == "withdrawal":
                category = "Transfer"
                notes += f" · transfer to {cash}" if cash else ""
            elif transfers and id(row) in transfers:  # both sides came by SMS: one transfer, posted once
                category, counterparty = "Transfer", ""
                notes += f" · transfer to {transfers[id(row)]}"
            elif row.kind == "salary":
                category = "Salary"
            writer.writerow([row.when[:10], format(row.signed, "f"), counterparty, category, notes, row.reference, row.text,
                             "sure" if row.sure and id(row) not in shared else "check", row.paid, row.kind, row.when,
                             row.ending, row.receipt])
        batch_id, _ = self.bank_imports.stage(account_id, f"SMS {app_now():%Y-%m-%d %H:%M}",
                                              out.getvalue().encode("utf-8"))
        return batch_id


def _typed_by_hand(row: dict) -> bool:
    """NF-7AO3: the message's only possible duplicate is one entry typed by hand (no statement or message behind it)
    on this account, same amount, within the review's link window: the review already offers it as the default link."""
    candidates = row.get("_link_candidates") or []
    return (len(candidates) == 1 and not candidates[0].get("source_count")
            and row.get("_default_match") == f"link:{candidates[0]['id']}"
            and not row.get("_reference_duplicate") and not row.get("_repeat_import") and not row.get("_pending_elsewhere")
            and not row.get("_suggestions") and not row.get("_needs_account") and not row.get("_identity_ambiguous"))


def _to_json(found: SmsTransaction) -> dict:
    data = asdict(found)
    data["amount"] = format(found.amount, "f")
    data["balance"] = format(found.balance, "f") if found.balance is not None else None
    return data


def _from_json(data: dict) -> SmsTransaction:
    return SmsTransaction(**(data | {"amount": Decimal(data["amount"]),
                                     "balance": Decimal(data["balance"]) if data.get("balance") else None}))
