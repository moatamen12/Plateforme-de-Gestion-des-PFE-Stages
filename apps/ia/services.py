"""Couche service de l'IA : alertes de risque, test de la connexion à Gemini, base de connaissances."""

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import Avg, Count, Q, Sum
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import override

from apps.core.audit import journaliser
from apps.notifications.services import notifier
from apps.suivi.models import DossierProjet

from .facade import FacadeIA
from .fournisseurs import CODES_ERREUR, FournisseurIndisponible, ProxyModeleIA, cle_pause, creer_adaptateur
from .models import AppelIA, EntreeBaseConnaissances, FonctionIA

TITRE_ALERTE = "Risque de retard élevé"
JOURS_ENTRE_ALERTES = 7


def alerter_risques():
    """
    Prévient les encadrants des projets dont le risque dépasse le seuil `ia_seuil_retard`.
    Un même projet n'est signalé qu'une fois par semaine. Renvoie le nombre de projets signalés.
    """
    facade = FacadeIA()
    depuis = timezone.now() - timezone.timedelta(days=JOURS_ENTRE_ALERTES)
    signales = 0
    for dossier in DossierProjet.objects.actifs().avec_avancement().charges():
        with override("fr"):  # le texte est enregistré : il est écrit en français, puis traduit à l'affichage
            risque = facade.predire_retard(dossier)
        if not risque.est_fiable():
            continue
        lien = reverse("suivi:dossier", args=[dossier.pk])
        destinataires = [
            e for e in dossier.encadrants()
            if not e.notifications.filter(titre__startswith=TITRE_ALERTE, lien=lien, date_creation__gte=depuis).exists()
        ]
        if destinataires:
            notifier(destinataires, f"{TITRE_ALERTE} : {dossier.titre}",
                     f"Risque estimé à {risque.pourcentage} % : {risque.explication}.", lien, icone="exclamation-triangle")
            signales += 1
    return signales


def tester_fournisseur():
    """
    Envoie une petite requête à chaque modèle configuré, sans tenir compte des pauses en cours.
    Renvoie [{modele, reussi, message, detail, duree_ms}].
    """
    resultats = []
    for modele in settings.GEMINI_MODELES or [""]:
        cache.delete(cle_pause(modele))

        def fabrique(modele=modele):
            adaptateur = creer_adaptateur()
            adaptateur.modeles = [modele]
            return adaptateur

        proxy = ProxyModeleIA(None, FonctionIA.TEST, fabrique)
        debut = timezone.now()
        resultat = {"modele": modele, "reussi": False, "detail": ""}
        try:
            proxy.converser("Réponds en un seul mot.", [{"role": "user", "parts": [{"text": "Réponds « prêt »."}]}])
            resultat.update(reussi=True, message=_("Le modèle répond."))
        except FournisseurIndisponible as e:
            resultat.update(message=str(CODES_ERREUR.get(e.code, e)), detail=e.detail)
        resultat["duree_ms"] = round((timezone.now() - debut).total_seconds() * 1000)
        resultats.append(resultat)
        if not resultat["reussi"] and not settings.GEMINI_API_KEY:
            break
    return resultats


def usage(jours=7):
    """Appels à Gemini : un total par jour, le plus récent en tête, puis la dernière erreur."""
    aujourd_hui = timezone.localdate()
    minuit = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    lignes = []
    for i in range(jours):
        debut = minuit - timezone.timedelta(days=i)
        appels = AppelIA.objects.filter(date__gte=debut, date__lt=debut + timezone.timedelta(days=1))
        lignes.append({"date": aujourd_hui - timezone.timedelta(days=i), **appels.aggregate(
            questions=Count("pk", filter=Q(fonction=FonctionIA.CHATBOT, tour=1)),
            resumes=Count("pk", filter=Q(fonction=FonctionIA.RESUME)),
            appels=Count("pk"), echecs=Count("pk", filter=Q(reussi=False)),
            comptes=Count("utilisateur", distinct=True), duree=Avg("duree_ms", filter=Q(reussi=True)),
            jetons=Sum("jetons_entree") + Sum("jetons_sortie"),
        )})
    return lignes


# --- Base de connaissances ----------------------------------------------------------------


@transaction.atomic
def enregistrer_entree(formulaire, acteur):
    creation = formulaire.instance.pk is None
    entree = formulaire.save(commit=False)
    entree.date_modification = timezone.now()
    entree.save()
    journaliser(acteur, "FAQ_MODIFIEE", f"FAQ#{entree.pk}", f"{'Ajout' if creation else 'Modification'} : {entree.question}")
    return entree


@transaction.atomic
def supprimer_entree(entree, acteur):
    journaliser(acteur, "FAQ_MODIFIEE", f"FAQ#{entree.pk}", f"Suppression : {entree.question}")
    entree.delete()


def entrees_filtrees(recherche="", categorie=""):
    entrees = EntreeBaseConnaissances.objects.all()
    if categorie:
        entrees = entrees.filter(categorie=categorie)
    if recherche:
        entrees = entrees.filter(
            Q(question__icontains=recherche) | Q(reponse__icontains=recherche) | Q(mots_cles__icontains=recherche)
            | Q(question_ar__icontains=recherche) | Q(reponse_ar__icontains=recherche))
    return entrees
