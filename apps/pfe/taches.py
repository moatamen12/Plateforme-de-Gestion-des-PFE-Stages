"""tasks en attente by role, affichées en tête of array of bord."""

from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from apps.accounts import rbac
from apps.accounts.models import Enseignant, Etudiant

from .models import (
    Binome,
    CampagneAffectation,
    CandidatureStartup,
    DecisionAvis,
    InvitationBinome,
    Recours,
    StatutCandidature,
    StatutInvitation,
    StatutRecours,
    StatutSujet,
    SujetPFE,
    TypeSujet,
    VoeuClassique,
)


def _tache(icone, texte, url, ton="brand"):
    return {"icone": icone, "texte": texte, "url": url, "ton": ton}


def taches_pour(user):
    taches = []
    profil = user.profil

    if isinstance(profil, Etudiant) and user.a_droit("candidature.deposer"):
        n = InvitationBinome.objects.filter(invite=profil, statut=StatutInvitation.EN_ATTENTE).count()
        if n:
            taches.append(_tache("user-group", ngettext("%(n)d invitation de groupe à traiter",
                                                         "%(n)d invitations de groupe à traiter", n) % {"n": n},
                                 reverse("pfe:binome")))
        n = profil.appartenances.filter(binome__candidatures__statut=StatutCandidature.A_MODIFIER).count()
        if n:
            taches.append(_tache("pencil-square", ngettext("%(n)d candidature à modifier", "%(n)d candidatures à modifier", n)
                                 % {"n": n}, reverse("pfe:mes_candidatures"), "warning"))
        idees = CandidatureStartup.objects.filter(binome__membres__etudiant=profil).exclude(
            statut__in=[StatutCandidature.ANNULEE, StatutCandidature.REFUSEE])
        if any((a := i.dernier_avis()) and a.decision == DecisionAvis.A_CORRIGER for i in idees):
            taches.append(_tache("document-text", _("L'incubateur demande de corriger votre BP/BMC"),
                                 reverse("pfe:mes_candidatures"), "warning"))

    if isinstance(profil, Enseignant):
        from .services import demandes_pour, projet_de

        demandes = list(demandes_pour(profil).select_related("binome"))
        if demandes:
            projets = {d.binome_id: projet_de(d.binome) for d in demandes}
            url = (reverse("suivi:dossier", args=[next(iter(projets.values())).pk]) if len(projets) == 1
                   else reverse("pfe:binomes_encadres"))
            taches.append(_tache("user-group", ngettext("%(n)d étudiant veut rejoindre un de vos projets",
                                                         "%(n)d étudiants veulent rejoindre vos projets", len(demandes))
                                 % {"n": len(demandes)}, url))

    if isinstance(profil, Enseignant) and user.a_droit("sujet.proposer"):
        from .views import a_traiter_par

        n = a_traiter_par(profil).count()
        if n:
            taches.append(_tache("inbox-arrow-down", ngettext("%(n)d candidature à examiner", "%(n)d candidatures à examiner", n)
                                 % {"n": n}, reverse("pfe:candidatures_recues")))
        n = SujetPFE.objects.filter(enseignant=profil, statut=StatutSujet.ARCHIVE).exclude(remarque="").count()
        if n:
            taches.append(_tache("x-circle", ngettext("%(n)d sujet refusé à revoir", "%(n)d sujets refusés à revoir", n)
                                 % {"n": n}, reverse("pfe:mes_sujets"), "warning"))

    if user.a_droit("sujet.valider"):
        filieres = rbac.filieres_couvertes(user, "sujet.valider")
        n = SujetPFE.objects.filter(filiere__in=filieres, statut__in=[StatutSujet.PROPOSE, StatutSujet.VALIDE],
                                    origine="ENSEIGNANT").count()
        if n:
            taches.append(_tache("check-badge", ngettext("%(n)d sujet à valider ou publier", "%(n)d sujets à valider ou publier", n)
                                 % {"n": n}, reverse("pfe:validation_sujets")))

    taches += _taches_classique(user, profil)

    if user.a_droit("incubateur.evaluer"):
        idees = CandidatureStartup.objects.exclude(statut__in=[StatutCandidature.ANNULEE, StatutCandidature.REFUSEE]
                                                   ).prefetch_related("avis")
        n = sum(1 for i in idees if not (avis := list(i.avis.all())) or avis[0].decision == DecisionAvis.A_CORRIGER)
        if n:
            taches.append(_tache("rocket-launch", ngettext("%(n)d idée Startup à évaluer", "%(n)d idées Startup à évaluer", n)
                                 % {"n": n}, reverse("pfe:incubateur_idees")))
    return taches


def _taches_classique(user, profil):
    """Circuit classique : vœux à classer, affectation à lancer or publier, recours, quotas."""
    from .services_classique import lancement_de
    from .views import annee_courante

    taches = []
    annee = annee_courante()
    campagnes = list(CampagneAffectation.objects.filter(type=TypeSujet.CLASSIQUE, annee_universitaire=annee))

    if isinstance(profil, Etudiant) and user.a_droit("candidature.deposer"):
        from .services import binome_annee

        binome = binome_annee(profil, annee)
        if binome is None and CampagneAffectation.objects.ouvertes().filter(annee_universitaire=annee).exists():
            taches.append(_tache("user-group", _("Formez votre groupe : la campagne PFE est ouverte"),
                                 reverse("pfe:binome")))
        elif (binome is not None and binome.campagne.type == TypeSujet.CLASSIQUE and binome.campagne.est_ouverte()
              and not binome.affectations.exists() and not VoeuClassique.objects.filter(binome=binome).exists()):
            taches.append(_tache("queue-list", _("Classez vos vœux avant le %(date)s")
                                 % {"date": binome.campagne.date_cloture.strftime("%d/%m/%Y")},
                                 reverse("pfe:voeux"), "warning"))

    if user.a_droit("affectation.lancer"):
        filieres = list(rbac.filieres_couvertes(user, "affectation.lancer").order_by("code"))
        for campagne in (c for c in campagnes if c.etat == "CLOTUREE"):
            for filiere in filieres:
                if not Binome.objects.filter(campagne=campagne).de_filiere(filiere).exists():
                    continue
                lancement = lancement_de(campagne, filiere)
                url = f"{reverse('pfe:affectation')}?campagne={campagne.pk}&filiere={filiere.pk}"
                if lancement is None:
                    taches.append(_tache("play", _("Lancer l'affectation par mérite — %(filiere)s") % {"filiere": filiere.code},
                                         url))
                elif not lancement.est_publie:
                    taches.append(_tache("megaphone", _("Publier les résultats d'affectation — %(filiere)s")
                                         % {"filiere": filiere.code}, url, "warning"))
        n = Recours.objects.filter(binome__membres__etudiant__filiere__in=filieres,
                                   statut=StatutRecours.EN_ATTENTE).distinct().count()
        if n:
            taches.append(_tache("hand-raised", ngettext("%(n)d recours à traiter", "%(n)d recours à traiter", n)
                                 % {"n": n}, reverse("pfe:recours"), "warning"))

    if user.a_droit("quota.fixer"):
        for campagne in (c for c in campagnes if c.etat != "CLOTUREE" and not c.quotas.exists()):
            taches.append(_tache("adjustments-horizontal", _("Établir le plan d'action : quotas de « %(campagne)s »")
                                 % {"campagne": campagne}, f"{reverse('pfe:plan_action')}?campagne={campagne.pk}"))
    return taches

