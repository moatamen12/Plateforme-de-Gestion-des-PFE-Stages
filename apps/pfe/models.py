"""
Paquetage ② du diagramme de classes : sujets, candidatures et affectation.

Les règles qui touchent plusieurs objets (accepter une candidature, refuser
puis transmettre à l'encadrant suivant…) sont dans services.py, pas ici :
les modèles portent l'état et les contrôles simples.
"""

import datetime

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Avg, Count, F, Min, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

# --- Énumérations -----------------------------------------------------------


class TypeSujet(models.TextChoices):
    CLASSIQUE = "CLASSIQUE", _("PFE classique")
    STARTUP = "STARTUP", _("PFE Startup")


class StatutSujet(models.TextChoices):
    PROPOSE = "PROPOSE", _("Proposé")
    VALIDE = "VALIDE", _("Validé")
    PUBLIE = "PUBLIE", _("Publié")
    AFFECTE = "AFFECTE", _("Affecté")
    ARCHIVE = "ARCHIVE", _("Archivé")


class OrigineSujet(models.TextChoices):
    ENSEIGNANT = "ENSEIGNANT", _("Proposé par un enseignant")
    ETUDIANT = "ETUDIANT", _("Idée d'étudiants")


class StatutCandidature(models.TextChoices):
    DEPOSEE = "DEPOSEE", _("En attente de décision")
    A_MODIFIER = "A_MODIFIER", _("Modifications demandées")
    ACCEPTEE = "ACCEPTEE", _("Acceptée")
    REFUSEE = "REFUSEE", _("Refusée")
    ANNULEE = "ANNULEE", _("Annulée")


STATUTS_ACTIFS = (StatutCandidature.DEPOSEE, StatutCandidature.A_MODIFIER)


class TypeCandidature(models.TextChoices):
    POSTULATION = "POSTULATION", _("Candidature sur un sujet")
    IDEE_STARTUP = "IDEE_STARTUP", _("Idée Startup")
    VOEU_CLASSIQUE = "VOEU_CLASSIQUE", _("Vœu classique")


class StatutRecours(models.TextChoices):
    EN_ATTENTE = "EN_ATTENTE", _("En attente de traitement")
    ACCEPTE = "ACCEPTE", _("Accepté")
    REJETE = "REJETE", _("Rejeté")


class DecisionAvis(models.TextChoices):
    FAVORABLE = "FAVORABLE", _("Favorable")
    A_CORRIGER = "A_CORRIGER", _("À corriger")
    DEFAVORABLE = "DEFAVORABLE", _("Défavorable")


class StatutInvitation(models.TextChoices):
    EN_ATTENTE = "EN_ATTENTE", _("En attente")
    ACCEPTEE = "ACCEPTEE", _("Acceptée")
    REFUSEE = "REFUSEE", _("Refusée")
    ANNULEE = "ANNULEE", _("Annulée")


# --- Campagnes ----------------------------------------------------------------


class CampagneQuerySet(models.QuerySet):
    def ouvertes(self, date=None):
        date = date or timezone.localdate()
        return self.filter(date_ouverture__lte=date, date_cloture__gte=date)


