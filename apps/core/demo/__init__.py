"""
Jeu de démonstration complet : au moins une donnée pour chaque cas d'utilisation.

`seed_demo` crée d'abord un compte par rôle et les premiers scénarios, puis appelle `remplir()`.
Tout passe par les services de l'application, joués à leur date avec `horloge()` : les règles métier,
les notifications et le journal d'audit sont donc ceux d'une vraie utilisation.

Chaque scénario est indépendant et relançable : il est ignoré si ses données existent déjà, et une
base modifiée entre-temps (campagne clôturée, salle occupée…) n'empêche pas les autres de se remplir.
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
    ("Suivi de projet", suivi.remplir),
    ("Soutenances en cours", soutenances.remplir),
    ("Stages", stages.remplir),
    ("Messagerie et notifications", echanges.remplir),
]


def remplir():
    """Joue les scénarios ; renvoie [(libellé, « créé » | « déjà en place » | « ignoré : motif »)]."""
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
