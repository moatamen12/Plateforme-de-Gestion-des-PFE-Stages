"""
Paquetage ⑤ du diagramme de classes : soutenances et évaluation.

  SessionSoutenance (racine d'agrégat) ◆— Soutenance —→ Salle, Jury, DossierProjet
  Jury ◆— ParticipationJury [2..*] —→ Utilisateur
  GrilleEvaluation ◆— ElementGrille (patron Composite : Critere | GroupeCriteres)
  Evaluation (une par membre du jury) ◆— NoteCritere ; note calculée par une
  StrategieCalculNote (CalculPondere, voir calcul.py)
  ProcesVerbal et ResultatFinal (publié par le chef de département)
"""

import datetime
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

# --- Énumérations -----------------------------------------------------------


class RoleJury(models.TextChoices):
    PRESIDENT = "PRESIDENT", _("Président")
    RAPPORTEUR = "RAPPORTEUR", _("Rapporteur")
    EXAMINATEUR = "EXAMINATEUR", _("Examinateur")
    INVITE = "INVITE", _("Invité")


class StatutSoutenance(models.TextChoices):
    PLANIFIEE = "PLANIFIEE", _("Planifiée")
    REPORTEE = "REPORTEE", _("Reportée")
    TENUE = "TENUE", _("Tenue")
    ANNULEE = "ANNULEE", _("Annulée")


STATUTS_SOUTENANCE_A_VENIR = (StatutSoutenance.PLANIFIEE, StatutSoutenance.REPORTEE)


class TypeElement(models.TextChoices):
    CRITERE = "CRITERE", _("Critère")
    GROUPE = "GROUPE", _("Groupe de critères")


# --- Organisation -----------------------------------------------------------------


class Salle(models.Model):
    code = models.CharField(max_length=30, unique=True)
    batiment = models.CharField(_("bâtiment"), max_length=100, blank=True)
    capacite = models.PositiveIntegerField(_("capacité"), validators=[MinValueValidator(1)])

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code}{f' ({self.batiment})' if self.batiment else ''}"

    def est_libre(self, date, heure, duree, sauf=None):
        from .specifications import SpecConflitSalle

        return SpecConflitSalle().est_satisfaite_par(Soutenance(salle=self, date=date, heure_debut=heure, duree=duree,
                                                                pk=getattr(sauf, "pk", None)))


class SessionSoutenance(models.Model):
    filiere = models.ForeignKey("accounts.Filiere", on_delete=models.PROTECT, related_name="sessions_soutenance",
                                verbose_name=_("filière"))
    intitule = models.CharField(_("intitulé"), max_length=150, help_text=_("ex. Session de juin 2027"))
    annee_universitaire = models.CharField(max_length=9)
    date_debut = models.DateField(_("début"))
    date_fin = models.DateField(_("fin"))
    planning_publie = models.BooleanField(_("planning publié"), default=False)
    date_publication = models.DateTimeField(null=True, blank=True)
    cloturee = models.BooleanField(_("clôturée"), default=False)

    class Meta:
        ordering = ["-date_debut"]
        verbose_name = _("session de soutenance")
        verbose_name_plural = _("sessions de soutenance")
        constraints = [
            models.CheckConstraint(name="ck_ss_dates", condition=Q(date_fin__gte=F("date_debut"))),
        ]

    def __str__(self):
        return f"{self.intitule} — {self.filiere.code}"

    @property
    def cible_audit(self):
        return f"Session#{self.pk}"

    def jours(self):
        n = (self.date_fin - self.date_debut).days
        return [self.date_debut + datetime.timedelta(days=i) for i in range(n + 1)]


