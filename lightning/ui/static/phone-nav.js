/* Phone navigation that keeps the frame (IT-3AO2). A tap on a link, the month stepper or a period choice fetches the
   next page and swaps only what changes - the app bar, the content and the tab bar - instead of loading the whole
   document again. On a phone's CPU a full load costs 400-600 ms of parsing, styling and starting scripts; a swap
   about 100 (Audit 13). Scripts, styles, the sheet and the search bar stay; the new content gets its set-up through
   the "lightning:page" event (app.js, phone-fields.js) or the observers that already watch the page, and the page's
   own scripts run again - only those carrying the nonce of the response they came in, as on a full load.
   Anything this cannot do safely loads the normal way: another origin, a download, a new tab, a page script that
   listens on the whole document, a page whose set-up still runs only on a full load (LOADS_WHOLE), or a different
   frame (language, theme, the profile gate). No financial logic: the server still builds every page. */
(() => {
  const html = document.documentElement;
  if (!html.classList.contains("phone") || !window.fetch || !window.DOMParser || !window.history?.pushState) return;

  // Content whose script is bound once at load and not run again on a swap; such a page loads whole.
  // The PC register, statement import review, first-run setup and the profile gate: none is a phone page you tap into.
  const LOADS_WHOLE = [
    "#page-jump", "[data-fullscreen-toggle]", ".ledger", ".category-input", ".import-category", ".import-transfer-suggestion",
    "select[data-chip-add]", "input[data-strength]",
  ].join(", ");
  // Page scripts from a file that may run again on a swapped page: each binds only to its own content.
  const SAFE_SRC = /^\/static\/(reserve-autosave|ask-ai|import-drop)\.js$/;
  const OWN_NONCE = document.currentScript?.nonce || "";
  const REGIONS = ["header.phone-appbar", "main.phone-content", "nav.phone-tabbar"];
  // Downloads and files (as the busy toast's leaves() in app.js), static files and the profile gate.
  const ELSEWHERE = /^\/(static|exports|samples|profiles)(\/|$)/;

  const frameKey = (doc) => [
    doc.documentElement.lang, doc.documentElement.dir,
    ...[...doc.querySelectorAll("head link[rel=stylesheet], head script[src], body > script[src]")]
      .map((node) => node.getAttribute("href") || node.getAttribute("src")),
    ...["lightning-theme", "lightning-owned", "lightning-follow-night", "lightning-session"]
      .map((name) => doc.querySelector(`meta[name="${name}"]`)?.content || ""),
  ].join("|");
  let frame = "";  // taken on first use: while this script runs, the scripts after it are not parsed yet
  const here = () => location.pathname + location.search;
  let shown = here();  // the address whose content is on screen now
  let pending = null;  // the swap under way; a newer tap cancels it
  let early = null;    // a tab's page asked for when the finger lands, before it lifts

  // Each slot keeps its own stack (3AY4, r25 › Cross-cutting 5). History holds Home, then the chosen slot's pages:
  // switching slots goes back to Home's entry first and drops the other slot's pages, so Back walks the slot, then
  // Home, then leaves the app (MainActivity.goBack). Each entry's state carries its depth above Home.
  const slotOf = (path) => (path === "/" || path === "/home" ? "home" : path.split("/")[1] || "home");
  const chosenSlot = () => slotOf(new URL(document.querySelector(".phone-tabbar .phone-tab.is-chosen")?.href
                                          || location.href, location.href).pathname);
  const floor = (slot) => (slot === "home" ? 0 : 1);   // a slot's own top sits one above Home's entry
  const depth = () => history.state?.lightningDepth ?? 0;
  let after = null;    // a slot to open once going back to Home's entry has landed
  try {
    if (history.state?.lightningDepth === undefined) {
      const slot = chosenSlot();
      const top = location.pathname === new URL(document.querySelector(".phone-tabbar .phone-tab.is-chosen")?.href
                                                 || location.href, location.href).pathname;
      history.replaceState({ ...(history.state || {}), lightningDepth: floor(slot) + (top ? 0 : 1) }, "");
    }
  } catch (error) { /* a full history: plain back still works */ }

  const sameDocument = (url) => url.pathname + url.search === here();
  const canSwap = (url) => url.origin === location.origin && !ELSEWHERE.test(url.pathname);
  const loadWhole = (url) => { window.location.assign(url); };
  const nonceOf = (response) => /'nonce-([^']+)'/.exec(response.headers.get("content-security-policy") || "")?.[1] || "";
  // The page scripts to run again, in order, or null when the page must load whole. A script without the response's
  // nonce would not have run on a full load either, so it is dropped; a data island (JSON) stays as it is.
  const scriptsOf = (parts, nonce) => {
    const run = [];
    for (const [, next] of parts) {
      for (const node of next.querySelectorAll("script")) {
        const type = (node.getAttribute("type") || "").trim().toLowerCase();
        if (type && type !== "text/javascript") {
          if (type === "module") return null;
          continue;
        }
        if (!nonce || node.getAttribute("nonce") !== nonce) { node.remove(); continue; }
        const src = node.getAttribute("src");
        if (src ? !SAFE_SRC.test(new URL(src, location.href).pathname)
            : /\b(document|window)\.addEventListener\b/.test(node.textContent)) return null;
        run.push(node);
      }
    }
    return run;
  };
  const runAgain = (node) => {
    const fresh = document.createElement("script");
    fresh.nonce = OWN_NONCE;
    const src = node.getAttribute("src");
    if (src) { fresh.src = src; fresh.async = false; }
    else fresh.textContent = `{\n${node.textContent}\n}`;  // a block: its names do not clash with the last visit's
    node.replaceWith(fresh);
  };
  // The place on the page, noted as it scrolls: reading scrollY as the page leaves would force a layout (IT-3AO3).
  let scrolled = 0;
  window.addEventListener("scroll", () => { scrolled = window.scrollY; }, { passive: true });
  // IV-11AJ2: each page's place by its own address (not a sheet's address over it), so ‹ back to a page, even by a
  // fresh load, opens it where it was left: Spending's month and scroll after a category and its payment.
  const PLACES = "lightning-places", BACK_TO = "lightning-back-to";
  let pageUrl = here();
  const notePlace = () => {
    try {
      const places = JSON.parse(sessionStorage.getItem(PLACES) || "{}");
      delete places[pageUrl];
      places[pageUrl] = scrolled;
      const keys = Object.keys(places);
      keys.slice(0, Math.max(0, keys.length - 20)).forEach((key) => delete places[key]);
      sessionStorage.setItem(PLACES, JSON.stringify(places));
    } catch (error) { /* private mode: the page opens at the top */ }
  };
  const backTo = (url) => { try { sessionStorage.setItem(BACK_TO, url.pathname + url.search); } catch (error) { /* top */ } };
  const placeOnBack = () => {  // the place to open this page at when ‹ brought it, else null
    try {
      if (sessionStorage.getItem(BACK_TO) !== here()) return null;
      sessionStorage.removeItem(BACK_TO);
      const top = JSON.parse(sessionStorage.getItem(PLACES) || "{}")[here()];
      return typeof top === "number" ? top : null;
    } catch (error) { return null; }
  };
  const keepScroll = () => {
    notePlace();
    try { history.replaceState({ ...(history.state || {}), lightningScroll: scrolled }, ""); } catch (error) { /* full */ }
  };

  const swap = async (url, { push = true, scroll = 0 } = {}) => {
    pending?.abort();
    const ask = new AbortController();
    pending = ask;
    const busy = document.querySelector("main.phone-content");
    busy?.setAttribute("aria-busy", "true");
    const head = early && early.href === url && Date.now() - early.at < 3000 ? early.response : null;
    early = null;
    let doc;
    let address;
    let nonce = "";
    try {
      const response = await (head || fetch(url, { signal: ask.signal, credentials: "same-origin" }));
      if (!response.ok || !(response.headers.get("content-type") || "").includes("text/html")) throw new Error("not a page");
      address = new URL(response.url || url, location.href);
      nonce = nonceOf(response);
      doc = new DOMParser().parseFromString(await response.text(), "text/html");
    } catch (error) {
      if (ask.signal.aborted) return;
      busy?.removeAttribute("aria-busy");
      loadWhole(url);
      return;
    }
    if (ask.signal.aborted) return;
    pending = null;
    const parts = REGIONS.map((selector) => [document.querySelector(selector), doc.querySelector(selector)]);
    const watching = doc.querySelector("#busy-toast[data-watch]");
    frame ||= frameKey(document);
    const run = parts.every(([now, next]) => now && next) ? scriptsOf(parts, nonce) : null;
    if (frameKey(doc) !== frame || !run || watching
        || parts.some(([, next]) => next.matches(LOADS_WHOLE) || next.querySelector(LOADS_WHOLE))) {
      busy?.removeAttribute("aria-busy");
      loadWhole(address.href);
      return;
    }
    if (push) {
      keepScroll();
      history.pushState({ lightningSwap: true, lightningDepth: typeof push === "number" ? push : depth() + 1 }, "", address.href);
    } else if (address.pathname + address.search !== here()) {
      history.replaceState(history.state, "", address.href);
    }
    shown = here();
    document.title = doc.title;  // the html element and its classes (hidden amounts, theme) stay as they are
    document.body.className = doc.body.className; // V2: the page names its own sky, and whether it is a main page
    document.body.dataset.baseCurrency = doc.body.dataset.baseCurrency || document.body.dataset.baseCurrency || "";
    for (const [now, next] of parts) now.replaceWith(document.adoptNode(next));
    const main = document.querySelector("main.phone-content");
    run.forEach(runAgain);
    document.dispatchEvent(new CustomEvent("lightning:page", { detail: { root: main } }));
    pageUrl = here();
    scroll = placeOnBack() ?? scroll;
    window.scrollTo({ top: scroll, behavior: "instant" });
    scrolled = scroll;
    if (!main.hasAttribute("tabindex")) main.setAttribute("tabindex", "-1");
    main.focus({ preventScroll: true });
  };

  // Our own content only: never a link inside a sheet, a dialog or the search bar.
  const inFrame = (node) => node.closest?.(REGIONS.join(", ")) && !node.closest("dialog");

  document.addEventListener("click", (event) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = event.target.closest?.("a[href]");
    if (!link || !inFrame(link) || link.target || link.hasAttribute("download") || link.matches("[data-popup-open], [data-no-swap]")) return;
    const url = new URL(link.href, location.href);
    if (!canSwap(url) || (sameDocument(url) && url.hash)) return;
    event.preventDefault();
    if (link.closest(".phone-tabbar")) {   // a slot: its own top, its stack cleared (3AY4)
      const target = slotOf(url.pathname);
      const above = depth() - (target === chosenSlot() ? floor(target) : 0);
      if (target !== chosenSlot() && target !== "home") after = url.href;
      if (above > 0) { history.go(-above); return; }
      if (after) { const next = after; after = null; swap(next, { push: floor(target) }); return; }
      if (sameDocument(url)) return;
      swap(url.href, { push: floor(target) });
      return;
    }
    if (link.matches(".phone-back")) backTo(url);
    swap(url.href);
  });

  // A tab is asked for as the finger lands (about 100 ms before the tap ends); the tab bar never scrolls, so a touch
  // there is a tap. In place of a <link rel=prefetch>, which a no-store page cannot use.
  document.addEventListener("pointerdown", (event) => {
    const link = event.target.closest?.(".phone-tabbar a[href]:not([data-popup-open])");
    if (!link || event.button !== 0) return;
    const url = new URL(link.href, location.href);
    if (!canSwap(url)) return;
    early = { href: url.href, at: Date.now(), response: fetch(url.href, { credentials: "same-origin" }) };
    early.response.catch(() => {});
  }, { passive: true });

  // GET forms in the content (the month stepper, the period sheet, search and filters) are navigation too.
  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (event.defaultPrevented || !(form instanceof HTMLFormElement) || !inFrame(form) || form.target
        || (form.getAttribute("method") || "get").toLowerCase() !== "get" || form.matches("[data-no-swap]")) return;
    const submitter = event.submitter;
    const url = new URL(submitter?.getAttribute("formaction") || form.getAttribute("action") || location.href, location.href);
    if (!canSwap(url)) return;
    const data = new FormData(form);
    if (submitter?.name) data.append(submitter.name, submitter.value);
    url.search = new URLSearchParams([...data].filter(([, value]) => typeof value === "string")).toString();
    event.preventDefault();
    swap(url.href);
  });

  // Back and forward (the phone's back gesture too) return to a swapped page by swapping again. A sheet's own
  // history entries are app.js's: when the address is still the page on screen, there is nothing to do here.
  window.addEventListener("popstate", (event) => {
    if (after && depth() === 0) {   // back on Home's entry on the way to another slot: open its top above it
      const next = after;
      after = null;
      swap(next, { push: 1 });
      return;
    }
    if (here() === shown || event.state?.lightningPopup) return;
    swap(location.href, { push: false, scroll: event.state?.lightningScroll || 0 });
  });
  if ("scrollRestoration" in history) history.scrollRestoration = "manual";
  // Leaving the app's page for good (a full load) keeps the place to come back to.
  window.addEventListener("pagehide", keepScroll);
  const back = placeOnBack() ?? history.state?.lightningScroll;
  if (back) requestAnimationFrame(() => { window.scrollTo({ top: back, behavior: "instant" }); scrolled = back; });
})();
