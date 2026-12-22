"""
Catalogue des permissions fonctionnelles et de leurs rôles par défaut.

C'est la source de vérité dans le code : après chaque `migrate`, les rôles et
les permissions manquants sont créés (voir rbac.synchroniser_rbac).
Une permission NOUVELLE reçoit ses rôles par défaut ; une permission déjà en
base n'est jamais modifiée, pour respecter les réglages faits dans la console.

Chaque phase ajoute ici ses permissions (sujet.proposer, convention.valider…).
"""

PERMISSIONS = {
    # Phase 1 — comptes et habilitations
    "comptes.gerer": "Créer, modifier et désactiver tous les comptes",
    "profils.gerer": "Gérer les profils étudiants et enseignants de sa portée (import CSV inclus)",
    "roles.attribuer": "Attribuer et retirer des rôles aux utilisateurs",
    "roles.configurer": "Modifier les permissions accordées par chaque rôle",
    "referentiels.gerer": "Gérer les départements et les filières",
    "parametres.gerer": "Modifier les paramètres de la plateforme",
    "audit.consulter": "Consulter le journal d'audit",
    # Phase 3 — circuit PFE Startup (socle commun au circuit classique)
    "campagne.gerer": "Créer les campagnes d'affectation et fixer leur calendrier",
    "campagne.capacite": "Fixer la capacité maximale des sujets d'une campagne",
    "sujet.proposer": "Proposer des sujets de PFE et statuer sur les candidatures reçues",
    "sujet.valider": "Valider, publier ou refuser les sujets de sa portée",
    "candidature.deposer": "Former un binôme, postuler et proposer une idée Startup",
    "incubateur.evaluer": "Rendre un avis sur les idées Startup (BP, BMC)",
    "formation.gerer": "Planifier les formations Startup et inscrire les binômes",
    # Phase 2 — circuit PFE classique
    "quota.fixer": "Établir le plan d'action des PFE et fixer les quotas de sujets par filière",
    "affectation.lancer": "Lancer, ajuster et publier l'affectation par mérite ; traiter les recours",
    # Phase 4 — stages
    "stage.demander": "Consulter les offres, déposer des demandes de stage, le rapport et le dossier d'indemnisation",
    "stage.gerer": "Gérer les entreprises, les demandes, les conventions, les attestations et les pièces de stage",
    "offre.gerer": "Portail entreprise : publier des offres, statuer sur les demandes, signer et évaluer",
    "convention.signer": "Signer les conventions de stage et viser les attestations",
    "attestation.signer": "Signer les attestations de stage (signature finale)",
    "indemnisation.traiter": "Valider et mettre en paiement les indemnités de stage",
    # Phase 5 — suivi
    "suivi.consulter": "Consulter le suivi de tous les projets de sa portée",
    "archive.gerer": "Contrôler et archiver les rapports finaux de PFE",
    # Phase 6 — soutenances
    "soutenance.planifier": "Organiser les sessions de soutenance : salles, jurys, planning",
    "jury.approuver": "Approuver la composition des jurys de soutenance",
    "grille.gerer": "Créer et valider les grilles d'évaluation",
    "notes.publier": "Publier les résultats des soutenances",
    # Phase 7 — IA
    "ia.configurer": "Gérer la base de connaissances de l'assistant et consulter l'usage de l'IA",
    # Phase 8 — statistiques
    "statistiques.consulter": "Consulter les statistiques et tableaux de bord de sa portée",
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
