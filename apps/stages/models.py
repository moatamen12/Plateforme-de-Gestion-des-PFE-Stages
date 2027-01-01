"""
Paquetage ③ of diagramme of classes : internships.

Cycle d'a internship (BPMN « internship » and séquences 4, 8, 9, 10) :
  1. l'student dépose a demande (spontanée or en Response à a offre) ;
  2. l'company l'accepte or the refuse ;
  3. the responsable of internships établit the convention (model of the faculté, or
     convention propre à l'company — cas SONATRACH) and désigne l'encadrant ;
  4. the vice-doyen the signe (VALIDEE), puis l'company (SIGNEE) — patron status ;
  5. l'student dépose its report, validated by l'encadrant ; l'company évalue ;
  6. the responsable of internships établit l'attestation : signée by l'company,
     visée by the vice-doyen, signée by the doyen (internship clôturé) ;
  7. L3 and M2 : folder d'indemnisation → pièces vérifiées → comptabilité → payé.

the règles which touchent multiple objets are in services.py.
"""

import datetime
import math

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

# --- Énumérations -----------------------------------------------------------


class StatutDemande(models.TextChoices):
    A_CONFIRMER = "A_CONFIRMER", _("En attente de l'accord du groupe")
    DEPOSEE = "DEPOSEE", _("En attente de l'entreprise")
    VALIDEE = "VALIDEE", _("Acceptée par l'entreprise")
    REFUSEE = "REFUSEE", _("Refusée par l'entreprise")
    CONVENTION_GENEREE = "CONVENTION_GENEREE", _("Convention établie")
    TERMINEE = "TERMINEE", _("Stage clôturé")
    ANNULEE = "ANNULEE", _("Annulée")


STATUTS_DEMANDE_ACTIFS = (StatutDemande.A_CONFIRMER, StatutDemande.DEPOSEE, StatutDemande.VALIDEE, StatutDemande.CONVENTION_GENEREE)


class EtatConvention(models.TextChoices):
    EN_ATTENTE = "EN_ATTENTE", _("En attente de signature de la faculté")
    VALIDEE = "VALIDEE", _("Signée par la faculté")
    SIGNEE = "SIGNEE", _("Signée par les deux parties")
    RESILIEE = "RESILIEE", _("Résiliée")


class ModeleConvention(models.TextChoices):
    STANDARD = "STANDARD", _("Modèle de la faculté")
    ENTREPRISE = "ENTREPRISE", _("Convention propre à l'entreprise")


class StatutAttestation(models.TextChoices):
    EN_ATTENTE_ENTREPRISE = "EN_ATTENTE_ENTREPRISE", _("À signer par l'entreprise")
    EN_ATTENTE_VICE_DOYEN = "EN_ATTENTE_VICE_DOYEN", _("À viser par le vice-doyen")
    EN_ATTENTE_DOYEN = "EN_ATTENTE_DOYEN", _("À signer par le doyen")
    SIGNEE = "SIGNEE", _("Signée et délivrée")


class StatutIndemnisation(models.TextChoices):
    DEPOSE = "DEPOSE", _("Déposé — vérification des pièces")
    PIECES_VERIFIEES = "PIECES_VERIFIEES", _("Transmis à la comptabilité")
    VALIDE = "VALIDE", _("Validé — mise en paiement")
    PAYE = "PAYE", _("Payé")
    REJETE = "REJETE", _("À compléter")


class TypePiece(models.TextChoices):
    RIB = "RIB", _("Relevé d'identité bancaire (RIB)")
    ATTESTATION_ENTREPRISE = "ATTESTATION_ENTREPRISE", _("Attestation de présence de l'entreprise")
    ASSURANCE = "ASSURANCE", _("Attestation d'assurance")
    CONVENTION = "CONVENTION", _("Convention signée (copie)")
    AUTRE = "AUTRE", _("Autre pièce")


# Pièces exigées for transmettre a folder d'indemnisation à the comptabilité
PIECES_REQUISES = (TypePiece.RIB, TypePiece.ATTESTATION_ENTREPRISE)

NIVEAUX_INDEMNISES = ("L3", "M2")  # BPMN : « student inscrit en L3 or M2 ? »


