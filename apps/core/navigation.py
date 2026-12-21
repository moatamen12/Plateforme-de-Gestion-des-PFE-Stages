"""
Barre latérale selon le rôle.

Chaque entrée : (libellé, nom d'URL ou None si le module n'existe pas encore).
Phase 1 : `menu_pour` lira les rôles actifs de l'utilisateur
(Utilisateur.roles_actifs()) et fusionnera les menus correspondants.
"""

MENU_COMMUN = [
    ("Tableau de bord", "dashboard:accueil"),
    ("Notifications", None),
    ("Messagerie", None),
]

MENU_PAR_ROLE = {
    "ETUDIANT": [("Sujets PFE", None), ("Mon binôme", None), ("Mes vœux", None),
                 ("Idée Startup", None), ("Mes stages", None), ("Mon projet", None)],
    "ENSEIGNANT": [("Mes sujets", None), ("Candidatures Startup", None),
                   ("Binômes encadrés", None), ("Soutenances", None)],
    "RESPONSABLE_FILIERE": [("Validation des sujets", None), ("Affectation", None),
                            ("Soutenances", None), ("Statistiques", None)],
    "CHEF_DEPARTEMENT": [("Campagnes", None), ("Profils", None), ("Publication des notes", None)],
    "VICE_DOYEN": [("Plan d'action & quotas", None), ("Documents à signer", None), ("Statistiques", None)],
    "DOYEN": [("Attestations à signer", None), ("Statistiques", None)],
    "RESPONSABLE_STAGES": [("Demandes de stage", None), ("Conventions", None), ("Attestations", None)],
    "RESPONSABLE_INCUBATEUR": [("Idées Startup", None), ("Formations", None)],
    "RESPONSABLE_BIBLIOTHEQUE": [("Rapports à archiver", None)],
    "AGENT_COMPTABILITE": [("Indemnisations", None)],
    "AGENT_SCOLARITE": [("Dossiers étudiants", None)],
    "ENTREPRISE": [("Mes offres", None), ("Demandes reçues", None), ("Stagiaires", None)],
    "ADMINISTRATEUR": [("Comptes", None), ("Rôles & droits", None), ("Paramètres", None), ("Journal d'audit", None)],
}


def menu_pour(user):
    if user is None or not user.is_authenticated:
        return []
    return list(MENU_COMMUN)
