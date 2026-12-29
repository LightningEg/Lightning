// Ask AI: the server builds one brief from this profile's own figures; this script copies it, shares it (phone) or saves
// it. It runs the Settings page's form and the Ask AI window that every analysis tab's header button opens
// (partials/ask_ai.html). The text is never put on the page, and nothing is sent anywhere but this device's own server.
(() => {
  if (window.lightningAskAI) return;          // a page that includes the script twice loads it once
  window.lightningAskAI = true;
  const t = (text, values) => window.lightningT(text, values);

  // The clipboard needs a secure page; where it is missing the text goes through a temporary box that is removed at once.
  async function copy(text) {
    if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); return; }
    const box = document.createElement('textarea');
    box.value = text; box.setAttribute('aria-hidden', 'true'); box.style.position = 'fixed'; box.style.opacity = '0';
    document.body.appendChild(box); box.select();
    try { if (!document.execCommand('copy')) throw new Error('Copy unavailable'); } finally { box.remove(); }
  }

  function save(brief) {
    const url = URL.createObjectURL(new Blob([brief.text], { type: 'text/markdown;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url; link.download = brief.name; link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function bind(root) {
    if (root.dataset.askBound) return;          // set up once, even after a save swaps the page in place
    root.dataset.askBound = '1';
    const form = root.querySelector('[data-ask-form]');
    if (!form) return;
    const status = root.querySelector('[data-ask-status]');
    const buttons = [...form.querySelectorAll('[data-ask-copy],[data-ask-save],[data-ask-share]')];
    const say = (text) => { status.textContent = text; };

    // To copy or share, the page asks for the words alone; to save, for a file, which the phone's app takes itself and
    // asks where to keep (runtime/phone_files.py), leaving this page an empty answer that names it.
    async function prepare(asText) {
      say(t('Preparing…'));
      buttons.forEach((b) => { b.disabled = true; });
      try {
        const fields = new URLSearchParams(new FormData(form));
        if (asText) fields.set('as', 'text');
        const response = await fetch(form.action, { method: 'POST', body: fields, headers: { 'X-Requested-With': 'fetch' } });
        if (!response.ok) throw new Error(await response.text());
        const offered = response.headers.get('X-Lightning-Offered');
        if (offered) return { offered: true, name: decodeURIComponent(offered) };
        const disposition = response.headers.get('Content-Disposition') || '';
        return {
          text: await response.text(),
          name: (disposition.match(/filename="?([^";]+)"?/i) || [])[1] || 'lightning-brief.md',
          tokens: Number(response.headers.get('X-Brief-Tokens') || 0).toLocaleString('en-US'),
          shown: response.headers.get('X-Brief-Rows') || '0',
          total: response.headers.get('X-Brief-Rows-Total') || '0',
        };
      } finally {
        buttons.forEach((b) => { b.disabled = false; });
      }
    }

    async function saveFile(done) {
      const brief = await prepare(false);
      if (brief.offered) { say(t('Choose where to save {name}.', brief)); return; }
      save(brief);
      say(t(done, brief));
    }

    form.querySelector('[data-ask-copy]')?.addEventListener('click', async () => {
      try {
        const brief = await prepare(true);
        try {
          await copy(brief.text);
          say(t('Copied. About {tokens} tokens, {shown} of {total} rows. Paste it into your AI tool.', brief));
        } catch (_) {
          await saveFile('Copying was blocked, so the file was saved instead: {name}.');
        }
      } catch (error) { say(t(error.message || 'Could not prepare the file.')); }
    });

    form.querySelector('[data-ask-save]')?.addEventListener('click', async () => {
      try {
        await saveFile('Saved {name}. About {tokens} tokens, {shown} of {total} rows.');
      } catch (error) { say(t(error.message || 'Could not prepare the file.')); }
    });

    // Share hands the brief to an AI app on the phone (Android's share sheet); it shows only where the device has one.
    const share = form.querySelector('[data-ask-share]');
    if (share && navigator.share) {
      share.hidden = false;
      share.addEventListener('click', async () => {
        try {
          const brief = await prepare(true);
          await navigator.share({ title: brief.name, text: brief.text });
          say(t('Shared. Paste or send it in your AI app.'));
        } catch (error) {
          if (error && error.name === 'AbortError') { say(''); return; }
          say(t(error.message || 'Could not prepare the file.'));
        }
      });
    }
  }

  function start() {
    document.querySelectorAll('[data-ask-ai]').forEach(bind);
    document.querySelectorAll('[data-ask-open]:not([data-ask-bound])').forEach((button) => {
      button.dataset.askBound = '1';
      const dialog = button.nextElementSibling;
      if (!dialog || !dialog.matches('dialog[data-ask-ai]')) return;
      button.addEventListener('click', () => { dialog.showModal(); dialog.querySelector('select')?.focus(); });
      dialog.querySelector('[data-ask-close]')?.addEventListener('click', () => dialog.close());
      dialog.addEventListener('click', (event) => { if (event.target === dialog) dialog.close(); });
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
  document.addEventListener('lightning:page', start);
})();
