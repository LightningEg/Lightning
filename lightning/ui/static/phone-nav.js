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
  const ELSEWHERE = /^\/(static|exports|samples|profiles|settings\/backup\/latest)(\/|$)/;

  const frameKey = (doc) => [
    doc.documentElement.lang, doc.documentElement.dir,
    ...[...doc.querySelectorAll("head link[rel=stylesheet], head script[src], body > script[src]")]
      .map((node) => node.getAttribute("href") || node.getAttribute("src")),
    ...["lightning-theme", "lightning-owned", "lightning-follow-night", "lightning-session"]
      .map((name) => doc.querySelector(`meta[name="${name}"]`)?.content || ""),
  ].join("|");
  let frame = "";  // taken on first use: while this script runs, the scripts after it are not parsed yet
  const here = () => location.pathname + location.search;
  const now = () => performance.now();
  // Other scripts tidy the address of the page on screen (a message said once leaves it, a search as you type enters it): what
  // is shown goes with it. While another page is coming the entry is that page's, and is left alone.
  const replaceState = history.replaceState;
  const put = (state, title, address) => replaceState.call(history, state, title, address);
  history.replaceState = (state, title, address) => {
    if (state?.lightningPopup) { put(state, title, address); return; }
    if (here() !== shown) return;
    put(state, title, address);
    shown = here();
  };
  let shown = here();  // the address whose content is on screen now; history's (here()) runs ahead of it while a page comes
  let pending = null;  // the page on its way: { href, pushed, abort }; a newer tap, or Back, cancels it
  let early = null;    // a tab's page asked for when the finger lands, before it lifts
  let walking = 0;     // since when history is on its way to an entry this script asked for (walk)
  let leaving = 0;     // since when a whole page is loading over this one
  let drawn = 0;       // how many pages were drawn here: a press that began on another one is not for this one
  let landed = 0;      // when Back last brought a page
  let loading = "";    // that whole page: "tap", asked for by a tap here, which a newer tap or Back drops; "walk", an entry of history
  let old = -1;        // the page on screen (`drawn`) is from before a save, for another one was coming when it was answered
  const dropLoad = () => {
    if (loading !== "tap") return false;
    loading = "";
    if (now() - leaving > 5000) return false;
    leaving = walking = 0;
    if (!sending) window.stop();   // not a save's answer
    return true;
  };
  // The newest tap is the one that counts: whatever was on its way is dropped. True when that page has its entry already.
  const stop = () => {
    const had = pending;
    pending = null;
    had?.abort();
    if (had?.behind) old = drawn;   // its newer answer never comes: asked for again if the page stays after all (settle)
    window.lightningPopupCancel?.();   // a sheet still on its way belonged to the page being left
    document.querySelector("main.phone-content")?.removeAttribute("aria-busy");
    return Boolean(had?.pushed);
  };

  // Pages seen or fetched ahead, as the server sent them, by address. A kept page is drawn at the tap and asked for again
  // behind it: when the answer differs it takes its place. Any request that may save empties them, and so does an answer
  // whose X-Lightning-Records says the records moved (a bank message saved by a page, a journal received), so a figure from
  // before a save is not drawn; they live in this document's memory only.
  const KEEPS = 16;
  const REMEMBERS = /^\/(overview|birdview\/expenses(\/detail)?|investments(\/(holdings|changed))?)$/;   // web.PERIOD_PAGES on the phone
  const SAVES_NOTHING = /^\/(__activity|add\/preview)$/;
  const kept = new Map();
  let saves = 0;       // an answer asked for before a save is not kept after it
  let records = "";    // the newest state of the records an answer came from: "<opened>:<changes>"
  let ahead = null;    // the tab's page being fetched ahead of its tap
  const forget = () => { saves += 1; kept.clear(); ahead?.ask.abort(); ahead = null; };
  const older = (mark) => {   // an answer from before the newest one: true, or false and the pages kept before it are dropped
    if (!mark || mark === records) return false;
    const [opened, at] = mark.split(":"), [last, newest] = records.split(":");
    if (opened === last && Number(at) < Number(newest)) return true;
    records = mark;
    kept.clear();
    return false;
  };
  const marked = (response) => response.headers.get("x-lightning-records") || "";
  // A picked period is remembered by the server and changes where a tab leads (web.remembered_period). `period`: the one its
  // last answer was for. Another one: every page kept or asked for without a period of its own may be of the old one.
  const periodOf = (url) => (REMEMBERS.test(url.pathname) ? ["period", "month", "date_from", "date_to"]
    .map((name) => url.searchParams.get(name) || "").join("|").replace(/^\|+$/, "") : "");
  let period = periodOf(new URL(location.href));
  const remember = (response, init) => {
    const now = periodOf(new URL(response.url)), signal = init?.signal;
    if (!now || now === period || init?.headers?.["X-Lightning-Popup"]) return;   // a sheet's period is its own
    period = now;
    for (const key of [...kept.keys()]) if (!periodOf(new URL(key, location.origin))) { kept.delete(key); tried.delete(key); }
    if (ahead && ahead.ask.signal !== signal) { tried.clear(); ahead.ask.abort(); ahead = null; }
    if (early && early.ask.signal !== signal) { early.ask.abort(); early = null; }
  };
  const keep = (href, response, text, since) => {
    if (since !== saves || older(marked(response)) || !response.ok || response.headers.get("content-disposition")
        || !/<main class="main phone-content/.test(text) || /[?&](msg|undo|error)=/.test(response.url)
        || text.includes("data-watch=") || text.includes("data-quiet-note")) return;
    const url = new URL(href, location.href), to = new URL(response.url);
    kept.delete(url.pathname + url.search);
    kept.set(url.pathname + url.search, { text, address: to.pathname + to.search, nonce: nonceOf(response) });
    if (kept.size > KEEPS) kept.delete(kept.keys().next().value);
  };
  const bare = (text) => text.replace(/ (nonce|name="submission" value)="[^"]*"/g, "");   // each answer has its own of these
  const plainFetch = window.fetch;
  window.fetch = (input, init) => {
    const method = (init?.method || input?.method || "GET").toUpperCase();
    const url = new URL(input?.url || input, location.href);
    const answer = plainFetch(input, init).then((response) => { older(marked(response)); remember(response, init); return response; });
    if (method === "GET" || method === "HEAD" || SAVES_NOTHING.test(url.pathname)) return answer;
    forget();
    return answer.finally(() => { forget(); fetchAhead(); });
  };
  const QUIET = { "X-Lightning-Quiet": "1" };   // no "Working…" note for what nobody waits for (app.js)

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
      if (!isHome(path)) continue;
      home = first;
      if (home.sameDocument) break;      // the nearest one still open here: an older one would load whole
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

  const onScreen = (url) => url.pathname + url.search === shown;
  const canSwap = (url) => url.origin === location.origin && !ELSEWHERE.test(url.pathname);
  // The entry is the page's own already: the load takes its place. Its address is put back first, for a link to a part of
  // a page (#) would otherwise only scroll.
  const loadWhole = (url) => {
    leaving = now();
    loading = "tap";
    put(history.state, "", shown);
    window.location.replace(url);
  };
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
  const notePlace = (address = shown, top = scrolled) => {
    try {
      const places = JSON.parse(sessionStorage.getItem(PLACES) || "{}");
      delete places[address];
      places[address] = top;
      const keys = Object.keys(places);
      keys.slice(0, Math.max(0, keys.length - 20)).forEach((key) => delete places[key]);
      sessionStorage.setItem(PLACES, JSON.stringify(places));
    } catch (error) { /* private mode: the page opens at the top */ }
  };
  const backTo = (url) => { try { sessionStorage.setItem(BACK_TO, url.pathname + url.search); } catch (error) { /* top */ } };
  const placeOnBack = () => {  // the place to open this page at when ‹ brought it, else null
    try {
      if (sessionStorage.getItem(BACK_TO) !== shown) return null;
      sessionStorage.removeItem(BACK_TO);
      const top = JSON.parse(sessionStorage.getItem(PLACES) || "{}")[shown];
      return typeof top === "number" ? top : null;
    } catch (error) { return null; }
  };
  const keepScroll = () => {
    notePlace();
    if (here() !== shown) return;   // this entry is another page's, still on its way
    try { put({ ...(history.state || {}), lightningScroll: scrolled }, ""); } catch (error) { /* full */ }
  };

  // A control changes the page you are on (Last month | Your usual, a filter, a month, Edit): the page stays where it is.
  // A row, a heading or "3 more" opens another page even when only its query differs, and so do another page of a list
  // and another Settings section: those start at the top, as any new page does.
  const OPENS = ".phone-back, .phone-row, .rv-row, .rv-other, .rv-h-text, .rv-pill, .plan-tab";
  const OPENS_BY = ["page", "section"];
  const OPENS_HERE = ["all", "edit"];   // the rest of a list, or a field to change, under the finger
  const staysOn = (url, node) => {
    if (node.closest(".pocket-tabs")) return true;   // each pocket of a broker has its own address
    const page = new URL(shown, location.origin);
    if (url.pathname !== page.pathname) return false;
    const now = page.searchParams;
    if (OPENS_BY.some((name) => (now.get(name) || "") !== (url.searchParams.get(name) || ""))) return false;
    if (OPENS_HERE.some((name) => (now.get(name) || "") !== (url.searchParams.get(name) || ""))) return true;
    return !node.matches(OPENS) || Boolean(node.closest("[role=dialog]"));   // a period in its sheet is a row, and a control
  };

  const said = (address) => {   // without its message, or two: Undo comes back to a page that had said one already
    const [path, query = ""] = address.split("?");
    const rest = query.split("&").filter((part) => part && !part.startsWith("msg="));
    return rest.length ? `${path}?${rest.join("&")}` : path;
  };
  // What the frame outside the three parts shows on a full load: prices being fetched, and what came of it.
  const outside = (doc) => {
    const watch = doc.querySelector("#busy-toast[data-watch]");
    if (watch) window.lightningWatch?.(watch.dataset.watch, watch.dataset.watchLabel);
    doc.querySelectorAll("body > [data-quiet-note], body > dialog.quiet-sheet").forEach((node) => {
      if (node.id) document.getElementById(node.id)?.remove();
      document.body.append(document.adoptNode(node));
    });
  };
  let carried = null;
  const carry = (text) => {   // a save was answered while another page was coming: that one says it, and this one is out of date
    old = drawn;
    const flash = text && new DOMParser().parseFromString(text, "text/html").querySelector("main.phone-content > .phone-flash:not([hidden])");
    if (flash) carried = document.adoptNode(flash);
  };
  // Draws a page the server sent over the one on screen: false when it must load whole. `sections`: the same page again
  // after a save, so what was open stays open.
  const draw = (text, address, nonce, { scroll = 0, stay = false, sections = false } = {}) => {
    const doc = new DOMParser().parseFromString(text, "text/html");
    const parts = REGIONS.map((selector) => [document.querySelector(selector), doc.querySelector(selector)]);
    frame ||= frameKey(document);
    const run = parts.every(([old, next]) => old && next) ? scriptsOf(parts, nonce) : null;
    if (!run || frameKey(doc) !== frame || parts.some(([, next]) => next.matches(LOADS_WHOLE) || next.querySelector(LOADS_WHOLE))) return false;
    // Focus leaves first, while nothing else has changed: replacing the focused node makes the browser style and lay out the
    // whole new page twice. Not from a field, which saves as it is left.
    const focus = document.activeElement;
    if (parts.some(([old]) => old.contains(focus)) && !focus.matches("input, select, textarea, [contenteditable]")) focus.blur();
    const putBack = sections ? window.lightningSections?.() : null;
    address = said(address);   // the message is on the page: the address is the page's own
    if (stay) scroll = scrolled;   // now, not at the tap: the finger may have scrolled on while the page came
    if (here() !== address && !history.state?.lightningPopup) put(history.state, "", address);
    shown = address;   // not here(): a sheet may have opened over the page meanwhile
    drawn += 1;
    document.title = doc.title;  // the html element and its classes (hidden amounts, theme) stay as they are
    document.body.className = doc.body.className; // V2: the page names its own sky, and whether it is a main page
    document.body.dataset.baseCurrency = doc.body.dataset.baseCurrency || document.body.dataset.baseCurrency || "";
    for (const [old, next] of parts) old.replaceWith(document.adoptNode(next));
    const main = document.querySelector("main.phone-content");
    putBack?.();
    if (carried) {   // what a save said, when another page was asked for before its answer came
      const place = main.querySelector(".phone-flash"), back = carried.querySelector("[name=back]");
      if (back) back.value = address;
      if (place) place.replaceWith(carried); else main.prepend(carried);
      carried = null;
    }
    outside(doc);
    run.forEach(runAgain);
    document.dispatchEvent(new CustomEvent("lightning:page", { detail: { root: main } }));
    scroll = placeOnBack() ?? scroll;
    window.scrollTo({ top: scroll, behavior: "instant" });
    scrolled = scroll;
    if (!document.querySelector("dialog[open]")) {
      if (!main.hasAttribute("tabindex")) main.setAttribute("tabindex", "-1");
      main.focus({ preventScroll: true });
    }
    fetchAhead();
    return true;
  };

  // Behind a page drawn from memory: its answer, drawn when it differs. At once, or, when the screen has been touched since,
  // as soon as nobody is touching it, nothing is open over it and nothing is typed in it: never dropped while the page stays.
  let touches = 0, pressed = false, moved = 0;
  document.addEventListener("pointerdown", () => { touches += 1; pressed = true; moved = now(); }, { capture: true, passive: true });
  ["pointerup", "pointercancel"].forEach((name) => document.addEventListener(name, () => { pressed = false; moved = now(); }, { capture: true, passive: true }));
  window.addEventListener("scroll", () => { moved = now(); }, { passive: true });
  const atRest = () => !pressed && now() - moved > 600 && !unsaved() && !document.activeElement?.matches("input, select, textarea");
  const covered = () => document.hidden || sending || document.querySelector("dialog[open], .phone-sheet-row[open], .phone-period-sheet[open]");
  const correct = (text, response, before, since, still) => {
    const fresh = () => new DOMParser().parseFromString(text, "text/html");
    if (drawn !== before) {   // the page was left: only what the server says once is not lost with it
      outside(fresh());
      document.dispatchEvent(new CustomEvent("lightning:notes"));
      return;
    }
    if (pending || onTheWay() || covered() || (touches !== still && !atRest())) {
      setTimeout(() => correct(text, response, before, since, still), 300);
      return;
    }
    if (since !== saves) { refresh(); return; }   // saved meanwhile: as it is now
    const to = new URL(response.url);
    if (draw(text, to.pathname + to.search, nonceOf(response), { stay: true, sections: true })) return;
    window.lightningRememberPlace?.();   // it cannot be drawn here any more: whole, where it was
    loadWhole(to.href);
  };
  // Asked for before it is wanted; whoever wants it then reads the same answer.
  const asked = (href, ask, headers = {}) => {
    const response = fetch(href, { signal: ask.signal, credentials: "same-origin", headers }), text = response.then((answer) => answer.text());
    text.catch(() => {});
    return { response, text };
  };
  const freshen = (href, had, head) => {
    const ask = head?.ask || new AbortController();
    const mine = pending = { href, pushed: false, behind: true, abort: () => ask.abort() };
    const since = head?.since ?? saves, before = drawn, still = touches;
    (async () => {
      try {
        const response = await (head?.response || fetch(href, { signal: ask.signal, credentials: "same-origin", headers: QUIET }));
        const text = await (head ? head.text : response.text());
        keep(href, response, text, since);
        if (pending === mine) pending = null;
        if (drawn === before && ELSEWHERE.test(new URL(response.url).pathname)) { forget(); loadWhole(response.url); return; }   // locked
        if (response.ok && bare(text) !== bare(had.text)) correct(text, response, before, since, still);
      } catch (error) { if (pending === mine) pending = null; }
    })();
  };

  // Back to a page that only loads whole: at the place it was left, which the new document does not find in its entry.
  const wholeAgain = (href, scroll) => {
    const url = new URL(href, location.href);
    if (scroll) { notePlace(url.pathname + url.search, scroll); backTo(url); }
    loadWhole(url.href);
  };

  // The address changes at the tap and the page follows, so Back always leaves the page you asked for, even before it is
  // here. `replace`: in place of the entry on top. Neither: the entry is already the page's own (Back, forward).
  // `sent`: the page is here already, as { text, address, nonce }.
  const swap = async (href, { push = true, replace = false, scroll = 0, keep: place = true, stay = false, sent = null } = {}) => {
    if (pending?.href === href && !pending.behind && !sent) return;   // a second tap on the same thing: its page is already coming
    if (loading === "walk" && onTheWay() && !sent) {   // no way to stop that load: this page opens from there, as a tab does
      try { sessionStorage.setItem(TAB, JSON.stringify({ href, at: Date.now() })); return; } catch (error) { /* private mode */ }
    }
    if (dropLoad()) { early = null; tabWaiting(); }
    const taken = stop();                 // the entry of a page that never came is this one's now
    const moved = push || replace;
    if (replace || (push && taken)) {
      notePlace();
      put({ lightningSwap: true }, "", href);
    } else if (push) {
      if (place) keepScroll();
      history.pushState({ lightningSwap: true }, "", href);
    }
    let head = early?.href === href && now() - early.at < 3000 ? early : null;
    if (!head) early?.ask.abort();
    early = null;
    if (!head && ahead?.href === href) { head = ahead; ahead = null; }   // its page was being fetched ahead: the same request
    const url = new URL(href, location.href);
    // A page for another period than the remembered one waits for its answer, which is what makes the server remember it.
    const had = sent || (periodOf(url) && periodOf(url) !== period ? null : kept.get(url.pathname + url.search));
    if (had) {
      if (draw(had.text, had.address, had.nonce, { scroll, stay, sections: Boolean(sent) && stay })) { if (!sent) freshen(href, had, head); return; }
      head?.ask.abort();
      wholeAgain(sent?.whole || href, scroll);
      return;
    }
    const ask = new AbortController();
    const mine = pending = { href, pushed: moved, abort: () => { ask.abort(); head?.ask.abort(); } };
    const since = head?.since ?? saves;
    document.querySelector("main.phone-content")?.setAttribute("aria-busy", "true");
    let to, text, nonce, late;
    try {
      const response = await (head?.response || fetch(href, { signal: ask.signal, credentials: "same-origin" }));
      if (!response.ok || !(response.headers.get("content-type") || "").includes("text/html")) throw new Error("not a page");
      to = new URL(response.url || href, location.href);
      nonce = nonceOf(response);
      text = await (head ? head.text : response.text());
      late = older(marked(response));
      keep(href, response, text, since);
      if (pending !== mine) return;
    } catch (error) {
      if (pending !== mine) return;
      stop();
      wholeAgain(href, scroll);
      return;
    }
    pending = null;
    if (draw(text, to.pathname + to.search, nonce, { scroll, stay })) {
      if (late || since !== saves) freshen(href, { text });   // answered before something was saved
      return;
    }
    if (stay) window.lightningRememberPlace?.();   // app.js opens the same address where it was
    wholeAgain(to.href, scroll);
  };

  // The other tabs' pages are fetched while nobody touches the screen, one at a time, so the first tap on a tab after the app
  // opens or after a save is as quick as the next ones. A finger on the screen, a sheet or a page on its way comes first.
  let aheadSoon = 0;
  const fetchAhead = () => { clearTimeout(aheadSoon); aheadSoon = setTimeout(nextAhead, 700); };
  const nextAhead = async () => {
    if (ahead || pending || onTheWay() || (leaving && now() - leaving < 5000) || document.hidden || document.querySelector("dialog[open]")) return;
    const next = [...document.querySelectorAll(".phone-tabbar a.phone-tab:not([data-popup-open])")]
      .map((tab) => new URL(tab.getAttribute("href"), location.origin))
      .find((url) => canSwap(url) && !onScreen(url) && !kept.has(url.pathname + url.search) && !tried.has(url.pathname + url.search));
    if (!next) return;
    const since = saves, ask = new AbortController();
    if (since !== triedSince) { tried.clear(); triedSince = since; }
    tried.add(next.pathname + next.search);   // once, whatever comes of it, until the next save
    const mine = ahead = { href: next.href, since, ask, ...asked(next.href, ask, { ...QUIET, "X-Lightning-Ahead": "1" }) };
    try {
      const response = await mine.response, text = await mine.text;
      if (ahead !== mine) return;   // a tap took it over
      keep(next.href, response, text, since);
    } catch (error) { /* the finger came first, or the server is away */ }
    if (ahead === mine) { ahead = null; fetchAhead(); }
  };
  const tried = new Set();
  let triedSince = 0;
  document.addEventListener("pointerdown", () => clearTimeout(aheadSoon), { capture: true, passive: true });
  ["pointerup", "pointercancel"].forEach((name) => document.addEventListener(name, fetchAhead, { capture: true, passive: true }));
  // Behind, the profile may lock and the day may change: nothing kept is drawn when the app comes back.
  document.addEventListener("visibilitychange", () => { if (document.hidden) forget(); else fetchAhead(); });

  // The tapped slot is the chosen one at once; its page brings the same mark. Back before that page came puts it back.
  const light = (path) => document.querySelectorAll(".phone-tabbar a.phone-tab").forEach((tab) => {
    const on = tab.getAttribute("href") === path;
    tab.classList.toggle("is-chosen", on);
    if (on) tab.setAttribute("aria-current", "page"); else tab.removeAttribute("aria-current");
  });
  let slot = "";   // the slot of the page on screen, while another one is lit
  const lightTapped = (url) => {
    slot ||= document.querySelector(".phone-tab.is-chosen")?.getAttribute("href") || "none";
    light(url.pathname);
  };
  document.addEventListener("lightning:page", () => { slot = ""; });
  const settle = () => {   // the page asked for is no longer wanted: the one on screen stays, with its own slot lit
    dropLoad();
    if (pending?.behind) window.lightningPopupCancel?.();   // its own newer answer is still wanted
    else stop();
    if (old === drawn && !unsaved()) setTimeout(() => refresh());
    if (slot) light(slot);
    slot = "";
  };
  // Its page is on this entry: go to its top, or bring it back when another one is still on screen.
  const top = (url) => {
    if (onScreen(url)) { settle(); window.scrollTo({ top: 0, behavior: "instant" }); }
    else swap(url.href, { push: false });
  };

  // To an entry already in the stack; popstate brings its page. A tap meanwhile waits for it (openTab).
  const walk = (entry, missed = () => {}) => {
    if (dropLoad()) early = null;
    stop();
    walking = now();
    if (!entry.sameDocument) { leaving = now(); loading = "walk"; }   // another document: it loads whole, and this page is only being left
    notePlace();
    const going = window.navigation.traverseTo(entry.key);
    going.committed.catch(() => {});
    going.finished.catch(() => { if (entry.sameDocument) { walking = 0; missed(); } });
  };
  const onTheWay = () => walking && now() - walking < 3000;

  // On Home's entry: open the tab's page from there.
  const landTab = (url) => {
    if (isHome(url.pathname)) { top(url); return; }
    if (!isHome(location.pathname)) put({}, "", "/");   // opened elsewhere: Back still leads Home
    swap(url.href);
  };
  const openTab = (url) => {
    try { sessionStorage.removeItem(BACK_TO); } catch (error) { /* private mode */ }   // a tab opens at its top, whatever ‹ was on its way to
    lightTapped(url);
    if (!window.navigation?.entries || !window.navigation.currentEntry) { swap(url.href); return; }   // an old WebView
    const home = homeEntry();
    const above = window.navigation.currentEntry.index - home.index;
    if (!onTheWay()) {
      if (above <= 1 && url.pathname + url.search === here()) { top(url); return; }
      if (!above) { landTab(url); return; }
      if (above === 1 && !isHome(url.pathname) && isHome(new URL(home.url || location.href).pathname)) {
        swap(url.href, { replace: true });   // from one slot's top to another's: Home stays under it, nothing to walk
        return;
      }
    }
    arriving = null;
    try { sessionStorage.setItem(TAB, JSON.stringify({ href: url.href, at: Date.now() })); } catch (error) { swap(url.href); return; }
    if (onTheWay()) { stop(); return; }   // the tab tapped last is the one that opens once it is there
    walk(home, () => { const tab = tabWaiting(); if (tab) swap(tab.href); });
  };

  // The nearest page under this one with this address, still open here: ‹ and a saved form go back to it, where a second
  // copy above it would make Back walk through the page just left. `loose`: whatever month or filter it was left on.
  const plain = (address) => {
    const url = new URL(address, location.origin);
    url.searchParams.delete("msg");
    return (url.pathname === "/home" ? "/" : url.pathname) + url.search;
  };
  const under = (address, loose = false) => {
    const all = window.navigation?.entries?.() || [], wanted = plain(address);
    for (let at = (window.navigation?.currentEntry?.index ?? 0) - 1; at >= 0; at -= 1) {
      const url = new URL(all[at].url || "/", location.origin);
      if (ELSEWHERE.test(url.pathname)) return null;
      const found = plain(url.href);
      if (found === wanted || (loose && !wanted.includes("?") && found.split("?")[0] === wanted)) return all[at].sameDocument ? all[at] : null;
    }
    return null;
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
  const unsaved = () => typedForms().some((form) => !form.dataset.sending && asOpened.has(form) && asOpened.get(form) !== dataOf(form));

  // Typed and not saved: a tab, ‹ and Back ask before they leave it.
  const unlessTyped = (go) => {
    if (!unsaved()) { go(); return; }
    window.ask({ title: "Discard your changes?", message: "What you typed in this form has not been saved.",
      ok: "Discard", cancel: "Keep editing", tone: "warn" }).then((yes) => { if (yes) go(); });
  };

  // Our own content only: never a link inside a sheet, a dialog or the search bar.
  const inFrame = (node) => node.closest?.(REGIONS.join(", ")) && !node.closest("dialog");

  const addressOf = (href) => new URL(href, new URL(shown, location.origin));   // as the page on screen means it
  document.addEventListener("click", (event) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const link = event.target.closest?.("a[href]");
    if (!link || !inFrame(link) || link.target || link.hasAttribute("download") || link.matches("[data-popup-open]")) return;
    const url = addressOf(link.getAttribute("href"));
    if (link.matches("[data-no-swap]")) {   // it loads whole by itself; in the place of a page that was still coming
      if (!canSwap(url)) return;
      event.preventDefault();
      dropLoad();
      if (stop()) { loadWhole(url.href); return; }
      leaving = now();
      loading = "tap";
      window.location.assign(url.href);
      return;
    }
    if (onScreen(url) && url.hash && link.getAttribute("aria-current") === "true") { event.preventDefault(); return; }   // already chosen
    if (!canSwap(url) || (onScreen(url) && url.hash)) return;
    event.preventDefault();
    if (link.closest(".phone-tabbar")) {   // a slot: its own top, its stack cleared (3AY4)
      unlessTyped(() => openTab(url));
      return;
    }
    if (link.matches(".phone-back")) {   // back to the page under this one, or up to it in this one's place
      unlessTyped(() => {
        const entry = under(url.pathname + url.search, true);
        backTo(entry ? new URL(entry.url) : url);
        if (entry) walk(entry); else swap(url.href, { replace: true });
      });
      return;
    }
    swap(url.href, { stay: staysOn(url, link) });
  });

  // A press belongs to the page it began on: when another one was drawn under the finger, the lift does not open what is
  // there now. The tab bar is the same on every page, so a press there still counts.
  let press = null;    // { page, tab, x, y }
  document.addEventListener("pointerdown", (event) => {
    press = event.isPrimary ? { page: drawn, tab: event.target.closest?.(".phone-tabbar a[href]"), x: event.clientX, y: event.clientY } : null;
  }, { capture: true, passive: true });
  document.addEventListener("click", (event) => {
    const from = press;
    press = null;
    if (from && event.isTrusted && from.page !== drawn && event.target.closest?.("main.phone-content, header.phone-appbar")) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  }, true);
  // A thumb that slides a little on a tab, or rests on it, is a tap too: the browser then sends no click.
  document.addEventListener("pointerup", (event) => {
    const from = press;
    if (!from?.tab || event.pointerType !== "touch" || Math.hypot(event.clientX - from.x, event.clientY - from.y) > 24) return;
    const tab = document.elementFromPoint(event.clientX, event.clientY)?.closest?.(".phone-tabbar a[href]");
    if (tab?.getAttribute("href") !== from.tab.getAttribute("href")) return;
    setTimeout(() => { if (press === from) { press = null; tab.isConnected ? tab.click() : openTab(new URL(tab.href)); } }, 60);
  }, { passive: true });
  ["contextmenu", "dragstart"].forEach((type) => document.addEventListener(type, (event) => {
    if (event.target.closest?.(".phone-tabbar")) event.preventDefault();
  }));

  // A tab is asked for as the finger lands (about 100 ms before the tap ends); the tab bar never scrolls, so a touch
  // there is a tap. In place of a <link rel=prefetch>, which a no-store page cannot use.
  document.addEventListener("pointerdown", (event) => {
    const link = event.target.closest?.(".phone-tabbar a[href]:not([data-popup-open])");
    if (!link || event.button !== 0) return;
    const url = new URL(link.href, location.href);
    if (!canSwap(url) || (pending?.href === url.href && !pending.behind) || (onScreen(url) && here() === shown)) return;   // here, or coming
    if ((early?.href === url.href && now() - early.at < 3000) || ahead?.href === url.href) return;
    if (window.navigation?.entries && !homeEntry().sameDocument) return;   // Home loads whole first: this answer would be lost
    early?.ask.abort();
    ahead?.ask.abort();
    ahead = null;
    const ask = new AbortController();
    early = { href: url.href, at: now(), ask, since: saves, ...asked(url.href, ask) };
  }, { passive: true });

  // GET forms in the content (the month stepper, the period sheet, search and filters) are navigation too.
  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (event.defaultPrevented || !(form instanceof HTMLFormElement) || !inFrame(form) || form.target
        || (form.getAttribute("method") || "get").toLowerCase() !== "get" || form.matches("[data-no-swap]")) return;
    const submitter = event.submitter;
    const url = addressOf(submitter?.getAttribute("formaction") || form.getAttribute("action") || shown);
    if (!canSwap(url)) return;
    const data = new FormData(form);
    if (submitter?.name) data.append(submitter.name, submitter.value);
    url.search = new URLSearchParams([...data].filter(([, value]) => typeof value === "string")).toString();
    event.preventDefault();
    swap(url.href, { stay: staysOn(url, form) });
  });

  // Forms that save, in the content, are sent from here and their answer is drawn as any page: a native post loads the whole
  // document again and leaves the form in the stack, so Back opened it once more. On window, after a "Delete?" question or a
  // check that stops the post has had its say. X-Lightning-Stay: an answer that is a page of its own can still be opened
  // whole (web.stay_shown_page).
  let arriving = null;   // the answer to draw on the entry history is walking to
  let sending = 0;       // saves on their way or waiting their turn: one at a time, in the order they were pressed
  let line = Promise.resolve();
  let refused = "";      // what the server would not save, when the answer of a later save is the one drawn
  let undoable = "";     // what Undo offered with the answer before
  const undoOf = (page) => page.querySelector("main .phone-flash form[action$='/history/undo'] [name=group_id]")?.value || "none";
  let done = false;      // something was saved and is not drawn yet
  // Another page than the one on screen was asked for, and is not here yet: it is the one to show, not a save's answer.
  const otherAsked = () => (pending && !pending.behind) || onTheWay() || (here() !== shown && !history.state?.lightningPopup);
  const arrive = (page, typed) => {   // `page` without its text: only where to go
    const sent = page.text ? page : null;
    if (sent && (page.address === shown || page.path === "/__shown")) { page.address = shown; swap(new URL(shown, location.origin).href, { push: false, stay: true, sent: page }); return; }
    if (!sent) { swap(page.whole); return; }
    const entry = under(page.address);
    if (entry) { arriving = sent; walk(entry); return; }
    swap(new URL(page.address, location.origin).href, { push: !typed, replace: typed, sent,
      stay: page.address.split("?")[0] === shown.split("?")[0] });
  };
  window.addEventListener("submit", (event) => {
    const form = event.target, button = event.submitter;
    if (event.defaultPrevented || !(form instanceof HTMLFormElement) || !inFrame(form) || form.target || button?.hasAttribute("formtarget")
        || (button?.getAttribute("formmethod") || form.getAttribute("method") || "get").toLowerCase() !== "post"
        || form.matches("[data-no-swap], [data-native-submit]") || document.querySelector("main.phone-content").matches(`:has(${LOADS_WHOLE})`)
        || (button?.getAttribute("formenctype") || form.getAttribute("enctype") || "") === "multipart/form-data") return;
    const url = addressOf(button?.getAttribute("formaction") || form.getAttribute("action") || shown);
    if (!canSwap(url)) return;
    event.preventDefault();
    if (form.dataset.sending) return;   // the same press twice; another form's waits for this one's answer
    form.dataset.sending = "1";
    sending += 1;
    const body = new URLSearchParams([...new FormData(form, button || undefined)].map(([name, value]) => [name, String(value)]));
    const typed = Boolean(form.querySelector("input:not([type=hidden]), select, textarea"));
    if (button) button.disabled = true;
    const from = drawn;
    const send = async () => {
      let response, text;
      try {
        response = await fetch(url.href, { method: "POST", body, credentials: "same-origin", headers: { "X-Lightning-Stay": "1" } });
        text = await response.text();
      } catch (error) { response = null; }
      sending -= 1;
      delete form.dataset.sending;
      if (button?.isConnected) button.disabled = false;
      if (!response) {   // what was typed stays
        window.ask({ title: "Could not save. Check your connection and try again.", cancel: false });
        if (done && !sending) old = drawn;   // drawn as it is now when this page is left for and come back to
        return;
      }
      asOpened.set(form, dataOf(form));   // answered: nothing in it waits to be saved
      if (sending) {   // the last one's answer has them all, but not why one was refused: there is nothing new to undo then
        const page = new DOMParser().parseFromString(text, "text/html"), undo = undoOf(page);
        if (response.status >= 400 || undo === (undoable || undoOf(document))) refused = new URL(response.url).searchParams.get("msg")
          || page.querySelector("main .flash.error, main [role=alert], main p")?.textContent.trim() || refused;
        else done = true;
        undoable = undo;
        return;
      }
      if (refused) window.ask({ title: refused, cancel: false, tone: "warn" });
      refused = undoable = "";
      done = false;
      const to = new URL(response.url);
      if (otherAsked()) { carry(text); return; }
      if (drawn !== from) {   // another page was opened meanwhile: it stays, as it is after this save
        carry(text);
        if (!unsaved()) refresh();
        return;
      }
      if (!(response.headers.get("content-type") || "").includes("text/html")) {
        if (response.ok) refresh(); else window.ask({ title: text, cancel: false });
        return;
      }
      if (history.state?.lightningPopup) { carry(text); refresh(); return; }   // a sheet was opened over the page meanwhile
      arrive({ text, address: said(to.pathname + to.search), whole: to.href, path: to.pathname.replace(/^(\/__shown)\/.*/, "$1"), nonce: nonceOf(response) }, typed);
    };
    line = line.then(send);
  });

  // The page on screen again, as it is after a save: in place, with what was open still open. `msg`: what was saved.
  // `answer`: a sheet's save, whose answer is this page already when the server led back to it (popup.js).
  let turn = 0;
  const refresh = async (msg = "", answer = null) => {
    if (otherAsked()) { carry(answer?.text); return; }
    const url = new URL(shown, location.origin), from = drawn, mine = turn += 1;
    const gone = () => drawn !== from || turn !== mine || otherAsked();   // or this page was asked for again since
    if (msg) url.searchParams.set("msg", msg);
    const same = answer?.response.ok && plain(answer.response.url) === plain(shown) && !answer.text.includes("data-popup-title")
      && /<h1[ >]/.test(answer.text) === Boolean(document.querySelector("header.phone-appbar h1, main.phone-content h1"));
    let sent = same ? { text: answer.text, nonce: nonceOf(answer.response) } : null;
    pending?.abort();   // at most the answer behind this page: the coming one has it all
    pending = null;
    try {
      if (!sent) {
        const response = await fetch(url.href, { credentials: "same-origin" });
        if (!response.ok || new URL(response.url).pathname !== url.pathname) throw new Error("another page");
        sent = { text: await response.text(), nonce: nonceOf(response) };
      }
      if (gone()) return;
      if (draw(sent.text, shown, sent.nonce, { stay: true, sections: true })) return;
    } catch (error) { /* whole, then */ }
    if (gone()) return;
    leaving = now();
    window.lightningRememberPlace?.();
    if (msg) put(history.state, "", url.href);
    location.reload();
  };
  // For popup.js: a sheet opens over a page that has arrived, its links open pages here, and its save draws the page again.
  window.lightningNav = {
    shown: () => shown,
    refresh,
    // Where a sheet's save led (popup.js): the page itself, unless it came as a sheet would show it.
    arrive: ({ response, text }, msg) => {
      const url = new URL(response.url), address = said(url.pathname + url.search);
      if (otherAsked()) carry(text);
      else if (plain(address) === plain(shown)) refresh(msg, { response, text });
      else arrive({ text: text.includes("data-popup-title") ? "" : text, address, whole: url.href, nonce: nonceOf(response) }, false);
    },
    open: (href, options) => swap(new URL(href, location.href).href, options),
    settled: async () => { while (onTheWay() || (pending && !pending.behind)) await new Promise((done) => setTimeout(done, 20)); },
    canOpen: canSwap,
    openWhole: (url) => loadWhole(url.href),
    keepPlace: keepScroll,
  };

  // Back and forward (the phone's back gesture too) return to a swapped page by swapping again. A sheet's own
  // history entries are app.js's: when the address is still the page on screen, there is nothing to do here.
  window.addEventListener("popstate", (event) => {
    walking = 0;
    stepping = null;
    const tab = tabWaiting(), sent = arriving, scroll = event.state?.lightningScroll || 0;
    arriving = null;
    if (tab) { openTab(tab); return; }
    if (sent) { swap(location.href, { push: false, scroll, sent }); return; }
    if (history.state?.lightningPopup) return;
    if (here() === shown) { settle(); return; }   // a sheet closed, or Back before the next page came
    swap(location.href, { push: false, scroll }).then(() => { landed = now(); });
  });

  // The phone's Back asks here first (MainActivity.goBack): what is open closes, one thing at a time; then the page before;
  // then Home; and from Home, out. "stay": it was dealt with here. "back": the entry under this one. "leave": out of the app.
  const visible = (node) => node && node.getClientRects().length > 0;
  const escape = (node) => (node || document).dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
  const closeLayer = () => {
    const sheet = document.querySelector("#app-popup[open]"), root = sheet || document;
    if (window.lightningCloseTip?.()) return true;   // "?" floats over everything
    const calendar = document.querySelector(".date-popup"), month = document.querySelector(".month-popup");
    if (calendar) { window.lightningCloseCalendar?.(); return true; }
    if (month) { escape(document); return true; }
    const list = [...root.querySelectorAll('[role="listbox"]')].find((node) => visible(node) && !node.closest("#command-bar"));
    const field = list && (list.id && document.querySelector(`[aria-controls="${CSS.escape(list.id)}"]`) || document.activeElement);
    if (field) {
      const own = (event) => event.stopPropagation();   // the list's alone: the row's sheet under it closes by Escape too
      document.body.addEventListener("keydown", own, { once: true });
      escape(field);
      document.body.removeEventListener("keydown", own);
      if (!visible(list)) { field.blur?.(); return true; } }
    const dialogs = [...document.querySelectorAll("dialog[open]")].filter((node) => node !== sheet);
    if (dialogs.length) {
      const top = dialogs[dialogs.length - 1];
      if (top.dispatchEvent(new Event("cancel", { cancelable: true })) && top.open) top.close();
      return true;
    }
    const folds = [...root.querySelectorAll(".phone-sheet-row[open], .phone-period-sheet[open], details.action-menu[open]")].filter(visible);
    if (folds.length) { folds[folds.length - 1].open = false; return true; }
    if (window.lightningPopupCancel?.()) return true;   // a sheet on its way: only that is dropped
    if (sheet) return window.lightningPopupBack();
    return !document.dispatchEvent(new CustomEvent("lightning:back", { cancelable: true }));   // a slid row (phone-gestures.js)
  };
  let stepping = null;   // the step the app was told to take, until it lands: { at, until }
  // `when`: when Back was pressed. Asked too late, the app has taken the step by itself (MainActivity.goBack) and nothing more is done.
  window.lightningBack = (when = 0) => {
    if (when && Date.now() - when > 950) return "";
    if (closeLayer()) return "stay";
    if (!onTheWay() && dropLoad()) return "stay";   // a page loading whole: the one on screen stays
    if (onTheWay()) { tabWaiting(); arriving = null; return "stay"; }   // a tab, or ‹, on its way: only the way back is left
    const coming = here() !== shown || now() - landed < 350 || (leaving && now() - leaving < 5000);
    if (isHome(location.pathname)) return coming ? "stay" : "leave";   // Home not seen yet: a second press is no wish to leave
    if (here() === shown && unsaved()) { unlessTyped(() => { if (stepBack() === "back") history.back(); }); return "stay"; }
    return stepBack();
  };
  const stepBack = () => {   // to the page under this one
    const all = window.navigation?.entries?.(), at = window.navigation?.currentEntry?.index;
    if (!all || at === undefined) return "back";
    if (stepping?.at === at && now() < stepping.until) return "stay";
    let before = at - 1;
    while (before >= 0 && plain(all[before].url || "/") === plain(here())) before -= 1;   // the same page twice is one step
    if (before >= 0 && !ELSEWHERE.test(new URL(all[before].url || "/", location.origin).pathname)) {
      if (before === at - 1) {   // the app takes this step now: a second press before it lands must not step past Home
        stepping = { at, until: now() + (all[before].sameDocument ? 400 : 3000) };
        return "back";
      }
      walk(all[before]);
      return "stay";
    }
    stop();
    put({}, "", "/");   // opened by a reminder or a shared message, with nothing under it: Home, then out
    swap(new URL("/", location.origin).href, { push: false }).then(() => { landed = now(); });
    return "stay";
  };
  if ("scrollRestoration" in history) history.scrollRestoration = "manual";
  // Leaving the app's page for good (a full load) keeps the place to come back to.
  window.addEventListener("pagehide", keepScroll);
  const back = placeOnBack() ?? history.state?.lightningScroll;
  if (back) requestAnimationFrame(() => { window.scrollTo({ top: back, behavior: "instant" }); scrolled = back; });
  // Home's entry was another document: the tab opens now that it has loaded.
  const openWaiting = () => { const tab = tabWaiting(); if (tab) landTab(tab); };
  openWaiting();
  fetchAhead();
  window.addEventListener("pageshow", (event) => { if (event.persisted) openWaiting(); });
})();
