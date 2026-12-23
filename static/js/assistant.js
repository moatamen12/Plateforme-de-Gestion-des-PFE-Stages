// assistant : ouverture of panneau, sending of questions, display of réponses.
// the text reçu is always inséré with textContent ; seuls the liens internes are cliquables.
(function () {
  const racine = document.querySelector("[data-assistant]");
  if (!racine) return;
  const un = (nom) => racine.querySelector(`[data-assistant-${nom}]`);
  const bouton = un("ouvrir"), panneau = document.getElementById("assistant-panneau");
  const fil = un("fil"), accueil = un("accueil"), defilement = un("defilement"), boutonEffacer = un("effacer");
  const formulaire = panneau.querySelector("form"), saisie = formulaire.elements.question;
  const envoyer = formulaire.querySelector("button:not([type=button])");
  const textes = racine.dataset;
  const surTelephone = () => window.matchMedia("(max-width: 639px)").matches;
  const memoire = {
    lire: () => { try { return sessionStorage.getItem("assistant-ouvert") === "1"; } catch { return false; } },
    ecrire: (ouvert) => { try { sessionStorage.setItem("assistant-ouvert", ouvert ? "1" : "0"); } catch { /* navigation privée */ } },
  };
  let chargement = null, occupe = false;

  // --- put en forme : paragraphes, listes, **gras**, [libellé](/adresse) -------
  function enLigne(parent, texte) {
    const motif = /\*\*(.+?)\*\*|\[([^\]]+)\]\(([^)\s]+)\)/g;
    let position = 0;
    for (const m of texte.matchAll(motif)) {
      parent.append(texte.slice(position, m.index));
      position = m.index + m[0].length;
      if (m[1]) {
        const gras = document.createElement("strong");
        gras.className = "font-semibold text-slate-900";
        gras.textContent = m[1];
        parent.append(gras);
      } else if (/^\/(?![/\\])/.test(m[3])) {
        const lien = document.createElement("a");
        lien.href = m[3];
        lien.className = "link";
        lien.textContent = m[2];
        // on téléphone the panneau couvre the page : il themselves ferme for the montrer.
        lien.addEventListener("click", () => { if (surTelephone()) memoire.ecrire(false); });
        parent.append(lien);
      } else {
        parent.append(m[2]);
      }
    }
    parent.append(texte.slice(position));
  }

  function mettreEnForme(texte) {
    const blocs = [];
    let liste = null;
    for (const brute of texte.split("\n")) {
      const ligne = brute.trim();
      const puce = ligne.match(/^[-*•]\s+(.*)$/), numero = ligne.match(/^(\d+)[.)]\s+(.*)$/);
      if (!ligne) { liste = null; continue; }
      if (puce || numero) {
        const balise = numero ? "OL" : "UL";
        if (!liste || liste.tagName !== balise) {
          liste = document.createElement(balise);
          liste.className = `space-y-1 ps-5 ${numero ? "list-decimal" : "list-disc"}`;
          liste.dir = "auto";
          if (numero) liste.start = Number(numero[1]);
          blocs.push(liste);
        }
        const li = document.createElement("li");
        enLigne(li, puce ? puce[1] : numero[2]);
        liste.append(li);
      } else {
        liste = null;
        const p = document.createElement("p");
        p.dir = "auto";
        enLigne(p, ligne.replace(/^#{1,6}\s+/, ""));
        blocs.push(p);
      }
    }
    return blocs;
  }

  // --- Fil of discussion ------------------------------------------------------
  function bulle(role, classes) {
    const li = document.createElement("li");
    li.className = role === "utilisateur" ? "flex justify-end" : "flex flex-col items-start";
    const auteur = document.createElement("span");
    auteur.className = "sr-only";
    auteur.textContent = role === "utilisateur" ? textes.texteVous : textes.texteAssistant;
    const corps = document.createElement("div");
    corps.className = `max-w-[88%] space-y-2 rounded-2xl px-4 py-2.5 text-sm break-words ${classes}`;
    li.append(auteur, corps);
    fil.append(li);
    return [li, corps];
  }

  function ligneDiscrete(texte, classes) {
    const p = document.createElement("p");
    p.className = `mt-1.5 max-w-[88%] text-xs ${classes}`;
    p.dir = "auto";
    p.textContent = texte;
    return p;
  }

  function afficher(message) {
    accueil.hidden = true;
    boutonEffacer.hidden = false;
    if (message.role === "utilisateur") {
      const [li, corps] = bulle("utilisateur", "rounded-ee-sm bg-brand-600 text-white whitespace-pre-line");
      corps.dir = "auto";
      corps.textContent = message.texte;
      return li;
    }
    const [li, corps] = bulle("assistant", "rounded-es-sm bg-white text-slate-700 ring-1 ring-slate-200");
    corps.append(...mettreEnForme(message.texte));
    if (message.sources && message.sources.length) {
      li.append(ligneDiscrete(`${textes.texteSource} ${message.sources.join(" · ")}`, "text-slate-500"));
    }
    if (message.note) li.append(ligneDiscrete(message.note, "text-amber-700"));
    (message.suggestions || []).forEach((q) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "mt-2 max-w-[88%] rounded-lg bg-white px-3 py-2 text-start text-sm text-brand-700 ring-1 ring-slate-200 hover:bg-brand-50 focus-visible:outline-2 focus-visible:outline-brand-600";
      b.dir = "auto";
      b.textContent = q;
      b.addEventListener("click", () => poser(q));
      li.append(b);
    });
    return li;
  }

  // a longue Response themselves lit depuis its start : c'is lui qu'on amène en vue.
  function montrer(li) {
    defilement.scrollTop = li.offsetTop - defilement.offsetTop - 12;
  }
  const allerEnBas = () => { defilement.scrollTop = defilement.scrollHeight; };

  function erreur(texte) {
    const [li, corps] = bulle("assistant", "bg-red-50 text-red-800 ring-1 ring-red-200");
    corps.textContent = texte;
    li.dataset.erreur = "";
    allerEnBas();
  }

  // --- Échanges with the serveur --------------------------------------------------
  async function demander(url, options) {
    const reponse = await fetch(url, { credentials: "same-origin", headers: { Accept: "application/json" }, ...options });
    if (reponse.redirected || reponse.status === 403) throw new Error(textes.texteSession);
    // a page d'error at lieu of JSON : the panne is côté serveur, not in the connexion.
    if (!(reponse.headers.get("Content-Type") || "").includes("json")) throw new Error(textes.texteServeur);
    const donnees = await reponse.json();
    if (!reponse.ok) throw new Error(donnees.erreur || textes.texteErreur);
    return donnees;
  }
  const messageErreur = (e) => (e instanceof TypeError || e instanceof SyntaxError ? textes.texteErreur : e.message);

  async function poser(question) {
    question = question.trim();
    if (!question || occupe) return;
    occupe = true;
    envoyer.disabled = true;
    await charger(); // the messages précédents d'abord
    fil.querySelectorAll("[data-erreur]").forEach((li) => li.remove());
    const donnees = new FormData(formulaire);
    donnees.set("question", question);
    const sienne = afficher({ role: "utilisateur", texte: question });
    saisie.value = "";
    ajuster();
    const [attente, corps] = bulle("assistant", "rounded-es-sm bg-white text-slate-500 ring-1 ring-slate-200 motion-safe:animate-pulse");
    corps.textContent = textes.texteAttente;
    allerEnBas();
    try {
      const reponse = await demander(formulaire.action, { method: "POST", body: donnees });
      attente.remove();
      afficher(reponse);
      montrer(sienne);
    } catch (e) {
      attente.remove();
      sienne.remove();
      saisie.value = question; // rien n'is perdu : the question revient in the field
      ajuster();
      erreur(messageErreur(e));
    } finally {
      occupe = false;
      envoyer.disabled = false;
      if (!surTelephone()) saisie.focus();
    }
  }

  function charger() {
    chargement ??= demander(textes.url)
      .then(({ messages }) => { messages.forEach(afficher); allerEnBas(); })
      .catch((e) => { chargement = null; erreur(messageErreur(e)); });
    return chargement;
  }

  // --- Panneau -----------------------------------------------------------------------
  function ouvrir(avecFocus = true) {
    panneau.hidden = false;
    bouton.classList.add("invisible");
    bouton.setAttribute("aria-expanded", "true");
    memoire.ecrire(true);
    charger();
    // on téléphone, the clavier not s'ouvre qu'à the demande.
    if (avecFocus) (surTelephone() ? un("fermer") : saisie).focus();
  }
  function fermer() {
    panneau.hidden = true;
    bouton.classList.remove("invisible");
    bouton.setAttribute("aria-expanded", "false");
    memoire.ecrire(false);
    bouton.focus();
  }
  function ajuster() {
    saisie.style.height = "auto";
    saisie.style.height = `${saisie.scrollHeight}px`;
  }

  bouton.addEventListener("click", () => ouvrir());
  un("fermer").addEventListener("click", fermer);
  panneau.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); fermer(); } });
  racine.querySelectorAll("[data-assistant-question]").forEach((b) => b.addEventListener("click", () => poser(b.textContent)));
  formulaire.addEventListener("submit", (e) => { e.preventDefault(); poser(saisie.value); });
  saisie.addEventListener("input", ajuster);
  saisie.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); poser(saisie.value); }
  });
  boutonEffacer.addEventListener("click", async () => {
    if (occupe) return;
    try {
      await demander(textes.urlEffacer, { method: "POST", body: new FormData(formulaire) });
      fil.replaceChildren();
      accueil.hidden = false;
      boutonEffacer.hidden = true;
      saisie.focus();
    } catch (e) { erreur(messageErreur(e)); }
  });

  // the panneau reste ouvert d'a page à l'other, sauf on téléphone where il cacherait the page.
  if (memoire.lire() && !surTelephone()) ouvrir(false);
})();
