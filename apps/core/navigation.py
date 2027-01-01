"""
Barre latérale : a section by role active, more the entrées soumises à permission.

a Input without `url` is a module not again developed (affichée grisée).
a Input is visible if l'user détient l'a of `roles` (quand précisé)
and l'a of `permissions` (quand précisé).
each phase remplace the `url=None` of its module by the true name d'URL.
"""

from dataclasses import dataclass

from django.urls import reverse
from django.utils.translation import gettext
from django.utils.translation import gettext_noop as _


@dataclass(frozen=True)
class Entree:
    libelle: str  # msgid français ; traduit for display
    icone: str  # name Heroicons (voir apps/core/icones.py)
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
        Entree(_("Mon groupe"), "user-group", "pfe:binome", ("candidature.deposer",)),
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
        Entree(_("Groupes encadrés"), "user-group", "pfe:binomes_encadres", ("sujet.proposer",)),
        Entree(_("Stagiaires encadrés"), "briefcase", "stages:stagiaires_encadres", ("sujet.proposer",)),
        Entree(_("Soutenances"), "presentation-chart-line", "soutenances:mes_soutenances"),
    ],
    "RESPONSABLE_FILIERE": [
        Entree(_("Validation des sujets"), "check-badge", "pfe:validation_sujets", ("sujet.valider",)),
        Entree(_("Affectation"), "arrows-right-left", "pfe:affectation", ("affectation.lancer",)),
        Entree(_("Recours"), "hand-raised", "pfe:recours", ("affectation.lancer",)),
        Entree(_("Suivi des projets"), "folder-open", "suivi:projets_filiere", ("suivi.consulter",)),
        Entree(_("Planning des soutenances"), "calendar-days", "soutenances:sessions", ("soutenance.planifier",)),
        Entree(_("Statistiques de filière"), "chart-bar", "dashboard:statistiques", ("statistiques.consulter",)),
    ],
    "CHEF_DEPARTEMENT": [
        Entree(_("Campagnes PFE"), "megaphone", "pfe:campagnes", ("campagne.gerer",)),
        Entree(_("Affectation"), "arrows-right-left", "pfe:affectation", ("affectation.lancer",)),
        Entree(_("Suivi des projets"), "folder-open", "suivi:projets_filiere", ("suivi.consulter",)),
        Entree(_("Planning des soutenances"), "calendar-days", "soutenances:sessions", ("soutenance.planifier",)),
        Entree(_("Jurys à approuver"), "check-badge", "soutenances:jurys_a_approuver", ("jury.approuver",)),
        Entree(_("Publication des notes"), "clipboard-document-check", "soutenances:publication_notes", ("notes.publier",)),
        Entree(_("Grilles d'évaluation"), "scale", "soutenances:grilles", ("grille.gerer",)),
        Entree(_("Statistiques du département"), "chart-bar", "dashboard:statistiques", ("statistiques.consulter",)),
    ],
    "VICE_DOYEN": [
        Entree(_("Plan d'action & quotas"), "adjustments-horizontal", "pfe:plan_action", ("quota.fixer",)),
        Entree(_("Taille des groupes"), "users", "pfe:tailles_groupes", ("groupe.taille",)),
        Entree(_("Campagnes PFE"), "megaphone", "pfe:campagnes", ("campagne.gerer", "campagne.capacite")),
        Entree(_("Documents à signer"), "pencil-square", "stages:a_signer", ("convention.signer",)),
        Entree(_("Jurys à approuver"), "check-badge", "soutenances:jurys_a_approuver", ("jury.approuver",)),
        Entree(_("Grilles d'évaluation"), "scale", "soutenances:grilles", ("grille.gerer",)),
        Entree(_("Statistiques"), "chart-bar", "dashboard:statistiques", ("statistiques.consulter",)),
    ],
    "DOYEN": [
        Entree(_("Attestations à signer"), "pencil-square", "stages:a_signer", ("attestation.signer",)),
        Entree(_("Taille des groupes"), "users", "pfe:tailles_groupes", ("groupe.taille",)),
        Entree(_("Statistiques de la faculté"), "chart-bar", "dashboard:statistiques", ("statistiques.consulter",)),
    ],
    "RESPONSABLE_STAGES": [
        Entree(_("Demandes de stage"), "inbox-arrow-down", "stages:demandes", ("stage.gerer",)),
        Entree(_("Conventions & attestations"), "document-duplicate", "stages:documents", ("stage.gerer",)),
        Entree(_("Indemnisations"), "banknotes", "stages:indemnisations", ("stage.gerer",)),
        Entree(_("Entreprises"), "building-office-2", "stages:entreprises", ("stage.gerer",)),
        Entree(_("Statistiques des stages"), "chart-bar", "dashboard:statistiques", ("statistiques.consulter",)),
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
    Entree(_("Statistiques"), "chart-bar", "dashboard:statistiques", ("statistiques.consulter",)),
    Entree(_("Assistant IA"), "sparkles", "ia:administration", ("ia.configurer",)),
    Entree(_("Journal d'audit"), "document-magnifying-glass", "accounts:journal_audit", ("audit.consulter",)),
]

# Libellés of TypeRole (apps/accounts/models.py) affichés as titres of section :
# déclarés ici for be extraits by makemessages.
_TITRES_ROLES = [
    _("Enseignant"), _("Étudiant"), _("Chef de département"), _("Responsable de filière"),
    _("Vice-doyen chargé de la pédagogie"), _("Doyen"), _("Responsable des stages"),
    _("Responsable de la bibliothèque"), _("Responsable de l'incubateur"), _("Agent de scolarité"),
    _("Agent de comptabilité"), _("Administrateur"), _("Entreprise d'accueil"), _("Administration"),
]


def page_active(menu, chemin):
    """Entrée du menu à laquelle appartient `chemin`, pour le fil d'Ariane de la barre du haut.

    Une page de détail (…/utilisateurs/12/) se rattache à l'entrée dont l'adresse est le plus
    long préfixe de la sienne. None si aucune entrée ne convient.
    """
    accueil = reverse("dashboard:accueil")
    trouvee = None
    for section, entrees in menu:
        for entree in entrees:
            if not entree.url:
                continue
            lien = reverse(entree.url)
            if chemin != lien and (lien == accueil or not chemin.startswith(lien)):
                continue
            if trouvee is None or len(lien) > len(trouvee["lien"]):
                trouvee = {"section": section, "libelle": entree.libelle_traduit, "lien": lien,
                           "accueil": lien == accueil}
    return trouvee


def menu_pour(user):
    """list of sections (titre, [Entree]) for the barre latérale."""
    if user is None or not user.is_authenticated:
        return []
    from apps.accounts.models import TypeRole
    from apps.accounts.rbac import a_un_droit, codes_roles_actifs

    sections = [("", GENERAL)]
    roles = codes_roles_actifs(user)
    for code, libelle in TypeRole.choices:  # ordre stable of sections
        if code in roles and code in PAR_ROLE:
            entrees = [e if not e.permissions or a_un_droit(user, e.permissions) else Entree(e.libelle, e.icone)
                       for e in PAR_ROLE[code]]
            sections.append((gettext(libelle), entrees))
    deja = {e.url for _titre, entrees in sections for e in entrees if e.url}  # ex. the statistiques of doyen
    admin = [e for e in ADMINISTRATION if a_un_droit(user, e.permissions) and e.url not in deja]
    if admin:
        sections.append((gettext("Administration"), admin))
    return sections
