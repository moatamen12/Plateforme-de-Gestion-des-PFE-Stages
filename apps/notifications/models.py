from django.conf import settings
from django.db import models
from django.utils import timezone


class NotificationQuerySet(models.QuerySet):
    def non_lues(self):
        return self.filter(lu=False)


class Notification(models.Model):
    """Message interne adressé à un utilisateur (doublé d'un email)."""

    destinataire = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications"
    )
    titre = models.CharField(max_length=200)
    message = models.TextField(blank=True)
    lien = models.CharField(max_length=300, blank=True, help_text="Chemin interne, ex. /pfe/candidatures/12/")
    icone = models.CharField(max_length=40, default="bell")
    lu = models.BooleanField(default=False)
    date_creation = models.DateTimeField(default=timezone.now, db_index=True)

    objects = NotificationQuerySet.as_manager()

    class Meta:
        ordering = ["-date_creation"]
        indexes = [models.Index(fields=["destinataire", "lu", "-date_creation"], name="idx_notif_boite")]

    def __str__(self):
        return f"{self.destinataire} — {self.titre}"
