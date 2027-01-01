"""Circuit PFE classique : vœux, affectation by mérite, publication, recours and quotas."""

import datetime

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import PorteeRole
from apps.accounts.tests.factories import MOT_DE_PASSE, EnseignantFactory, EtudiantFactory, donner_role
from apps.core.models import ParametrePlateforme
from apps.notifications.models import Notification
from apps.pfe import services
from apps.pfe import services_classique as sc
from apps.pfe.models import (
    Affectation,
    CampagneAffectation,
    LancementAffectation,
    StatutCandidature,
    StatutRecours,
    StatutSujet,
    SujetPFE,
    TypeSujet,
    VoeuClassique,
)
from apps.pfe.strategies import AffectationParMerite, AffectationStartup, FabriqueStrategieAffectation

from .conftest import _avec_role

pytestmark = pytest.mark.django_db


# --- Jeu of data -------------------------------------------------------------


@pytest.fixture
def classique(db):
    aujourd_hui = timezone.localdate()
    return CampagneAffectation.objects.create(
        annee_universitaire="2026-2027", type=TypeSujet.CLASSIQUE, capacite_max_sujet=2,
        date_ouverture=aujourd_hui - datetime.timedelta(days=10), date_cloture=aujourd_hui + datetime.timedelta(days=5),
    )


@pytest.fixture
def creer_sujet(classique, isi):
    def creer(titre, enseignant, capacite=1, statut=StatutSujet.PUBLIE, filiere=None):
        return SujetPFE.objects.create(
            titre=titre, description="…", type=TypeSujet.CLASSIQUE, capacite_max=capacite, statut=statut,
            annee_universitaire="2026-2027", enseignant=enseignant, filiere=filiere or isi, campagne=classique,
        )
    return creer


@pytest.fixture
def sujets(creer_sujet, ens1, ens2):
    return {
        "fraude": creer_sujet("Détection de fraude", ens1),
        "chatbot": creer_sujet("Chatbot d'orientation", ens2),
        "bi": creer_sujet("Tableau de bord BI", ens2, capacite=2),
    }


def etudiant(isi, nom, moyenne, rang=None):
    return _avec_role(EtudiantFactory(filiere=isi, nom_complet=nom, moyenne=moyenne, rang=rang))


def binome_avec_voeux(campagne, etudiants, sujets_ordonnes):
    b = services.creer_binome(etudiants[0], campagne)
    if len(etudiants) > 1:
        services.repondre_invitation(services.inviter(b, etudiants[0], etudiants[1]), etudiants[1], True)
    sc.classer_voeux(b, sujets_ordonnes, etudiants[0])
    return b


@pytest.fixture
def resp(mi, isi):
    r = EnseignantFactory(departement=mi, nom_complet="Samira Bouzid")
    donner_role(r, "RESPONSABLE_FILIERE", PorteeRole.FILIERE, isi)
    return r


def cloturer(campagne):
    campagne.cloturer()
    campagne.refresh_from_db()
    return campagne


# --- Vœux -----------------------------------------------------------------------------


def test_ajouter_monter_retirer_un_voeu(classique, isi, sujets):
    yasmine = etudiant(isi, "Yasmine Belaid", 16)
    b = services.creer_binome(yasmine, classique)
    sc.ajouter_voeu(b, sujets["fraude"], yasmine)
    sc.ajouter_voeu(b, sujets["chatbot"], yasmine)
    sc.ajouter_voeu(b, sujets["bi"], yasmine)
    sc.deplacer_voeu(b, sujets["bi"], -1, yasmine)
    assert [v.sujet.titre for v in b.voeux()] == ["Détection de fraude", "Tableau de bord BI", "Chatbot d'orientation"]
    assert [v.rang for v in b.voeux()] == [1, 2, 3]
    sc.retirer_voeu(b, sujets["fraude"], yasmine)
    assert [(v.rang, v.sujet.titre) for v in b.voeux()] == [(1, "Tableau de bord BI"), (2, "Chatbot d'orientation")]


