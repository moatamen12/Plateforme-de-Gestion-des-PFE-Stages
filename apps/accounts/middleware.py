"""
Déconnecte un compte dès que quelque chose y change : rôle, profil, email, droits techniques…

À la première page après la connexion, la session garde une empreinte du compte. Elle est recalculée à
chaque requête : si elle diffère, la session est fermée. La comparaison porte sur la base elle-même, donc
la fiche utilisateur, l'import CSV, /admin/ et un rôle arrivé à sa date de fin sont tous pris en compte.
"""

import hashlib

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import SESSION_KEY, logout
from django.http import JsonResponse
from django.shortcuts import redirect
from django.utils.translation import gettext as _

from . import rbac

CLE_EMPREINTE = "empreinte_compte"
# last_login change à chaque connexion ; Django ferme déjà les autres sessions quand le mot de passe change.
CHAMPS_IGNORES = {"last_login", "password"}
# Pages utiles sans être connecté (connexion, lien d'activation, mot de passe oublié, langue).
PAGES_LIBRES = ("/comptes/", "/i18n/")


def empreinte(user):
    """Résumé du compte : tous les champs de son profil et ses rôles actifs aujourd'hui."""
    profil = user.profil or user
    champs = [f"{f.attname}={getattr(profil, f.attname)}" for f in profil._meta.concrete_fields
              if f.name not in CHAMPS_IGNORES]
    roles = sorted({f"{d.role}|{d.portee}|{d.departement_id}|{d.filiere_id}" for d in rbac._droits(user)})
    return hashlib.sha256("\n".join([*champs, *roles]).encode()).hexdigest()


class DeconnexionSiCompteModifie:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if SESSION_KEY not in request.session:
            return self.get_response(request)
        if request.user.is_authenticated:
            actuelle, connue = empreinte(request.user), request.session.get(CLE_EMPREINTE)
            if connue is None:
                request.session[CLE_EMPREINTE] = actuelle
            if connue in (None, actuelle):
                return self.get_response(request)

        # Compte modifié, désactivé, ou mot de passe changé ailleurs
        logout(request)
        if request.path.startswith(PAGES_LIBRES):
            return self.get_response(request)
        texte = _("Votre compte a été modifié : vous avez été déconnecté. Connectez-vous à nouveau.")
        messages.warning(request, texte)
        if "text/html" not in request.headers.get("Accept", "text/html"):  # appel fetch() d'une page ouverte
            return JsonResponse({"erreur": texte}, status=401)
        return redirect(settings.LOGIN_URL)
