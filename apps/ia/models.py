"""
Paquetage ⑦ of diagramme of classes : artificial intelligence artificial.

the strategies n'have not d'status : seuls the database of connaissances of l'assistant and the
log of appels at model of langage are enregistrés.
"""

import re

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import PARAMETRES_PAR_DEFAUT, ParametrePlateforme
from apps.pfe.models import TailleGroupe, TypeGroupe


class CategorieConnaissance(models.TextChoices):
    COMPTE = "COMPTE", _("Compte et plateforme")
    BINOME = "BINOME", _("Groupes")
    CLASSIQUE = "CLASSIQUE", _("PFE classique")
    STARTUP = "STARTUP", _("PFE Startup")
    STAGE = "STAGE", _("Stages")
    SUIVI = "SUIVI", _("Suivi du projet")
    SOUTENANCE = "SOUTENANCE", _("Soutenance")


class EntreeBaseConnaissances(models.Model):
    """
    Question and Response officielles on the règlement and the démarches. L'assistant s'appuie
    dessus for répondre. a Response can citer a parameter of the platform entre accolades,
    by example {nb_max_voeux} : its value of moment is insérée for display.
    """

    categorie = models.CharField(_("catégorie"), max_length=12, choices=CategorieConnaissance.choices)
    question = models.CharField(_("question (français)"), max_length=255)
    reponse = models.TextField(_("réponse (français)"))
    question_ar = models.CharField(_("question (arabe)"), max_length=255, blank=True)
    reponse_ar = models.TextField(_("réponse (arabe)"), blank=True)
    mots_cles = models.CharField(_("mots-clés"), max_length=500, blank=True,
                                 help_text=_("Autres mots que les étudiants emploient, séparés par des virgules."))
    active = models.BooleanField(_("utilisée par l'assistant"), default=True)
    date_modification = models.DateTimeField(_("modifiée le"), default=timezone.now)

    class Meta:
        ordering = ["categorie", "pk"]
        verbose_name = _("entrée de la base de connaissances")
        verbose_name_plural = _("base de connaissances")

    def __str__(self):
        return self.question

    @staticmethod
    def _inserer_parametres(texte):
        def valeur(m):
            cle = m.group(1)
            if cle.startswith("taille_") and cle[7:].upper() in TypeGroupe.values:  # {taille_classique}, {taille_startup}, {taille_stage}
                return TailleGroupe.pour(cle[7:].upper()).intervalle
            return str(ParametrePlateforme.lire(cle)) if cle in PARAMETRES_PAR_DEFAUT else m.group(0)

        return re.sub(r"\{(\w+)\}", valeur, texte)

    def question_pour(self, langue):
        return self.question_ar if langue == "ar" and self.question_ar else self.question

    def reponse_pour(self, langue):
        return self._inserer_parametres(self.reponse_ar if langue == "ar" and self.reponse_ar else self.reponse)

    def formulations(self):
        """[(text, poids)] comparés à the question posée : the question pèse more that the keywords, puis the Response."""
        return [(self.question, 1.0), (self.question_ar, 1.0),
                *((mot_cle, 0.8) for mot_cle in self.mots_cles.split(",")),
                (f"{self.question} {self.mots_cles} {self.question_ar}", 0.9),
                (f"{self.question} {self.reponse}", 0.6), (f"{self.question_ar} {self.reponse_ar}", 0.6)]


class FonctionIA(models.TextChoices):
    CHATBOT = "CHATBOT", _("Assistant")
    RESUME = "RESUME", _("Résumé de document")
    TEST = "TEST", _("Test de connexion")


class AppelIA(models.Model):
    """Appel at model of langage : which, quand, combien. the contenu échangé n'is never conservé ici."""

    date = models.DateTimeField(default=timezone.now, db_index=True)
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+")
    fonction = models.CharField(max_length=10, choices=FonctionIA.choices)
    modele = models.CharField(_("modèle"), max_length=80, blank=True)
    tour = models.PositiveSmallIntegerField(default=1, help_text=_("Une question peut demander plusieurs appels."))
    reussi = models.BooleanField(_("réussi"))
    erreur = models.CharField(max_length=30, blank=True)
    detail = models.CharField(_("détail"), max_length=300, blank=True)
    duree_ms = models.PositiveIntegerField(_("durée (ms)"), default=0)
    jetons_entree = models.PositiveIntegerField(default=0)
    jetons_sortie = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-date"]
        verbose_name = _("appel au modèle de langage")
        verbose_name_plural = _("appels au modèle de langage")
        indexes = [models.Index(fields=["utilisateur", "date"], name="idx_appel_ia_utilisateur")]

    def __str__(self):
        return f"{self.get_fonction_display()} {self.date:%d/%m/%Y %H:%M}"
