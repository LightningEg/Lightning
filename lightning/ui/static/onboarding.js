// Onboarding's river (IV-11AU): the felucca sails from the last screen's stop to this one, and each step answers what
// is typed. Drawing and movement are CSS (nile.css); nothing here works out money, and every form works without it.
(() => {
  "use strict";
  const page = document.currentScript.parentElement;
  const ROUTE = ["hello", "vault", "pay", "sort", "safe", "build", "start", "name", "pass", "ask", "key", "account", "salary", "cash", "phone", "ready"];
  const SAIL = ["is-sailing", "is-forward", "is-backward", "is-near"];
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const remember = (stop, sky) => { try { sessionStorage.setItem("lightning-river", `${stop} ${sky}`); } catch { /* no memory, no sailing */ } };
  let timer = 0;
  const sail = (from, sky, to) => {
    if (still || !from || from === to || !ROUTE.includes(from)) return;
    const forward = ROUTE.indexOf(to) > ROUTE.indexOf(from);
    clearTimeout(timer);
    page.classList.remove(...SAIL, ...[...page.classList].filter((name) => name.startsWith("was-")));
    void page.offsetWidth;
    page.classList.add("is-sailing", forward ? "is-forward" : "is-backward", `was-${sky}`);
    // The land you leave is drawn in the new scene only when it is the next stop on the river.
    const near = () => {
      const scene = page.querySelector(`.nile[data-stop="${to}"]`);
      if (scene && scene.dataset[forward ? "before" : "after"] === from) page.classList.add("is-near");
    };
    near();
    if (document.readyState === "loading") new MutationObserver((_, seen) => { if (page.querySelector(".nile")) { near(); seen.disconnect(); } }).observe(page, { childList: true });
    timer = setTimeout(() => page.classList.remove(...SAIL), 1700);
  };
  let last = [];
  try { last = (sessionStorage.getItem("lightning-river") || "").split(" "); } catch { /* storage is off */ }
  sail(last[0], last[1], page.dataset.stop);
  remember(page.dataset.stop, page.dataset.sky);

  document.addEventListener("DOMContentLoaded", () => {
    const $ = (selector, root = page) => root.querySelector(selector);
    const all = (selector, root = page) => [...root.querySelectorAll(selector)];
    const t = (text) => (window.lightningT ? window.lightningT(text) : (window.LIGHTNING_UI || {})[text] || text);

    // Why your numbers are safe: the three reasons take turns until one is tapped.
    const reasons = all('input[name="why"]');
    if (reasons.length && !still) {
      let at = 0;
      const turn = setInterval(() => { if (!$(":popover-open")) reasons[(at = (at + 1) % reasons.length)].checked = true; }, 4000);
      page.addEventListener("pointerdown", (event) => { if (event.target.closest(".nile-why, .nile-why-lines")) clearInterval(turn); });
      page.addEventListener("keydown", () => clearInterval(turn));
    }

    // Your name goes on the hull as you type it.
    const name = $("#profile-name");
    name?.addEventListener("input", () => all("[data-boat-name]").forEach((el) => { el.textContent = (name.value.trim().split(/\s+/)[0] || "").slice(0, 14); }));

    // The profile's three questions, one at a time.
    const form = $("[data-setup-steps]");
    if (form) {
      const steps = all("[data-step]", form), back = $(".nile-top > :first-child"), bar = $(".nile-bar");
      const words = $("[data-use-suggestion]", form), password = $("#new-password"), confirm = $("#confirm-password");
      let at = 0;
      form.classList.add("is-stepping");
      const show = (to) => {
        const from = steps[at].dataset.step, stop = steps[to].dataset.step;
        const forward = to > at;
        at = to;
        steps.forEach((step, i) => { step.hidden = i !== at; });
        all(".nile").forEach((scene) => { scene.hidden = scene.dataset.stop !== stop; });
        all("i", bar).forEach((dot, i) => dot.classList.toggle("is-done", i <= at));
        bar.setAttribute("aria-label", bar.getAttribute("aria-label").replace(/^\D*\d+/, (text) => text.replace(/\d+/, String(at + 1))));
        if (from !== stop) {
          sail(from, page.dataset.sky, stop);
          remember(stop, page.dataset.sky);
          if (forward) $("input:not([type=hidden], [type=checkbox])", steps[at])?.focus({ preventScroll: true });
        }
      };
      const ready = () => {
        if (steps[at].dataset.step === "pass" && !words.checked) {
          password.setCustomValidity(password.value ? "" : t("Type a password, or tap the suggested one."));
          confirm.setCustomValidity(confirm.value === password.value ? "" : t("The two passwords do not match."));
        }
        const wrong = all("input, select", steps[at]).find((el) => !el.closest("[hidden]") && !el.checkValidity());
        wrong?.reportValidity();
        return !wrong;
      };
      const build = () => {
        const size = words.checked ? 5 : Math.min(5, Math.ceil(password.value.length / 3));
        all(".wall").forEach((row) => row.classList.toggle("is-up", Number(row.dataset.wall) < size));
        all("[data-own-password]", form).forEach((field) => { field.hidden = words.checked; });
        confirm.closest("[data-confirm]").classList.toggle("is-asked", Boolean(password.value));
      };
      form.addEventListener("click", (event) => { if (event.target.closest("[data-step-next]") && ready()) show(at + 1); });
      form.addEventListener("input", (event) => { event.target.setCustomValidity?.(""); if (event.target === password) confirm.setCustomValidity(""); build(); });
      form.addEventListener("keydown", (event) => {
        if (event.key !== "Enter" || !event.target.matches("input") || at === steps.length - 1 || event.defaultPrevented) return;
        event.preventDefault();
        if (ready()) show(at + 1);
      });
      back?.addEventListener("click", (event) => { if (at) { event.preventDefault(); show(at - 1); } });
      const question = $("#security-question"), chips = all("[data-question]", form);
      const mark = () => chips.forEach((chip) => chip.setAttribute("aria-pressed", String(chip.dataset.question === question.value)));
      chips.forEach((chip) => chip.addEventListener("click", () => { question.value = chip.dataset.question; question.setCustomValidity(""); mark(); $("#security-answer").focus(); }));
      question.addEventListener("input", mark);
      words.addEventListener("change", build);
      mark(); build(); show(0);
    }

    // The recovery key: copy, save or print it.
    const key = () => $("#recovery-text").textContent.trim(), copy = $("[data-copy-key]");
    copy?.addEventListener("click", async () => { try { await navigator.clipboard.writeText(key()); copy.textContent = copy.dataset.done; } catch { /* it stays on the screen to write down */ } });
    $("[data-print-key]")?.addEventListener("click", () => window.print());
    $("[data-save-key]")?.addEventListener("click", () => {
      const link = document.createElement("a");
      link.href = URL.createObjectURL(new Blob([`${key()}\n`], { type: "text/plain" }));
      link.download = "lightning-recovery-key.txt";
      document.body.append(link); link.click(); link.remove();
    });

    // The bank on the quay takes the name you tap.
    const bank = $("[data-bank]"), sign = $(".nile .bank"), own = sign?.textContent;
    bank?.addEventListener("input", () => {
      const other = $("#bank-other").checked;
      if (other) sign.textContent = $("[name=institution_other]").value.slice(0, 16) || own;
      else sign.textContent = $("[name=institution]:checked", bank)?.value || own;
    });

    // Other searches every bank and wallet, four at a time; a pick fills the name and says which of the two it is.
    if (bank) {
      const other = $("#bank-other"), find = $("[name=institution_other]"), rows = all("[data-bank-pick]"), kinds = $("[data-bank-kind]");
      const same = (a, b) => a.trim().toLocaleLowerCase() === b.trim().toLocaleLowerCase();
      const look = () => {
        const q = find.value.trim().toLocaleLowerCase(), known = rows.find((row) => same(row.dataset.bankPick, q));
        const near = known ? [] : rows.filter((row) => row.dataset.words.includes(q))
          .sort((a, b) => b.dataset.words.startsWith(q) - a.dataset.words.startsWith(q)).slice(0, 4);  // the best four
        rows.forEach((row) => { row.hidden = !near.includes(row); });
        near.forEach((row) => row.parentElement.append(row));
        kinds.hidden = Boolean(known) || near.length > 0 || !q;
        if (known) $(`[value="${known.dataset.kind}"]`, kinds).checked = true;
        find.required = other.checked;
      };
      rows.forEach((row) => row.addEventListener("click", () => { find.value = row.dataset.bankPick; find.dispatchEvent(new Event("input", { bubbles: true })); }));
      $("[data-bank-back]").addEventListener("click", () => {
        find.value = ""; other.checked = false; look(); sign.textContent = own;
      });
      bank.addEventListener("input", look); look();
    }

    // The sun stands over the day you choose.
    const days = $("[data-days]"), sun = $(".nile .orb"), day = $("[data-sun-day]");
    const shine = () => {
      const chosen = Number($("input:checked", days)?.value || 0);
      if (!chosen) return;
      const part = (chosen - 1) / 30, x = -148 + part * 296, y = -58 - Math.sin(part * Math.PI) * 72;
      for (const [el, names] of [[sun, ["--x", "--y"]], [day, ["--sx", "--sy"]]]) { el.style.setProperty(names[0], `${x}px`); el.style.setProperty(names[1], `${y}px`); }
      day.textContent = String(chosen);
    };
    if (days) { days.addEventListener("change", shine); shine(); }

    // Commas while a whole amount is typed; the server reads the figure either way.
    all("[data-amount]").forEach((input) => input.addEventListener("input", () => {
      if (/^[\d,]+$/.test(input.value) && input.selectionStart === input.value.length) input.value = input.value.replaceAll(",", "").replace(/\B(?=(\d{3})+$)/g, ",");
    }));
    if ($('[data-signal="on"]')) $(".nile .signal")?.classList.add("is-on");
  });
})();
