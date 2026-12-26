/* The targets editor (templates/phone/investments/_target_editor.html): three shares that always total 100%. A handle moves
   the edge between two levels, five points at a time; − and + move one point, held down they repeat. What one level gives,
   its neighbour takes, then the other one. */
(() => {
  const clean = (n) => String(Math.round(n * 100) / 100);
  const editorOf = (el) => el.closest?.("[data-target-editor]");
  const fields = (form) => [...form.querySelectorAll(".rv-step3 input")];
  const draw = (form, shares) => {
    const edges = [shares[0], shares[0] + shares[1]];
    fields(form).forEach((field, i) => {
      field.value = clean(shares[i]);
      field.closest(".rv-step3").querySelector("output").textContent = `${field.value}%`;
      const part = form.querySelector(`[data-part="${i}"]`);
      part.style.setProperty("--w", `${field.value}%`);
      part.querySelector("b").textContent = `${field.value}%`;
    });
    form.querySelectorAll("[data-handle]").forEach((handle, i) => {
      handle.style.setProperty("--x", `${clean(edges[i])}%`);
      handle.setAttribute("aria-valuenow", Math.round(edges[i]));
    });
  };
  const read = (form) => fields(form).map((field) => Number(field.value));
  const step = (form, i, by) => {
    const shares = read(form), beside = i === 1 ? [2, 0] : [1, 2 - i];
    const other = by > 0 ? beside.find((n) => shares[n] > 0) : beside[0];
    const move = by > 0 ? Math.min(by, shares[other] ?? 0) : Math.min(-by, shares[i]);
    if (!move) return;
    shares[i] += by > 0 ? move : -move;
    shares[other] += by > 0 ? -move : move;
    draw(form, shares);
  };
  const edge = (form, i, to) => {
    const shares = read(form), first = shares[0], second = shares[0] + shares[1];
    if (i === 0) { const at = Math.max(0, Math.min(second, to)); draw(form, [at, second - at, shares[2]]); }
    else { const at = Math.max(first, Math.min(100, to)); draw(form, [first, at - first, 100 - at]); }
  };

  let repeat = 0;
  const stop = () => { clearTimeout(repeat); repeat = 0; };
  document.addEventListener("pointerdown", (event) => {
    const form = editorOf(event.target);
    if (!form) return;
    const button = event.target.closest("[data-step]"), handle = event.target.closest("[data-handle]");
    if (button) {
      const i = [...form.querySelectorAll(".rv-step3")].indexOf(button.closest(".rv-step3")), by = Number(button.dataset.step);
      const again = (wait) => { repeat = setTimeout(() => { button.dataset.held = "1"; step(form, i, by); again(70); }, wait); };
      delete button.dataset.held;
      again(420);
    } else if (handle) {
      event.preventDefault();
      handle.setPointerCapture(event.pointerId);
      const box = form.querySelector(".rv-split").getBoundingClientRect(), rtl = document.documentElement.dir === "rtl";
      const place = (e) => (rtl ? box.right - e.clientX : e.clientX - box.left) / box.width * 100;
      const from = place(event), meet = !read(form)[1];   // two handles on one spot: the way the finger goes picks which
      let i = Number(handle.dataset.handle), picked = !meet;
      handle.onpointermove = (move) => {
        const x = place(move);
        if (!picked) { if (Math.abs(x - from) < 1) return; i = x < from ? 0 : 1; picked = true; }
        edge(form, i, Math.round(x / 5) * 5);
      };
      handle.onpointerup = handle.onpointercancel = () => { handle.onpointermove = null; };
    }
  });
  ["pointerup", "pointercancel", "scroll"].forEach((name) => document.addEventListener(name, stop, { passive: true, capture: true }));
  document.addEventListener("click", (event) => {
    const button = event.target.closest?.("[data-target-editor] [data-step]");
    if (!button) return;
    if (button.dataset.held) { delete button.dataset.held; return; }   // the hold already moved it
    const form = editorOf(button);
    step(form, [...form.querySelectorAll(".rv-step3")].indexOf(button.closest(".rv-step3")), Number(button.dataset.step));
  });
  document.addEventListener("keydown", (event) => {
    const handle = event.target.closest?.("[data-target-editor] [data-handle]");
    const by = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[event.key];
    if (!handle || !by) return;
    event.preventDefault();
    const flip = document.documentElement.dir === "rtl" && /Right|Left/.test(event.key) ? -1 : 1;
    edge(editorOf(handle), Number(handle.dataset.handle), Number(handle.getAttribute("aria-valuenow")) + by * flip);
  });
})();
