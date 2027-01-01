"""Nombre d'étudiants par groupe : réglage du doyen et du vice-doyen, et son effet sur les PFE."""

import datetime

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone, translation

from apps.accounts.tests.factories import MOT_DE_PASSE, EnseignantFactory, EtudiantFactory, donner_role
from apps.core.models import JournalAudit
from apps.core.textes import relire
from apps.notifications.models import Notification
from apps.pfe import services
from apps.pfe import services_classique as sc
from apps.pfe.models import (
    Binome,
    CampagneAffectation,
    InvitationBinome,
    StatutSujet,
    SujetPFE,
    TailleGroupe,
    TypeGroupe,
    TypeSujet,
)

from .conftest import IDEE, _avec_role

pytestmark = pytest.mark.django_db
URL = "/pfe/tailles-groupes/"


@pytest.fixture
def vice_doyen(mi):
    v = EnseignantFactory(departement=mi, nom_complet="Karima Vice")
    donner_role(v, "VICE_DOYEN")
    return v


@pytest.fixture
def doyen(mi):
    d = EnseignantFactory(departement=mi, nom_complet="Mourad Doyen")
    donner_role(d, "DOYEN")
    return d


@pytest.fixture
def nadia(isi):
    return _avec_role(EtudiantFactory(filiere=isi, nom_complet="Nadia Ferhat", moyenne=12))


def saisie(client, **valeurs):
    donnees = {"minimum_CLASSIQUE": 1, "maximum_CLASSIQUE": 2, "minimum_STARTUP": 1, "maximum_STARTUP": 2,
               "minimum_STAGE": 1, "maximum_STAGE": 1, **valeurs}
    donnees.setdefault("empreinte", client.get(URL).context["empreinte"])
    return client.post(URL, donnees, follow=True)


def fixer(acteur, type_, minimum, maximum):
    return services.fixer_tailles({type_: (minimum, maximum)}, acteur)


def limites(type_):
    t = TailleGroupe.pour(type_)
    return t.minimum, t.maximum


# --- Réglage ------------------------------------------------------------------------


def test_sans_reglage_rien_ne_change():
    assert [limites(t) for t in TypeGroupe] == [(1, 2), (1, 2), (1, 1)]


@pytest.mark.parametrize("role", ["doyen", "vice_doyen"])
def test_le_doyen_et_le_vice_doyen_fixent_les_trois_types(client, request, role):
    acteur = request.getfixturevalue(role)
    client.login(username=acteur.email, password=MOT_DE_PASSE)
    assert reverse("pfe:tailles_groupes") == URL and URL in client.get("/").content.decode()
    page = saisie(client, maximum_CLASSIQUE=3, minimum_STARTUP=2, maximum_STARTUP=5, maximum_STAGE=2)
    assert "Nombre d&#x27;étudiants enregistré" in page.content.decode()
    assert [limites(t) for t in TypeGroupe] == [(1, 3), (2, 5), (1, 2)]
    trace = JournalAudit.objects.filter(action="TAILLE_GROUPE_MODIFIEE", utilisateur=acteur)
    assert sorted(trace.values_list("details", flat=True)) == [
        "PFE Startup : 1 – 2 → 2 – 5 étudiant(s)", "PFE classique : 1 – 2 → 1 – 3 étudiant(s)",
        "Stage : 1 → 1 – 2 étudiant(s)"]
    assert acteur.nom_complet in page.content.decode()
    assert "Aucune modification" in saisie(client, maximum_CLASSIQUE=3, minimum_STARTUP=2, maximum_STARTUP=5,
                                           maximum_STAGE=2).content.decode()
    assert trace.count() == 3


def test_les_autres_comptes_n_ont_pas_acces(client, admin_plateforme, chef_mi, lina, ens1):
    for user in (admin_plateforme, chef_mi, lina, ens1):
        client.force_login(user)
        assert client.get(URL).status_code == 403
        assert client.post(URL, {"maximum_CLASSIQUE": 9}).status_code == 403


@pytest.mark.parametrize("valeurs", [
    {"minimum_CLASSIQUE": 3, "maximum_CLASSIQUE": 2}, {"minimum_STARTUP": 0}, {"maximum_STAGE": 11},
    {"maximum_STAGE": ""}, {"minimum_STAGE": "deux"}])
