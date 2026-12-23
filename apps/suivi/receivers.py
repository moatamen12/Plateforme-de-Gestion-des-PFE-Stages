"""
Abonnements of module Suivi to the events of module PFE (patron Observateur) :
a affectation confirmée ouvre the folder of project ; a affectation
modifiée by a recours makes changer the folder d'encadrant.
"""

from django.dispatch import receiver

from apps.pfe.evenements import affectation_confirmee, affectation_modifiee


@receiver(affectation_confirmee)
def ouvrir_dossier_projet(sender, affectation, **kwargs):
    from .services import ouvrir_dossier

    ouvrir_dossier(affectation)


@receiver(affectation_modifiee)
def suivre_nouvel_encadrant(sender, affectation, **kwargs):
    from .services import changer_encadrant

    changer_encadrant(affectation)
