"""
Accès at model of langage : interface FournisseurLLM, adaptateur Gemini and proxy.

  FournisseurLLM  <|.. AdaptateurLLM   (API Gemini, palier gratuit)
  FournisseurLLM  <|.. ProxyModeleIA   (chargement à the demande, cache, quota, log of appels)

L'appel themselves makes en HTTPS with the bibliothèque standard : none dépendance à installer.
all panne (not of key, quota gratuit épuisé, réseau coupé…) lève FournisseurIndisponible ;
the strategies répondent then with leurs règles locales.

Palier gratuit : Google can use the textes envoyés for améliorer its produits. the
strategies n'y mettent therefore ni name, ni email, ni grade (voir text.masquer_donnees_personnelles).
"""

import hashlib
import json
import logging
import re
import socket
import time
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import ParametrePlateforme

from .models import AppelIA, FonctionIA

journal = logging.getLogger(__name__)

# code → explication affichée to the administrateurs
CODES_ERREUR = {
    "cle_absente": _("Aucune clé Gemini : ajoutez GEMINI_API_KEY dans le fichier .env puis redémarrez le serveur."),
    "cle_refusee": _("Google refuse la clé Gemini : vérifiez-la, ou créez-en une autre sur "
                      "aistudio.google.com/apikey."),
    "region": _("L'API Gemini n'est pas disponible depuis le pays de ce serveur."),
    "quota": _("Quota gratuit de Gemini atteint : l'assistant répond avec les règles locales en attendant."),
    "modele": _("Modèle Gemini introuvable : vérifiez GEMINI_MODELES dans le fichier .env."),
    "requete": _("Gemini a refusé la requête."),
    "service": _("Gemini est momentanément surchargé ou en panne."),
    "reseau": _("Gemini est injoignable : vérifiez la connexion Internet du serveur."),
    "bloque": _("Gemini a refusé de répondre à cette demande."),
    "vide": _("Gemini a renvoyé une réponse vide."),
    "quota_utilisateur": _("Nombre de questions du jour atteint pour ce compte."),
}

# Panne passagère : durée (s) pendant laquelle on n'insiste not, for not not make attendre each question.
PAUSES = {"quota": 60, "modele": 600, "service": 30, "reseau": 60}


def cle_pause(modele):
    return "ia:pause:" + re.sub(r"[^\w.-]", "_", modele)


class FournisseurIndisponible(Exception):
    def __init__(self, code, detail="", pause=None):
        super().__init__(CODES_ERREUR.get(code, code))
        self.code, self.detail, self.pause = code, detail[:300], pause


@dataclass
class AppelOutil:
    """the model demande d'exécuter a outil of the platform."""

    nom: str
    arguments: dict
    id: str = ""


@dataclass
class ReponseLLM:
    texte: str
    modele: str
    appels: list = field(default_factory=list)
    contenu: dict = field(default_factory=dict)  # message brut of model, à lui renvoyer tel which at tour next
    jetons_entree: int = 0
    jetons_sortie: int = 0


class FournisseurLLM(ABC):
    @abstractmethod
    def generer(self, prompt, schema=None):
        """text produit à partir of prompt (JSON conforme à `schema` s'il is fourni)."""

    @abstractmethod
    def converser(self, consigne, contenus, outils=(), forcer_reponse=False):
        """a tour of conversation with outils : ReponseLLM."""


