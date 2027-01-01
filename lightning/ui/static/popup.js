// One contextual dialog for server-rendered forms and transaction details.
function initPopup() {
  const dialog = document.getElementById("app-popup");
  const content = document.getElementById("app-popup-content");
  if (!dialog || !content) return;
  let opener = null;
  let baseUrl = location.href;
  let baseScroll = 0;
  let dirty = false;
  let activePopupUrl = null;
  // The phone keeps its page while a sheet comes and goes (phone-nav.js); the PC has none and loads the page again.
  const nav = () => window.lightningNav;
  let coming = null;  // the sheet on its way: { url, ask }; a newer one, Back or another page cancels it
  const cancelComing = () => { const had = coming; coming = null; had?.ask.abort(); return Boolean(had); };
  window.lightningPopupCancel = cancelComing;
  let discarding = false;  // Back was pressed with something typed, and the question is on screen

  // Changed means the form data differs from what the popup opened with (or a save just failed).
  // Formatting a field when the popup opens is not a change.
  let snapshot = "";
  const formState = () => [...content.querySelectorAll("form")]
    .map((form) => new URLSearchParams(new FormData(form)).toString()).join("&");
  const changed = () => dirty && formState() !== snapshot;
  let keepAfterError = false;
  let pageStale = false;  // a sheet that saved and showed another sheet (To sort): the page behind it has changed
  const unsaved = () => keepAfterError || changed();
  const askDiscard = () => window.ask({ title: "Discard your changes?", message: "What you typed in this form has not been saved.",
    ok: "Discard", cancel: "Keep editing", tone: "warn" });
  // Closing with unsaved changes asks first, then closes on yes; it returns false while it asks.
  const close = (goBack = true, force = false, reopening = false) => {
    if (!dialog.open) return false;
    if (!reopening) cancelComing();
    if (!force && unsaved()) { askDiscard().then((yes) => { if (yes) close(goBack, true); }); return false; }
    dirty = false;
    keepAfterError = false;
    turn += 1;
    dialog.close();
    document.documentElement.classList.remove("sheet-open");
    document.body.classList.remove("popup-open");
    // A theme may give the popup an exit (theme-materials.css): it is then still on screen for a moment after close(),
    // so its content stays until it has gone; emptied at once it would leave as a blank shell. Reopened meanwhile: kept.
    const empty = () => { if (!dialog.open) content.replaceChildren(); };
    if (reopening || getComputedStyle(dialog).display === "none") content.replaceChildren();
    else setTimeout(empty, 260);
    const goingBack = goBack && !!history.state?.lightningPopup;
    if (goingBack) history.back();
    else if (opener?.isConnected) opener.focus();
    window.scrollTo({ top: baseScroll, behavior: "instant" });
    if (pageStale && !reopening) {
      pageStale = false;
      // BV-12AF: a page with a part marked data-refresh takes the popup's change in place; any other page reloads.
      const reload = () => { sessionStorage.setItem("lightning-popup-scroll", String(baseScroll)); window.lightningReload(); };
      const refresh = () => {
        if (nav()) nav().refresh();
        else if (document.querySelector("[data-refresh]")) window.lightningRefreshInPlace().then((done) => { if (!done) reload(); }, reload);
        else reload();
      };
      // history.back() finishes later: until then the address is still the sheet's, and a reload would open that.
      if (goingBack) window.addEventListener("popstate", refresh, { once: true });
      else refresh();
    }
    return true;
  };
  // A sheet or popup shows the form's own content. The page's chrome around it (the undo and redo pills, the
  // phone's action row, the section tabs, the device line) belongs to the page, not to the form.
  const PAGE_CHROME = ".phone-page-actions, .section-bar, .history-form, .flash.device-line";
  const extract = (doc) => {
    const main = doc.querySelector("main.main") || doc.querySelector("main");
    main?.querySelectorAll(PAGE_CHROME).forEach((chrome) => chrome.remove());
    return main?.innerHTML || doc.body.innerHTML;
  };
  let turn = 0;   // which sheet this is: a save's answer is for the one it was sent from
  const show = (html, title = t("Dialog")) => {
    turn += 1;
    content.innerHTML = html;
    initFlashMessages(content, true);
    initOwnDataPickers(content);
    const h = content.querySelector("h1, h2, [data-popup-title]");
    if (h) { h.id = "app-popup-title"; dialog.setAttribute("aria-labelledby", h.id); }
    else { dialog.removeAttribute("aria-labelledby"); dialog.setAttribute("aria-label", t(title)); }
    dirty = false;
    keepAfterError = false;
    document.body.classList.add("popup-open");
    if (!dialog.open) dialog.showModal();
    document.documentElement.classList.add("sheet-open");  // the phone's tab bar steps aside (guideline C02.4)
    initPopupFields();
    initTransactionForm();
    snapshot = formState();
    // Money fields are formatted by a MutationObserver after this runs; take the snapshot after it.
    setTimeout(() => { snapshot = formState(); dirty = false; }, 0);
    requestAnimationFrame(() => (content.querySelector("[autofocus]") || content.querySelector("input:not([type=hidden]), select, button, a[href]") ||
      dialog.querySelector("[data-popup-close]")).focus());
  };
  const initPopupFields = () => {
    initDateFields(content);
    initAccountForm(content);
    initTradeTotals(content);
    initTyped(content);
    initInvestmentCurrency(content);
    content.querySelectorAll("[data-karat-reference]").forEach((select) => {
      if (select.dataset.popupKaratReady) return;
      select.dataset.popupKaratReady = "1";
      const karat = content.querySelector("#karat");
      const filter = () => {
        const selected = select.value;
        let kept = false;
        [...select.options].forEach((option) => {
          const match = !option.value || option.dataset.karat === karat?.value;
          option.hidden = !match; option.disabled = !match;
          if (option.value === selected && match) kept = true;
        });
        if (!kept) select.value = "";
      };
      karat?.addEventListener("change", filter); filter();
    });
    content.querySelectorAll("[data-popup-autosave]").forEach((form) => {
      if (form.dataset.popupAutosaveReady) return;
      form.dataset.popupAutosaveReady = "1";
      const status = form.querySelector("[data-autosave-status],.inline-save-status");
      let saved = new URLSearchParams(new FormData(form)).toString();
      let busy = false;
      const save = async () => {
        const data = new URLSearchParams(new FormData(form));
        const next = data.toString();
        if (busy || next === saved || !showFormErrors(form)) return;
        busy = true;
        if (status) status.textContent = t("Saving…");
        let succeeded = false;
        try {
          const response = await fetch(form.action || location.href, { method: "POST", body: data,
            headers: { "X-Requested-With": "fetch" } });
          if (!response.ok) throw Error((await response.text()) || "Could not save. Correct the value and retry.");
          saved = next;
          succeeded = true;
          if (status) status.textContent = t("Saved");
          if (new URLSearchParams(new FormData(form)).toString() === saved) dirty = false;
        } catch (error) {
          if (status) status.textContent = t(error.message || "Could not save. Correct the value and retry.");
        } finally {
          busy = false;
          if (succeeded && new URLSearchParams(new FormData(form)).toString() !== saved) queueMicrotask(save);
        }
      };
      form.querySelectorAll("input,select,textarea").forEach((field) => {
        field.addEventListener("change", () => queueMicrotask(save));
        field.addEventListener("blur", save);
        field.addEventListener("keydown", (event) => {
          if (event.key === "Enter" && field.tagName !== "TEXTAREA") { event.preventDefault(); save(); }
        });
      });
    });
  };
  const initTransactionForm = () => {
    const root = content.querySelector("[data-transaction-form]");
    const form = root?.querySelector("form");
    if (!form || form.dataset.popupInitialized) return;
    form.dataset.popupInitialized = "1";
    window.lightningPaysBack?.(form);
    const kinds = [...form.querySelectorAll('[name="kind"]')];
    const amount = form.querySelector('[name="amount"]');
    const owner = form.querySelector('[name="owner_id"]');
    const note = form.querySelector('[data-transaction-effect]');
    const category = form.querySelector('[name="category_id"]');
    const destination = form.querySelector('[name="to_account_id"]');
    const work = form.querySelector('[name="paid_for_work"]');
    const expected = form.querySelector('[name="work_expected"]');
    if (work && expected) {
      const showExpected = () => { expected.closest("[data-work-options]").hidden = !work.checked; };
      work.addEventListener("change", showExpected);
      showExpected();
    }
    const estimateDate = form.querySelector('[name="estimate_date"]');
    const updateKind = (kind) => {
      form.querySelectorAll(".transfer-only").forEach((field) => field.hidden = kind !== "transfer");
      form.querySelectorAll(".money-only").forEach((field) => field.hidden = kind === "transfer");
      form.querySelectorAll(".out-only").forEach((field) => field.hidden = kind !== "out");
      if (category) {
        for (const option of category.options) {
          option.hidden = kind === "out" && option.value !== "" && option.dataset.movement !== "OUTFLOW";
        }
        category.disabled = kind === "transfer";
        if (category.setPickerRequired) category.setPickerRequired(kind !== "transfer");
        else category.required = kind !== "transfer";
      }
      if (destination) {
        if (destination.setPickerRequired) destination.setPickerRequired(kind === "transfer");
        else destination.required = kind === "transfer";
      }
    };
    let previousKind;
    const update = (event) => {
      const kind = kinds.find((input) => input.checked)?.value || "out";
      const changedKind = previousKind !== kind;
      if (changedKind) {
        previousKind = kind;
        updateKind(kind);
      }
      if (changedKind || event?.target === category) {
        if (category?.selectedOptions[0]?.hidden) {
          category.value = "";
          category.dispatchEvent(new Event("change", { bubbles: true }));
        }
        if (estimateDate) {
          const income = kind === "in" && category?.selectedOptions?.[0]?.dataset.movement === "INFLOW";
          estimateDate.disabled = kind === "transfer" || income;
          const section = estimateDate.closest(".money-only");
          if (section) section.hidden = estimateDate.disabled;
        }
      }
      if (!note || (!changedKind && ![amount, owner, destination].includes(event?.target))) return;
      const value = Number((amount.value || "").replaceAll(",", ""));
      const shown = Number.isFinite(value) && value > 0 ? window.lightningNumber(value) : "…";
      const account = root.dataset.accountName, currency = root.dataset.currency === "EGP" && document.documentElement.lang.startsWith("ar") ? "ج.م" : root.dataset.currency;
      if (kind === "transfer") {
        const to = destination.selectedOptions[0]?.textContent || t("the selected account");
        note.textContent = t("Cash in {account} decreases by {amount} {currency}; cash in {target} increases by the same amount.", {account, amount: shown, currency, target: to});
      } else {
        // Each direction is a whole sentence, so a language never glues an English verb into it.
        const own = owner.selectedOptions[0]?.textContent || t("you");
        const effect = kind === "out" ? "Cash in {account} decreases by {amount} {currency}; balance owned by {owner}."
          : "Cash in {account} increases by {amount} {currency}; balance owned by {owner}.";
        note.textContent = t(effect, {account, amount: shown, currency, owner: own});
      }
    };
    form.addEventListener("input", update); form.addEventListener("change", update); update();
    // A counterparty with a learned category (its own, a rule's, or the one it is usually filed under; each
    // datalist option carries it as data-category) fills an empty Category. A choice you made stays.
    const counterparty = form.querySelector('[name="counterparty"]');
    const known = form.querySelector("#popup-counterparties") || form.querySelector("datalist");  // the split has a list of its own
    let filled = "";
    // IV-11AP: a press on Save (or Enter) also ends typing the payee. What is on screen is what is saved then: the sheet
    // must not reopen for another account under the finger and swallow the press.
    let saving = false;
    form.addEventListener("pointerdown", (event) => { saving = Boolean(event.target.closest('button[type="submit"], button:not([type])')); });
    form.addEventListener("keydown", (event) => { if (event.key === "Enter" && !event.defaultPrevented) saving = true; });
    form.addEventListener("input", () => { saving = false; });
    counterparty?.addEventListener("change", () => {
      if (!category || category.disabled || !known || (category.value && category.value !== filled)) return;
      const typed = counterparty.value.trim().toLocaleLowerCase();
      const match = [...known.options].find((option) => option.value.toLocaleLowerCase() === typed);
      const usualAccount = match?.dataset.account || "";
      const accountChip = form.querySelector("[data-account-chip]");
      const wanted = match?.dataset.category || "";
      if (!saving && usualAccount && accountChip && accountChip.value !== usualAccount && [...accountChip.options].some((o) => o.value === usualAccount)) {
        // The payee's usual account (3 of its last 5): the sheet reopens for it, with what was typed carried over.
        const want = wanted && [...category.options].some((item) => item.value === wanted && !item.hidden) ? wanted : "";
        if (want) category.value = want;
        accountChip.value = usualAccount;
        accountChip.dispatchEvent(new Event("change", { bubbles: true }));
        return;
      }
      const option = wanted && [...category.options].find((item) => item.value === wanted && !item.hidden);
      if (!option) return;
      filled = wanted;
      category.value = wanted;
      category.dispatchEvent(new Event("change", { bubbles: true }));
    });
  };
  const openUrl = async (url, trigger) => {
    const wanted = new URL(url, location.href).href;
    if (coming?.url === wanted) return;  // a second tap on the same thing: its sheet is already coming
    if (dialog.open && unsaved() && !(await askDiscard())) return;
    cancelComing();
    const mine = coming = { url: wanted, ask: new AbortController() };
    const replacing = dialog.open;
    const priorOpener = opener;
    // The phone's Add changes tab or account in place: its sheet stays until the next one is here, so nothing blinks.
    const inPlace = replacing && document.documentElement.classList.contains("add-swap");
    if (dialog.open && !inPlace) close(false, true, true);
    opener = replacing ? priorOpener : (trigger || document.activeElement);
    try {
      await nav()?.settled();  // a page on its way comes first: the sheet belongs to the one that will be under it
      if (coming !== mine) return;
      if (!replacing) baseUrl = new URL(nav()?.shown() || location.href, location.origin).href;
      const destination = new URL(wanted), base = new URL(baseUrl, location.href);
      if (!destination.searchParams.has("return_to")) destination.searchParams.set("return_to", base.pathname + base.search + base.hash);
      const response = await fetch(destination.href, { headers: { "X-Lightning-Popup": "1" }, signal: mine.ask.signal });
      const doc = new DOMParser().parseFromString(await response.text(), "text/html");
      if (coming !== mine) return;
      coming = null;
      if (dialog.open && inPlace) close(false, true, true);
      if (!replacing) baseScroll = window.scrollY;
      show(extract(doc), doc.title);
      content.querySelectorAll("form:not([action])").forEach((form) => { form.action = destination.href; });
      activePopupUrl = destination.href;
      const state = { lightningPopup: true, baseUrl, baseScroll };
      if (history.state?.lightningPopup) history.replaceState(state, "", destination.href);
      else { nav()?.keepPlace(); history.pushState(state, "", destination.href); }
    } catch (error) {
      if (coming !== mine) return;  // no longer wanted
      coming = null;
      throw error;
    }
  };

  // The Add sheet changes its account by opening the same sheet for the other one, with what was typed carried over.
  window.lightningPopupOpen = (url) => { dirty = false; keepAfterError = false; return openUrl(url, opener || document.activeElement); };

  document.addEventListener("click", (event) => {
    const closeButton = event.target.closest("[data-popup-close]");
    if (closeButton) { event.preventDefault(); close(); return; }
    // Full page: the same address outside the popup; its Back button returns here (return_to).
    const expand = event.target.closest("[data-popup-expand]");
    if (expand) {
      event.preventDefault();
      if (!activePopupUrl) return;
      (unsaved() ? askDiscard() : Promise.resolve(true)).then((yes) => {
        if (!yes) return;
        const target = new URL(activePopupUrl, location.href);
        target.searchParams.delete("popup");
        dirty = false; keepAfterError = false;
        location.href = target.href;
      });
      return;
    }
    if (event.target.closest(".info-tip")) return;  // the "!" on a row explains; the row itself opens the sheet
    const link = event.target.closest("a[data-popup-open]");
    if (!link || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey) return;
    event.preventDefault();
    openUrl(link.href, link).catch(() => { location.href = link.href; });
  });
  dialog.addEventListener("close", () => document.documentElement.classList.remove("sheet-open"));
  dialog.addEventListener("cancel", (event) => { event.preventDefault(); close(); });
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) close();
  });
  // A form that only asks (data-live) has nothing to save, so closing it never asks to discard.
  content.addEventListener("input", (event) => {
    if (event.target.closest("form:not([data-live])")) dirty = true;
  });
  content.addEventListener("change", (event) => {
    if (event.target.closest("form:not([data-live])")) dirty = true;
  });
  content.addEventListener("keydown", (event) => {
    if (event.key !== "Tab") return;
    const focusable = [...content.querySelectorAll("a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex='-1'])")];
    if (!focusable.length) return;
    if (event.shiftKey && document.activeElement === focusable[0]) { event.preventDefault(); focusable.at(-1).focus(); }
    else if (!event.shiftKey && document.activeElement === focusable.at(-1)) { event.preventDefault(); focusable[0].focus(); }
  });
  // Back over the sheet's own entry, so the page under it is the one on top again; the rest waits for it.
  const leaveEntry = () => new Promise((done) => {
    if (!history.state?.lightningPopup) { done(); return; }
    const over = () => { window.removeEventListener("popstate", over); clearTimeout(late); setTimeout(done, 0); };
    const late = setTimeout(over, 1000);
    window.addEventListener("popstate", over);
    history.back();
  });
  // A link inside a sheet opens its page here, in the sheet's place: Back then leads to the page the sheet was over.
  // On window, after the link's own handlers have had their say.
  window.addEventListener("click", (event) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || !nav()) return;
    const link = event.target.closest?.("a[href]");
    if (!link || !content.contains(link) || link.target || link.hasAttribute("download") || link.matches("[data-popup-open]")
        || [...link.attributes].some((attribute) => attribute.name.startsWith("data-voice-")) || link.getAttribute("href").startsWith("#")) return;
    const url = new URL(link.getAttribute("href"), activePopupUrl || location.href);
    if (!nav().canOpen(url)) return;
    event.preventDefault();
    (unsaved() ? askDiscard() : Promise.resolve(true)).then((yes) => {
      if (!yes) return;
      pageStale = false;
      close(false, true);
      if (link.matches("[data-no-swap]")) nav().openWhole(url);
      else nav().open(url.href, { replace: Boolean(history.state?.lightningPopup) });
    });
  });
  content.addEventListener("submit", async (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || form.hasAttribute("data-native-submit") || form.target === "_blank" || form.method.toLowerCase() === "get") return;
    if (!window.lightningAskBeforeDelete(event)) return;
    event.preventDefault();
    if (form.dataset.popupSaving) return;
    form.dataset.popupSaving = "1";
    const submit = event.submitter || form.querySelector("button[type=submit]:not([form]),button:not([type])") || form.querySelector("button[type=submit]");
    const again = !!(event.submitter && event.submitter.name === "again");  // Save and add another: the sheet comes back (NF-7AM)
    const status = content.querySelector("[data-popup-status]");
    if (status) status.textContent = t("Saving…");
    const data = event.submitter ? new FormData(form, event.submitter) : new FormData(form);
    if (submit) submit.disabled = true;
    const from = turn;
    try {
      const response = await fetch(form.action || location.href, {
        method: (form.method || "POST").toUpperCase(), body: data,
        headers: { "X-Lightning-Popup": "1" }, redirect: "follow"
      });
      const text = await response.text();
      if (turn !== from) {   // the sheet was closed meanwhile: it does not open again, and the page under it is drawn as it is now
        if (response.status >= 400) {
          const wrong = new DOMParser().parseFromString(text, "text/html").querySelector(".flash.error, .error")?.textContent.trim();
          window.ask({ title: wrong || "Could not save. Check your connection and try again.", cancel: false, tone: "warn" });
        } else {
          const msg = new URL(response.url).searchParams.get("msg") || "";
          if (nav()) nav().refresh(msg, { response, text });
          else {
            if (msg) sessionStorage.setItem("lightning-popup-success", msg);
            if (dialog.open) pageStale = true; else window.lightningReload();
          }
        }
        return;
      }
      if (response.status >= 400) {
        const doc = new DOMParser().parseFromString(text, "text/html");
        show(extract(doc), doc.title);
        keepAfterError = true;  // the form holds what the user typed; closing would lose it
        const firstError = content.querySelector(".flash.error,.error,[aria-invalid=true]");
        firstError?.focus?.();
      } else {
        const msg = new URL(response.url).searchParams.get("msg");
        const goToResponse = form.dataset.popupReturn === "response";
        const keepInPopup = form.dataset.popupReturn === "popup" || again;
        if (keepInPopup) {
          const doc = new DOMParser().parseFromString(text, "text/html");
          show(extract(doc), doc.title);
          pageStale = true;
          activePopupUrl = response.url;
          // One step of history for the whole walk: Back and Done both return to the page behind, however many were saved.
          history.replaceState({ lightningPopup: true, baseUrl, baseScroll }, "", response.url);
          return;
        }
        const next = new URL(goToResponse ? response.url : baseUrl, location.href);
        // A phone entry or category chip (data-phone-toast): the page behind reloads with the message in its address, so the
        // server draws "Saved" with Undo as the toast above the tab bar, and you stay where you were.
        const toast = form.hasAttribute("data-phone-toast") && msg && !goToResponse;
        if (toast) next.searchParams.set("msg", msg);
        pageStale = false;  // this save reloads the page itself
        close(false, true);  // saved: nothing to discard
        if (nav()) {
          // The sheet's entry goes with the sheet, so one Back leaves the page. Its answer is the page already, with what was
          // saved and its Undo: it is drawn as it came, unless the server led to another page than the one under the sheet.
          await leaveEntry();
          if (goToResponse) nav().arrive({ response, text }, msg || "");
          else await nav().refresh(msg || "", { response, text });
          return;
        }
        history.replaceState(null, "", next.pathname + next.search + next.hash);
        const inPlace = !goToResponse && !toast && document.querySelector("[data-refresh]");
        if (msg && !toast && !inPlace) sessionStorage.setItem("lightning-popup-success", msg);
        const reload = () => {
          if (msg && !toast) sessionStorage.setItem("lightning-popup-success", msg);
          sessionStorage.setItem("lightning-popup-scroll", String(baseScroll));
          window.lightningReload();
        };
        if (goToResponse) location.href = next.href;
        else if (inPlace) {
          // BV-12AF: the page behind takes the change in place, with the server's message and its Undo.
          const here = new URL(location.href);
          if (msg) here.searchParams.set("msg", msg);
          window.lightningRefreshInPlace(here.href).then((done) => { if (!done) reload(); }, reload);
        } else reload();
      }
    } catch (error) {
      delete form.dataset.popupSaving;
      if (status) status.textContent = t("Could not save. Check your connection and try again.");
      if (submit) submit.disabled = false;
    }
  });
  window.addEventListener("popstate", () => {
    if (!dialog.open || history.state?.lightningPopup) return;
    if (unsaved()) {
      // Forward again to the popup's own entry while asking (a new one would cost one more Back); on yes, step back for real.
      history.forward();
      if (discarding) return;
      discarding = true;
      askDiscard().then((yes) => { discarding = false; if (yes) close(true, true); });
      return;
    }
    close(false, true);
    if (nav()) return;  // it draws the page this entry is for
    const base = new URL(baseUrl, location.href);
    if (base.pathname + base.search + base.hash !== location.pathname + location.search + location.hash) window.lightningReload();
  });
  // The phone's Back, asked of an open sheet (phone-nav.js): a choice open inside it closes first, then the sheet.
  window.lightningPopupBack = () => {
    const step = content.querySelector("[data-stage]");
    if (step && !step.dispatchEvent(new CustomEvent("lightning:back", { cancelable: true }))) return true;
    close();
    return true;
  };
  // Opening a register row for editing reloads the page with ?edit=; keep the place instead of jumping to the top.
  document.addEventListener("click", (event) => {
    const link = event.target.closest?.("a[href*='edit=']");
    if (!link || event.defaultPrevented || event.button || event.ctrlKey || event.metaKey || event.shiftKey) return;
    try { if (new URL(link.href, location.href).searchParams.has("edit")) sessionStorage.setItem("lightning-popup-scroll", String(window.scrollY)); } catch (error) { /* keep the default */ }
  });
  const savedScroll = sessionStorage.getItem("lightning-popup-scroll");
  if (savedScroll !== null) {
    sessionStorage.removeItem("lightning-popup-scroll");
    requestAnimationFrame(() => window.scrollTo({ top: Number(savedScroll) || 0, behavior: "instant" }));
  }
  const success = sessionStorage.getItem("lightning-popup-success");
  if (success) {
    sessionStorage.removeItem("lightning-popup-success");
    // Confirm what the popup just did, even on pages that had no message of their own.
    let flash = document.querySelector(".flash:not(.error):not(.device-line)");
    if (!flash) {
      flash = document.createElement("div");
      flash.className = "flash";
      flash.setAttribute("role", "status");
      const topbar = document.querySelector("main .topbar");
      if (topbar) topbar.after(flash); else document.querySelector("main")?.prepend(flash);
    }
    flash.hidden = false;
    // Phone notices carry Undo beside their message; retain that action.
    const message = flash.matches(".phone-flash") ? flash.querySelector(":scope > span:not(.say-mark)") : flash;
    (message || flash).textContent = success;
    initFlashMessages(flash, true);
  }
  if (new URLSearchParams(location.search).get("popup") === "1" && location.pathname.startsWith("/transactions/")) {
    baseUrl = location.pathname + location.search.replace(/(?:\?|&)popup=1/, "");
    baseScroll = 0;
    show(document.querySelector("main.main")?.innerHTML || "", document.title);
  }
}