class CampagneAffectation(models.Model):
    """Période pendant laquelle les binômes se forment et déposent leurs candidatures."""

    annee_universitaire = models.CharField(_("année universitaire"), max_length=9, help_text=_("ex. 2026-2027"))
    type = models.CharField(max_length=10, choices=TypeSujet.choices)
    date_ouverture = models.DateField(_("ouverture"))
    date_cloture = models.DateField(_("clôture"))
    capacite_max_sujet = models.PositiveSmallIntegerField(
        _("capacité maximale par sujet"), default=1, validators=[MinValueValidator(1), MaxValueValidator(10)],
        help_text=_("Nombre maximal de binômes par sujet (fixé par le vice-doyen)."),
    )

    objects = CampagneQuerySet.as_manager()

    class Meta:
        ordering = ["-annee_universitaire", "type"]
        verbose_name = _("campagne d'affectation")
        verbose_name_plural = _("campagnes d'affectation")
        constraints = [
            models.UniqueConstraint(fields=["annee_universitaire", "type"], name="uk_campagne"),
            models.CheckConstraint(name="ck_campagne_dates", condition=Q(date_cloture__gte=F("date_ouverture"))),
        ]

    def __str__(self):
        return f"{self.get_type_display()} {self.annee_universitaire}"

    def est_ouverte(self, date=None):
        date = date or timezone.localdate()
        return self.date_ouverture <= date <= self.date_cloture

    @property
    def etat(self):
        aujourd_hui = timezone.localdate()
        if aujourd_hui < self.date_ouverture:
            return "A_VENIR"
        return "OUVERTE" if aujourd_hui <= self.date_cloture else "CLOTUREE"

    def clean(self):
        if self.date_ouverture and self.date_cloture and self.date_cloture < self.date_ouverture:
            raise ValidationError({"date_cloture": _("La clôture doit suivre l'ouverture.")})

    def cloturer(self):
        """Clôture anticipée : la campagne se termine hier (les dépôts s'arrêtent tout de suite)."""
        hier = timezone.localdate() - datetime.timedelta(days=1)
        self.date_cloture = hier
        self.date_ouverture = min(self.date_ouverture, hier)
        self.save(update_fields=["date_cloture", "date_ouverture"])


class QuotaFiliere(models.Model):
    """Plan d'action du vice-doyen : nombre maximal de sujets publiés par filière pour une campagne."""

    campagne = models.ForeignKey(CampagneAffectation, on_delete=models.CASCADE, related_name="quotas")
    filiere = models.ForeignKey("accounts.Filiere", on_delete=models.CASCADE, related_name="quotas",
                                verbose_name=_("filière"))
    nb_sujets = models.PositiveSmallIntegerField(_("nombre de sujets"), validators=[MinValueValidator(1)])

    class Meta:
        ordering = ["filiere__code"]
        verbose_name = _("quota de filière")
        verbose_name_plural = _("quotas de filière")
        constraints = [models.UniqueConstraint(fields=["campagne", "filiere"], name="uk_quota_filiere")]

    def __str__(self):
        return f"{self.filiere.code} : {self.nb_sujets} sujets ({self.campagne})"


# --- Sujets -------------------------------------------------------------------


class SujetQuerySet(models.QuerySet):
    def avec_places(self):
        return self.annotate(
            nb_affectes=Count("affectations", distinct=True),
            places_restantes=F("capacite_max") - Count("affectations", distinct=True),
        )

    def disponibles(self):
        return self.avec_places().filter(statut=StatutSujet.PUBLIE, places_restantes__gt=0)


class SujetPFE(models.Model):
    titre = models.CharField(max_length=255)
    description = models.TextField()
    technologies = models.CharField(max_length=300, blank=True, help_text=_("Séparées par des virgules."))
    type = models.CharField(max_length=10, choices=TypeSujet.choices)
    origine = models.CharField(max_length=12, choices=OrigineSujet.choices, default=OrigineSujet.ENSEIGNANT)
    capacite_max = models.PositiveSmallIntegerField(
        _("capacité (binômes)"), default=1, validators=[MinValueValidator(1)]
    )
    statut = models.CharField(max_length=10, choices=StatutSujet.choices, default=StatutSujet.PROPOSE)
    annee_universitaire = models.CharField(max_length=9)
    remarque = models.CharField(
        max_length=500, blank=True, help_text=_("Motif de refus ou remarque du responsable de filière.")
    )
    enseignant = models.ForeignKey(
        "accounts.Enseignant", on_delete=models.PROTECT, related_name="sujets", verbose_name=_("encadrant")
    )
    filiere = models.ForeignKey("accounts.Filiere", on_delete=models.PROTECT, related_name="sujets",
                                verbose_name=_("filière"))
    campagne = models.ForeignKey(CampagneAffectation, on_delete=models.PROTECT, related_name="sujets")
    date_creation = models.DateTimeField(default=timezone.now)

    objects = SujetQuerySet.as_manager()

    class Meta:
        ordering = ["-date_creation"]
        verbose_name = _("sujet de PFE")
        verbose_name_plural = _("sujets de PFE")
        indexes = [models.Index(fields=["statut", "filiere"], name="idx_sujet_statut_filiere")]

    def __str__(self):
        return self.titre

    @property
    def liste_technologies(self):
        return [t.strip() for t in self.technologies.split(",") if t.strip()]

    def nb_affectes(self):
        return self.affectations.count()

    def est_disponible(self):
        return self.statut == StatutSujet.PUBLIE and self.nb_affectes() < self.capacite_max

    def clean(self):
        if self.campagne_id and self.capacite_max and self.capacite_max > self.campagne.capacite_max_sujet:
            raise ValidationError({"capacite_max": _("Maximum autorisé pour cette campagne : %(capacite_max_sujet)s binôme(s).") % {"capacite_max_sujet": self.campagne.capacite_max_sujet}})
        if self.campagne_id and self.type and self.type != self.campagne.type:
            raise ValidationError({"campagne": _("Le type du sujet doit correspondre à celui de la campagne.")})


