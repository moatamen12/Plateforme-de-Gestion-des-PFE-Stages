import datetime

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.accounts.tests.factories import EtudiantFactory
from apps.notifications.models import Notification
from apps.pfe import services
from apps.pfe.models import Binome, InvitationBinome, StatutInvitation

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


# --- Étudiant seul dans son groupe : on peut encore l'inviter ---


def _camarades_proposes(client, etudiant):
    client.force_login(etudiant)
    return {e.pk for e in client.get(reverse("pfe:binome")).context["form"].fields["etudiant"].queryset}


def test_un_etudiant_seul_dans_son_groupe_est_propose(client, campagne, binome_lina, lina, omar, meriem):
    services.creer_binome(omar, campagne)
    assert _camarades_proposes(client, lina) == {omar.pk, meriem.pk}


def test_accepter_remplace_le_groupe_ou_l_on_est_seul(client, campagne, binome_lina, lina, omar):
    seul = services.creer_binome(omar, campagne)
    invitation = services.inviter(binome_lina, lina, omar)
    client.force_login(omar)
    assert "il sera supprimé si vous acceptez" in client.get(reverse("pfe:binome")).content.decode()
    client.post(reverse("pfe:repondre_invitation", args=[invitation.pk, "accepter"]))
    assert {e.pk for e in binome_lina.etudiants} == {lina.pk, omar.pk}
    assert not Binome.objects.filter(pk=seul.pk).exists()


def test_refuser_garde_le_groupe_ou_l_on_est_seul(campagne, binome_lina, lina, omar):
    seul = services.creer_binome(omar, campagne)
    services.repondre_invitation(services.inviter(binome_lina, lina, omar), omar, False)
    assert services.binome_de(omar, campagne) == seul


def test_deux_etudiants_seuls_qui_s_invitent_l_un_l_autre(campagne, binome_lina, lina, omar):
    seul = services.creer_binome(omar, campagne)
    de_lina, de_omar = services.inviter(binome_lina, lina, omar), services.inviter(seul, omar, lina)
    services.repondre_invitation(de_lina, omar, True)
    assert {e.pk for e in binome_lina.etudiants} == {lina.pk, omar.pk}
    assert not InvitationBinome.objects.filter(pk=de_omar.pk).exists()  # partie avec le groupe d'Omar
    with pytest.raises(ValidationError, match="plus valable"):
        services.repondre_invitation(de_omar, lina, True)


def test_un_etudiant_engage_n_est_pas_propose(client, campagne, binome_lina, lina, omar, meriem, ens1):
    """Engagé : son groupe a déjà une candidature, même s'il y est seul. La page dit combien sont masqués."""
    seul = services.creer_binome(omar, campagne)
    services.proposer_idee(seul, IDEE, [ens1], omar)
    assert _camarades_proposes(client, lina) == {meriem.pk}
    page = client.get(reverse("pfe:binome"))
    assert page.context["nb_masques"] == 1
    assert "1 autre étudiant de votre filière" in page.content.decode()
    with pytest.raises(ValidationError, match="déjà partie d'un groupe"):
        services.inviter(binome_lina, lina, omar)


def test_invitation_acceptee_trop_tard_garde_la_candidature(campagne, binome_lina, lina, omar, ens1):
    """Il postule seul après avoir été invité : accepter ensuite ne doit pas effacer sa candidature."""
    seul = services.creer_binome(omar, campagne)
    invitation = services.inviter(binome_lina, lina, omar)
    services.proposer_idee(seul, IDEE, [ens1], omar)
    with pytest.raises(ValidationError, match="Quittez d'abord"):
        services.repondre_invitation(invitation, omar, True)
    assert seul.candidatures.count() == 1
