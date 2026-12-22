"""
Paquetage ④ du diagramme de classes : suivi de projet et communication.

Un DossierProjet (racine d'agrégat) est ouvert automatiquement dès qu'une
affectation de PFE est confirmée (événement « affectation confirmée » publié
par le module PFE, voir receivers.py). Il regroupe les livrables et leurs
versions, les commentaires de l'encadrant, le journal de bord, les rencontres
et la discussion du binôme avec ses encadrants.
"""

from django.conf import settings
from django.db import models
from django.db.models import Count, F, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

# --- Énumérations -----------------------------------------------------------


class StatutDossier(models.TextChoices):
    EN_COURS = "EN_COURS", _("En cours")
    EN_RETARD = "EN_RETARD", _("En retard")
    TERMINE = "TERMINE", _("Terminé")
    SOUTENU = "SOUTENU", _("Soutenu")


STATUTS_DOSSIER_ACTIFS = (StatutDossier.EN_COURS, StatutDossier.EN_RETARD)


class TypeLivrable(models.TextChoices):
    RAPPORT = "RAPPORT", _("Rapport")
    CODE = "CODE", _("Code source")
    PRESENTATION = "PRESENTATION", _("Présentation")
    BP = "BP", _("Business plan")
    BMC = "BMC", _("Business model canvas")
    AUTRE = "AUTRE", _("Autre document")


class StatutLivrable(models.TextChoices):
    BROUILLON = "BROUILLON", _("À déposer")
    DEPOSE = "DEPOSE", _("Déposé — en relecture")
    VALIDE = "VALIDE", _("Validé")
    A_CORRIGER = "A_CORRIGER", _("À corriger")


class ModeRencontre(models.TextChoices):
    PRESENTIEL = "PRESENTIEL", _("En présentiel")
    EN_LIGNE = "EN_LIGNE", _("En ligne")


class StatutRencontre(models.TextChoices):
    DEMANDEE = "DEMANDEE", _("Demandée par le binôme")
    PLANIFIEE = "PLANIFIEE", _("Planifiée")
    TENUE = "TENUE", _("Tenue")
    ANNULEE = "ANNULEE", _("Annulée")


# --- Dossier de projet ----------------------------------------------------------


class DossierQuerySet(models.QuerySet):
    def actifs(self):
        return self.filter(statut__in=STATUTS_DOSSIER_ACTIFS)

    def de_encadrant(self, enseignant):
        return self.filter(Q(encadrant=enseignant) | Q(co_encadrant=enseignant))

    def de_etudiant(self, etudiant):
        return self.filter(affectation__binome__membres__etudiant=etudiant)

    def avec_avancement(self):
        return self.annotate(
            nb_livrables=Count("livrables", distinct=True),
            nb_valides=Count("livrables", filter=Q(livrables__statut=StatutLivrable.VALIDE), distinct=True),
        )

    def charges(self):
        return self.select_related("affectation__sujet__filiere", "affectation__binome", "affectation__campagne",
                                   "encadrant", "co_encadrant")