# --- Binômes ------------------------------------------------------------------


class BinomeQuerySet(models.QuerySet):
    def de_filiere(self, filiere):
        # Sous-requête plutôt qu'une jointure : les annotations sur les membres restent justes.
        return self.filter(pk__in=MembreBinome.objects.filter(etudiant__filiere=filiere).values("binome_id"))

    def par_merite(self):
        """
        Classement du circuit classique : moyenne du binôme décroissante, puis
        meilleur rang individuel, puis ancienneté du binôme (départage stable).
        """
        return self.annotate(
            moyenne_binome=Avg("membres__etudiant__moyenne"), meilleur_rang=Min("membres__etudiant__rang"),
        ).order_by(F("moyenne_binome").desc(nulls_last=True), F("meilleur_rang").asc(nulls_last=True),
                   "date_creation", "pk")


class Binome(models.Model):
    """Un ou deux étudiants d'une même filière, pour une campagne donnée."""

    campagne = models.ForeignKey(CampagneAffectation, on_delete=models.PROTECT, related_name="binomes")
    date_creation = models.DateTimeField(default=timezone.now)

    objects = BinomeQuerySet.as_manager()

    class Meta:
        ordering = ["-date_creation"]
        verbose_name = _("binôme")

    def __str__(self):
        return self.nom

    @property
    def etudiants(self):
        return [m.etudiant for m in self.membres.select_related("etudiant", "etudiant__filiere")]

    @property
    def nom(self):
        noms = [e.nom_complet.split(" ")[-1] for e in self.etudiants]
        return " & ".join(noms) or f"Binôme #{self.pk}"

    @property
    def filiere(self):
        premier = self.membres.select_related("etudiant__filiere").first()
        return premier.etudiant.filiere if premier else None

    @property
    def moyenne(self):
        return self.membres.aggregate(m=Avg("etudiant__moyenne"))["m"]

    @property
    def est_complet(self):
        return self.membres.count() >= 2

    def affectation(self):
        """Affectation visible par le binôme (les résultats provisoires du classique restent cachés)."""
        return self.affectations.filter(confirmee=True).select_related("sujet", "sujet__enseignant").first()

    def a_des_candidatures_en_cours(self):
        """Candidatures examinées par un enseignant (les vœux classiques n'en font pas partie)."""
        return self.candidatures.exclude(type_candidature=TypeCandidature.VOEU_CLASSIQUE).filter(
            statut__in=[*STATUTS_ACTIFS, StatutCandidature.ACCEPTEE]
        ).exists()

    def voeux(self):
        return VoeuClassique.objects.filter(binome=self).select_related("sujet__enseignant").order_by("rang")