class Jury(models.Model):
    session = models.ForeignKey(SessionSoutenance, on_delete=models.CASCADE, related_name="jurys")
    designation = models.CharField(_("désignation"), max_length=150)
    approuve = models.BooleanField(_("approuvé"), default=False)
    approuve_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="+")
    date_approbation = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["designation"]
        verbose_name = _("jury")

    def __str__(self):
        return self.designation

    @property
    def cible_audit(self):
        return f"Jury#{self.pk}"

    def membres(self):
        """Président d'abord, puis rapporteurs, examinateurs et invités (exploite prefetch_related)."""
        rang = RoleJury.values.index
        return sorted(self.participations.all(), key=lambda p: (rang(p.role_jury), p.utilisateur.nom_complet))

    def president(self):
        p = self.participations.filter(role_jury=RoleJury.PRESIDENT).select_related("utilisateur").first()
        return p.utilisateur if p else None

    def est_complet(self):
        """Au moins `taille_min_jury` membres (multiplicité [2..*]) et un seul président."""
        from apps.core.models import ParametrePlateforme

        minimum = ParametrePlateforme.lire_entier("taille_min_jury", 2)
        votants = self.participations.exclude(role_jury=RoleJury.INVITE)
        return (votants.count() >= minimum
                and self.participations.filter(role_jury=RoleJury.PRESIDENT).count() == 1)


class ParticipationJury(models.Model):
    jury = models.ForeignKey(Jury, on_delete=models.CASCADE, related_name="participations")
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="participations_jury",
                                    verbose_name=_("membre"))
    role_jury = models.CharField(_("rôle"), max_length=12, choices=RoleJury.choices)

    class Meta:
        ordering = ["role_jury"]
        verbose_name = _("membre du jury")
        verbose_name_plural = _("membres du jury")
        constraints = [models.UniqueConstraint(fields=["jury", "utilisateur"], name="uk_participation")]

    def __str__(self):
        return f"{self.utilisateur.nom_complet} ({self.get_role_jury_display()})"

    @property
    def vote(self):
        """Les invités assistent sans noter."""
        return self.role_jury != RoleJury.INVITE


class SoutenanceQuerySet(models.QuerySet):
    def a_venir(self):
        return self.filter(statut__in=STATUTS_SOUTENANCE_A_VENIR)

    def du_membre(self, user):
        return self.filter(jury__participations__utilisateur=user)


class Soutenance(models.Model):
    session = models.ForeignKey(SessionSoutenance, on_delete=models.CASCADE, related_name="soutenances")
    dossier = models.OneToOneField("suivi.DossierProjet", on_delete=models.PROTECT, related_name="soutenance")
    salle = models.ForeignKey(Salle, on_delete=models.PROTECT, related_name="soutenances")
    jury = models.ForeignKey(Jury, on_delete=models.PROTECT, related_name="soutenances")
    date = models.DateField()
    heure_debut = models.TimeField(_("heure"))
    duree = models.PositiveSmallIntegerField(_("durée (minutes)"), default=45, validators=[MinValueValidator(15)])
    statut = models.CharField(max_length=10, choices=StatutSoutenance.choices, default=StatutSoutenance.PLANIFIEE)
    motif = models.CharField(max_length=500, blank=True, help_text=_("Raison de l'annulation ou de l'absence du binôme."))

    objects = SoutenanceQuerySet.as_manager()

    class Meta:
        ordering = ["date", "heure_debut"]
        verbose_name = _("soutenance")
        indexes = [
            models.Index(fields=["salle", "date", "heure_debut"], name="idx_sout_salle_creneau"),
            models.Index(fields=["jury", "date", "heure_debut"], name="idx_sout_jury_creneau"),
        ]

    def __str__(self):
        return f"Soutenance {self.dossier.binome.nom} — {self.date:%d/%m/%Y} {self.heure_debut:%H:%M}"

    @property
    def cible_audit(self):
        return f"Soutenance#{self.pk}"

    @property
    def debut(self):
        return datetime.datetime.combine(self.date, self.heure_debut)

    @property
    def fin(self):
        return self.debut + datetime.timedelta(minutes=self.duree)

    @property
    def heure_fin(self):
        return self.fin.time()

    def chevauche(self, autre):
        return self.date == autre.date and self.debut < autre.fin and autre.debut < self.fin

    @property
    def est_a_venir(self):
        return self.statut in STATUTS_SOUTENANCE_A_VENIR

    @property
    def peut_etre_tenue(self):
        """Marquée « tenue » le jour même ou après."""
        return self.est_a_venir and self.date <= timezone.localdate()

    @property
    def est_startup(self):
        return self.dossier.affectation.campagne.type == "STARTUP"

    def evaluation_bp_bmc_ou_none(self):
        try:
            return self.evaluation_bp_bmc
        except models.ObjectDoesNotExist:
            return None

    def proces_verbal_ou_none(self):
        try:
            return self.proces_verbal
        except models.ObjectDoesNotExist:
            return None


