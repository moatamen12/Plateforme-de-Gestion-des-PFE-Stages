import io
import json
import urllib.error
import urllib.request

import pytest
from django.core.cache import cache

from apps.stages.tests.conftest import doc  # noqa: F401  (fixtures partagées)
from apps.suivi.tests.conftest import (  # noqa: F401
    binome_lina,
    biblio,
    campagne,
    dossier,
    ens1,
    ens2,
    lina,
    meriem,
    omar,
    resp_isi,
    sujet_publie,
)


class FauxGemini:
    """Remplace urlopen : rend the réponses prévues, in l'ordre, and garde the requests reçues."""

    def __init__(self):
        self.reponses, self.requetes = [], []

    # --- Réponses à prévoir ---
    def texte(self, texte, **candidat):
        return self._ajouter({"candidates": [{"content": {"role": "model", "parts": [{"text": texte}]},
                                              "finishReason": "STOP", **candidat}],
                              "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 20}})

    def outil(self, nom, **arguments):
        partie = {"functionCall": {"name": nom, "args": arguments, "id": "a1"}, "thoughtSignature": "signature"}
        return self._ajouter({"candidates": [{"content": {"role": "model", "parts": [partie]}, "finishReason": "STOP"}]})

    def erreur(self, statut, message="", details=()):
        return self._ajouter(urllib.error.HTTPError(
            "https://gemini.test", statut, message, {},
            io.BytesIO(json.dumps({"error": {"message": message, "details": list(details)}}).encode())))

    def _ajouter(self, reponse):
        self.reponses.append(reponse)
        return self

    # --- Appel ---
    def __call__(self, requete, timeout=None):
        assert self.reponses, "appel à Gemini non prévu par le test"
        self.requetes.append({"url": requete.full_url, "entetes": dict(requete.header_items()),
                              "corps": json.loads(requete.data)})
        reponse = self.reponses.pop(0)
        if isinstance(reponse, Exception):
            raise reponse
        return io.BytesIO(json.dumps(reponse).encode())

    @property
    def envoye(self):
        """all this which is parti vers Google, en a seul text."""
        return json.dumps([r["corps"] for r in self.requetes], ensure_ascii=False)


@pytest.fixture(autouse=True)
def reseau(monkeypatch):
    """none test not sort on Internet. Rend the false Gemini, which n'has rien à répondre while qu'on not lui dit not quoi."""
    cache.clear()
    faux = FauxGemini()
    monkeypatch.setattr(urllib.request, "urlopen", faux)
    yield faux
    cache.clear()


@pytest.fixture
def gemini(settings, reseau):
    settings.GEMINI_API_KEY = "cle-secrete"
    settings.GEMINI_MODELES = ["modele-a", "modele-b"]
    return reseau
