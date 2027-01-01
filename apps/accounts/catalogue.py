"""
Catalogue of permissions fonctionnelles and of leurs roles by default.

C'is the source of truth in the code : after each `migrate`, the roles and
the permissions missing ones are created (voir rbac.synchroniser_rbac).
a permission new receives its roles by default ; a permission already en
database n'is never modifiée, for respecter the réglages faits in the console.

each phase adds ici its permissions (topic.proposer, convention.validate…).
"""

from django.utils.translation import gettext_noop as _  # traduit for display, French in the database

PERMISSIONS = {
    # Phase 1 — accounts and permissions
    "comptes.gerer": _("Créer, modifier et désactiver tous les comptes"),
    "profils.gerer": _("Gérer les profils étudiants et enseignants de sa portée (import CSV inclus)"),
    "roles.attribuer": _("Attribuer et retirer des rôles aux utilisateurs"),
    "roles.configurer": _("Modifier les permissions accordées par chaque rôle"),
    "referentiels.gerer": _("Gérer les départements et les filières"),
    "parametres.gerer": _("Modifier les paramètres de la plateforme"),
    "audit.consulter": _("Consulter le journal d'audit"),
    # Phase 3 — circuit PFE Startup (socle commun at circuit classique)
    "campagne.gerer": _("Créer les campagnes d'affectation et fixer leur calendrier"),
    "campagne.capacite": _("Fixer la capacité maximale des sujets d'une campagne"),
    "sujet.proposer": _("Proposer des sujets de PFE et statuer sur les candidatures reçues"),
    "sujet.valider": _("Valider, publier ou refuser les sujets de sa portée"),
    "candidature.deposer": _("Former un groupe, postuler et proposer une idée Startup"),
    "incubateur.evaluer": _("Rendre un avis sur les idées Startup (BP, BMC)"),
    "formation.gerer": _("Planifier les formations Startup et inscrire les groupes"),
    # Phase 2 — circuit PFE classique
    "quota.fixer": _("Établir le plan d'action des PFE et fixer les quotas de sujets par filière"),
    "groupe.taille": _("Fixer le nombre minimal et maximal d'étudiants par projet : PFE classique, PFE Startup et stage"),
    "affectation.lancer": _("Lancer, ajuster et publier l'affectation par mérite ; traiter les recours"),
    # Phase 4 — internships
    "stage.demander": _("Consulter les offres, déposer des demandes de stage, le rapport et le dossier d'indemnisation"),
    "stage.gerer": _("Gérer les entreprises, les demandes, les conventions, les attestations et les pièces de stage"),
    "offre.gerer": _("Portail entreprise : publier des offres, statuer sur les demandes, signer et évaluer"),
    "convention.signer": _("Signer les conventions de stage et viser les attestations"),
    "attestation.signer": _("Signer les attestations de stage (signature finale)"),
    "indemnisation.traiter": _("Valider et mettre en paiement les indemnités de stage"),
    # Phase 5 — suivi
    "suivi.consulter": _("Consulter le suivi de tous les projets de sa portée"),
    "archive.gerer": _("Contrôler et archiver les rapports finaux de PFE"),
    # Phase 6 — defenses
    "soutenance.planifier": _("Organiser les sessions de soutenance : salles, jurys, planning"),
    "jury.approuver": _("Approuver la composition des jurys de soutenance"),
    "grille.gerer": _("Créer et valider les grilles d'évaluation"),
    "notes.publier": _("Publier les résultats des soutenances"),
    # Phase 7 — IA
    "ia.configurer": _("Gérer la base de connaissances de l'assistant et consulter l'usage de l'IA"),
    # Phase 8 — statistiques
    "statistiques.consulter": _("Consulter les statistiques et tableaux de bord de sa portée"),
}

ROLES_PAR_DEFAUT = {
    "comptes.gerer": ["ADMINISTRATEUR"],
    "profils.gerer": ["ADMINISTRATEUR", "CHEF_DEPARTEMENT", "AGENT_SCOLARITE"],
    "roles.attribuer": ["ADMINISTRATEUR"],
    "roles.configurer": ["ADMINISTRATEUR"],
    "referentiels.gerer": ["ADMINISTRATEUR", "CHEF_DEPARTEMENT"],
    "parametres.gerer": ["ADMINISTRATEUR"],
    "audit.consulter": ["ADMINISTRATEUR", "DOYEN"],
    "campagne.gerer": ["ADMINISTRATEUR", "CHEF_DEPARTEMENT", "VICE_DOYEN"],
    "campagne.capacite": ["ADMINISTRATEUR", "VICE_DOYEN"],
    "sujet.proposer": ["ENSEIGNANT"],
    "sujet.valider": ["ADMINISTRATEUR", "RESPONSABLE_FILIERE", "CHEF_DEPARTEMENT"],
    "candidature.deposer": ["ETUDIANT"],
    "incubateur.evaluer": ["RESPONSABLE_INCUBATEUR"],
    "formation.gerer": ["RESPONSABLE_INCUBATEUR"],
    "quota.fixer": ["ADMINISTRATEUR", "VICE_DOYEN"],
    "groupe.taille": ["VICE_DOYEN", "DOYEN"],
    "affectation.lancer": ["ADMINISTRATEUR", "RESPONSABLE_FILIERE", "CHEF_DEPARTEMENT"],
    "stage.demander": ["ETUDIANT"],
    "stage.gerer": ["ADMINISTRATEUR", "RESPONSABLE_STAGES"],
    "offre.gerer": ["ENTREPRISE"],
    "convention.signer": ["VICE_DOYEN"],
    "attestation.signer": ["DOYEN"],
    "indemnisation.traiter": ["AGENT_COMPTABILITE"],
    "suivi.consulter": ["ADMINISTRATEUR", "RESPONSABLE_FILIERE", "CHEF_DEPARTEMENT", "VICE_DOYEN"],
    "archive.gerer": ["RESPONSABLE_BIBLIOTHEQUE"],
    "soutenance.planifier": ["ADMINISTRATEUR", "RESPONSABLE_FILIERE", "CHEF_DEPARTEMENT"],
    "jury.approuver": ["CHEF_DEPARTEMENT", "VICE_DOYEN"],
    "grille.gerer": ["ADMINISTRATEUR", "VICE_DOYEN", "CHEF_DEPARTEMENT"],
    "notes.publier": ["ADMINISTRATEUR", "CHEF_DEPARTEMENT"],
    "ia.configurer": ["ADMINISTRATEUR"],
    "statistiques.consulter": ["ADMINISTRATEUR", "RESPONSABLE_FILIERE", "CHEF_DEPARTEMENT", "VICE_DOYEN", "DOYEN",
                               "RESPONSABLE_STAGES"],
}