# --- Grille d'évaluation (patron Composite) ------------------------------------------


def _pourcentage(elements):
    """Total des pondérations, sans zéros inutiles : 110 ou 97,5."""
    return f"{sum(e.ponderation for e in elements).normalize():f}".replace(".", ",")


class GrilleEvaluation(models.Model):
    libelle = models.CharField(_("libellé"), max_length=150)
    annee = models.CharField(_("année universitaire"), max_length=9)
    type = models.CharField(max_length=10, choices=[("CLASSIQUE", _("PFE classique")), ("STARTUP", _("PFE Startup"))])
    validee = models.BooleanField(_("validée"), default=False)

    class Meta:
        ordering = ["-annee", "type"]
        verbose_name = _("grille d'évaluation")
        verbose_name_plural = _("grilles d'évaluation")

    def __str__(self):
        return f"{self.libelle} ({self.annee})"

    @property
    def cible_audit(self):
        return f"Grille#{self.pk}"

    def racines(self):
        return self.elements.filter(parent__isnull=True).order_by("ordre", "pk")

    def criteres(self):
        """Toutes les feuilles de l'arbre, dans l'ordre d'affichage."""
        resultat = []

        def parcourir(elements):
            for e in elements:
                if e.type_element == TypeElement.CRITERE:
                    resultat.append(e)
                else:
                    parcourir(e.enfants.order_by("ordre", "pk"))

        parcourir(self.racines())
        return resultat

    def total_ponderations(self):
        return sum((e.ponderation for e in self.racines()), Decimal(0))

    def anomalies(self):
        """Contrôles avant validation : chaque niveau pèse 100 %, chaque groupe a au moins un élément."""
        erreurs = []
        racines = list(self.racines())
        if not racines:
            return [_("La grille est vide.")]
        if sum(e.ponderation for e in racines) != 100:
            erreurs.append(_("Les éléments de premier niveau pèsent %(racines)s %% au lieu de 100 %%.") % {"racines": _pourcentage(racines)})

        def controler(groupe):
            enfants = list(groupe.enfants.all())
            if not enfants:
                erreurs.append(_("Le groupe « %(libelle)s » ne contient aucun critère.") % {"libelle": groupe.libelle})
                return
            if sum(e.ponderation for e in enfants) != 100:
                erreurs.append(_("Les éléments du groupe « %(libelle)s » pèsent %(enfants)s %% au lieu de 100 %%.") % {"libelle": groupe.libelle, "enfants": _pourcentage(enfants)})
            for e in enfants:
                if e.type_element == TypeElement.GROUPE:
                    controler(e)

        for e in racines:
            if e.type_element == TypeElement.GROUPE:
                controler(e)
        return erreurs


