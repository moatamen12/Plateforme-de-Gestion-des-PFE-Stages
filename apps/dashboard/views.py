import datetime

from django.db.models import Count, Q
from django.shortcuts import render
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.accounts.models import TypeUtilisateur, Utilisateur
from apps.accounts.permissions import permission_requise
from apps.accounts.rbac import a_un_droit, attributions_actives
from apps.core.models import JournalAudit
from apps.pfe.taches import taches_pour
from apps.soutenances.taches import taches_soutenances
from apps.stages.taches import taches_stages
from apps.suivi.taches import taches_suivi

from .statistiques import TableauStatistiques

# Contenu of the page d'accueil publique : (icône, titre, text)
PARCOURS = [
    ("document-text", _("Proposition des sujets"), _("Les enseignants déposent leurs sujets, validés puis publiés par la filière.")),
    ("queue-list", _("Vœux et affectation"), _("Les binômes classent leurs vœux ; l'affectation suit le mérite et les capacités.")),
    ("folder-open", _("Suivi du projet"), _("Livrables, journal de bord, rencontres et remarques de l'encadrant.")),
    ("presentation-chart-line", _("Soutenance"), _("Planning, jurys, grilles d'évaluation et procès-verbal.")),
]
MODULES = [
    ("academic-cap", _("PFE classiques"), _("Dépôt et validation des sujets, constitution des binômes, vœux classés et affectation par ordre de mérite.")),
    ("rocket-launch", _("PFE Startup"), _("Soumission des idées innovantes, choix de l'encadrant, avis de l'incubateur et formations.")),
    ("briefcase", _("Stages"), _("Demandes, conventions, attestations et dossiers d'indemnisation, avec les entreprises d'accueil.")),
    ("folder-open", _("Suivi des travaux"), _("Dépôt des livrables, versions, commentaires de l'encadrant et journal de bord.")),
    ("calendar-days", _("Soutenances"), _("Sessions, salles, jurys, évaluations pondérées et publication des résultats.")),
    ("sparkles", _("Assistant intelligent"), _("Détection des sujets similaires, chatbot, résumés de documents et alertes de retard.")),
]
PUBLICS = [
    ("academic-cap", _("Étudiants"), _("Choisir un sujet, suivre son projet et ses démarches de stage.")),
    ("user-group", _("Enseignants"), _("Proposer des sujets, encadrer et évaluer les binômes.")),
    ("building-library", _("Administration"), _("Piloter les campagnes, les conventions et les soutenances.")),
    ("building-office-2", _("Entreprises & incubateur"), _("Publier des offres, accueillir des stagiaires, accompagner les startups.")),
]


def _statistiques_admin():
    """Indicateurs of the console (only for which gère the accounts)."""
    depuis = timezone.now() - datetime.timedelta(hours=24)
    comptes = Utilisateur.objects.aggregate(
        actifs=Count("id", filter=Q(is_active=True)),
        total=Count("id"),
        etudiants=Count("id", filter=Q(type_utilisateur=TypeUtilisateur.ETUDIANT, is_active=True)),
        enseignants=Count("id", filter=Q(type_utilisateur=TypeUtilisateur.ENSEIGNANT, is_active=True)),
    )
    journal = JournalAudit.objects.filter(date__gte=depuis).aggregate(
        connexions=Count("id", filter=Q(action="CONNEXION")),
        echecs=Count("id", filter=Q(action="ECHEC_CONNEXION")),
    )
    return {**comptes, **journal}


def accueil(request):
    if not request.user.is_authenticated:
        return render(request, "dashboard/accueil.html", {
            "parcours": PARCOURS, "modules": MODULES, "publics": PUBLICS,
        })
    user = request.user
    attributions = attributions_actives(user).select_related("role", "departement", "filiere")
    est_gestionnaire = a_un_droit(user, ("comptes.gerer", "profils.gerer"))
    contexte = {
        "attributions": attributions,
        "profil": user.profil,
        "aujourd_hui": timezone.localdate(),
        "stats": _statistiques_admin() if a_un_droit(user, ("comptes.gerer",)) else None,
        "est_gestionnaire": est_gestionnaire,
        "activite": JournalAudit.objects.select_related("utilisateur")[:6]
        if a_un_droit(user, ("audit.consulter",)) else None,
        "mes_connexions": JournalAudit.objects.filter(utilisateur=user, action="CONNEXION")[:3],
        "taches": taches_pour(user) + taches_stages(user) + taches_suivi(user) + taches_soutenances(user),
    }
    return render(request, "dashboard/tableau_de_bord.html", contexte)


@permission_requise("statistiques.consulter")
def statistiques(request):
    """Chiffres of l'year, limités to the filières of the portée ; the page not modifie rien."""
    tableau = TableauStatistiques(request.user, request.GET.get("annee", ""), request.GET.get("filiere", ""))
    return render(request, "dashboard/statistiques.html", {"t": tableau})
