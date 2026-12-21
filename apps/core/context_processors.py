from django.conf import settings
from django.utils.translation import gettext
from django.utils.translation import gettext_noop as _

from .navigation import menu_pour


def plateforme(request):
    """Variables disponibles dans tous les templates."""
    return {
        "PLATEFORME_NOM": settings.PLATEFORME_NOM,
        "PLATEFORME_ETABLISSEMENT": gettext(settings.PLATEFORME_ETABLISSEMENT),
        "menu": menu_pour(getattr(request, "user", None)),
    }


# Extraction makemessages du nom de l'établissement (settings.PLATEFORME_ETABLISSEMENT)
_ETAB = _("Faculté des Sciences Exactes et de l'Informatique — UMAB")