def mention_pour(note):
    """Mention d'after a grade on 20 (barème usuel)."""
    if note is None:
        return ""
    if note >= 16:
        return "Très bien"
    if note >= 14:
        return "Bien"
    if note >= 12:
        return "Assez bien"
    if note >= 10:
        return "Passable"
    return "Insuffisant"


# --- companies and offres --------------------------------------------------


class Entreprise(models.Model):
    """Organisme d'accueil of stagiaires."""

    raison_sociale = models.CharField(_("raison sociale"), max_length=200)
    secteur = models.CharField(max_length=100, blank=True)
    adresse = models.CharField(max_length=300, blank=True)
    email = models.EmailField(blank=True)
    telephone = models.CharField(_("téléphone"), max_length=30, blank=True)
    convention_propre = models.BooleanField(
        _("convention propre"),
        default=False,
        help_text=_("L'entreprise impose sa propre convention et délivre sa propre attestation (ex. SONATRACH)."),
    )

    class Meta:
        ordering = ["raison_sociale"]

    def __str__(self):
        return self.raison_sociale

    def contacts_actifs(self):
        return self.contacts.filter(is_active=True)

    @property
    def a_un_compte(self):
        """L'company décide and signe on the platform ; otherwise the responsable of internships saisit its returns."""
        return self.contacts_actifs().exists()


class OffreQuerySet(models.QuerySet):
    def ouvertes(self, date=None):
        date = date or timezone.localdate()
        return self.filter(publiee=True, cloturee=False).filter(
            Q(date_limite__isnull=True) | Q(date_limite__gte=date))


class OffreStage(models.Model):
    entreprise = models.ForeignKey(Entreprise, on_delete=models.PROTECT, related_name="offres")
    titre = models.CharField(max_length=255)
    description = models.TextField()
    competences = models.CharField(_("compétences recherchées"), max_length=500, blank=True,
                                   help_text=_("Séparées par des virgules."))
    duree = models.PositiveSmallIntegerField(_("durée (semaines)"), validators=[MinValueValidator(1), MaxValueValidator(52)])
    lieu = models.CharField(max_length=150, blank=True)
    nb_places = models.PositiveSmallIntegerField(_("places"), default=1, validators=[MinValueValidator(1)])
    date_limite = models.DateField(_("candidatures jusqu'au"), null=True, blank=True)
    publiee = models.BooleanField(_("publiée"), default=False)
    cloturee = models.BooleanField(_("clôturée"), default=False)
    date_creation = models.DateTimeField(default=timezone.now)
    creee_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="+")

    objects = OffreQuerySet.as_manager()

    class Meta:
        ordering = ["-date_creation"]
        verbose_name = _("offre de stage")
        verbose_name_plural = _("offres de stage")

    def __str__(self):
        return f"{self.titre} — {self.entreprise}"

    @property
    def liste_competences(self):
        return [c.strip() for c in self.competences.split(",") if c.strip()]

    @property
    def est_ouverte(self):
        return (self.publiee and not self.cloturee
                and (self.date_limite is None or self.date_limite >= timezone.localdate()))

    def publier(self):
        self.publiee, self.cloturee = True, False
        self.save(update_fields=["publiee", "cloturee"])

    def cloturer(self):
        self.cloturee = True
        self.save(update_fields=["cloturee"])


# --- Demande of internship (racine d'agrégat) -------------------------------------


class DemandeQuerySet(models.QuerySet):
    def actives(self):
        return self.filter(statut__in=STATUTS_DEMANDE_ACTIFS)


