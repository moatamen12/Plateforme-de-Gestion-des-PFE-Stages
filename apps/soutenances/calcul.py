"""
Patron Stratégie du diagramme : StrategieCalculNote ← CalculPondere.

La note d'une évaluation se calcule en parcourant la grille (Composite) :
chaque critère est rapporté à sa note maximale, chaque groupe fait la moyenne
pondérée de ses éléments ; le résultat est ramené sur 20.
"""

from decimal import ROUND_HALF_UP, Decimal

DEUX_DECIMALES = Decimal("0.01")


def arrondir(valeur):
    return Decimal(valeur).quantize(DEUX_DECIMALES, rounding=ROUND_HALF_UP)


class StrategieCalculNote:
    def calculer(self, evaluation):
        raise NotImplementedError


class CalculPondere(StrategieCalculNote):
    """Moyenne pondérée de l'arbre de critères, sur 20. None tant qu'une note manque."""

    def calculer(self, evaluation):
        notes = evaluation.notes_par_critere()
        total, poids = Decimal(0), Decimal(0)
        for element in evaluation.grille.racines():
            note = element.calculer_note(notes)
            if note is None:
                return None
            total += note * element.ponderation
            poids += element.ponderation
        return arrondir(20 * total / poids) if poids else None


def note_du_jury(evaluations, strategie=None):
    """Délibération : moyenne des notes des évaluations validées des membres votants."""
    strategie = strategie or CalculPondere()
    notes = [strategie.calculer(e) for e in evaluations]
    notes = [n for n in notes if n is not None]
    return arrondir(sum(notes) / len(notes)) if notes else None
