/* Pays back (NF-12AT): money in, in an expense category, offers that category's expenses that are not paid back yet, on
   the phone's Add sheet and in the PC's Add transaction. The list, the line, the total and the button's words come from
   the server (partials/pays_back_choices.html); this only asks for them and shows them. */
window.lightningPaysBack = (form) => {
  const pays = form.querySelector("[data-pays-back]");
  const select = form.querySelector('select[name="category_id"]');
  if (!pays || !select || pays.dataset.paysReady) return;
  pays.dataset.paysReady = "1";
  const amount = form.querySelector('[name="amount"]');
  const kind = () => (form.querySelector('[name="kind"]:checked') || {}).value;
  const list = pays.querySelector("[data-pays-list]");
  const say = (name, words) => { const part = pays.querySelector(`[data-pays-${name}]`); if (part) { part.textContent = words; part.hidden = !words; } };
  let serial = 0, timer = 0, asked = "";
  const ask = async () => {
    const day = form.querySelector('[name="date"]');
    const wanted = kind() === "in" && select.value && day && day.value;
    const scope = wanted ? `${select.value} ${day.value}` : "";
    const mine = ++serial;
    if (!wanted) { pays.hidden = true; pays.open = false; list.replaceChildren(); asked = ""; return; }
    const query = new URLSearchParams({ category_id: select.value, date: day.value, amount: (amount && amount.value) || "" });
    // Another category starts with nothing ticked; the same one keeps its ticks.
    if (!asked || asked.split(" ")[0] === select.value) list.querySelectorAll('input[type="hidden"], input:checked').forEach((box) => query.append("pays_back", box.value));
    try {
      const response = await fetch(`${pays.dataset.paysBack}?${query}`, { credentials: "same-origin", headers: { "X-Requested-With": "fetch" } });
      if (!response.ok) return;
      const body = await response.text();
      if (mine !== serial || !form.isConnected) return;
      const place = list.scrollTop, focused = list.contains(document.activeElement) ? document.activeElement.value : "";
      list.innerHTML = body;
      asked = scope;
      const found = list.querySelector("[data-pays-choices]");
      pays.hidden = !found;
      if (!found) { pays.open = false; return; }
      list.scrollTop = place;
      if (focused) list.querySelector(`input[value="${focused}"]`)?.focus({ preventScroll: true });
      say("title", found.dataset.title);
      say("line", found.dataset.line);
      say("total", found.dataset.total);
      say("done", found.dataset.button);
    } catch (_) { /* the entry saves without a link; the Reimbursements page offers it again */ }
  };
  const later = (event) => {
    if (event && event.target.name && !["kind", "category_id", "date", "amount", "pays_back"].includes(event.target.name)) return;
    clearTimeout(timer);
    timer = setTimeout(ask, event && event.target.name === "amount" ? 250 : 0);
  };
  form.addEventListener("change", later);
  form.addEventListener("input", later);
  setTimeout(ask, 0);  // after the pickers have been drawn
};
