"""
Textes enregistrés en database by the platform : notifications, détails of log d'audit, motifs automatiques.

Ils are écrits a seule fois, en français, puis lus by of personnes which n'have not all the same
langue. `relire(text)` the traduit for display, in the langue of lecteur : the text is comparé to the
models ci-dessous, puis réécrit in the model traduit with the mêmes values. a text inconnu (saisi
by a personne) is rendu tel which. the textes already en database are therefore traduits eux aussi.

    {{ notification.titre|relire }}                                     in a template ({% load ui %})
    notifier([etudiant], f"deliverable validated : {deliverable.titre}", …)      the code métier écrit en français

all new text passé à `notifier` or `journaliser` must have its model ici : a test the checks.
a value whose the name commence by `t_` is elle-même traduite (role, mention, list of causes…).
"""

import re
from functools import lru_cache

from django.utils.translation import get_language, gettext, override
from django.utils.translation import gettext_noop as _

MODELES = (
    # --- Binômes and applications ---
    _("%(nom)s vous invite à former un groupe"),
    _("Campagne : %(t_campagne)s. Acceptez ou refusez l'invitation depuis la page « Mon groupe »."),
    _("%(nom)s a décliné votre invitation"),
    _("Vous pouvez inviter un autre camarade ou travailler seul."),
    _("%(nom)s a rejoint votre groupe"),
    _("Vous pouvez maintenant postuler ensemble."),
    _("%(nom)s vous invite à rejoindre son projet"),
    _("Projet : « %(titre)s ». Répondez depuis la page « Mon groupe » ; l'encadrant devra ensuite vous accepter."),
    _("Étudiant à accepter : « %(titre)s »"),
    _("%(nom)s veut rejoindre le groupe %(groupe)s. Acceptez ou refusez sur la page du projet."),
    _("%(nom)s a accepté votre invitation"),
    _("Votre encadrant doit maintenant accepter son arrivée."),
    _("Vous avez rejoint un projet : « %(titre)s »"),
    _("%(nom)s vous a ajouté au groupe."),
    _("Nouvel étudiant dans le projet « %(titre)s »"),
    _("%(nom)s a rejoint le groupe."),
    _("Arrivée refusée : « %(titre)s »"),
    _("%(nom)s n'a pas accepté %(etudiant)s dans le groupe."),
    _("Le groupe est complet."),
    _("%(nom)s a quitté le groupe"),
    _("Départ vers un autre groupe. Vous pouvez inviter un autre camarade."),
    _("Groupe modifié : « %(titre)s »"),
    _("%(nom)s a quitté le groupe %(groupe)s."),
    _("%(nom)s a rejoint le groupe %(groupe)s."),
    _("Vous pouvez inviter un autre camarade ou continuer seul."),
    _("Sujet : %(titre)s"),
    _("Nouvelle candidature sur « %(titre)s »"),
    _("Groupe : %(nom)s."),
    _("Idée « %(titre)s » adressée à %(nom)s"),
    _("Nouvelle idée Startup : « %(titre)s »"),
    _("Le groupe %(nom)s vous propose d'encadrer son projet."),
    _("Nouvelle idée Startup à examiner : « %(titre)s »"),
    _("Candidature modifiée : « %(titre)s »"),
    _("Le groupe a pris en compte vos remarques."),
    _("Documents corrigés : « %(titre)s »"),
    _("Le groupe a déposé une nouvelle version de ses documents."),
    _("Candidature retirée : « %(titre)s »"),
    _("Le groupe %(nom)s a retiré sa candidature."),
    _("Retirée par le groupe."),
    _("Candidature acceptée : « %(titre)s »"),
    _("%(nom)s encadrera votre PFE. Vos autres candidatures ont été annulées."),
    _("Candidature annulée : « %(titre)s »"),
    _("Le groupe %(nom)s a obtenu un autre sujet."),
    _("Annulée automatiquement : une autre candidature du groupe a été acceptée."),
    _("Sujet complet : « %(titre)s »"),
    _("Ce sujet n'a plus de place. Vous pouvez postuler à un autre sujet."),
    _("Le sujet a atteint sa capacité : il n'a plus de place disponible."),
    _("Refusée par %(nom)s (%(motif)s) ; transmise à %(suivant)s"),
    _("Idée transmise à %(nom)s"),
    _("%(nom)s a décliné l'encadrement : « %(motif)s ». Votre fiche est transmise à votre choix suivant."),
    _("Candidature refusée : « %(titre)s »"),
    _("Motif : %(motif)s"),
    _("Modifications demandées : « %(titre)s »"),
    _("Avis de l'incubateur : %(t_avis)s"),
    _("favorable"), _("à corriger"), _("défavorable"),
    _("Idée « %(titre)s ». %(remarques)s"),
    # --- topics, campagnes, training ---
    _("Sujet à valider : « %(titre)s »"),
    _("Proposé par %(nom)s pour la filière %(filiere)s."),
    _("Votre sujet a été validé : « %(titre)s »"),
    _("Votre sujet a été publié : « %(titre)s »"),
    _("Votre sujet a été refusé : « %(titre)s »"),
    _("Campagne %(t_campagne)s : du %(debut)s au %(fin)s"),
    _("Formez votre groupe puis classez vos vœux avant la clôture."),
    _("Formez votre groupe puis postulez ou proposez votre idée avant la clôture."),
    _("Vœux clôturés : %(t_campagne)s"),
    _("Vous pouvez lancer l'affectation par mérite de vos filières."),
    _("Formation Startup : « %(titre)s »"),
    _("%(n)s groupe(s)"),
    # --- Affectation by mérite, recours, plan d'action ---
    _("%(filiere)s — %(n)s groupe(s) affecté(s), %(sans)s sans sujet"),
    _("Nouveau groupe affecté : « %(titre)s »"),
    _("Le responsable de filière vous a confié le groupe %(nom)s."),
    _("Sujet de PFE affecté : « %(titre)s »"),
    _("Encadrant : %(nom)s — votre vœu n°%(rang)s. En cas de désaccord, vous pouvez déposer un recours "
      "jusqu'au %(date)s."),
    _("Encadrant : %(nom)s. En cas de désaccord, vous pouvez déposer un recours jusqu'au %(date)s."),
    _("Affectation PFE : aucun de vos vœux n'était disponible"),
    _("Le responsable de filière va vous attribuer un sujet parmi les places restantes. Vous serez notifié "
      "dès que ce sera fait."),
    _("%(n)s groupe(s) affecté(s) à vos sujets"),
    _("Aucun vœu enregistré"),
    _("Aucun vœu encore disponible à son rang"),
    _("Sujet contesté : %(titre)s"),
    _("Nouveau recours : groupe %(nom)s"),
    _("Sujet contesté : « %(titre)s »."),
    _("Recours accepté"), _("Recours rejeté"),
    _("%(reponse)s\nNouveau sujet : « %(titre)s » (encadrant : %(nom)s)."),
    _("Groupe réaffecté à la suite d'un recours : %(nom)s"),
    _("Le groupe ne travaillera plus sur « %(titre)s »."),
    _("À la suite d'un recours, le groupe %(nom)s vous est confié."),
    _("Plan d'action %(t_campagne)s : %(filiere)s"),
    _("Quota de la filière : au plus %(n)s sujet(s) publié(s)."),
    _("Quota de la filière : plus de plafond."),
    _("%(filiere)s : sans plafond"),
    _("%(t_type)s : %(ancienne)s → %(nouvelle)s étudiant(s)"),
    # --- internships ---
    _("Nouvelle demande de stage : %(nom)s"),
    _("Demande de stage à transmettre à %(entreprise)s"),
    _("%(nom)s — %(sujet)s. L'entreprise n'a pas de compte : saisissez sa décision dès réception."),
    _("Demande de stage retirée : %(nom)s"),
    _("Retirée par l'étudiant."),
    _("%(nom)s vous propose un stage en groupe"),
    _("%(nom)s a refusé le stage en groupe"),
    _("%(nom)s a quitté le groupe de stage"),
    _("Demande de stage envoyée à %(entreprise)s"),
    _("Tous les membres du groupe ont donné leur accord."),
    _("Groupe incomplet : il ne reste plus assez d'étudiants."),
    _("Groupe refusé par l'étudiant."),
    _("Envoi impossible : l'offre n'a plus assez de places ou n'accepte plus de candidatures."),
    _("Stage accepté par %(entreprise)s"),
    _("Le responsable des stages va établir votre convention."),
    _("Convention à établir : %(nom)s"),
    _("%(entreprise)s a accepté le stage « %(sujet)s »."),
    _("Demande de stage refusée par %(entreprise)s"),
    _("Demande de stage annulée : %(nom)s"),
    _("Annulée automatiquement : une convention a été établie pour un autre stage sur la même période."),
    _("Convention à signer : %(nom)s"),
    _("Stage de %(nom)s chez %(entreprise)s."),
    _("Votre convention de stage est établie"),
    _("Référence %(reference)s. Elle est transmise au vice-doyen pour signature."),
    _("Encadrement du stage de %(nom)s"),
    _("Convention signée par la faculté"),
    _("Elle doit maintenant être signée par l'entreprise d'accueil."),
    _("Référence %(reference)s, signée par la faculté."),
    _("Convention signée : votre stage peut commencer"),
    _("Stage du %(debut)s au %(fin)s chez %(entreprise)s."),
    _("Convention signée : %(nom)s"),
    _("Convention résiliée : %(reference)s"),
    _("Rapport de stage à valider : %(nom)s"),
    _("Rapport de stage validé par votre encadrant"),
    _("Attestation à établir : %(nom)s"),
    _("Le rapport de stage est validé par l'encadrant."),
    _("Corrections demandées sur votre rapport de stage"),
    _("Stagiaire évalué : %(nom)s"),
    _("Attestation à signer : %(nom)s"),
    _("Attestation à viser : %(nom)s"),
    _("Attestation de stage délivrée"),
    _("Téléchargez-la depuis votre espace stage."),
    _("Téléchargez-la depuis votre espace stage. Pensez à déposer votre dossier d'indemnisation "
      "(RIB et attestation de présence)."),
    _("Stage clôturé : %(nom)s"),
    _("Attestation délivrée — %(entreprise)s."),
    _("%(t_piece)s : acceptée"), _("%(t_piece)s : refusée"),
    _("Pièce refusée : %(t_piece)s"),
    _("Dossier d'indemnisation à vérifier : %(nom)s"),
    _("Contrôlez les pièces puis transmettez le dossier à la comptabilité."),
    _("%(montant)s DA proposés"),
    _("Indemnisation à traiter : %(nom)s"),
    _("Montant proposé : %(montant)s DA (%(jours)s jours)."),
    _("Dossier d'indemnisation transmis à la comptabilité"),
    _("Indemnisation de stage validée"),
    _("Montant : %(montant)s DA. Le virement est en cours de mise en paiement."),
    _("Indemnisation de stage versée"),
    _("%(montant)s DA — virement %(reference)s."),
    _("%(montant)s DA — %(reference)s"),
    _("%(montant)s DA"),
    _("Dossier d'indemnisation à compléter"),
    _("Vice-doyen chargé de la pédagogie"), _("Doyen de la faculté"), _("Pour %(entreprise)s"),
    _("Signature de %(entreprise)s reçue (exemplaire papier)"),
    # --- Suivi of projects, bibliothèque ---
    _("Votre espace projet est ouvert"),
    _("Déposez vos livrables, tenez votre journal de bord et échangez avec %(nom)s."),
    _("Encadrant : %(ancien)s → %(nouveau)s"),
    _("Nouveau livrable attendu : %(t_titre)s (échéance : %(date)s)"),
    _("Nouveau livrable attendu : %(t_titre)s"),
    _("%(t_titre)s : version %(n)s déposée"),
    _("Livrable validé : %(t_titre)s"),
    _("Corrections demandées : %(t_titre)s"),
    _("Commentaire sur « %(t_titre)s »"),
    _("Rencontre planifiée le %(jour)s à %(heure)s"),
    _("Demande de rencontre : %(nom)s"),
    _("Proposée le %(jour)s à %(heure)s. %(ordre_du_jour)s"),
    _("Rencontre confirmée le %(jour)s à %(heure)s"),
    _("Rencontre du %(date)s annulée"),
    _("Annulée par %(nom)s."),
    _("Compte rendu de rencontre disponible"),
    _("Projet en retard : %(titre)s"),
    _("Un livrable a dépassé son échéance ou le projet est sans activité depuis plusieurs semaines."),
    _("Échéance dans 1 jour : %(t_titre)s"),
    _("Échéance dans %(n)s jours : %(t_titre)s"),
    _("À déposer avant le %(date)s."),
    _("Rapport final archivé : %(reference)s"),
    _("Votre mémoire est consultable dans la bibliothèque des PFE."),
    _("Rapport final non conforme : nouvelle soumission"),
    _("Bibliothèque — nouvelle soumission demandée : %(motif)s"),
    _("co-encadrant : %(nom)s ; fin prévue : %(date)s"),
    # --- defenses ---
    _("Jury à approuver : %(jury)s"),
    _("%(session)s — %(n)s membres."),
    _("Soutenance planifiée"), _("Soutenance reprogrammée"), _("Votre soutenance"),
    _("%(t_evenement)s : le %(date)s à %(heure)s, salle %(salle)s"),
    _("%(t_evenement)s : %(binome)s, le %(date)s à %(heure)s, salle %(salle)s"),
    _("%(t_evenement)s (Startup) : %(binome)s, le %(date)s à %(heure)s, salle %(salle)s"),
    _("%(binome)s — le %(date)s à %(heure)s, salle %(salle)s, %(jury)s"),
    _("Jury : %(t_membres)s."),
    _("%(nom)s (%(t_role)s)"),
    _("Désignez l'évaluateur du BP/BMC."),
    _("%(n)s soutenance(s)"),
    _("Soutenance annulée"),
    _("Soutenance non tenue"),
    _("Soutenance non tenue : %(nom)s"),
    _("%(t_motif)s. Contactez votre responsable de filière."),
    _("Groupe absent"), _("Groupe absent : %(observation)s"),
    _("Évaluation à saisir : %(nom)s"),
    _("Notez la soutenance sur la grille, puis validez votre évaluation."),
    _("Suppression de %(objet)s"), _("Copie de %(objet)s"),
    _("Note BP/BMC transmise : %(nom)s"),
    _("Évaluateur : %(nom)s."),
    _("Évaluateur BP/BMC désigné : %(nom)s"),
    _("Délibération possible : %(nom)s"),
    _("Toutes les évaluations sont validées."),
    _("Résultat à publier : %(nom)s"),
    _("Procès-verbal établi : %(nom)s"),
    _("Corrections du rapport à déposer avant le %(date)s"),
    _("Jury — corrections demandées : %(corrections)s"),
    _("Résultat de votre soutenance publié"),
    _("Note : %(note)s/20 — mention %(t_mention)s."),
    _("%(n)s résultat(s)"),
    _("Président du jury"),
    _("Le jury déclare le projet soutenu avec la note de %(note)s/20 (mention %(t_mention)s)."),
    # --- accounts and assistant ---
    _("matrice des rôles"),
    _("%(crees)s créés, %(modifies)s mis à jour"),
    _("Risque de retard élevé : %(titre)s"),
    _("Risque estimé à %(pourcentage)s %% : %(t_causes)s."),
    _("%(n)s livrables en retard"), _("1 livrable en retard"),
    _("avancement %(fait)s %% pour %(ecoule)s %% du temps écoulé"),
    _("dernière activité il y a %(n)s jours"),
    _("journal de bord vide depuis deux semaines"),
    _("Ajout : %(question)s"), _("Modification : %(question)s"), _("Suppression : %(question)s"),
    # --- names composés by the platform, repris in d'others textes ---
    _("PFE classique %(annee)s"), _("PFE Startup %(annee)s"),
    _("Département %(code)s"), _("Filière %(code)s"),
    _("%(nom)s : %(t_membres)s"),
    _("%(binome)s — %(date)s à %(heure)s, salle %(salle)s, %(jury)s"),
    _("%(sujet)s — %(entreprise)s, du %(debut)s au %(fin)s."), _("%(sujet)s — du %(debut)s au %(fin)s."),
    _("Le %(date)s à %(heure)s — %(lieu)s."),
)