def test_valeurs_refusees(client, doyen, valeurs):
    client.force_login(doyen)
    page = saisie(client, **valeurs)
    assert page.status_code == 200 and "error-text" in page.content.decode()
    assert [limites(t) for t in TypeGroupe] == [(1, 2), (1, 2), (1, 1)]


def test_page_ouverte_avant_la_modification_d_un_autre(client, doyen, vice_doyen):
    client.force_login(doyen)
    ancienne = client.get(URL).context["empreinte"]
    fixer(vice_doyen, TypeGroupe.CLASSIQUE, 2, 4)
    page = saisie(client, maximum_CLASSIQUE=3, empreinte=ancienne).content.decode()
    assert "Une autre personne vient de modifier" in page and 'value="4"' in page
    assert limites(TypeGroupe.CLASSIQUE) == (2, 4)


def test_page_et_journal_en_arabe(client, doyen):
    fixer(doyen, TypeGroupe.STAGE, 1, 3)
    client.force_login(doyen)
    client.cookies["django_language"] = "ar"
    page = client.get(URL).content.decode()
    assert "حجم الفرق" in page and "Groupes" not in page
    with translation.override("ar"):
        detail = relire(JournalAudit.objects.get(action="TAILLE_GROUPE_MODIFIEE").details)
        assert "عدد الطلبة" in detail and "1 – 3" in detail
        assert "ثنائي" not in relire("Nouveau recours : binôme Haddad & Saidi")
        assert relire("Nouveau recours : binôme Haddad & Saidi") == relire("Nouveau recours : groupe Haddad & Saidi")
        assert relire("Retirée par le binôme.") == relire("Retirée par le groupe.") != "Retirée par le groupe."


# --- Groupes de PFE -----------------------------------------------------------------


def test_groupe_de_trois(client, campagne, binome_lina, lina, omar, meriem, nadia, doyen):
    fixer(doyen, TypeGroupe.STARTUP, 1, 3)
    i1 = services.inviter(binome_lina, lina, omar)
    with pytest.raises(ValidationError, match="déjà reçu votre invitation"):
        services.inviter(binome_lina, lina, omar)
    i2 = services.inviter(binome_lina, lina, meriem)  # deux invitations en même temps
    with pytest.raises(ValidationError, match="Toutes les places sont déjà proposées"):
        services.inviter(binome_lina, lina, nadia)
    client.force_login(lina)
    page = client.get(reverse("pfe:binome")).content.decode()
    assert "Omar Saidi" in page and "Meriem Kaci" in page and "Inviter</button>" not in page

    services.repondre_invitation(i1, omar, True)
    services.repondre_invitation(i2, meriem, True)
    assert [e.nom_complet for e in binome_lina.etudiants] == ["Lina Haddad", "Omar Saidi", "Meriem Kaci"]
    assert Notification.objects.filter(destinataire=omar, titre="Meriem Kaci a rejoint votre groupe").exists()
    assert binome_lina.est_complet and "Groupe complet" in client.get(reverse("pfe:binome")).content.decode()
    with pytest.raises(ValidationError, match="déjà complet"):
        services.inviter(binome_lina, omar, nadia)


def test_tout_membre_peut_annuler_une_invitation(client, binome_lina, lina, omar, meriem, nadia, doyen):
    fixer(doyen, TypeGroupe.STARTUP, 1, 3)
    services.repondre_invitation(services.inviter(binome_lina, lina, omar), omar, True)
    invitation = services.inviter(binome_lina, lina, meriem)
    client.force_login(nadia)
    assert client.post(reverse("pfe:annuler_invitation", args=[invitation.pk])).status_code == 404
    client.force_login(omar)
    client.post(reverse("pfe:annuler_invitation", args=[invitation.pk]))
    assert InvitationBinome.objects.get(pk=invitation.pk).statut == "ANNULEE"


