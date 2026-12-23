from django.apps import AppConfig


class SuiviConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.suivi"
    label = "suivi"
    verbose_name = "Suivi de projet"

    def ready(self):
        from . import receivers  # noqa: F401  (affectation confirmée → folder of project)
