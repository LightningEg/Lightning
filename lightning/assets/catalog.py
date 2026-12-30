"""Read the bundled picker catalogue: EGX stocks and Thndr funds, the largest US stocks and ETFs, and the Gulf and
European listings the app prices itself (tools/market/abroad_catalogue.py)."""
from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from lightning.core.matching import fold_search_text, folded_match_score, without_article


CATALOGUE_FILE = Path(__file__).with_name("egx_instruments.csv")
US_CATALOGUE_FILE = Path(__file__).with_name("us_instruments.csv")
ABROAD_CATALOGUE_FILE = Path(__file__).with_name("abroad_instruments.csv")


def _read(path: Path, mic: str, currency: str) -> list[dict[str, str]]:
    """Records of one file; a file without exchange and currency columns gets the given defaults."""
    with path.open(encoding="utf-8-sig", newline="") as source:
        records = list(csv.DictReader(source))
    for row in records:
        row["mic"] = row.get("mic") or (mic if row.get("class_code") == "STOCK" else "")
        row["currency"] = row.get("currency") or currency
    return records


@lru_cache(maxsize=1)
def instruments() -> list[dict[str, str]]:
    """Return searchable instrument records from the local, versioned CSV files (stocks first, by name)."""
    records = _read(CATALOGUE_FILE, "XCAI", "EGP") + _read(US_CATALOGUE_FILE, "", "USD")
    if ABROAD_CATALOGUE_FILE.exists():
        records += _read(ABROAD_CATALOGUE_FILE, "", "")
    return sorted(records, key=lambda row: (row["kind"] != "Stocks", row["name"].casefold()))


ARABIC_NAMES_FILE = Path(__file__).with_name("arabic_names.csv")


@lru_cache(maxsize=1)
def arabic_names() -> dict[str, str]:
    """EGX ticker -> what people call it in Arabic, and a fund's own Arabic name at the regulator: for search alone."""
    with ARABIC_NAMES_FILE.open(encoding="utf-8", newline="") as source:
        names = {row["ticker"]: row["names"] for row in csv.DictReader(source)}
    return {ticker: source.regulator for ticker, source in fund_sources().items() if source.regulator} | names


@lru_cache(maxsize=8192)
def _said(name: str, ticker: str, mic: str, extra: str) -> tuple[str, str, str]:
    ticker = ticker.removesuffix(f"-{mic}") if mic else ticker
    arabic = arabic_names().get(ticker.upper(), "") if (mic or "XCAI").upper() == "XCAI" else ""
    return fold_search_text(ticker), fold_search_text(name), without_article(fold_search_text(f"{name} {ticker} {arabic} {extra}"))


AS_TYPED, WORDS, NEAR = range(3)  # how loosely a name is matched: the words as typed, in any order, or misspelt


def search_score(query: str, name: str, ticker: str = "", mic: str = "", extra: str = "", level: int = NEAR) -> float:
    """How well what was typed names an investment, by its ticker or its name in English or Arabic; 0 is no match. ``level`` is the
    loosest way allowed: as typed, the same words in any order, or misspelt and without its spaces."""
    needle = fold_search_text(query)
    if not needle:
        return 0.0
    code, title, everything = _said(name, ticker, mic, extra)
    bare = without_article(needle)
    best = max(folded_match_score(needle, code, False, "Investment"), folded_match_score(needle, title, False, "Investment"),
               folded_match_score(bare, everything, False, "Investment") * 0.9)  # not money: search scores
    words = [w for w in bare.split() if w not in ("co", "company", "sae")] or bare.split()
    if best or level == AS_TYPED:
        return best
    if all(w in everything for w in words):
        return 0.7
    if level == WORDS:
        return 0.0
    if len(bare) > 3 and bare.replace(" ", "") in everything.replace(" ", ""):
        return 0.6
    return min(folded_match_score(w, everything, True, "Investment") for w in words) * 0.7  # not money: search score


def ranked(rows: list, score, levels=(AS_TYPED, WORDS, NEAR)) -> list:
    """``rows`` that match, best first, by ``score(row, level)``: a looser level counts only when a stricter one finds nothing."""
    for level in levels:
        found = [(-value, index) for index, row in enumerate(rows) if (value := score(row, level)) > 0]
        if found:
            return [rows[index] for _, index in sorted(found)]
    return []


FUND_LINKS_FILE = Path(__file__).with_name("fund_links.csv")


class FundSource(NamedTuple):
    """How the regulator's page and EIMA's weekly file print one fund ("" where it is not on that one)."""
    regulator: str
    eima: str
    manager: str      # the start of EIMA's manager column: fund names alone repeat ("Hermes", "Dahab")


def _link_rows() -> list[dict[str, str]]:
    if not FUND_LINKS_FILE.exists():
        return []
    with FUND_LINKS_FILE.open(encoding="utf-8-sig", newline="") as source:
        return [{key: (value or "").strip() for key, value in row.items() if key} for row in csv.DictReader(source)]


@lru_cache(maxsize=1)
def fund_links() -> dict[str, str]:
    """Reviewed Thndr fund tickers -> Mubasher fund numbers (NF-6A1). Only a row a person checked against Mubasher's
    list is in the file (tools/market/fund_links.py proposes them); a fund not in it is still matched by its name."""
    return {row["ticker"].upper(): row["mubasher_id"] for row in _link_rows()
            if row.get("ticker") and row.get("mubasher_id", "").isdigit()}


@lru_cache(maxsize=1)
def fund_sources() -> dict[str, FundSource]:
    """Reviewed Thndr fund tickers -> their names at the regulator and at EIMA. Each was checked by name,
    manager and price level; a fund without a sure match is left out, never guessed."""
    return {row["ticker"].upper(): FundSource(row.get("regulator_name", ""), row.get("eima_name", ""),
                                              row.get("eima_manager", ""))
            for row in _link_rows() if row.get("ticker") and (row.get("regulator_name") or
                                                              (row.get("eima_name") and row.get("eima_manager")))}
