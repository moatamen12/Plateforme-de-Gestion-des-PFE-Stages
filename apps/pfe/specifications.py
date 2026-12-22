"""
Spécifications du circuit PFE (patron Spécification, base dans apps/core) :
capacité d'un sujet et charge d'un encadrant.

    spec = SpecCapaciteDisponible() & ...
    if not spec.est_satisfaite_par(sujet): raise ValidationError(spec.message)
"""

from apps.core.specifications import Specification, _Et  # noqa: F401  (réexport)


class SpecCapaciteDisponible(Specification):
    """Le sujet est publié et n'a pas atteint sa capacité (en binômes)."""

    message = "Ce sujet n'a plus de place disponible."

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
        self.message = (f"{enseignant.nom_complet} a atteint sa charge maximale d'encadrement "
                        f"({enseignant.charge_max} projets).")
        return charge < enseignant.charge_max
