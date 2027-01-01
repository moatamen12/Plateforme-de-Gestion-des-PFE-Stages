"""
Jeu of démonstration complet : at less a data for each cas d'usage.

`seed_demo` crée d'abord a Account by role and the premiers scénarios, puis appelle `remplir()`.
all passe by the services of l'application, joués à leur date with `horloge()` : the règles métier,
the notifications and the log d'audit are therefore ceux d'a vraie usage.

each scénario is indépendant and relançable : il is ignoré if its data existent already, and a
database modifiée entre-temps (campagne clôturée, salle occupée…) n'empêche not the others of themselves remplir.
"""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from . import annee_passee, comptes, echanges, pfe, soutenances, stages, suivi

SCENARIOS = [
    ("Comptes, rôles et import CSV", comptes.remplir),
    ("Année 2025-2026 complète, jusqu'à la bibliothèque", annee_passee.remplir),
    ("Affectation publiée et recours (M2-RSD)", pfe.affectation_rsd),
    ("Sujets à valider, refusés et campagne du département PC", pfe.sujets_et_voeux),
    ("Candidatures et idées Startup", pfe.startup),
    ("Étudiant à accepter dans un projet en cours", pfe.arrivee_a_accepter),
    ("Suivi de projet", suivi.remplir),
    ("Soutenances en cours", soutenances.remplir),
    ("Stages", stages.remplir),
    ("Messagerie et notifications", echanges.remplir),
]


def remplir():
    """Joue the scénarios ; renvoie [(libellé, « created » | « already en place » | « ignoré : motif »)]."""
    bilan = []
    for libelle, scenario in SCENARIOS:
        try:
            with transaction.atomic():
                bilan.append((libelle, "déjà en place" if scenario() is False else "créé"))
        except ValidationError as e:
            bilan.append((libelle, f"ignoré : {' '.join(e.messages)}"))
        except PermissionDenied:
            bilan.append((libelle, "ignoré : un rôle de démonstration a été modifié"))
    return bilan
