// Ask AI: the server builds one Excel file from this profile's own figures, with the question on its first sheet. This
// script saves it, or on the phone hands it to the app the person picks, and copies the one line to paste if that app
// asks what to do with the file. It runs the window on every analysis tab and the Settings page (partials/ask_ai.html).
// Nothing is sent anywhere but this device's own server.
(() => {
  if (window.lightningAskAI) return;          // a page that includes the script twice loads it once
  window.lightningAskAI = true;
  const t = (text, values) => window.lightningT(text, values);

  // The clipboard needs a secure page; where it is missing the text goes through a temporary box that is removed at once.
  async function copy(text, host) {
    if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); return; }
    const box = document.createElement('textarea');
    box.value = text; box.setAttribute('aria-hidden', 'true'); box.style.position = 'fixed'; box.style.opacity = '0';
    host.appendChild(box); box.select();
    try { if (!document.execCommand('copy')) throw new Error('Copy unavailable'); } finally { box.remove(); }
  }

  function download(blob, name) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url; link.download = name; link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function bind(root) {
    if (root.dataset.askBound) return;          // set up once, even after a save swaps the page in place
    const form = root.querySelector('[data-ask-form]');
    if (!form) return;
    root.dataset.askBound = '1';
    const sent = root.querySelector('[data-ask-sent]');
    const line = form.dataset.line;
    const buttons = [...form.querySelectorAll('button')];
    const say = (text) => root.querySelectorAll('[data-ask-status]').forEach((status) => { status.textContent = text; });

    // The person's own question: the row opens and waits for it.
    const question = form.querySelector('[data-ask-question]');
    form.querySelectorAll('[name=other], [name=topic]').forEach((choice) => choice.addEventListener('change', () => {
      say('');
      const own = form.elements.topic.value === 'other' && form.elements.other.value === 'own';
      if (own) { question.open = true; question.querySelector('textarea').focus(); }
    }));

    // How the file left: 'shared' or 'offered' (the phone's app took it) or 'saved' (the browser did).
    async function prepare(share) {
      say(t('Preparing…'));
      buttons.forEach((b) => { b.disabled = true; });
      try {
        const fields = new URLSearchParams(new FormData(form));
        if (share) fields.set('as', 'share');
        const response = await fetch(form.action, { method: 'POST', body: fields, headers: { 'X-Requested-With': 'fetch' } });
        if (!response.ok) throw new Error(await response.text());
        const shared = response.headers.get('X-Lightning-Shared');
        const offered = response.headers.get('X-Lightning-Offered');
        if (shared || offered) return { how: shared ? 'shared' : 'offered', name: decodeURIComponent(shared || offered) };
        const name = ((response.headers.get('Content-Disposition') || '').match(/filename="?([^";]+)"?/i) || [])[1] || 'lightning.xlsx';
        download(await response.blob(), name);
        return { how: 'saved', name };
      } finally {
        buttons.forEach((b) => { b.disabled = false; });
      }
    }

    async function run(share) {
      try {
        const file = await prepare(share);
        say(file.how === 'saved' ? t('Saved {name}.', file) : file.how === 'offered' ? t('Choose where to save {name}.', file) : '');
        if (file.how === 'shared' && sent) { form.hidden = true; sent.hidden = false; sent.querySelector('h3').focus(); }
      } catch (error) { say(t(error.message || 'Could not prepare the file.')); }
    }

    form.addEventListener('submit', (event) => event.preventDefault());
    form.querySelector('[data-ask-save]')?.addEventListener('click', () => run(false));
    form.querySelector('[data-ask-share]')?.addEventListener('click', () => {
      copy(line, form).catch(() => {});         // before the wait: a copy needs the tap that asked for it
      run(true);
    });
    root.querySelectorAll('[data-ask-copy]').forEach((button) => button.addEventListener('click', async () => {
      try { await copy(line, button.parentElement); say(t('Copied.')); } catch (_) { say(t('Copying was blocked. Select the line and copy it.')); }
    }));
    const back = () => { say(''); form.hidden = false; if (sent) sent.hidden = true; };
    root.querySelector('[data-ask-done]')?.addEventListener('click', () => { back(); if (root.matches('dialog')) root.close(); });
    root.addEventListener('close', back);
  }

  function start() {
    document.querySelectorAll('[data-ask-ai]').forEach(bind);
    document.querySelectorAll('[data-ask-open]:not([data-ask-bound])').forEach((button) => {
      button.dataset.askBound = '1';
      const dialog = button.nextElementSibling;
      if (!dialog || !dialog.matches('dialog[data-ask-ai]')) return;
      button.addEventListener('click', () => dialog.showModal());
      dialog.querySelector('[data-ask-close]')?.addEventListener('click', () => dialog.close());
      dialog.addEventListener('click', (event) => { if (event.target === dialog) dialog.close(); });
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
  document.addEventListener('lightning:page', start);
})();
