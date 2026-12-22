import pytest
from django.utils import translation

from apps.accounts.models import PorteeRole
from apps.accounts.tests.factories import (
    AgentFactory,
    DepartementFactory,
    EnseignantFactory,
    EtudiantFactory,
    FiliereFactory,
    donner_role,
)


@pytest.fixture(autouse=True)
def langue_par_defaut():
    """Une page demandée en arabe laisse l'arabe actif dans le processus : chaque test repart en français."""
    translation.activate("fr")
    yield
    translation.activate("fr")


@pytest.fixture
def mi(db):
    return DepartementFactory(code="MI", nom="Mathématiques et Informatique")


@pytest.fixture
def pc(db):
    return DepartementFactory(code="PC", nom="Physique et Chimie")


@pytest.fixture
def isi(mi):
    return FiliereFactory(code="M2-ISI", departement=mi)


@pytest.fixture
def phy(pc):
    return FiliereFactory(code="M2-PHY", departement=pc)


@pytest.fixture
def admin_plateforme(db):
    agent = AgentFactory(email="admin@test.local")
    donner_role(agent, "ADMINISTRATEUR")
    return agent


@pytest.fixture
def chef_mi(mi):
    chef = EnseignantFactory(email="chef@test.local", departement=mi)
    donner_role(chef, "CHEF_DEPARTEMENT", PorteeRole.DEPARTEMENT, mi)
    return chef


@pytest.fixture
def etudiant(isi):
    return EtudiantFactory(email="etudiant@test.local", filiere=isi)
