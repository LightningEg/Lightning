"""Exercise the same local parser the phone loads, including code-switched input."""
import json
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
