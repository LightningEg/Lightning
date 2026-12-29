// The four numbers (partials/four_field.html): one field, drawn as four boxes. The browser checks the length; which four
// are too easy is the server's answer.
document.querySelectorAll("[data-four]").forEach((four) => {
  const input = four.querySelector("input"), boxes = [...four.querySelectorAll("i")];
  const digit = (char) => { const at = "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹".indexOf(char); return at < 0 ? char : String(at % 10); };
  const draw = () => {
    const value = [...input.value].map(digit).filter((char) => char >= "0" && char <= "9").join("").slice(0, 4);
    if (value !== input.value) input.value = value;
    boxes.forEach((box, i) => { box.textContent = value[i] || ""; box.classList.toggle("is-next", i === Math.min(value.length, 3)); });
  };
  four.classList.add("is-drawn");
  input.addEventListener("input", draw);
  draw();
});
