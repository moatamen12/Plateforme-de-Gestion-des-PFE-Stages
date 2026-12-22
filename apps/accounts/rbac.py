"""
Contrôle d'accès par rôles (RBAC) avec portée.

Une AttributionRole active donne les permissions de son rôle sur sa portée :
  • FACULTE      → toute la faculté
  • DEPARTEMENT  → ce département et toutes ses filières
  • FILIERE      → cette filière uniquement

`cible` (paramètre de a_droit) précise sur quoi porte l'action :
  • None         → peu importe la portée (le droit existe quelque part)
  • "FACULTE"    → action faculté entière (seule une portée FACULTE convient)
  • Departement  → action sur ce département
  • Filiere      → action sur cette filière
"""

from dataclasses import dataclass

from django.db import transaction

from .catalogue import PERMISSIONS, ROLES_PAR_DEFAUT
from .models import AttributionRole, Departement, Filiere, PorteeRole, Role, TypeRole

FACULTE = "FACULTE"


@dataclass(frozen=True)
class _Droits:
    role: str
    portee: str
    departement_id: int | None
    filiere_id: int | None
    permissions: frozenset


def attributions_actives(user, date=None):
    return AttributionRole.objects.actives(date).filter(utilisateur=user)


def _droits(user):
    """Attributions actives de l'utilisateur, chargées une fois par instance (= par requête)."""
    if not getattr(user, "is_authenticated", False) or not user.is_active:
        return []
    cache = getattr(user, "_rbac_cache", None)
    if cache is None:
        qs = attributions_actives(user).select_related("role").prefetch_related("role__permissions")
        cache = [
            _Droits(
                role=a.role.code,
                portee=a.portee,
                departement_id=a.departement_id,
                filiere_id=a.filiere_id,
                permissions=frozenset(p.code for p in a.role.permissions.all()),
            )
            for a in qs
        ]
        user._rbac_cache = cache
    return cache


def vider_cache(user):
    user.__dict__.pop("_rbac_cache", None)


def codes_roles_actifs(user):
    return {d.role for d in _droits(user)}


def _couvre(droit, cible):
    if cible is None or droit.portee == PorteeRole.FACULTE:
        return True
    if cible == FACULTE:
        return False
    if isinstance(cible, Departement):
        return droit.portee == PorteeRole.DEPARTEMENT and droit.departement_id == cible.pk
    if isinstance(cible, Filiere):
        if droit.portee == PorteeRole.FILIERE:
            return droit.filiere_id == cible.pk
        return droit.departement_id == cible.departement_id
    raise TypeError(f"Cible RBAC non prise en charge : {cible!r}")


def a_droit(user, code_permission, cible=None):
    if getattr(user, "is_superuser", False) and user.is_active:
        return True
    return any(code_permission in d.permissions and _couvre(d, cible) for d in _droits(user))


def a_un_droit(user, codes, cible=None):
    return any(a_droit(user, code, cible) for code in codes)


def departements_couverts(user, code_permission):
    """Départements sur lesquels l'utilisateur détient la permission."""
    droits = [d for d in _droits(user) if code_permission in d.permissions]
    if getattr(user, "is_superuser", False) or any(d.portee == PorteeRole.FACULTE for d in droits):
        return Departement.objects.all()
    ids = {d.departement_id for d in droits if d.portee == PorteeRole.DEPARTEMENT}
    return Departement.objects.filter(pk__in=ids)


def filieres_couvertes(user, code_permission):
    """Filières sur lesquelles l'utilisateur détient la permission."""
    droits = [d for d in _droits(user) if code_permission in d.permissions]
    if getattr(user, "is_superuser", False) or any(d.portee == PorteeRole.FACULTE for d in droits):
        return Filiere.objects.all()
    dep_ids = {d.departement_id for d in droits if d.portee == PorteeRole.DEPARTEMENT}
    fil_ids = {d.filiere_id for d in droits if d.portee == PorteeRole.FILIERE}
    return Filiere.objects.filter(departement_id__in=dep_ids) | Filiere.objects.filter(pk__in=fil_ids)


@transaction.atomic
def synchroniser_rbac():
    """Crée les 13 rôles et les permissions manquantes du catalogue (idempotent)."""
    for code, libelle in TypeRole.choices:
        Role.objects.get_or_create(code=code, defaults={"libelle": libelle})

    from .models import Permission

    roles = {r.code: r for r in Role.objects.all()}
    for code, description in PERMISSIONS.items():
        permission, creee = Permission.objects.get_or_create(
            code=code, defaults={"description": description}
        )
        if creee:
            for code_role in ROLES_PAR_DEFAUT.get(code, []):
                roles[code_role].permissions.add(permission)



def utilisateurs_avec_role(*codes_roles):
    """Utilisateurs actifs détenant l'un de ces rôles (ex. destinataires « responsable des stages »)."""
    from .models import Utilisateur

    ids = (AttributionRole.objects.actives().filter(role__code__in=codes_roles, utilisateur__is_active=True)
           .values_list("utilisateur_id", flat=True))
    return list(Utilisateur.objects.filter(pk__in=list(ids)))


def utilisateurs_avec_droit(code_permission, cible=None):
    """Utilisateurs actifs détenant la permission sur la cible (destinataires de notifications)."""
    from .models import Utilisateur

    attributions = (
        AttributionRole.objects.actives()
        .filter(role__permissions__code=code_permission, utilisateur__is_active=True)
        .select_related("utilisateur")
    )
    ids = set()
    for a in attributions:
        droit = _Droits("", a.portee, a.departement_id, a.filiere_id, frozenset())
        if _couvre(droit, cible):
            ids.add(a.utilisateur_id)
    return list(Utilisateur.objects.filter(pk__in=ids))
