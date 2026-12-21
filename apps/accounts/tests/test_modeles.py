import datetime

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError

from apps.accounts.models import AttributionRole, Etudiant, PorteeRole, Role, TypeRole, Utilisateur

from .factories import MOT_DE_PASSE, EtudiantFactory

pytestmark = pytest.mark.django_db


def test_creation_etudiant_cree_les_deux_lignes(isi):
    e = Etudiant.objects.create_user("Lina@Test.local", "x", nom_complet="Lina Haddad", filiere=isi)
    base = Utilisateur.objects.get(pk=e.pk)
    assert base.type_utilisateur == "ETUDIANT"
    assert base.email == "lina@test.local"
    assert base.profil == e
    assert base.get_full_name() == "Lina Haddad"


def test_s_authentifier(etudiant):
    assert etudiant.s_authentifier(MOT_DE_PASSE)
    assert not etudiant.s_authentifier("mauvais")
    etudiant.is_active = False
    assert not etudiant.s_authentifier(MOT_DE_PASSE)


def test_matricule_vide_devient_null(isi):
    a = EtudiantFactory(filiere=isi, matricule="")
    b = EtudiantFactory(filiere=isi, matricule="")
    assert a.matricule is None and b.matricule is None


def test_superutilisateur_sans_profil(db):
    su = Utilisateur.objects.create_superuser("root@test.local", "x")
    assert su.is_staff and su.is_superuser
    assert su.profil is None


def test_les_13_roles_sont_crees_apres_migrate(db):
    assert set(Role.objects.values_list("code", flat=True)) == set(TypeRole.values)
    admin = Role.objects.get(code="ADMINISTRATEUR")
    assert admin.permissions.filter(code="comptes.gerer").exists()


@pytest.mark.parametrize("portee, avec_dep, avec_fil", [
    (PorteeRole.FACULTE, True, False),
    (PorteeRole.DEPARTEMENT, False, False),
    (PorteeRole.DEPARTEMENT, True, True),
    (PorteeRole.FILIERE, True, False),
])
def test_portee_incoherente_refusee(etudiant, mi, isi, portee, avec_dep, avec_fil):
    a = AttributionRole(
        utilisateur=etudiant, role=Role.objects.get(code="ETUDIANT"), portee=portee,
        departement=mi if avec_dep else None, filiere=isi if avec_fil else None,
    )
    with pytest.raises(ValidationError):
        a.full_clean()
    with pytest.raises(IntegrityError):
        a.save()


def test_est_active(etudiant):
    aujourd_hui = datetime.date(2026, 12, 22)
    a = AttributionRole(utilisateur=etudiant, role=Role.objects.get(code="ETUDIANT"),
                        portee=PorteeRole.FACULTE, date_debut=datetime.date(2026, 9, 1),
                        date_fin=datetime.date(2026, 12, 21))
    assert not a.est_active(aujourd_hui)
    a.date_fin = None
    assert a.est_active(aujourd_hui)
