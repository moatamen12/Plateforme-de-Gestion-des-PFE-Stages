"""Projet déjà accepté : l'encadrant ajoute un étudiant, ou accepte celui que le groupe a invité."""

import datetime

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.accounts.tests.factories import EtudiantFactory
from apps.core.models import JournalAudit, ParametrePlateforme
from apps.notifications.models import Notification
from apps.pfe import services as pfe
from apps.pfe.models import (
    Affectation,
    CampagneAffectation,
    InvitationBinome,
    StatutInvitation,
    StatutSujet,
    SujetPFE,
    TailleGroupe,
    TypeGroupe,
    TypeSujet,
)
from apps.pfe.taches import taches_pour
from apps.pfe.tests.conftest import _avec_role
from apps.suivi.models import StatutDossier

pytestmark = pytest.mark.django_db


@pytest.fixture
def groupe_de_trois(db):
    TailleGroupe.objects.update_or_create(type=TypeGroupe.STARTUP, defaults={"minimum": 1, "maximum": 3})


@pytest.fixture
def projet(groupe_de_trois, dossier):
    """Projet de Lina et Omar, encadré par ens1 : une place reste libre."""
    return dossier


@pytest.fixture
def campagne_close(campagne):
    CampagneAffectation.objects.filter(pk=campagne.pk).update(
        date_cloture=timezone.localdate() - datetime.timedelta(days=1))


def noms(dossier):
    return {e.nom_complet for e in dossier.etudiants}


def demande(projet, lina, meriem):
    """Lina invite Meriem, qui accepte : ens1 doit répondre."""
    invitation = pfe.inviter(projet.binome, lina, meriem)
    assert pfe.repondre_invitation(invitation, meriem, True) is None
    invitation.refresh_from_db()
    return invitation


# --- L'encadrant ajoute lui-même ---


def test_l_encadrant_ajoute_un_etudiant_jusqu_au_maximum(client, projet, ens1, meriem, campagne_close, isi):
    client.force_login(ens1)
    page = reverse("suivi:dossier", args=[projet.pk])
    assert meriem in client.get(page).context["form_ajout"].fields["etudiant"].queryset
    url = reverse("suivi:ajouter_etudiant", args=[projet.pk])
    client.post(url, {"etudiant": meriem.pk})
    assert meriem in projet.etudiants and projet.est_membre(meriem)
    assert Notification.objects.filter(destinataire=meriem, titre__startswith="Vous avez rejoint un projet").exists()
    assert JournalAudit.objects.filter(action="MEMBRE_AJOUTE", utilisateur=ens1).exists()

    autre = EtudiantFactory(filiere=isi)
    assert "form_ajout" not in client.get(page).context
    client.post(url, {"etudiant": autre.pk})
    assert len(projet.etudiants) == 3
    client.force_login(meriem)
    assert client.get(reverse("suivi:mon_projet"), follow=True).context["membre"]


def test_le_groupe_ou_il_etait_seul_disparait(projet, campagne, ens1, meriem, isi):
    seul = pfe.creer_binome(meriem, campagne)
    autre = pfe.creer_binome(EtudiantFactory(filiere=isi), campagne)
    recue = pfe.inviter(autre, autre.etudiants[0], meriem)
    pfe.ajouter_etudiant(projet.binome, meriem, ens1)
    assert meriem in projet.etudiants
    assert not type(seul).objects.filter(pk=seul.pk).exists()
    recue.refresh_from_db()
    assert recue.statut == StatutInvitation.ANNULEE


def test_etudiants_qui_ne_peuvent_pas_etre_ajoutes(client, projet, campagne, ens1, meriem, isi, phy):
    groupe = pfe.creer_binome(meriem, campagne)
    camarade = EtudiantFactory(filiere=isi)
    pfe.repondre_invitation(pfe.inviter(groupe, meriem, camarade), camarade, True)
    etranger, inactif = EtudiantFactory(filiere=phy), EtudiantFactory(filiere=isi, is_active=False)
    with pytest.raises(ValidationError, match="déjà partie d'un groupe"):
        pfe.ajouter_etudiant(projet.binome, meriem, ens1)
    with pytest.raises(ValidationError, match="même filière"):
        pfe.ajouter_etudiant(projet.binome, etranger, ens1)
    client.force_login(ens1)
    for e in (meriem, etranger, inactif):
        client.post(reverse("suivi:ajouter_etudiant", args=[projet.pk]), {"etudiant": e.pk})
    assert len(projet.etudiants) == 2


