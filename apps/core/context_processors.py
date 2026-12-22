from django.conf import settings
from django.utils.functional import SimpleLazyObject
from django.utils.translation import gettext
from django.utils.translation import gettext_noop as _

from .navigation import menu_pour


def _annee_universitaire():
    from .models import ParametrePlateforme

    return ParametrePlateforme.lire("annee_universitaire")


# Comptes créés par `seed_demo` (affichés sur la page de connexion si DEBUG=True)
COMPTES_DEMO = [
    ("admin@pfe.local", _("Administrateur")),
    ("chef.mi@pfe.local", _("Chef de département")),
    ("resp.isi@pfe.local", _("Responsable de filière")),
    ("enseignant1@pfe.local", _("Enseignant")),
    ("etudiant1@pfe.local", _("Étudiant")),
    ("stages@pfe.local", _("Responsable des stages")),
]


def plateforme(request):
    """Variables disponibles dans tous les templates."""
    return {
        "PLATEFORME_NOM": settings.PLATEFORME_NOM,
        "PLATEFORME_ETABLISSEMENT": gettext(settings.PLATEFORME_ETABLISSEMENT),
        # Requête faite seulement si un template l'affiche
        "ANNEE_UNIVERSITAIRE": SimpleLazyObject(_annee_universitaire),
        # Aide à la démonstration (comptes de test sur la page de connexion), jamais en production
        "MODE_DEMO": settings.DEBUG,
        "comptes_demo": [(e, gettext(l)) for e, l in COMPTES_DEMO] if settings.DEBUG else [],
        "menu": menu_pour(getattr(request, "user", None)),
    }


# Extraction makemessages du nom de l'établissement (settings.PLATEFORME_ETABLISSEMENT)
_ETAB = _("Faculté des Sciences Exactes et de l'Informatique — UMAB")