class MembreBinome(models.Model):
    binome = models.ForeignKey(Binome, on_delete=models.CASCADE, related_name="membres")
    etudiant = models.ForeignKey("accounts.Etudiant", on_delete=models.CASCADE, related_name="appartenances")
    campagne = models.ForeignKey(CampagneAffectation, on_delete=models.CASCADE, related_name="+")
    date_ajout = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["date_ajout"]
        constraints = [
            # Corrige l'écart du schéma SQL : un étudiant a un binôme PAR campagne (et non à vie).
            models.UniqueConstraint(fields=["etudiant", "campagne"], name="uk_membre_campagne"),
        ]


class InvitationBinome(models.Model):
    binome = models.ForeignKey(Binome, on_delete=models.CASCADE, related_name="invitations")
    invite = models.ForeignKey("accounts.Etudiant", on_delete=models.CASCADE, related_name="invitations_recues")
    invite_par = models.ForeignKey("accounts.Etudiant", on_delete=models.CASCADE, related_name="+")
    statut = models.CharField(max_length=12, choices=StatutInvitation.choices, default=StatutInvitation.EN_ATTENTE)
    date = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-date"]


# --- Candidatures -------------------------------------------------------------


class Candidature(models.Model):
    """
    Base des candidatures (héritage multi-table, comme le schéma SQL).
    Une POSTULATION porte sur un sujet publié ; une IDEE_STARTUP est une fiche
    (sous-classe CandidatureStartup) qui devient un sujet une fois acceptée.
    """

    type_candidature = models.CharField(max_length=15, choices=TypeCandidature.choices)
    binome = models.ForeignKey(Binome, on_delete=models.CASCADE, related_name="candidatures")
    sujet = models.ForeignKey(SujetPFE, on_delete=models.PROTECT, null=True, blank=True, related_name="candidatures")
    statut = models.CharField(max_length=12, choices=StatutCandidature.choices, default=StatutCandidature.DEPOSEE)
    motivation = models.TextField(blank=True, help_text=_("Pourquoi ce sujet, compétences, disponibilité…"))
    motif_decision = models.CharField(max_length=1000, blank=True)
    date_depot = models.DateTimeField(default=timezone.now)
    date_decision = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-date_depot"]
        indexes = [models.Index(fields=["binome", "statut"], name="idx_cand_binome_statut")]
        constraints = [
            models.CheckConstraint(
                name="ck_cand_motif_refus", condition=~Q(statut="REFUSEE") | ~Q(motif_decision=""),
            ),
        ]

    def __str__(self):
        return f"{self.get_type_candidature_display()} #{self.pk} — {self.binome}"

    @property
    def cible_audit(self):
        return f"Candidature#{self.pk}"

    @property
    def est_active(self):
        return self.statut in STATUTS_ACTIFS

    @property
    def titre(self):
        if self.type_candidature == TypeCandidature.IDEE_STARTUP:
            return self.candidaturestartup.titre_idee
        return self.sujet.titre if self.sujet_id else "—"

    def decideur(self):
        """
        Enseignant qui doit statuer : auteur du sujet, ou encadrant sollicité pour une idée.
        Aucun pour un vœu classique : c'est l'affectation par mérite qui tranche.
        """
        if self.type_candidature == TypeCandidature.IDEE_STARTUP:
            return self.candidaturestartup.encadrant_pressenti
        if self.type_candidature == TypeCandidature.VOEU_CLASSIQUE:
            return None
        return self.sujet.enseignant if self.sujet_id else None


class CandidatureStartup(Candidature):
    titre_idee = models.CharField(_("titre de l'idée"), max_length=255)
    description = models.TextField(_("description de l'idée"))
    objectifs = models.TextField()
    technologies = models.CharField(max_length=300, help_text=_("Séparées par des virgules."))
    encadrant_pressenti = models.ForeignKey(
        "accounts.Enseignant", on_delete=models.PROTECT, related_name="idees_recues",
        verbose_name=_("encadrant sollicité"), help_text=_("Encadrant qui examine actuellement la fiche."),
    )
    business_plan = models.ForeignKey(
        "core.Document", on_delete=models.SET_NULL, null=True, blank=True, related_name="+", verbose_name=_("business plan")
    )
    bmc = models.ForeignKey(
        "core.Document", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
        verbose_name=_("business model canvas"),
    )

    class Meta:
        verbose_name = _("idée Startup")
        verbose_name_plural = _("idées Startup")

    @property
    def liste_technologies(self):
        return [t.strip() for t in self.technologies.split(",") if t.strip()]

    def choix_ordonnes(self):
        return self.choix_encadrants.select_related("enseignant").order_by("rang")

    def encadrant_suivant(self):
        """Prochain encadrant du classement après l'encadrant actuel (ou None)."""
        actuel = self.choix_encadrants.filter(enseignant=self.encadrant_pressenti).first()
        rang = actuel.rang if actuel else 0
        suivant = self.choix_encadrants.filter(rang__gt=rang).order_by("rang").first()
        return suivant.enseignant if suivant else None

    def dernier_avis(self):
        return self.avis.select_related("representant").first()