_VALEUR = re.compile(r"%\((\w+)\)s")
# values of forme connue : the reconnaître évite of couper a text at mauvais endroit (« ISI — M2 — 3 members. »).
_FORMES = {
    **dict.fromkeys(("n", "sans", "rang", "jours", "pourcentage", "fait", "ecoule", "crees", "modifies"), r"\d+"),
    **dict.fromkeys(("date", "jour", "debut", "fin"), r"[\d/-]+"),
    **dict.fromkeys(("montant", "note"), r"\d[\d\s.,]*"),
    **dict.fromkeys(("ancienne", "nouvelle"), r"\d+(?: – \d+)?"),
    "heure": r"\d+:\d+",
    "annee": r"\d{4}-\d{4}",
    "code": r"[\w-]+",
    "t_membres": r"[^:()]+ \([^()]+\)(?:, [^:()]+ \([^()]+\))*",
}
_SEPARATEURS = re.compile(r"( ; |, )")


@lru_cache(maxsize=1)
def _motifs():
    """models à values → expressions régulières, of more précis (the more of text fixe) at more general."""
    a_valeurs = [m for m in MODELES if _VALEUR.search(m)]
    a_valeurs.sort(key=lambda m: (-len(_VALEUR.sub("", m)), -sum(v in _FORMES for v in _VALEUR.findall(m))))
    motifs = []
    for modele in a_valeurs:
        morceaux = _VALEUR.split(modele)  # text, name, text, name, …
        expression = "".join(
            f"(?P<{m}>{_FORMES.get(m, '.+?')})" if i % 2 else re.escape(m.replace("%%", "%")) for i, m in enumerate(morceaux))
        motifs.append((modele, re.compile(expression, re.DOTALL)))
    return motifs


