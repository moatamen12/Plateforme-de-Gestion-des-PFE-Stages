from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _synchroniser_rbac(sender, **kwargs):
    from .rbac import synchroniser_rbac

    synchroniser_rbac()


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.accounts"
    label = "accounts"
    verbose_name = "Comptes et habilitations"

    def ready(self):
        # Après chaque migrate : 13 rôles + permissions du catalogue.
        post_migrate.connect(_synchroniser_rbac, sender=self)
