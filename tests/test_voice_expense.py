"""Exercise the same local parser the phone loads, including code-switched input."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest


def test_voice_phrases():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is required for the phone parser")
    cases = []
    for words, expected in [
        ("١٥٠", "150"), ("ميه وخمسين", "150"), ("one hundred and fifty", "150"),
        ("٢٥٫٧٥", "25.75"), ("اربعين", "40"), ("twenty-five", "25"),
        ("ميت جنيه", "100"), ("متين", "200"), ("ربعميت جنيه", "400"), ("ثلاثة وثمانين", "83"), ("تلات تلاف", "3000"),
        ("تلات تلاف وخمسمية وخمسين", "3550"), ("حداشر ألف", "11000"), ("مية وخمسين ألف", "150000"), ("٣ آلاف", "3000"),
        ("twelve thousand", "12000"), ("twenty thousand five hundred", "20500"),
        ("٢٠ جنيه ونص", "20.50"), ("بمية وعشرين", "120"), ("بخمسة وتلاتين جنيه", "35"),
        ("بألف ومتين", "1200"), ("ب٧٥", "75"), ("كذا وعشرين", ""), ("اتنين وعشرين", "22"), ("ميتين", "200"), ("ten", "10"),
    ]:
        for phrase, day in [
            (f"{words} بنزين", "2026-03-01"), (f"fuel yesterday {words}", "2026-02-28"),
            (f"دفعت {words} بنزين امبارح", "2026-02-28"), (f"today fuel {words}", "2026-03-01"),
        ]:
            cases.append([phrase, expected, day])
    cases.extend([
        ["دفعت ٢٠٠ وخدت ٥٠ باقي بنزين", "", "2026-03-01"],
        ["fuel ميه و واحد", "101", "2026-03-01"],
        ["fuel one thousand two hundred and ten", "1210", "2026-03-01"],
        ["fuel 150 2026-02-20", "150", "2026-02-20"],
        ["fuel 150 2026-02-31", "150", ""],
        ["fuel 150 dollars", "", "2026-03-01"],
        ["fuel خمسين وربع", "", "2026-03-01"],
        ["fuel 70 plus tip 10 total 80 pounds", "80", "2026-03-01"],
        ["بنزين ٧٠ و١٠ بقشيش الإجمالي ٨٠ جنيه", "80", "2026-03-01"],
        ["fuel 60 pounds total", "60", "2026-03-01"],
        ["fuel 40 plus 10 sub total 50", "", "2026-03-01"],
        ["حوالي ١٥٠ بنزين", "", "2026-03-01"],
        ["not 90 on fuel", "", "2026-03-01"],
        ["fuel 40 each", "", "2026-03-01"],
        ["fuel 50 change", "", "2026-03-01"],
        ["بنزين ٣٥ ريال", "", "2026-03-01"],
        ["fuel 30 two days ago", "30", "2026-02-27"],
        ["بنزين ٣٠ من ٣ أيام", "30", "2026-02-26"],
        ["بنزين أول امبارح ٤٠", "40", "2026-02-27"],
        ["yesterday fuel", "", "2026-02-28"],
        ["١٥٠ بنزين أمس", "150", "2026-02-28"],
        ["fuel a hundred pounds and fifty pounds", "", "2026-03-01"],
        ["fuel 20 last Friday", "20", ""],
        ["50 dollars fuel", "", "2026-03-01"],
    ])
    script = """
    require('./lightning/ui/static/voice-expense.js');
    const assert = require('node:assert/strict');
    const context = {categories:[{value:'1',label:'Fuel'}],payees:[],today:'2026-03-01'};
    for (const [phrase,amount,date] of JSON.parse(process.argv[1])) {
      const draft = lightningVoiceParse(phrase,context);
      assert.deepEqual([draft.amount,draft.date,draft.category],[amount,date,'1'],phrase);
    }
    const byName = {...context, categories: [...context.categories, {value:'2',label:'Groceries'}],
        payees:[{label:'Carrefour',aliases:['Market 42'],history:['1','2'],category:'1'}]};
    const ambiguous = lightningVoiceParse('150 at Market 42',byName);
    assert.equal(ambiguous.payee,'Carrefour');
    assert.equal(ambiguous.amount,'150');
    assert.equal(ambiguous.category,'');
    assert.deepEqual(ambiguous.choices.map(o=>o.value),['1','2']);
    assert.equal(lightningVoiceParse('150 كارفور بقالة',byName).category,'2');
    assert.equal(lightningVoiceParse('fuel 10 and groceries 20',byName).multipleAmounts,true);
    assert.equal(lightningVoiceParse('fuel 20 each',context).amountQuestion,'total');
    assert.equal(lightningVoiceParse('fuel 20 USD',context).amountQuestion,'currency');
    for (const phrase of ['fuel 20 British pounds', 'fuel twenty pounds sterling', 'بنزين ٢٠ جنيه إسترليني']) {
      const result = lightningVoiceParse(phrase, context);
      assert.equal(result.amount, '');
      assert.equal(result.amountQuestion, 'currency');
    }
    assert.equal(lightningVoiceParse('fuel 20 or 30',context).amountQuestion,'multiple');
    const local = {...context, categories:[...context.categories,{value:'3',label:'بنزين'}]};
    assert.equal(lightningVoiceParse('١٥٠ بنزين',local).category,'3');
    assert.equal(lightningVoiceParse('15 fossilfuel',byName).category,'');
    // A new profile has no "Fuel": everyday words find the built-in category, the personal one unless work is said.
    const fresh = {today:'2026-03-01', payees:[{label:'Carrefour',category:'8'}], categories:[
      {value:'5',label:'Transportation',group:'Personal'},{value:'6',label:'Transportation',group:'Work'},
      {value:'7',label:'المطاعم',group:'شخصي'},{value:'8',label:'Food & groceries',group:'Personal'},
      {value:'9',label:'Health',group:'Personal'}]};
    for (const [phrase, category] of [['150 pounds, fuel, yesterday','5'],['١٥٠ جنيه، بنزين، امبارح','5'],['taxi for work 90','6'],
        ['٨٠ قهوة','7'],['200 supermarket','8'],['٢٥٠ سوبر ماركت','8'],
        ['99 pharmacy','9'],['٣٠٠ دوا من الصيدلية','9'],['40 haircut',''],['90 taxi and supermarket',''],['90 taxi Carrefour','8']]) {
      assert.equal(lightningVoiceParse(phrase,fresh).category,category,phrase);
    }
    """
    subprocess.run([node, "-e", script, json.dumps(cases)], cwd=Path(__file__).resolve().parents[1], check=True)


ROOT = Path(__file__).resolve().parents[1]
PARSE = """
    require('./lightning/ui/static/voice-expense.js');
    const [phrases, setup] = JSON.parse(process.argv[1]);
    console.log(JSON.stringify(phrases.map(phrase => {
      const draft = lightningVoiceParse(phrase, setup);
      return [draft.amount, draft.date, draft.category, draft.payee, ...(setup.guesses ? [draft.guesses] : [])];
    })));
