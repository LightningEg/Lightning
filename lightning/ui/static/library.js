/* The library: its cards, the river they open into, the way Home and the thank-you (templates/phone/settings/themes.html).
   Everything drawn is worked out from where the finger is, frame by frame, from the colours of library_worlds.json.
   Prices, licences and what may be worn are the server's; this only shows them and posts the choice. */
(() => {
  "use strict";
  const $ = (selector, root = document) => root.querySelector(selector);
  const data = JSON.parse($("#lx-data").textContent);
  const { items, worlds, words } = data;
  const root = document.documentElement, frame = $(".lx-frame"), library = $("#lx-library"), river = $("#lx-river"), swipe = $("#lx-swipe"), world = $("#lx-world");
  const rtl = root.dir === "rtl", side = rtl ? -1 : 1, calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const clamp = (value) => Math.max(0, Math.min(1, value));
  const fill = (text, name) => text.replace("{name}", name);
  const put = (key, value) => river.style.setProperty(key, value);
  const wear = (node, look) => Object.entries(look).forEach(([key, value]) => node.style.setProperty(`--${key}`, value));
  const TRYING = "lightning_trying", BUYING = "lightning_buying";
  const store = { get: (key) => { try { return sessionStorage.getItem(key); } catch { return null; } },
    set: (key, value) => { try { if (value) sessionStorage.setItem(key, value); else sessionStorage.removeItem(key); } catch { /* private */ } } };

  // The library itself wears the theme that is on (a theme with no world here keeps the Original's).
  wear(document.body, worlds[root.dataset.theme] || worlds["lightning-default"]);
  const bar = $("meta[name=theme-color]");
  const tint = (colour) => { if (bar) bar.content = colour; };
  const libraryTint = (worlds[root.dataset.theme] || worlds["lightning-default"]).t0;
  tint(libraryTint);

  /* ---- colours ---- */
  const rgb = (hex) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
  const colours = Object.fromEntries(Object.entries(worlds).map(([id, look]) => [id, Object.fromEntries(Object.entries(look).map(([key, hex]) => [key, rgb(hex)]))]));
  const keys = Object.keys(worlds["lightning-default"]);
  const WHOLE = new Set(["surface", "ink", "action", "onact"]);  // words and buttons change at once, so they never pass through grey
  const mix = (a, b, t) => t <= 0 ? a : t >= 1 ? b : a.map((value, at) => value + (b[at] - value) * t);
  const wornNight = data.night === "night" || (data.night === "1" && matchMedia("(prefers-color-scheme: dark)").matches);
  const wanted = items.map((item) => item.night && item.id === data.worn && wornNight ? 1 : 0);  // night or day, as chosen
  const night = wanted.slice();                                                                  // the same, on its way
  const colourOf = (at) => {
    const day = colours[items[at].id];
    if (!night[at]) return day;
    const dark = colours[`${items[at].id}-night`];
    return Object.fromEntries(keys.map((key) => [key, mix(day[key], dark[key], WHOLE.has(key) ? +(night[at] > .5) : night[at])]));
  };

  /* ---- the river: place is where the finger is, 0 for the first item ---- */
  let place = 0, current = 0, turning = false;
  const indexOf = (id) => items.findIndex((item) => item.id === id);
  const near = (id) => { const at = indexOf(id); return at < 0 ? 0 : clamp(1 - Math.abs(place - at)); };
  const drawn = (kind) => clamp(items.reduce((sum, item) => sum + (item.world === kind ? near(item.id) : 0), 0));
  const layers = Object.fromEntries([...world.querySelectorAll("[data-lay]")].map((node) => [node.dataset.lay, node]));
  const show = (name, amount) => { layers[name].style.opacity = amount; layers[name].style.visibility = amount > .01 ? "visible" : "hidden"; };
  let width = 390;
  function draw() {
    const last = items.length - 1, i = Math.min(last, Math.floor(place)), j = Math.min(last, i + 1), between = place - i;
    const from = colourOf(i), to = colourOf(j);
    for (const key of keys) put(`--${key}`, `rgb(${mix(from[key], to[key], WHOLE.has(key) ? +(between > .5) : between).map(Math.round)})`);
    const dark = (id) => near(id) * (night[indexOf(id)] || 0);
    const papyrus = drawn("papyrus"), cotton = drawn("cotton");
    put("--season", near("christmas")); put("--moon", clamp(near("nile") + dark("dendera")));
    put("--sun", clamp(near("dendera") - dark("dendera"))); put("--stars", clamp(near("nile") + dark("dendera") + dark("christmas")));
    put("--draw", 1 - clamp(papyrus * 1.15 - .15)); put("--spin", `${(place - Math.max(0, indexOf("papyrus"))) * 50}deg`);
    put("--bx", width * (.06 + .58 * (last ? place / last : .5)));
    show("river", drawn("river")); show("papyrus", clamp(papyrus * 1.4)); show("cotton", clamp(cotton * 1.4));
    show("zodiac", near("dendera")); show("snow", near("christmas")); show("garland", near("christmas"));
  }
  let asked = 0;
  const ask = () => { asked = asked || requestAnimationFrame(() => { asked = 0; draw(); }); };
  function run(ms, step, end) {
    if (calm) { step(1); if (end) end(); return; }
    const start = performance.now();
    const go = (now) => {
      const x = clamp((now - start) / ms);
      step(x < .5 ? 4 * x ** 3 : 1 - ((2 - 2 * x) ** 3) / 2);
      if (x < 1) requestAnimationFrame(go); else if (end) end();
    };
    requestAnimationFrame(go);
  }

  /* ---- words and buttons of the item in front ---- */
  const main = $("[data-main]"), second = $("[data-second]"), moon = $("[data-night]"), form = $("#lx-buy");
  const SUN = "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.4 1.4M17.6 17.6L19 19M19 5l-1.4 1.4M6.4 17.6L5 19", MOON = "M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z";
  const wearing = (at) => items[at].id === data.worn && (!items[at].night || !!wanted[at] === wornNight);
  function stateOf(item, at) {
    if (item.owned) return wearing(at) ? "worn" : "owned";
    if (item.pending) return "pending";
    if (!data.play) return "web";
    return item.price ? "buy" : data.waiting ? "asking" : "again";
  }
  function label() {
    const item = items[current], state = stateOf(item, current);
    main.dataset.state = state;
    main.textContent = { worn: fill(words.mine, item.name), owned: fill(words.wear, item.name), pending: words.pending, web: words.web, asking: words.asking, again: words.again }[state] || "";
    if (state === "buy") { const price = document.createElement("bdi"); price.textContent = item.price; const line = document.createElement("span"); line.append(`${fill(words.get, item.name)} · `, price); main.append(line); }
    if (["worn", "pending", "asking"].includes(state)) main.setAttribute("aria-disabled", "true"); else main.removeAttribute("aria-disabled");
    form.elements.theme.value = item.id;
    second.textContent = state === "worn" ? words.original : words.try;
    second.style.visibility = state === "owned" ? "hidden" : "visible";
    moon.style.visibility = item.night ? "visible" : "hidden";
    $("path", moon).setAttribute("d", wanted[current] ? SUN : MOON);
    $("span", moon).textContent = wanted[current] ? words.day : words.night;
    document.querySelectorAll("#lx-dots button").forEach((dot, at) => dot.setAttribute("aria-current", at === current));
    tint(worlds[items[current].id + (wanted[current] ? "-night" : "")].t0);
  }
  items.forEach((item, at) => {
    const page = document.createElement("section"), name = document.createElement("div"), title = document.createElement("h2"), line = document.createElement("p");
    name.className = "lx-name"; title.textContent = item.name; line.textContent = [item.line, item.until].filter(Boolean).join(" ");
    name.append(title, line); page.append(name); swipe.append(page);
    const dot = document.createElement("button");
    dot.type = "button"; dot.setAttribute("aria-label", item.name); dot.append(document.createElement("i"));
    dot.addEventListener("click", () => goTo(at)); $("#lx-dots").append(dot);
  });
  const goTo = (at, smooth = !calm) => swipe.scrollTo({ left: side * at * swipe.clientWidth, behavior: smooth ? "smooth" : "instant" });
  swipe.addEventListener("scroll", () => {
    if (!swipe.clientWidth) return;
    place = clamp(Math.abs(swipe.scrollLeft) / swipe.clientWidth / Math.max(1, items.length - 1)) * (items.length - 1);
    const at = Math.round(place);
    if (at !== current) { current = at; label(); }
    ask();
  }, { passive: true });
  swipe.addEventListener("keydown", (event) => {
    const step = { ArrowRight: side, ArrowLeft: -side }[event.key];
    if (step) { event.preventDefault(); goTo(Math.max(0, Math.min(items.length - 1, current + step))); }
  });
  moon.addEventListener("click", () => {
    if (turning) return;
    const at = current, from = night[at];
    turning = true; wanted[at] = wanted[at] ? 0 : 1; label();
    run(1100, (x) => { night[at] = from + (wanted[at] - from) * x; ask(); }, () => { turning = false; ask(); });
  });

  /* ---- cards: each is a small window onto the same world ---- */
  const flakes = Array.from({ length: 26 }, (_, i) => {
    const flake = document.createElement("i"), size = 2 + i % 4, time = 9 + i * 7 % 8;
    flake.style.cssText = `left:${i * 61.8 % 100}%;width:${size}px;height:${size}px;animation-duration:${time}s;animation-delay:-${i * 3.7 % time}s`;
    return flake;
  });
  layers.snow.append(...flakes);
  function paint(card) {
    const item = items[indexOf(card.dataset.item)], view = $(".lx-window", card), w = card.clientWidth, h = card.clientHeight - 40;
    if (!w) return;
    const wide = w > card.parentElement.clientWidth * .6, scale = wide ? .86 : .6;
    if (item.night && wanted[indexOf(item.id)]) wear(card, worlds[`${item.id}-night`]);
    view.style.cssText = `width:${w / scale}px;height:${h / scale}px;transform:scale(${scale})`;
    const at = { season: +(item.id === "christmas"), moon: +(item.id === "nile"), sun: +(item.id === "dendera"), stars: +(item.id === "nile"), draw: 0, spin: "0deg", bx: w / scale * (wide ? .36 : .32), fall: `${h / scale + 20}px` };
    for (const key in at) card.style.setProperty(`--${key}`, at[key]);
    const parts = [item.id === "dendera" && layers.zodiac, layers[item.world], item.id === "christmas" && layers.snow, $(":scope > .lx-boat", world), $(":scope > .lx-wave", world)].filter(Boolean).map((node) => {
      const copy = node.cloneNode(true);
      copy.removeAttribute("data-lay"); copy.style.opacity = ""; copy.style.visibility = "";
      return copy;
    });
    view.replaceChildren(...parts);
    view.querySelectorAll("[id]").forEach((node) => {  // the water's gradient takes this card's colours, not the first one's
      const old = node.id;
      node.id = `${old}-${item.id}`;
      view.querySelectorAll(`[fill="url(#${old})"]`).forEach((user) => user.setAttribute("fill", `url(#${node.id})`));
      view.querySelectorAll(`[href="#${old}"]`).forEach((user) => user.setAttribute("href", `#${node.id}`));
    });
    const scene = $(".rv-scene", view);
    if (scene && wide) scene.style.cssText = "width:104%;margin-left:-52%";
  }
  const cards = [...library.querySelectorAll(".lx-card")];
  const paintAll = () => cards.forEach(paint);

  /* ---- a tap opens the window until it is the page; back closes it onto its card ---- */
  const hole = (open) => {
    const card = cards.find((node) => node.dataset.item === items[current].id), page = frame.getBoundingClientRect(), box = card.getBoundingClientRect(), left = 1 - open;
    return `inset(${(box.top - page.top) * left}px ${(page.right - box.right) * left}px ${(page.bottom - box.bottom) * left}px ${(box.left - page.left) * left}px round ${24 * left}px)`;
  };
  const measure = () => { width = frame.clientWidth; put("--fall", `${frame.clientHeight * .8}px`); };
  function enter(at, { moving = true, push = true } = {}) {
    current = at; place = at; river.hidden = false; measure(); goTo(at, false); label(); draw();
    if (push) history.pushState({ library: items[at].id }, "");
    library.classList.add("is-under"); library.inert = true;
    const done = () => { river.style.clipPath = ""; river.style.opacity = ""; if (moving) $("[data-close]").focus({ preventScroll: true }); };
    if (moving) run(620, (x) => { river.style.clipPath = hole(x); river.style.opacity = clamp(x * 5); }, done); else done();
  }
  function leave() {
    const card = cards.find((node) => node.dataset.item === items[current].id);
    card.scrollIntoView({ block: "nearest", behavior: "instant" });
    run(480, (x) => { river.style.clipPath = hole(1 - x); river.style.opacity = clamp((1 - x) * 4); }, () => {
      river.hidden = true; library.classList.remove("is-under"); library.inert = false; tint(libraryTint); card.focus({ preventScroll: true });
    });
  }
  cards.forEach((card) => card.addEventListener("click", () => { if (river.hidden) enter(indexOf(card.dataset.item)); }));
  $("[data-close]").addEventListener("click", () => history.back());
  window.addEventListener("popstate", (event) => {
    const id = event.state && event.state.library;
    if (id && indexOf(id) >= 0) enter(indexOf(id), { push: false }); else if (!river.hidden) leave();
  });
  const tabs = [...library.querySelectorAll(".lx-kinds [role=tab]")];
  tabs.forEach((tab) => tab.addEventListener("click", () => {
    tabs.forEach((other) => { other.setAttribute("aria-selected", other === tab); document.getElementById(other.getAttribute("aria-controls")).hidden = other !== tab; });
    paintAll();
  }));

  /* ---- what the buttons do ---- */
  const post = (path, fields) => fetch(path, { method: "POST", credentials: "same-origin", body: new URLSearchParams({ ...fields, __session: document.body.dataset.csrf }) });
  // The next Home rises over the page behind a wave in its own colours, then Home opens wearing them.
  function toHome(theme) {
    const wash = $("#lx-wash"), w = frame.clientWidth, h = frame.clientHeight;
    wear(wash, worlds[theme] || worlds["lightning-default"]); wash.hidden = false;
    run(700, (x) => {
      const y = h * (1 - x) * 1.1 - h * .05, a = 34 * Math.sin(Math.PI * x);
      wash.style.clipPath = `path("M0 ${y + a}C${w * .25} ${y - a} ${w * .45} ${y - a} ${w * .6} ${y}S${w * .9} ${y + a} ${w} ${y - a}V${h}H0Z")`;
    }, () => { wash.style.clipPath = ""; location.assign("/home"); });
  }
  let busy = false;
  async function keep(theme, isNight, hasNight) {
    if (busy) return;
    busy = true; store.set(TRYING, "");
    try {
      const saved = await post("/settings/theme", { theme });
      if (!saved.ok) throw new Error("not kept");
      if (hasNight) await post("/settings/theme/night", { on: isNight ? "night" : "0" });
      toHome(theme + (isNight ? "-night" : ""));
    } catch { busy = false; location.assign("/settings/themes"); }
  }
  form.addEventListener("submit", (event) => {
    const item = items[current], state = main.dataset.state;
    if (state === "buy") { store.set(BUYING, item.id); return; }  // Google Play's own sheet opens over the app
    event.preventDefault();
    if (state === "owned") keep(item.id, !!wanted[current], item.night);
    else if (state === "again") location.replace("/settings/themes?play=1");
    else if (state === "web") {
      const link = document.createElement("a");
      link.href = `${data.site}?item=${encodeURIComponent(item.id)}&from=app#themes`; link.target = "_blank"; link.rel = "noopener";
      document.body.append(link); link.click(); link.remove();
    }
  });
  second.addEventListener("click", () => {
    if (main.dataset.state === "worn") { keep("lightning-default", false, false); return; }
    const theme = items[current].id + (wanted[current] ? "-night" : "");
    store.set(TRYING, theme); toHome(theme);
  });
  const original = $("[data-original]");
  if (original) original.addEventListener("click", () => keep("lightning-default", false, false));

  /* ---- Google Play answers after the page (BT-12BA) ---- */
  if (data.waiting) {
    const again = data.back ? "?play=1" : "";
    let left = 60;
    const look = async () => {
      let answer;
      try { answer = await fetch(`/settings/play${again}`, { headers: { "X-Lightning-Quiet": "1" } }); } catch { return; }
      if (answer.status === 204) { left -= 1; if (left > 0) setTimeout(look, 700); return; }
      if (!answer.ok) return;
      if (!river.hidden) store.set(BUYING, items[current].id);
      location.replace(answer.status === 205 ? "/settings/themes?play=done" : "/settings/themes");
    };
    setTimeout(look, 400);
  }

  /* ---- the thank-you: the lights people float on the river rise and draw the Lightning mark ---- */
  function thanks() {
    const box = $("#lx-thanks"), canvas = $("canvas", box), g = canvas.getContext("2d"), w = frame.clientWidth, h = frame.clientHeight, dense = Math.min(2, devicePixelRatio || 1);
    canvas.width = w * dense; canvas.height = h * dense; g.setTransform(dense, 0, 0, dense, 0, 0);
    const mark = $(".lx-mark", box), leaf = $("#lx-leaf"), length = leaf.getTotalLength(), k = mark.clientWidth / 200, left = w / 2 - 100 * k, top = mark.getBoundingClientRect().top - frame.getBoundingClientRect().top, points = [];
    for (let i = 0; i < 34; i += 1) { const p = leaf.getPointAtLength(length * i / 34); points.push([left + p.x * k, top + p.y * k], [left + (200 - p.x) * k, top + (280 - p.y) * k]); }
    const lights = points.map((to, i) => ({ to, x: w * (i * .618 % 1), y: h * (.7 + .05 * (i * .377 % 1)), wait: .05 + .36 * (i * .7548 % 1), sway: (i % 2 ? 1 : -1) * (14 + i % 5 * 7) }));
    const glow = document.createElement("canvas"); glow.width = glow.height = 32;
    const soft = glow.getContext("2d"), light = soft.createRadialGradient(16, 16, 0, 16, 16, 16);
    [[0, "#fff6dc"], [.22, "#ffd982"], [.5, "#ffc95c40"], [1, "#ffc95c00"]].forEach(([at, colour]) => light.addColorStop(at, colour));
    soft.fillStyle = light; soft.fillRect(0, 0, 32, 32);
    const boat = $(".lx-boat", box), turned = rtl ? " scaleX(-1)" : "", sail = (x) => { boat.style.transform = `translateX(${x * side}px)${turned}`; };
    boat.style.transition = "none"; sail(-110); boat.getBoundingClientRect(); boat.style.transition = ""; sail(w / 2 - 48);
    const paintLights = (t) => {
      g.clearRect(0, 0, w, h);
      for (const o of lights) {
        const e = clamp((t - o.wait) / .56), z = e < .5 ? 2 * e * e : 1 - ((2 - 2 * e) ** 2) / 2, size = 20 - 9 * z;
        g.globalAlpha = clamp(t * 8);
        g.drawImage(glow, o.x + (o.to[0] - o.x) * z + Math.sin(z * Math.PI * 2) * o.sway * (1 - z) - size / 2, o.y + (o.to[1] - o.y) * z - size / 2, size, size);
        if (z < .25) { g.globalAlpha = .35 * (1 - z * 4) * clamp(t * 8); g.fillStyle = "#ffd982"; g.fillRect(o.x - 5, o.y + 7, 10, 1.6); }
      }
    };
    library.inert = true; library.classList.add("is-under"); tint("#051329");
    const lit = () => { if (!box.classList.contains("is-lit")) { box.classList.add("is-lit"); $("[data-home]", box).focus({ preventScroll: true }); } };
    $("[data-home]", box).addEventListener("click", (event) => { event.preventDefault(); toHome(root.dataset.theme); });
    if (calm) { paintLights(1); lit(); return; }
    const start = performance.now();
    const go = (now) => { const t = clamp((now - start - 350) / 4300); paintLights(t); if (t > .9) lit(); if (t < 1) requestAnimationFrame(go); };
    requestAnimationFrame(go);
  }

  let sized = "";
  const size = () => {
    const now = `${frame.clientWidth}x${frame.clientHeight}`;
    if (now === sized) return;
    sized = now; paintAll();
    if (!river.hidden) { measure(); goTo(current, false); ask(); }
  };
  window.addEventListener("resize", size);
  document.addEventListener("visibilitychange", () => frame.classList.toggle("is-still", document.hidden));
  window.addEventListener("pageshow", (event) => { if (event.persisted) location.reload(); });

  if (items.length) {
    measure(); size();
    const buying = store.get(BUYING);
    const first = data.open || (buying && (data.back || data.waiting || !data.got) ? buying : "");
    if (!data.waiting) store.set(BUYING, "");
    history.replaceState(null, "", "/settings/themes");
    if (!data.got && indexOf(first) >= 0) enter(indexOf(first), { moving: false });
  }
  if (data.got) { store.set(TRYING, ""); thanks(); }
})();
