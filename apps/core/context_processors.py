from django.conf import settings
from django.utils.functional import SimpleLazyObject
from django.utils.translation import gettext
from django.utils.translation import gettext_noop as _

from .navigation import menu_pour, page_active


def _annee_universitaire():
    from .models import ParametrePlateforme

    return ParametrePlateforme.lire("annee_universitaire")


# accounts created by `seed_demo` (affichés on the page of connexion if DEBUG=True)
COMPTES_DEMO = [
    ("admin@pfe.local", _("Administrateur")),
    ("chef.mi@pfe.local", _("Chef de département")),
    ("resp.isi@pfe.local", _("Responsable de filière")),
    ("enseignant1@pfe.local", _("Enseignant")),
    ("etudiant1@pfe.local", _("Étudiant")),
    ("etudiant5@pfe.local", _("Étudiant (PFE classique)")),
    ("etudiant14@pfe.local", _("Étudiant (soutenance)")),
    ("etudiant20@pfe.local", _("Étudiant (projet en cours)")),
    ("incubateur@pfe.local", _("Responsable de l'incubateur")),
    ("vicedoyen@pfe.local", _("Vice-doyen chargé de la pédagogie")),
    ("stages@pfe.local", _("Responsable des stages")),
    ("dahra@pfe.local", _("Entreprise d'accueil")),
    ("biblio@pfe.local", _("Responsable de la bibliothèque")),
]


def _non_lues(user):
    return user.notifications.non_lues().count() if user.is_authenticated else 0


def _messages_non_lus(user):
    if not user.is_authenticated:
        return 0
    from apps.suivi.services import nb_messages_non_lus

    return nb_messages_non_lus(user)


def plateforme(request):
    """Variables disponibles in all the templates."""
    menu = menu_pour(getattr(request, "user", None))
    return {
        "PLATEFORME_NOM": settings.PLATEFORME_NOM,
        "PLATEFORME_ETABLISSEMENT": gettext(settings.PLATEFORME_ETABLISSEMENT),
        # Request faite only if a template l'displays
        "ANNEE_UNIVERSITAIRE": SimpleLazyObject(_annee_universitaire),
        # Aide à the démonstration (accounts of test on the page of connexion), never en production
        "MODE_DEMO": settings.DEBUG,
        "comptes_demo": [(e, gettext(l)) for e, l in COMPTES_DEMO] if settings.DEBUG else [],
        "menu": menu,
        "PAGE_ACTIVE": SimpleLazyObject(lambda: page_active(menu, request.path)),
        "NB_NOTIFICATIONS": SimpleLazyObject(lambda: _non_lues(request.user)) if hasattr(request, "user") else 0,
        "NB_MESSAGES": SimpleLazyObject(lambda: _messages_non_lus(request.user)) if hasattr(request, "user") else 0,
    }


# Extraction makemessages of name of l'établissement (settings.PLATEFORME_ETABLISSEMENT)
_ETAB = _("Faculté des Sciences Exactes et de l'Informatique — UMAB")
