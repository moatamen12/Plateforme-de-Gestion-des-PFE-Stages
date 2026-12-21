from django.db import models


class Entreprise(models.Model):
    """Organisme d'accueil des stagiaires."""

    raison_sociale = models.CharField("raison sociale", max_length=200)
    secteur = models.CharField(max_length=100, blank=True)
    adresse = models.CharField(max_length=300, blank=True)
    convention_propre = models.BooleanField(
        "convention propre",
        default=False,
        help_text="L'entreprise impose sa propre convention (ex. SONATRACH).",
    )

    class Meta:
        ordering = ["raison_sociale"]

    def __str__(self):
        return self.raison_sociale