def test_seul_l_encadrant_du_projet_peut_ajouter_ou_repondre(client, projet, lina, meriem, ens1, ens2, isi):
    invitation = demande(projet, lina, meriem)
    libre = EtudiantFactory(filiere=isi)
    for user in (ens2, lina, meriem):
        client.force_login(user)
        assert client.post(reverse("suivi:ajouter_etudiant", args=[projet.pk]), {"etudiant": libre.pk}).status_code == 403
        url = reverse("suivi:decider_ajout", args=[projet.pk, invitation.pk, "accepter"])
        assert client.post(url).status_code == 403
        with pytest.raises(ValidationError, match="n'encadrez pas"):
            pfe.ajouter_etudiant(projet.binome, libre, user)
    assert len(projet.etudiants) == 2
    projet.co_encadrant = ens2
    projet.save()
    pfe.decider_ajout(invitation, ens2, True)  # le co-encadrant a les mêmes droits
    assert meriem in projet.etudiants


@pytest.mark.parametrize("statut", [StatutDossier.TERMINE, StatutDossier.SOUTENU])
def test_projet_termine(client, projet, ens1, lina, meriem, statut):
    projet.statut = statut
    projet.save()
    with pytest.raises(ValidationError, match="terminé"):
        pfe.ajouter_etudiant(projet.binome, meriem, ens1)
    with pytest.raises(ValidationError, match="terminé"):
        pfe.inviter(projet.binome, lina, meriem)
    client.force_login(ens1)
    assert "form_ajout" not in client.get(reverse("suivi:dossier", args=[projet.pk])).context


def test_projet_d_une_annee_passee(projet, ens1, meriem, campagne):
    CampagneAffectation.objects.create(
        annee_universitaire="2030-2031", type=TypeSujet.STARTUP, date_ouverture=datetime.date(2030, 10, 1),
        date_cloture=datetime.date(2030, 12, 1))
    ParametrePlateforme.objects.update_or_create(cle="annee_universitaire", defaults={"valeur": "2030-2031"})
    with pytest.raises(ValidationError, match="terminé"):
        pfe.ajouter_etudiant(projet.binome, meriem, ens1)


# --- Le groupe invite, l'encadrant décide ---


def test_le_groupe_invite_et_l_encadrant_accepte(client, projet, lina, meriem, ens1, campagne_close):
    client.force_login(lina)
    page = client.get(reverse("pfe:binome"))
    assert not page.context["motif_ferme"] and meriem in page.context["form"].fields["etudiant"].queryset
    client.post(reverse("pfe:inviter"), {"etudiant": meriem.pk})
    invitation = InvitationBinome.objects.get(invite=meriem)

    client.force_login(meriem)
    assert projet.titre in client.get(reverse("pfe:binome")).content.decode()
    client.post(reverse("pfe:repondre_invitation", args=[invitation.pk, "accepter"]))
    invitation.refresh_from_db()
    assert invitation.statut == StatutInvitation.A_VALIDER
    assert meriem not in projet.etudiants
    assert client.get(reverse("suivi:dossier", args=[projet.pk])).status_code == 403
    assert [d.pk for d, _projet in client.get(reverse("pfe:binome")).context["demandes"]] == [invitation.pk]

    client.force_login(ens1)
    lien = reverse("suivi:dossier", args=[projet.pk])
    assert lien in [t["url"] for t in taches_pour(ens1)]
    assert Notification.objects.filter(destinataire=ens1, lien=lien, titre__startswith="Étudiant à accepter").exists()
    assert "1 étudiant à accepter" in client.get(reverse("pfe:binomes_encadres")).content.decode()
    client.post(reverse("suivi:decider_ajout", args=[projet.pk, invitation.pk, "accepter"]))
    invitation.refresh_from_db()
    assert invitation.statut == StatutInvitation.ACCEPTEE and meriem in projet.etudiants
    assert lien not in [t["url"] for t in taches_pour(ens1)]


def test_l_encadrant_refuse(client, projet, lina, meriem, ens1):
    invitation = demande(projet, lina, meriem)
    client.force_login(ens1)
    client.post(reverse("suivi:decider_ajout", args=[projet.pk, invitation.pk, "refuser"]))
    invitation.refresh_from_db()
    assert invitation.statut == StatutInvitation.REFUSEE and len(projet.etudiants) == 2
    for user in (lina, meriem):
        assert Notification.objects.filter(destinataire=user, titre__startswith="Arrivée refusée").exists()
    assert projet.binome.places_libres == 1
    with pytest.raises(ValidationError, match="plus valable"):
        pfe.decider_ajout(invitation, ens1, True)
    assert client.post(reverse("suivi:decider_ajout", args=[projet.pk, invitation.pk, "autre"])).status_code == 404


