// Thème clair, sombre ou « système » (celui de l'appareil).
// Chargé dans <head> sans defer : data-theme est posé avant le premier affichage.
// Le choix est gardé dans ce navigateur (localStorage) ; les couleurs sont dans
// static/src/input.css, sous :root[data-theme="dark"].
(function () {
  const CLE = "pfe-theme";
  const systeme = window.matchMedia("(prefers-color-scheme: dark)");

  function lireChoix() {
    try {
      const choix = localStorage.getItem(CLE);
      return choix === "clair" || choix === "sombre" ? choix : "systeme";
    } catch {
      return "systeme"; // stockage bloqué par le navigateur
    }
  }

  let choix = lireChoix();

  function appliquer() {
    const sombre = choix === "sombre" || (choix === "systeme" && systeme.matches);
    document.documentElement.dataset.theme = sombre ? "dark" : "light";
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
        try { localStorage.setItem(CLE, choix); } catch { /* valable pour cette page seulement */ }
        appliquer();
      });
    });
  });

  systeme.addEventListener("change", appliquer);
  window.addEventListener("storage", relire); // choix fait dans un autre onglet
  window.addEventListener("pageshow", (e) => { if (e.persisted) relire(); }); // bouton Retour
})();
