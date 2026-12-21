from django.conf import settings
from django.db import models
from django.utils import timezone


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
        related_name="actions_auditees", verbose_name="acteur",
    )

    objects = JournalAuditQuerySet.as_manager()

    class Meta:
        ordering = ["-date"]
        verbose_name = "entrée du journal d'audit"
        verbose_name_plural = "journal d'audit"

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
    "annee_universitaire": ("2026-2027", "Année universitaire courante"),
    "taille_max_fichier_mo": ("20", "Taille maximale d'un document téléversé (Mo)"),
    "nom_faculte": (
        "Faculté des Sciences Exactes et de l'Informatique",
        "Nom affiché sur les documents générés",
    ),
}


class ParametrePlateforme(models.Model):
    cle = models.CharField("clé", max_length=100, primary_key=True)
    valeur = models.CharField(max_length=1000)
    description = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["cle"]
        verbose_name = "paramètre de la plateforme"
        verbose_name_plural = "paramètres de la plateforme"

    def __str__(self):
        return f"{self.cle} = {self.valeur}"

    @classmethod
    def lire(cls, cle, defaut=None):
        try:
            return cls.objects.get(pk=cle).valeur
        except cls.DoesNotExist:
            return PARAMETRES_PAR_DEFAUT.get(cle, (defaut,))[0]

    def modifier(self, valeur):
        self.valeur = valeur
        self.save(update_fields=["valeur"])


def creer_parametres_par_defaut():
    for cle, (valeur, description) in PARAMETRES_PAR_DEFAUT.items():
        ParametrePlateforme.objects.get_or_create(
            cle=cle, defaults={"valeur": valeur, "description": description}
        )
