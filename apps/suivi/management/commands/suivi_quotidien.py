"""
Tâche quotidienne du suivi de projet :

    python manage.py suivi_quotidien

  • passe les dossiers en retard (échéance dépassée, inactivité) au statut EN_RETARD,
    et les rétablit quand le retard est rattrapé ;
  • rappelle aux binômes les échéances à J-3 et J-1 ;
  • alerte l'encadrant quand l'assistant estime un risque de retard élevé.

À planifier une fois par jour (cron sous Linux, Planificateur de tâches sous Windows).
"""

from django.core.management.base import BaseCommand

from apps.suivi.services import suivi_quotidien


class Command(BaseCommand):
    help = "Détection des retards, rappels d'échéance et alertes de risque (à lancer chaque jour)."

    def handle(self, *args, **options):
        resume = suivi_quotidien()
        try:
            from apps.ia.services import alerter_risques

            resume["alertes_ia"] = alerter_risques()
        except ImportError:
            pass
        self.stdout.write(self.style.SUCCESS(
            " · ".join(f"{cle.replace('_', ' ')} : {valeur}" for cle, valeur in resume.items())))
