// One immutable form snapshot for preview and submission. The server rechecks the affected rows.
function bindReplacement(form, selected) {
  if (!form) return;
  let busy = false;
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy || (selected && !selected().length)) return;
    busy = true;
    const snapshot = () => {
      const body = new URLSearchParams(new FormData(form));
      selected?.().forEach((id) => body.append("txn_ids", id));
      return body;
    };
    const body = snapshot();
    const notice = (title, message = "") => window.ask({ title, message, ok: t("OK"), cancel: t("Close") });
    try {
      const response = await fetch(form.action + "/preview", { method: "POST", body });
      if (!response.ok) throw new Error();
      const plan = await response.json();
      if (snapshot().toString() !== body.toString()) return await notice(t("The entries changed. Check them again."));
      if (!plan.count) return await notice(t("Nothing to replace"));
      const title = selected ? t("Replace in {count} of {selected} selected rows?", plan)
        : t("Replace in {count} matching rows?", plan);
      const examples = plan.examples.map(([from, to]) => `${from || "—"} → ${to || "—"}`).join("\n");
      if (!await window.ask({ title, message: examples, ok: t("Replace"), tone: "warn" })) return;
      if (snapshot().toString() !== body.toString()) return await notice(t("The entries changed. Check them again."));
      body.set("preview", plan.preview);
      const post = document.createElement("form");
      post.method = "post";
      post.action = form.action;
      for (const [name, value] of body) {
        const input = document.createElement("input");
        Object.assign(input, {type: "hidden", name, value});
        post.append(input);
      }
      document.body.append(post);
      post.submit();
    } catch {
      await notice(t("Could not preview. Try again."));
    } finally {
      busy = false;
    }
  });
}
