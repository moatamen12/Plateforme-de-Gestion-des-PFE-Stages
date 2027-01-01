"""
Cherche les comptes dont les rôles ne respectent pas ROLES_PAR_TYPE (ex. un étudiant administrateur).

    python manage.py verifier_roles               liste seulement
    python manage.py verifier_roles --corriger    retire les rôles interdits

Le dernier administrateur n'est jamais retiré, et un choix entre deux rôles permis reste à faire à la main.
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.accounts.models import AttributionRole, Role, TypeRole, TypeUtilisateur, Utilisateur
from apps.core.audit import journaliser
from apps.core.textes import en_francais

ADMIN = TypeRole.ADMINISTRATEUR


class Command(BaseCommand):
    help = "Liste (ou retire avec --corriger) les rôles qu'un compte ne devrait pas avoir."

    def add_arguments(self, parser):
        parser.add_argument("--corriger", action="store_true", help="Retire les rôles interdits.")

    @transaction.atomic
    def handle(self, *args, corriger=False, **options):
        Role.objects.select_for_update().get(code=ADMIN)  # même verrou que la page des rôles
        self.corriger, self.retires, self.a_la_main, self.codes_retires = corriger, 0, 0, set()
        comptes = Utilisateur.objects.filter(
            pk__in=AttributionRole.objects.non_terminees().values("utilisateur_id")) | Utilisateur.objects.filter(
            is_superuser=True)
        for compte in comptes.order_by("nom_complet"):
            self._verifier(compte)
        if not (self.retires or self.a_la_main):
            self.stdout.write(self.style.SUCCESS("Tous les comptes respectent les règles."))
            return
        self._roles_sans_titulaire()
        fait = "retiré(s)" if corriger else "à retirer (relancez avec --corriger)"
        self.stdout.write(f"{self.retires} rôle(s) {fait}, {self.a_la_main} cas à régler à la main.")

    def _verifier(self, compte):
        permis = compte.roles_permis()
        roles = list(compte.attributions.non_terminees().select_related("role", "departement", "filiere"))
        interdits = [a for a in roles if a.role.code not in permis]
        restants = {a.role.code for a in roles} - {a.role.code for a in interdits}
        if compte.type_utilisateur != TypeUtilisateur.ENSEIGNANT and len(restants) > 1:
            if ADMIN in restants:  # un administrateur n'a que ce rôle
                interdits += [a for a in roles if a.role.code in restants - {ADMIN}]
            else:
                self._manuel(compte, f"plusieurs rôles ({', '.join(sorted(restants))}) : gardez-en un seul")
        if compte.is_superuser and ADMIN not in permis:
            self._manuel(compte, "accès superutilisateur : décochez-le dans /admin/")
        for attribution in interdits:
            libelle = en_francais(attribution.__str__)
            if attribution.role.code == ADMIN and not self._autre_administrateur(compte):
                self._manuel(compte, "dernier administrateur : créez d'abord un compte administrateur")
                continue
            self.retires += 1
            self.codes_retires.add(attribution.role.code)
            self.stdout.write(f"- {compte.email} : {libelle}")
            if self.corriger:
                attribution.terminer()
                journaliser(None, "ROLE_RETIRE", compte.email, libelle)

    def _manuel(self, compte, texte):
        self.a_la_main += 1
        self.stdout.write(self.style.WARNING(f"! {compte.email} : {texte}"))

    def _roles_sans_titulaire(self):
        """Prévient quand un rôle retiré n'est plus tenu par aucun compte en règle."""
        for code in sorted(self.codes_retires):
            tenants = AttributionRole.objects.actives().filter(role__code=code, utilisateur__is_active=True)
            if not any(code in a.utilisateur.roles_permis() for a in tenants.select_related("utilisateur")):
                self.stdout.write(self.style.WARNING(
                    f"! Plus personne n'a le rôle « {TypeRole(code).label} » : donnez-le à un compte autorisé."))

    def _autre_administrateur(self, compte):
        """Un autre compte actif, lui-même en règle, est-il administrateur ?"""
        admins = AttributionRole.objects.actives().filter(role__code=ADMIN).values("utilisateur_id")
        autres = Utilisateur.objects.filter(is_active=True).exclude(pk=compte.pk)
        return any(ADMIN in u.roles_permis()
                   for u in autres.filter(is_superuser=True) | autres.filter(pk__in=admins))
