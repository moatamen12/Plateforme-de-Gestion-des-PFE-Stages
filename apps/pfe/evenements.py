"""
events métier publiés by the module PFE (patron Observateur).

the module PFE not connaît not the suivi of project : il annonce qu'a
affectation is confirmée (or modifiée à the suite d'a recours) ; the module
Suivi s'y abonne for ouvrir the folder of project (apps/suivi/receivers.py).

    affectation_confirmee.send(sender=Affectation, affectation=has)
"""

from django.dispatch import Signal

# AFFECTATION_CREEE of diagramme : a affectation devient définitive (visible of binôme).
affectation_confirmee = Signal()

# the topic (therefore l'encadrant) d'a affectation confirmée has changé (recours accepté).
affectation_modifiee = Signal()


def publier_confirmation(affectations):
    from .models import Affectation
    from .services import clore_invitations_recues

    affectations = list(affectations)
    clore_invitations_recues([a.binome for a in affectations])
    for affectation in affectations:
        affectation_confirmee.send(sender=Affectation, affectation=affectation)


def publier_modification(affectation):
    from .models import Affectation

    affectation_modifiee.send(sender=Affectation, affectation=affectation)
