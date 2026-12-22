"""Tâches en attente des soutenances, affichées en tête du tableau de bord."""

from django.db.models import Exists, OuterRef
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from apps.accounts.models import Enseignant, Etudiant
from apps.accounts.rbac import filieres_couvertes
from apps.suivi.models import DossierProjet, StatutLivrable

from .models import Evaluation, Jury, ResultatFinal, RoleJury, Soutenance, StatutSoutenance
from .services import etat_deliberation


def _tache(icone, texte, url, ton="brand"):
    return {"icone": icone, "texte": texte, "url": url, "ton": ton}


def _lien(soutenances):
    """Une seule soutenance : sa fiche ; plusieurs : la liste."""
    if len(soutenances) == 1:
        return reverse("soutenances:soutenance", args=[soutenances[0].pk])
    return reverse("soutenances:mes_soutenances")


def _taches_etudiant(etudiant):
    taches = []
    s = (Soutenance.objects.a_venir().filter(dossier__in=DossierProjet.objects.de_etudiant(etudiant),
                                             session__planning_publie=True, date__gte=timezone.localdate())
         .select_related("salle").first())
    if s:
        taches.append(_tache("presentation-chart-line", _("Soutenance le %(date)s à %(heure)s, salle %(salle)s") % {
            "date": f"{s.date:%d/%m/%Y}", "heure": f"{s.heure_debut:%H:%M}", "salle": s.salle.code},
            reverse("soutenances:ma_soutenance")))
    # Corrections demandées par le jury : le dossier n'est plus « actif », le suivi ne les signale plus.
    if DossierProjet.objects.de_etudiant(etudiant).filter(
            soutenance__proces_verbal__date_limite_corrections__isnull=False, livrables__est_rapport_final=True,
            livrables__statut=StatutLivrable.A_CORRIGER).exists():
        taches.append(_tache("pencil-square", _("Rapport corrigé à déposer après la soutenance"),
                             reverse("soutenances:ma_soutenance"), "warning"))
    return taches


def _taches_jury(user):
    taches = []
    tenues = (Soutenance.objects.filter(statut=StatutSoutenance.TENUE, proces_verbal__isnull=True,
                                        jury__participations__utilisateur=user))
    validee = Evaluation.objects.filter(soutenance=OuterRef("pk"), evaluateur__utilisateur=user, validee=True)
    a_noter = list(tenues.exclude(jury__participations__in=user.participations_jury.filter(role_jury=RoleJury.INVITE))
                   .exclude(Exists(validee)))
    if a_noter:
        n = len(a_noter)
        taches.append(_tache("clipboard-document-check",
                             ngettext("%(n)d soutenance à évaluer", "%(n)d soutenances à évaluer", n) % {"n": n}, _lien(a_noter)))
    a_deliberer = [s for s in tenues.filter(jury__participations__in=user.participations_jury.filter(
        role_jury=RoleJury.PRESIDENT)) if etat_deliberation(s)["prete"]]
    if a_deliberer:
        n = len(a_deliberer)
        taches.append(_tache("scale", ngettext("%(n)d délibération possible", "%(n)d délibérations possibles", n) % {"n": n},
                             _lien(a_deliberer)))
    return taches


def taches_soutenances(user):
    taches = []
    profil = user.profil
    if isinstance(profil, Etudiant):
        taches += _taches_etudiant(profil)
    if isinstance(profil, Enseignant):
        taches += _taches_jury(user)
    n = Jury.objects.filter(approuve=False, session__cloturee=False,
                            session__filiere__in=filieres_couvertes(user, "jury.approuver")).count()
    if n:
        taches.append(_tache("user-group", ngettext("%(n)d jury à approuver", "%(n)d jurys à approuver", n) % {"n": n},
                             reverse("soutenances:jurys_a_approuver")))
    n = ResultatFinal.objects.filter(publie=False, soutenance__session__filiere__in=filieres_couvertes(user, "notes.publier")
                                     ).count()
    if n:
        taches.append(_tache("clipboard-document-check", ngettext("%(n)d résultat à publier", "%(n)d résultats à publier", n)
                             % {"n": n}, reverse("soutenances:publication_notes")))
    if user.a_droit("incubateur.evaluer"):
        attente = Soutenance.objects.filter(session__planning_publie=True, proces_verbal__isnull=True,
                                            dossier__affectation__campagne__type="STARTUP").exclude(
                                                statut=StatutSoutenance.ANNULEE)
        n = attente.filter(evaluation_bp_bmc__isnull=True).count()
        if n:
            taches.append(_tache("rocket-launch", ngettext("%(n)d évaluateur BP/BMC à désigner",
                                                           "%(n)d évaluateurs BP/BMC à désigner", n) % {"n": n},
                                 reverse("soutenances:startup")))
        n = attente.filter(evaluation_bp_bmc__note__isnull=True, evaluation_bp_bmc__isnull=False,
                           date__lte=timezone.localdate()).count()
        if n:
            taches.append(_tache("rocket-launch", ngettext("%(n)d note BP/BMC à transmettre",
                                                           "%(n)d notes BP/BMC à transmettre", n) % {"n": n},
                                 reverse("soutenances:startup")))
    return taches
