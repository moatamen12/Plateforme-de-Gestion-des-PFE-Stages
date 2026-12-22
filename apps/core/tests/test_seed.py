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


def test_seed_soutenances(django_user_model):
    """Chaque rôle a une action à mener, et les scénarios des phases 2 et 3 restent en place."""
    from apps.pfe.models import CampagneAffectation, Candidature
    from apps.soutenances.models import GrilleEvaluation, Jury, ResultatFinal, Soutenance
    from apps.soutenances.taches import taches_soutenances

    call_command("seed_demo", "--force", verbosity=0)
    call_command("seed_demo", "--force", verbosity=0)
    assert Soutenance.objects.count() == 2 and Jury.objects.filter(approuve=False).count() == 1
    assert GrilleEvaluation.objects.filter(validee=True).count() == 2
    assert ResultatFinal.objects.filter(publie=False).count() == 2
    for local in ("chef.mi", "incubateur", "etudiant14", "etudiant18"):
        user = django_user_model.objects.get(email=f"{local}@pfe.local")
        assert taches_soutenances(user), local
    assert Candidature.objects.filter(binome__membres__etudiant__email="etudiant1@pfe.local", statut="DEPOSEE").exists()
    assert CampagneAffectation.objects.get(type="CLASSIQUE").etat == "OUVERTE"
