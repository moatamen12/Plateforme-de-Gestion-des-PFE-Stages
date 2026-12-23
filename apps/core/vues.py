"""Outils communs to the vues : type of profil exigé, exécution d'a action of service."""

from functools import wraps

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError


def profil_requis(classe):
    """the Account must be of this type (Etudiant, teacher…) : request.profil is then renseigné."""

    def decorateur(vue):
        @wraps(vue)
        def enveloppe(request, *args, **kwargs):
            profil = request.user.profil
            if not isinstance(profil, classe):
                raise PermissionDenied
            request.profil = profil
            return vue(request, *args, **kwargs)

        return enveloppe

    return decorateur


def executer(request, action, message_succes):
    """Exécute a action of service ; renvoie True if elle has successful."""
    try:
        action()
    except ValidationError as e:
        for m in e.messages:
            messages.error(request, m)
        return False
    if message_succes:
        messages.success(request, message_succes)
    return True
