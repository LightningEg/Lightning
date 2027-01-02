/* The Add popup (guideline C09.8, owner 2026-12-24): Expense, Income, Transfer and Invest on one calm sheet.
   The amount and two tiles are on top; under the wave one place holds the keys, a tile's choices (with a search bar that
   filters as you type), the split and the rare options, one at a time.
   Everything here is a layer over named fields: the tiles read and write them, and the form posts them. */
(() => {
  const voiceAssets = document.currentScript.dataset;  // the dictation code, asked for only where the phone can listen
  const plain = (text) => (text || "").toLocaleLowerCase().normalize("NFKD").replace(/[\u0300-\u036f\u064b-\u0652]/g, "")
    .replace(/[أإآ]/g, "ا").replace(/ى/g, "ي").replace(/ة/g, "ه").trim();
  const SVG = "http://www.w3.org/2000/svg";
  const mark = (path) => {
    const svg = document.createElementNS(SVG, "svg"), line = document.createElementNS(SVG, "path");
    svg.setAttribute("viewBox", "0 0 24 24"); svg.setAttribute("aria-hidden", "true"); svg.setAttribute("class", "rv-ic");
    line.setAttribute("d", path); svg.append(line);
    return svg;
  };
  const picture = (item) => {
    if (!item.logo) return mark(item.mark);
    const img = document.createElement("img");
    img.src = item.logo; img.alt = "";
    return img;
  };
  const otherWord = (count) => `${window.lightningT ? window.lightningT("Other") : "Other"} · ${count}`;
  /* The sixth tile of a long list: it opens the rest below the five. */
  const otherTile = (count) => {
    const button = document.createElement("button"), label = document.createElement("span");
    button.type = "button"; button.dataset.other = ""; label.textContent = otherWord(count);
    button.append(face({ mark: DOTS }), label);
    return button;
  };
  const face = (item) => { const span = document.createElement("span"); span.className = "add-face"; span.append(picture(item)); return span; };
  const arabic = document.documentElement.lang.startsWith("ar");
  const coin = (code) => arabic && code === "EGP" ? "ج.م" : code;
  const DOTS = "M5 12h.01M12 12h.01M19 12h.01", TAG = "M3 3h8l10 10-8 8L3 11zM7.5 7.5h.01", USER = "M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21c0-4 3.5-6 8-6s8 2 8 6",
    MONEY = "M3 7a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 9h18M16 14h3", PLUS = "M12 5v14M5 12h14";

  /* What both sheets share: the panes under the wave, the keys, the amount's size, the day, and the search. */
  const sheetOf = (sheet) => {
    const form = sheet.querySelector("form");
    const get = (selector) => form.querySelector(selector);
    const field = (name) => form.elements.namedItem(name);
    const panes = [...form.querySelectorAll("[data-pane]")];
    const amount = field("amount"), search = get("[data-pane='pick'] [data-find]"), choices = get("[data-choices]");
    const more = get("[data-more-tools]"), figure = get("[data-figure]");
    /* On the PC (Mohamed, 2026-12-31) the investments stay on the left, and what happened, the units and the rare fields on the right. */
    const desk = document.documentElement.classList.contains("add-desk");
    let typing = amount, opened = "", choosing = null, serial = 0, timer = 0;

    const write = (name, value) => {
      const input = field(name);
      input.value = value;
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.dispatchEvent(new Event("change", { bubbles: true }));
    };
    const show = (pane, by = "") => {
      opened = by;
      sheet.dataset.stage = pane;
      const beside = pane === "pad" || pane === "more" ? ["own", "act", "more"] : pane === "pick" ? ["own", "act"] : ["own"];
      panes.forEach((part) => { part.hidden = part.dataset.pane !== pane && !(desk && beside.includes(part.dataset.pane)); });
      if (desk) pad.hidden = true;
      form.querySelectorAll("[data-open]").forEach((button) => {
        if (button.hasAttribute("aria-expanded")) button.setAttribute("aria-expanded", String(!!by && button.dataset.open === by));
      });
      more.setAttribute("aria-expanded", String(pane === "more"));
      if (pane !== "pick") { clearTimeout(timer); serial++; choosing = null; }
      if (pane !== "pad") form.dispatchEvent(new Event("lightning:stop-dictation"));
    };
    /* The phone's Back closes what is open inside the sheet first (popup.js); the pane it opened on is not one of those. */
    let first = "";
    setTimeout(() => { first = sheet.dataset.stage || "pad"; }, 0);
    sheet.addEventListener("lightning:back", (event) => {
      if (!sheet.dataset.stage || ["pad", first].includes(sheet.dataset.stage)) return;
      event.preventDefault();
      show(first === "own" && !amount.value ? "own" : "pad");
    });
    /* The keys write into one field at a time: the amount, or the number in a tile. */
    const typeInto = (input) => {
      typing = input;
      form.querySelectorAll("[data-tile]").forEach((tile) => tile.classList.toggle("is-typing", tile.contains(input)));
      sheet.classList.toggle("is-off-amount", input !== amount);
      if (sheet.dataset.stage !== "pad") show("pad");
    };
    const size = () => {
      figure.dataset.figure = amount.value || amount.placeholder;
      const length = amount.value.length;
      figure.dataset.size = length > 11 ? "4" : length > 8 ? "3" : length > 5 ? "2" : "1";
      sheet.classList.toggle("is-empty", !amount.value);
    };
    const press = (key) => {
      const input = typing;
      let text = input.validity.customError ? input.value : input.value.replace(/,/g, "");  // only the grouping the field itself wrote
      if (key === "back") text = text.slice(0, -1);
      else if (key === ".") { if (!text.includes(".")) text = `${text || "0"}.`; }
      else {
        const next = (text + key).replace(/^0+(?=\d)/, "");
        const places = (input === amount && sheet.dataset.figure !== "units") || input.name === "total" ? 2 : 6;
        if ((next.split(".")[1] || "").length <= places && next.replace(/\D/g, "").length <= 12) text = next;
      }
      input.value = text;
      input.dispatchEvent(new Event("input", { bubbles: true }));
    };
    const pad = get("[data-keypad]");
    pad.addEventListener("pointerdown", (event) => event.preventDefault());  // a key keeps the caret where it is
    pad.addEventListener("click", (event) => { const key = event.target.closest("[data-key]"); if (key) press(key.dataset.key); });
    form.querySelectorAll("[name='amount'], [data-tile] input, [data-keyed]").forEach((input) => {
      if (!desk) input.setAttribute("inputmode", "none");  // the keys are the keyboard; the field still takes typing
      input.addEventListener("focus", () => typeInto(input));
      input.addEventListener("click", () => typeInto(input));
    });
    form.addEventListener("input", size);
    more.addEventListener("click", () => (sheet.dataset.stage === "more" ? show("pad") : show("more")));

    /* A list of choices in the place of the keys. ``list`` = { ask, first, items, add, chosen, pick }. */
    const draw = (items, typed, all = false) => {
      const short = !all && items.length > 6;  // five, then Other opens the rest (owner, 2026-12-24)
      const nodes = (short ? items.slice(0, 5) : items).map((item) => {
        const button = document.createElement("button"), label = document.createElement("span");
        button.type = "button"; label.textContent = item.label;
        if (item.note) { const note = document.createElement("small"); note.textContent = item.note; label.append(note); }
        button.append(face(item), label);
        button.setAttribute("aria-pressed", String(item.id === choosing.chosen));
        button.addEventListener("click", () => choosing.pick(item));
        return button;
      });
      if (short) {
        const other = otherTile(items.length - 5);
        other.addEventListener("click", () => draw(items, typed, true));
        nodes.push(other);
      }
      if (typed && choosing.add && !choosing.items.some((item) => plain(item.label) === plain(typed))) {
        const button = document.createElement("button"), label = document.createElement("span");
        button.type = "button"; button.className = "is-new"; label.textContent = choices.dataset.new.replace("{name}", typed);
        button.append(face({ mark: PLUS }), label);
        button.addEventListener("click", () => choosing.add(typed));
        nodes.push(button);
      } else if (!nodes.length && (typed || !choosing.add)) {
        const nothing = document.createElement("p"); nothing.textContent = choices.dataset.nothing; nodes.push(nothing);
      }
      choices.replaceChildren(...nodes);
      choices.scrollTop = 0;
    };
    const filter = () => {
      const typed = search.value.trim(), mine = ++serial;
      clearTimeout(timer);
      if (!typed) { draw(choosing.first.length ? [...choosing.first, ...choosing.items.filter((item) => !choosing.first.includes(item))] : choosing.items); return; }
      const words = plain(typed);
      const direct = choosing.items.filter((item) => plain(`${item.label} ${item.note || ""}`).includes(words));
      draw(direct, typed);
      if (typeof rankPicker !== "function") return;
      // The app's own search also forgives a misspelling and knows a name in the other alphabet.
      timer = setTimeout(async () => {
        const ids = await rankPicker(typed, choosing.items.map((item) => ({ id: item.id, label: item.label, context: item.note || "" })), choosing.kind);
        if (mine !== serial || !choosing) return;
        const byId = new Map(choosing.items.map((item) => [item.id, item]));
        draw([...new Set([...ids.map((id) => byId.get(id)).filter(Boolean), ...direct])], typed);
      }, 120);
    };
    const choose = (name, list) => {
      if (opened === name) { show("pad"); return; }
      show("pick", name);
      choosing = list;
      search.placeholder = list.ask; search.setAttribute("aria-label", list.ask);
      search.value = "";
      filter();
    };
    form.addEventListener("input", (event) => { if (event.target === search && choosing) filter(); });
    form.addEventListener("keydown", (event) => {
      if (!event.target.matches("[data-find]")) return;
      if (event.key === "Enter") {
        event.preventDefault();
        event.target.closest("[data-pane]").querySelector("[data-choices] button, [data-own-list] button:not([hidden])")?.click();
      } else if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); event.target.value ? (event.target.value = "", event.target.dispatchEvent(new Event("input", { bubbles: true }))) : show("pad"); }
    });
    form.addEventListener("click", (event) => {
      const button = event.target.closest("[data-find-close]");
      if (!button) return;
      event.preventDefault();
      const box = button.closest("[data-pane]").querySelector("[data-find]");
      if (box.value) { box.value = ""; box.dispatchEvent(new Event("input", { bubbles: true })); box.focus(); } else { box.blur(); show(box === search ? "pad" : "own"); }
    });

    /* A tab that is another sheet (Invest, or back from it) takes this one's place; what was typed is not asked about. */
    form.querySelectorAll("a[data-add-swap]").forEach((link) => link.addEventListener("click", (event) => {
      if (!sheet.closest("dialog") || !window.lightningPopupOpen) return;
      event.preventDefault();
      swap(link.href);
    }));
    const swap = (url) => {
      const root = document.documentElement;
      root.classList.add("add-swap");  // it changes in place: no second rise
      sheet.inert = true;              // and nothing is saved from the one that is leaving
      Promise.resolve(window.lightningPopupOpen(url)).catch(() => { sheet.inert = false; }).finally(() => setTimeout(() => root.classList.remove("add-swap"), 700));
    };
    sheet.addEventListener("lightning:before-save", (event) => { if (sheet.inert) { event.preventDefault(); event.stopImmediatePropagation(); } });

    /* The day says Today or Yesterday; the date field lies over it, so a tap opens its calendar. */
    const dated = get("[data-date-chip]"), date = field("date"), label = get("[data-date-label]");
    const t = (text) => (window.lightningT ? window.lightningT(text) : text);
    const paintDay = () => {
      const now = new Date(), iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
      const [y, m, d] = (date.value || iso(now)).split("-").map(Number);
      label.textContent = !date.value ? t("Choose date") : date.value === iso(now) ? t("Today")
        : date.value === iso(new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1)) ? t("Yesterday")
        : new Date(y, m - 1, d).toLocaleDateString(document.documentElement.lang || undefined, { day: "numeric", month: "short" });
    };
    label.hidden = false;
    dated.classList.add("is-enhanced");
    date.addEventListener("input", paintDay);
    date.addEventListener("change", paintDay);
    paintDay();

    const paint = (tile, item, empty) => {
      const value = tile.querySelector("[data-value]"), place = tile.querySelector("[data-face]");
      value.textContent = item ? item.label : value.dataset.empty ?? empty ?? "";
      value.classList.toggle("is-long", value.textContent.length > 11);  // two lines before anything is cut
      tile.classList.toggle("is-empty", !item);
      if (!place) return;
      place.dataset.none ??= place.querySelector("path")?.getAttribute("d") || "";
      place.replaceChildren(picture(item && (item.logo || item.mark) ? item : { mark: place.dataset.none }));
    };
    size();
    return { sheet, form, get, field, amount, write, show, typeInto, choose, paint, swap, desk, stage: () => sheet.dataset.stage, opened: () => opened };
  };

  /* Expense, Income and Transfer. */
  const initMoney = (sheet) => {
    const ui = sheetOf(sheet), { form, get, field, amount, write, show } = ui;
    const kind = () => (get('[name="kind"]:checked') || {}).value || "out";
    const category = field("category_id"), payee = field("counterparty"), to = field("to_account_id"), account = get("[data-account-chip]");
    const known = get("#popup-counterparties"), marks = JSON.parse(category.dataset.marks), lately = JSON.parse(known.dataset.usual);
    const choices = get("[data-choices]"), more = get("[data-more-options]"), hint = get("[data-add-hint]");
    const TONES = { out: "rv-p", in: "rv-g", transfer: "rv-b" };
    let waiting = null;  // Save pressed before the category: choosing it finishes the save

    const option = (select, blank) => [...select.options].filter((o) => o.value && !o.disabled && !o.hidden)
      .map((o) => ({ id: o.value, label: o.textContent.trim(), logo: o.dataset.logo, mark: marks[o.value] || blank }));
    const categoryItem = (o) => ({ id: o.value, label: o.textContent.trim(), note: o.closest("optgroup")?.label || "", mark: marks[o.value] || TAG });
    const payeeItem = (o) => ({ id: o.value, label: o.value, logo: o.dataset.logo, mark: marks[o.dataset.category] || USER, category: o.dataset.category });
    const people = () => [...known.options].map(payeeItem);
    const now = (select, item) => { const o = select?.selectedOptions[0]; return o && o.value ? item(o) : null; };
    const plainItem = (o) => ({ id: o.value, label: o.textContent.trim(), logo: o.dataset.logo, mark: MONEY });
    const currentPayee = () => {
      const name = payee.value.trim();
      const match = [...known.options].find((o) => o.value.toLocaleLowerCase() === name.toLocaleLowerCase());
      return name ? { ...(match ? payeeItem(match) : { mark: USER }), id: name, label: name } : null;
    };

    const update = () => {
      const mode = kind();
      if (sheet.dataset.kind !== mode) {
        sheet.dataset.kind = mode;
        sheet.classList.remove(...Object.values(TONES));
        sheet.classList.add(TONES[mode]);
        if (ui.stage() !== "pad") show("pad");
      }
      form.querySelectorAll("[data-word-out]").forEach((word) => { word.textContent = mode === "in" ? word.dataset.wordIn : word.dataset.wordOut; });
      form.querySelectorAll('[data-open="payee"]').forEach((tile) => ui.paint(tile, currentPayee()));
      form.querySelectorAll('[data-open="category"]').forEach((tile) => ui.paint(tile, now(category, categoryItem)));
      form.querySelectorAll('[data-open="to"]').forEach((tile) => ui.paint(tile, now(to, plainItem)));
      form.querySelectorAll('[data-open="account"]').forEach((tile) => ui.paint(tile, account ? now(account, plainItem) : { label: sheet.dataset.accountName, mark: MONEY }));
    };
    const finish = () => {
      show("pad");
      const button = waiting;
      waiting = null;
      if (button) form.requestSubmit(button);
    };
    const open = {
      payee: () => {
        const items = people(), names = lately.filter((row) => row.kind === (kind() === "in" ? "in" : "out")).map((row) => row.name);
        return { ask: kind() === "in" ? choices.dataset.askPayer : choices.dataset.askPayee, kind: "Counterparty", items, chosen: payee.value,
          first: names.map((name) => items.find((item) => item.id === name)).filter(Boolean),
          pick: (item) => { show("pad"); write("counterparty", item.id); }, add: (name) => { show("pad"); write("counterparty", name); } };
      },
      category: () => {
        const items = [...category.options].filter((o) => o.value && !o.disabled && !o.hidden).map(categoryItem);
        if (kind() === "in") {  // income first; a refund's own category after it
          const income = (item) => category.querySelector(`option[value="${item.id}"]`).dataset.movement === "INFLOW" ? 0 : 1;
          items.sort((a, b) => income(a) - income(b));
        }
        const usual = (kind() === "in" ? category.dataset.usualIn : category.dataset.usualOut).split(",");
        return { ask: choices.dataset.askCategory, kind: "Category", items, chosen: category.value, first: usual.map((id) => items.find((item) => item.id === id)).filter(Boolean),
          pick: (item) => { write("category_id", item.id); finish(); }, add: addCategory };
      },
      account: () => ({ ask: choices.dataset.askAccount, kind: "Account", items: account ? option(account, MONEY) : [], first: [], chosen: account?.value,
        pick: (item) => { show("pad"); if (item.id !== account.value) { account.value = item.id; account.dispatchEvent(new Event("change", { bubbles: true })); } } }),
      to: () => ({ ask: choices.dataset.askTo, kind: "Account", items: option(to, MONEY), first: [], chosen: to.value, pick: (item) => { write("to_account_id", item.id); finish(); } })
    };
    const addCategory = async (name) => {
      const body = new URLSearchParams({ name, kind: kind(), __session: field("__session").value });
      const response = await fetch("/add/category", { method: "POST", body });
      const made = await response.json().catch(() => ({}));
      if (!response.ok || !made.id) { show("pad"); say(made.error || ""); return; }
      const added = new Option(made.name, made.id);
      added.dataset.movement = made.movement;
      category.append(added);
      write("category_id", String(made.id));
      finish();
    };
    form.addEventListener("click", (event) => {
      const button = event.target.closest("[data-open]");
      if (!button || !open[button.dataset.open]) return;
      waiting = null;
      ui.choose(button.dataset.open, open[button.dataset.open]());
    });
    form.addEventListener("submit", () => { waiting = null; });
    sheet.addEventListener("lightning:before-save", (event) => {
      const missing = kind() === "transfer" ? !to.value && "to" : !category.value && "category";
      if (!amount.value) { if (ui.stage() !== "pad") show("pad"); return; }  // the amount says so itself
      if (!missing || !open[missing]().items.length) return;
      event.preventDefault();
      if (ui.opened() !== missing) ui.choose(missing, open[missing]());
      waiting = event.detail;
    });

    /* Another account is the same sheet for it, with what was typed carried over. */
    account?.addEventListener("change", () => {
      const query = new URLSearchParams();
      ["amount", "counterparty", "date", "estimate_date", "notes", "sms_fp", "sms_ending", "category_id", "to_account_id"].forEach((name) => {
        const input = field(name);
        if (input && !input.disabled && input.value) query.set(name, input.value);
      });
      query.set("kind", kind());
      query.set("return_to", field("return_to").value || "/");
      if (window.lightningPopupOpen) ui.swap(`/accounts/${account.value}/transaction/new?${query}`);
    });
    form.addEventListener("lightning:filled", (event) => { show("pad"); if (event.detail?.account && account) ui.choose("account", open.account()); });

    /* The split of a bill, and the line that says what is left of the category's limit: both worked out by the server. */
    const post = async (fields) => {
      const response = await fetch("/add/preview", { method: "POST", body: new URLSearchParams({ ...fields, __session: field("__session")?.value || "" }) });
      return response.json();
    };
    const total = get("[data-share-total]"), use = get("[data-use-tool]"), count = get("[data-count]");
    let people2 = 2, share = "", ticket = 0;
    const divide = async () => {
      const mine = ++ticket;
      share = ""; use.disabled = true; total.textContent = "…";
      count.textContent = count.dataset.one.replace("{n}", people2);
      get('[data-step="-1"]').disabled = people2 <= 2;
      get('[data-step="1"]').disabled = people2 >= 99;
      let result = {};
      try { result = await post({ amount: amount.value, people: people2 }); } catch { /* the amount stays whole */ }
      if (mine !== ticket) return;
      share = result.share || "";
      total.textContent = share ? `${share} ${coin(sheet.dataset.currency)}` : total.dataset.check;
      use.disabled = !share;
    };
    get('[data-tool="split"]').addEventListener("click", () => {
      if (!amount.value) { show("pad"); amount.focus(); window.lightningShowFormErrors?.(form); return; }
      show("split");
      if (get("[data-people-split][open]")) return;  // already shared with named people: their rows are the split
      people2 = 2;
      divide();
    });
    form.querySelectorAll("[data-step]").forEach((button) => button.addEventListener("click", () => { people2 += Number(button.dataset.step); divide(); }));
    use.addEventListener("click", () => { if (share) { show("pad"); write("amount", share); } });
    get("[data-tool-close]").addEventListener("click", () => show("pad"));

    let version = 0, timer = 0;
    const say = (text, warning = true) => { hint.textContent = text; hint.classList.toggle("warning", warning); hint.hidden = !text; };
    const preview = () => {
      const stamp = ++version, shared = [...form.querySelectorAll('[name="share_amount"], [name="share_person"]')].some((input) => input.value);
      clearTimeout(timer);
      get('[data-tool="split"]').disabled = kind() !== "out";
      say("");
      const fields = { amount: amount.value, account: sheet.dataset.sourceId, date: field("date").value, payee: payee.value, category: category.value };
      if (kind() !== "out" || !fields.amount || !fields.date || (!fields.category && !fields.payee)) return;
      // A claim, someone else's money or a shared bill has another budget basis.
      if (field("owner_id")?.value || field("paid_for_work")?.checked || form.querySelector('[name="left_out"]')?.checked || field("estimate_date")?.value || shared) fields.category = "";
      timer = setTimeout(async () => {
        try {
          const result = await post(fields);
          if (version !== stamp || !form.isConnected) return;
          if (result.duplicate) say(arabic ? "ممكن تكون مكررة · نفس الاسم واليوم والمبلغ" : "Possible duplicate · Same payee, day and amount");
          else if (result.after) say([result.name, result.after, coin(sheet.dataset.currency), result.over ? (arabic ? "زيادة" : "over") : (arabic ? "فاضل" : "left")].join(" "), !!result.over);
        } catch { /* an unavailable preview never blocks an entry */ }
      }, 250);
    };

    /* A tap on Log again with an amount already typed takes its payee and category only. */
    get("[data-usual-entries]")?.addEventListener("click", (event) => {
      const link = event.target.closest("a");
      if (!link || !amount.value) return;
      event.preventDefault(); event.stopPropagation();
      const query = new URL(link.href).searchParams;
      show("pad");
      write("counterparty", query.get("counterparty"));
      write("category_id", query.get("category_id"));
    });
    /* A payee whose last expense was shared or claimed from work opens those fields again (IV-11U). */
    payee.addEventListener("change", () => {
      const match = [...known.options].find((o) => o.value.toLocaleLowerCase() === payee.value.trim().toLocaleLowerCase());
      if (!match || kind() !== "out" || !(match.hasAttribute("data-split") || match.hasAttribute("data-work"))) return;
      const split = get("[data-people-split]"), shared = split && match.hasAttribute("data-split");
      if (shared) split.open = true;
      show(shared ? "split" : "more");
    });
    const work = field("paid_for_work"), workOptions = get("[data-work-options]");
    if (work && workOptions) work.addEventListener("change", () => { workOptions.hidden = !work.checked; });

    /* Which fields each tab uses; the popup's own set-up does the same, and a page has none. */
    const direct = () => {
      const mode = kind();
      form.querySelectorAll(".transfer-only").forEach((part) => { part.hidden = mode !== "transfer"; });
      form.querySelectorAll(".money-only").forEach((part) => { part.hidden = mode === "transfer"; });
      form.querySelectorAll(".out-only").forEach((part) => { part.hidden = mode !== "out"; });
      [...category.options].forEach((o) => { const out = mode === "out" && !!o.value && o.dataset.movement !== "OUTFLOW"; if (o.hidden !== out) o.hidden = out; });
      if (category.selectedOptions[0]?.hidden) category.value = "";
      category.disabled = mode === "transfer";
      const spent = field("estimate_date"), income = mode === "in" && category.selectedOptions[0]?.dataset.movement === "INFLOW";
      if (spent) { spent.disabled = mode === "transfer" || income; const part = spent.closest(".money-only"); if (part) part.hidden = spent.disabled; }
    };
    const voice = get("[data-voice-entry]");
    const changed = () => { direct(); update(); preview(); };
    form.addEventListener("input", changed);
    form.addEventListener("change", changed);
    window.lightningPaysBack?.(form);
    initVoice(voice);
    changed();
    show(get("[data-people-split][open]") ? "split" : more.hasAttribute("data-opens") || more.querySelector("details[open]") || ["owner_id", "notes", "estimate_date"].some((name) => field(name)?.value) || form.querySelector('[name="left_out"]')?.checked || work?.checked ? "more" : "pad");
    setTimeout(update, 0);  // after the popup's own set-up
  };

  /* Invest: which investment, what happened, then the amount. */
  const initInvest = (sheet) => {
    const ui = sheetOf(sheet), { form, get, field, amount, show } = ui;
    const choices = get("[data-choices]"), actions = JSON.parse(get("[data-actions]").dataset.actions), board = get("[data-actions]");
    const list = get("[data-own-list]"), search = get("[data-pane='own'] [data-find]"), ask = get("[data-ask]"), hint = get("[data-add-hint]");
    const accounts = (name) => JSON.parse(choices.dataset[name]).map((a) => ({ ...a, id: String(a.id), label: a.name, mark: MONEY }));
    const money = accounts("money"), brokers = accounts("brokers"), units = field("units");
    let held = null, looking = 0, timer = 0;
    const cards = get("[data-people]"), whose = get("[data-whose]"), total = field("total");
    /* Units first (Mohamed, 2026-12-31): a sale starts from the units and the money is filled in; a fund bought and sold by
       amount stays money first. */
    const counts = (name) => (name === "sell" && !held.by_price && !held.item ? "units" : actions[name].figure);
    const can = (name) => held.people.filter((p) => p.can.includes(name));
    const who = (p) => p.name || cards.dataset.you;
    const letter = (text) => { const span = document.createElement("span"); span.className = "add-face is-letter"; span.textContent = [...text][0] || ""; return span; };
    const card = (p, press, on) => {
      const button = document.createElement("button"), words = document.createElement("span"), name = document.createElement("em"), count = document.createElement("b");
      button.type = "button"; button.className = "add-tile"; button.setAttribute("aria-pressed", String(on));
      name.textContent = who(p); count.textContent = p.units; words.append(name, count);
      button.append(arabic && /^[اأإآ]/.test(who(p)) ? face({ mark: USER }) : letter(who(p)), words);  // a lone alef reads as "!"
      button.addEventListener("click", press);
      return button;
    };
    const be = (p) => { held = { ...held, key: p.key, plain: p.plain, owner: p.name }; field("holding").value = p.key; };
    const turn = (p) => { const all = told.all && amount.value.replace(/,/g, "") === told.all; be(p); if (all && p.plain !== "0") amount.value = p.plain; field("total_typed").value = ""; ui.typeInto(amount); told = {}; show("pad"); paint(); };
    /* Whose units: a card each, always for a sale; three or more people keep the chosen one and Other. */
    const people = (name) => {
      const able = can(name), shown = !!held.account && (able.length > 1 || (able.length === 1 && name === "sell" && !held.item));
      cards.hidden = !shown;
      if (!shown) { cards.replaceChildren(); return false; }
      const now = able.find((p) => p.key === held.key) || able[0], rest = able.filter((p) => p !== now);
      if (able.length < 3) cards.replaceChildren(...able.map((p) => card(p, () => turn(p), p === now)));
      else cards.replaceChildren(card(now, () => {}, true), card({ name: `${cards.dataset.other} · ${rest.length}`, units: rest.map(who).join(", ") }, () => ui.choose("people", {
        ask: get("[data-pane='pick'] [data-find]").placeholder, kind: "Counterparty", first: [], chosen: now.key,
        items: able.map((p) => ({ id: p.key, label: `${who(p)} · ${p.units}`, mark: USER })), pick: (item) => turn(able.find((p) => p.key === item.id)) }), false));
      return true;
    };
    const step = (pane) => {
      ask.textContent = pane === "act" ? ask.dataset.act : pane === "new" ? ask.dataset.new : ask.dataset.own;
      show(pane);
    };
    const place = () => brokers.find((b) => b.id === String(held?.account || field("broker_id").value));
    const cashChoices = () => {
      const here = money.filter((a) => a.currency === held.currency);
      const dividend = field("happened").value === "dividend";
      return held.item || !place() ? here : [{ ...place(), id: "" }, ...(dividend ? [{ id: "units", label: choices.dataset.units, mark: mark_of("units") }] : []), ...here];
    };
    const paint = () => {
      const action = actions[field("happened").value];
      form.querySelectorAll('[data-value="holding"]').forEach((part) => { part.textContent = held ? held.short : ""; });
      const own = get(".add-tile[data-open='own']");
      if (held) own.querySelector("[data-face]").replaceChildren(mark(held.icon));
      get(".add-chosen").hidden = !held;
      const holders = held ? held.people.filter((p) => p.plain !== "0") : [];
      const several = holders.length > 1 || holders[0]?.name;
      whose.textContent = [...holders.slice(0, 3).map((p) => several ? `${who(p)} ${p.count}` : p.units), held?.today].filter(Boolean).join(" · ");
      whose.hidden = !whose.textContent || !held.account;
      if (ui.desk) mirror();
      if (!held || !action) return;
      const name = field("happened").value, value = name === "value", figure = counts(name), carded = people(name), named = carded || name === "price" || name === "lost" || value;
      get('[data-value="action"]').textContent = carded || name === "lost" ? `${action.chip} ${held.base}` : action.chip;
      sheet.dataset.figure = figure;
      field("counted").value = name === "sell" && figure === "units" ? "1" : "";
      get("[data-unit]").textContent = [figure === "units" ? "" : coin(held.currency), name === "sell" && figure !== "units" ? "" : action.unit].filter(Boolean).join(" ");
      const more = name === "dividend" && field("cash_account_id").value === "units";
      const tiles = value ? [held.cloud ? "was" : "units", "gain"] : name === "price" ? ["was", "gain"] : name === "sell" && figure === "units" ? [] : more ? ["units", "tax"] : [action.tile];
      form.querySelectorAll("[data-tile]").forEach((tile) => { tile.hidden = !tiles.includes(tile.dataset.tile); });
      own.hidden = named || more;  // the tiles are the answer; the name goes on the line above them
      cards.parentElement.classList.toggle("is-pair", carded && cards.childElementCount === 1 && tiles.filter(Boolean).length === 1);
      get("[data-tiles]").hidden = own.hidden && !tiles.filter(Boolean).length;
      get("[data-named]").hidden = !(value || name === "price" || more) || carded;
      get("[data-foreign]").classList.toggle("is-off", !place() || place().currency === held.currency);
      form.querySelectorAll("[data-for]").forEach((part) => { part.hidden = !part.dataset.for.split(" ").includes(field("happened").value); });
      units.placeholder = value ? held.plain : held.by_price ? units.dataset.priced : units.dataset.many;
      get('[data-value="before"]').textContent = get('[data-value="before"]').dataset.units.replace("{n}", held.plain);
      const fresh = !held.account, line = (name, item) => { const button = get(`.add-line [data-open="${name}"]`); button.hidden = !item; if (item) button.querySelector("b").textContent = item.label; };
      line("broker", fresh && brokers.length ? place() : null);
      const from = action.cash && cashChoices().find((a) => a.id === field("cash_account_id").value);
      line("cash", from && !(fresh && !from.id) ? from : null);
      ui.paint(get('[data-tile="into"]'), money.find((a) => a.id === field("into_id").value));
      ui.paint(get('[data-tile="broker"]'), moves().find((b) => b.id === (field("to_owner").value ? `=${field("to_owner").value}` : field("broker_id").value)));
      tell();
    };
    /* Under the tiles: the units held and left, or the gain, worked out by the server as the number is typed. */
    const bar = get("[data-held]"), warn = get("[data-warn]"), fills = form.querySelectorAll("[data-sell]");
    let asked = 0, wait = 0, told = {}, due = "";
    const which = () => `${held?.key} ${field("happened").value} ${field("date").value}`;
    const live = ["sell", "value", "price", "lost"];
    const say = (part, text) => { get(`[data-value="${part}"]`).textContent = text; };
    const draw = () => {
      const name = field("happened").value, value = name === "value" || name === "price", from = !held.cloud && name === "value", sale = name === "sell";
      const counted = sale && sheet.dataset.figure === "units", gain = get('[data-value="held"]');
      bar.hidden = !(sale && (told.line || told.each)) && !(name === "lost" && (told.line || told.left)) && !(from && told.was);
      bar.classList.toggle("is-over", !value && !!told.over);
      fills.forEach((button) => { button.hidden = !sale || !told.fills?.[button.dataset.sell]; });
      get("[data-total]").hidden = !counted || !amount.value || !!told.over;
      if (counted && !field("total_typed").value) total.value = told.total || "";
      total.style.width = `${(Math.max((total.value || total.placeholder).length, 2) + 0.6) * 0.62}em`;
      say("each", sale && !told.over ? told.each || "" : "");
      say("held", from ? `${get('[data-tile="was"] em').textContent} ${told.was || ""}` : sale ? (told.over ? told.line : told.gain) || (cards.hidden ? told.line : "") : told.line || "");
      gain.dataset.tone = !value && !told.over ? told.tone || (name === "lost" ? "bad" : "") : "";
      say("left", !value && told.left ? `${gain.textContent ? " · " : ""}${told.left}` : "");
      warn.hidden = !(value && told.warn);
      warn.lastElementChild.textContent = told.warn || "";
      if (!value) return;
      say("was", told.was || "—"); say("gain", told.change || "—"); say("gain-label", told.label || get("[data-tile='gain'] em").textContent);
      get('[data-value="gain"]').dataset.tone = told.tone || "";
    };
    const tell = () => {
      const name = field("happened").value, mine = ++asked, about = which();
      clearTimeout(wait);
      if (!held?.account || !live.includes(name)) { told = {}; due = ""; bar.hidden = true; warn.hidden = true; return; }
      wait = setTimeout(async () => {
        const query = new URLSearchParams({ holding: held.key, happened: name, date: field("date").value, units: units.value, amount: amount.value,
          fees: field("fees").value, counted: field("counted").value, total: total.value, total_typed: field("total_typed").value });
        let answer = {};
        try { answer = await (await fetch(`/add/invest/preview?${query}`, { credentials: "same-origin" })).json(); } catch { /* the save still checks it */ }
        if (mine !== asked || !form.isConnected) return;
        told = { ...answer, about };
        draw();
        if (due) fill(due);
      }, 60);
    };
    /* Half and All: the units, and the money at the latest price, which can still be corrected. */
    const fill = (part) => {
      due = told.about === which() ? "" : part;  // another person or day was just chosen: their units are on the way
      const answer = due ? null : told.fills?.[part];
      if (!answer) return;
      field("total_typed").value = "";
      if (sheet.dataset.figure === "units") amount.value = answer.units;
      else { units.value = answer.units; if (answer.money) amount.value = answer.money; }
      amount.dispatchEvent(new Event("input", { bubbles: true }));
      ui.typeInto(amount);
    };
    fills.forEach((button) => button.addEventListener("click", () => fill(button.dataset.sell)));
    amount.addEventListener("input", () => { due = ""; });  // typing wins over a tap still waiting
    total.addEventListener("input", () => { field("total_typed").value = "1"; });  // his own money, also while it is being retyped
    amount.addEventListener("focus", () => { if (!total.value) { field("total_typed").value = ""; tell(); } });  // left empty: the price fills it again
    const mark_of = (name) => form.querySelector(`[data-tile="${name}"] path`).getAttribute("d");
    /* Where units can go: another broker, or another person; a name nobody has yet is added. */
    const moves = () => {
      const mine = !held.owner, people = JSON.parse(choices.dataset.people).filter((name) => name !== held.owner);
      return [...(mine ? brokers.filter((b) => b.id !== String(held.account)) : [{ id: "=#you", label: cards.dataset.you, mark: USER }]),
        ...people.map((name) => ({ id: `=${name}`, label: name, mark: USER })),
        ...(field("to_owner").value && field("to_owner").value !== "#you" && !people.includes(field("to_owner").value) ? [{ id: `=${field("to_owner").value}`, label: field("to_owner").value, mark: USER }] : [])];
    };
    const goes = (id) => { field("to_owner").value = id.startsWith("=") ? id.slice(1) : ""; field("broker_id").value = id.startsWith("=") ? "" : id; show("pad"); paint(); };
    const act = (name) => {
      field("happened").value = name;
      if (held.account && !can(name).some((p) => p.key === held.key)) be(can(name)[0]);
      ["to_owner", "total", "total_typed"].forEach((part) => { field(part).value = ""; });
      amount.value = name === "lost" ? held.plain : "";
      field("broker_id").value = held.account ? "" : field("broker_id").value || brokers.find((b) => b.id === field("at").value)?.id || brokers.find((b) => b.currency === held.currency)?.id || brokers[0]?.id || "";
      const usual = money.find((a) => a.id === choices.dataset.usual && a.currency === held.currency) || money.find((a) => a.currency === held.currency);
      field("into_id").value ||= money.find((a) => a.id === String(held.into))?.id || usual?.id || "";
      field("cash_account_id").value = cashChoices()[0]?.id === "" ? "" : usual?.id || "";
      units.value = held.item && held.plain === "1" ? "1" : "";  // one bar, one ring: there is nothing to count
      told = {};
      const whom = field("whom");
      if (whom && held.account) whom.value = "";  // each person's units have their own row
      paint();
      show("pad");
      amount.dispatchEvent(new Event("input", { bubbles: true }));
      amount.focus({ preventScroll: true });
    };
    /* On the PC the chosen investment and what happened stay marked, and Save says what it sells. */
    const mirror = () => {
      list.querySelectorAll("[data-holding]").forEach((row) => { const facts = JSON.parse(row.dataset.holding); row.setAttribute("aria-pressed", String(!!held && (facts.key === held.key || facts.people.some((p) => p.key === held.key)))); });
      board.querySelectorAll("[data-name]").forEach((chip) => chip.setAttribute("aria-pressed", String(chip.dataset.name === field("happened").value)));
      if (field("happened").value) board.classList.remove("is-open");
      const sale = held && field("happened").value === "sell" && field("counted").value && amount.value, save = get("[data-save-label]");
      save.dataset.usual ??= save.textContent;
      save.textContent = sale ? board.dataset.saveSale.replace("{n}", amount.value).replace("{name}", held.base) : save.dataset.usual;
    };
    const pickHolding = (facts) => {
      if (held?.key !== facts.key) { field("happened").value = ""; field("into_id").value = ""; }
      held = { ...facts, base: facts.short };
      field("holding").value = facts.key;
      const tile = (label, icon, press, rare, name = "") => {
        const button = document.createElement(typeof press === "string" ? "a" : "button");
        if (typeof press === "string") button.href = press; else { button.type = "button"; button.addEventListener("click", press); }
        const word = document.createElement("span"); word.textContent = label;
        button.className = rare ? "is-rare" : "";
        if (name) button.dataset.name = name;
        button.append(face({ mark: icon }), word);
        return button;
      };
      board.replaceChildren(
        ...facts.actions.map((name) => tile(name === "buy" && facts.account && facts.people.some((p) => p.plain !== "0") ? board.dataset.moreBuy : actions[name].label, actions[name].icon, () => act(name), false, name)),
        ...facts.links.map((link) => tile(link.label, link.icon, link.href)),
        ...facts.rare.map((name) => tile(name === "own" && facts.account ? board.dataset.moreOwn : actions[name].label, actions[name].icon, () => act(name), true, name)));
      board.classList.remove("is-open");
      if (ui.desk && facts.rare.length) {
        const rest = tile(board.dataset.rest, DOTS, () => board.classList.add("is-open"));
        rest.classList.add("is-rest");
        board.append(rest);
      }
      paint();
      step("act");
    };
    list.addEventListener("click", (event) => {
      const row = event.target.closest("[data-holding]");
      if (!row) return;
      search.blur();
      const facts = JSON.parse(row.dataset.holding);
      pickHolding(facts);
      if (straight && facts.actions.includes(straight)) act(straight);  // opened by Buy or Sell on a person's or a broker's page
    });
    /* Five of what you own, then Other opens the rest; what is typed is looked for in all of it. */
    const straight = !field("holding").value ? field("happened").value : "";
    let opened = false;
    const other = otherTile(0);
    other.addEventListener("click", () => { opened = true; shorten(plain(search.value)); });
    let owned = [];  // what the server also found among what you own: a misspelling, or a name in Arabic
    const nothing = document.createElement("p"); nothing.textContent = list.dataset.nothing;
    /* The words as typed; when no name has them so, the same words in any order. */
    const matching = (words) => {
      const rows = [...list.querySelectorAll("[data-holding]:not([data-found])")], text = (row) => plain(row.dataset.words);
      const typed = rows.filter((row) => text(row).includes(words));
      return new Set([...typed.length ? typed : rows.filter((row) => words.split(/\s+/).every((word) => text(row).includes(word))),
        ...rows.filter((row) => { const facts = JSON.parse(row.dataset.holding); return [facts.key, ...facts.people.map((p) => p.key)].some((key) => owned.includes(key)); })]);
    };
    const shorten = (words, looked = false) => {
      const kept = words && matching(words);
      const rows = [...list.querySelectorAll("[data-holding]")].filter((row) => {
        row.hidden = !!words && row.dataset.found === undefined && !kept.has(row);
        return !row.hidden;
      });
      other.remove();
      nothing.remove();
      if (looked && !rows.length) list.prepend(nothing);
      if (opened || rows.length <= 6) return;
      rows.slice(5).forEach((row) => { row.hidden = true; });
      other.lastElementChild.textContent = otherWord(rows.length - 5);
      rows[5].before(other);
    };
    /* The list filters as you type; under it come the stocks and funds you do not own yet. */
    const filter = () => {
      const words = plain(search.value), mine = ++looking;
      opened = false;
      owned = [];
      shorten(words);
      clearTimeout(timer);
      if (!words) { list.querySelectorAll("[data-found]").forEach((row) => row.remove()); shorten(words); return; }
      timer = setTimeout(async () => {
        let found = [], keys = [], fresh = null;
        try { ({ found, owned: keys, new: fresh } = await (await fetch(`/add/invest/find?${new URLSearchParams({ q: search.value.trim(), whom: field("for_whom").value })}`, { credentials: "same-origin" })).json()); } catch { /* what you own is still there */ }
        if (mine !== looking || !form.isConnected) return;
        owned = keys;
        list.querySelectorAll("[data-found]").forEach((row) => row.remove());
        const last = list.querySelector('[data-open="new"]');
        found.forEach((item) => {
          const row = document.createElement("button"), label = document.createElement("span"), name = document.createElement("small");
          row.type = "button"; row.dataset.found = ""; row.dataset.holding = JSON.stringify({ ...item, icon: list.dataset[item.kind], account: "", into: "", people: [] });
          name.textContent = item.name; label.append(item.short, name);
          row.append(face({ mark: list.dataset[item.kind] }), label);
          last.before(row);
        });
        if (fresh) {  // nothing has that name: add it as typed
          const row = document.createElement("a"), label = document.createElement("span");
          row.href = fresh.href; row.dataset.found = "";
          label.textContent = list.dataset.add.replace("{name}", fresh.name);
          row.append(face({ mark: list.dataset.plus }), label);
          last.before(row);
        }
        shorten(words, true);
      }, 140);
    };
    search.addEventListener("input", filter);
    shorten("");

    const lists = {
      cash: () => ({ items: cashChoices(), chosen: field("cash_account_id").value, name: "cash_account_id" }),
      broker: () => ({ items: brokers, chosen: field("broker_id").value, name: "broker_id" }),
      to: () => ({ ask: choices.dataset.askWhere, items: moves(), chosen: field("to_owner").value ? `=${field("to_owner").value}` : field("broker_id").value, pick: (item) => goes(item.id), add: (name) => goes(`=${name}`) }),
      into: () => ({ items: money.filter((a) => a.currency === held.currency), chosen: field("into_id").value, name: "into_id" })
    };
    form.addEventListener("click", (event) => {
      const button = event.target.closest("[data-open]"), name = button?.dataset.open;
      if (!name) return;
      if (name === "own" || name === "stock") { step("own"); if (name === "stock") search.focus(); }
      else if (name === "act" || name === "new") step(name);
      else {
        const { items, chosen, name: target, pick, add, ask: asks } = lists[name]();
        ui.choose(name, { ask: asks || choices.dataset.askAccount, kind: "Account", items, first: [], chosen, add,
          pick: pick || ((item) => { field(target).value = item.id; show("pad"); paint(); }) });
      }
    });
    form.addEventListener("input", () => { hint.hidden = true; if (ui.desk) mirror(); tell(); });
    field("date").addEventListener("change", tell);
    field("fees")?.addEventListener("input", tell);
    sheet.addEventListener("lightning:before-save", (event) => {
      if (!held || !field("happened").value) { event.preventDefault(); step(held ? "act" : "own"); return; }
      if (!amount.value) { if (ui.stage() !== "pad") show("pad"); return; }
      if (field("happened").value === "sell" && told.over) {
        event.preventDefault();
        units.focus();
        hint.textContent = hint.dataset.over;
        hint.hidden = false;
      } else if (field("counted").value && !total.value && told.fills && !told.total) {  // no price to work it out from
        event.preventDefault();
        ui.typeInto(total);
        total.focus();
        hint.textContent = hint.dataset.total;
        hint.hidden = false;
      } else if (!field("counted").value && !get('[data-tile="units"]').hidden && field("happened").value !== "value" && !units.value && !held.by_price) {
        event.preventDefault();
        units.focus();
        hint.textContent = hint.dataset.units;
        hint.hidden = false;
      } else if (field("happened").value === "move" && !field("broker_id").value && !field("to_owner").value) { event.preventDefault(); get('[data-tile="broker"]').click(); }
    });

    const wanted = field("holding").value;
    const start = wanted && [...list.querySelectorAll("[data-holding]")].find((row) => { const facts = JSON.parse(row.dataset.holding); return facts.key === wanted || facts.people.some((p) => p.key === wanted); });
    if (start) {
      const typed = { action: field("happened").value, broker: field("broker_id").value, into: field("into_id").value, cash: field("cash_account_id").value, units: units.value,
        amount: amount.value, total: total.value, fixed: field("total_typed").value, to: field("to_owner").value };
      pickHolding(JSON.parse(start.dataset.holding));
      const asked = held.people.find((p) => p.key === wanted);
      if (asked) { be(asked); paint(); }
      if (actions[typed.action]) {
        act(typed.action);
        if (typed.broker) field("broker_id").value = typed.broker;
        if (typed.into) field("into_id").value = typed.into;
        if (typed.cash) field("cash_account_id").value = typed.cash;
        if (typed.amount) amount.value = typed.amount;
        units.value = typed.units || units.value;
        total.value = typed.total; field("total_typed").value = typed.fixed; field("to_owner").value = typed.to;
        amount.dispatchEvent(new Event("input", { bubbles: true }));
        paint();
      }
    } else step("own");
  };

  /* Save asks the sheet first, before the page's own check of empty fields: it can open what is missing instead. */
  window.addEventListener("submit", (event) => {
    const sheet = event.target.closest?.(".add-sheet.is-live");
    if (!sheet) return;
    const ask = new CustomEvent("lightning:before-save", { cancelable: true, detail: event.submitter });
    if (!sheet.dispatchEvent(ask)) { event.preventDefault(); event.stopImmediatePropagation(); }
  }, true);

  let voiceModules;
  const initVoice = (box) => {
    if (!box || !window.lightningVoiceAvailable || box.dataset.voiceReady) return;
    box.dataset.voiceReady = "1";
    voiceModules ||= Promise.all([import(voiceAssets.voiceParser), import(voiceAssets.voiceSheet)]);
    voiceModules.then(() => {
      if (!box.isConnected) return;
      window.lightningInitVoice(box.closest("form"));
      const mic = box.querySelector("[data-voice-mic]"), status = box.querySelector("[data-voice-status]");
      const rest = status.textContent, idle = mic.textContent;
      const paint = () => {
        box.classList.toggle("active-voice", status.textContent !== rest);
        box.classList.toggle("recording", mic.textContent !== idle);
        mic.setAttribute("aria-label", mic.textContent);
      };
      new MutationObserver(paint).observe(box, { subtree: true, childList: true, characterData: true });
      paint();
    }).catch(() => { voiceModules = null; delete box.dataset.voiceReady; });
  };
  window.addEventListener("voiceavailable", () => document.querySelectorAll("[data-voice-entry]").forEach(initVoice));

  const init = (root) => root.querySelectorAll(".add-sheet:not(.is-live)").forEach((sheet) => {
    sheet.classList.add("is-live");
    (sheet.dataset.addSheet === "invest" ? initInvest : initMoney)(sheet);
  });
  const box = document.getElementById("app-popup-content");
  if (box) new MutationObserver(() => init(box)).observe(box, { childList: true });
  document.addEventListener("DOMContentLoaded", () => init(document));
  if (document.readyState !== "loading") init(document);
  document.addEventListener("lightning:page", (event) => init(event.detail.root));
})();
