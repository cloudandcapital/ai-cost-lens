// Buttons can be visible before app.js is ready. Replay only the most recent choice.
(() => {
  let pending;
  let originalLabel;

  function clear() {
    if (!pending) return;
    pending.removeAttribute("aria-busy");
    if (pending.id === "welcome-example") pending.firstChild.textContent = originalLabel;
    pending = null;
  }

  function remember(event) {
    const target = event.target.closest("a, button, input");
    if (!target || target === pending) return;
    clear();
    if (!target.matches("#welcome-example, #welcome-compare, #welcome-spending")) return;
    pending = target;
    pending.setAttribute("aria-busy", "true");
    if (pending.id === "welcome-example") {
      originalLabel = pending.firstChild.textContent;
      pending.firstChild.textContent = "Loading example… ";
    }
  }

  document.addEventListener("click", remember, true);
  window.finishLensStartup = () => {
    document.removeEventListener("click", remember, true);
    delete window.finishLensStartup;
    const choice = pending;
    clear();
    choice?.click();
  };
})();
