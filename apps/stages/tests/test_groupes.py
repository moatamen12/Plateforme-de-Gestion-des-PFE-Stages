"""Stage à plusieurs : accord de chaque étudiant, réponse unique de l'entreprise, départs."""

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from apps.accounts.services import attribuer_role_de_base
from apps.accounts.tests.factories import EtudiantFactory
from apps.notifications.models import Notification
from apps.pfe.models import TypeGroupe
from apps.pfe.services import fixer_tailles
from apps.stages import services
from apps.stages.models import DemandeStage, OffreStage, StatutDemande

pytestmark = pytest.mark.django_db


@pytest.fixture
def amis(stagiaire):
    liste = [EtudiantFactory(filiere=stagiaire.filiere, nom_complet=nom) for nom in ("Bilal Ziani", "Chahra Meziane")]
    for e in liste:
        attribuer_role_de_base(e)
    return liste


@pytest.fixture
def trois(vice_doyen):
    fixer_tailles({TypeGroupe.STAGE: (1, 3)}, vice_doyen)


def deposer(etudiant, entreprise, periode, camarades=(), offre=None):
    return services.deposer_demande(etudiant, {
        "entreprise": entreprise, "offre": offre, "sujet_stage": "Portail client", "motivation": "",
        "periode_debut": periode[0], "periode_fin": periode[1]}, "2026-2027", camarades)


def statuts(demande):
    return {d.etudiant.nom_complet.split()[0]: d.statut for d in services.groupe_de(demande)}


def de(demande, etudiant):
    return DemandeStage.objects.get(groupe=demande.groupe, etudiant=etudiant)


def recues(user, debut):
    return Notification.objects.filter(destinataire=user, titre__startswith=debut).count()


def test_sans_reglage_un_stage_reste_individuel(client, stagiaire, amis, numidia, periode):
    client.force_login(stagiaire)
    assert "camarade_1" not in client.get(reverse("stages:nouvelle_demande")).content.decode()
    with pytest.raises(ValidationError, match="au plus 1"):
        deposer(stagiaire, numidia, periode, amis[:1])


def test_parcours_complet_a_trois(client, trois, stagiaire, amis, numidia, contact, resp_stages, encadrant, periode):
    client.force_login(stagiaire)
    page = client.get(reverse("stages:nouvelle_demande")).content.decode()
    assert "camarade_2" in page and "camarade_3" not in page and "1 – 3" in page
    reponse = client.post(reverse("stages:nouvelle_demande"), {
        "entreprise": numidia.pk, "sujet_stage": "Portail client", "periode_debut": periode[0], "periode_fin": periode[1],
        "camarade_1": amis[0].pk, "camarade_2": amis[1].pk}, follow=True)
    assert "Vos camarades sont prévenus" in reponse.content.decode()
    d = DemandeStage.objects.get(etudiant=stagiaire)
    assert set(statuts(d).values()) == {StatutDemande.A_CONFIRMER}

    # L'entreprise ne voit rien tant que tous n'ont pas répondu
    assert recues(contact, "Nouvelle demande") == 0
    client.force_login(contact)
    assert "Portail client" not in client.get(reverse("stages:demandes_recues")).content.decode()
    assert client.get(reverse("stages:demande", args=[d.pk])).status_code == 403
    with pytest.raises(ValidationError):
        services.decider_demande(d, contact, True)

    client.force_login(amis[0])
    assert "stage en groupe" in client.get("/").content.decode()
    lien = reverse("stages:mon_stage", args=[de(d, amis[0]).pk])
    assert "Amine Kherbouche vous propose ce stage" in client.get(lien).content.decode()
    client.post(reverse("stages:repondre_groupe", args=[de(d, amis[0]).pk, "accepter"]))
    assert recues(contact, "Nouvelle demande") == 0
    services.repondre_groupe(de(d, amis[1]), amis[1], True)
    assert set(statuts(d).values()) == {StatutDemande.DEPOSEE}
    assert recues(contact, "Nouvelle demande de stage : Amine Kherbouche, Bilal Ziani, Chahra Meziane") == 1
    assert recues(stagiaire, "Demande de stage envoyée") == 1

    # Une seule réponse de l'entreprise, puis chacun a sa convention
    client.force_login(contact)
    assert "La réponse vaut pour tout le groupe" in client.get(reverse("stages:demande", args=[d.pk])).content.decode()
    client.post(reverse("stages:decider", args=[de(d, amis[1]).pk]), {"decision": "accepter"})
    assert set(statuts(d).values()) == {StatutDemande.VALIDEE}
    assert recues(resp_stages, "Convention à établir") == 1 and recues(amis[0], "Stage accepté") == 1
    references = {services.etablir_convention(m, resp_stages, encadrant).reference for m in services.groupe_de(d)}
    assert len(references) == 3


