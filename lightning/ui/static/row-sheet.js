// A row's sheet (phone/partials/sheet.html) closes with its Done button or with a tap outside it.
document.addEventListener("click", (event) => {
  const target = event.target;
  if (!target.closest) return;
  const done = target.closest("[data-sheet-close]");
  if (done) { event.preventDefault(); const row = done.closest("details"); if (row) row.open = false; return; }  // a dialog closes itself (app.js)
  const open = document.querySelector(".phone-sheet-row[open]");
  // A popup, the calendar, the month list or a field's list of choices floats over the sheet and takes its own taps.
  if (!open || target.closest('#app-popup, dialog, .date-popup, .month-popup, [role="listbox"]')) return;
  const popupLink = target.closest(".phone-sheet-panel [data-popup-open]");
  if (popupLink) { open.open = false; return; }                 // the popup replaces the sheet; the click goes on
  if (target.closest(".phone-sheet-panel")) return;
  if (target.closest("summary") === open.querySelector(":scope > summary")) return;  // its own row toggles it
  event.preventDefault();
  event.stopPropagation();
  open.open = false;
}, true);

// On the PC a sheet is a dialog in the middle of the window: Escape closes it, and its row has the focus again.
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape" || document.querySelector("dialog[open]")) return;
  const open = document.querySelector(".phone-sheet-row[open]");
  if (!open) return;
  event.preventDefault();
  open.open = false;
  open.querySelector(":scope > summary").focus();
});