def test_voeux_refuses_doublon_maximum_autre_filiere(classique, isi, sujets, creer_sujet, ens1, phy):
    yasmine = etudiant(isi, "Yasmine Belaid", 16)
    b = services.creer_binome(yasmine, classique)
    sc.ajouter_voeu(b, sujets["fraude"], yasmine)
    with pytest.raises(ValidationError, match="déjà"):
        sc.ajouter_voeu(b, sujets["fraude"], yasmine)
    with pytest.raises(ValidationError, match="autre filière"):
        sc.ajouter_voeu(b, creer_sujet("Matériaux", ens1, filiere=phy), yasmine)
    ParametrePlateforme.objects.update_or_create(cle="nb_max_voeux", defaults={"valeur": "2"})
    with pytest.raises(ValidationError, match="au plus 2"):
        sc.classer_voeux(b, [sujets["fraude"], sujets["chatbot"], sujets["bi"]], yasmine)
    with pytest.raises(ValidationError, match="pas ouvert aux vœux"):
        sc.ajouter_voeu(b, creer_sujet("Proposé", ens1, statut=StatutSujet.PROPOSE), yasmine)


def test_voeux_figes_apres_cloture(classique, isi, sujets):
    yasmine = etudiant(isi, "Yasmine Belaid", 16)
    b = services.creer_binome(yasmine, classique)
    cloturer(classique)
    with pytest.raises(ValidationError, match="pas ouverte"):
        sc.ajouter_voeu(b, sujets["fraude"], yasmine)


def test_un_seul_parcours_par_annee(campagne, classique, lina, omar, meriem):
    startup = services.creer_binome(lina, campagne)  # parcours Startup, à deux
    services.repondre_invitation(services.inviter(startup, lina, meriem), meriem, True)
    with pytest.raises(ValidationError, match="seul parcours"):
        services.creer_binome(lina, classique)
    b = services.creer_binome(omar, classique)
    services.repondre_invitation(services.inviter(b, omar, lina), lina, True)  # elle change de parcours avec le groupe
    assert services.binome_annee(lina, "2026-2027") == b
    assert startup.etudiants == [meriem]


def test_pas_de_changement_entre_la_cloture_et_les_resultats(campagne, classique, lina, omar, meriem, isi, sujets, resp_isi):
    """Vœux déposés et campagne clôturée : le groupe attend l'affectation, personne ne peut en partir."""
    b = binome_avec_voeux(classique, [omar, meriem], [sujets["fraude"]])
    startup = services.creer_binome(lina, campagne)
    invitation = services.inviter(startup, lina, omar)
    cloturer(classique)
    with pytest.raises(ValidationError, match="attendent l'affectation"):
        services.repondre_invitation(invitation, omar, True)
    assert omar not in services.etudiants_invitables(isi, "2026-2027")
    sc.lancer_affectation(classique, isi, resp_isi)
    sc.publier_affectation(classique, isi, resp_isi)
    invitation.refresh_from_db()
    assert invitation.statut == "ANNULEE" and b.affectation() is not None


def test_composition_libre_avec_voeux_mais_figee_apres_cloture(classique, isi, sujets):
    yasmine, ines = etudiant(isi, "Yasmine Belaid", 16), etudiant(isi, "Ines Boudiaf", 12)
    b = services.creer_binome(yasmine, classique)
    sc.ajouter_voeu(b, sujets["fraude"], yasmine)
    services.repondre_invitation(services.inviter(b, yasmine, ines), ines, True)  # the vœux not verrouillent not
    assert b.est_complet
    cloturer(classique)
    with pytest.raises(ValidationError, match="clôturée"):
        services.quitter_binome(b, ines)


def test_un_voeu_n_est_pas_une_candidature_a_examiner(classique, isi, sujets, ens1):
    yasmine = etudiant(isi, "Yasmine Belaid", 16)
    b = binome_avec_voeux(classique, [yasmine], [sujets["fraude"]])
    voeu = b.voeux().get()
    assert voeu.decideur() is None
    with pytest.raises(ValidationError, match="ne vous est pas adressée"):
        services.accepter(voeu, ens1)


