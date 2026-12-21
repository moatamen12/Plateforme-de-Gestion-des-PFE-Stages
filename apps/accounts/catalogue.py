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
}

ROLES_PAR_DEFAUT = {
    "comptes.gerer": ["ADMINISTRATEUR"],
    "profils.gerer": ["ADMINISTRATEUR", "CHEF_DEPARTEMENT", "AGENT_SCOLARITE"],
    "roles.attribuer": ["ADMINISTRATEUR"],
    "roles.configurer": ["ADMINISTRATEUR"],
    "referentiels.gerer": ["ADMINISTRATEUR", "CHEF_DEPARTEMENT"],
    "parametres.gerer": ["ADMINISTRATEUR"],
    "audit.consulter": ["ADMINISTRATEUR", "DOYEN"],
}
