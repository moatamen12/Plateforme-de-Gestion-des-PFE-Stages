"""
Protection of vues by permission RBAC.

    @permission_requise("topic.publier")
    def ma_vue(request): ...

    class MaVue(PermissionRequiseMixin, ListView):
        permissions_requises = ("accounts.gerer", "profils.gerer")   # l'a or l'other

no connecté → redirection vers the connexion ; connecté without droit → 403.
the portée fine (tel department, telle program) themselves checks in the vue with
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