class VoeuClassique(Candidature):
    """Sujet classé par un binôme (1 = préféré). L'affectation par mérite parcourt ces vœux dans l'ordre."""

    rang = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])

    class Meta:
        ordering = ["rang"]
        verbose_name = _("vœu classique")
        verbose_name_plural = _("vœux classiques")


class ChoixEncadrant(models.Model):
    """Jusqu'à 3 encadrants classés : la fiche passe au suivant en cas de refus."""

    candidature = models.ForeignKey(CandidatureStartup, on_delete=models.CASCADE, related_name="choix_encadrants")
    enseignant = models.ForeignKey("accounts.Enseignant", on_delete=models.PROTECT, related_name="+")
    rang = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(3)])

    class Meta:
        ordering = ["rang"]
        constraints = [
            models.UniqueConstraint(fields=["candidature", "rang"], name="uk_choix_rang"),
            models.UniqueConstraint(fields=["candidature", "enseignant"], name="uk_choix_enseignant"),
        ]


class AvisIncubateur(models.Model):
    candidature = models.ForeignKey(CandidatureStartup, on_delete=models.CASCADE, related_name="avis")
    representant = models.ForeignKey("accounts.RepresentantIncubateur", on_delete=models.PROTECT, related_name="avis")
    decision = models.CharField(max_length=12, choices=DecisionAvis.choices)
    remarques = models.TextField(blank=True)
    date = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-date"]
        verbose_name = _("avis de l'incubateur")
        verbose_name_plural = _("avis de l'incubateur")


class FormationStartup(models.Model):
    intitule = models.CharField(_("intitulé"), max_length=200)
    description = models.TextField(blank=True)
    date_debut = models.DateTimeField(_("début"))
    date_fin = models.DateTimeField(_("fin"))
    lieu = models.CharField(max_length=200, help_text=_("Salle, ou lien de visioconférence."))
    representant = models.ForeignKey(
        "accounts.RepresentantIncubateur", on_delete=models.PROTECT, related_name="formations", verbose_name=_("organisateur")
    )
    participants = models.ManyToManyField(Binome, blank=True, related_name="formations")
    cloturee = models.BooleanField(_("clôturée"), default=False)

    class Meta:
        ordering = ["date_debut"]
        verbose_name = _("formation Startup")
        constraints = [
            models.CheckConstraint(name="ck_formation_dates", condition=Q(date_fin__gte=F("date_debut"))),
        ]

    def __str__(self):
        return self.intitule

    def clean(self):
        if self.date_debut and self.date_fin and self.date_fin < self.date_debut:
            raise ValidationError({"date_fin": _("La fin doit suivre le début.")})


# --- Affectation --------------------------------------------------------------


class AffectationQuerySet(models.QuerySet):
    def confirmees(self):
        return self.filter(confirmee=True)


