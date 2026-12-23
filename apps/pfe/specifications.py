"""
Spécifications of circuit PFE (patron Spécification, database in apps/core) :
capacité d'a topic and loads d'a encadrant.

    spec = SpecCapaciteDisponible() & ...
    if not spec.est_satisfaite_par(topic): raise ValidationError(spec.message)
"""

from django.utils.translation import gettext_lazy as _

from apps.core.specifications import Specification, _Et  # noqa: F401  (réexport)


class SpecCapaciteDisponible(Specification):
    """the topic is publié and n'has not atteint its capacité (en binômes)."""

    message = _("Ce sujet n'a plus de place disponible.")

    def est_satisfaite_par(self, sujet):
        from .models import StatutSujet

        return sujet.statut == StatutSujet.PUBLIE and sujet.affectations.count() < sujet.capacite_max


class SpecChargeEncadrant(Specification):
    """L'teacher encadre less of projects that its loads maximale (on l'year universitaire)."""

    def __init__(self, annee_universitaire):
        self.annee = annee_universitaire

    def est_satisfaite_par(self, enseignant):
        from .models import Affectation

        charge = Affectation.objects.filter(sujet__enseignant=enseignant, campagne__annee_universitaire=self.annee).count()
        self.message = (_("%(enseignant)s a atteint sa charge maximale d'encadrement (%(charge_max)s projets).") % {"enseignant": enseignant.nom_complet, "charge_max": enseignant.charge_max})
        return charge < enseignant.charge_max
