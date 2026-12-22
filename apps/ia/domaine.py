"""Objets échangés avec les stratégies d'IA (EntreeIA et ResultatIA du diagramme de classes)."""

from dataclasses import dataclass, field

SEUIL_FIABILITE = 0.5


@dataclass(frozen=True)
class EntreeIA:
    type: str  # question, sujet, candidatures, document, dossier
    contenu: object
    contexte: dict = field(default_factory=dict)


@dataclass
class ResultatIA:
    score: float
    explication: str = ""
    sources: list = field(default_factory=list)
    details: list = field(default_factory=list)  # lignes structurées pour l'affichage (propres à chaque stratégie)
    modele: str = "local"  # « local » ou nom du modèle Gemini qui a répondu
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
        """Pour un risque : eleve (au-dessus du seuil d'alerte), moyen, faible."""
        if self.score >= self.seuil:
            return "eleve"
        return "moyen" if self.score >= self.seuil / 2 else "faible"
