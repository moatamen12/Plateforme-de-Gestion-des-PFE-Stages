"""
search by similarity (interface BaseVectorielle and its adaptateur of diagramme of classes).

L'index is local and recalculé en mémoire : TF-IDF and similarity cosinus. Rien not sort
of the faculté, and quelques centaines of topics themselves comparent en quelques millisecondes.
"""

import math
from abc import ABC, abstractmethod
from collections import Counter

from .texte import mots


class BaseVectorielle(ABC):
    @abstractmethod
    def vectoriser(self, texte):
        """Vecteur creux {mot: poids}, of norme 1."""

    @abstractmethod
    def rechercher_similaires(self, vecteur, k=5):
        """[(key of document, similarity entre 0 and 1)], of more proche at more éloigné."""


class AdaptateurBaseVectorielle(BaseVectorielle):
    def __init__(self, documents=(), a_ignorer=frozenset()):
        """`documents` : couples (key, text)."""
        self.a_ignorer = a_ignorer
        comptes = {cle: Counter(mots(texte, a_ignorer)) for cle, texte in documents}
        presence = Counter(mot for compte in comptes.values() for mot in compte)
        self._total = len(comptes)
        self._idf = {mot: self._poids_idf(n) for mot, n in presence.items()}
        self.index = {cle: self._normer(compte) for cle, compte in comptes.items()}

    def _poids_idf(self, nb_documents):
        return math.log((1 + self._total) / (1 + nb_documents)) + 1

    def _normer(self, compte):
        poids = {mot: (1 + math.log(n)) * self._idf.get(mot, self._poids_idf(0)) for mot, n in compte.items()}
        norme = math.sqrt(sum(p * p for p in poids.values()))
        return {mot: p / norme for mot, p in poids.items()} if norme else {}

    def vectoriser(self, texte):
        return self._normer(Counter(mots(texte, self.a_ignorer)))

    @staticmethod
    def similarite(a, b):
        if len(a) > len(b):
            a, b = b, a
        return min(1.0, sum(p * b.get(mot, 0.0) for mot, p in a.items()))

    def rechercher_similaires(self, vecteur, k=5):
        scores = ((cle, self.similarite(vecteur, autre)) for cle, autre in self.index.items())
        return sorted((s for s in scores if s[1] > 0), key=lambda s: (-s[1], str(s[0])))[:k]
