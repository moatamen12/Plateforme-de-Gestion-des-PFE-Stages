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
    libelle: str  # msgid français ; traduit à l'affichage
    icone: str  # nom Heroicons (voir apps/core/icones.py)
    url: str | None = None
    permissions: tuple = ()

    @property
    def libelle_traduit(self):
        return gettext(self.libelle)


GENERAL = [
    Entree(_("Tableau de bord"), "home", "dashboard:accueil"),
    Entree(_("Mon compte"), "user-circle", "accounts:mon_compte"),
    Entree(_("Notifications"), "bell"),
    Entree(_("Messagerie"), "chat-bubble-left-right"),
]

PAR_ROLE = {
    "ETUDIANT": [
        Entree(_("Sujets PFE"), "academic-cap"), Entree(_("Mon binôme"), "user-group"),
        Entree(_("Mes vœux"), "queue-list"), Entree(_("Idée Startup"), "light-bulb"),
        Entree(_("Mes stages"), "briefcase"), Entree(_("Mon projet"), "folder-open"),
    ],
    "ENSEIGNANT": [
        Entree(_("Mes sujets"), "document-text"), Entree(_("Candidatures Startup"), "rocket-launch"),
        Entree(_("Binômes encadrés"), "user-group"), Entree(_("Soutenances"), "presentation-chart-line"),
    ],
    "RESPONSABLE_FILIERE": [
        Entree(_("Validation des sujets"), "check-badge"), Entree(_("Affectation"), "arrows-right-left"),
        Entree(_("Planning des soutenances"), "calendar-days"),
        Entree(_("Statistiques de filière"), "chart-bar"),
    ],
    "CHEF_DEPARTEMENT": [
        Entree(_("Campagnes PFE"), "megaphone"),
        Entree(_("Publication des notes"), "clipboard-document-check"),
    ],
    "VICE_DOYEN": [
        Entree(_("Plan d'action & quotas"), "adjustments-horizontal"),
        Entree(_("Documents à signer"), "pencil-square"), Entree(_("Statistiques"), "chart-bar"),
    ],
    "DOYEN": [
        Entree(_("Attestations à signer"), "pencil-square"),
        Entree(_("Statistiques de la faculté"), "chart-bar"),
    ],
    "RESPONSABLE_STAGES": [
        Entree(_("Demandes de stage"), "inbox-arrow-down"), Entree(_("Conventions"), "document-duplicate"),
        Entree(_("Attestations"), "document-check"),
    ],
    "RESPONSABLE_INCUBATEUR": [
        Entree(_("Idées Startup"), "rocket-launch"), Entree(_("Formations"), "presentation-chart-line"),
    ],
    "RESPONSABLE_BIBLIOTHEQUE": [Entree(_("Rapports à archiver"), "archive-box")],
    "AGENT_COMPTABILITE": [Entree(_("Indemnisations"), "banknotes")],
    "AGENT_SCOLARITE": [Entree(_("Dossiers étudiants"), "folder")],
    "ENTREPRISE": [
        Entree(_("Mes offres"), "clipboard-document-list"), Entree(_("Demandes reçues"), "inbox-arrow-down"),
        Entree(_("Stagiaires"), "identification"),
    ],
}

ADMINISTRATION = [
    Entree(_("Utilisateurs"), "users", "accounts:utilisateurs", ("comptes.gerer", "profils.gerer")),
    Entree(_("Import CSV"), "arrow-up-tray", "accounts:import_csv", ("comptes.gerer", "profils.gerer")),
    Entree(_("Départements & filières"), "building-library", "accounts:referentiels", ("referentiels.gerer",)),
    Entree(_("Rôles & permissions"), "shield-check", "accounts:matrice_roles", ("roles.configurer",)),
    Entree(_("Paramètres"), "cog-6-tooth", "accounts:parametres", ("parametres.gerer",)),
    Entree(_("Journal d'audit"), "document-magnifying-glass", "accounts:journal_audit", ("audit.consulter",)),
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