# --- Affectation by mérite ------------------------------------------------------------


@pytest.fixture
def scenario(classique, isi, sujets):
    """Quatre binômes classés : has (14,05) > C (13,60) > B (13,35) > D (11,20)."""
    e = {n: etudiant(isi, n, m) for n, m in [("Yasmine", 16.2), ("Ines", 11.9), ("Anis", 14.3), ("Karim", 12.4),
                                             ("Sarah", 13.6), ("Bilal", 11.2)]}
    return {
        "A": binome_avec_voeux(classique, [e["Yasmine"], e["Ines"]], [sujets["fraude"], sujets["chatbot"]]),
        "B": binome_avec_voeux(classique, [e["Anis"], e["Karim"]], [sujets["fraude"], sujets["chatbot"], sujets["bi"]]),
        "C": binome_avec_voeux(classique, [e["Sarah"]], [sujets["fraude"], sujets["bi"]]),
        "D": binome_avec_voeux(classique, [e["Bilal"]], [sujets["fraude"], sujets["chatbot"]]),
    }


def _resultat(resultat):
    return {ligne.binome.pk: (ligne.affectation.sujet.titre if ligne.affectation else None) for ligne in resultat.lignes}


def test_affectation_par_ordre_de_merite(classique, isi, scenario, resp):
    resultat = sc.lancer_affectation(cloturer(classique), isi, resp)
    assert [ligne.binome.pk for ligne in resultat.lignes] == [scenario[k].pk for k in "ACBD"]
    obtenu = _resultat(resultat)
    assert obtenu[scenario["A"].pk] == "Détection de fraude"   # 1er vœu
    assert obtenu[scenario["C"].pk] == "Tableau de bord BI"    # fraude already prise → 2e vœu
    assert obtenu[scenario["B"].pk] == "Chatbot d'orientation"
    assert obtenu[scenario["D"].pk] is None                     # all its vœux are pris
    assert resultat.non_affectes[0].motif.startswith("Aucun vœu encore disponible")
    assert Affectation.objects.filter(confirmee=False).count() == 3
    fraude = SujetPFE.objects.get(titre="Détection de fraude")
    assert fraude.statut == StatutSujet.AFFECTE
    assert resultat.par_rang_obtenu() == {1: 1, 2: 2}


def test_la_charge_de_l_encadrant_est_respectee(classique, isi, creer_sujet, mi, resp):
    surcharge = _avec_role(EnseignantFactory(departement=mi, charge_max=1))
    s1, s2 = creer_sujet("Sujet 1", surcharge), creer_sujet("Sujet 2", surcharge)
    b1 = binome_avec_voeux(classique, [etudiant(isi, "Premier", 15)], [s1])
    b2 = binome_avec_voeux(classique, [etudiant(isi, "Second", 14)], [s2])
    obtenu = _resultat(sc.lancer_affectation(cloturer(classique), isi, resp))
    assert obtenu[b1.pk] == "Sujet 1" and obtenu[b2.pk] is None


def test_departage_par_meilleur_rang_individuel(classique, isi, sujets, resp):
    b1 = binome_avec_voeux(classique, [etudiant(isi, "Rang cinq", 14, rang=5)], [sujets["fraude"]])
    b2 = binome_avec_voeux(classique, [etudiant(isi, "Rang deux", 14, rang=2)], [sujets["fraude"]])
    obtenu = _resultat(sc.lancer_affectation(cloturer(classique), isi, resp))
    assert obtenu[b2.pk] == "Détection de fraude" and obtenu[b1.pk] is None


def test_la_simulation_n_enregistre_rien(classique, isi, scenario):
    resultat = sc.simuler_affectation(classique, isi)  # campagne again ouverte
    assert len(resultat.affectes) == 3
    assert not Affectation.objects.exists() and not LancementAffectation.objects.exists()
    assert SujetPFE.objects.get(titre="Détection de fraude").statut == StatutSujet.PUBLIE


