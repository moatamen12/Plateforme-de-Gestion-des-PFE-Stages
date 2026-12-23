"""Messagerie directe entre services, and status of lecture of notifications."""

import datetime

from django.utils import timezone

from apps.notifications.models import Notification
from apps.suivi import services
from apps.suivi.models import Message

from .outils import DOMAINE, horloge, jour, u

FILS = [  # (ancienneté, expéditeur, destinataire, text) ; the messages of more of deux days are lus
    (-20, "dahra", "stages", "Bonjour, pouvons-nous accueillir un deuxième stagiaire sur la même offre ?"),
    (-19, "stages", "dahra", "Bonjour, oui : modifiez le nombre de places de l'offre, puis acceptez la demande."),
    (-9, "etudiant24", "enseignant3", "Bonjour, je complète ma candidature cette semaine."),
    (-8, "enseignant3", "etudiant24", "Très bien. Ajoutez un lien vers un projet que vous avez réalisé."),
    (-6, "resp.rsd", "chef.mi", "Les deux jurys de la session anticipée sont prêts à être approuvés."),
    (-6, "chef.mi", "resp.rsd", "C'est fait, vous pouvez publier le planning."),
    (-1, "etudiant34", "resp.rsd", "Bonjour, je n'ai obtenu aucun de mes vœux. Quels sujets sont encore libres ?"),
    (-1, "biblio", "chef.mi", "Deux mémoires de l'an dernier attendent encore leur contrôle, je m'en occupe demain."),
    (0, "stagiaire8", "enseignant4", "Bonjour, mon rapport corrigé sera déposé ce soir."),
]


def remplir():
    if Message.objects.filter(expediteur=u("dahra"), dossier__isnull=True).exists():
        return False
    for ordre, (decalage, expediteur, destinataire, texte) in enumerate(FILS):
        with horloge(jour(decalage), 0 if decalage == 0 else 10, ordre):
            message = services.envoyer_message(u(expediteur), texte, destinataire=u(destinataire))
        if decalage < -2:
            message.remises.update(lu=True)
    # Seules the notifications récentes restent no lues : l'year rejouée en has created of centaines.
    Notification.objects.filter(destinataire__email__endswith=f"@{DOMAINE}",
                                date_creation__lt=timezone.now() - datetime.timedelta(days=7)).update(lu=True)