class ElementGrille(models.Model):
    """
    Composant du Composite. Une racine appartient à la grille (`grille`), un
    sous-élément à son groupe parent (`parent`) — {xor} du diagramme.
    La pondération est un pourcentage de son niveau (les frères totalisent 100).
    """

    type_element = models.CharField(_("type"), max_length=8, choices=TypeElement.choices)
    libelle = models.CharField(_("libellé"), max_length=200)
    ponderation = models.DecimalField(_("pondération (%)"), max_digits=5, decimal_places=2,
                                      validators=[MinValueValidator(Decimal("0.01"))])
    note_max = models.DecimalField(_("note maximale"), max_digits=5, decimal_places=2, null=True, blank=True)
    grille = models.ForeignKey(GrilleEvaluation, on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    grille_racine = models.ForeignKey(GrilleEvaluation, on_delete=models.CASCADE, related_name="elements",
                                      help_text=_("Grille d'appartenance (tous niveaux), pour les requêtes."))
    parent = models.ForeignKey("self", on_delete=models.CASCADE, null=True, blank=True, related_name="enfants")
    ordre = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["ordre", "pk"]
        verbose_name = _("élément de grille")
        verbose_name_plural = _("éléments de grille")
        constraints = [
            models.CheckConstraint(name="ck_eg_xor", condition=(Q(grille__isnull=False, parent__isnull=True)
                                                                | Q(grille__isnull=True, parent__isnull=False))),
            models.CheckConstraint(name="ck_eg_type", condition=(Q(type_element="CRITERE", note_max__gt=0)
                                                                 | Q(type_element="GROUPE", note_max__isnull=True))),
            models.CheckConstraint(name="ck_eg_ponderation", condition=Q(ponderation__gt=0)),
        ]

    def __str__(self):
        return self.libelle

    def en_composant(self):
        """Instance typée du Composite : Critere (feuille) ou GroupeCriteres."""
        self.__class__ = Critere if self.type_element == TypeElement.CRITERE else GroupeCriteres
        return self

    def calculer_note(self, notes):
        """Note normalisée entre 0 et 1 ; `notes` : {id du critère: valeur}. None si une note manque."""
        return self.en_composant().calculer_note(notes)


class Critere(ElementGrille):
    """Feuille du Composite : la note saisie rapportée à la note maximale."""

    class Meta:
        proxy = True

    def calculer_note(self, notes):
        valeur = notes.get(self.pk)
        if valeur is None:
            return None
        return Decimal(valeur) / self.note_max


class GroupeCriteres(ElementGrille):
    """Composite : moyenne pondérée de ses éléments (critères ou sous-groupes)."""

    class Meta:
        proxy = True

    def ajouter(self, element):
        element.parent, element.grille, element.grille_racine_id = self, None, self.grille_racine_id
        element.save()
        return element

    def calculer_note(self, notes):
        total = Decimal(0)
        poids = Decimal(0)
        for enfant in self.enfants.all():
            note = enfant.en_composant().calculer_note(notes)
            if note is None:
                return None
            total += note * enfant.ponderation
            poids += enfant.ponderation
        return total / poids if poids else None


# --- Évaluation et résultats ------------------------------------------------------------


class Evaluation(models.Model):
    soutenance = models.ForeignKey(Soutenance, on_delete=models.CASCADE, related_name="evaluations")
    grille = models.ForeignKey(GrilleEvaluation, on_delete=models.PROTECT, related_name="evaluations")
    evaluateur = models.ForeignKey(ParticipationJury, on_delete=models.PROTECT, related_name="evaluations")
    appreciation = models.TextField(_("appréciation"), blank=True)
    date_evaluation = models.DateTimeField(default=timezone.now)
    validee = models.BooleanField(_("validée"), default=False)

    class Meta:
        ordering = ["evaluateur__role_jury"]
        verbose_name = _("évaluation")
        constraints = [models.UniqueConstraint(fields=["soutenance", "evaluateur"], name="uk_eval")]

    def notes_par_critere(self):
        return {n.critere_id: n.valeur for n in self.notes.all()}

    def calculer_note_finale(self, strategie=None):
        from .calcul import CalculPondere

        return (strategie or CalculPondere()).calculer(self)

    @property
    def note_finale(self):
        return self.calculer_note_finale()


class NoteCritere(models.Model):
    evaluation = models.ForeignKey(Evaluation, on_delete=models.CASCADE, related_name="notes")
    critere = models.ForeignKey(ElementGrille, on_delete=models.PROTECT, related_name="+")
    valeur = models.DecimalField(max_digits=5, decimal_places=2, validators=[MinValueValidator(0)])
    commentaire = models.CharField(max_length=500, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["evaluation", "critere"], name="uk_note"),
            models.CheckConstraint(name="ck_note_positive", condition=Q(valeur__gte=0)),
        ]


