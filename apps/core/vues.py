"""Outils communs aux vues : type de profil exigé, exécution d'une action de service."""

from functools import wraps

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError


def profil_requis(classe):
    """Le compte doit être de ce type (Etudiant, Enseignant…) : request.profil est alors renseigné."""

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
    """Exécute une action de service ; renvoie True si elle a réussi."""
    try:
        action()
    except ValidationError as e:
        for m in e.messages:
            messages.error(request, m)
        return False
    if message_succes:
        messages.success(request, message_succes)
    return True
