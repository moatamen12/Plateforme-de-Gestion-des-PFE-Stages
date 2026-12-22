import datetime

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.accounts.tests.factories import EtudiantFactory
from apps.notifications.models import Notification
from apps.pfe import services
from apps.pfe.models import StatutInvitation

from .conftest import IDEE

pytestmark = pytest.mark.django_db


def test_invitation_acceptee_complete_le_binome(binome_lina, lina, omar):
    invitation = services.inviter(binome_lina, lina, omar)
    assert Notification.objects.filter(destinataire=omar).exists()
    services.repondre_invitation(invitation, omar, accepter=True)
    assert {e.pk for e in binome_lina.etudiants} == {lina.pk, omar.pk}
    invitation.refresh_from_db()
    assert invitation.statut == StatutInvitation.ACCEPTEE


def test_un_etudiant_par_binome_et_par_campagne(binome_lina, campagne, lina):
    with pytest.raises(ValidationError):
        services.creer_binome(lina, campagne)


def test_invitation_refusee_hors_filiere(binome_lina, lina, phy):
    autre = EtudiantFactory(filiere=phy)
    with pytest.raises(ValidationError, match="même filière"):
        services.inviter(binome_lina, lina, autre)


def test_binome_limite_a_deux(binome_lina, lina, omar, meriem):
    services.repondre_invitation(services.inviter(binome_lina, lina, omar), omar, True)
    with pytest.raises(ValidationError, match="complet"):
        services.inviter(binome_lina, lina, meriem)


def test_composition_verrouillee_pendant_un_examen(binome_lina, lina, omar, ens1):
    services.proposer_idee(binome_lina, IDEE, [ens1], lina)
    with pytest.raises(ValidationError, match="verrouillée"):
        services.inviter(binome_lina, lina, omar)
    with pytest.raises(ValidationError, match="verrouillée"):
        services.quitter_binome(binome_lina, lina)


def test_pas_de_candidature_avec_invitation_en_attente(binome_lina, lina, omar, ens1):
    services.inviter(binome_lina, lina, omar)
    with pytest.raises(ValidationError, match="invitation"):
        services.proposer_idee(binome_lina, IDEE, [ens1], lina)


def test_quitter_un_binome_seul_le_supprime(binome_lina, lina, campagne):
    services.quitter_binome(binome_lina, lina)
    assert services.binome_de(lina, campagne) is None


def test_campagne_fermee(campagne, lina):
    campagne.date_cloture = timezone.localdate() - datetime.timedelta(days=1)
    campagne.date_ouverture = campagne.date_cloture - datetime.timedelta(days=10)
    campagne.save()
    with pytest.raises(ValidationError, match="pas ouverte"):
        services.creer_binome(lina, campagne)
