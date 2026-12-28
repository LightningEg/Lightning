"""Institutions: Egypt's banks as a pick list, your own additions, and tiles (feedback batch 004, T7)."""

from fastapi.testclient import TestClient

from lightning.accounts import institutions
from lightning.ui.web import create_app


def test_match_finds_the_built_in_by_name_short_name_or_arabic(c):
    for text in ("cib", "CIB", "Commercial International Bank", " commercial  international bank "):
        assert c.institutions.match(text).short_name == "CIB"
    assert c.institutions.match("البنك الأهلي المصري").short_name == "NBE"
    assert c.institutions.match("nothing like this") is None


def test_form_defaults_resolve_institution_aliases_without_guessing_custom_types(c):
    hints = c.institutions.form_hints()
    for alias in ("CIB", "cib", "Commercial International Bank", "commercial international bank"):
        assert hints[alias]["type"] == "BANK"
    broker = c.institutions.match("thndr")
    for alias in (broker.name, broker.short_name, broker.arabic_name, broker.code):
        if alias:
            assert hints[alias]["type"] == "BROKERAGE"
            assert hints[alias]["name"] == broker.name
    c.institutions.add("Example credit union")
    assert c.institutions.form_hints()["Example credit union"]["type"] == ""


def test_an_added_institution_is_listed_next_time_and_not_twice(c):
    assert "My Credit Union" not in [i.name for i in c.institutions.list()]
    c.institutions.add("My Credit Union")
    c.institutions.add("my credit union")
    c.institutions.add("CIB")  # a built-in: nothing new is stored
    names = [i.name for i in c.institutions.list()]
    assert names.count("My Credit Union") == 1 and sum(1 for n in names if "Commercial" in n) == 1
    assert c.institutions.match("MY CREDIT UNION").custom


def test_the_list_has_egypts_banks_brokers_and_wallets():
    kinds = {i.kind for i in institutions.builtin()}
    assert {"bank", "broker", "wallet", "fintech"} <= kinds
    names = {i.short_name for i in institutions.builtin()}
    assert {"NBE", "CIB", "THNDR", "Vodafone Cash", "Fawry"} <= names and len(institutions.builtin()) >= 40


def test_a_missing_logo_shows_the_monogram_tile():
    assert institutions.tile("My Credit Union") == {"logo": "", "mono": "MC", "name": "My Credit Union", "icon": ""}
    assert institutions.tile("CIB")["mono"] == "CI"
    assert institutions.monogram("Banque Misr") == "BM"


def test_every_bank_logo_is_bundled_and_linked():
    banks = [i for i in institutions.builtin() if i.logo]
    assert len(banks) >= 37 and institutions.tile("CIB")["logo"] == "/static/institutions/cib.png"
    static = institutions.Path(institutions.__file__).parents[1] / "ui" / "static" / "institutions"
    for item in banks:
        assert (static / item.logo).stat().st_size <= 8 * 1024, item.code


def test_an_account_with_no_institution_shows_the_icon_of_its_kind():
    assert institutions.tile("Cash wallet", "CASH")["icon"] == "wallet"
    assert institutions.tile("Pocket money", "CASH_AT_HAND")["icon"] == "banknote"
    assert institutions.tile("Gold at home", "PHYSICAL_ASSET")["icon"] == "gem"
    assert institutions.tile("Family circle", "GAMEYA")["icon"] == "people"
    # a named institution keeps its logo or initials; a bank never becomes an icon
    assert institutions.tile("Vodafone Cash", "CASH") == {"logo": "/static/institutions/vodafone-cash.png", "mono": "VC",
                                                          "name": "Vodafone Cash", "icon": ""}
    assert institutions.tile("Egypt Post", "CASH")["icon"] == ""  # no logo yet: its initials, not an icon
    assert institutions.tile("My Credit Union", "BANK")["icon"] == ""


def test_used_before_comes_first_and_the_form_renders_the_options(c):
    c.account_flows.open_account("Main", "BANK", "2026-09-01", "10", institution="NBE")
    options = c.institutions.options()
    assert options[0]["group"] == "Used before" and options[0]["value"] == "NBE"
    client = TestClient(create_app(c), base_url="http://127.0.0.1")
    page = client.get("/accounts/new").text
    assert 'list="institution-options"' in page and 'data-allow-add' in page
    assert 'data-group="Used before"' in page and 'value="Commercial International Bank"' in page


