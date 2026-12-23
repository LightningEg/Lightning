/* Run by tests/test_voice_expense.py: every way of saying one expense, put together from its parts.
   Two rules: a plain sentence is read whole, and a spoilt one never fills in a wrong amount. */
require("../lightning/ui/static/voice-expense.js");
const assert = require("node:assert/strict");
const today = "2026-12-23";
const context = lightningVoiceContext({today, payees: [], shops: JSON.parse(process.argv[2]), categories: [
  ["dining", "Eating out"], ["food", "Food & groceries"], ["move", "Transportation"], ["bills", "Utilities & bills"],
  ["health", "Health"], ["shop", "Shopping"], ["fun", "Entertainment"]].map(([value, label]) => ({value, label, group: "Personal"}))});

const languages = [{
  amounts: [["150", "150"], ["EGP 150", "150"], ["150 pounds", "150"], ["£150", "150"], ["1:50", "150"], ["one hundred and fifty pounds", "150"],
    ["75.50", "75.50"], ["1,250", "1250"], ["twelve hundred", "1200"], ["85 EGP", "85"], ["twenty five pounds", "25"], ["two thousand", "2000"]],
  things: [["fuel", "move", ""], ["Talabat", "dining", "Talabat"], ["tala bat", "dining", "Talabat"], ["tell a bat", "dining", "Talabat"],
    ["Talabad", "dining", "Talabat"], ["Careem", "move", "Careem"], ["Kareem", "move", "Careem"], ["groceries", "food", ""], ["coffees", "dining", ""],
    ["Carrefour", "food", "Carrefour"], ["the pharmacy", "health", ""], ["McDonald's", "dining", "McDonald's"], ["Vodaphone", "bills", "Vodafone"],
    ["Shell", "move", "Shell Egypt"], ["electricity", "bills", ""], ["Breadfast", "food", "Breadfast"]],
  days: [["", "2026-12-23"], ["today", "2026-12-23"], ["yesterday", "2026-12-22"], ["2 days ago", "2026-12-21"], ["two days ago", "2026-12-21"], ["to days ago", "2026-12-21"],
    ["three days ago", "2026-12-20"], ["the day before yesterday", "2026-12-21"], ["a week ago", "2026-12-16"], ["15 December", "2026-12-15"],
    ["15th December", "2026-12-15"], ["December 15th", "2026-12-15"], ["the 15th of December", "2026-12-15"], ["fifteenth of December", "2026-12-15"],
    ["15 Dec", "2026-12-15"], ["fifteen December", "2026-12-15"], ["on the 3rd", "2026-12-03"], ["12/15", "2026-12-15"], ["30 November", "2026-11-30"]],
  shapes: ["{a} {t} {d}", "{a}, {t}, {d}", "{t} {a} {d}", "{t}, {a}, {d}", "{d}, {a} {t}", "{d} {t} {a}", "I spent {a} on {t} {d}", "{d} I paid {a} for {t}",
    "um {a} for uh {t} {d}", "add {a} {t} {d} please"],
  takeBacks: [["no", "200", "200"], ["sorry", "200 pounds", "200"], ["no wait", "200", "200"], ["I mean", "200", "200"]],
}, {
  amounts: [["١٥٠", "150"], ["150 جنيه", "150"], ["مية وخمسين جنيه", "150"], ["بمية وخمسين", "150"], ["خمسة وسبعين جنيه", "75"], ["٧٥٫٥٠", "75.50"],
    ["ألف ومتين", "1200"], ["ربعمية", "400"], ["تلات تلاف جنيه", "3000"], ["ب٨٥", "85"]],
  things: [["بنزين", "move", ""], ["طلبات", "dining", "Talabat"], ["من طلبات", "dining", "Talabat"], ["أوبر", "move", "Uber"], ["كارفور", "food", "Carrefour"],
    ["قهوة", "dining", ""], ["الصيدلية", "health", ""], ["كهربا", "bills", ""], ["بقالة", "food", ""], ["سينما", "fun", ""], ["فودافون", "bills", "Vodafone"], ["ماكدونالدز", "dining", "McDonald's"]],
  days: [["", "2026-12-23"], ["النهارده", "2026-12-23"], ["امبارح", "2026-12-22"], ["أول امبارح", "2026-12-21"], ["من يومين", "2026-12-21"],
    ["من ٣ أيام", "2026-12-20"], ["من تلات أيام", "2026-12-20"], ["من أسبوع", "2026-12-16"], ["١٥ ديسمبر", "2026-12-15"], ["يوم ١٥ ديسمبر", "2026-12-15"],
    ["خمستاشر ديسمبر", "2026-12-15"], ["يوم ١٥", "2026-12-15"], ["٣٠ نوفمبر", "2026-11-30"]],
  shapes: ["{a} {t} {d}", "{a}، {t}، {d}", "{t} {a} {d}", "{d} {a} {t}", "{d} {t} {a}", "دفعت {a} {t} {d}", "{d} صرفت {a} على {t}", "يعني {a} في {t} {d}"],
  takeBacks: [["لا", "200", "200"], ["لا قصدي", "٢٠٠ جنيه", "200"], ["معلش", "متين", "200"]],
}];

let whole = 0, spoilt = 0, asked = 0, corrected = 0;
const wrong = [];
const fill = (shape, a, t, d) => shape.replace("{a}", a).replace("{t}", t).replace("{d}", d).trim().replace(/^[,،] /, "").replace(/[,،]$/, "");
for (const {amounts, things, days, shapes, takeBacks} of languages) {
  for (const [a, amount] of amounts) for (const [t, category, payee] of things) for (const [d, date] of days) for (const shape of shapes) {
    const said = fill(shape, a, t, d);
    const heard = lightningVoiceParse(said, context);
    whole++;
    const got = [heard.amount, heard.category, heard.payee, heard.date].join("|");
    const want = [amount, category, payee, date].join("|");
    if (got !== want) wrong.push(`${said}  ->  ${got}  (wanted ${want})`);
    if (!amount || whole % 13) continue;  // a fixed sample, spread over every part
    // Spoilt: a word said twice, or swapped with the next. The amount is right, or it is asked for.
    const words = said.split(" ");
    for (let i = 0; i < words.length; i++) for (const change of ["twice", "swap"]) {
      const next = words.slice();
      if (change === "twice") next.splice(i, 0, words[i]);
      else if (i + 1 < words.length) [next[i], next[i + 1]] = [next[i + 1], next[i]];
      const read = lightningVoiceParse(next.join(" "), context);
      spoilt++;
      if (!read.amount) asked++;
      else if (a.split(" ").length === 1 && read.amount !== amount) wrong.push(`${change}: ${next.join(" ")}  ->  ${read.amount} (said ${amount})`);
    }
    for (const [regret, again, meant] of takeBacks) {
      const read = lightningVoiceParse(`${said} ${regret} ${again}`, context);
      corrected++;
      if (read.amount !== meant || read.category !== category || read.date !== date) wrong.push(`${said} ${regret} ${again}  ->  ${read.amount}|${read.category}|${read.date}`);
    }
  }
}
console.log(JSON.stringify({whole, corrected, spoilt, asked, wrong: wrong.length}));
assert.equal(wrong.length, 0, `${wrong.length} misread:\n` + wrong.filter((_, i) => i % Math.ceil(wrong.length / 60) === 0).join("\n"));
