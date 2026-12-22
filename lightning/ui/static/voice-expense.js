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
    [["transportation","المواصلات"], "fuel petrol gas taxi uber careem metro bus microbus parking train بنزين سولار تاكسي اوبر مترو اتوبيس ميكروباص مواصلات جراج ركنه قطر"],
    [["eating out","المطاعم"], "restaurant lunch dinner breakfast coffee cafe pizza burger مطعم غدا عشا فطار قهوه كافيه بيتزا كشري شاورما"],
    [["food & groceries","الاكل والبقاله"], "groceries grocery supermarket market food vegetables fruit bread milk بقاله سوبرماركت ماركت لبن اكل خضار فاكهه لحمه فراخ عيش"],
    [["utilities & bills","المرافق والفواتير"], "electricity water internet phone bill كهربا كهرباء مياه نت انترنت غاز فاتوره"],
    [["housing & rent","السكن والايجار"], "rent ايجار"],
    [["health","الصحه"], "pharmacy medicine doctor صيدليه دوا ادويه دكتور"],
    [["shopping","التسوق"], "clothes shoes هدوم لبس جزمه"],
    [["entertainment","الترفيه"], "cinema movie سينما فيلم"]
  ].map(([names, words]) => [names.map(normalize), new Set(words.split(" ").map(normalize))]);
  function usualCategory(words, categories) {
    const said = new Set(words.split(" ").flatMap(word => [word, word.replace(/^(?:وال|بال|لل|ال|ب|ل|و)(?=.{3})/, "")]));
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
      return {option, name, phrases: [name, ...nicknames, ...translations.filter(word => word !== name)]};
    });
  }

  function voiceContext({categories, payees, today}) {
    return {categories, today, categoryNames: nameIndex(categories), payeeNames: nameIndex(payees)};
  }

  function matches(words, names) {
    const found = [];
    const padded = " " + words + " ";
    for (const {option, name, phrases} of names) {
      for (const phrase of phrases) {
        if (!phrase) continue;
        const pos = padded.indexOf(" " + phrase + " ");
        if (pos >= 0) found.push({option, pos, end: pos + phrase.length, exact: phrase === name});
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
  const calendarDay = new RegExp("(?:^| )(?:(\\d{1,2}) (" + monthPattern + ")|(" + monthPattern +
    ") (\\d{1,2}))(?: (\\d{4}))?(?= |$)", "g");

  function readDate(words, today) {
    const days = new Set();
    const record = (year, month, day) => {
      const iso = [year, month, day].map(n => String(n).padStart(2, "0")).join("-");
      const date = new Date(iso + "T12:00:00Z");
      days.add(!Number.isNaN(date.getTime()) && date.toISOString().startsWith(iso) ? iso : "");
      return " ";
    };
    words = words.replace(/\b(\d{4})-(\d{2})-(\d{2})\b/g, (_, y, m, d) => record(y, m, d));
    words = words.replace(calendarDay, (_, before, name1, name2, after, year) => {
      const month = monthNames.findIndex(names => names.includes(name1 || name2)) + 1;
      return record(year || today.slice(0, 4), month, before || after);
    });
    const daysAgo = count => {
      const date = new Date(today + "T12:00:00Z");
      date.setUTCDate(date.getUTCDate() - count);
      days.add(date.toISOString().slice(0, 10));
      return " ";
    };
    words = words.replace(/(?:^| )(?:the day before yesterday|اول (?:امبارح|مبارح)|من يومين|two days ago)(?= |$)/g,
      () => daysAgo(2));
    words = words.replace(/(?:^| )(?:(\d{1,3}) days? ago|من (\d{1,3}) (?:ايام|يوم))(?= |$)/g,
      (_, en, ar) => daysAgo(Number(en || ar)));
    words = words.replace(/(?:^| )(yesterday|امبارح|مبارح|البارح|امس|today|النهارده|النهاردا|انهارده|اليوم)(?= |$)/g, (_, word) => {
      const date = new Date(today + "T12:00:00Z");
      if (!["today", "النهارده", "النهاردا", "انهارده", "اليوم"].includes(word)) date.setUTCDate(date.getUTCDate() - 1);
      days.add(date.toISOString().slice(0, 10));
      return " ";
    });
    // Ask for ambiguous calendar expressions. Remove their numbers before reading the price.
    words = words.replace(/\b\d+[/-]\d+(?:[/-]\d+)?\b/g, () => { days.add(""); return " "; });
    words = words.replace(/(?:^| )(?:\d+ days? ago|من \d+ ايام)(?= |$)/g, () => { days.add(""); return " "; });
    const unclear = words.split(" ").some(word => months.has(word) ||
      /^(?:last|ago|tomorrow|اول|بكره|السبت|الاحد|الاتنين|الثلاثاء|الاربعاء|الخميس|الجمعه|monday|tuesday|wednesday|thursday|friday|saturday|sunday)$/.test(word));
    if (unclear) days.add("");
    return {words: words.trim().replace(/\s+/g, " "), spoken: days.size > 0,
      value: days.size > 1 ? "" : days.size === 1 ? [...days][0] : today};
  }

  function parse(text, context) {
    const {categories, categoryNames, payeeNames, today} = context.payeeNames ? context : voiceContext(context);
    const normalized = normalize(text).replace(/[.,](?!\d)/g, " ").replace(/\s+/g, " ").trim();
    const tokens = normalized.split(" ");
    const date = readDate(normalized, today);
    let words = date.words;
    let cats = matches(words, categoryNames);
    const parties = matches(words, payeeNames);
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
    const values = amounts(explicitTotal ? totalWords : words);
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
    return voiceContext({categories, payees, today});
  };
  globalThis.lightningVoiceContext = voiceContext;
  globalThis.lightningVoiceParse = parse;
})();
