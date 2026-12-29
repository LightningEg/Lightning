/* Phone capture (3AN3, 3AN5, 3AN6): Search as you type and the small controls the sheets share; the Add popup is phone-add.js.
   Every piece is a layer: without this file the sheet's fields, the page's links and Search's form all still work.
   - A sheet rides above the keyboard.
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
    const menu = link.closest("details.phone-more-menu");
    if (menu) menu.open = false;
    if (sheet) sheet.open = true;
  });
  /* NF-12AW: amounts typed in a payday sheet are used however the sheet closes, so the list never shows older ones. */
  document.addEventListener("toggle", (event) => {
    const use = !event.target.open && event.target.querySelector?.("[data-payday-use]");
    if (use && [...event.target.querySelectorAll("input")].some((box) => box.value !== box.defaultValue)) use.form.requestSubmit(use);
  }, true);
  /* A save from a goal's sheet closes it: the row behind shows the new amount. */
  window.addEventListener("submit", (event) => {
    const sheet = event.target.closest(".goal-rows .phone-sheet-row");
    if (sheet) sheet.open = false;
  }, true);   // before app.js notes which sections are open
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

