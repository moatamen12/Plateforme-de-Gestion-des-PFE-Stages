from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from .audit import journaliser


def _ip(request):
    return request.META.get("REMOTE_ADDR", "") if request else ""


@receiver(user_logged_in)
def connexion(sender, request, user, **kwargs):
    journaliser(user, "CONNEXION", cible=user.email, details=f"ip={_ip(request)}")


@receiver(user_logged_out)
def deconnexion(sender, request, user, **kwargs):
    if user is not None:
        journaliser(user, "DECONNEXION", cible=user.email)


@receiver(user_login_failed)
def echec_connexion(sender, credentials, request=None, **kwargs):
    # Ne jamais journaliser le mot de passe : seulement l'identifiant saisi.
    journaliser(None, "ECHEC_CONNEXION", cible=credentials.get("username", ""),
                details=f"ip={_ip(request)}")
