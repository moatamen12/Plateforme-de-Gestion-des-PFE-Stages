"""Objets échangés with the strategies d'IA (EntreeIA and ResultatIA of diagramme of classes)."""

from dataclasses import dataclass, field

SEUIL_FIABILITE = 0.5


@dataclass(frozen=True)
class EntreeIA:
    type: str  # question, topic, applications, document, folder
    contenu: object
    contexte: dict = field(default_factory=dict)


@dataclass
class ResultatIA:
    score: float
    explication: str = ""
    sources: list = field(default_factory=list)
    details: list = field(default_factory=list)  # lines structurées for l'display (propres à each strategy)
    modele: str = "local"  # « local » or name of model Gemini which has répondu
    seuil: float = SEUIL_FIABILITE

    def est_fiable(self):
        return self.score >= self.seuil

    @property
    def pourcentage(self):
        return round(100 * self.score)

    @property
    def seuil_pourcentage(self):
        return round(100 * self.seuil)

    @property
    def niveau(self):
        """for a risk : eleve (au-dessus of seuil d'alerte), moyen, faible."""
        if self.score >= self.seuil:
            return "eleve"
        return "moyen" if self.score >= self.seuil / 2 else "faible"
