// Preserve malformed input for correction. Arithmetic and final validation stay on the server.
function bindMoneyFormat(input) {
  let formatted = "";
  let editingGrouped = false;
  input.addEventListener("beforeinput", (event) => {
    // Only commas inserted by this formatter may be regrouped while typing more digits.
    editingGrouped = input.value === formatted && formatted.includes(",") &&
      (event.inputType.startsWith("delete") || (event.inputType === "insertText" && /^[0-9]$/.test(asciiDigits(event.data))));
  });
  input.addEventListener("input", () => {
    const regroup = editingGrouped;
    editingGrouped = false;
    formatted = "";
    input.setCustomValidity("");
    input.removeAttribute("aria-invalid");
    if (isSum(input.value)) return;  // a sum stays exactly as typed until it is worked out
    const before = asciiDigits(input.value).replace(/[−–]/g, "-");
    const caret = input.selectionStart ?? before.length;
    const raw = before.replace(/,/g, "");
    if (!/^[+-]?\d*(?:\.\d*)?$/.test(raw) ||
        (before.includes(",") && !regroup && !/^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d*)?$/.test(before))) {
      input.setCustomValidity(t(before.includes(",") ? "Use a dot for decimals, for example 12.5." : "Enter a valid number."));
      input.setAttribute("aria-invalid", "true");
      return;
    }
    const charactersBeforeCaret = before.slice(0, caret).replace(/,/g, "").length;
    const sign = raw.startsWith("-") ? "-" : "";
    const unsigned = raw.replace(/-/g, "");
    const decimalAt = unsigned.indexOf(".");
    const whole = decimalAt < 0 ? unsigned : unsigned.slice(0, decimalAt);
    const fraction = decimalAt < 0 ? null : unsigned.slice(decimalAt + 1);
    const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    formatted = input.value = sign + grouped + (fraction !== null ? "." + fraction : "");
    if (document.activeElement === input) {
      let seen = 0, next = 0;
      while (next < input.value.length && seen < charactersBeforeCaret) {
        if (input.value[next] !== ",") seen++;
        next++;
      }
      input.setSelectionRange(next, next);
    }
  });
}