def test_lancement_exige_la_cloture(classique, isi, scenario, resp):
    with pytest.raises(ValidationError, match="après la clôture"):
        sc.lancer_affectation(classique, isi, resp)


def test_affectation_manuelle_conservee_au_recalcul(classique, isi, scenario, sujets, resp, creer_sujet, ens3):
    cloturer(classique)
    sc.lancer_affectation(classique, isi, resp)
    libre = creer_sujet("Sujet de rattrapage", ens3)
    sc.affecter_manuellement(scenario["D"], libre, resp)
    resultat = sc.lancer_affectation(classique, isi, resp)  # recalcul
    assert _resultat(resultat)[scenario["D"].pk] == "Sujet de rattrapage"
    assert Affectation.objects.get(binome=scenario["D"]).manuelle
    assert len(resultat.affectes) == 4


def test_retirer_une_affectation_provisoire_libere_la_place(classique, isi, scenario, resp):
    sc.lancer_affectation(cloturer(classique), isi, resp)
    affectation = Affectation.objects.get(binome=scenario["A"])
    sc.retirer_affectation(affectation, resp)
    assert SujetPFE.objects.get(titre="Détection de fraude").statut == StatutSujet.PUBLIE
    sc.affecter_manuellement(scenario["D"], affectation.sujet, resp)
    assert Affectation.objects.get(binome=scenario["D"]).rang_voeu_obtenu == 1


def test_publication_confirme_statue_et_notifie(classique, isi, scenario, resp, ens1, ens2):
    sc.lancer_affectation(cloturer(classique), isi, resp)
    assert scenario["A"].affectation() is None  # provisoire : invisible for the students
    sc.publier_affectation(classique, isi, resp)
    assert not Affectation.objects.filter(confirmee=False).exists()
    statuts_c = {v.rang: v.statut for v in scenario["C"].voeux()}
    assert statuts_c == {1: StatutCandidature.REFUSEE, 2: StatutCandidature.ACCEPTEE}
    statuts_b = {v.rang: v.statut for v in scenario["B"].voeux()}
    assert statuts_b == {1: StatutCandidature.REFUSEE, 2: StatutCandidature.ACCEPTEE, 3: StatutCandidature.ANNULEE}
    assert all(v.statut == StatutCandidature.REFUSEE for v in scenario["D"].voeux())
    a = scenario["A"].etudiants[0]
    assert Notification.objects.filter(destinataire=a, titre__startswith="Sujet de PFE affecté").exists()
    assert Notification.objects.filter(destinataire=scenario["D"].etudiants[0],
                                       titre__contains="aucun de vos vœux").exists()
    assert Notification.objects.filter(destinataire=ens2, titre__contains="groupe(s) affecté(s)").exists()
    with pytest.raises(ValidationError, match="déjà publiés"):
        sc.lancer_affectation(classique, isi, resp)
    with pytest.raises(ValidationError, match="recours"):
        sc.retirer_affectation(Affectation.objects.get(binome=scenario["A"]), resp)


def test_affectation_manuelle_apres_publication_est_effective(classique, isi, scenario, resp, creer_sujet, ens3):
    sc.lancer_affectation(cloturer(classique), isi, resp)
    sc.publier_affectation(classique, isi, resp)
    sc.affecter_manuellement(scenario["D"], creer_sujet("Sujet de rattrapage", ens3), resp)
    assert scenario["D"].affectation().sujet.titre == "Sujet de rattrapage"
    assert Notification.objects.filter(destinataire=ens3, titre__startswith="Nouveau groupe affecté").exists()


def test_fabrique_de_strategies():
    assert isinstance(FabriqueStrategieAffectation.creer(TypeSujet.CLASSIQUE), AffectationParMerite)
    assert isinstance(FabriqueStrategieAffectation.creer(TypeSujet.STARTUP), AffectationStartup)
    with pytest.raises(ValidationError):
        AffectationStartup().affecter(None, None)


# --- Recours ------------------------------------------------------------------------------


