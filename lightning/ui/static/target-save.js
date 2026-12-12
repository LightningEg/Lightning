// One writer per table. A refresh can replace the controls only after all edits have settled.
const targetTables = new WeakMap();
function bindTargetSave(form) {
  const box = form.closest(".targets");
  const input = form.elements.target_weight;
  if (!box || !input || form.dataset.bound) return;
  form.dataset.bound = "1";
  setupMoneyInput(input);
  if (!targetTables.has(box)) targetTables.set(box, { saved: new Map(), busy: false });
  const table = targetTables.get(box);
  table.saved.set(form, input.value);
  const status = box.querySelector(".save-state");
  const dirty = () => [...table.saved.keys()].find(row => table.saved.get(row) !== row.elements.target_weight.value);
  const save = async () => {
    if (table.busy || !box.isConnected || (!dirty() && !table.retry)) return;
    table.busy = true;
    status.textContent = t("Saving…");
    try {
      while (box.isConnected) {
        const row = dirty();
        if (row) {
          const field = row.elements.target_weight;
          if (!field.checkValidity()) {
            showFieldError(field);
            status.textContent = t("Could not save. Correct the value and retry.");
            return;
          }
          const sent = field.value;
          const data = new URLSearchParams(new FormData(row));
          data.set("target_weight", sent.trim().replace("%", ""));
          const response = await fetch(row.action, {method:"POST", body:data, headers:{"X-Requested-With":"fetch"}});
          if (response.status === 400) {
            if (field.value !== sent) continue;
            status.textContent = t(await response.text());
            return;
          }
          if (response.status !== 204) throw new Error();
          table.saved.set(row, sent);
          continue;
        }
        const response = await fetch(box.dataset.targetsSrc);
        if (!response.ok) throw new Error();
        const holder = document.createElement("div");
        holder.innerHTML = await response.text();
        if (dirty()) continue;
        const next = holder.querySelector(".targets");
        if (!next) throw new Error();
        const active = document.activeElement;
        const focus = box.contains(active) && active !== input ? active.form : form;
        const fields = [...next.querySelectorAll("[data-target-save]")];
        const at = fields.findIndex(r => r.elements.bucket.value === focus?.elements.bucket.value);
        const advance = focus === form && active === input;
        box.replaceWith(next);
        next.querySelector(".save-state").textContent = t("Saved");
        if (active === document.body || box.contains(active)) {
          fields[advance || active === document.body ? at + 1 : at]?.elements.target_weight.focus();
        }
        return;
      }
    } catch {
      table.retry = true;
      status.textContent = t("Could not save. Check your connection and try again.");
    } finally {
      table.busy = false;
    }
  };
  input.addEventListener("keydown", event => {
    if (event.key === "Enter") { event.preventDefault(); save(); }
  });
  input.addEventListener("blur", save);
  form.addEventListener("submit", event => { event.preventDefault(); save(); });
}
