/* Pays back (NF-12AT): money in, in an expense category, offers that category's expenses that are not paid back yet, on
   the phone's Add sheet, in the PC's Add transaction and in a saved payment's own sheet. The list, the line, the total,
   what is left to pick (NF-12BE) and the button's words come from the server (partials/pays_back_choices.html); this
   only asks for them and shows them. */
// The ticked expenses, in the order they were ticked: the list knows the order it was drawn with, a new tick is last.
const paysTicked = (list) => {
  const order = (list.querySelector('[name="pays_order"]')?.value || "").split(",");
  const place = (id) => (order.includes(id) ? order.indexOf(id) : order.length);
  return [...list.querySelectorAll('input[type="hidden"][name="pays_back"], input:checked')].map((box) => box.value).sort((a, b) => place(a) - place(b));
};
// Draws the server's rows in place: the scroll, the focus and an open Other stay as they were.
const paysDraw = (root, list, body) => {
  const place = list.scrollTop, open = list.querySelector(".pays-other")?.open;
  const focused = list.contains(document.activeElement) ? document.activeElement.value : "";
  list.innerHTML = body;
  const other = list.querySelector(".pays-other");
  if (other && open) other.open = true;
  list.scrollTop = place;
  if (focused) list.querySelector(`input[value="${focused}"]:not([type="hidden"])`)?.focus({ preventScroll: true });
  const balance = root.querySelector("[data-pays-balance]"), now = list.querySelector("[data-pays-balance-now]");
  if (balance) balance.innerHTML = now ? now.innerHTML : "";
  return list.querySelector("[data-pays-choices]");
};
const paysAsk = async (url, query) => {
  const response = await fetch(`${url}?${query}`, { credentials: "same-origin", headers: { "X-Requested-With": "fetch" } });
  return response.ok ? response.text() : null;
};
// A saved payment's sheet: each tick asks again for the rows and what is left.
let paysSerial = 0;
document.addEventListener("change", async (event) => {
  const form = event.target.name === "pays_back" && event.target.closest("[data-pays-form]");
  if (!form) return;
  const list = form.querySelector("[data-pays-list]"), mine = ++paysSerial;
  try {
    const body = await paysAsk(form.dataset.paysForm, new URLSearchParams(paysTicked(list).map((id) => ["pays_back", id])));
    if (body === null || mine !== paysSerial || !form.isConnected) return;
    const found = paysDraw(form, list, body), save = form.querySelector("[data-pays-save]");
    if (found && save) save.textContent = found.dataset.save;
  } catch (_) { /* saving still checks the choice */ }
});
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
    if (!asked || asked.split(" ")[0] === select.value) paysTicked(list).forEach((id) => query.append("pays_back", id));
    try {
      const body = await paysAsk(pays.dataset.paysBack, query);
      if (body === null || mine !== serial || !form.isConnected) return;
      asked = scope;
      const found = paysDraw(pays, list, body);
      pays.hidden = !found;
      if (!found) { pays.open = false; return; }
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