"""


def _node(*args) -> str:
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is required for the phone parser")
    ran = subprocess.run([node, *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert ran.returncode == 0, ran.stderr[-6000:]
    return ran.stdout


def _shops(c) -> list[dict]:
    """The shops the page gives the parser, with the category's code in place of its id."""
    from lightning.rules.import_suggestions import spoken_shops
    return [shop | {"defaultCategory": c.categories.get(int(shop["defaultCategory"])).code.rsplit(".", 1)[-1]}
            for shop in spoken_shops(c.categories)]


CATEGORIES = [("DINING", "Eating out"), ("FOOD", "Food & groceries"), ("TRANSPORT", "Transportation"),
              ("UTILITIES", "Utilities & bills"), ("HEALTH", "Health"), ("SHOPPING", "Shopping"), ("ENTERTAINMENT", "Entertainment")]


def test_every_usual_way_of_saying_an_expense(c):
    """Amounts, things and days in every order and in both languages: read whole when plain, corrected when the person
    corrects it, and never a wrong amount when words are doubled or swapped (it is asked for instead)."""
    codes = {"DINING": "dining", "FOOD": "food", "TRANSPORT": "move", "UTILITIES": "bills", "SHOPPING": "shop", "ENTERTAINMENT": "fun"}
    shops = [shop | {"defaultCategory": codes[shop["defaultCategory"]]} for shop in _shops(c)]
    counts = json.loads(_node("tests/voice_corpus.js", json.dumps(shops)).splitlines()[0])
    assert counts["whole"] > 40_000 and counts["spoilt"] > 40_000 and counts["corrected"] > 10_000 and counts["wrong"] == 0


