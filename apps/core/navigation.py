"""
Barre latérale : une section par rôle actif, plus les entrées soumises à permission.

Une entrée sans `url` est un module pas encore développé (affichée grisée).
Une entrée est visible si l'utilisateur détient l'un des `roles` (quand précisé)
ET l'une des `permissions` (quand précisé).
Chaque phase remplace les `url=None` de son module par le vrai nom d'URL.
"""

from dataclasses import dataclass

from django.utils.translation import gettext
from django.utils.translation import gettext_noop as _


@dataclass(frozen=True)
class Entree:
    libelle: str  # msgid français ; traduit à l'affichage (voir menu_pour)
    url: str | None = None
    permissions: tuple = ()

    @property
    def libelle_traduit(self):
        return gettext(self.libelle)


GENERAL = [
    Entree(_("Tableau de bord"), "dashboard:accueil"),
    Entree(_("Mon compte"), "accounts:mon_compte"),
    Entree(_("Notifications")),
    Entree(_("Messagerie")),
]

PAR_ROLE = {
    "ETUDIANT": [Entree(_("Sujets PFE")), Entree(_("Mon binôme")), Entree(_("Mes vœux")),
                 Entree(_("Idée Startup")), Entree(_("Mes stages")), Entree(_("Mon projet"))],
    "ENSEIGNANT": [Entree(_("Mes sujets")), Entree(_("Candidatures Startup")),
                   Entree(_("Binômes encadrés")), Entree(_("Soutenances"))],
    "RESPONSABLE_FILIERE": [Entree(_("Validation des sujets")), Entree(_("Affectation")),
                            Entree(_("Planning des soutenances")), Entree(_("Statistiques de filière"))],
    "CHEF_DEPARTEMENT": [Entree(_("Campagnes PFE")), Entree(_("Publication des notes"))],
    "VICE_DOYEN": [Entree(_("Plan d'action & quotas")), Entree(_("Documents à signer")), Entree(_("Statistiques"))],
    "DOYEN": [Entree(_("Attestations à signer")), Entree(_("Statistiques de la faculté"))],
    "RESPONSABLE_STAGES": [Entree(_("Demandes de stage")), Entree(_("Conventions")), Entree(_("Attestations"))],
    "RESPONSABLE_INCUBATEUR": [Entree(_("Idées Startup")), Entree(_("Formations"))],
    "RESPONSABLE_BIBLIOTHEQUE": [Entree(_("Rapports à archiver"))],
    "AGENT_COMPTABILITE": [Entree(_("Indemnisations"))],
    "AGENT_SCOLARITE": [Entree(_("Dossiers étudiants"))],
    "ENTREPRISE": [Entree(_("Mes offres")), Entree(_("Demandes reçues")), Entree(_("Stagiaires"))],
}

ADMINISTRATION = [
    Entree(_("Utilisateurs"), "accounts:utilisateurs", ("comptes.gerer", "profils.gerer")),
    Entree(_("Import CSV"), "accounts:import_csv", ("comptes.gerer", "profils.gerer")),
    Entree(_("Départements & filières"), "accounts:referentiels", ("referentiels.gerer",)),
    Entree(_("Rôles & permissions"), "accounts:matrice_roles", ("roles.configurer",)),
    Entree(_("Paramètres"), "accounts:parametres", ("parametres.gerer",)),
    Entree(_("Journal d'audit"), "accounts:journal_audit", ("audit.consulter",)),
]


# Libellés de TypeRole (apps/accounts/models.py) affichés comme titres de section :
# déclarés ici pour être extraits par makemessages.
_TITRES_ROLES = [
    _("Enseignant"), _("Étudiant"), _("Chef de département"), _("Responsable de filière"),
    _("Vice-doyen chargé de la pédagogie"), _("Doyen"), _("Responsable des stages"),
    _("Responsable de la bibliothèque"), _("Responsable de l'incubateur"), _("Agent de scolarité"),
    _("Agent de comptabilité"), _("Administrateur"), _("Entreprise d'accueil"), _("Administration"),
]


def menu_pour(user):
    """Liste de sections (titre, [Entree]) pour la barre latérale."""
    if user is None or not user.is_authenticated:
        return []
    from apps.accounts.models import TypeRole
    from apps.accounts.rbac import a_un_droit, codes_roles_actifs

    sections = [("", GENERAL)]
    roles = codes_roles_actifs(user)
    for code, libelle in TypeRole.choices:  # ordre stable des sections
        if code in roles and code in PAR_ROLE:
            sections.append((gettext(libelle), PAR_ROLE[code]))
    admin = [e for e in ADMINISTRATION if a_un_droit(user, e.permissions)]
    if admin:
        sections.append((gettext("Administration"), admin))
    return sections
