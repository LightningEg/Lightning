// Command bar: Ctrl-K (Cmd-K on a Mac), or Search in the sidebar. One field over the app's one search
// (/search, ranked in Python), grouped by type as on the Search page. Arrows move, Enter opens the
// highlighted result, Escape or a click outside closes it.
function initCommandBar() {
  const bar = document.getElementById("command-bar");
  if (!bar) return;
  const field = bar.querySelector(".command-input"), list = bar.querySelector(".command-results");
  const groups = { Transaction: "Transaction", Page: "Pages", Action: "Actions", Account: "Accounts",
    Person: "People", Reserve: "Reserves", Counterparty: "Payees", Category: "Categories", Investment: "Investments", Tag: "Tags", Search: "Transactions" };
  let results = [], options = [], active = 0, renderedQuery = null;
  let waiting = null, controller = null, timer = null;
  const highlight = (index) => {
    options[active]?.classList.remove("is-active");
    options[active]?.setAttribute("aria-selected", "false");
    active = index;
    options[active]?.classList.add("is-active");
    options[active]?.setAttribute("aria-selected", "true");
    field.setAttribute("aria-activedescendant", options[active]?.id || "");
  };
  const paint = () => {
    const fragment = document.createDocumentFragment();
    options = [];
    let kind = "";
    results.forEach((row, index) => {
      if (row.kind !== kind) {
        kind = row.kind;
        const head = document.createElement("div");
        head.className = "pick-group";
        head.textContent = t(groups[kind] || kind);
        fragment.append(head);
      }
      const option = document.createElement("a");
      option.className = "pick-option command-option";
      option.href = row.href;
      option.id = `command-option-${index}`;
      option.setAttribute("role", "option");
      option.setAttribute("aria-selected", "false");
      const name = document.createElement("span");
      name.textContent = row.label;
      option.append(name);
      if (row.context) {
        const context = document.createElement("small");
        context.className = "command-context";
        context.textContent = row.context;
        option.append(context);
      }
      option.addEventListener("mousemove", () => { if (active !== index) highlight(index); });
      option.addEventListener("click", (event) => {
        event.preventDefault();
        if (renderedQuery === field.value) go(row);
      });
      options.push(option);
      fragment.append(option);
    });
    list.replaceChildren(fragment);
    highlight(0);
  };
  const cancel = () => {
    clearTimeout(timer);
    controller?.abort();
    controller = null;
    waiting = null;
  };
  const ask = () => {
    cancel();
    const query = field.value;
    const request = controller = new AbortController();
    waiting = fetch(`/search?format=json&q=${encodeURIComponent(query)}`, { signal: request.signal })
      .then((response) => response.ok ? response.json() : null)
      .then((data) => {
        if (!data || request.signal.aborted || !bar.open || field.value !== query) return false;
        results = data.results || [];
        renderedQuery = query;
        paint();
        return true;
      }).catch(() => false);
    return waiting;
  };
  const go = (row) => {
    if (!row) return;
    bar.close();
    if (row.action === "privacy") window.lightningPrivacy?.toggle();
    else if (row.popup) {  // a typed entry (3G7) opens its sheet over the page, as Add does
      const link = document.createElement("a");
      link.href = row.href; link.setAttribute("data-popup-open", ""); link.hidden = true;
      document.body.append(link); link.click(); link.remove();
    }
    else location.href = row.href;
  };
  const open = () => {
    if (bar.open) return;
    field.value = "";
    renderedQuery = null;
    results = [];
    paint();
    bar.showModal();
    field.focus();
    ask();
  };
  document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey && event.key.toLowerCase() === "k") {
      event.preventDefault();
      if (bar.open) bar.close(); else open();
    }
  });
  document.querySelectorAll("[data-command-open]").forEach((link) =>
    link.addEventListener("click", (event) => { event.preventDefault(); open(); }));
  field.addEventListener("input", () => { cancel(); timer = setTimeout(ask, 120); });
  field.addEventListener("keydown", async (event) => {
    if (event.key === "Escape") {
      event.preventDefault();
      bar.close();
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (!results.length) return;
      highlight((active + (event.key === "ArrowDown" ? 1 : -1) + results.length) % results.length);
      options[active]?.scrollIntoView({ block: "nearest" });
    } else if (event.key === "Enter") {
      event.preventDefault();
      const request = waiting || ask();
      if (await request && request === waiting && bar.open && renderedQuery === field.value) go(results[active]);
    }
  });
  bar.addEventListener("close", () => { if (!bar.open) cancel(); });
  bar.addEventListener("click", (event) => { if (event.target === bar) bar.close(); });
}