class Affectation(models.Model):
    """
    Startup : créée confirmée quand l'encadrant accepte.
    Classique : créée provisoire (confirmee=False) par l'affectation par mérite,
    puis confirmée à la publication des résultats par le responsable de filière.
    """

    campagne = models.ForeignKey(CampagneAffectation, on_delete=models.CASCADE, related_name="affectations")
    binome = models.ForeignKey(Binome, on_delete=models.PROTECT, related_name="affectations")
    sujet = models.ForeignKey(SujetPFE, on_delete=models.PROTECT, related_name="affectations")
    candidature = models.OneToOneField(
        Candidature, on_delete=models.SET_NULL, null=True, blank=True, related_name="affectation"
    )
    date_affectation = models.DateTimeField(default=timezone.now)
    rang_voeu_obtenu = models.PositiveSmallIntegerField(null=True, blank=True)  # circuit classique
    manuelle = models.BooleanField(default=False)
    confirmee = models.BooleanField(default=True)

    objects = AffectationQuerySet.as_manager()

    class Meta:
        ordering = ["-date_affectation"]
        constraints = [models.UniqueConstraint(fields=["campagne", "binome"], name="uk_affectation_binome")]

    def __str__(self):
        return f"{self.binome} → {self.sujet}"


class LancementAffectation(models.Model):
    """
    Affectation par mérite d'une filière pour une campagne classique :
    lancée (résultats provisoires), ajustée, puis publiée (résultats confirmés).
    """

    campagne = models.ForeignKey(CampagneAffectation, on_delete=models.CASCADE, related_name="lancements")
    filiere = models.ForeignKey("accounts.Filiere", on_delete=models.PROTECT, related_name="lancements",
                                verbose_name=_("filière"))
    date_lancement = models.DateTimeField(_("lancée le"), default=timezone.now)
    lance_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+",
                                  verbose_name=_("lancée par"))
    date_publication = models.DateTimeField(_("publiée le"), null=True, blank=True)
    publie_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+", verbose_name=_("publiée par"))

    class Meta:
        ordering = ["-date_lancement"]
        verbose_name = _("lancement d'affectation")
        verbose_name_plural = _("lancements d'affectation")
        constraints = [models.UniqueConstraint(fields=["campagne", "filiere"], name="uk_lancement_filiere")]

    def __str__(self):
        return f"Affectation {self.filiere.code} — {self.campagne}"

    @property
    def est_publie(self):
        return self.date_publication is not None

    def date_limite_recours(self):
        from apps.core.models import ParametrePlateforme

        if not self.est_publie:
            return None
        jours = ParametrePlateforme.lire_entier("delai_recours_jours", 7)
        return timezone.localtime(self.date_publication).date() + datetime.timedelta(days=jours)

    def recours_ouverts(self):
        limite = self.date_limite_recours()
        return limite is not None and timezone.localdate() <= limite


class Recours(models.Model):
    """Contestation d'une affectation classique publiée, traitée par le responsable de filière."""

    binome = models.ForeignKey(Binome, on_delete=models.CASCADE, related_name="recours")
    affectation = models.ForeignKey(Affectation, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="recours")
    sujet_conteste = models.ForeignKey(SujetPFE, on_delete=models.PROTECT, related_name="+",
                                       verbose_name=_("sujet contesté"))
    motif = models.TextField()
    date_depot = models.DateTimeField(_("déposé le"), default=timezone.now)
    statut = models.CharField(max_length=10, choices=StatutRecours.choices, default=StatutRecours.EN_ATTENTE)
    decision = models.TextField(_("réponse"), blank=True)
    nouveau_sujet = models.ForeignKey(SujetPFE, on_delete=models.PROTECT, null=True, blank=True, related_name="+",
                                      verbose_name=_("nouveau sujet"))
    traite_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+", verbose_name=_("traité par"))
    date_traitement = models.DateTimeField(_("traité le"), null=True, blank=True)

    class Meta:
        ordering = ["-date_depot"]
        verbose_name = _("recours")
        verbose_name_plural = _("recours")
        constraints = [
            models.CheckConstraint(name="ck_recours_reponse",
                                   condition=Q(statut="EN_ATTENTE") | ~Q(decision="")),
        ]

    def __str__(self):
        return f"Recours #{self.pk} — {self.binome}"

    @property
    def traite(self):
        return self.statut != StatutRecours.EN_ATTENTE

    @property
    def cible_audit(self):
        return f"Recours#{self.pk}"