class DossierProjet(models.Model):
    affectation = models.OneToOneField("pfe.Affectation", on_delete=models.PROTECT, related_name="dossier")
    encadrant = models.ForeignKey("accounts.Enseignant", on_delete=models.PROTECT, related_name="dossiers_encadres")
    co_encadrant = models.ForeignKey("accounts.Enseignant", on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="dossiers_coencadres", verbose_name=_("co-encadrant"))
    date_fin_prevue = models.DateField(_("fin prévue"))
    statut = models.CharField(max_length=10, choices=StatutDossier.choices, default=StatutDossier.EN_COURS)
    date_creation = models.DateTimeField(default=timezone.now)
    derniere_activite = models.DateTimeField(_("dernière activité"), default=timezone.now)

    objects = DossierQuerySet.as_manager()

    class Meta:
        ordering = ["-date_creation"]
        verbose_name = _("dossier de projet")
        verbose_name_plural = _("dossiers de projet")
        constraints = [
            models.CheckConstraint(name="ck_dp_encadrants",
                                   condition=Q(co_encadrant__isnull=True) | ~Q(co_encadrant=F("encadrant"))),
        ]

    def __str__(self):
        return f"{self.titre} — {self.binome}"

    @property
    def cible_audit(self):
        return f"Dossier#{self.pk}"

    @property
    def binome(self):
        return self.affectation.binome

    @property
    def sujet(self):
        return self.affectation.sujet

    @property
    def titre(self):
        return self.affectation.sujet.titre

    @property
    def etudiants(self):
        return self.affectation.binome.etudiants

    def encadrants(self):
        return [e for e in (self.encadrant, self.co_encadrant) if e is not None]

    def participants(self):
        return [*self.etudiants, *self.encadrants()]

    def est_membre(self, user):
        return self.affectation.binome.membres.filter(etudiant_id=user.pk).exists()

    def est_encadrant(self, user):
        return user.pk in (self.encadrant_id, self.co_encadrant_id)

    @property
    def est_actif(self):
        return self.statut in STATUTS_DOSSIER_ACTIFS

    def calculer_avancement(self):
        """Taux d'avancement (%) = livrables validés / livrables prévus."""
        compte = self.livrables.aggregate(total=Count("pk"), valides=Count("pk", filter=Q(statut=StatutLivrable.VALIDE)))
        return round(100 * compte["valides"] / compte["total"]) if compte["total"] else 0

    @property
    def taux_avancement(self):
        if hasattr(self, "nb_livrables"):  # annoté par avec_avancement()
            return round(100 * self.nb_valides / self.nb_livrables) if self.nb_livrables else 0
        return self.calculer_avancement()

    def livrables_en_retard(self, date=None):
        date = date or timezone.localdate()
        return self.livrables.filter(date_limite__lt=date,
                                     statut__in=[StatutLivrable.BROUILLON, StatutLivrable.A_CORRIGER])

    def jours_inactivite(self):
        return (timezone.now() - self.derniere_activite).days

    def detecter_retard(self, seuil_inactivite=21):
        """Retard : un livrable a dépassé son échéance, ou aucune activité depuis `seuil_inactivite` jours."""
        return self.livrables_en_retard().exists() or self.jours_inactivite() > seuil_inactivite

    def rapport_final(self):
        return self.livrables.filter(est_rapport_final=True).first()

    def toucher(self):
        """Enregistre une activité (dépôt, entrée de journal, rencontre, message)."""
        DossierProjet.objects.filter(pk=self.pk).update(derniere_activite=timezone.now())


# --- Livrables -------------------------------------------------------------------


class Livrable(models.Model):
    dossier = models.ForeignKey(DossierProjet, on_delete=models.CASCADE, related_name="livrables")
    titre = models.CharField(max_length=255)
    type = models.CharField(max_length=15, choices=TypeLivrable.choices)
    description = models.CharField(max_length=500, blank=True, help_text=_("Consignes de l'encadrant."))
    statut = models.CharField(max_length=12, choices=StatutLivrable.choices, default=StatutLivrable.BROUILLON)
    date_limite = models.DateField(_("échéance"), null=True, blank=True)
    est_rapport_final = models.BooleanField(_("rapport final"), default=False,
                                            help_text=_("Mémoire transmis à la bibliothèque après la soutenance."))
    ordre = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["ordre", "date_limite", "pk"]
        verbose_name = _("livrable")

    def __str__(self):
        return self.titre

    @property
    def cible_audit(self):
        return f"Livrable#{self.pk}"

    def derniere_version(self):
        return self.versions.order_by("-numero").first()

    @property
    def est_en_retard(self):
        return (self.date_limite is not None and self.date_limite < timezone.localdate()
                and self.statut in (StatutLivrable.BROUILLON, StatutLivrable.A_CORRIGER))

    @property
    def jours_restants(self):
        return (self.date_limite - timezone.localdate()).days if self.date_limite else None

    @property
    def deposable(self):
        return self.statut != StatutLivrable.VALIDE


class VersionLivrable(models.Model):
    livrable = models.ForeignKey(Livrable, on_delete=models.CASCADE, related_name="versions")
    numero = models.PositiveIntegerField()
    date_depot = models.DateTimeField(default=timezone.now)
    document = models.OneToOneField("core.Document", on_delete=models.PROTECT, related_name="+")
    depose_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    note = models.CharField(_("message"), max_length=500, blank=True, help_text=_("Ce qui a changé dans cette version."))

    class Meta:
        ordering = ["-numero"]
        verbose_name = _("version de livrable")
        constraints = [models.UniqueConstraint(fields=["livrable", "numero"], name="uk_version")]

    def __str__(self):
        return f"{self.livrable} — v{self.numero}"


