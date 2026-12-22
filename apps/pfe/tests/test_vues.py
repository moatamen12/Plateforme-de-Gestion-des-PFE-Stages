"""Accès aux écrans et parcours de bout en bout via HTTP."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.accounts.tests.factories import MOT_DE_PASSE
from apps.pfe import services
from apps.pfe.models import CandidatureStartup, StatutCandidature

from .conftest import IDEE

pytestmark = pytest.mark.django_db


def connecter(client, user):
    assert client.login(username=user.email, password=MOT_DE_PASSE)
    return client


def test_parcours_complet_idee_startup(client, campagne, lina, ens1):
    connecter(client, lina)
    client.post(reverse("pfe:creer_binome"))
    bp = SimpleUploadedFile("business-plan.pdf", b"%PDF-1.4 contenu", content_type="application/pdf")
    r = client.post(reverse("pfe:proposer_idee"), {
        **IDEE, "encadrant_1": ens1.pk, "business_plan": bp,
    })
    idee = CandidatureStartup.objects.get()
    assert r.status_code == 302 and r.url == reverse("pfe:candidature", args=[idee.pk])
    assert idee.business_plan.nom == "business-plan.pdf" and len(idee.business_plan.empreinte) == 64

    client.logout()
    connecter(client, ens1)
    assert "AgriSense" in client.get(reverse("pfe:candidatures_recues")).content.decode()
    client.post(reverse("pfe:decision", args=[idee.pk]), {"action": "accepter"})
    idee.refresh_from_db()
    assert idee.statut == StatutCandidature.ACCEPTEE

    client.logout()
    connecter(client, lina)
    page = client.get(reverse("pfe:mes_candidatures")).content.decode()
    assert "Sujet affecté" in page and "AgriSense" in page


def test_document_protege(client, binome_lina, lina, omar, ens1, ens2, incubateur):
    from apps.core.documents import enregistrer_document
    doc = enregistrer_document(SimpleUploadedFile("bmc.pdf", b"%PDF bmc", content_type="application/pdf"), lina)
    idee = services.proposer_idee(binome_lina, IDEE, [ens1], lina, bmc=doc)
    url = reverse("pfe:document_idee", args=[idee.pk, "bmc"])
    assert connecter(client, lina).get(url).status_code == 200
    client.logout()
    assert connecter(client, ens1).get(url).status_code == 200
    client.logout()
    assert connecter(client, incubateur).get(url).status_code == 200
    client.logout()
    assert connecter(client, ens2).get(url).status_code == 403     # enseignant non sollicité
    client.logout()
    assert connecter(client, omar).get(url).status_code == 403     # autre étudiant
    client.logout()
    assert client.get(url).status_code == 403                      # anonyme


def test_format_de_fichier_refuse(client, campagne, lina, ens1):
    connecter(client, lina)
    client.post(reverse("pfe:creer_binome"))
    exe = SimpleUploadedFile("virus.exe", b"MZ...", content_type="application/octet-stream")
    r = client.post(reverse("pfe:proposer_idee"), {**IDEE, "encadrant_1": ens1.pk, "bmc": exe})
    assert r.status_code == 200 and "Format non accepté" in r.content.decode()
    assert not CandidatureStartup.objects.exists()


def test_un_enseignant_ne_decide_que_ses_candidatures(client, binome_lina, lina, ens1, ens2):
    idee = services.proposer_idee(binome_lina, IDEE, [ens1], lina)
    connecter(client, ens2)
    assert client.get(reverse("pfe:decision", args=[idee.pk])).status_code == 404
    client.post(reverse("pfe:decision", args=[idee.pk]), {"action": "accepter"})
    idee.refresh_from_db()
    assert idee.statut == StatutCandidature.DEPOSEE


@pytest.mark.parametrize("nom", ["pfe:mes_sujets", "pfe:candidatures_recues", "pfe:validation_sujets",
                                 "pfe:campagnes", "pfe:incubateur_idees", "pfe:formations"])
def test_ecrans_du_personnel_interdits_aux_etudiants(client, lina, nom):
    assert connecter(client, lina).get(reverse(nom)).status_code == 403


@pytest.mark.parametrize("nom", ["pfe:binome", "pfe:sujets", "pfe:mes_candidatures", "pfe:proposer_idee"])
def test_ecrans_etudiants_interdits_aux_enseignants(client, ens1, nom):
    assert connecter(client, ens1).get(reverse(nom)).status_code == 403


def test_pages_principales_repondent(client, campagne, binome_lina, lina, ens1, incubateur, resp_isi, sujet_publie):
    idee = services.proposer_idee(binome_lina, IDEE, [ens1], lina)
    for user, noms in [
        (lina, ["pfe:binome", "pfe:sujets", "pfe:mes_candidatures", "notifications:liste"]),
        (ens1, ["pfe:mes_sujets", "pfe:candidatures_recues", "pfe:creer_sujet"]),
        (resp_isi, ["pfe:validation_sujets"]),
        (incubateur, ["pfe:incubateur_idees", "pfe:formations", "pfe:creer_formation"]),
    ]:
        connecter(client, user)
        for nom in noms:
            assert client.get(reverse(nom)).status_code == 200, nom
        client.logout()
    connecter(client, lina)
    assert client.get(reverse("pfe:candidature", args=[idee.pk])).status_code == 200
    client.logout()
    connecter(client, incubateur)
    assert client.get(reverse("pfe:incubateur_idee", args=[idee.pk])).status_code == 200


def test_tableau_de_bord_affiche_les_taches(client, binome_lina, lina, ens1):
    services.proposer_idee(binome_lina, IDEE, [ens1], lina)
    connecter(client, ens1)
    assert "1 candidature à examiner" in client.get(reverse("dashboard:accueil")).content.decode()


def test_notification_ouverte_redirige_et_devient_lue(client, binome_lina, lina, ens1):
    idee = services.proposer_idee(binome_lina, IDEE, [ens1], lina)
    notification = ens1.notifications.get()
    connecter(client, ens1)
    r = client.get(reverse("notifications:ouvrir", args=[notification.pk]))
    assert r.url == reverse("pfe:decision", args=[idee.pk])
    notification.refresh_from_db()
    assert notification.lu