def test_groupe_trop_petit_ne_postule_pas(client, campagne, binome_lina, lina, omar, sujet_publie, ens1, doyen):
    fixer(doyen, TypeGroupe.STARTUP, 2, 3)
    for action in (lambda: services.postuler(binome_lina, sujet_publie, "Motivation suffisante.", lina),
                   lambda: services.proposer_idee(binome_lina, IDEE, [ens1], lina)):
        with pytest.raises(ValidationError, match="trop petit : 1 membre.s., minimum 2"):
            action()
    client.force_login(lina)
    for page in ("pfe:binome", "pfe:sujets", "pfe:proposer_idee"):
        assert "Il manque 1 étudiant(s)" in client.get(reverse(page)).content.decode(), page
    services.repondre_invitation(services.inviter(binome_lina, lina, omar), omar, True)
    assert services.postuler(binome_lina, sujet_publie, "Motivation suffisante.", lina)


def test_baisser_le_maximum_garde_les_groupes_formes(campagne, binome_lina, lina, omar, meriem, sujet_publie, doyen):
    fixer(doyen, TypeGroupe.STARTUP, 1, 3)
    for camarade in (omar, meriem):
        services.repondre_invitation(services.inviter(binome_lina, lina, camarade), camarade, True)
    fixer(doyen, TypeGroupe.STARTUP, 1, 2)
    assert binome_lina.membres.count() == 3 and binome_lina.est_complet
    assert services.postuler(binome_lina, sujet_publie, "Motivation suffisante.", lina)


def test_baisser_le_maximum_bloque_les_invitations_en_attente(binome_lina, lina, omar, meriem, doyen):
    fixer(doyen, TypeGroupe.STARTUP, 1, 3)
    i1, i2 = services.inviter(binome_lina, lina, omar), services.inviter(binome_lina, lina, meriem)
    fixer(doyen, TypeGroupe.STARTUP, 1, 2)
    services.repondre_invitation(i1, omar, True)
    with pytest.raises(ValidationError, match="déjà complet"):
        services.repondre_invitation(i2, meriem, True)
    assert binome_lina.membres.count() == 2


def test_voeux_classiques_et_minimum(client, mi, isi, lina, omar, ens1, doyen):
    jour = timezone.localdate()
    campagne = CampagneAffectation.objects.create(
        annee_universitaire="2026-2027", type=TypeSujet.CLASSIQUE, capacite_max_sujet=2,
        date_ouverture=jour - datetime.timedelta(days=5), date_cloture=jour + datetime.timedelta(days=5))
    s1, s2, s3 = (SujetPFE.objects.create(
        titre=f"Sujet {i}", description="…", type=TypeSujet.CLASSIQUE, statut=StatutSujet.PUBLIE, enseignant=ens1,
        annee_universitaire="2026-2027", filiere=isi, campagne=campagne) for i in (1, 2, 3))
    groupe = services.creer_binome(lina, campagne)
    services.repondre_invitation(services.inviter(groupe, lina, omar), omar, True)
    sc.ajouter_voeu(groupe, s1, lina)
    sc.ajouter_voeu(groupe, s2, lina)

    fixer(doyen, TypeGroupe.CLASSIQUE, 3, 4)
    with pytest.raises(ValidationError, match="trop petit"):
        sc.ajouter_voeu(groupe, s3, lina)
    sc.deplacer_voeu(groupe, s2, -1, lina)  # reclasser et retirer restent possibles
    assert [v.sujet_id for v in groupe.voeux()] == [s2.pk, s1.pk]
    client.force_login(lina)
    assert "Il manque 1 étudiant(s)" in client.get(reverse("pfe:voeux")).content.decode()

    fixer(doyen, TypeGroupe.CLASSIQUE, 2, 4)
    with pytest.raises(ValidationError, match="serait trop petit"):
        services.quitter_binome(groupe, omar)
    for sujet in (s1, s2):
        sc.retirer_voeu(groupe, sujet, omar)
    services.quitter_binome(groupe, omar)
    services.quitter_binome(groupe, lina)  # le dernier membre peut toujours partir
    assert not Binome.objects.exists()


def test_le_choix_du_parcours_annonce_la_taille(client, campagne, lina, doyen):
    fixer(doyen, TypeGroupe.STARTUP, 2, 4)
    client.force_login(lina)
    page = client.get(reverse("pfe:binome")).content.decode()
    assert "Étudiants par groupe" in page and "2 – 4" in page