class DemandeStage(models.Model):
    etudiant = models.ForeignKey("accounts.Etudiant", on_delete=models.PROTECT, related_name="demandes_stage")
    entreprise = models.ForeignKey(Entreprise, on_delete=models.PROTECT, related_name="demandes",
                                   verbose_name=_("organisme d'accueil"))
    offre = models.ForeignKey(OffreStage, on_delete=models.SET_NULL, null=True, blank=True, related_name="demandes",
                              verbose_name=_("en réponse à l'offre"))
    sujet_stage = models.CharField(_("sujet du stage"), max_length=255)
    motivation = models.TextField(blank=True)
    periode_debut = models.DateField(_("début"))
    periode_fin = models.DateField(_("fin"))
    statut = models.CharField(max_length=20, choices=StatutDemande.choices, default=StatutDemande.DEPOSEE)
    motif_refus = models.CharField(_("motif"), max_length=1000, blank=True)
    encadrant = models.ForeignKey("accounts.Enseignant", on_delete=models.SET_NULL, null=True, blank=True,
                                  related_name="stages_encadres", verbose_name=_("encadrant académique"))
    annee_universitaire = models.CharField(max_length=9)
    date_depot = models.DateTimeField(_("déposée le"), default=timezone.now)
    date_decision = models.DateTimeField(null=True, blank=True)
    decide_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")
    # Stage à plusieurs : une demande par étudiant (sa convention, son rapport, son attestation), le même `groupe`
    groupe = models.UUIDField(null=True, blank=True, editable=False, db_index=True)
    date_accord = models.DateTimeField(_("accord donné le"), null=True, blank=True)

    objects = DemandeQuerySet.as_manager()

    class Meta:
        ordering = ["-date_depot"]
        verbose_name = _("demande de stage")
        verbose_name_plural = _("demandes de stage")
        indexes = [models.Index(fields=["statut"], name="idx_demande_statut")]
        constraints = [
            models.CheckConstraint(name="ck_demande_periode", condition=Q(periode_fin__gte=F("periode_debut"))),
            models.CheckConstraint(name="ck_demande_motif_refus",
                                   condition=~Q(statut="REFUSEE") | ~Q(motif_refus="")),
        ]

    def __str__(self):
        return f"Stage {self.etudiant.nom_complet} — {self.entreprise}"

    def clean(self):
        if self.periode_debut and self.periode_fin and self.periode_fin < self.periode_debut:
            raise ValidationError({"periode_fin": _("La fin du stage doit suivre son début.")})

    @property
    def cible_audit(self):
        return f"DemandeStage#{self.pk}"

    @property
    def duree_jours(self):
        return (self.periode_fin - self.periode_debut).days + 1

    @property
    def duree_semaines(self):
        return math.ceil(self.duree_jours / 7)

    @property
    def est_indemnisable(self):
        return self.etudiant.filiere.niveau.upper() in NIVEAUX_INDEMNISES

    @property
    def est_active(self):
        return self.statut in STATUTS_DEMANDE_ACTIFS

    @property
    def accord_attendu(self):
        """Le groupe attend encore la réponse de cet étudiant."""
        return self.statut == StatutDemande.A_CONFIRMER and self.date_accord is None

    @property
    def est_terminee_dans_le_temps(self):
        return self.periode_fin <= timezone.localdate()

    def _relation(self, nom):
        try:
            return getattr(self, nom)
        except models.ObjectDoesNotExist:
            return None

    def get_convention(self):
        return self._relation("convention")

    def get_rapport(self):
        return self._relation("rapport")

    def get_evaluation(self):
        return self._relation("evaluation")

    def get_attestation(self):
        return self._relation("attestation")

    def get_indemnisation(self):
        return self._relation("indemnisation")


# --- Convention (patron status) ------------------------------------------------