@pytest.mark.parametrize("today, phrase, amount, day, category, payee", [
    # The owner's phone, 2026-12-23: these three were not picked up.
    ("2026-12-23", "150 fuel December 15th", "150", "2026-12-15", "TRANSPORT", ""),
    ("2026-12-23", "150 fuel two days ago", "150", "2026-12-21", "TRANSPORT", ""),
    ("2026-12-23", "150 talabat", "150", "2026-12-23", "DINING", "Talabat"),
    # A day with no year is the last one there was; one that is nearly a year back is asked.
    ("2027-01-05", "150 fuel 15 December", "150", "2026-12-15", "TRANSPORT", ""),
    ("2026-12-23", "150 fuel 28 December", "150", "", "TRANSPORT", ""),
    ("2026-12-23", "150 fuel 28 December 2025", "150", "2025-12-28", "TRANSPORT", ""),
    ("2026-12-02", "150 fuel on the 30th", "150", "2026-11-30", "TRANSPORT", ""),
    ("2027-01-02", "بنزين ١٥٠ يوم ٣١", "150", "2026-12-31", "TRANSPORT", ""),
    ("2026-12-23", "fuel 150 5/6", "150", "", "TRANSPORT", ""),
    # Numbers written into each other: the amount is asked for, never guessed.
    ("2026-12-23", "fuel 152 days ago", "", "2026-12-21", "TRANSPORT", ""),
    ("2026-12-23", "fuel 15015 December", "", "", "TRANSPORT", ""),
    ("2026-12-23", "fuel 20 December 15", "", "", "TRANSPORT", ""),
    ("2026-12-23", "fuel 50 and 20 pounds", "", "2026-12-23", "TRANSPORT", ""),
    ("2026-12-23", "fuel 70 tip 10 pounds", "", "2026-12-23", "TRANSPORT", ""),
    # A count of things beside one price.
    ("2026-12-23", "2 coffees 80 pounds", "80", "2026-12-23", "DINING", ""),
    ("2026-12-23", "اتنين قهوة بتمانين", "80", "2026-12-23", "DINING", ""),
    # Second thoughts.
    ("2026-12-23", "150 fuel no taxi", "150", "2026-12-23", "TRANSPORT", ""),
    ("2026-12-23", "150 groceries sorry I mean Talabat yesterday", "150", "2026-12-22", "DINING", "Talabat"),
    ("2026-12-23", "150 fuel yesterday no 2 days ago", "150", "2026-12-21", "TRANSPORT", ""),
    ("2026-12-23", "طلبات ١٥٠ لا قصدي ٢٠٠ امبارح", "200", "2026-12-22", "DINING", "Talabat"),
    # Words close to a shop's name that are not it, and money that is not a shop.
    ("2026-12-23", "150 car for cleaning", "150", "2026-12-23", "", ""),
    ("2026-12-23", "بنزين ٣٥ ريال سعودي", "", "2026-12-23", "TRANSPORT", ""),
])
def test_a_spoken_expense(c, today, phrase, amount, day, category, payee):
    setup = {"today": today, "payees": [], "shops": _shops(c),
             "categories": [{"value": code, "label": name, "group": "Personal"} for code, name in CATEGORIES]}
    assert json.loads(_node("-e", PARSE, json.dumps([[phrase], setup]))) == [[amount, day, category, payee]]


def test_saved_names_come_before_known_shops_and_are_offered_to_the_phone(c):
    setup = {"today": "2026-12-23", "shops": _shops(c), "categories": [{"value": "1", "label": "Gifts"}],
             "payees": [{"label": "Talabat", "category": "1"}, {"label": "Abdelrahman", "category": "1"}]}
    read = json.loads(_node("-e", PARSE, json.dumps([["150 Talabat", "150 abdul rahman"], setup])))
    assert read == [["150", "2026-12-23", "1", "Talabat"], ["150", "2026-12-23", "1", "Abdelrahman"]]
    names = _node("-e", """require('./lightning/ui/static/voice-expense.js');
        console.log(lightningVoiceNames(lightningVoiceContext(JSON.parse(process.argv[1]))));""", json.dumps(setup)).strip().split("|")
    assert names[:2] == ["Talabat", "Abdelrahman"] and "طلبات" in names and len(names) == len(set(names)) <= 150
    assert not [name for name in names if re.search(r"[|\n]", name) or len(name) > 40]


