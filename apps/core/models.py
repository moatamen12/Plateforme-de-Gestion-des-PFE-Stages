from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_noop


class JournalAuditQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise PermissionError("Le journal d'audit est en ajout seul.")

    def delete(self):
        raise PermissionError("Le journal d'audit est en ajout seul.")


class JournalAudit(models.Model):
    """Trace des actions sensibles. Ajout seul (remplace trg_audit_no_update)."""

    date = models.DateTimeField(default=timezone.now, db_index=True)
    action = models.CharField(max_length=100, db_index=True)
    cible = models.CharField(max_length=150, blank=True)
    details = models.TextField(blank=True)
    utilisateur = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="actions_auditees", verbose_name=_("acteur"),
    )

    objects = JournalAuditQuerySet.as_manager()

    class Meta:
        ordering = ["-date"]
        verbose_name = _("entrée du journal d'audit")
        verbose_name_plural = _("journal d'audit")

    def __str__(self):
        return f"{self.date:%Y-%m-%d %H:%M} {self.action} {self.cible}"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise PermissionError("Le journal d'audit est en ajout seul.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise PermissionError("Le journal d'audit est en ajout seul.")


# Paramètres créés au premier `migrate` s'ils n'existent pas : clé → (valeur, description)
PARAMETRES_PAR_DEFAUT = {
    "annee_universitaire": ("2026-2027", gettext_noop("Année universitaire courante")),
    "taille_max_fichier_mo": ("20", gettext_noop("Taille maximale d'un document téléversé (Mo)")),
    "nom_faculte": (
        "Faculté des Sciences Exactes et de l'Informatique",
        gettext_noop("Nom affiché sur les documents générés"),
    ),
    "nb_max_voeux": ("5", gettext_noop("Nombre maximal de vœux classés par binôme (PFE classique)")),
    "delai_recours_jours": ("7", gettext_noop("Délai pour déposer un recours après la publication des affectations (jours)")),
    # Phase 4 — stages
    "indemnite_stage_jour_da": ("300", gettext_noop("Indemnité de stage par jour (DA), étudiants de L3 et M2")),
    "duree_max_stage_semaines": ("26", gettext_noop("Durée maximale d'un stage (semaines)")),
    # Phase 5 — suivi
    "date_fin_pfe": ("2027-06-15", gettext_noop("Date de fin prévue des PFE de l'année (AAAA-MM-JJ)")),
    "jours_inactivite_retard": ("21", gettext_noop("Jours sans activité au-delà desquels un projet est signalé en retard")),
    # Phase 6 — soutenances
    "taille_min_jury": ("2", gettext_noop("Nombre minimal de membres d'un jury de soutenance")),
    "poids_note_bp_bmc": ("25", gettext_noop("Part (%) de la note BP/BMC de l'incubateur dans la note finale d'un PFE Startup (0 = aucune)")),
    # Phase 7 — IA
    "ia_seuil_similarite": ("0.35", gettext_noop("Seuil de similarité (0 à 1) au-delà duquel deux sujets sont signalés")),
    "ia_seuil_retard": ("0.6", gettext_noop("Score de risque (0 à 1) au-delà duquel l'encadrant est alerté")),
    "ia_quota_quotidien": ("50", gettext_noop("Nombre maximal de questions au chatbot par utilisateur et par jour")),
    "ia_documents_externes": ("0", gettext_noop("Résumer les rapports avec Gemini (1) ou sans rien envoyer à Google (0)")),
}


class ParametrePlateforme(models.Model):
    cle = models.CharField(_("clé"), max_length=100, primary_key=True)
    valeur = models.CharField(max_length=1000)
    description = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["cle"]
        verbose_name = _("paramètre de la plateforme")
        verbose_name_plural = _("paramètres de la plateforme")

    def __str__(self):
        return f"{self.cle} = {self.valeur}"

    @classmethod
    def lire(cls, cle, defaut=None):
        try:
            return cls.objects.get(pk=cle).valeur
        except cls.DoesNotExist:
            return PARAMETRES_PAR_DEFAUT.get(cle, (defaut,))[0]

    @classmethod
    def lire_entier(cls, cle, defaut):
        """Valeur entière positive ; la valeur par défaut si le paramètre a été mal saisi dans la console."""
        try:
            valeur = int(str(cls.lire(cle, defaut)).strip())
        except (TypeError, ValueError):
            return defaut
        return valeur if valeur > 0 else defaut

    @classmethod
    def lire_decimal(cls, cle, defaut):
        """Nombre décimal positif (seuils, montants) ; la valeur par défaut si la saisie est invalide."""
        from decimal import Decimal, InvalidOperation

        try:
            valeur = Decimal(str(cls.lire(cle, defaut)).strip().replace(",", "."))
        except (InvalidOperation, TypeError, ValueError):
            return Decimal(str(defaut))
        return valeur if valeur >= 0 else Decimal(str(defaut))

    @classmethod
    def lire_date(cls, cle, defaut=None):
        """Date AAAA-MM-JJ ; `defaut` (date ou None) si la saisie est invalide."""
        import datetime

        try:
            return datetime.date.fromisoformat(str(cls.lire(cle, "")).strip())
        except (TypeError, ValueError):
            return defaut

    def modifier(self, valeur):
        self.valeur = valeur
        self.save(update_fields=["valeur"])


def creer_parametres_par_defaut():
    for cle, (valeur, description) in PARAMETRES_PAR_DEFAUT.items():
        ParametrePlateforme.objects.get_or_create(
            cle=cle, defaults={"valeur": valeur, "description": description}
        )


# --- Documents téléversés ------------------------------------------------------


def _chemin_document(instance, nom_fichier):
    # Nom aléatoire : le nom d'origine (parfois personnel) n'apparaît pas sur le disque.
    import uuid
    from pathlib import Path

    return f"documents/{timezone.now():%Y/%m}/{uuid.uuid4().hex}{Path(nom_fichier).suffix.lower()}"


class Document(models.Model):
    """Fichier déposé sur la plateforme (BP, BMC, rapports…). Servi uniquement via des vues contrôlées."""

    fichier = models.FileField(upload_to=_chemin_document)
    nom = models.CharField(_("nom d'origine"), max_length=255)
    type_mime = models.CharField(max_length=100)
    taille = models.PositiveIntegerField(_("taille (octets)"))
    empreinte = models.CharField(max_length=64, help_text=_("SHA-256 du contenu"), db_index=True)
    date_creation = models.DateTimeField(default=timezone.now)
    depose_par = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="documents"
    )

    class Meta:
        ordering = ["-date_creation"]
        verbose_name = _("document")

    def __str__(self):
        return self.nom

    @property
    def taille_lisible(self):
        if self.taille < 1024 * 1024:
            return _("%(taille)s Ko") % {"taille": max(1, round(self.taille / 1024))}
        return _("%(taille)s Mo") % {"taille": f"{self.taille / (1024 * 1024):.1f}"}

    @property
    def est_pdf(self):
        return self.type_mime == "application/pdf" or self.nom.lower().endswith(".pdf")


class Signature(models.Model):
    """
    Signature électronique d'un document (Document ◆— Signature du diagramme) :
    qui a signé, en quelle qualité et quand. Les documents générés par la
    plateforme reproduisent ces signatures dans leur pied de page.
    """

    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="signatures")
    signataire = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="signatures")
    qualite = models.CharField(_("qualité"), max_length=100, help_text=_("Vice-doyen, Doyen, Entreprise…"))
    date_signature = models.DateTimeField(_("signé le"), default=timezone.now)

    class Meta:
        ordering = ["date_signature"]
        verbose_name = _("signature")
        constraints = [
            models.UniqueConstraint(fields=["document", "signataire", "qualite"], name="uk_signature"),
        ]

    def __str__(self):
        return f"{self.qualite} — {self.signataire} ({self.date_signature:%d/%m/%Y})"

    def verifier(self):
        """La signature porte sur un document dont l'empreinte n'a pas changé depuis le dépôt."""
        import hashlib

        empreinte = hashlib.sha256()
        with self.document.fichier.open("rb") as f:
            for morceau in iter(lambda: f.read(65536), b""):
                empreinte.update(morceau)
        return empreinte.hexdigest() == self.document.empreinte
