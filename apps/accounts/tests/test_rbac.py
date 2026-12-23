import datetime

import pytest
from django.utils import timezone

from apps.accounts import rbac
from apps.accounts.models import PorteeRole, Utilisateur

from .factories import EnseignantFactory, donner_role

pytestmark = pytest.mark.django_db


def _recharger(user):
    return Utilisateur.objects.get(pk=user.pk)  # new instance = cache RBAC empty


def test_portee_departement_couvre_ses_filieres_seulement(chef_mi, mi, pc, isi, phy):
    assert chef_mi.a_droit("profils.gerer")
    assert chef_mi.a_droit("profils.gerer", mi)
    assert chef_mi.a_droit("profils.gerer", isi)
    assert not chef_mi.a_droit("profils.gerer", pc)
    assert not chef_mi.a_droit("profils.gerer", phy)
    assert not chef_mi.a_droit("profils.gerer", rbac.FACULTE)
    assert not chef_mi.a_droit("comptes.gerer")


def test_portee_filiere(mi, isi):
    resp = EnseignantFactory(departement=mi)
    donner_role(resp, "CHEF_DEPARTEMENT", PorteeRole.FILIERE, isi)  # portée volontairement étroite
    assert resp.a_droit("profils.gerer", isi)
    assert not resp.a_droit("profils.gerer", mi)
    assert list(rbac.filieres_couvertes(resp, "profils.gerer")) == [isi]
    assert not rbac.departements_couverts(resp, "profils.gerer").exists()


def test_portee_faculte_couvre_tout(admin_plateforme, mi, phy):
    assert admin_plateforme.a_droit("comptes.gerer", rbac.FACULTE)
    assert admin_plateforme.a_droit("profils.gerer", phy)
    assert rbac.filieres_couvertes(admin_plateforme, "profils.gerer").count() == 1


def test_attribution_expiree_ou_future_ignoree(mi):
    hier = timezone.localdate() - datetime.timedelta(days=1)
    ens = EnseignantFactory(departement=mi)
    donner_role(ens, "ADMINISTRATEUR", date_debut=hier - datetime.timedelta(days=30), date_fin=hier)
    donner_role(ens, "DOYEN", date_debut=timezone.localdate() + datetime.timedelta(days=5))
    assert not ens.a_droit("comptes.gerer")
    assert not ens.a_droit("audit.consulter")
    assert ens.a_role("ENSEIGNANT") is False  # not of role of database via the factory


def test_compte_inactif_na_aucun_droit(admin_plateforme):
    admin_plateforme.is_active = False
    admin_plateforme.save()
    assert not _recharger(admin_plateforme).a_droit("comptes.gerer")


def test_superutilisateur_a_tous_les_droits(db):
    su = Utilisateur.objects.create_superuser("su@test.local", "x")
    assert su.a_droit("nimporte.quoi", rbac.FACULTE)


def test_roles_actifs(chef_mi):
    assert list(chef_mi.roles_actifs().values_list("code", flat=True)) == ["CHEF_DEPARTEMENT"]
    assert chef_mi.a_role("CHEF_DEPARTEMENT", "DOYEN")
