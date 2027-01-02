/* Charts under a finger on the phone (guideline C07.1 and C07.4; owner, 2026-12-24).
   - The swipe box (partials/river.html, swipe_open): the browser swipes between its cards by itself; this names the card on
     screen, takes a tap on a name to its card, gives the sheet that card's colour, and opens the same card again when the
     page comes back (‹, the back gesture, a save) or changes only its month. A page opened afresh starts on the first.
   - Reading a line: press and hold it, then slide, or tap a day. The card's title, note and figure become that day's, and
     return when the finger leaves (after a tap, at the next touch). A plain slide stays a swipe, so the two never fight.
   The server writes every word and figure (data-read); nothing is worked out here. */
(() => {
  const HOLD = 280;      // ms still before a touch is a hold
  const STILL = 8;       // px a still finger may drift
  const KEPT = "lightning-cards", BACK_TO = "lightning-back-to";   // BACK_TO is phone-nav.js's: the page ‹ is going to
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)");
  const rtl = () => document.documentElement.dir === "rtl";
  const recall = (key) => { try { return sessionStorage.getItem(key); } catch (_) { return null; } };
  const buzz = () => { try { if (navigator.vibrate) navigator.vibrate(10); } catch (_) { /* no vibrator */ } };
  const cardsSeen = () => { try { return JSON.parse(recall(KEPT) || "{}"); } catch (_) { return {}; } };
  const keep = (card) => {
    try { sessionStorage.setItem(KEPT, JSON.stringify({ ...cardsSeen(), [location.pathname]: card })); } catch (_) { /* private mode */ }
  };
  let shown = "";        // the path on screen before this one: the same path means only its month or a figure changed

  const setUpBox = (box, back) => {
    const strip = box.querySelector(".rv-cards"), cards = [...strip.children], names = [...box.querySelectorAll("[data-card]")];
    const at = () => Math.round(Math.abs(strip.scrollLeft) / (strip.clientWidth || 1));
    const go = (i, smooth) => strip.scrollTo({ left: (rtl() ? -i : i) * strip.clientWidth, behavior: smooth && !calm.matches ? "smooth" : "instant" });
    let now = 0, aim = -1;
    const name = (i) => {
      if (i === now || !cards[i]) return;
      names.forEach((button, n) => (n === i ? button.setAttribute("aria-current", "true") : button.removeAttribute("aria-current")));
      box.classList.replace(`rv-${cards[now].dataset.kind}`, `rv-${cards[i].dataset.kind}`);
      now = i;
      keep(names[i].dataset.card);
    };
    names.forEach((button, i) => button.addEventListener("click", () => { aim = i === at() ? -1 : i; name(i); go(i, true); }));
    strip.addEventListener("pointerdown", () => { aim = -1; }, { passive: true });
    strip.addEventListener("scroll", () => {
      const i = at();
      if (aim < 0) name(i);           // on the way to a tapped name the cards passed are not named
      else if (i === aim) aim = -1;
    }, { passive: true });
    const last = back ? names.findIndex((button) => button.dataset.card === cardsSeen()[location.pathname]) : 0;
    if (last > 0) { go(last); name(last); } else keep(names[0].dataset.card);
  };

  // Days (owner, 2026-12-29): usual or all, by day or by week. All four are on the page; the switches show one.
  const DAYS = "lightning-days";
  const setUpDays = (bar) => {
    const card = bar.closest(".rv-card"), picks = [...bar.querySelectorAll("[data-days-pick]")];
    const views = [...card.querySelectorAll("[data-days-view]")];
    const show = (name) => {
      const parts = name.split(" ");
      bar.dataset.days = name;
      picks.forEach((pick) => pick.setAttribute("aria-pressed", String(parts.includes(pick.dataset.daysPick))));
      views.forEach((view) => { view.inert = view.dataset.daysView !== name; });
      card.classList.toggle("is-all", parts[0] === "all");
    };
    picks.forEach((pick) => pick.addEventListener("click", () => {
      const [what, by] = bar.dataset.days.split(" "), chosen = pick.dataset.daysPick;
      const name = ["usual", "all"].includes(chosen) ? `${chosen} ${by}` : `${what} ${chosen}`;
      show(name);
      try { sessionStorage.setItem(DAYS, name); } catch (_) { /* private mode */ }
    }));
    const last = recall(DAYS);
    if (views.some((view) => view.dataset.daysView === last)) show(last);
  };

  let reading = null;    // the line being read: how to put its card back
  const stop = () => { reading?.(); reading = null; };
  const setUpLine = (chart) => {
    const plot = chart.querySelector(".rv-plot"), card = chart.closest(".rv-card, .rv-s");
    const points = JSON.parse(chart.dataset.read);
    const parts = [card.querySelector(".rv-h h2"), card.querySelector(".rv-h small"), card.querySelector(".rv-h .rv-fig .fig")];
    if (!points.length || parts.some((part) => !part)) return;
    let timer = 0, from = null, held = false, read = -1;
    const show = (x) => {
      if (!reading) {
        const before = parts.map((part) => [...part.childNodes]), tone = parts[2].parentElement.className;
        const mark = plot.appendChild(document.createElement("i"));
        mark.className = "rv-read";
        parts[2].parentElement.classList.remove("is-good", "is-bad");
        reading = () => {
          mark.remove();
          parts.forEach((part, i) => part.replaceChildren(...before[i]));
          parts[2].parentElement.className = tone;
          read = -1;
        };
      }
      const box = plot.getBoundingClientRect(), place = ((x - box.left) / box.width) * 100;
      const near = points.reduce((best, point, i) => (Math.abs(point[0] - place) < Math.abs(points[best][0] - place) ? i : best), 0);
      if (near === read) return;
      read = near;
      const mark = plot.querySelector(".rv-read");
      mark.style.setProperty("--x", `${points[near][0]}%`);
      mark.style.setProperty("--y", `${points[near][1]}%`);
      parts.forEach((part, i) => { part.textContent = points[near][i + 2]; });
    };
    const end = () => { clearTimeout(timer); from = null; if (held) { held = false; stop(); } };
    chart.addEventListener("pointerdown", (event) => {
      if (!event.isPrimary) return;
      from = { x: event.clientX, y: event.clientY };
      timer = setTimeout(() => { held = true; chart.setPointerCapture?.(event.pointerId); buzz(); show(event.clientX); }, HOLD);
    });
    chart.addEventListener("pointermove", (event) => {
      if (held) show(event.clientX);
      else if (from && Math.hypot(event.clientX - from.x, event.clientY - from.y) > STILL) { clearTimeout(timer); from = null; }
    });
    chart.addEventListener("pointerup", (event) => {
      const tapped = from && !held;
      end();
      if (tapped) show(event.clientX);
    });
    chart.addEventListener("pointercancel", end);
    chart.addEventListener("contextmenu", (event) => event.preventDefault());
    chart.addEventListener("touchmove", (event) => { if (held) event.preventDefault(); }, { passive: false });
  };
  document.addEventListener("pointerdown", stop, true);   // the next touch puts a tapped day back, before anything else

  const setUp = () => {
    const back = shown === location.pathname || recall(BACK_TO) === location.pathname + location.search
      || history.state?.lightningScroll !== undefined
      || new URLSearchParams(location.search).has("changed")   // Count as cash: a switch keeps its own list in view
      || (!shown && performance.getEntriesByType("navigation")[0]?.type === "reload");   // a sheet that saved over it
    shown = location.pathname;
    reading = null;
    document.querySelectorAll(".rv-swipe:not([data-ready])").forEach((box) => { box.dataset.ready = "1"; setUpBox(box, back); });
    document.querySelectorAll("[data-days]:not([data-ready])").forEach((bar) => { bar.dataset.ready = "1"; setUpDays(bar); });
    document.querySelectorAll(".rv-c[data-read]:not([data-ready])").forEach((chart) => { chart.dataset.ready = "1"; setUpLine(chart); });
  };
  setUp();
  document.addEventListener("lightning:page", setUp);
  document.addEventListener("lightning:refreshed", setUp);
})();