@pytest.fixture
def publie(classique, isi, scenario, resp):
    sc.lancer_affectation(cloturer(classique), isi, resp)
    sc.publier_affectation(classique, isi, resp)
    return scenario


def test_recours_accepte_reaffecte_le_binome(publie, resp, creer_sujet, ens3, ens2):
    b = publie["B"]  # has obtenu « Chatbot » (vœu 2)
    recours = sc.deposer_recours(b, "Nous souhaitons un sujet orienté données, plus proche de notre stage.", b.etudiants[0])
    assert Notification.objects.filter(destinataire=resp, titre__startswith="Nouveau recours").exists()
    with pytest.raises(ValidationError, match="déjà déposé"):
        sc.deposer_recours(b, "Deuxième recours pour le même groupe, refusé.", b.etudiants[0])
    nouveau = creer_sujet("Entrepôt de données", ens3)
    sc.traiter_recours(recours, resp, True, "Accepté : un sujet données est disponible.", nouveau)
    recours.refresh_from_db()
    assert recours.statut == StatutRecours.ACCEPTE and recours.nouveau_sujet == nouveau
    affectation = b.affectation()
    assert affectation.sujet == nouveau and affectation.manuelle
    assert SujetPFE.objects.get(titre="Chatbot d'orientation").statut == StatutSujet.PUBLIE  # place libérée
    assert {v.rang: v.statut for v in b.voeux()}[2] == StatutCandidature.ANNULEE
    assert Notification.objects.filter(destinataire=ens2, titre__contains="réaffecté").exists()


def test_recours_rejete_et_delai(publie, resp):
    b = publie["A"]
    recours = sc.deposer_recours(b, "Motif suffisamment long pour être examiné par la filière.", b.etudiants[0])
    with pytest.raises(ValidationError, match="réponse"):
        sc.traiter_recours(recours, resp, False, "  ")
    sc.traiter_recours(recours, resp, False, "Le classement par mérite a été correctement appliqué.")
    assert statut_de(recours) == StatutRecours.REJETE
    assert b.affectation().sujet.titre == "Détection de fraude"
    # Délai dépassé for a other binôme
    LancementAffectation.objects.update(date_publication=timezone.now() - datetime.timedelta(days=30))
    with pytest.raises(ValidationError, match="délai"):
        sc.deposer_recours(publie["C"], "Motif suffisamment long pour être examiné par la filière.",
                           publie["C"].etudiants[0])


def statut_de(recours):
    recours.refresh_from_db()
    return recours.statut


# --- Plan d'action and quotas ----------------------------------------------------------


def test_quota_bloque_la_publication(classique, isi, creer_sujet, ens1, resp):
    vd = EnseignantFactory()
    donner_role(vd, "VICE_DOYEN")
    sc.fixer_quotas(classique, {isi: 1}, vd)
    assert Notification.objects.filter(destinataire=resp, titre__contains="Plan d'action").exists()
    s1 = creer_sujet("Premier", ens1, statut=StatutSujet.VALIDE)
    s2 = creer_sujet("Second", ens1, statut=StatutSujet.VALIDE)
    services.changer_statut_sujet(s1, "publier", resp)
    with pytest.raises(ValidationError, match="Quota atteint"):
        services.changer_statut_sujet(s2, "publier", resp)
    creer_sujet("Déjà publié", ens1)  # 2 topics publiés désormais
    with pytest.raises(ValidationError, match="inférieur"):
        sc.fixer_quotas(classique, {isi: 1}, vd)
    sc.fixer_quotas(classique, {isi: None}, vd)  # more of plafond
    services.changer_statut_sujet(s2, "publier", resp)
    assert not classique.quotas.exists()


# --- Écrans --------------------------------------------------------------------------------


def connecter(client, user):
    assert client.login(username=user.email, password=MOT_DE_PASSE)
    return client


