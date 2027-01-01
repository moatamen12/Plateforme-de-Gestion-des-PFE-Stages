"""tasks en attente liées to the internships, affichées en tête of array of bord."""

from django.db.models import Q
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from apps.accounts.models import ContactEntreprise, Enseignant, Etudiant

from .models import (
    AttestationStage,
    ConventionStage,
    DemandeStage,
    DossierIndemnisation,
    EtatConvention,
    RapportStage,
    StatutAttestation,
    StatutDemande,
    StatutIndemnisation,
)


def _tache(icone, texte, url, ton="brand"):
    return {"icone": icone, "texte": texte, "url": url, "ton": ton}


def taches_stages(user):
    taches = []
    profil = user.profil

    if isinstance(profil, Etudiant) and user.a_droit("stage.demander"):
        for d in DemandeStage.objects.filter(etudiant=profil, statut=StatutDemande.A_CONFIRMER,
                                             date_accord__isnull=True).select_related("entreprise"):
            taches.append(_tache("user-group", _("Répondez à la proposition de stage en groupe (%(e)s)") % {
                "e": d.entreprise}, reverse("stages:mon_stage", args=[d.pk]), "warning"))
        for d in DemandeStage.objects.filter(etudiant=profil, statut=StatutDemande.CONVENTION_GENEREE,
                                             convention__etat=EtatConvention.SIGNEE).select_related("entreprise"):
            rapport = d.get_rapport()
            if rapport is None and d.est_terminee_dans_le_temps:
                taches.append(_tache("document-text", _("Déposez votre rapport de stage (%(e)s)") % {"e": d.entreprise},
                                     reverse("stages:mon_stage", args=[d.pk]), "warning"))
            elif rapport is not None and rapport.remarque and not rapport.valide:
                taches.append(_tache("pencil-square", _("Corrigez votre rapport de stage"),
                                     reverse("stages:mon_stage", args=[d.pk]), "warning"))
        n = DossierIndemnisation.objects.filter(demande__etudiant=profil, statut=StatutIndemnisation.REJETE).count()
        if n:
            taches.append(_tache("banknotes", _("Complétez votre dossier d'indemnisation"),
                                 reverse("stages:mes_stages"), "warning"))

    if isinstance(profil, ContactEntreprise) and user.a_droit("offre.gerer"):
        n = DemandeStage.objects.filter(entreprise=profil.entreprise, statut=StatutDemande.DEPOSEE).count()
        if n:
            taches.append(_tache("inbox-arrow-down", ngettext("%(n)d demande de stage à examiner",
                                                               "%(n)d demandes de stage à examiner", n) % {"n": n},
                                 reverse("stages:demandes_recues")))
        n = (ConventionStage.objects.filter(demande__entreprise=profil.entreprise, etat=EtatConvention.VALIDEE).count()
             + AttestationStage.objects.filter(demande__entreprise=profil.entreprise,
                                               statut=StatutAttestation.EN_ATTENTE_ENTREPRISE).count())
        if n:
            taches.append(_tache("pencil-square", ngettext("%(n)d document à signer", "%(n)d documents à signer", n)
                                 % {"n": n}, reverse("stages:stagiaires")))

    if isinstance(profil, Enseignant):
        n = RapportStage.objects.filter(demande__encadrant=profil, valide=False, remarque="").count()
        if n:
            taches.append(_tache("briefcase", ngettext("%(n)d rapport de stage à valider",
                                                        "%(n)d rapports de stage à valider", n) % {"n": n},
                                 reverse("stages:stagiaires_encadres")))

    if user.a_droit("stage.gerer"):
        n = DemandeStage.objects.filter(
            Q(statut=StatutDemande.VALIDEE, convention__isnull=True)
            | Q(convention__etat=EtatConvention.SIGNEE, rapport__valide=True, attestation__isnull=True)).count()
        if n:
            taches.append(_tache("document-duplicate", ngettext("%(n)d convention ou attestation à établir",
                                                                 "%(n)d conventions ou attestations à établir", n)
                                 % {"n": n}, reverse("stages:demandes")))
        n = DossierIndemnisation.objects.filter(statut=StatutIndemnisation.DEPOSE).count()
        if n:
            taches.append(_tache("banknotes", ngettext("%(n)d dossier d'indemnisation à vérifier",
                                                        "%(n)d dossiers d'indemnisation à vérifier", n) % {"n": n},
                                 reverse("stages:indemnisations")))

    n = 0
    if user.a_droit("convention.signer"):
        n += ConventionStage.objects.filter(etat=EtatConvention.EN_ATTENTE).count()
        n += AttestationStage.objects.filter(statut=StatutAttestation.EN_ATTENTE_VICE_DOYEN).count()
    if user.a_droit("attestation.signer"):
        n += AttestationStage.objects.filter(statut=StatutAttestation.EN_ATTENTE_DOYEN).count()
    if n:
        taches.append(_tache("pencil-square", ngettext("%(n)d document à signer", "%(n)d documents à signer", n)
                             % {"n": n}, reverse("stages:a_signer")))

    if user.a_droit("indemnisation.traiter"):
        n = DossierIndemnisation.objects.filter(statut__in=[StatutIndemnisation.PIECES_VERIFIEES,
                                                            StatutIndemnisation.VALIDE]).count()
        if n:
            taches.append(_tache("banknotes", ngettext("%(n)d indemnisation à traiter", "%(n)d indemnisations à traiter",
                                                        n) % {"n": n}, reverse("stages:indemnisations")))
    return taches
