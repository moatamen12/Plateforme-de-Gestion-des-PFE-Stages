import datetime

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.accounts.tests.factories import EtudiantFactory
from apps.notifications.models import Notification
from apps.pfe import services
from apps.pfe.models import Binome, InvitationBinome, StatutInvitation, TailleGroupe, TypeGroupe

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


def test_inviter_pendant_un_examen(binome_lina, lina, omar, ens1):
    """Seul le maximum limite les invitations ; l'enseignant qui examine la candidature est prévenu de l'arrivée."""
    services.proposer_idee(binome_lina, IDEE, [ens1], lina)
    with pytest.raises(ValidationError, match="retirez d'abord"):
        services.quitter_binome(binome_lina, lina)
    services.repondre_invitation(services.inviter(binome_lina, lina, omar), omar, True)
    assert {e.pk for e in binome_lina.etudiants} == {lina.pk, omar.pk}
    assert Notification.objects.filter(destinataire=ens1, titre__startswith="Groupe modifié",
                                       message__startswith="Omar Saidi a rejoint").exists()


def test_postuler_avec_une_invitation_en_attente(binome_lina, lina, omar, ens1):
    """L'invité répond quand il veut : si le projet est accepté entre-temps, l'encadrant valide son arrivée."""
    invitation = services.inviter(binome_lina, lina, omar)
    services.accepter(services.proposer_idee(binome_lina, IDEE, [ens1], lina), ens1)
    assert services.repondre_invitation(invitation, omar, True) is None
    invitation.refresh_from_db()
    assert invitation.statut == StatutInvitation.A_VALIDER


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


# --- Étudiant déjà dans un groupe : il choisit s'il change ---


def test_tous_proposes_sauf_ceux_qui_ont_un_projet(client, campagne, binome_lina, lina, omar, meriem, ens1):
    """Ni un groupe ni une candidature ne masquent un étudiant ; un projet accepté, si. La page dit combien."""
    groupe = services.creer_binome(omar, campagne)
    services.repondre_invitation(services.inviter(groupe, omar, meriem), meriem, True)
    idee = services.proposer_idee(groupe, IDEE, [ens1], omar)
    assert _camarades_proposes(client, lina) == {omar.pk, meriem.pk}
    invitation = services.inviter(binome_lina, lina, omar)

    services.accepter(idee, ens1)
    invitation.refresh_from_db()
    assert invitation.statut == StatutInvitation.ANNULEE  # il a un projet : l'invitation reçue n'a plus d'objet
    assert _camarades_proposes(client, lina) == set()
    page = client.get(reverse("pfe:binome"))
    assert page.context["nb_masques"] == 2 and "2 autres étudiants de votre filière" in page.content.decode()
    with pytest.raises(ValidationError, match="a déjà un projet"):
        services.inviter(binome_lina, lina, meriem)


def test_accepter_fait_quitter_l_ancien_groupe(client, campagne, binome_lina, lina, omar, meriem, ens1, isi):
    ancien = services.creer_binome(omar, campagne)
    services.repondre_invitation(services.inviter(ancien, omar, meriem), meriem, True)
    idee = services.proposer_idee(ancien, IDEE, [ens1], omar)
    invitation = services.inviter(binome_lina, lina, omar)

    client.force_login(omar)
    html = client.get(reverse("pfe:binome")).content.decode()
    assert "vous quitterez votre groupe actuel" in html and "data-confirmer" in html
    client.post(reverse("pfe:repondre_invitation", args=[invitation.pk, "accepter"]))

    assert {e.pk for e in binome_lina.etudiants} == {lina.pk, omar.pk}
    assert [e.pk for e in ancien.etudiants] == [meriem.pk]
    idee.refresh_from_db()
    assert idee.est_active  # la candidature reste à ceux qui restent
    assert Notification.objects.filter(destinataire=meriem, titre="Omar Saidi a quitté le groupe").exists()
    assert Notification.objects.filter(destinataire=ens1, message__startswith="Omar Saidi a quitté").exists()
    services.accepter(idee, ens1)
    assert services.projet_de(ancien).etudiants == [meriem]


def test_partir_seul_retire_ses_candidatures(client, campagne, binome_lina, lina, omar, ens1):
    seul = services.creer_binome(omar, campagne)
    idee = services.proposer_idee(seul, IDEE, [ens1], omar)
    invitation = services.inviter(binome_lina, lina, omar)
    client.force_login(omar)
    assert "vous perdrez ses candidatures" in client.get(reverse("pfe:binome")).content.decode()
    client.post(reverse("pfe:repondre_invitation", args=[invitation.pk, "accepter"]))
    assert services.binome_de(omar, campagne) == binome_lina
    assert not Binome.objects.filter(pk=seul.pk).exists()
    assert Notification.objects.filter(destinataire=ens1, titre__startswith="Candidature retirée").exists()
    with pytest.raises(ValidationError, match="retirée par le groupe"):
        services.accepter(idee, ens1)


def test_ses_propres_invitations_sont_annulees_a_son_depart(campagne, binome_lina, lina, omar, meriem, isi):
    ancien = services.creer_binome(omar, campagne)
    nour = EtudiantFactory(filiere=isi)
    TailleGroupe.objects.update_or_create(type=TypeGroupe.STARTUP, defaults={"minimum": 1, "maximum": 3})
    services.repondre_invitation(services.inviter(ancien, omar, meriem), meriem, True)
    de_omar = services.inviter(ancien, omar, nour)
    services.repondre_invitation(services.inviter(binome_lina, lina, omar), omar, True)
    de_omar.refresh_from_db()
    assert de_omar.statut == StatutInvitation.ANNULEE
    services.inviter(ancien, meriem, nour)


def test_au_maximum_plus_personne_ne_peut_inviter(client, campagne, binome_lina, lina, omar, meriem):
    invitation = services.inviter(binome_lina, lina, omar)
    client.force_login(lina)
    html = client.get(reverse("pfe:binome")).content.decode()
    assert "Toutes les places sont déjà proposées" in html and 'name="etudiant"' not in html
    services.repondre_invitation(invitation, omar, True)
    for membre in (lina, omar):
        client.force_login(membre)
        html = client.get(reverse("pfe:binome")).content.decode()
        assert "nombre maximal d&#x27;étudiants (2)" in html or "nombre maximal d'étudiants (2)" in html
        assert 'name="etudiant"' not in html
        client.post(reverse("pfe:inviter"), {"etudiant": meriem.pk})
    assert not InvitationBinome.objects.filter(invite=meriem).exists()


def test_on_n_invite_pas_son_propre_groupe(client, campagne, binome_lina, lina, omar, meriem):
    TailleGroupe.objects.update_or_create(type=TypeGroupe.STARTUP, defaults={"minimum": 1, "maximum": 3})
    services.repondre_invitation(services.inviter(binome_lina, lina, omar), omar, True)
    assert _camarades_proposes(client, lina) == {meriem.pk}
    with pytest.raises(ValidationError, match="déjà partie de votre groupe"):
        services.inviter(binome_lina, lina, omar)
