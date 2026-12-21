"""
Protection des vues par permission RBAC.

    @permission_requise("sujet.publier")
    def ma_vue(request): ...

    class MaVue(PermissionRequiseMixin, ListView):
        permissions_requises = ("comptes.gerer", "profils.gerer")   # l'une OU l'autre

Non connecté → redirection vers la connexion ; connecté sans droit → 403.
La portée fine (tel département, telle filière) se vérifie dans la vue avec
request.user.a_droit(code, cible).
"""

from functools import wraps

from django.contrib.auth.mixins import AccessMixin
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied

from .rbac import a_un_droit


def permission_requise(*codes):
    def decorateur(vue):
        @wraps(vue)
        def enveloppe(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if not a_un_droit(request.user, codes):
                raise PermissionDenied
            return vue(request, *args, **kwargs)

        return enveloppe

    return decorateur


class PermissionRequiseMixin(AccessMixin):
    permissions_requises: tuple = ()

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not a_un_droit(request.user, self.permissions_requises):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)