def test_refus_d_un_camarade(trois, stagiaire, amis, numidia, contact, periode):
    d = deposer(stagiaire, numidia, periode, amis)
    services.repondre_groupe(de(d, amis[0]), amis[0], False)
    assert statuts(d)["Amine"] == StatutDemande.A_CONFIRMER and recues(stagiaire, "Bilal Ziani a refusé") == 1
    services.repondre_groupe(de(d, amis[1]), amis[1], True)  # à deux, la demande part
    assert statuts(d) == {"Amine": "DEPOSEE", "Bilal": "ANNULEE", "Chahra": "DEPOSEE"}
    with pytest.raises(ValidationError, match="n'attend plus votre réponse"):
        services.repondre_groupe(de(d, amis[0]), amis[0], True)


@pytest.mark.parametrize("minimum, nb_amis", [(1, 1), (3, 2)])
def test_groupe_devenu_trop_petit(vice_doyen, stagiaire, amis, numidia, contact, periode, minimum, nb_amis):
    fixer_tailles({TypeGroupe.STAGE: (minimum, 3)}, vice_doyen)
    d = deposer(stagiaire, numidia, periode, amis[:nb_amis])
    services.repondre_groupe(de(d, amis[0]), amis[0], False)
    assert set(statuts(d).values()) == {StatutDemande.ANNULEE}
    d.refresh_from_db()
    assert d.motif_refus == services.MOTIF_GROUPE_INCOMPLET
    assert services.etapes(d)[0] == ("Accord du groupe", "echec") and services.etapes(d)[1][1] == "a_venir"
    assert recues(stagiaire, "Demande de stage annulée") == 1 and not Notification.objects.filter(destinataire=contact)
    assert deposer(stagiaire, numidia, periode, amis if minimum == 3 else ())  # il peut recommencer


def test_minimum_maximum_et_choix_des_camarades(client, vice_doyen, stagiaire, amis, m1, numidia, periode):
    fixer_tailles({TypeGroupe.STAGE: (2, 2)}, vice_doyen)
    with pytest.raises(ValidationError, match="au moins 2"):
        deposer(stagiaire, numidia, periode)
    with pytest.raises(ValidationError, match="au plus 2"):
        deposer(stagiaire, numidia, periode, amis)
    with pytest.raises(ValidationError, match="de votre filière"):
        deposer(stagiaire, numidia, periode, [m1])
    with pytest.raises(ValidationError, match="différents"):
        deposer(stagiaire, numidia, periode, [stagiaire])
    client.force_login(stagiaire)
    base = {"entreprise": numidia.pk, "sujet_stage": "X", "periode_debut": periode[0], "periode_fin": periode[1]}
    assert "error-text" in client.post(reverse("stages:nouvelle_demande"), base).content.decode()
    fixer_tailles({TypeGroupe.STAGE: (1, 3)}, vice_doyen)
    double = {**base, "camarade_1": amis[0].pk, "camarade_2": amis[0].pk}
    assert "camarades différents" in client.post(reverse("stages:nouvelle_demande"), double).content.decode()
    assert not DemandeStage.objects.exists()


def test_seul_l_etudiant_invite_repond(client, trois, stagiaire, amis, numidia, periode):
    d = deposer(stagiaire, numidia, periode, amis[:1])
    with pytest.raises(PermissionDenied):
        services.repondre_groupe(de(d, amis[0]), amis[1], True)
    with pytest.raises(ValidationError):
        services.repondre_groupe(d, stagiaire, True)  # celui qui propose a déjà donné son accord
    client.force_login(amis[1])
    assert client.post(reverse("stages:repondre_groupe", args=[de(d, amis[0]).pk, "accepter"])).status_code == 404


