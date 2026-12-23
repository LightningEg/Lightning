/* Local expense dictation. Match complete words and keep conflicting fields unresolved. */
(() => {
  const normalize = text => text.toLowerCase().normalize("NFKC")
    .replace(/[\u064b-\u065f\u0670ـ]/g, "").replace(/[أإآ]/g, "ا").replace(/ى/g, "ي").replace(/ة/g, "ه")
    .replace(/[٠-٩]/g, ch => String(ch.charCodeAt(0) - 1632)).replace(/[۰-۹]/g, ch => String(ch.charCodeAt(0) - 1776))
    .replace(/٫/g, ".").replace(/٬/g, ",").replace(/[^\p{L}\d.,/-]+/gu, " ").trim();

  const numbers = new Map();
  const add = (words, n) => numbers.set(normalize(words), n);
  const en = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(" ");
  const ar = "صفر واحد اتنين تلاته اربعه خمسه سته سبعه تمانيه تسعه عشره حداشر اتناشر تلتاشر اربعتاشر خمستاشر ستاشر سبعتاشر تمنتاشر تسعتاشر".split(" ");
  en.forEach((word, n) => add(word, n));
  ar.forEach((word, n) => add(word, n));
  const tens = "twenty thirty forty fifty sixty seventy eighty ninety".split(" ");
  const arabicTens = "عشرين تلاتين اربعين خمسين ستين سبعين تمانين تسعين".split(" ");
  tens.forEach((word, i) => {
    const base = (i + 2) * 10;
    add(word, base);
    add(arabicTens[i], base);
    for (let n = 1; n < 10; n++) {
      add(word + " " + en[n], base + n);
      add(ar[n] + " و" + arabicTens[i], base + n);
    }
  });
  // How the same numbers are also said or written down by a recognizer: "ثلاثة وثمانين", "ميت جنيه", "ربعميت".
  const spelt = {"ثلاثه":3, "ثمانيه":8, "اثنين":2, "اثنان":2, "تمانيا":8};
  const speltTens = {"ثلاثين":30, "ثمانين":80};
  for (const [word, n] of Object.entries(spelt)) add(word, n);
  for (const [word, n] of Object.entries(speltTens)) add(word, n);
  const units = [...ar.slice(1, 10).map((word, i) => [word, i + 1]), ...Object.entries(spelt)];
  const allTens = [...arabicTens.map((word, i) => [word, (i + 2) * 10]), ...Object.entries(speltTens)];
  for (const [unit, n] of units) for (const [ten, base] of allTens) add(unit + " و" + ten, base + n);
  for (const [stem, n] of [["م",1],["تلتم",3],["تلاتم",3],["ثلاثم",3],["ربعم",4],["اربعم",4],["خمسم",5],["ستم",6],
    ["سبعم",7],["تمنم",8],["تمانم",8],["ثمانم",8],["تسعم",9]]) {
    for (const end of ["يه", "يت", "ئه", "ائه"]) add(stem + end, n * 100);
  }
  for (const word of ["متين", "ميتين", "مئتين"]) add(word, 200);
  for (const [short, n] of [["تلات",3],["تلت",3],["ثلاث",3],["اربع",4],["خمس",5],["ست",6],["سبع",7],["تمن",8],["تمان",8],["ثمان",8],["تسع",9],["عشر",10]]) {
    for (const many of ["تلاف", "الاف", "ت الاف"]) add(short + " " + many, n * 1000);
  }
  for (const [word, n] of [["ميه",100],["مئه",100],["مائه",100],["ميتين",200],["مئتين",200],
    ["تلتميه",300],["تلاتميه",300],["ربعمية",400],["خمسمية",500],["ستمية",600],
    ["سبعمية",700],["تمنمية",800],["تسعمية",900],["الف",1000],["الفين",2000]]) add(word,n);
  for (let n = 1; n < 10; n++) add(en[n] + " hundred", n * 100);
  for (let n = 11; n < 20; n++) add(en[n] + " hundred", n * 100);
  add("a hundred", 100);
  for (let n = 1; n < 10; n++) add(en[n] + " thousand", n * 1000);

  // Only join a smaller group after a spoken scale: "one thousand two hundred and ten".
  // Keep separate prices, including "a hundred pounds and fifty pounds", as separate candidates.
  function group(parts, start, conjunction) {
    let i = start;
    if (conjunction && ["and", "و"].includes(parts[i])) i++;
    let word = parts[i] || "";
    if (conjunction && word.startsWith("و") && !numbers.has(word)) word = word.slice(1);
    if (!conjunction && word.startsWith("ب") && !numbers.has(word)) word = word.slice(1);  // "بمية وعشرين": for 120
    const pair = word + " " + parts[i + 1];
    if (numbers.has(pair)) return {value: numbers.get(pair), end: i + 2};
    if (numbers.has(word)) return {value: numbers.get(word), end: i + 1};
    return null;
  }

  const thousand = new Set(["thousand", "الف", "الاف", "تلاف"]);

  function amounts(words) {
    const parts = words.replace(/([a-z])-(?=[a-z])/g, "$1 ").split(/\s+/);
    const found = [];
    for (let i = 0; i < parts.length;) {
      const token = parts[i].replace(/^[وب](?=\d)/, "");
      if (/^\d[\d,.]*$/.test(token)) {
        const valid = /^(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,2})?$/.test(token);
        if (/^\d{1,3}$/.test(token) && thousand.has(parts[i + 1])) {  // "3 thousand", "٣ آلاف"
          found.push(String(Number(token) * 1000));
          i += 2;
          continue;
        }
        found.push(valid ? token.replace(/,/g, "") : "");
        i++;
        continue;
      }
      let head = group(parts, i, false);
      if (!head && token.startsWith("و")) {
        head = group(parts, i, true);
        // "... وعشرين" with no number read before it is the end of one that was not understood: ask, never save the tail.
        if (head && !found.length && i > 0) { found.push(""); i = head.end; continue; }
      }
      if (!head) {
        if (["thousand", "hundred", "الاف"].includes(token)) found.push("");
        i++;
        continue;
      }
      let value = head.value;
      i = head.end;
      const join = scales => {
        for (const scale of scales) {
          if (value < scale || value % scale !== 0) continue;
          const tail = group(parts, i, true);
          if (tail && tail.value > 0 && tail.value < scale) {
            value += tail.value;
            i = tail.end;
          }
        }
      };
      // "twelve thousand", "مية وخمسين ألف": the whole small number is counted in thousands, then the rest joins.
      if (value > 0 && value < 1000) {
        join([100]);
        if (thousand.has(parts[i])) { value *= 1000; i++; }
      }
      join([1000, 100]);
      found.push(String(value));
    }
    return found;
  }

  const aliases = [["fuel","petrol","بنزين"],["shell","شل"],["carrefour","كارفور"],["groceries","food groceries","بقاله"],["taxi","تاكسي"],
    ["uber","اوبر"],["careem","كريم"],["talabat","طلبات"],["amazon","امازون"],["noon","نون"],["vodafone","فودافون"],["mcdonalds","ماكدونالدز"],
    ["coffee","قهوه"],["pharmacy","صيدليه"],["transportation","transport","المواصلات","مواصلات"],["eating out","restaurant","المطاعم","مطعم","مطاعم"]];
  // What people say for the categories every profile starts with. Used only when none of the person's own names matched.
  const everyday = [
    [["transportation","المواصلات"], "fuel petrol gas gasoline diesel taxi cab uber careem indrive didi swvl metro bus microbus tuktuk parking garage train toll بنزين سولار تاكسي اوبر مترو اتوبيس ميكروباص توكتوك مواصلات مشوار توصيله جراج ركنه باركينج قطر كارته"],
    [["eating out","المطاعم"], "restaurant lunch dinner breakfast coffee cafe pizza burger sandwich shawarma koshary koshari falafel tea juice dessert takeaway delivery مطعم غدا الغدا عشا فطار قهوه كافيه بيتزا كشري شاورما برجر ساندوتش سندوتش فول طعميه شاي عصير حلويات دليفري"],
    [["food & groceries","الاكل والبقاله"], "groceries grocery supermarket market food vegetables vegetable fruit bread milk eggs egg cheese meat chicken rice بقاله سوبرماركت ماركت لبن اكل خضار فاكهه لحمه فراخ عيش بيض جبنه رز سمك"],
    [["utilities & bills","المرافق والفواتير"], "electricity water internet wifi phone mobile recharge bill كهربا كهرباء مياه نت انترنت غاز فاتوره موبايل رصيد شحن"],
    [["housing & rent","السكن والايجار"], "rent ايجار"],
    [["health","الصحه"], "pharmacy medicine doctor dentist hospital clinic صيدليه دوا ادويه دكتور مستشفي عياده كشف تحاليل"],
    [["shopping","التسوق"], "clothes shoes shoe shirt jacket trousers dress هدوم لبس جزمه قميص بنطلون فستان"],
    [["entertainment","الترفيه"], "cinema movie playstation سينما فيلم بلايستيشن"]
  ].map(([names, words]) => [names.map(normalize), new Set(words.split(" ").map(normalize))]);
  function usualCategory(words, categories) {
    const said = new Set(words.split(" ").flatMap(word => [word, word.replace(/(?<=[a-z]{3})s$/, ""), word.replace(/^(?:وال|بال|لل|ال|ب|ل|و)(?=.{3})/, "")]));
    const found = everyday.filter(([, spoken]) => [...said].some(word => spoken.has(word)));
    if (found.length !== 1) return [];
    const named = categories.filter(option => found[0][0].includes(normalize(option.label)));
    const work = ["work", "عمل", "شغل", "الشغل"].some(word => said.has(word));
    const group = named.filter(option => (work ? ["work", "عمل"] : ["personal", "شخصي"]).includes(normalize(option.group || "")));
    return group.length === 1 ? group : named;
  }

  function nameIndex(options) {
    return options.map(option => {
      const name = normalize(option.label);
      const nicknames = (option.aliases || []).map(normalize);
      const translations = aliases.find(group => group.includes(name)) || [];
      const phrases = [name, ...nicknames, ...translations.filter(word => word !== name)];
      const sounds = phrases.map(phrase => phrase.replace(/ /g, "")).map(text => ({text, sound: consonants(text)}))
        .filter(({sound}) => sound.length >= 4);
      return {option, name, phrases, sounds};
    });
  }

  function voiceContext({categories, payees, today, shops = []}) {
    return {categories, today, categoryNames: nameIndex(categories), payeeNames: nameIndex(payees), shopNames: nameIndex(shops)};
  }

  // A recognizer that does not know a name writes what it sounds like: "tala bat", "tell a bat", "talabad".
  // The same consonants, and at most two letters apart, is that name. Short names ("KFC") must be exact.
  const consonants = word => word.replace(/ph/g, "f").replace(/[^a-z]|[aeiouyhw]/g, "").replace(/[cq]/g, "k").replace(/p/g, "b")
    .replace(/v/g, "f").replace(/d/g, "t").replace(/z/g, "s").replace(/(.)\1+/g, "$1");
  function apart(a, b) {
    let row = Array.from({length: b.length + 1}, (_, i) => i);
    for (let i = 1; i <= a.length; i++) {
      const next = [i];
      for (let j = 1; j <= b.length; j++) next[j] = Math.min(row[j] + 1, next[j - 1] + 1, row[j - 1] + (a[i - 1] !== b[j - 1]));
      row = next;
    }
    return row[b.length];
  }
  function soundsLike(words, names) {
    const parts = words.split(" ");
    const known = names.flatMap(({option, sounds}) => sounds.map(sound => ({option, ...sound})));
    const found = new Map();
    for (let i = 0; i < parts.length; i++) for (let n = 1; n <= 3 && i + n <= parts.length; n++) {
      const said = parts.slice(i, i + n).join("");
      if (!/^[a-z]+$/.test(said)) break;
      for (const {option, text, sound} of known) {
        if (sound === consonants(said) && apart(said, text) <= 2) found.set(option, parts.slice(i, i + n).join(" "));
      }
    }
    return found.size === 1 ? [...found][0] : null;
  }

  function matches(words, names) {
    const found = [];
    const padded = " " + words + " ";
    for (const {option, name, phrases} of names) {
      for (const phrase of phrases) {
        if (!phrase) continue;
        // Arabic joins small words to a name: "من طلبات", "بطلبات", "للصيدلية".
        const joined = /^[\u0621-\u064a]{4}/.test(phrase) ? ["", "ب", "ل", "و", "ال", "بال", "لل"] : [""];
        for (const prefix of joined) {
          const pos = padded.indexOf(" " + prefix + phrase + " ");
          if (pos < 0) continue;
          found.push({option, pos, end: pos + prefix.length + phrase.length, exact: phrase === name});
          break;
        }
      }
    }
    return [...new Set(found.filter(a => !found.some(b => b.pos <= a.pos && b.end >= a.end &&
      (b.end-b.pos > a.end-a.pos || (b.exact && !a.exact)))).map(a => a.option))];
  }

  const monthNames = [
    ["january", "يناير"], ["february", "فبراير"], ["march", "مارس"], ["april", "ابريل"],
    ["may", "مايو"], ["june", "يونيو"], ["july", "يوليو"], ["august", "اغسطس"],
    ["september", "سبتمبر"], ["october", "اكتوبر"], ["november", "نوفمبر"], ["december", "ديسمبر"]
  ];
  const months = new Set(monthNames.flat());
  const monthPattern = [...months].join("|");
  const shortMonths = "jan feb mar apr may jun jul aug sep oct nov dec".split(" ");
  const monthOf = name => {
    const full = monthNames.findIndex(names => names.includes(name));
    return (full >= 0 ? full : shortMonths.indexOf(name.slice(0, 3))) + 1;
  };

  // Days as they are said or written: 15, 15th, fifteen, fifteenth, خمستاشر.
  const dayWords = new Map();
  for (const [word, n] of numbers) if (n >= 1 && n <= 31) dayWords.set(word, n);
  "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth"
    .split(" ").forEach((word, i) => {
      dayWords.set(word, i + 1);
      if (i < 9) dayWords.set("twenty " + word, i + 21);
    });
  for (const [word, n] of [["twentieth", 20], ["thirtieth", 30], ["thirty first", 31], ["واحد وتلاتين", 31]]) dayWords.set(word, n);
  const longestFirst = words => [...words].sort((x, y) => y.length - x.length).join("|");
  const ordinals = longestFirst([...dayWords.keys()].filter(word => /(?:st|nd|rd|th|first|second|third)$/.test(word)));
  const day = "\\d{1,2}(?:st|nd|rd|th)?|" + longestFirst(dayWords.keys());
  const dayNumber = said => dayWords.get(said) || Number.parseInt(said, 10);
  const month = longestFirst([...months, ...shortMonths, "sept"]);
  const year = "(?: (20\\d\\d))?";
  const money = "(?= (?:egp|le|pounds?|جنيه|جنيها)(?: (?!\\d)|$))";
  // "20 december 15": the amount can be either number, so neither is taken.
  const eitherWay = new RegExp(`(?:^| )(\\d{1,2}) (?:${month}) \\d{1,2}(?= |$)(?!${money})`, "g");
  const dayThenMonth = new RegExp(`(?:^| )(?:(?:on|the|يوم) )*(${day}) (?:of )?(${month})${year}(?= |$)`, "g");
  const monthThenDay = new RegExp(`(?:^| )(?:on )?(${month}) (?:the )?(${day})${year}(?= |$)(?!${money})`, "g");
  const dayAlone = new RegExp(`(?:^| )(?:(?:on )?the (${ordinals}|\\d{1,2}(?:st|nd|rd|th))|on (\\d{1,2}(?:st|nd|rd|th))|يوم (${day}))(?= |$)`, "g");
  // The price ran into the day: "15015 december".
  const runTogether = new RegExp(`(?:^| )\\d{2,3}(?:0[1-9]|[12]\\d|3[01])(?:th|st|nd|rd)? (?:of )?(?=(?:${month})(?: |$))`, "g");
  const countWords = [...dayWords].filter(([, n]) => n <= 30);
  const count = "\\d{1,3}|an?|" + longestFirst([...countWords.map(([word]) => word), "تلات", "اربع", "خمس", "ست", "سبع", "تمن", "تسع", "عشر"]);
  const howMany = said => ({a:1, an:1, "تلات":3, "اربع":4, "خمس":5, "ست":6, "سبع":7, "تمن":8, "تسع":9, "عشر":10})[said]
    || dayWords.get(said) || Number(said);
  const daysBack = new RegExp(`(?:^| )(?:(${count}) (days?|weeks?) (?:ago|back)|(?:من|قبل) (${count}) (ايام|يوم|اسابيع))(?= |$)`, "g");

  function readDate(words, today) {
    const days = new Set();
    let gluedAmount = false;
    const shift = back => {
      const date = new Date(today + "T12:00:00Z");
      date.setUTCDate(date.getUTCDate() - back);
      return date.toISOString().slice(0, 10);
    };
    const real = (y, m, d) => {
      const iso = [y, m, d].map(n => String(n).padStart(2, "0")).join("-");
      const date = new Date(iso + "T12:00:00Z");
      return !Number.isNaN(date.getTime()) && date.toISOString().startsWith(iso) ? iso : "";
    };
    const record = (...parts) => { days.add(real(...parts)); return " "; };
    // Money already spent has a day already past: in January "15 December" is last month's. A day long ago is asked.
    const lately = (m, d, y) => {
      if (y) return record(y, m, d);
      const thisYear = Number(today.slice(0, 4));
      const iso = real(thisYear, m, d);
      if (iso && iso <= today) { days.add(iso); return " "; }
      const before = real(thisYear - 1, m, d);
      days.add(before >= shift(183) ? before : "");
      return " ";
    };
    const daysAgo = back => { days.add(shift(back)); return " "; };
    words = words.replace(/\b(\d{4})-(\d{2})-(\d{2})\b/g, (_, y, m, d) => record(y, m, d));
    // 12/15 and 15/12 can only be one day. 5/6 can be two, and is asked below.
    words = words.replace(/(?:^| )(\d{1,2})[/-](\d{1,2})(?:[/-](20\d\d))?(?= |$)/g, (all, a, b, y) =>
      (Number(a) > 12) === (Number(b) > 12) ? all : Number(a) > 12 ? lately(b, a, y) : lately(a, b, y));
    words = words.replace(runTogether, () => { gluedAmount = true; days.add(""); return " "; });
    words = words.replace(eitherWay, () => { days.add(""); return " "; });
    words = words.replace(dayThenMonth, (_, d, m, y) => lately(monthOf(m), dayNumber(d), y));
    words = words.replace(monthThenDay, (_, m, d, y) => lately(monthOf(m), dayNumber(d), y));
    words = words.replace(/(?:^| )(?:(?:the )?day before yesterday|اول (?:امبارح|مبارح)|(?:من|قبل) يومين)(?= |$)/g, () => daysAgo(2));
    words = words.replace(/(?:^| )(to|too|for) days ago(?= |$)/g, (_, said) => daysAgo(said === "for" ? 4 : 2));  // two, four
    words = words.replace(/(?:^| )(?:من|قبل) (اسبوعين|اسبوع)(?= |$)/g, (_, said) => daysAgo(said === "اسبوع" ? 7 : 14));
    words = words.replace(daysBack, (all, en, unit, ar, arUnit, at, whole) => {
      const n = howMany(en || ar);
      // "150, 2 days ago" can be written "152 days ago": with no other number, its last digit is the days.
      const rest = whole.slice(0, at) + whole.slice(at + all.length);
      const others = amounts(rest);
      if (n > 31 && n % 10 > 1 && !others.length) { gluedAmount = true; return daysAgo(n % 10); }
      if (n > 31 && others.some(other => Number(other) <= 31)) { gluedAmount = true; days.add(""); return " "; }  // "two 150 days ago"
      return daysAgo(n * (/week|اسابيع/.test(unit || arUnit) ? 7 : 1));
    });
    words = words.replace(dayAlone, (_, a, b, c) => {
      const d = String(dayNumber(a || b || c)).padStart(2, "0");
      const thisMonth = real(today.slice(0, 4), today.slice(5, 7), d);
      const last = shift(Number(today.slice(8)));  // the last day of the month before
      days.add(thisMonth && thisMonth <= today ? thisMonth : real(last.slice(0, 4), last.slice(5, 7), d));
      return " ";
    });
    words = words.replace(/(?:^| )(yesterday|امبارح|مبارح|البارح|امس|today|النهارده|النهاردا|انهارده|اليوم)(?= |$)/g, (_, word) =>
      daysAgo(["today", "النهارده", "النهاردا", "انهارده", "اليوم"].includes(word) ? 0 : 1));
    // Ask for ambiguous calendar expressions. Remove their numbers before reading the price.
    words = words.replace(/\b\d+[/-]\d+(?:[/-]\d+)?\b/g, () => { days.add(""); return " "; });
    words = words.replace(/(?:^| )(?:\d+ days? ago|من \d+ ايام)(?= |$)/g, () => { days.add(""); return " "; });
    const unclear = words.split(" ").some(word => months.has(word) ||
      /^(?:last|ago|tomorrow|اول|بكره|السبت|الاحد|الاتنين|الثلاثاء|الاربعاء|الخميس|الجمعه|monday|tuesday|wednesday|thursday|friday|saturday|sunday)$/.test(word));
    if (unclear) days.add("");
    return {words: words.trim().replace(/\s+/g, " "), spoken: days.size > 0, gluedAmount,
      value: days.size > 1 ? "" : days.size === 1 ? [...days][0] : today};
  }

  // People change their minds aloud: "150 fuel, no, 200", "بنزين ١٥٠ لا قصدي ٢٠٠". What is said last stands, field by field.
  const takenBack = /(?:^|[\s,.،])(?:no[\s,.]+(?:wait|sorry|actually|i mean|make it)|no|sorry|i mean|i meant|actually|wait|make it|scratch that|لا[\s,.،]+(?:قصدي|اقصد|أقصد|استنى|معلش|خليها|خليهم)|لا|لأ|قصدي|اقصد|أقصد|معلش|آسف|اسف|خليها|خليهم)(?=[\s,.،]|$)/giu;
  function parse(text, context) {
    const ready = context.payeeNames ? context : voiceContext(context);
    const parts = text.split(takenBack).map(part => part.trim()).filter(Boolean);
    let draft = read(parts[0] || "", ready);
    for (const part of parts.slice(1)) {
      const next = read(part, ready);
      const merged = {...draft};
      if (next.amount || next.amountQuestion) Object.assign(merged, {amount: next.amount, amountQuestion: next.amountQuestion, multipleAmounts: next.multipleAmounts});
      if (next.category || next.payee || next.choices.length) Object.assign(merged, {category: next.category, choices: next.choices, payee: next.payee});
      if (next.dateSpoken) Object.assign(merged, {date: next.date, dateSpoken: true});
      merged.whole = !!merged.amount && !!(merged.category || merged.payee || merged.choices.length);
      draft = merged;
    }
    return draft;
  }

  // "2 coffees 80 pounds", "اتنين قهوة بتمانين": a small count of things beside one marked price is not a second price.
  const aCount = new RegExp(`(?:^| )(?:[2-9]|1[0-2]|${longestFirst([...numbers].filter(([, n]) => n >= 2 && n <= 12).map(([word]) => word))}) (?=(\\p{L}{3,})(?: |$))`, "gu");
  const notAThing = new Set("and plus pounds pound egp egyptian tip tips total for each hundred thousand جنيه جنيها بقشيش الاف تلاف الف ونص".split(" "));
  const marked = /(?: |^)(?:egp|for|ب) ?\d|(?:^| )ب\d|(?: |^)\S+ (?:pounds?|egp|جنيه|جنيها)(?: |$)/;
  function onePrice(words) {
    const all = amounts(words);
    if (all.length < 2) return all;
    const priced = [...words.matchAll(/(?:^| )ب(\S+)/g)].some(([, word]) => numbers.has(word));
    if (marked.test(words) || priced) {
      const left = amounts(words.replace(aCount, (found, thing) => notAThing.has(thing) || numbers.has(thing) || numbers.has(thing.slice(1)) ? found : " "));
      if (left.length === 1) return left;
    }
    // Said twice in a row: "150, 150 pounds fuel".
    return all.every(value => value && value === all[0]) && !/(?:^| )(?:and|plus|و\S*)(?= |$)/.test(words) ? [all[0]] : all;
  }

  function read(text, context) {
    const {categories, categoryNames, payeeNames, shopNames, today} = context;
    // "one fifty" can come back as the time 1:50.
    const normalized = normalize(text.replace(/(^|\s)(\d{1,2}):([0-5]\d)(?!\d|\s*[ap]\.?m)/gi, "$1$2$3")).replace(/[.,](?!\d)/g, " ").replace(/\s+/g, " ").trim();
    const tokens = normalized.split(" ");
    const date = readDate(normalized, today);
    let words = date.words;
    let cats = matches(words, categoryNames);
    const isForeign = /(?:^| )(?:ريال|riyals?|sar)(?= |$)/.test(words);  // "ريال سعودي" is money, not the shop Seoudi
    let parties = matches(words, payeeNames);
    if (!parties.length && !isForeign) parties = matches(words, shopNames);
    if (!parties.length && !cats.length) {
      const near = soundsLike(words, payeeNames) || soundsLike(words, shopNames);
      if (near) {
        parties = [near[0]];
        words = (" " + words + " ").replace(" " + near[1] + " ", " ").trim();
      }
    }
    // Strip matched names and their aliases before looking for prices (for example, "Studio 54").
    for (const option of [...cats, ...parties]) {
      for (const name of [option.label, ...(option.aliases || [])]) {
        words = (" " + words + " ").replaceAll(" " + normalize(name) + " ", " ").trim();
      }
    }
    // A single explicitly labelled total can distinguish the final price from tip or line items.
    // Limit it to the final clause so a subtotal or later adjustment cannot become the amount paid.
    const totalMarker = /(?:^| )(?:grand total|total paid|total|الاجمالي|اجمالي|المجموع)(?= |$)/g;
    const markers = [...words.matchAll(totalMarker)];
    const tail = markers.length === 1 ? words.slice(markers[0].index + markers[0][0].length).trim() : "";
    const totalWords = tail.replace(/(?:^| )(?:egyptian pounds?|pounds?|egp|جنيه|جنيها)(?= |$)/g, " ").trim();
    const justNumber = totalWords && totalWords.split(/ +/).every(word => numbers.has(word) ||
      numbers.has(word.replace(/^و/, "")) || /^(?:[\d.,]+|and|و|hundred|thousand)$/.test(word));
    const subtotal = /(?:^| )sub total(?= |$)/.test(words);
    const explicitTotal = !subtotal && justNumber && amounts(totalWords).length === 1;
    const values = date.gluedAmount ? [] : onePrice(explicitTotal ? totalWords : words);
    const change = /(?:^| )(?:change|cash back|الباقي|باقي|فكه)(?= |$)/.test(words);
    const unitPrice = /(?:^| )(?:each|per|apiece|للواحد|للواحده|للقطعه|للكيلو)(?= |$)/.test(words);
    const foreign = /[$€]/.test(text) || /(?:^| )british pounds?(?= |$)/.test(normalized) || tokens.some(token =>
      /^(?:usd|eur|gbp|sar|aed|sterling|استرليني|استرلينيه|riyals?|dirhams?|dollars?|euros?|دولار|يورو|ريال|درهم)$/.test(token));
    const half = !explicitTotal && /(?:جنيه|جنيها|pounds?) (?:ونص|and a half)(?: |$)/.test(words);
    const amount = values.length === 1 && Number(values[0]) > 0 ? values[0] : "";
    const unsupported = /[$€]/.test(text) || tokens.some(token =>
      /^(?:million|مليون|قرش|قروش|piastres?|cents?|dollars?|دولار|euros?|يورو|quarter|ربع|وربع|الا|point|فاصله|negative|minus|سالب)$/.test(token)) ||
      /(?:^| )-\d/.test(words);
    const unknownFraction = !explicitTotal && !half && tokens.some(word => ["ونص", "نص", "نصف", "half"].includes(word));
    const payee = parties.length === 1 ? parties[0] : null;
    const history = categories.filter(o => payee?.history?.includes(o.value));
    if (!cats.length && !history.length && !payee?.defaultCategory && !payee?.category) cats = usualCategory(date.words, categories);
    let category = "";
    if (cats.length === 1) category = cats[0].value;
    else if (!cats.length && payee) category = payee.defaultCategory || (history.length < 2 && payee.category) || "";

    let price = amount;
    if (unsupported || unknownFraction || (half && price.includes("."))) price = "";
    else if (price && half) price += ".50";
    let amountQuestion = "";
    if (foreign) amountQuestion = "currency";
    else if (!explicitTotal && (change || unitPrice || subtotal || (markers.length && values.length > 1))) amountQuestion = "total";
    else if (/(?:^| )(?:about|around|approximately|maybe|حوالي|تقريبا|يمكن|مش|not)(?= |$)/.test(words))
      amountQuestion = "confirm";
    else if (values.length > 1) amountQuestion = "multiple";
    if (amountQuestion) price = "";
    return {
      amount: price,
      amountQuestion,
      category,
      choices: (cats.length ? cats : history).map(item => {
        const same = (cats.length ? cats : history).some(other => other !== item && other.label === item.label);
        return same && item.group ? {...item, label:item.group + " › " + item.label} : item;
      }),
      dateSpoken: date.spoken,
      whole: !!price && !!(category || payee || cats.length),
      payee: payee?.label || "",
      date: date.value,
      multipleAmounts: values.length > 1
    };
  }
  globalThis.lightningExpenseContext = (form, today) => {
    const categories = [...form.elements.namedItem("category_id").options].filter(o => !o.disabled && o.dataset.movement === "OUTFLOW")
      .map(o => ({label:o.textContent.trim(), value:o.value, group:o.closest("optgroup")?.label}));
    const payees = [...form.querySelectorAll("#popup-counterparties option")].map(o => ({
      label: o.value,
      aliases: JSON.parse(o.dataset.aliases || "[]"),
      defaultCategory: o.dataset.defaultCategory,
      category: o.dataset.category,
      history: (o.dataset.history || "").split(",").filter(Boolean)
    }));
    const shops = JSON.parse(form.querySelector("[data-voice-entry]")?.dataset.voiceShops || "[]");
    return voiceContext({categories, payees, today, shops});
  };
  // What the phone's recognizer is told to expect: this person's payees first, then categories and known shops.
  globalThis.lightningVoiceNames = context => {
    const names = [context.payeeNames, context.categoryNames, context.shopNames].flatMap(list =>
      list.flatMap(({option}) => [option.label, ...(option.aliases || [])])).map(name => name.replace(/[|\s]+/g, " ").trim());
    return [...new Set(names)].filter(name => name && name.length <= 40).slice(0, 150).join("|");
  };
  globalThis.lightningVoiceContext = voiceContext;
  globalThis.lightningVoiceParse = parse;
})();