def trouver_modele(texte):
    """(model, values) of text enregistré, or (None, {}) s'il n'has not été écrit by the platform."""
    if texte in MODELES:
        return texte, {}
    for modele, motif in _motifs():
        if m := motif.fullmatch(texte):
            return modele, m.groupdict()
    return None, {}


def relire(texte):
    """Traduit a text enregistré en français in the langue active. a text inconnu is rendu tel which."""
    texte = str(texte or "")
    if not texte or (get_language() or "fr").startswith("fr"):
        return texte
    directe = gettext(texte)  # model without value, or libellé already traduit ailleurs (status, role, mention…)
    if directe != texte:
        return directe
    modele, valeurs = trouver_modele(texte)
    if modele:
        return gettext(modele) % {
            nom: _relire_liste(valeur, entier=nom != "t_membres") if nom.startswith("t_") else valeur
            for nom, valeur in valeurs.items()}
    actuel = texte.replace("binôme", "groupe").replace("Binôme", "Groupe")  # les textes enregistrés avant 2027 disent « binôme »
    if actuel != texte and (traduit := relire(actuel)) != actuel:
        return traduit
    if " — " in texte:  # « Favorable — remarque », « chair — 15,5/20 » : seules the parties connues changent
        return " — ".join(relire(partie) for partie in texte.split(" — "))
    return texte


def _relire_liste(texte, entier=True):
    """value traduite ; a list (« has ; b » or « has, b ») is traduite item by item.

    `integer=False` : the value is always a list, on not searches not of model for the phrase complète.
    """
    if entier and (traduit := relire(texte)) != texte:
        return traduit
    return "".join(p if _SEPARATEURS.fullmatch(p) else relire(p) for p in _SEPARATEURS.split(texte))


def en_francais(libelle):
    """Libellé traduisible à écrire in a text enregistré : `en_francais(avis.get_decision_display)`."""
    with override("fr"):
        return str(libelle())
