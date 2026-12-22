"""
Vérifie la connexion à Gemini :

    python manage.py tester_ia

Une requête courte est envoyée à chaque modèle de GEMINI_MODELES. La clé n'est jamais affichée.
"""

from django.core.management.base import BaseCommand, CommandError

from apps.ia.fournisseurs import gemini_configure
from apps.ia.services import tester_fournisseur


class Command(BaseCommand):
    help = "Teste la clé Gemini et chaque modèle configuré."

    def handle(self, *args, **options):
        resultats = tester_fournisseur()
        for r in resultats:
            style = self.style.SUCCESS if r["reussi"] else self.style.ERROR
            self.stdout.write(style(f"{r['modele'] or 'Gemini'} : {r['message']}")
                              + (f" ({r['duree_ms']} ms)" if r["reussi"] else ""))
            if r["detail"]:
                self.stdout.write(f"    {r['detail']}")
        if not any(r["reussi"] for r in resultats):
            raise CommandError("L'assistant fonctionne, mais avec ses règles locales seulement."
                               if gemini_configure() else "L'assistant répond avec ses règles locales.")
