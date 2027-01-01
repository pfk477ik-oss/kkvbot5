document.addEventListener("DOMContentLoaded", () => {
  const yearEl = document.getElementById("year");
  if (yearEl) {
    yearEl.textContent = new Date().getFullYear();
  }

  const themeToggle = document.getElementById("theme-toggle");
  if (themeToggle) {
    themeToggle.addEventListener("click", () => {
      document.body.classList.toggle("dark");
    });
  }

  const form = document.getElementById("contact-form");
  const statusEl = document.getElementById("form-status");
  if (form && statusEl) {
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      const name = document.getElementById("name")?.value.trim() || "صديقي";
      statusEl.textContent = `شكراً ${name}، تم استلام رسالتك بنجاح (نموذج تجريبي).`;
      form.reset();
    });
  }
});
