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
    Entree(_("Notifications"), "bell", "notifications:liste"),
    Entree(_("Messagerie"), "chat-bubble-left-right", "suivi:messagerie"),
    Entree(_("Bibliothèque des PFE"), "building-library", "suivi:archives"),
]

PAR_ROLE = {
    "ETUDIANT": [
        Entree(_("Mon binôme"), "user-group", "pfe:binome", ("candidature.deposer",)),
        Entree(_("Mes vœux"), "queue-list", "pfe:voeux", ("candidature.deposer",)),
        Entree(_("Sujets Startup"), "academic-cap", "pfe:sujets", ("candidature.deposer",)),
        Entree(_("Mes candidatures"), "light-bulb", "pfe:mes_candidatures", ("candidature.deposer",)),
        Entree(_("Offres de stage"), "magnifying-glass", "stages:offres", ("stage.demander",)),
        Entree(_("Mes stages"), "briefcase", "stages:mes_stages", ("stage.demander",)),
        Entree(_("Mon projet"), "folder-open", "suivi:mon_projet"),
        Entree(_("Ma soutenance"), "presentation-chart-line", "soutenances:ma_soutenance"),
    ],
    "ENSEIGNANT": [
        Entree(_("Mes sujets"), "document-text", "pfe:mes_sujets", ("sujet.proposer",)),
        Entree(_("Candidatures reçues"), "inbox-arrow-down", "pfe:candidatures_recues", ("sujet.proposer",)),
        Entree(_("Projets encadrés"), "folder-open", "suivi:projets", ("sujet.proposer",)),
        Entree(_("Binômes encadrés"), "user-group", "pfe:binomes_encadres", ("sujet.proposer",)),
        Entree(_("Stagiaires encadrés"), "briefcase", "stages:stagiaires_encadres", ("sujet.proposer",)),
        Entree(_("Soutenances"), "presentation-chart-line", "soutenances:mes_soutenances"),
    ],
    "RESPONSABLE_FILIERE": [
        Entree(_("Validation des sujets"), "check-badge", "pfe:validation_sujets", ("sujet.valider",)),
        Entree(_("Affectation"), "arrows-right-left", "pfe:affectation", ("affectation.lancer",)),
        Entree(_("Recours"), "hand-raised", "pfe:recours", ("affectation.lancer",)),
        Entree(_("Suivi des projets"), "folder-open", "suivi:projets_filiere", ("suivi.consulter",)),
        Entree(_("Planning des soutenances"), "calendar-days", "soutenances:sessions", ("soutenance.planifier",)),
        Entree(_("Statistiques de filière"), "chart-bar"),
    ],
    "CHEF_DEPARTEMENT": [
        Entree(_("Campagnes PFE"), "megaphone", "pfe:campagnes", ("campagne.gerer",)),
        Entree(_("Affectation"), "arrows-right-left", "pfe:affectation", ("affectation.lancer",)),
        Entree(_("Suivi des projets"), "folder-open", "suivi:projets_filiere", ("suivi.consulter",)),
        Entree(_("Planning des soutenances"), "calendar-days", "soutenances:sessions", ("soutenance.planifier",)),
        Entree(_("Jurys à approuver"), "check-badge", "soutenances:jurys_a_approuver", ("jury.approuver",)),
        Entree(_("Publication des notes"), "clipboard-document-check", "soutenances:publication_notes", ("notes.publier",)),
        Entree(_("Grilles d'évaluation"), "scale", "soutenances:grilles", ("grille.gerer",)),
    ],
    "VICE_DOYEN": [
        Entree(_("Plan d'action & quotas"), "adjustments-horizontal", "pfe:plan_action", ("quota.fixer",)),
        Entree(_("Campagnes PFE"), "megaphone", "pfe:campagnes", ("campagne.gerer", "campagne.capacite")),
        Entree(_("Documents à signer"), "pencil-square", "stages:a_signer", ("convention.signer",)),
        Entree(_("Jurys à approuver"), "check-badge", "soutenances:jurys_a_approuver", ("jury.approuver",)),
        Entree(_("Grilles d'évaluation"), "scale", "soutenances:grilles", ("grille.gerer",)),
        Entree(_("Statistiques"), "chart-bar"),
    ],
    "DOYEN": [
        Entree(_("Attestations à signer"), "pencil-square", "stages:a_signer", ("attestation.signer",)),
        Entree(_("Statistiques de la faculté"), "chart-bar"),
    ],
    "RESPONSABLE_STAGES": [
        Entree(_("Demandes de stage"), "inbox-arrow-down", "stages:demandes", ("stage.gerer",)),
        Entree(_("Conventions & attestations"), "document-duplicate", "stages:documents", ("stage.gerer",)),
        Entree(_("Indemnisations"), "banknotes", "stages:indemnisations", ("stage.gerer",)),
        Entree(_("Entreprises"), "building-office-2", "stages:entreprises", ("stage.gerer",)),
    ],
    "RESPONSABLE_INCUBATEUR": [
        Entree(_("Idées Startup"), "rocket-launch", "pfe:incubateur_idees", ("incubateur.evaluer",)), Entree(_("Formations"), "presentation-chart-line", "pfe:formations", ("formation.gerer",)),
        Entree(_("Soutenances Startup"), "calendar-days", "soutenances:startup", ("incubateur.evaluer",)),
    ],
    "RESPONSABLE_BIBLIOTHEQUE": [Entree(_("Rapports à archiver"), "archive-box", "suivi:a_archiver", ("archive.gerer",))],
    "AGENT_COMPTABILITE": [Entree(_("Indemnisations"), "banknotes", "stages:indemnisations", ("indemnisation.traiter",))],
    "AGENT_SCOLARITE": [Entree(_("Dossiers étudiants"), "folder")],
    "ENTREPRISE": [
        Entree(_("Mes offres"), "clipboard-document-list", "stages:mes_offres", ("offre.gerer",)),
        Entree(_("Demandes reçues"), "inbox-arrow-down", "stages:demandes_recues", ("offre.gerer",)),
        Entree(_("Stagiaires"), "identification", "stages:stagiaires", ("offre.gerer",)),
    ],
}

ADMINISTRATION = [
    Entree(_("Utilisateurs"), "users", "accounts:utilisateurs", ("comptes.gerer", "profils.gerer")),
    Entree(_("Import CSV"), "arrow-up-tray", "accounts:import_csv", ("comptes.gerer", "profils.gerer")),
    Entree(_("Départements & filières"), "building-library", "accounts:referentiels", ("referentiels.gerer",)),
    Entree(_("Rôles & permissions"), "shield-check", "accounts:matrice_roles", ("roles.configurer",)),
    Entree(_("Paramètres"), "cog-6-tooth", "accounts:parametres", ("parametres.gerer",)),
    Entree(_("Assistant IA"), "sparkles", "ia:administration", ("ia.configurer",)),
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
            entrees = [e if not e.permissions or a_un_droit(user, e.permissions) else Entree(e.libelle, e.icone)
                       for e in PAR_ROLE[code]]
            sections.append((gettext(libelle), entrees))
    admin = [e for e in ADMINISTRATION if a_un_droit(user, e.permissions)]
    if admin:
        sections.append((gettext("Administration"), admin))
    return sections
