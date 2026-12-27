(() => {
  const board = document.querySelector("[data-move-board]");
  const input = document.querySelector("#move");
  const promotion = document.querySelector("#promotion");
  const announcement = document.querySelector("#board-announcement");
  const help = document.querySelector("[data-board-help]");
  if (!board || !input || !promotion || !announcement) return;
  const squares = Array.from(board.querySelectorAll("button[data-square]"));
  if (squares.length !== 64) return;
  let tabStop = squares[0];
  let selected = null;
  squares.forEach((square) => { square.hidden = false; });
  board.querySelectorAll("[data-square-static]").forEach((item) => { item.hidden = true; });
  tabStop.tabIndex = 0;
  if (help) help.hidden = false;
  function setTabStop(square) {
    if (tabStop === square) return;
    tabStop.tabIndex = -1;
    tabStop = square;
    tabStop.tabIndex = 0;
  }
  function clearSelection() {
    if (selected) selected.setAttribute("aria-pressed", "false");
    selected = null;
  }
  function choose(square) {
    if (!selected) {
      input.value = "";
      promotion.value = "";
      selected = square;
      square.setAttribute("aria-pressed", "true");
      announcement.textContent = "Selected " + square.dataset.square + ". Choose a destination.";
      return;
    }
    input.value = selected.dataset.square + square.dataset.square;
    clearSelection();
    announcement.textContent = "Move " + input.value + " selected. Choose promotion if needed, then play move.";
  }
  input.addEventListener("input", () => {
    promotion.value = "";
    clearSelection();
    announcement.textContent = "";
  });
  board.addEventListener("focusin", (event) => {
    if (squares.includes(event.target)) setTabStop(event.target);
  });
  board.addEventListener("click", (event) => {
    const square = event.target.closest("button[data-square]");
    if (!square || !board.contains(square)) return;
    setTabStop(square);
    square.focus();
    choose(square);
  });
  function horizontalIndex(key, index) {
    if (key === "ArrowRight" && index % 8 < 7) return index + 1;
    if (key === "ArrowLeft" && index % 8 > 0) return index - 1;
    return null;
  }
  function nextIndex(key, index) {
    if (key === "ArrowDown" && index < 56) return index + 8;
    if (key === "ArrowUp" && index >= 8) return index - 8;
    return horizontalIndex(key, index);
  }
  function navigate(event, square) {
    const next = nextIndex(event.key, squares.indexOf(square));
    if (next === null) return;
    event.preventDefault();
    setTabStop(squares[next]);
    squares[next].focus();
  }
  board.addEventListener("keydown", (event) => {
    const square = event.target.closest("button[data-square]");
    if (!square) return;
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      if (!event.repeat) choose(square);
      return;
    }
    if (event.key === "Escape" && selected) {
      event.preventDefault();
      promotion.value = "";
      clearSelection();
      announcement.textContent = "Selection cleared.";
      return;
    }
    navigate(event, square);
  });
})();
