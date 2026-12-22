import datetime

import pytest
from django.utils import timezone

from apps.accounts.models import PorteeRole, RepresentantIncubateur
from apps.accounts.services import attribuer_role_de_base
from apps.accounts.tests.factories import MOT_DE_PASSE, EnseignantFactory, EtudiantFactory, donner_role
from apps.pfe import services
from apps.pfe.models import CampagneAffectation, StatutSujet, SujetPFE, TypeSujet


@pytest.fixture
def campagne(db):
    aujourd_hui = timezone.localdate()
    return CampagneAffectation.objects.create(
        annee_universitaire="2026-2027", type=TypeSujet.STARTUP, capacite_max_sujet=2,
        date_ouverture=aujourd_hui - datetime.timedelta(days=5), date_cloture=aujourd_hui + datetime.timedelta(days=20),
    )


def _avec_role(user):
    attribuer_role_de_base(user)
    return user


@pytest.fixture
def ens1(mi):
    return _avec_role(EnseignantFactory(departement=mi, nom_complet="Yacine Larbi", charge_max=4))


@pytest.fixture
def ens2(mi):
    return _avec_role(EnseignantFactory(departement=mi, nom_complet="Amina Cherifi"))


@pytest.fixture
def ens3(mi):
    return _avec_role(EnseignantFactory(departement=mi, nom_complet="Rachid Hamidi"))


@pytest.fixture
def lina(isi):
    return _avec_role(EtudiantFactory(filiere=isi, nom_complet="Lina Haddad", moyenne=15))


@pytest.fixture
def omar(isi):
    return _avec_role(EtudiantFactory(filiere=isi, nom_complet="Omar Saidi", moyenne=14))


@pytest.fixture
def meriem(isi):
    return _avec_role(EtudiantFactory(filiere=isi, nom_complet="Meriem Kaci", moyenne=13))


@pytest.fixture
def incubateur(db):
    rep = RepresentantIncubateur.objects.create_user("incub@test.local", MOT_DE_PASSE, nom_complet="Sofiane Rahmani")
    return _avec_role(rep)


@pytest.fixture
def resp_isi(mi, isi):
    resp = EnseignantFactory(departement=mi, nom_complet="Samira Bouzid")
    donner_role(resp, "RESPONSABLE_FILIERE", PorteeRole.FILIERE, isi)
    return resp


@pytest.fixture
def binome_lina(campagne, lina):
    return services.creer_binome(lina, campagne)


@pytest.fixture
def sujet_publie(campagne, ens1, isi):
    return SujetPFE.objects.create(
        titre="Plateforme de covoiturage étudiant", description="Application mobile…", type=TypeSujet.STARTUP,
        capacite_max=1, statut=StatutSujet.PUBLIE, annee_universitaire="2026-2027",
        enseignant=ens1, filiere=isi, campagne=campagne,
    )


IDEE = {"titre_idee": "AgriSense", "description": "Capteurs IoT pour l'irrigation.",
        "objectifs": "Réduire la consommation d'eau.", "technologies": "IoT, Django"}
