// Thème clair, sombre or « système » (celui of l'appareil).
// Chargé in <head> without defer : data-theme is posé before the first display.
// the choix is gardé in this navigateur (localStorage) ; the couleurs are in
// static/src/input.css, sous :root[data-theme="dark"].
(function () {
  const CLE = "pfe-theme";
  const systeme = window.matchMedia("(prefers-color-scheme: dark)");

  function lireChoix() {
    try {
      const choix = localStorage.getItem(CLE);
      return choix === "clair" || choix === "sombre" ? choix : "systeme";
    } catch {
      return "systeme"; // stockage bloqué by the navigateur
    }
  }

  let choix = lireChoix();

  function appliquer() {
    const sombre = choix === "sombre" || (choix === "systeme" && systeme.matches);
    document.documentElement.dataset.theme = sombre ? "dark" : "light";
    // Barre du navigateur sur téléphone
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", sombre ? "#242424" : "#1e2a5a");
    document.querySelectorAll("[data-theme-choix]").forEach((b) => {
      b.setAttribute("aria-pressed", String(b.dataset.themeChoix === choix));
    });
  }

  function relire() {
    choix = lireChoix();
    appliquer();
  }

  appliquer();
  document.addEventListener("DOMContentLoaded", () => {
    appliquer();
    document.querySelectorAll("[data-theme-choix]").forEach((b) => {
      b.addEventListener("click", () => {
        choix = b.dataset.themeChoix;
        try { localStorage.setItem(CLE, choix); } catch { /* valable for this page only */ }
        appliquer();
      });
    });
  });

  systeme.addEventListener("change", appliquer);
  window.addEventListener("storage", relire); // choix makes in a other onglet
  window.addEventListener("pageshow", (e) => { if (e.persisted) relire(); }); // bouton return
})();
