/* Phone capture (3AN3, 3AN5, 3AN6): the Add sheet's chips, Search as you type, and the small controls the sheets share.
   Every piece is a layer: without this file the sheet's fields, the page's links and Search's form all still work.
   - Add sheet: the usual categories as chips over the Category field, the account as one changeable chip, the labels that
     follow Out, In and Transfer, and the sheet riding above the keyboard.
   - A link with data-open-sheet opens a sheet on the page (Views, from the ⋯ menu); a form with data-auto-submit sends
     as soon as its field is chosen (a category in a transaction's sheet).
   - Search: the results are redrawn as the words change; nothing is sent to a server outside this phone. */
(() => {
  const t = (text, values) => (window.lightningT ? window.lightningT(text, values) : text);

  /* A link that opens a sheet already on the page; the menu it was in closes. */
  document.addEventListener("click", (event) => {
    const link = event.target.closest("[data-open-sheet]");
    if (!link) return;
    event.preventDefault();
    const sheet = document.querySelector(link.getAttribute("href"));
    const menu = link.closest("details.action-menu");
    if (menu) menu.open = false;
    if (sheet) sheet.open = true;
  });
  /* An address that names a sheet opens it (Home's Undo goes to From SMS, Saved for you). */
  if (/^#[\w-]+$/.test(location.hash)) {
    const named = document.querySelector(`details:is(.phone-sheet-row, .claim-row)${location.hash}`);
    if (named) named.open = true;
  }

  /* IV-11V (r54 P5): a file field is Lightning's own button (the browser's says "Choose File" in English); the name of
     the chosen file shows under it. */
  document.addEventListener("change", (event) => {
    const input = event.target.closest && event.target.closest("input[data-file-pick]");
    const name = input && input.closest(".phone-file-field")?.querySelector("[data-file-name]");
    if (name) name.textContent = !input.files?.length ? t("No file chosen") : input.files.length > 1 ? t("{n} files chosen", { n: input.files.length }) : input.files[0].name;
  });

  /* A chosen field sends its form (the "another category" picker in a row's sheet). */
  document.addEventListener("change", (event) => {
    const form = event.target.closest && event.target.closest("form[data-auto-submit]");
    if (form && event.target.matches("select") && event.target.value) form.requestSubmit();
  });

  // Only an eligible Add sheet in an on-device speech WebView needs the dictation code.
  const voiceAssets = document.currentScript.dataset;
  let voiceModules;
  const initVoice = (box) => {
    if (!box || !window.lightningVoiceAvailable || box.dataset.voiceReady) return;
    box.dataset.voiceReady = "1";
    voiceModules ||= Promise.all([import(voiceAssets.voiceParser), import(voiceAssets.voiceSheet)]);
    voiceModules.then(() => {
      if (box.isConnected) window.lightningInitVoice(box.closest("form"));
    }).catch(() => {
      voiceModules = null;
      delete box.dataset.voiceReady;
    });
  };
  window.addEventListener("voiceavailable", () => document.querySelectorAll("[data-voice-entry]").forEach(initVoice));

  // Keep a single set of named inputs for manual and spoken entries.
  function quickAdd(sheet, form, amount, pad, kindNow, showPad) {
    const ar = document.documentElement.lang.startsWith("ar");
    const say = (en, arabic) => ar ? arabic : en;
    const get = selector => form.querySelector(selector);
    const field = name => form.elements.namedItem(name);
    const write = (name, value) => {
      const input = field(name);
      input.value = value;
      input.dispatchEvent(new Event(name === "category_id" ? "change" : "input", {bubbles:true}));
    };
    const voice = get("[data-voice-entry]");
    const more = get("[data-more-options]");
    const panel = get("[data-add-tool]");
    const split = get("[data-split-panel]");
    const apply = get("[data-use-tool]");
    const hint = get("[data-add-hint]");
    const payee = field("counterparty");
    const category = field("category_id");
    const recent = get("[data-usual-entries]");
    const shareText = get("[data-share-total]");
    const actions = sheet.querySelector(".phone-entry-actions");
    if (actions && more) more.append(actions);
    if (recent) more.append(recent);
    const summary = get("[data-category-summary]");
    const categoryField = get("[data-category-field]");
    const categoryLabel = summary.querySelector("span");
    const placeholder = categoryLabel.textContent;
    function expandCategory(open) {
      summary.setAttribute("aria-expanded", String(open));
      categoryField.classList.toggle("is-expanded", open);
    }
    summary.addEventListener("click", () => expandCategory(!categoryField.classList.contains("is-expanded")));
    payee.closest(".field").classList.add("add-payee");
    payee.closest(".field").append(summary);
    if (voice) {
      // Keep the live status and accessible name in sync with Android recording.
      const mic = voice.querySelector("[data-voice-mic]");
      const status = voice.querySelector("[data-voice-status]");
      const original = status.textContent;
      const micLabel = mic.textContent;
      const paint = () => {
        voice.classList.toggle("active-voice", status.textContent !== original);
        voice.classList.toggle("recording", mic.textContent !== micLabel);
        mic.setAttribute("aria-label", mic.textContent);
      };
      new MutationObserver(paint).observe(voice, {subtree:true,childList:true,characterData:true});
      paint();
    }
    const post = async fields => {
      const body = new URLSearchParams({...fields, __session:field("__session")?.value || ""});
      const response = await fetch("/add/preview", {method:"POST",body});
      return response.json();
    };
    let tool = "", people = 2, share = "", ticket = 0, version = 0, timer;
    function closeTool() {
      ticket++;
      panel.hidden = true;
      tool = "";
      showPad(true);
      sheet.closest(".app-popup-frame")?.scrollTo(0,0);
    }
    function update(event) {
      summary.hidden = kindNow() === "transfer";
      categoryLabel.textContent = category.value ? category.selectedOptions[0].textContent.trim() : placeholder;
      if (event?.target === category || event?.target.name === "kind") expandCategory(false);
      if (event?.target === amount && !category.value && !payee.value) expandCategory(!!amount.value);
      if (event?.target === payee && payee.value) expandCategory(false);
      const out = kindNow() === "out";
      const chosen = get('[data-category][aria-pressed="true"]');
      if (chosen && chosen.offsetWidth && chosen.closest("[data-category-chips]")) {
        const row = chosen.closest("[data-category-chips]");
        const bounds = chosen.getBoundingClientRect(), track = row.getBoundingClientRect();
        if (bounds.right > track.right || bounds.left < track.left) {
          row.scrollLeft += bounds.left - track.left - (track.width - bounds.width) / 2;
        }
      }
      if (recent) recent.hidden = !out || !!payee.value;
      if (tool && !out) closeTool();
      // Keep the mic steady as digits are added. Only very long amounts need the entire row.
      amount.classList.toggle("compact-amount", amount.value.length > 3);
      amount.classList.toggle("long-amount", amount.value.length > 6);
      const shares = [...form.querySelectorAll('[name="share_amount"], [name="share_person"]')].some(input => input.value);
      get('[data-tool="split"]').disabled = !out || shares;
      const stamp = ++version;
      clearTimeout(timer);
      hint.hidden = true;
      hint.textContent = "";
      const fields = {amount:amount.value, account:sheet.dataset.sourceId, date:field("date").value,
        payee:payee.value, category:category.value};
      if (!out || !fields.amount || !fields.date || (!fields.category && !fields.payee)) return;
      // A claim, someone else's money or a multi-person posting has a different budget basis.
      if (field("owner_id")?.value || field("paid_for_work")?.checked || field("left_out")?.checked ||
          field("estimate_date")?.value || shares) fields.category = "";
      timer = setTimeout(async () => {
        try {
          if (!form.isConnected) return;
          const result = await post(fields);
          if (version !== stamp || !form.isConnected) return;
          if (result.duplicate) {
            hint.textContent = say("Possible duplicate · Same payee, day and amount", "ممكن يكون مكرر · نفس الجهة واليوم والمبلغ");
          } else if (result.after) {
            const label = result.over ? say("over", "زيادة") : say("left", "متبقي");
            hint.textContent = [result.name, result.after, sheet.dataset.currency, label].join(" ");
          }
          hint.classList.toggle("warning", !!(result.duplicate || result.over));
          hint.hidden = !hint.textContent;
        } catch { /* An unavailable preview never blocks entry. */ }
      }, 250);
    }
    async function divide() {
      const id = ++ticket;
      share = "";
      apply.disabled = true;
      shareText.textContent = "…";
      get("[data-count]").textContent = people + say(" people", " أشخاص");
      get('[data-step="-1"]').disabled = people <= 2;
      get('[data-step="1"]').disabled = people >= 99;
      let result;
      try { result = await post({amount:amount.value,people}); } catch { result = {}; }
      if (id !== ticket) return;
      share = result.share;
      shareText.textContent = share ? share + " " + sheet.dataset.currency : say("Check the amount", "راجع المبلغ");
      apply.disabled = !share;
    }
    function useTool() {
      if (tool === "split" && share) {
        closeTool();
        write("amount", share);
      }
    }
    function openTool(name) {
      if (name === "note") {
        more.open = true;
        field("notes").focus();
        field("notes").scrollIntoView({block:"center"});
        return;
      }
      if (name === "split" && !amount.value) { amount.focus(); amount.reportValidity(); return; }
      tool = name;
      form.dispatchEvent(new Event("lightning:stop-dictation"));
      panel.hidden = false;
      showPad(false);
      get(".add-tool-title strong").textContent = say("Split bill","تقسيم الفاتورة");
      apply.textContent = say("Use my share","استخدم نصيبي");
      people = 2;
      divide();
      panel.scrollIntoView({block:"nearest"});
    }
    pad.querySelectorAll("[data-tool]").forEach(button => button.addEventListener("click", () => openTool(button.dataset.tool)));
    split.querySelectorAll("[data-step]").forEach(button => button.addEventListener("click", () => {
      people += Number(button.dataset.step);
      divide();
    }));
    form.addEventListener("submit", event => {
      if (!tool) return;
      event.preventDefault();
      event.stopImmediatePropagation();
    }, true);
    get("[data-more-tools]").addEventListener("click", () => {
      showPad(false);
      more.open = true;
      more.scrollIntoView({block:"nearest"});
    });
    get("[data-tool-close]").addEventListener("click", closeTool);
    apply.addEventListener("click", useTool);
    amount.addEventListener("input", () => { if (tool === "split") divide(); });
    amount.addEventListener("focus", () => { if (tool) closeTool(); });
    form.addEventListener("input", update);
    form.addEventListener("change", update);
    // When an amount is already entered, use the shortcut as a payee and category picker.
    recent?.addEventListener("click", event => {
      const link = event.target.closest(".phone-log-chip");
      if (!link || !amount.value) return;
      event.preventDefault();
      const query = new URL(link.href).searchParams;
      write("counterparty", query.get("counterparty"));
      write("category_id", query.get("category_id"));
    });
    sheet.classList.add("quick-add");
    update();
  }

  /* The Add sheet. */
  const initEntry = (root) => {
    root.querySelectorAll(".phone-entry.is-new").forEach((sheet) => {
      if (sheet.dataset.captureReady) return;
      sheet.dataset.captureReady = "1";
      const form = sheet.querySelector("form.phone-form");
      if (!form) return;
      const select = form.querySelector('select[name="category_id"]');
      const chips = sheet.querySelector("[data-category-chips]");
      const kindNow = () => (form.querySelector('[name="kind"]:checked') || {}).value || "out";
      const voiceEntry = form.querySelector("[data-voice-entry]");
      initVoice(voiceEntry);
      let openOther = false;
      const sync = () => {
        const kind = kindNow();
        const save = form.querySelector("[data-save-label]");  // IV-11M4: Save expense, Save income, Save transfer
        if (save && save.dataset["label" + kind[0].toUpperCase() + kind.slice(1)]) save.textContent = save.dataset["label" + kind[0].toUpperCase() + kind.slice(1)];
        form.querySelectorAll("[data-account-word]").forEach((word) => { word.hidden = (word.dataset.accountWord === "to") !== (kind === "in"); });
        if (!chips || !select) return;
        chips.querySelectorAll("[data-chip-kind]").forEach((group) => { group.hidden = group.dataset.chipKind !== kind; });
        let onChip = false;
        chips.querySelectorAll("[data-category]").forEach((chip) => {
          const on = !!select.value && chip.dataset.category === select.value;
          chip.setAttribute("aria-pressed", String(on));
          chip.classList.toggle("is-chosen", on);
          if (on && !chip.closest("[hidden]")) onChip = true;
        });
        const picker = select.closest(".counterparty-picker");
        const show = openOther || (!!select.value && !onChip);
        if (picker) picker.hidden = !show;
        const other = chips.querySelector("[data-chip-other]");
        if (other) { other.setAttribute("aria-expanded", String(show)); other.classList.toggle("is-chosen", show && !onChip); }
      };
      if (chips && select) {
        chips.hidden = false;  // the chips are a layer: the field itself is all there is without this script
        chips.addEventListener("click", (event) => {
          const chip = event.target.closest("[data-category]");
          const other = event.target.closest("[data-chip-other]");
          if (chip) {
            select.value = chip.dataset.category === select.value ? "" : chip.dataset.category;
            select.dispatchEvent(new Event("change", { bubbles: true }));
          } else if (other) {
            openOther = !openOther;
            sync();
            const input = select.closest(".counterparty-picker")?.querySelector("input");
            if (openOther && input) input.focus({ preventScroll: true });
          }
        });
        select.addEventListener("change", () => { select.setCustomValidity(""); sync(); });
      }
      form.querySelectorAll('[name="kind"]').forEach((radio) => radio.addEventListener("change", sync));

      /* The keypad (IV-11M4): 1-9, the point, 0 and back type into the amount field. The field stays the plain input that
         posts, so without this script (or with a keyboard) it works as before. */
      const amount = form.querySelector('[name="amount"]');
      const pad = sheet.querySelector("[data-keypad]");
      if (pad && amount && !amount.readOnly) {
        /* IV-11U: the keypad sits right under the amount while the amount is being typed. It opens with the sheet and
           on a tap on the amount, and closes when a chip or any other field is tapped, so Save and the rest move up. */
        const showPad = (on) => { pad.hidden = !on; };
        showPad(true);
        quickAdd(sheet, form, amount, pad, kindNow, showPad);
        amount.setAttribute("inputmode", "none");  // the keypad is the keyboard; the field still takes typing
        amount.addEventListener("focus", () => showPad(true));
        amount.addEventListener("click", () => showPad(true));
        pad.addEventListener("pointerdown", (event) => event.preventDefault());  // a key keeps the amount focused
        // A text field closes it as it takes focus (its own keyboard comes up). Anything else closes it after the tap,
        // never on focus: closing on mousedown moved a chip under the finger and lost the tap. The date chip keeps it,
        // so its picker opens where the chip is.
        form.addEventListener("focusin", (event) => {
          const field = event.target;
          if (field !== amount && field.matches('textarea, input:not([type]), input[type="text"], input[type="search"]')
              && !field.closest("[data-date-chip]")) showPad(false);
        });
        form.addEventListener("click", (event) => {
          // A chosen voice option removes itself before this event bubbles.
          if (event.target === amount || pad.contains(event.target) || event.composedPath().includes(voiceEntry)
              || event.target.closest("[data-date-chip], [data-add-tool], .phone-entry-top")) return;
          if (event.target.closest("button, a, input, select, textarea, summary, label")) showPad(false);
        });
        pad.addEventListener("click", (event) => {
          const key = event.target.closest("[data-key]");
          if (!key) return;
          if (key.dataset.key === "done") { showPad(false); amount.blur(); return; }
          // Strip only grouping already validated by the amount formatter.
          let text = amount.validity.customError ? amount.value : amount.value.replace(/,/g, "");
          if (key.dataset.key === "back") text = text.slice(0, -1);
          else if (key.dataset.key === ".") { if (!text.includes(".")) text = (text || "0") + "."; }
          else {
            const next = (text + key.dataset.key).replace(/^0+(?=\d)/, "");
            if ((next.split(".")[1] || "").length <= 2 && next.replace(/[^0-9]/g, "").length <= 12) text = next;
          }
          amount.value = text === "0" && key.dataset.key === "0" ? "0" : text;
          amount.dispatchEvent(new Event("input", { bubbles: true }));
        });
      }

      /* IV-11U: a payee whose last expense was split with others or claimed from work opens More options (and the
         split) again, so the rare fields wait folded away without being lost. The datalist option carries the flags. */
      const payee = form.querySelector('[name="counterparty"]');
      const known = form.querySelector("#popup-counterparties");
      const more = form.querySelector("[data-more-options]");
      if (payee && known && more) {
        const reopen = () => {
          const typed = payee.value.trim().toLocaleLowerCase();
          const match = typed && [...known.options].find((option) => option.value.toLocaleLowerCase() === typed);
          if (!match || kindNow() !== "out" || !(match.hasAttribute("data-split") || match.hasAttribute("data-work"))) return;
          more.open = true;
          const split = more.querySelector("[data-people-split]");
          if (split && match.hasAttribute("data-split")) split.open = true;
        };
        payee.addEventListener("change", reopen);
      }

      /* Pays back (NF-12AT): Income in an expense category offers that category's expenses that are not paid back yet.
         The list, the line, the total and the button's words come from the server; this only asks and shows them. */
      const pays = form.querySelector("[data-pays-back]");
      if (pays && select) {
        const list = pays.querySelector("[data-pays-list]");
        const part = (name) => pays.querySelector(`[data-pays-${name}]`);
        let serial = 0, timer = 0, asked = "";
        const ask = async () => {
          const day = form.querySelector('[name="date"]');
          const wanted = kindNow() === "in" && select.value && day && day.value;
          const scope = wanted ? `${select.value} ${day.value}` : "";
          const mine = ++serial;
          if (!wanted) { pays.hidden = true; pays.open = false; list.replaceChildren(); asked = ""; return; }
          const query = new URLSearchParams({ category_id: select.value, date: day.value, amount: (amount && amount.value) || "" });
          // Another category starts with nothing ticked; the same one keeps its ticks.
          if (!asked || asked.split(" ")[0] === select.value) list.querySelectorAll('input[type="hidden"], input:checked').forEach((box) => query.append("pays_back", box.value));
          try {
            const response = await fetch(`${pays.dataset.paysBack}?${query}`, { credentials: "same-origin", headers: { "X-Requested-With": "fetch" } });
            if (!response.ok) return;
            const body = await response.text();
            if (mine !== serial || !form.isConnected) return;
            const place = part("list").scrollTop, focused = list.contains(document.activeElement) ? document.activeElement.value : "";
            list.innerHTML = body;
            asked = scope;
            const found = list.querySelector("[data-pays-choices]");
            pays.hidden = !found;
            if (!found) { pays.open = false; return; }
            part("list").scrollTop = place;
            if (focused) list.querySelector(`input[value="${focused}"]`)?.focus({ preventScroll: true });
            part("title").textContent = found.dataset.title;
            part("line").textContent = found.dataset.line;
            part("line").hidden = !found.dataset.line;
            part("total").textContent = found.dataset.total;
            part("done").textContent = found.dataset.button;
          } catch (_) { /* the entry saves without a link; the Reimbursements page offers it again */ }
        };
        const later = (event) => {
          if (event && event.target.name && !["kind", "category_id", "date", "amount", "pays_back"].includes(event.target.name)) return;
          clearTimeout(timer);
          timer = setTimeout(ask, event && event.target.name === "amount" ? 250 : 0);
        };
        form.addEventListener("change", later);
        form.addEventListener("input", later);
        setTimeout(ask, 0);  // after the pickers have been drawn
      }

      /* Paid for work: what is expected back and who pays wait behind the tick (the Add page is not the popup app.js sets up). */
      const work = form.querySelector('[name="paid_for_work"]');
      const workOptions = form.querySelector("[data-work-options]");
      if (work && workOptions) work.addEventListener("change", () => { workOptions.hidden = !work.checked; });

      /* The date chip says Today or Yesterday; the date input lies over it so a tap still opens the picker. */
      const chip = form.querySelector("[data-date-chip]");
      const date = chip && chip.querySelector('input[name="date"]');  // app.js may have turned it into its own date field
      const label = chip && chip.querySelector("[data-date-label]");
      if (date && label) {
        const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
        const paint = () => {
          if (!date.value) {
            label.textContent = t("Choose date");
            return;
          }
          const now = new Date(), back = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
          const [y, m, d] = (date.value || iso(now)).split("-").map(Number);
          label.textContent = date.value === iso(now) ? t("Today") : date.value === iso(back) ? t("Yesterday")
            : new Date(y, m - 1, d).toLocaleDateString(document.documentElement.lang || undefined, { day: "numeric", month: "short" });
        };
        label.hidden = false;
        chip.classList.add("is-enhanced");
        date.addEventListener("input", paint);
        date.addEventListener("change", paint);
        paint();
      }
      // Save with no category: the field that says so must be on screen, or the browser blocks the form with nothing to read.
      form.addEventListener("invalid", (event) => {
        if (!event.target.closest("[data-category-field]") || !select) return;
        select.setCustomValidity(t("Choose a category."));  // our own words, not the browser's "Choose an option from the list"
        openOther = true;
        sheet.querySelector("[data-category-field]").classList.add("is-expanded");
        sheet.querySelector("[data-category-summary]").setAttribute("aria-expanded", "true");
        sync();
      }, true);
      sync();
      setTimeout(sync, 0);  // after the pickers have been drawn

      /* The account is one chip: choosing another opens the same sheet for it, with what was typed carried over. */
      const account = form.querySelector("[data-account-chip]");
      if (account) {
        account.addEventListener("change", () => {
          const params = new URLSearchParams();
          ["amount", "counterparty", "date", "estimate_date", "notes", "sms_fp", "sms_ending"].forEach((name) => {
            const field = form.querySelector(`[name="${name}"]`);
            if (field && field.value) params.set(name, field.value);
          });
          params.set("kind", kindNow());
          if (select && select.value) params.set("category_id", select.value);
          params.set("return_to", (form.querySelector('[name="return_to"]') || {}).value || "/");
          if (window.lightningPopupOpen) window.lightningPopupOpen(`/accounts/${account.value}/transaction/new?${params}`);
        });
      }
    });
  };

  /* The sheet rides above the keyboard: on a phone whose keyboard shortens only the visual viewport, the sheet is lifted by
     what the keyboard covers and kept shorter than what is left. */
  const viewport = window.visualViewport;
  if (viewport) {
    const lift = () => {
      const root = document.documentElement;
      const covered = Math.max(0, window.innerHeight - viewport.height - viewport.offsetTop);
      root.style.setProperty("--kb", `${Math.round(covered)}px`);
      root.style.setProperty("--vv-h", `${Math.round(viewport.height)}px`);
    };
    viewport.addEventListener("resize", lift);
    viewport.addEventListener("scroll", lift);
  }

  const box = document.getElementById("app-popup-content");
  if (box) new MutationObserver(() => initEntry(box)).observe(box, { childList: true });
  document.addEventListener("DOMContentLoaded", () => initEntry(document));
  document.addEventListener("lightning:page", (event) => initEntry(event.detail.root));

  /* A message shown as a toast leaves the address: a reload does not show it again. */
  const toast = () => {
    if (!document.querySelector(".phone-flash")) return;
    try {
      const url = new URL(location.href);
      if (!url.searchParams.has("msg")) return;
      url.searchParams.delete("msg");
      history.replaceState(history.state, "", url.pathname + url.search + url.hash);
    } catch (_) { /* the address stays as it is */ }
  };
  document.addEventListener("DOMContentLoaded", toast);
  if (document.readyState !== "loading") toast();

  /* Search as you type: the field asks for the results alone, after a short pause, and the page keeps its own place. */
  let liveForm, stopLive;
  const leaveSearch = () => {
    stopLive?.();
    liveForm = stopLive = null;
  };
  window.addEventListener("pagehide", () => stopLive?.());
  const live = (root) => {
    if (liveForm && !liveForm.isConnected) leaveSearch();
    root.querySelectorAll("form[data-live-search]").forEach((form) => {
      if (form.dataset.liveReady) return;
      form.dataset.liveReady = "1";
      const field = form.querySelector('input[name="q"]');
      const target = document.querySelector(form.dataset.liveSearch);
      if (!field || !target) return;
      if (field.hasAttribute("autofocus")) setTimeout(() => field.focus({ preventScroll: true }), 60);
      let timer = 0, serial = 0, pending = null;
      /* Anything typed, submitted or navigated away from makes the request in flight obsolete: it is stopped, and
         whatever of it still arrives is ignored (the serial). */
      const forget = () => { ++serial; if (pending) pending.abort(); pending = null; };
      const ask = async () => {
        forget();
        const mine = serial;
        const controller = pending = new AbortController();
        const query = field.value.trim().replace(/\s+/g, " ");
        try {
          const response = await fetch(`${form.getAttribute("action") || "/search"}?${new URLSearchParams({ q: query, fragment: "1" })}`,
            { credentials: "same-origin", headers: { "X-Requested-With": "fetch" }, signal: controller.signal });
          if (!response.ok) return;
          const body = await response.text();
          if (mine !== serial || !form.isConnected || !target.isConnected) return;
          target.innerHTML = body;
          if (window.lightningRefresh) window.lightningRefresh(target);
          const url = new URL(location.href);
          if (query) url.searchParams.set("q", query); else url.searchParams.delete("q");
          history.replaceState(history.state, "", url.pathname + url.search + url.hash);
        } catch (_) { /* offline or the page closed: the results stay as they were */ }
      };
      field.addEventListener("input", () => { forget(); clearTimeout(timer); timer = setTimeout(ask, 140); });
      form.addEventListener("submit", (event) => { event.preventDefault(); clearTimeout(timer); ask(); });
      liveForm = form;
      stopLive = () => { clearTimeout(timer); forget(); };
    });
  };
  document.addEventListener("DOMContentLoaded", () => live(document));
  if (document.readyState !== "loading") live(document);
  document.addEventListener("lightning:page", (event) => live(event.detail.root));
})();