class AdaptateurLLM(FournisseurLLM):
    """Adapte l'API REST generateContent of Gemini à l'interface of the platform."""

    ADRESSE = "https://generativelanguage.googleapis.com/v1beta/models/{modele}:generateContent"
    JETONS_MAX = 2048  # réflexion of model comprise

    def __init__(self, cle_api, modeles, delai=20):
        self.cle_api, self.modeles, self.delai = cle_api, list(modeles), delai
        self.derniere_reponse = None

    # --- Interface --------------------------------------------------------------

    def generer(self, prompt, schema=None):
        configuration = {"maxOutputTokens": self.JETONS_MAX}
        if schema:
            configuration.update(responseMimeType="application/json", responseJsonSchema=schema)
        corps = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": configuration}
        reponse = self._appeler(corps)
        if not reponse.texte:
            raise FournisseurIndisponible("vide")
        return reponse.texte

    def converser(self, consigne, contenus, outils=(), forcer_reponse=False):
        corps = {
            "systemInstruction": {"parts": [{"text": consigne}]},
            "contents": contenus,
            "generationConfig": {"maxOutputTokens": self.JETONS_MAX},
        }
        if outils:
            corps["tools"] = [{"functionDeclarations": list(outils)}]
            corps["toolConfig"] = {"functionCallingConfig": {"mode": "NONE" if forcer_reponse else "AUTO"}}
        reponse = self._appeler(corps)
        if not reponse.texte and not reponse.appels:
            raise FournisseurIndisponible("vide")
        return reponse

    # --- Appels -------------------------------------------------------------------

    def _appeler(self, corps):
        """Essaie the models in l'ordre : chacun has its propre quota gratuit."""
        corps = {**corps, "store": False}  # not of journalisation of échanges chez Google
        self.derniere_reponse = None
        derniere = None
        for modele in self.modeles:
            code = cache.get(cle_pause(modele))
            if code:
                derniere = FournisseurIndisponible(code, "en pause")
                continue
            try:
                self.derniere_reponse = self._lire(self._poster(modele, corps), modele)
                return self.derniere_reponse
            except FournisseurIndisponible as e:
                derniere = e
                duree = e.pause or PAUSES.get(e.code)
                if duree is None:  # key refusée, Response bloquée… : a other model n'y changera rien
                    raise
                if e.code == "reseau":  # none other model not will be joignable
                    cache.set_many({cle_pause(m): e.code for m in self.modeles}, duree)
                    raise
                cache.set(cle_pause(modele), e.code, duree)
        raise derniere or FournisseurIndisponible("modele")

    def _poster(self, modele, corps):
        requete = urllib.request.Request(
            self.ADRESSE.format(modele=modele), data=json.dumps(corps).encode("utf-8"), method="POST",
            headers={"Content-Type": "application/json", "x-goog-api-key": self.cle_api},
        )
        try:
            with urllib.request.urlopen(requete, timeout=self.delai) as reponse:
                return json.loads(reponse.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise self._erreur_http(e) from None
        except (urllib.error.URLError, socket.timeout, ConnectionError, OSError) as e:
            raise FournisseurIndisponible("reseau", str(getattr(e, "reason", e))) from None
        except ValueError:
            raise FournisseurIndisponible("service", "réponse illisible") from None

    @staticmethod
    def _erreur_http(e):
        try:
            erreur = json.loads(e.read().decode("utf-8"))["error"]
        except (ValueError, KeyError, TypeError, OSError):
            erreur = {}
        message = (_("HTTP %(e)s : %(get)s") % {"e": e.code, "get": erreur.get('message', '')}).strip()
        precisions = erreur.get("details") or []
        raison = " ".join(str(d.get("reason", "")) for d in precisions if isinstance(d, dict))
        if e.code == 429:
            attente = next((d["retryDelay"] for d in precisions if isinstance(d, dict) and d.get("retryDelay")), "")
            secondes = re.match(r"\d+", str(attente))
            pause = min(3600, max(30, int(secondes.group()) + 1)) if secondes else None
            return FournisseurIndisponible("quota", message, pause)
        if e.code in (401, 403) or "API_KEY" in raison:
            return FournisseurIndisponible("cle_refusee", message)
        if e.code == 404:
            return FournisseurIndisponible("modele", message)
        if e.code == 400 and "location" in message.lower():
            return FournisseurIndisponible("region", message)
        return FournisseurIndisponible("service" if e.code >= 500 else "requete", message)

    @staticmethod
    def _lire(donnees, modele):
        candidats = donnees.get("candidates") or []
        if not candidats:
            raise FournisseurIndisponible("bloque", str((donnees.get("promptFeedback") or {}).get("blockReason", "")))
        candidat = candidats[0]
        contenu = candidat.get("content") or {}
        parties = contenu.get("parts") or []
        texte = "".join(p.get("text", "") for p in parties if not p.get("thought")).strip()
        appels = [AppelOutil(p["functionCall"].get("name", ""), p["functionCall"].get("args") or {},
                             p["functionCall"].get("id", "")) for p in parties if p.get("functionCall")]
        fin = candidat.get("finishReason", "")
        if not texte and not appels and fin not in ("", "STOP", "MAX_TOKENS"):
            raise FournisseurIndisponible("bloque", fin)
        usage = donnees.get("usageMetadata") or {}
        return ReponseLLM(
            texte=texte, appels=appels, contenu={"role": "model", "parts": parties}, modele=modele,
            jetons_entree=usage.get("promptTokenCount") or 0,
            jetons_sortie=(usage.get("candidatesTokenCount") or 0) + (usage.get("thoughtsTokenCount") or 0),
        )


def gemini_configure():
    return bool(settings.GEMINI_API_KEY and settings.GEMINI_MODELES)


def creer_adaptateur():
    if not gemini_configure():
        raise FournisseurIndisponible("cle_absente")
    return AdaptateurLLM(settings.GEMINI_API_KEY, settings.GEMINI_MODELES, settings.GEMINI_DELAI)


class ProxyModeleIA(FournisseurLLM):
    """
    same interface that l'adaptateur, with quatre ajouts : the model n'is chargé qu'at
    first appel, a demande already faite is servie by the cache, each Account has a
    quota quotidien, and each appel is journalisé (without its contenu).
    """

    DUREE_CACHE = 7 * 24 * 3600

    def __init__(self, utilisateur=None, fonction=FonctionIA.CHATBOT, fabrique=None):
        self.utilisateur = utilisateur if getattr(utilisateur, "is_authenticated", False) else None
        self.fonction = fonction
        self._fabrique = fabrique
        self._modele = None
        self.dernier_modele = "local"

    def charger_modele(self):
        if self._modele is None:
            self._modele = (self._fabrique or creer_adaptateur)()
        return self._modele

    def quota_restant(self):
        if self.utilisateur is None:
            return 0
        maximum = ParametrePlateforme.lire_entier("ia_quota_quotidien", 50)
        minuit = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
        utilises = AppelIA.objects.filter(utilisateur=self.utilisateur, date__gte=minuit, reussi=True, tour=1).count()
        return max(0, maximum - utilises)

    def verifier_quota(self):
        if self.utilisateur is not None and self.quota_restant() <= 0:
            raise FournisseurIndisponible("quota_utilisateur")

    def generer(self, prompt, schema=None):
        cle = "ia:reponse:" + hashlib.sha256(json.dumps([prompt, schema], sort_keys=True).encode("utf-8")).hexdigest()
        connue = cache.get(cle)
        if connue is not None:
            self.dernier_modele = connue["modele"]
            return connue["texte"]
        texte = self._executer(lambda modele: modele.generer(prompt, schema))
        cache.set(cle, {"texte": texte, "modele": self.dernier_modele}, self.DUREE_CACHE)
        return texte

    def converser(self, consigne, contenus, outils=(), forcer_reponse=False, tour=1):
        return self._executer(lambda modele: modele.converser(consigne, contenus, outils, forcer_reponse), tour)

    def _executer(self, action, tour=1):
        modele = self.charger_modele()  # without key, inutile of compter or of journaliser
        if tour == 1:
            self.verifier_quota()
        debut = time.monotonic()
        try:
            resultat = action(modele)
        except FournisseurIndisponible as e:
            journal.warning("Gemini indisponible (%s) : %s", e.code, e.detail or e)
            self._journaliser(debut, tour, erreur=e)
            raise
        reponse = getattr(modele, "derniere_reponse", None)
        self.dernier_modele = getattr(reponse, "modele", "") or "gemini"
        self._journaliser(debut, tour, reponse=reponse)
        return resultat

    def _journaliser(self, debut, tour, reponse=None, erreur=None):
        AppelIA.objects.create(
            utilisateur=self.utilisateur, fonction=self.fonction, tour=tour, reussi=erreur is None,
            modele=getattr(reponse, "modele", "") or "", erreur=erreur.code if erreur else "",
            detail=erreur.detail if erreur else "", duree_ms=round((time.monotonic() - debut) * 1000),
            jetons_entree=getattr(reponse, "jetons_entree", 0), jetons_sortie=getattr(reponse, "jetons_sortie", 0),
        )
