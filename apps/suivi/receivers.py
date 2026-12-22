"""
Abonnements du module Suivi aux événements du module PFE (patron Observateur) :
une affectation confirmée ouvre le dossier de projet ; une affectation
modifiée par un recours fait changer le dossier d'encadrant.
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
