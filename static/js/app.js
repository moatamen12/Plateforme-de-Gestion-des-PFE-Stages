// Scripts communs of PFE-Connect (JavaScript vanilla, without dépendance).
// each comportement s'active by a attribut data-* in the templates.
window.PFE = window.PFE || {};

/** Jeton CSRF for the appels fetch() vers the endpoints JSON of Django. */
window.PFE.csrfToken = function () {
  const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
};

document.addEventListener("DOMContentLoaded", function () {
  // --- Tiroir of navigation (mobile) -------------------------------------
  const ouvrirMenu = () => document.body.setAttribute("data-menu-ouvert", "");
  const fermerMenu = () => document.body.removeAttribute("data-menu-ouvert");
  document.querySelectorAll("[data-ouvrir-menu]").forEach((b) => b.addEventListener("click", ouvrirMenu));
  document.querySelectorAll("[data-fermer-menu]").forEach((b) => b.addEventListener("click", fermerMenu));

  // --- Menus déroulants <details data-menu-deroulant> ---------------------
  // Fermeture at clic extérieur and à the touche Échap.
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

  // --- Confirmation of actions sensibles ---------------------------------
  // <form data-confirmer="message" data-confirmer-bouton="Libellé of bouton">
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

  // --- display / masquer a mot of passe ---------------------------------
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

  // --- Zone of dépôt of file -------------------------------------------
  // <label data-zone-depot> contenant l'<input type="file"> and [data-nom-fichier]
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

  // --- Remplissage of accounts of démonstration (page of connexion) -------
  document.querySelectorAll("[data-compte-demo]").forEach((b) => {
    b.addEventListener("click", () => {
      const email = document.getElementById("id_username");
      const mdp = document.getElementById("id_password");
      if (email && mdp) { email.value = b.dataset.compteDemo; mdp.value = "demo1234"; mdp.focus(); }
    });
  });

  // --- Portée d'a role : n'display that the field utile -----------------
  // FACULTE → ni department ni program ; DEPARTEMENT → department ; FILIERE → program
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

  // --- Compteurs of the barre supérieure (notifications, messages) --------
  // Relus all the 60 s quand l'onglet is visible ; none Request otherwise.
  const sourceCompteurs = document.querySelector("[data-compteurs-url]");
  if (sourceCompteurs) {
    const majCompteur = (nom, valeur) => {
      document.querySelectorAll(`[data-compteur="${nom}"]`).forEach((b) => {
        b.textContent = valeur > 99 ? "99+" : String(valeur);
        b.classList.toggle("hidden", !valeur);
        b.classList.toggle("flex", !!valeur);
      });
    };
    const relire = () => {
      if (document.visibilityState !== "visible") return;
      fetch(sourceCompteurs.dataset.compteursUrl, { headers: { Accept: "application/json" }, credentials: "same-origin", redirect: "manual" })
        .then((r) => {
          // Session fermée par le serveur (compte modifié, désactivé…) : la page ouverte part à la connexion
          if (r.status === 401 || r.type === "opaqueredirect") window.location.assign(sourceCompteurs.dataset.connexionUrl);
          return r.ok ? r.json() : null;
        })
        .then((d) => { if (d) { majCompteur("notifications", d.notifications); majCompteur("messages", d.messages); } })
        .catch(() => {});
    };
    setInterval(relire, 60000);
    document.addEventListener("visibilitychange", relire);
  }

  // --- search of contacts (messagerie) ----------------------------------
  // <input data-recherche-contacts="url"> + <ul data-resultats-contacts>
  document.querySelectorAll("[data-recherche-contacts]").forEach((champ) => {
    const liste = document.querySelector("[data-resultats-contacts]");
    let minuterie = null;
    champ.addEventListener("input", () => {
      clearTimeout(minuterie);
      minuterie = setTimeout(() => {
        const q = champ.value.trim();
        if (q.length < 2) { liste.replaceChildren(); return; }
        fetch(`${champ.dataset.rechercheContacts}?q=${encodeURIComponent(q)}`, { credentials: "same-origin" })
          .then((r) => r.json())
          .then((d) => {
            liste.replaceChildren(...d.resultats.map((u) => {
              const li = document.createElement("li");
              const a = document.createElement("a");
              a.href = u.url;
              a.className = "flex flex-col rounded-lg px-3 py-2 hover:bg-slate-100";
              const nom = document.createElement("span");
              nom.className = "text-sm font-medium text-slate-900";
              nom.textContent = u.nom;
              const detail = document.createElement("span");
              detail.className = "text-xs text-slate-500";
              detail.textContent = u.detail;
              a.append(nom, detail);
              li.append(a);
              return li;
            }));
            if (!d.resultats.length) {
              const li = document.createElement("li");
              li.className = "px-3 py-2 text-sm text-slate-500";
              li.textContent = champ.dataset.aucunResultat || "—";
              liste.append(li);
            }
          })
          .catch(() => {});
      }, 250);
    });
  });

  // --- summary d'a document à the demande (assistant) -------------------------
  // <button data-resumer="url" data-cible="id-du-conteneur">
  document.querySelectorAll("[data-resumer]").forEach((b) => {
    b.addEventListener("click", () => {
      const cible = document.getElementById(b.dataset.cible);
      if (!cible) return;
      b.disabled = true;
      cible.hidden = false;
      cible.textContent = b.dataset.attente || "…";
      fetch(b.dataset.resumer, { credentials: "same-origin" })
        .then((r) => r.json())
        .then((d) => {
          cible.replaceChildren();
          const p = document.createElement("p");
          p.className = "whitespace-pre-line";
          p.textContent = d.resume;
          cible.append(p);
          if (d.mots_cles && d.mots_cles.length) {
            const ul = document.createElement("ul");
            ul.className = "mt-2 flex flex-wrap gap-1.5";
            d.mots_cles.forEach((m) => {
              const li = document.createElement("li");
              li.className = "rounded-md bg-white px-2 py-0.5 text-xs text-slate-700 ring-1 ring-slate-200";
              li.textContent = m;
              ul.append(li);
            });
            cible.append(ul);
          }
        })
        .catch(() => { cible.textContent = b.dataset.erreur || "Erreur"; })
        .finally(() => { b.disabled = false; });
    });
  });

  // --- topics similaires pendant the rédaction (assistant) ----------------------
  // <div data-sujets-similaires="url" data-ignorer="pk"> in the formulaire of topic.
  document.querySelectorAll("[data-sujets-similaires]").forEach((zone) => {
    const champs = zone.closest("form").elements;
    let minuterie = null, derniere = 0;
    const comparer = () => {
      const corps = new FormData();
      ["titre", "description", "technologies"].forEach((nom) => corps.append(nom, champs[nom].value));
      corps.append("ignorer", zone.dataset.ignorer);
      const numero = ++derniere; // a Response dépassée by a saisie more récente is ignorée
      fetch(zone.dataset.sujetsSimilaires, {
        method: "POST", body: corps, credentials: "same-origin", headers: { "X-CSRFToken": window.PFE.csrfToken() },
      })
        .then((r) => (r.ok ? r.json() : { sujets: [] }))
        .then((d) => {
          if (numero !== derniere) return;
          zone.hidden = !d.sujets.length;
          zone.querySelector("[data-explication]").textContent = d.explication || "";
          zone.querySelector("[data-liste]").replaceChildren(...d.sujets.map((s) => {
            const li = document.createElement("li"), detail = document.createElement("span");
            detail.className = "block text-xs text-amber-800";
            detail.textContent = `${s.origine} · ${s.precision} · ${s.ressemblance}`;
            li.append(s.titre, detail);
            return li;
          }));
        })
        .catch(() => {});
    };
    ["titre", "description", "technologies"].forEach((nom) => champs[nom].addEventListener("input", () => {
      clearTimeout(minuterie);
      minuterie = setTimeout(comparer, 600);
    }));
    if (champs.titre.value) comparer();
  });

  // --- Grille d'évaluation : grade provisoire ----------------------------------
  // <form data-grille> contenant of [data-element="poids"] imbriqués ; a feuille
  // porte aussi data-note-max and its <input>. same calculation that CalculPondere (serveur).
  document.querySelectorAll("form[data-grille]").forEach((form) => {
    const sortie = document.querySelector("[data-note-provisoire]");
    const enfants = (noeud) => [...noeud.querySelectorAll("[data-element]")]
      .filter((e) => (e.parentElement.closest("[data-element]") || form) === noeud);
    const moyenne = (noeuds) => {
      let total = 0, poids = 0;
      for (const n of noeuds) {
        const v = valeur(n);
        if (v === null) return null;
        total += v * Number(n.dataset.element);
        poids += Number(n.dataset.element);
      }
      return poids ? total / poids : null;
    };
    const valeur = (n) => {
      if (!n.dataset.noteMax) return moyenne(enfants(n));
      const saisie = n.querySelector("input").value.replace(",", ".");
      return saisie === "" || Number.isNaN(Number(saisie)) ? null : Number(saisie) / Number(n.dataset.noteMax);
    };
    const calculer = () => {
      const note = moyenne(enfants(form));
      sortie.textContent = note === null ? "—" : (20 * note).toFixed(2).replace(".", ",");
      enfants(form).forEach((n) => {
        const cible = n.querySelector("[data-note-groupe]"), v = valeur(n);
        if (cible) cible.textContent = v === null ? "—" : `${(20 * v).toFixed(2).replace(".", ",")}/20`;
      });
    };
    form.addEventListener("input", calculer);
    calculer();
  });

  // --- Bouton « return » : page précédente of site, otherwise l'accueil -------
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
