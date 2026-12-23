"""
task quotidienne of suivi of project :

    python manage.py suivi_quotidien

  • passe the folders en delay (échéance dépassée, inactivité) at status EN_RETARD,
    and the rétablit quand the delay is rattrapé ;
  • rappelle to the binômes the échéances à J-3 and J-1 ;
  • alerte l'encadrant quand l'assistant estime a risk of delay élevé.

À planifier a fois by day (cron sous Linux, Planificateur of tasks sous Windows).
"""

from django.core.management.base import BaseCommand

from apps.ia.services import alerter_risques
from apps.suivi.services import suivi_quotidien


class Command(BaseCommand):
    help = "Détection des retards, rappels d'échéance et alertes de risque (à lancer chaque jour)."

    def handle(self, *args, **options):
        resume = suivi_quotidien()
        resume["alertes_ia"] = alerter_risques()
        self.stdout.write(self.style.SUCCESS(
            " · ".join(f"{cle.replace('_', ' ')} : {valeur}" for cle, valeur in resume.items())))
