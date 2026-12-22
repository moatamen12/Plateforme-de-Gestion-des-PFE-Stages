"""
Événements métier publiés par le module PFE (patron Observateur).

Le module PFE ne connaît pas le suivi de projet : il annonce qu'une
affectation est confirmée (ou modifiée à la suite d'un recours) ; le module
Suivi s'y abonne pour ouvrir le dossier de projet (apps/suivi/receivers.py).

    affectation_confirmee.send(sender=Affectation, affectation=a)
"""

from django.dispatch import Signal

# AFFECTATION_CREEE du diagramme : une affectation devient définitive (visible du binôme).
affectation_confirmee = Signal()

# Le sujet (donc l'encadrant) d'une affectation confirmée a changé (recours accepté).
affectation_modifiee = Signal()


def publier_confirmation(affectations):
    from .models import Affectation

    for affectation in affectations:
        affectation_confirmee.send(sender=Affectation, affectation=affectation)


def publier_modification(affectation):
    from .models import Affectation

    affectation_modifiee.send(sender=Affectation, affectation=affectation)
