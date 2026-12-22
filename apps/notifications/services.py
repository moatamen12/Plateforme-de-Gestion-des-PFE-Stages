"""
Gestionnaire d'événements (patron Observateur du diagramme de classes) :
le code métier publie un événement ; ServiceNotification le transforme en
notification interne + email. Les envois échouent en silence pour ne jamais
bloquer une action métier.
"""

import logging

from django.conf import settings
from django.core.mail import send_mail
from django.dispatch import Signal, receiver

from .models import Notification

logger = logging.getLogger(__name__)

# GestionnaireEvenements.publier(e) — arguments : destinataires, titre, message, lien, icone
evenement_metier = Signal()


def notifier(destinataires, titre, message="", lien="", icone="bell"):
    destinataires = [u for u in destinataires if u is not None and u.is_active]
    if destinataires:
        evenement_metier.send(
            sender=None, destinataires=destinataires, titre=titre, message=message, lien=lien, icone=icone
        )


@receiver(evenement_metier)
def service_notification(sender, destinataires, titre, message, lien, icone, **kwargs):
    Notification.objects.bulk_create(
        Notification(destinataire=u, titre=titre[:200], message=message, lien=lien[:300], icone=icone)
        for u in destinataires
    )
    corps = message + (f"\n\nOuvrir sur la plateforme : {lien}" if lien else "")
    for u in destinataires:
        try:
            send_mail(f"[{settings.PLATEFORME_NOM}] {titre}", corps, None, [u.email])
        except Exception:  # pragma: no cover — le SMTP ne doit pas casser l'action
            logger.exception("Envoi d'email impossible à %s", u.email)