def test_une_demande_occupe_la_place_et_peut_etre_retiree(client, projet, lina, omar, meriem, isi):
    invitation = demande(projet, lina, meriem)
    with pytest.raises(ValidationError, match="places"):
        pfe.inviter(projet.binome, omar, EtudiantFactory(filiere=isi))
    client.force_login(_avec_role(EtudiantFactory(filiere=isi)))
    assert client.post(reverse("pfe:annuler_invitation", args=[invitation.pk])).status_code == 404
    client.force_login(meriem)
    client.post(reverse("pfe:annuler_invitation", args=[invitation.pk]))
    invitation.refresh_from_db()
    assert invitation.statut == StatutInvitation.ANNULEE and projet.binome.places_libres == 1


def test_groupe_complet_les_autres_demandes_sont_closes(projet, lina, meriem, ens1, isi):
    invitation, prefere = demande(projet, lina, meriem), EtudiantFactory(filiere=isi)
    pfe.ajouter_etudiant(projet.binome, prefere, ens1)
    invitation.refresh_from_db()
    assert invitation.statut == StatutInvitation.ANNULEE and noms(projet) >= {prefere.nom_complet}
    assert Notification.objects.filter(destinataire=meriem, message="Le groupe est complet.").exists()
    with pytest.raises(ValidationError, match="complet"):
        pfe.ajouter_etudiant(projet.binome, meriem, ens1)


def test_il_a_rejoint_un_autre_groupe_entre_temps(projet, campagne, lina, meriem, ens1, isi):
    invitation, autre = demande(projet, lina, meriem), EtudiantFactory(filiere=isi)
    groupe = pfe.creer_binome(autre, campagne)
    pfe.repondre_invitation(pfe.inviter(groupe, autre, meriem), meriem, True)
    with pytest.raises(ValidationError):
        pfe.decider_ajout(invitation, ens1, True)
    assert meriem not in projet.etudiants


def test_invite_deja_dans_un_autre_groupe(projet, campagne, lina, meriem, ens1, isi):
    """Il garde son groupe tant que l'encadrant n'a pas répondu, puis il le quitte."""
    camarade = EtudiantFactory(filiere=isi)
    ancien = pfe.creer_binome(meriem, campagne)
    pfe.repondre_invitation(pfe.inviter(ancien, meriem, camarade), camarade, True)
    invitation = demande(projet, lina, meriem)
    assert meriem in ancien.etudiants
    pfe.decider_ajout(invitation, ens1, True)
    assert meriem in projet.etudiants and ancien.etudiants == [camarade]
    assert Notification.objects.filter(destinataire=camarade, titre__endswith="a quitté le groupe").exists()


def test_affectation_pas_encore_publiee(client, isi, ens1, lina, omar, groupe_de_trois):
    """Parcours classique : rien ne change, et rien ne révèle le résultat, avant la publication."""
    jour = timezone.localdate()
    campagne = CampagneAffectation.objects.create(
        annee_universitaire="2026-2027", type=TypeSujet.CLASSIQUE, date_ouverture=jour - datetime.timedelta(days=9),
        date_cloture=jour + datetime.timedelta(days=1))
    sujet = SujetPFE.objects.create(
        titre="Sujet secret", description="…", type=TypeSujet.CLASSIQUE, statut=StatutSujet.PUBLIE, enseignant=ens1,
        annee_universitaire="2026-2027", filiere=isi, campagne=campagne)
    groupe = pfe.creer_binome(lina, campagne)
    Affectation.objects.create(campagne=campagne, binome=groupe, sujet=sujet, confirmee=False)
    assert pfe.projet_de(groupe) is None
    with pytest.raises(ValidationError):
        pfe.inviter(groupe, lina, omar)
    with pytest.raises(ValidationError, match="n'encadrez pas"):
        pfe.ajouter_etudiant(groupe, omar, ens1)
    client.force_login(lina)
    page = client.get(reverse("pfe:binome"))
    assert page.context["form"] is None and "Sujet secret" not in page.content.decode()


def test_page_du_projet_en_arabe(client, projet, lina, meriem, ens1):
    demande(projet, lina, meriem)
    client.force_login(ens1)
    client.cookies["django_language"] = "ar"
    html = client.get(reverse("suivi:dossier", args=[projet.pk])).content.decode()
    assert "يريد الانضمام إلى الفريق" in html and "الطالب المراد إضافته" in html
