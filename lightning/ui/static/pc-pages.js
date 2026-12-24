// V2 on the PC (ui/pc.py): the sheets stand in two columns; each goes under the shorter one, in reading order, so neither
// column ends far below the other. Without this script they alternate (river-pc.css).
(() => {
  const place = () => {
    for (const stack of document.querySelectorAll(".rv-wide .rv-stack")) {
      const depth = { start: 0, end: 0 };
      for (const sheet of stack.querySelectorAll(":scope > .rv-s")) {
        const side = depth.end < depth.start ? "end" : "start";
        if (sheet.dataset.side !== side) sheet.dataset.side = side;
        depth[side] += sheet.offsetHeight + 16;
      }
    }
  };
  place();
  if (document.fonts) document.fonts.ready.then(place);
  addEventListener("resize", place);
  document.addEventListener("lightning:refreshed", place);
  document.addEventListener("toggle", (event) => { if (!event.target.matches(".phone-sheet-row")) place(); }, true);
})();
