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

  /* IV-11V (r54 P5): a file field is Lightning's own button (the browser's says "Choose File" in English); the name of
     the chosen file shows under it. */
  document.addEventListener("change", (event) => {
    const input = event.target.closest && event.target.closest("input[data-file-pick]");
    const name = input && input.closest(".phone-file-field")?.querySelector("[data-file-name]");
    if (name) name.textContent = input.files && input.files.length ? input.files[0].name : t("No file chosen");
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
      initVoice(form.querySelector("[data-voice-entry]"));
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
          if (event.target === amount || pad.contains(event.target) || event.target.closest("[data-date-chip]")) return;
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
          else if (!(text.includes(".") && text.split(".")[1].length >= 2) && text.replace(/[^0-9]/g, "").length < 12) text += key.dataset.key;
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

