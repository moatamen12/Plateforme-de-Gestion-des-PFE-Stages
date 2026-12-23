"""
Patron strategy of diagramme : StrategieCalculNote ← CalculPondere.

the grade d'a évaluation themselves calcule en parcourant the grille (Composite) :
each critère is rapporté à its grade maximale, each group makes the moyenne
pondérée of its items ; the Result is ramené on 20.
"""

from decimal import ROUND_HALF_UP, Decimal

DEUX_DECIMALES = Decimal("0.01")


def arrondir(valeur):
    return Decimal(valeur).quantize(DEUX_DECIMALES, rounding=ROUND_HALF_UP)


class StrategieCalculNote:
    def calculer(self, evaluation):
        raise NotImplementedError


class CalculPondere(StrategieCalculNote):
    """Moyenne pondérée of l'arbre of critères, on 20. None while qu'a grade manque."""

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
    """Délibération : moyenne of grades of évaluations validées of members votants."""
    strategie = strategie or CalculPondere()
    notes = [strategie.calculer(e) for e in evaluations]
    notes = [n for n in notes if n is not None]
    return arrondir(sum(notes) / len(notes)) if notes else None
