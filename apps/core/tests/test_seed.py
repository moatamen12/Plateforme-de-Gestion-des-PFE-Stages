"""La commande seed_demo construit tout le scénario de démonstration, et reste relançable."""

import pytest
from django.core.management import call_command

pytestmark = pytest.mark.django_db


def test_seed_demo_complet_et_idempotent():
    from apps.stages.models import AttestationStage, ConventionStage, DemandeStage, StatutAttestation

    call_command("seed_demo", "--force", verbosity=0)
    nb = DemandeStage.objects.count()
    assert nb == 4
    assert ConventionStage.objects.filter(etat="EN_ATTENTE").count() == 1
    assert AttestationStage.objects.filter(statut=StatutAttestation.EN_ATTENTE_DOYEN).count() == 1
    call_command("seed_demo", "--force", verbosity=0)  # relance sans doublon
    assert DemandeStage.objects.count() == nb
