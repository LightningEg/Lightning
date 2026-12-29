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
  // Forms with nothing typed to lose: they save as you go, only ask, or hold the ticks of a selection.
  const SAVES_ITSELF = "[data-autosave-form], [data-autosave-existing], [data-reserve-autosave], [data-live], #phone-bulk";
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

  // Each slot keeps its own stack (3AY4, r25 › Cross-cutting 5). History holds Home, then the chosen slot's pages: a tab
  // goes back to Home's entry first, which drops the pages above it, and opens its own page from there. So Back walks
  // the slot, then Home, then leaves the app (MainActivity.goBack). Where Home's entry is comes from the browser's own
  // list (the Navigation API), never from a count kept here: a saved form, a page that loads whole, a shared SMS and a
  // reminder each add an entry that no count sees, and a tab then landed on an earlier page, as Back does.
  const isHome = (path) => path === "/" || path === "/home";
  const homeEntry = () => {   // Home's entry since the profile opened, or the first page when the app opened elsewhere
    const all = window.navigation.entries();
    let first = window.navigation.currentEntry;
    let home = null;
    for (let at = first.index; at >= 0; at -= 1) {
      const path = new URL(all[at].url || location.href).pathname;
      if (ELSEWHERE.test(path)) break;   // the profile gate: never back past it
      first = all[at];
      if (isHome(path)) home = first;
    }
    return home || first;
  };
  const TAB = "lightning-tab";   // the tab to open once Home's entry is reached; kept across a full load on the way
  const tabWaiting = () => {
    try {
      const { href, at } = JSON.parse(sessionStorage.getItem(TAB) || "{}");
      sessionStorage.removeItem(TAB);
      return href && Date.now() - at < 10000 ? new URL(href, location.href) : null;
    } catch (error) { return null; }
  };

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

  // A control changes the page you are on (Last month | Your usual, a filter, a month, Edit): the page stays where it is.
  // A row, a heading or "3 more" opens another page even when only its query differs, and so do another page of a list
  // and another Settings section: those start at the top, as any new page does.
  const OPENS = ".phone-back, .phone-row, .rv-row, .rv-other, .rv-h-text, .rv-pill, .plan-tab";
  const OPENS_BY = ["page", "section"];
  const OPENS_HERE = ["all", "edit"];   // the rest of a list, or a field to change, under the finger
  const staysOn = (url, node) => {
    if (node.closest(".pocket-tabs")) return true;   // each pocket of a broker has its own address
    if (url.pathname !== location.pathname) return false;
    const now = new URLSearchParams(location.search);
    if (OPENS_BY.some((name) => (now.get(name) || "") !== (url.searchParams.get(name) || ""))) return false;
    if (OPENS_HERE.some((name) => (now.get(name) || "") !== (url.searchParams.get(name) || ""))) return true;
    return !node.matches(OPENS) || Boolean(node.closest("[role=dialog]"));   // a period in its sheet is a row, and a control
  };

  const swap = async (url, { push = true, scroll = 0, keep = true, stay = false } = {}) => {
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
      if (stay) window.lightningRememberPlace?.();   // app.js opens the same address where it was
      loadWhole(address.href);
      return;
    }
    if (stay) scroll = scrolled;   // now, not at the tap: the finger may have scrolled on while the page came
    if (push) {
      if (keep) keepScroll();
      history.pushState({ lightningSwap: true }, "", address.href);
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

  // On Home's entry: open the tab's page there. `drawn` is false when the address is Home's but the old page still shows.
  const landTab = (url, drawn) => {
    if (isHome(url.pathname)) {
      if (drawn && sameDocument(url)) window.scrollTo({ top: 0, behavior: "instant" });
      else swap(url.href, { push: false });
      return;
    }
    if (!isHome(location.pathname)) history.replaceState({}, "", "/");   // opened elsewhere: Back still leads Home
    swap(url.href, { keep: drawn && isHome(shown.split("?")[0]) });
  };
  const openTab = (url) => {
    if (!window.navigation?.entries || !window.navigation.currentEntry) { swap(url.href); return; }   // an old WebView
    const home = homeEntry();
    const above = window.navigation.currentEntry.index - home.index;
    if (above <= 1 && sameDocument(url)) { window.scrollTo({ top: 0, behavior: "instant" }); return; }
    if (!above) { landTab(url, true); return; }
    try { sessionStorage.setItem(TAB, JSON.stringify({ href: url.href, at: Date.now() })); } catch (error) { swap(url.href); return; }
    notePlace();
    const going = window.navigation.traverseTo(home.key);
    going.committed.catch(() => {});
    going.finished.catch(() => {});
  };

  // What was typed in a form of the page and not saved: a tab asks before it drops it, as a sheet does (popup.js). Each
  // form's data is noted at the first touch, so what scripts fill in as the page opens is not a change.
  const asOpened = new WeakMap();
  const typedForms = () => [...document.querySelectorAll("main.phone-content form")].filter((form) =>
    (form.getAttribute("method") || "get").toLowerCase() === "post" && !form.matches(SAVES_ITSELF));
  const dataOf = (form) => new URLSearchParams([...new FormData(form)].filter(([, value]) => typeof value === "string" || value.name)
    .map(([name, value]) => [name, typeof value === "string" ? value : value.name])).toString();
  ["pointerdown", "focusin", "beforeinput"].forEach((type) => document.addEventListener(type, (event) => {
    if (!event.target.closest?.("main.phone-content")) return;
    typedForms().forEach((form) => { if (!asOpened.has(form)) asOpened.set(form, dataOf(form)); });
  }, { capture: true, passive: true }));
  const unsaved = () => typedForms().some((form) => asOpened.has(form) && asOpened.get(form) !== dataOf(form));

  // Our own content only: never a link inside a sheet, a dialog or the search bar.
  const inFrame = (node) => node.closest?.(REGIONS.join(", ")) && !node.closest("dialog");

  document.addEventListener("click", (event) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = event.target.closest?.("a[href]");
    if (!link || !inFrame(link) || link.target || link.hasAttribute("download") || link.matches("[data-popup-open], [data-no-swap]")) return;
    const url = new URL(link.href, location.href);
    if (sameDocument(url) && url.hash && link.getAttribute("aria-current") === "true") { event.preventDefault(); return; }   // already chosen
    if (!canSwap(url) || (sameDocument(url) && url.hash)) return;
    event.preventDefault();
    if (link.closest(".phone-tabbar")) {   // a slot: its own top, its stack cleared (3AY4)
      if (!unsaved()) { openTab(url); return; }
      window.ask({ title: "Discard your changes?", message: "What you typed in this form has not been saved.",
        ok: "Discard", cancel: "Keep editing", tone: "warn" }).then((yes) => { if (yes) openTab(url); });
      return;
    }
    if (link.matches(".phone-back")) backTo(url);
    swap(url.href, { stay: staysOn(url, link) });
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
    swap(url.href, { stay: staysOn(url, form) });
  });

  // Back and forward (the phone's back gesture too) return to a swapped page by swapping again. A sheet's own
  // history entries are app.js's: when the address is still the page on screen, there is nothing to do here.
  window.addEventListener("popstate", (event) => {
    const tab = tabWaiting();
    if (tab) { landTab(tab, false); return; }
    if (here() === shown || event.state?.lightningPopup) return;
    swap(location.href, { push: false, scroll: event.state?.lightningScroll || 0 });
  });
  if ("scrollRestoration" in history) history.scrollRestoration = "manual";
  // Leaving the app's page for good (a full load) keeps the place to come back to.
  window.addEventListener("pagehide", keepScroll);
  const back = placeOnBack() ?? history.state?.lightningScroll;
  if (back) requestAnimationFrame(() => { window.scrollTo({ top: back, behavior: "instant" }); scrolled = back; });
  // Home's entry was another document: the tab opens now that it has loaded.
  const openWaiting = () => { const tab = tabWaiting(); if (tab) landTab(tab, true); };
  openWaiting();
  window.addEventListener("pageshow", (event) => { if (event.persisted) openWaiting(); });
})();