def test_saving_an_account_with_a_new_institution_remembers_it(c):
    client = TestClient(create_app(c), base_url="http://127.0.0.1")
    r = client.post("/accounts/new", data={"name": "Share", "account_type": "BANK", "currency": "EGP",
                                           "institution": "My Credit Union", "opening_balance": "0",
                                           "opening_balance_date": "2026-09-01"}, follow_redirects=False)
    assert r.status_code == 303
    assert "My Credit Union" in [i.name for i in c.institutions.list()]
    listing = client.get("/accounts").text
    assert 'class="inst-tile"' in listing and ">MC<" in listing  # a custom institution shows its monogram


def test_every_catalog_logo_is_an_institution_with_its_tile():
    """Each wallet, fintech or broker mark in assets/institutions-logos/icons is in the picker with its 64 px file."""
    root = institutions.Path(institutions.__file__).parents[2]
    # banks are linked under their CSV codes (abc is bank-abc); Paymob takes payments for shops, nobody holds money there
    other_names = {"abc", "aib", "albaraka", "ebank", "egbank", "emirates-nbd", "fabmisr", "paymob",
                   "nbe-phone-cash", "bm-wallet", "cib-smartwallet", "qnb-wallet", "saib-wallet", "aib-wallet", "faisal-cash", "banki-wallet", "qahera-cash", "nbk-wallet", "adib-wallet", "cash2go", "audi2pay", "halan-cash", "easycash", "axis", "e-pocket", "masary"}
    catalog = {p.stem for p in (root / "assets" / "institutions-logos" / "icons").glob("*.png")}
    linked = {i.code: i.logo for i in institutions.builtin()}
    missing = {code for code in catalog - other_names if code not in linked and not any(
        i.logo == f"{code}.png" for i in institutions.builtin())}
    assert missing == set()
    for code in ("thndr", "vodafone-cash", "telda", "money-fellows", "instapay"):
        assert linked[code] == f"{code}.png"


def test_popular_retailers_are_not_places_for_an_account_and_a_single_vodafone_cash(c):
    codes = [item.code for item in institutions.builtin()]
    assert codes.count("vodafone-cash") == 1
    assert not set(["nbe-phone-cash","bm-wallet","cib-smartwallet","qnb-wallet","saib-wallet","aib-wallet","faisal-cash","banki-wallet","qahera-cash","nbk-wallet","adib-wallet","cash2go","audi2pay","halan-cash","easycash","axis","e-pocket","masary"]).intersection(codes)
    opts = c.institutions.options()
    assert len([o for o in opts if o["value"] == "Vodafone Cash"]) == 1
    assert not {"Carrefour", "McDonald's"} & {o["value"] for o in opts}   # shops are payees, never a place for an account
    assert [o["label"] for o in opts[:5]] == ["CIB", "NBE", "Banque Misr", "QNB", "Vodafone Cash"]
    for name in ("Talabat", "McDonald's", "KFC"):
        assert institutions.tile(name)["logo"].endswith(".png"), name  # round 7: the approved PNG tiles
    for name in ("Carrefour", "BIM", "noon", "Starbucks"):
        assert institutions.tile(name)["logo"].endswith(".png"), name
    assert "Carrefour" not in c.institutions.form_hints()


def test_instapay_is_never_offered_as_an_account_and_one_made_before_stays(c):
    """It moves money between banks and holds none (owner, 2026-12-28); its logo still names a payment."""
    assert "InstaPay" not in {o["value"] for o in c.institutions.options()}
    assert "InstaPay" not in c.institutions.form_hints()
    assert institutions.tile("InstaPay")["logo"].endswith("instapay.png")
    account = c.accounts.create(name="Old InstaPay", account_type="CASH", currency="EGP", institution="InstaPay",
                                opening_date="2026-01-01")
    assert c.accounts.get(account.id).institution == "InstaPay"
    assert [o["group"] for o in c.institutions.options() if o["value"] == "InstaPay"] == ["Used before"]


def test_every_linked_retail_logo_is_a_small_offline_asset():
    static = institutions.Path(institutions.__file__).parents[1] / "ui" / "static" / "institutions"
    for item in institutions.builtin():
        if item.kind in ("supermarket", "brand") and item.logo:
            file = static / item.logo
            assert file.is_file(), item.code
            assert file.stat().st_size <= 8 * 1024, item.code