class Commentaire(models.Model):
    livrable = models.ForeignKey(Livrable, on_delete=models.CASCADE, related_name="commentaires")
    version = models.ForeignKey(VersionLivrable, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    texte = models.TextField()
    date = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["date"]


# --- Journal de bord et rencontres -------------------------------------------------


class JournalDeBord(models.Model):
    dossier = models.OneToOneField(DossierProjet, on_delete=models.CASCADE, related_name="journal")
    date_creation = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = _("journal de bord")
        verbose_name_plural = _("journaux de bord")


class EntreeJournal(models.Model):
    journal = models.ForeignKey(JournalDeBord, on_delete=models.CASCADE, related_name="entrees")
    date = models.DateField(default=timezone.localdate)
    taches = models.TextField(_("travail réalisé"))
    difficultes = models.TextField(_("difficultés"), blank=True)
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    date_creation = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-date", "-date_creation"]
        verbose_name = _("entrée du journal")
        verbose_name_plural = _("entrées du journal")


class Rencontre(models.Model):
    dossier = models.ForeignKey(DossierProjet, on_delete=models.CASCADE, related_name="rencontres")
    date = models.DateTimeField()
    duree = models.PositiveSmallIntegerField(_("durée (minutes)"), default=60)
    mode = models.CharField(max_length=10, choices=ModeRencontre.choices, default=ModeRencontre.PRESENTIEL)
    lieu_ou_lien = models.CharField(_("lieu ou lien"), max_length=500, blank=True)
    ordre_du_jour = models.TextField(_("ordre du jour"), blank=True)
    compte_rendu = models.TextField(_("compte rendu"), blank=True)
    statut = models.CharField(max_length=10, choices=StatutRencontre.choices, default=StatutRencontre.PLANIFIEE)
    demandee_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    participants = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name="rencontres")

    class Meta:
        ordering = ["-date"]
        verbose_name = _("rencontre")

    def __str__(self):
        return f"Rencontre du {timezone.localtime(self.date):%d/%m/%Y %H:%M}"

    @property
    def cible_audit(self):
        return f"Rencontre#{self.pk}"

    @property
    def est_a_venir(self):
        return self.date >= timezone.now() and self.statut in (StatutRencontre.PLANIFIEE, StatutRencontre.DEMANDEE)


# --- Messagerie -------------------------------------------------------------------


class Message(models.Model):
    """Message d'une discussion de projet (dossier renseigné) ou d'une conversation directe entre deux comptes."""

    contenu = models.TextField()
    date_envoi = models.DateTimeField(default=timezone.now, db_index=True)
    expediteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="messages_envoyes")
    dossier = models.ForeignKey(DossierProjet, on_delete=models.SET_NULL, null=True, blank=True, related_name="messages")
    destinataires = models.ManyToManyField(settings.AUTH_USER_MODEL, through="MessageDestinataire",
                                           related_name="messages_recus")

    class Meta:
        ordering = ["date_envoi"]


class MessageDestinataire(models.Model):
    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name="remises")
    destinataire = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="remises")
    lu = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["message", "destinataire"], name="uk_message_destinataire")]
        indexes = [models.Index(fields=["destinataire", "lu"], name="idx_md_boite")]


# --- Archivage (bibliothèque) ----------------------------------------------------


class ArchiveRapport(models.Model):
    """
    Contrôle d'un rapport final par la bibliothèque : archivé (conforme, avec une
    cote, un résumé et des mots-clés) ou renvoyé pour une nouvelle soumission.
    """

    dossier = models.ForeignKey(DossierProjet, on_delete=models.PROTECT, related_name="archives")
    document = models.ForeignKey("core.Document", on_delete=models.PROTECT, related_name="+")
    agent = models.ForeignKey("accounts.AgentAdministratif", on_delete=models.PROTECT, related_name="archives",
                              verbose_name=_("contrôlé par"))
    reference = models.CharField(_("cote"), max_length=50, unique=True, null=True, blank=True)
    date_archivage = models.DateTimeField(default=timezone.now)
    conforme = models.BooleanField()
    motif_non_conformite = models.CharField(max_length=500, blank=True)
    resume = models.TextField(_("résumé"), blank=True)
    mots_cles = models.CharField(_("mots-clés"), max_length=500, blank=True)

    class Meta:
        ordering = ["-date_archivage"]
        verbose_name = _("archive de rapport")
        verbose_name_plural = _("archives des rapports")
        constraints = [
            models.CheckConstraint(name="ck_arch_motif", condition=Q(conforme=True) | ~Q(motif_non_conformite="")),
            models.CheckConstraint(name="ck_arch_cote", condition=Q(conforme=False) | Q(reference__isnull=False)),
        ]

    def __str__(self):
        return self.reference or f"Contrôle #{self.pk} (non conforme)"

    @property
    def liste_mots_cles(self):
        return [m.strip() for m in self.mots_cles.split(",") if m.strip()]
