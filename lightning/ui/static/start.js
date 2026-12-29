/* The start page (NF-4O): cards open in place, menus and dialogs, and the find screens' search that goes on by itself (BT-4O).
   Without it every card is still a link to its own screen. */
'use strict';
(() => {
  const phone = document.documentElement.classList.contains('phone');
  const opens = document.querySelectorAll('[data-open]');

  const showCard = (card, open) => {
    card.classList.toggle('is-open', open);
    card.querySelector('.start-body').hidden = !open;
    card.querySelector('[data-pick]').setAttribute('aria-expanded', String(open));
  };
  document.querySelectorAll('[data-pick]').forEach(pick => pick.addEventListener('click', event => {
    event.preventDefault();
    const card = pick.closest('[data-card]');
    const open = !card.classList.contains('is-open');
    document.querySelectorAll('[data-card]').forEach(other => showCard(other, other === card && open));
    if (open && !phone) card.querySelector('input[type=password]')?.focus();
  }));

  // Opening a profile takes a second or two: on the phone the working boat sails at the top from the press until
  // the next page is here (guideline C02.7). It says so at once, since opening is never quick. A refused password is a new page, without it.
  const working = document.querySelector('[data-gate-working]');
  const sail = on => {
    if (!working) return;
    working.closest('.gate').classList.toggle('is-opening', on);
    const said = document.createElement('span');   // for a screen reader; the eye gets the boat alone
    said.className = 'start-sr'; said.textContent = working.dataset.gateWorking;
    working.replaceChildren(...(on ? [sayMark('working'), said] : []));
  };
  const OPENS = /^\/profiles\/(unlock|unlock\/fingerprint|borrowed|recover|welcome)$/;
  const opening = () => {
    if (phone) document.activeElement?.blur();   // the phone's keyboard goes, and the bar it covered is back
    sail(true);
    setTimeout(sail, 20000, false);   // a page that never comes: with the button, in app.js
  };
  document.addEventListener('submit', event => {
    if (!event.defaultPrevented && event.target.closest('.gate') && OPENS.test(new URL(event.target.action, location.href).pathname)) opening();
  });
  window.addEventListener('pageshow', event => { if (event.persisted) sail(false); });

  // The fingerprint is asked for without a tap, once, as soon as the login screen is in front of someone (gate.css).
  const ask = document.querySelector('form[data-ask]');
  const prompt = () => {
    if (!ask || document.visibilityState !== 'visible') return;
    document.removeEventListener('visibilitychange', prompt);
    opening();   // sent by code, so no submit event says it
    ask.submit();
  };
  document.addEventListener('visibilitychange', prompt);
  prompt();

  const place = (menu, button) => {  // the PC's menu hangs from its button; the phone's rises from the bottom (CSS)
    if (phone) return;
    const at = button.getBoundingClientRect(), box = menu.getBoundingClientRect();
    const rtl = document.documentElement.dir === 'rtl';
    const left = rtl ? at.left : at.right - box.width;
    menu.style.left = `${Math.max(12, Math.min(left, innerWidth - box.width - 12))}px`;
    menu.style.right = 'auto';  // else a right-to-left page keeps the dialog's own right edge
    menu.style.top = `${at.bottom + box.height + 12 > innerHeight ? Math.max(12, at.top - box.height - 6) : at.bottom + 6}px`;
  };
  opens.forEach(button => button.addEventListener('click', () => {
    const target = document.getElementById(button.dataset.open);
    button.closest('dialog')?.close();
    target.showModal();
    if (button.hasAttribute('data-anchor')) place(target, button);
  }));
  document.querySelectorAll('dialog').forEach(dialog => dialog.addEventListener('click', event => {
    if (event.target.closest('[data-close]')) return dialog.close();
    if (event.target !== dialog) return;
    const box = dialog.getBoundingClientRect();  // a press outside closes it, never one on its own padding
    if (event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom) dialog.close();
  }));
  document.querySelector('dialog[data-show]')?.showModal();

  // A new device asks for its digits and the password on the next page, so the password waits until then.
  document.querySelectorAll('[data-password]').forEach(box => {
    const form = box.closest('form'), field = box.querySelector('input'), go = form.querySelector('[data-fresh]');
    const move = go?.textContent;
    const show = () => {
      const fresh = form.querySelector('[data-new]')?.checked || false;
      box.hidden = fresh;
      field.required = !fresh;
      if (go) go.textContent = fresh ? go.dataset.fresh : move;
    };
    form.addEventListener('change', show);
    show();
  });
  document.querySelectorAll('[data-busy-form]').forEach(form => form.addEventListener('submit', () => {
    const button = form.querySelector('button[type=submit]');
    if (button) { button.setAttribute('aria-busy', 'true'); setTimeout(() => { button.disabled = true; }); }
  }));
  const toast = document.querySelector('[data-toast]');
  toast?.querySelector('[data-toast-close]')?.addEventListener('click', () => toast.remove());
  if (toast) setTimeout(() => { if (!toast.matches(':focus-within, :hover')) toast.remove(); }, 12000);

  // This PC waits for the Yes on the phone: once it is answered, the same address leads on.
  const joining = document.querySelector('[data-joining]');
  if (joining) setInterval(async () => {
    try {
      const response = await fetch(joining.dataset.joining, {credentials: 'same-origin', cache: 'no-store'});
      if (response.ok && !response.redirected && (await response.json()).state !== 'waiting') window.location.reload();
    } catch (_) { /* the next look tries again */ }
  }, 700);

  // The search goes on while a find screen is open. What is being typed is never replaced.
  const near = document.querySelector('[data-nearby]');
  if (!near) return;
  let busy = false;
  const typing = () => near.contains(document.activeElement) && document.activeElement.matches('input')
    || [...near.querySelectorAll('input:not([type=hidden]):not([type=radio])')].some(field => field.value !== field.defaultValue);
  const look = async () => {
    if (busy || document.visibilityState !== 'visible' || typing() && near.querySelector('form')) return;
    busy = true;
    try {
      const response = await fetch(near.dataset.nearby, {credentials: 'same-origin', cache: 'no-store'});
      if (!response.ok || response.redirected) return;
      const next = new DOMParser().parseFromString(await response.text(), 'text/html').querySelector('[data-found]');
      const shown = near.querySelector('[data-found]');
      if (next && next.dataset.found !== shown.dataset.found && !(typing() && near.querySelector('form'))) {
        shown.replaceWith(document.importNode(next, true));
        if (!phone) near.querySelector('.find-digits')?.focus();
      }
    } catch (_) { /* the next look tries again */ }
    finally { busy = false; }
  };
  setInterval(look, 1200);
  document.addEventListener('visibilitychange', look);
})();