def test_parcours_http_voeux_affectation_publication(client, classique, isi, sujets, resp):
    yasmine = etudiant(isi, "Yasmine Belaid", 16)
    connecter(client, yasmine)
    client.post(reverse("pfe:creer_binome"), {"campagne": classique.pk})
    page = client.get(reverse("pfe:voeux")).content.decode()
    assert "Détection de fraude" in page and "Ajouter à mes vœux" in page
    r = client.post(reverse("pfe:modifier_voeux", args=["ajouter", sujets["chatbot"].pk]))
    assert r.status_code == 302 and r.url.endswith(f"#sujet-{sujets['chatbot'].pk}")
    client.post(reverse("pfe:modifier_voeux", args=["ajouter", sujets["fraude"].pk]))
    client.post(reverse("pfe:modifier_voeux", args=["monter", sujets["fraude"].pk]))
    assert [v.sujet_id for v in VoeuClassique.objects.order_by("rang")] == [sujets["fraude"].pk, sujets["chatbot"].pk]
    assert client.get(reverse("pfe:affectation")).status_code == 403

    client.logout()
    connecter(client, resp)
    page = client.get(reverse("pfe:affectation")).content.decode()
    assert "Simulation" in page and "Yasmine Belaid" in page
    cloturer(classique)
    client.post(reverse("pfe:lancer_affectation"), {"campagne": classique.pk, "filiere": isi.pk})
    assert Affectation.objects.get().confirmee is False
    client.post(reverse("pfe:publier_affectation"), {"campagne": classique.pk, "filiere": isi.pk})
    assert Affectation.objects.get().confirmee is True

    client.logout()
    connecter(client, yasmine)
    page = client.get(reverse("pfe:voeux")).content.decode()
    assert "Sujet affecté" in page and "Déposer un recours" in page
    r = client.post(reverse("pfe:deposer_recours"), {"motif": "Nous préférons un autre sujet pour des raisons de stage."})
    assert r.status_code == 302


def test_ecrans_plan_action_recours_et_binomes_encadres(client, classique, isi, publie, resp, ens1):
    vd = EnseignantFactory()
    donner_role(vd, "VICE_DOYEN")
    connecter(client, vd)
    r = client.get(reverse("pfe:plan_action"))
    assert "Quotas de sujets" in r.content.decode()
    ligne_isi = next(ligne for ligne in r.context["lignes"] if ligne["filiere"] == isi)
    assert ligne_isi["binomes"] == 4  # a binôme of deux members Account a fois
    assert ligne_isi["publies"] == 3 and ligne_isi["places"] == 4 and ligne_isi["couverture"] is True
    client.post(reverse("pfe:plan_action"), {"campagne": classique.pk, f"quota_{isi.pk}": "4"})
    assert classique.quotas.get().nb_sujets == 4

    client.logout()
    b = publie["A"]
    recours = sc.deposer_recours(b, "Motif suffisamment long pour être examiné par la filière.", b.etudiants[0])
    connecter(client, resp)
    assert "Groupe" in client.get(reverse("pfe:recours")).content.decode()
    r = client.post(reverse("pfe:traiter_recours", args=[recours.pk]), {"decision": "rejeter", "reponse": "Maintenu."})
    assert r.status_code == 302 and statut_de(recours) == StatutRecours.REJETE

    client.logout()
    connecter(client, ens1)
    page = client.get(reverse("pfe:binomes_encadres")).content.decode()
    assert "Détection de fraude" in page and "Yasmine" in page


def test_lancement_hors_portee_refuse(client, classique, isi, phy, scenario, resp):
    cloturer(classique)
    connecter(client, resp)  # responsable of M2-ISI only
    r = client.post(reverse("pfe:lancer_affectation"), {"campagne": classique.pk, "filiere": phy.pk})
    assert r.status_code == 403
    r = client.post(reverse("pfe:publier_affectation"), {"campagne": classique.pk})
    assert r.status_code == 403
    assert not LancementAffectation.objects.exists()


def test_cloture_anticipee_par_le_chef(client, classique, chef_mi):
    connecter(client, chef_mi)
    client.post(reverse("pfe:cloturer_campagne", args=[classique.pk]))
    classique.refresh_from_db()
    assert classique.etat == "CLOTUREE"
