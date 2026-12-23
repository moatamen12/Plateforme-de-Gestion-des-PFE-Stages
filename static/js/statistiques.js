// Page Statistiques : infobulle of graphiques, at survol as at clavier.
// a seul arrêt of tabulation by graphique ; the flèches, start and end passent d'a marque à l'other.
document.addEventListener("DOMContentLoaded", function () {
  const bulle = document.querySelector("[data-bulle-graphique]");
  if (!bulle) return;
  const ecrire = (nom, texte) => { bulle.querySelector(`[data-bulle-${nom}]`).textContent = texte || ""; };

  function montrer(marque) {
    ecrire("valeur", marque.dataset.valeur);
    ecrire("libelle", marque.dataset.libelle);
    ecrire("detail", marque.dataset.detail);
    bulle.hidden = false;
    // Au-dessus of the marque, otherwise en dessous ; never hors of l'écran.
    const cible = marque.getBoundingClientRect();
    const largeur = bulle.offsetWidth, hauteur = bulle.offsetHeight, marge = 8;
    const x = cible.left + cible.width / 2 - largeur / 2;
    const y = cible.top - hauteur - marge;
    bulle.style.left = `${Math.max(marge, Math.min(x, document.documentElement.clientWidth - largeur - marge))}px`;
    bulle.style.top = `${y > marge ? y : cible.bottom + marge}px`;
  }
  const cacher = () => { bulle.hidden = true; };
  // the souris s'éloigne or the page défile : the marque choisie at clavier garde its infobulle.
  const revenir = () => {
    const active = document.activeElement;
    if (active.matches("[data-marque]:focus-visible")) montrer(active); else cacher();
  };

  document.querySelectorAll("[data-graphique]").forEach((graphique) => {
    const marques = [...graphique.querySelectorAll("[data-marque]")];
    marques.forEach((marque, i) => {
      marque.tabIndex = i === 0 ? 0 : -1;
      marque.addEventListener("pointerenter", () => montrer(marque));
      marque.addEventListener("pointerleave", revenir);
      marque.addEventListener("focus", () => montrer(marque));
      marque.addEventListener("blur", cacher);
    });
    graphique.addEventListener("keydown", (e) => {
      const i = marques.indexOf(document.activeElement);
      if (i < 0) return;
      const avant = document.documentElement.dir === "rtl" ? "ArrowLeft" : "ArrowRight";
      const arriere = avant === "ArrowLeft" ? "ArrowRight" : "ArrowLeft";
      let suivante = null;
      if (e.key === "ArrowDown" || e.key === avant) suivante = Math.min(i + 1, marques.length - 1);
      else if (e.key === "ArrowUp" || e.key === arriere) suivante = Math.max(i - 1, 0);
      else if (e.key === "Home") suivante = 0;
      else if (e.key === "End") suivante = marques.length - 1;
      if (suivante === null) return;
      e.preventDefault();
      marques[i].tabIndex = -1;
      marques[suivante].tabIndex = 0;
      marques[suivante].focus();
    });
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") cacher(); });
  window.addEventListener("scroll", revenir, { passive: true });
});
