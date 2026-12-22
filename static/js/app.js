// Scripts communs de PFE-Connect (JavaScript vanilla, sans dépendance).
// Chaque comportement s'active par un attribut data-* dans les templates.
window.PFE = window.PFE || {};

/** Jeton CSRF pour les appels fetch() vers les endpoints JSON de Django. */
window.PFE.csrfToken = function () {
  const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
};

document.addEventListener("DOMContentLoaded", function () {
  // --- Tiroir de navigation (mobile) -------------------------------------
  const ouvrirMenu = () => document.body.setAttribute("data-menu-ouvert", "");
  const fermerMenu = () => document.body.removeAttribute("data-menu-ouvert");
  document.querySelectorAll("[data-ouvrir-menu]").forEach((b) => b.addEventListener("click", ouvrirMenu));
  document.querySelectorAll("[data-fermer-menu]").forEach((b) => b.addEventListener("click", fermerMenu));

  // --- Menus déroulants <details data-menu-deroulant> ---------------------
  // Fermeture au clic extérieur et à la touche Échap.
  const menus = document.querySelectorAll("details[data-menu-deroulant]");
  document.addEventListener("click", (e) => {
    menus.forEach((m) => { if (m.open && !m.contains(e.target)) m.open = false; });
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    fermerMenu();
    menus.forEach((m) => { if (m.open) { m.open = false; m.querySelector("summary").focus(); } });
  });

  // --- Toasts -------------------------------------------------------------
  const fermerToast = (t) => { t.classList.add("toast-sortie"); setTimeout(() => t.remove(), 220); };
  document.querySelectorAll("[data-toast]").forEach((t) => {
    t.querySelector("[data-fermer-toast]")?.addEventListener("click", () => fermerToast(t));
    if (t.hasAttribute("data-auto-fermer")) setTimeout(() => fermerToast(t), 5000);
  });

  // --- Confirmation des actions sensibles ---------------------------------
  // <form data-confirmer="Message" data-confirmer-bouton="Libellé du bouton">
  const dialogue = document.getElementById("dialogue-confirmation");
  if (dialogue && typeof dialogue.showModal === "function") {
    let formulaireEnAttente = null;
    const boutonConfirmer = dialogue.querySelector("[data-dialogue-confirmer]");
    const libelleParDefaut = boutonConfirmer.textContent;
    document.querySelectorAll("form[data-confirmer]").forEach((f) => {
      f.addEventListener("submit", (e) => {
        if (f.dataset.confirme === "1") return;
        e.preventDefault();
        formulaireEnAttente = f;
        dialogue.querySelector("[data-dialogue-message]").textContent = f.dataset.confirmer;
        boutonConfirmer.textContent = f.dataset.confirmerBouton || libelleParDefaut;
        dialogue.showModal();
      });
    });
    boutonConfirmer.addEventListener("click", () => {
      if (!formulaireEnAttente) return;
      formulaireEnAttente.dataset.confirme = "1";
      dialogue.close();
      formulaireEnAttente.requestSubmit();
    });
    dialogue.querySelector("[data-dialogue-annuler]").addEventListener("click", () => dialogue.close());
    dialogue.addEventListener("click", (e) => { if (e.target === dialogue) dialogue.close(); });
  }

  // --- Afficher / masquer un mot de passe ---------------------------------
  // <button data-basculer-mdp="id_password">
  document.querySelectorAll("[data-basculer-mdp]").forEach((b) => {
    const champ = document.getElementById(b.dataset.basculerMdp);
    if (!champ) return;
    b.addEventListener("click", () => {
      const visible = champ.type === "text";
      champ.type = visible ? "password" : "text";
      b.setAttribute("aria-pressed", String(!visible));
      b.querySelector("[data-icone-oeil]")?.classList.toggle("hidden", !visible);
      b.querySelector("[data-icone-oeil-barre]")?.classList.toggle("hidden", visible);
    });
  });

  // --- Zone de dépôt de fichier -------------------------------------------
  // <label data-zone-depot> contenant l'<input type="file"> et [data-nom-fichier]
  document.querySelectorAll("[data-zone-depot]").forEach((zone) => {
    const champ = zone.querySelector("input[type=file]");
    const nom = zone.querySelector("[data-nom-fichier]");
    const afficher = () => { if (champ.files.length && nom) nom.textContent = champ.files[0].name; };
    champ.addEventListener("change", afficher);
    ["dragenter", "dragover"].forEach((ev) => zone.addEventListener(ev, (e) => {
      e.preventDefault(); zone.classList.add("ring-2", "ring-brand-500", "bg-brand-50");
    }));
    ["dragleave", "drop"].forEach((ev) => zone.addEventListener(ev, (e) => {
      e.preventDefault(); zone.classList.remove("ring-2", "ring-brand-500", "bg-brand-50");
    }));
    zone.addEventListener("drop", (e) => {
      if (e.dataTransfer.files.length) { champ.files = e.dataTransfer.files; afficher(); }
    });
  });

  // --- Remplissage des comptes de démonstration (page de connexion) -------
  document.querySelectorAll("[data-compte-demo]").forEach((b) => {
    b.addEventListener("click", () => {
      const email = document.getElementById("id_username");
      const mdp = document.getElementById("id_password");
      if (email && mdp) { email.value = b.dataset.compteDemo; mdp.value = "demo1234"; mdp.focus(); }
    });
  });

  // --- Portée d'un rôle : n'afficher que le champ utile -----------------
  // FACULTE → ni département ni filière ; DEPARTEMENT → département ; FILIERE → filière
  document.querySelectorAll("select[name=portee]").forEach((portee) => {
    const form = portee.closest("form");
    const champs = { departement: "DEPARTEMENT", filiere: "FILIERE" };
    const appliquer = () => {
      Object.entries(champs).forEach(([nom, valeur]) => {
        const bloc = form.querySelector(`[data-champ="${nom}"]`);
        if (!bloc) return;
        const utile = portee.value === valeur;
        bloc.hidden = !utile;
        if (!utile) { const s = bloc.querySelector("select"); if (s) s.value = ""; }
      });
    };
    portee.addEventListener("change", appliquer);
    appliquer();
  });

  // --- Bouton « Retour » : page précédente du site, sinon l'accueil -------
  const retour = document.getElementById("btn-retour");
  if (retour) {
    retour.addEventListener("click", () => {
      const precedente = document.referrer;
      if (window.history.length > 1 && precedente && precedente.startsWith(window.location.origin)) {
        window.history.back();
      } else {
        window.location.href = retour.dataset.accueil;
      }
    });
  }
});
