from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _parametres_par_defaut(sender, **kwargs):
    from .models import creer_parametres_par_defaut

    creer_parametres_par_defaut()


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.core"
    label = "core"
    verbose_name = "Socle commun"

    def ready(self):
        from . import signals  # noqa: F401  (connexion / déconnexion → audit)

        post_migrate.connect(_parametres_par_defaut, sender=self)