class ConventionStage(models.Model):
    """
    L'status current (`etat`) décide of actions permises : voir etats.py
    (ConventionEnAttente → ConventionValidee → ConventionSignee, résiliation possible).
    """

    demande = models.OneToOneField(DemandeStage, on_delete=models.CASCADE, related_name="convention")
    reference = models.CharField(_("référence"), max_length=50, unique=True)
    modele = models.CharField(_("modèle"), max_length=12, choices=ModeleConvention.choices,
                              default=ModeleConvention.STANDARD)
    etat = models.CharField(_("état"), max_length=12, choices=EtatConvention.choices, default=EtatConvention.EN_ATTENTE)
    date_generation = models.DateTimeField(_("établie le"), default=timezone.now)
    etablie_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+")
    date_validation = models.DateTimeField(_("signée par la faculté le"), null=True, blank=True)
    valide_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+", verbose_name=_("signée pour la faculté par"))
    date_signature = models.DateTimeField(_("signée par l'entreprise le"), null=True, blank=True)
    signee_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+", verbose_name=_("signature de l'entreprise enregistrée par"))
    date_resiliation = models.DateTimeField(null=True, blank=True)
    motif_resiliation = models.CharField(max_length=500, blank=True)
    document = models.ForeignKey("core.Document", on_delete=models.PROTECT, related_name="+",
                                 help_text=_("Convention générée par la plateforme, ou celle fournie par l'entreprise."))
    document_signe = models.ForeignKey("core.Document", on_delete=models.SET_NULL, null=True, blank=True,
                                       related_name="+", verbose_name=_("exemplaire signé (scan)"))

    class Meta:
        ordering = ["-date_generation"]
        verbose_name = _("convention de stage")
        verbose_name_plural = _("conventions de stage")
        constraints = [
            models.CheckConstraint(
                name="ck_conv_etat",
                condition=(Q(etat="EN_ATTENTE")
                           | Q(etat="VALIDEE", date_validation__isnull=False)
                           | Q(etat="SIGNEE", date_validation__isnull=False, date_signature__isnull=False)
                           | Q(etat="RESILIEE", date_resiliation__isnull=False)),
            ),
        ]

    def __str__(self):
        return self.reference

    @property
    def cible_audit(self):
        return f"Convention#{self.pk}"

    @property
    def etat_courant(self):
        from .etats import etat_de

        return etat_de(self)

    @property
    def est_generee(self):
        return self.modele == ModeleConvention.STANDARD

    # Transitions déléguées à l'object status (none string of « if » on the status)
    def valider(self, acteur):
        self.etat_courant.valider(self, acteur)

    def signer(self, acteur, document_signe=None):
        self.etat_courant.signer(self, acteur, document_signe)

    def resilier(self, acteur, motif):
        self.etat_courant.resilier(self, acteur, motif)

    def peut(self, action):
        return action in self.etat_courant.actions


# --- after the internship ------------------------------------------------------------


class RapportStage(models.Model):
    demande = models.OneToOneField(DemandeStage, on_delete=models.CASCADE, related_name="rapport")
    document = models.ForeignKey("core.Document", on_delete=models.PROTECT, related_name="+")
    date_depot = models.DateTimeField(_("déposé le"), default=timezone.now)
    valide = models.BooleanField(_("validé"), default=False)
    date_validation = models.DateTimeField(null=True, blank=True)
    valide_par = models.ForeignKey("accounts.Enseignant", on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")
    remarque = models.CharField(_("corrections demandées"), max_length=1000, blank=True)

    class Meta:
        verbose_name = _("rapport de stage")
        verbose_name_plural = _("rapports de stage")

    @property
    def statut(self):
        if self.valide:
            return "VALIDE"
        return "A_CORRIGER" if self.remarque else "DEPOSE"


class EvaluationStagiaire(models.Model):
    demande = models.OneToOneField(DemandeStage, on_delete=models.CASCADE, related_name="evaluation")
    note = models.DecimalField(max_digits=4, decimal_places=2,
                               validators=[MinValueValidator(0), MaxValueValidator(20)])
    appreciation = models.TextField(_("appréciation"))
    date = models.DateField(default=timezone.localdate)
    redigee_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                                    related_name="+", help_text=_("Contact de l'entreprise (ou responsable des stages)."))

    class Meta:
        verbose_name = _("évaluation du stagiaire")
        verbose_name_plural = _("évaluations des stagiaires")
        constraints = [models.CheckConstraint(name="ck_eval_note", condition=Q(note__gte=0, note__lte=20))]

    @property
    def mention(self):
        return mention_pour(self.note)


