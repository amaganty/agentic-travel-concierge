// Intentionally minimal.
// Keep JS lean until we wire real agent flows and async UI updates.

(function () {
  // Prevent accidental double-submit
  const forms = document.querySelectorAll("form");
  forms.forEach((f) => {
    f.addEventListener("submit", () => {
      const btn = f.querySelector("button[type='submit']");
      if (btn) {
        btn.disabled = true;
        btn.textContent = "Working...";
      }
    });
  });
})();