class EvaluationBpBmc(models.Model):
    """
    PFE Startup : l'incubateur désigne l'évaluateur du BP/BMC (souvent sans compte
    sur la plateforme), puis transmet au jury sa note et sa fiche d'évaluation.
    """

    soutenance = models.OneToOneField(Soutenance, on_delete=models.CASCADE, related_name="evaluation_bp_bmc")
    evaluateur = models.CharField(_("évaluateur"), max_length=150)
    note = models.DecimalField(_("note sur 20"), max_digits=4, decimal_places=2, null=True, blank=True)
    appreciation = models.TextField(_("appréciation"), blank=True)
    fiche = models.ForeignKey("core.Document", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    saisie_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    date_note = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = _("évaluation BP/BMC")
        verbose_name_plural = _("évaluations BP/BMC")
        constraints = [
            models.CheckConstraint(name="ck_bpbmc_note", condition=Q(note__isnull=True) | Q(note__gte=0, note__lte=20)),
        ]

    def __str__(self):
        return f"BP/BMC — {self.evaluateur}"


class ProcesVerbal(models.Model):
    soutenance = models.OneToOneField(Soutenance, on_delete=models.PROTECT, related_name="proces_verbal")
    reference = models.CharField(_("référence"), max_length=50, unique=True)
    date = models.DateTimeField(default=timezone.now)
    decisions = models.TextField(_("décisions du jury"), blank=True)
    corrections = models.TextField(_("corrections demandées"), blank=True)
    date_limite_corrections = models.DateField(_("rapport corrigé attendu avant le"), null=True, blank=True)
    note_jury = models.DecimalField(max_digits=4, decimal_places=2)
    document = models.ForeignKey("core.Document", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    redige_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-date"]
        verbose_name = _("procès-verbal")
        verbose_name_plural = _("procès-verbaux")
        constraints = [
            models.CheckConstraint(name="ck_pv_corrections",
                                   condition=Q(corrections="") | Q(date_limite_corrections__isnull=False)),
        ]

    def __str__(self):
        return self.reference


# Mentions de `mention_pour` (apps/stages/models.py), déclarées ici pour makemessages : la page de l'étudiant les traduit.
MENTIONS = [_("Très bien"), _("Bien"), _("Assez bien"), _("Passable"), _("Insuffisant")]


class ResultatFinal(models.Model):
    soutenance = models.ForeignKey(Soutenance, on_delete=models.CASCADE, related_name="resultats")
    etudiant = models.ForeignKey("accounts.Etudiant", on_delete=models.PROTECT, related_name="resultats_pfe")
    note_finale = models.DecimalField(max_digits=4, decimal_places=2)
    mention = models.CharField(max_length=30, blank=True)
    publie = models.BooleanField(_("publié"), default=False)
    date_publication = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["etudiant__nom_complet"]
        verbose_name = _("résultat final")
        verbose_name_plural = _("résultats finaux")
        constraints = [
            models.UniqueConstraint(fields=["soutenance", "etudiant"], name="uk_resultat"),
            models.CheckConstraint(name="ck_rf_note", condition=Q(note_finale__gte=0, note_finale__lte=20)),
            models.CheckConstraint(name="ck_rf_publication",
                                   condition=Q(publie=False) | Q(date_publication__isnull=False)),
        ]

    def __str__(self):
        return f"{self.etudiant.nom_complet} : {self.note_finale}/20"