class AttestationStage(models.Model):
    demande = models.OneToOneField(DemandeStage, on_delete=models.CASCADE, related_name="attestation")
    reference = models.CharField(_("référence"), max_length=50, unique=True)
    date_fin = models.DateField(_("fin du stage"))
    mention = models.CharField(max_length=50, blank=True)
    statut = models.CharField(max_length=25, choices=StatutAttestation.choices,
                              default=StatutAttestation.EN_ATTENTE_ENTREPRISE)
    document = models.ForeignKey("core.Document", on_delete=models.PROTECT, related_name="+",
                                 help_text=_("Attestation générée par la plateforme, ou celle délivrée par l'entreprise."))
    delivree_par_entreprise = models.BooleanField(default=False,
                                                  help_text=_("Attestation propre à l'entreprise (cas SONATRACH)."))
    date_etablissement = models.DateTimeField(_("établie le"), default=timezone.now)
    etablie_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="+")
    date_signature_finale = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-date_etablissement"]
        verbose_name = _("attestation de stage")
        verbose_name_plural = _("attestations de stage")
        constraints = [
            models.CheckConstraint(name="ck_att_signee",
                                   condition=~Q(statut="SIGNEE") | Q(date_signature_finale__isnull=False)),
        ]

    def __str__(self):
        return self.reference

    @property
    def cible_audit(self):
        return f"Attestation#{self.pk}"

    @property
    def est_delivree(self):
        return self.statut == StatutAttestation.SIGNEE

    def verifier(self):
        """all the signatures attendues are présentes."""
        return self.est_delivree


class DossierIndemnisation(models.Model):
    demande = models.OneToOneField(DemandeStage, on_delete=models.CASCADE, related_name="indemnisation")
    montant = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True,
                                  validators=[MinValueValidator(0)])
    statut = models.CharField(max_length=20, choices=StatutIndemnisation.choices, default=StatutIndemnisation.DEPOSE)
    date_depot = models.DateTimeField(_("déposé le"), default=timezone.now)
    date_transmission = models.DateTimeField(_("transmis le"), null=True, blank=True)
    transmis_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="+")
    agent = models.ForeignKey("accounts.AgentAdministratif", on_delete=models.SET_NULL, null=True, blank=True,
                              related_name="indemnisations_traitees", verbose_name=_("traité par"))
    date_validation = models.DateTimeField(null=True, blank=True)
    date_paiement = models.DateTimeField(null=True, blank=True)
    reference_paiement = models.CharField(_("référence du virement"), max_length=50, blank=True)
    motif_rejet = models.CharField(_("pièces à compléter"), max_length=1000, blank=True)

    class Meta:
        ordering = ["-date_depot"]
        verbose_name = _("dossier d'indemnisation")
        verbose_name_plural = _("dossiers d'indemnisation")
        constraints = [
            models.CheckConstraint(name="ck_indem_montant", condition=Q(montant__isnull=True) | Q(montant__gte=0)),
            models.CheckConstraint(name="ck_indem_rejet", condition=~Q(statut="REJETE") | ~Q(motif_rejet="")),
            models.CheckConstraint(name="ck_indem_paye",
                                   condition=~Q(statut="PAYE") | Q(date_paiement__isnull=False)),
        ]

    def __str__(self):
        return f"Indemnisation — {self.demande}"

    @property
    def cible_audit(self):
        return f"Indemnisation#{self.pk}"

    def pieces_manquantes(self):
        """types exigés without pièce valid (contrôlée by the responsable of internships)."""
        valides = set(self.demande.pieces.filter(valide=True).values_list("type", flat=True))
        return [t for t in PIECES_REQUISES if t not in valides]

    def verifier_pieces(self):
        return not self.pieces_manquantes()


class PieceJustificative(models.Model):
    demande = models.ForeignKey(DemandeStage, on_delete=models.CASCADE, related_name="pieces")
    type = models.CharField(max_length=25, choices=TypePiece.choices)
    document = models.OneToOneField("core.Document", on_delete=models.PROTECT, related_name="+")
    date_depot = models.DateTimeField(default=timezone.now)
    valide = models.BooleanField(_("contrôlée"), default=False)
    remarque = models.CharField(max_length=500, blank=True, help_text=_("Motif si la pièce est refusée."))
    controlee_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                      related_name="+")

    class Meta:
        ordering = ["type", "-date_depot"]
        verbose_name = _("pièce justificative")
        verbose_name_plural = _("pièces justificatives")

    @property
    def statut(self):
        if self.valide:
            return "VALIDE"
        return "REFUSEE" if self.remarque else "A_CONTROLER"

    def controler(self):
        return self.valide


def periode_par_defaut():
    """Proposition of dates for a new demande : in a mois, for 8 semaines."""
    debut = timezone.localdate() + datetime.timedelta(days=30)
    return debut, debut + datetime.timedelta(weeks=8) - datetime.timedelta(days=1)