def test_places_de_l_offre(trois, stagiaire, amis, m1, numidia, contact, periode):
    offre = services.publier_offre(services.enregistrer_offre(OffreStage(
        entreprise=numidia, titre="Portail", description="…", duree=8, nb_places=2), contact), contact)
    with pytest.raises(ValidationError, match="plus que 2 place"):
        deposer(stagiaire, numidia, periode, amis, offre)
    d = deposer(stagiaire, numidia, periode, amis[:1], offre)
    seul = deposer(m1, numidia, periode, (), offre)
    services.decider_demande(seul, contact, True)  # une place est prise pendant que le groupe se décide
    services.repondre_groupe(de(d, amis[0]), amis[0], True)
    assert set(statuts(d).values()) == {StatutDemande.ANNULEE}
    d.refresh_from_db()
    assert d.motif_refus == services.MOTIF_OFFRE_FERMEE


def test_groupe_accepte_remplit_l_offre(trois, stagiaire, amis, numidia, contact, periode):
    offre = services.publier_offre(services.enregistrer_offre(OffreStage(
        entreprise=numidia, titre="Portail", description="…", duree=8, nb_places=2), contact), contact)
    d = deposer(stagiaire, numidia, periode, amis[:1], offre)
    services.repondre_groupe(de(d, amis[0]), amis[0], True)
    services.decider_demande(d, contact, True)
    offre.refresh_from_db()
    assert offre.cloturee


def test_une_proposition_sans_reponse_ne_bloque_pas(trois, stagiaire, amis, numidia, periode):
    d = deposer(stagiaire, numidia, periode, amis[:1])
    assert deposer(amis[0], numidia, periode)  # il peut quand même demander seul
    with pytest.raises(ValidationError, match="déjà une demande en cours"):
        services.repondre_groupe(de(d, amis[0]), amis[0], True)


def test_departs(trois, vice_doyen, stagiaire, amis, numidia, sans_compte, contact, resp_stages, encadrant, periode):
    d = deposer(stagiaire, numidia, periode, amis)
    for a in amis:
        services.repondre_groupe(de(d, a), a, True)
    services.retirer_demande(de(d, amis[0]), amis[0])
    assert statuts(d) == {"Amine": "DEPOSEE", "Bilal": "ANNULEE", "Chahra": "DEPOSEE"}
    assert recues(contact, "Demande de stage retirée : Bilal") == 1 and recues(stagiaire, "Bilal Ziani a quitté") == 1

    # Chahra part en stage ailleurs : le groupe passe sous le minimum, l'entreprise en est informée
    fixer_tailles({TypeGroupe.STAGE: (2, 3)}, vice_doyen)
    ailleurs = DemandeStage.objects.create(etudiant=amis[1], entreprise=sans_compte, sujet_stage="Y", statut="VALIDEE",
                                           periode_debut=periode[0], periode_fin=periode[1], annee_universitaire="2026-2027")
    services.etablir_convention(ailleurs, resp_stages, encadrant)
    assert statuts(d) == {"Amine": "ANNULEE", "Bilal": "ANNULEE", "Chahra": "ANNULEE"}
    assert recues(contact, "Demande de stage annulée : Amine") == 1


def test_apres_l_accord_de_l_entreprise_les_autres_continuent(vice_doyen, stagiaire, amis, numidia, contact, periode):
    fixer_tailles({TypeGroupe.STAGE: (2, 2)}, vice_doyen)
    d = deposer(stagiaire, numidia, periode, amis[:1])
    services.repondre_groupe(de(d, amis[0]), amis[0], True)
    services.decider_demande(d, contact, True)
    services.retirer_demande(de(d, amis[0]), amis[0])
    assert statuts(d) == {"Amine": "VALIDEE", "Bilal": "ANNULEE"}


def test_refus_de_l_entreprise_vaut_pour_tous(trois, stagiaire, amis, numidia, contact, periode):
    d = deposer(stagiaire, numidia, periode, amis[:1])
    services.repondre_groupe(de(d, amis[0]), amis[0], True)
    services.decider_demande(d, contact, False, "Plus de place dans le service.")
    assert set(statuts(d).values()) == {StatutDemande.REFUSEE} and recues(amis[0], "Demande de stage refusée") == 1


def test_pages_en_arabe(client, trois, stagiaire, amis, numidia, periode):
    d = deposer(stagiaire, numidia, periode, amis[:1])
    client.force_login(amis[0])
    client.cookies["django_language"] = "ar"
    page = client.get(reverse("stages:mon_stage", args=[de(d, amis[0]).pk])).content.decode()
    assert "يقترح عليك Amine Kherbouche" in page and "فريق التربص" in page and "لم يرد بعد" in page
