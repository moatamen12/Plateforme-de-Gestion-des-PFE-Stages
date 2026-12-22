"""
Spécifications du circuit PFE (patron Spécification, base dans apps/core) :
capacité d'un sujet et charge d'un encadrant.

    spec = SpecCapaciteDisponible() & ...
    if not spec.est_satisfaite_par(sujet): raise ValidationError(spec.message)
"""

from django.utils.translation import gettext_lazy as _

from apps.core.specifications import Specification, _Et  # noqa: F401  (réexport)


class SpecCapaciteDisponible(Specification):
    """Le sujet est publié et n'a pas atteint sa capacité (en binômes)."""

    message = _("Ce sujet n'a plus de place disponible.")

    def est_satisfaite_par(self, sujet):
        from .models import StatutSujet

        return sujet.statut == StatutSujet.PUBLIE and sujet.affectations.count() < sujet.capacite_max


class SpecChargeEncadrant(Specification):
    """L'enseignant encadre moins de projets que sa charge maximale (sur l'année universitaire)."""

    def __init__(self, annee_universitaire):
        self.annee = annee_universitaire

    def est_satisfaite_par(self, enseignant):
        from .models import Affectation

        charge = Affectation.objects.filter(sujet__enseignant=enseignant, campagne__annee_universitaire=self.annee).count()
        self.message = (_("%(enseignant)s a atteint sa charge maximale d'encadrement (%(charge_max)s projets).") % {"enseignant": enseignant.nom_complet, "charge_max": enseignant.charge_max})
        return charge < enseignant.charge_max
