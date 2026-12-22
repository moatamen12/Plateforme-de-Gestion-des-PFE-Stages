"""
Spécifications de la planification (patron Spécification) : une soutenance
ne doit occuper ni une salle, ni un membre de jury, ni un étudiant déjà pris
sur un créneau qui la chevauche.

    spec = SpecConflitSalle() & SpecConflitJury() & SpecConflitEtudiant()
    if not spec.est_satisfaite_par(soutenance): raise ValidationError(spec.message)
"""

from apps.core.specifications import Specification


def _concurrentes(soutenance):
    """Soutenances non annulées du même jour, hors la soutenance elle-même."""
    from .models import Soutenance, StatutSoutenance

    qs = Soutenance.objects.filter(date=soutenance.date).exclude(statut=StatutSoutenance.ANNULEE)
    if soutenance.pk:
        qs = qs.exclude(pk=soutenance.pk)
    return qs


class SpecConflitSalle(Specification):
    message = "La salle est déjà occupée sur ce créneau."

    def est_satisfaite_par(self, soutenance):
        for autre in _concurrentes(soutenance).filter(salle_id=soutenance.salle_id):
            if soutenance.chevauche(autre):
                self.message = (f"La salle {soutenance.salle.code} est occupée de {autre.heure_debut:%H:%M} à "
                                f"{autre.heure_fin:%H:%M} ({autre.dossier.binome.nom}).")
                return False
        return True


class SpecConflitJury(Specification):
    """Aucun membre du jury ne siège dans une autre soutenance qui chevauche celle-ci."""

    message = "Un membre du jury est déjà pris sur ce créneau."

    def est_satisfaite_par(self, soutenance):
        membres = set(soutenance.jury.participations.values_list("utilisateur_id", flat=True))
        for autre in _concurrentes(soutenance).prefetch_related("jury__participations__utilisateur"):
            if not soutenance.chevauche(autre):
                continue
            communs = [p.utilisateur for p in autre.jury.participations.all() if p.utilisateur_id in membres]
            if communs:
                self.message = (f"{communs[0].nom_complet} siège déjà de {autre.heure_debut:%H:%M} à "
                                f"{autre.heure_fin:%H:%M} ({autre.dossier.binome.nom}).")
                return False
        return True


class SpecConflitEtudiant(Specification):
    """Un étudiant du binôme ne peut pas être attendu à deux endroits (ex. membre d'un autre jury invité)."""

    message = "Un étudiant du binôme est déjà attendu sur ce créneau."

    def est_satisfaite_par(self, soutenance):
        etudiants = {e.pk for e in soutenance.dossier.etudiants}
        for autre in _concurrentes(soutenance).select_related("dossier__affectation__binome"):
            if soutenance.chevauche(autre) and etudiants & {e.pk for e in autre.dossier.etudiants}:
                return False
        return True
