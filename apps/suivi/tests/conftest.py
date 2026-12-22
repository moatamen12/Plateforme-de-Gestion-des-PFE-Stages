import pytest

from apps.accounts.models import Service
from apps.accounts.tests.factories import AgentFactory, donner_role
from apps.pfe import services as pfe
from apps.pfe.tests.conftest import (  # noqa: F401  (fixtures partagées du circuit PFE)
    binome_lina,
    campagne,
    ens1,
    ens2,
    lina,
    meriem,
    omar,
    resp_isi,
    sujet_publie,
)


@pytest.fixture
def dossier(binome_lina, lina, omar, sujet_publie, ens1):
    """Binôme Lina + Omar affecté au sujet d'ens1 : le dossier s'ouvre à l'acceptation."""
    pfe.repondre_invitation(pfe.inviter(binome_lina, lina, omar), omar, True)
    candidature = pfe.postuler(binome_lina, sujet_publie, "Motivation suffisamment détaillée pour le test.", lina)
    pfe.accepter(candidature, ens1)
    return binome_lina.affectations.get().dossier


@pytest.fixture
def biblio(db):
    agent = AgentFactory(service=Service.BIBLIOTHEQUE, nom_complet="Fatima Zerrouki")
    donner_role(agent, "RESPONSABLE_BIBLIOTHEQUE")
    return agent
