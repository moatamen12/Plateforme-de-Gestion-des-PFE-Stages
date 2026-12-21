from django.conf import settings

from .navigation import menu_pour


def plateforme(request):
    """Variables disponibles dans tous les templates."""
    return {
        "PLATEFORME_NOM": settings.PLATEFORME_NOM,
        "PLATEFORME_ETABLISSEMENT": settings.PLATEFORME_ETABLISSEMENT,
        "menu": menu_pour(getattr(request, "user", None)),
    }