def test_a_misheard_word_is_guessed_and_an_ordinary_one_is_left_alone(c):
    """tests/voice_misheard.json: shops and everyday words as a recognizer misspells them, and purchases and people's names
    that are none of them. A clear guess is filled in, a close one is offered, and neither ever touches the amount."""
    words = json.loads((ROOT / "tests/voice_misheard.json").read_text(encoding="utf-8"))
    shops = _shops(c)
    setup = {"today": "2026-12-23", "payees": [], "shops": shops, "guesses": True, "categories": [
        {"value": code, "label": name, "group": "Personal"}
        for code, name in [*CATEGORIES, ("HOUSING", "Housing & rent"), ("GIFTS", "Gifts & donations"), ("EDUCATION", "Education")]]}
    home = {shop["label"]: shop["defaultCategory"] for shop in shops}
    said = [(word, target) for target, heard in words["heard"].items() for word in heard]
    filled = offered = 0
    for (word, target), (amount, day, category, payee, guesses) in zip(said, json.loads(_node(
            "-e", PARSE, json.dumps([[f"150 {word} yesterday" for word, _ in said], setup])))):
        assert amount in ("150", "") and day == "2026-12-22", word
        assert payee in (target, "") and category in (home.get(target, target), ""), (word, payee, category)
        filled += bool(payee or category)
        offered += target in [value for guess in guesses for value in (guess["payee"], guess["category"])]
        assert len(guesses) <= 3
    assert len(said) > 170 and filled >= .7 * len(said) and filled + offered >= .9 * len(said), (filled, offered, len(said))

    left = json.loads(_node("-e", PARSE, json.dumps([[f"150 {word} yesterday" for word in words["ordinary"]], setup])))
    wrong = [(word, got) for word, got in zip(words["ordinary"], left) if got[0] == "150" and (got[2] or got[3])]
    assert not wrong and len(words["ordinary"]) > 400
    assert sum(bool(got[4]) for got in left) <= .05 * len(left)           # a needless question is rare too


def test_egyptian_amounts_are_read_and_unclear_ones_are_asked():
    """r67 F11: thousands and halves as people say them, باكو, one-word thousands, piastres, and three everyday things."""
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is required for the phone parser")
    cases = [
        ("ألف ونص بنزين", "1500", "move"), ("بنزين ألف جنيه ونص", "1500", "move"), ("تلات تلاف ونص بنزين", "3500", "move"),
        ("بنزين اتناشر الف ونص", "12500", "move"), ("بنزين بمية وتمانين ونص", "180.50", "move"), ("بنزين ٢٠ جنيه ونص", "20.50", "move"),
        ("باكو بنزين", "1000", "move"), ("نص باكو بنزين", "500", "move"), ("باكو ونص بنزين", "1500", "move"),
        ("اتنين باكو بنزين", "2000", "move"), ("خمستلاف بنزين", "5000", "move"), ("بنزين تلتلاف وخمسمية", "3500", "move"),
        ("ربع جنيه بنزين", "0.25", "move"), ("بنزين خمسة وسبعين جنيه وتمانين قرش", "75.80", "move"), ("بنزين 75 جنيه و 5 قروش", "75.05", "move"),
        ("فولت العربية بخمسمية", "500", "move"), ("فسحة العيال 600 جنيه", "600", "fun"), ("دليڤري ١٥٠", "150", "dining"),
        # A packet is not a thousand pounds, half a kilo is not half a pound, and a fraction it cannot place is asked.
        ("باكو شاي 45 جنيه", "45", "dining"), ("باكو شاي", "", "dining"), ("لحمة 150 جنيه ونص كيلو", "", "food"),
        ("بنزين خمسين وربع", "", "move"), ("بنزين 1000 جنيه و 200 جنيه", "", "move"), ("بنزين 50 قرش", "", "move"),
    ]
    script = """
    require('./lightning/ui/static/voice-expense.js');
    const assert = require('node:assert/strict');
    const categories = [['dining','المطاعم'],['food','الأكل والبقالة'],['move','المواصلات'],['fun','الترفيه']]
      .map(([value,label])=>({value,label,group:'شخصي'}));
    const context = lightningVoiceContext({categories,payees:[],shops:[],today:'2026-03-01'});
    for (const [phrase,amount,category] of JSON.parse(process.argv[1])) {
      const draft = lightningVoiceParse(phrase,context);
      assert.deepEqual([draft.amount,draft.category],[amount,category],phrase);
    }
    """
    done = subprocess.run([node, "-e", script, json.dumps(cases)], cwd=Path(__file__).resolve().parents[1],
                          capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
