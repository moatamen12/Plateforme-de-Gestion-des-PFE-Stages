"""Suivi of project : ouverture of folder, deliverables, log, rencontres, messagerie, retards and archivage."""

import datetime

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from apps.accounts.tests.factories import MOT_DE_PASSE
from apps.notifications.models import Notification
from apps.suivi import services
from apps.suivi.models import (
    ArchiveRapport,
    DossierProjet,
    StatutDossier,
    StatutLivrable,
    StatutRencontre,
    TypeLivrable,
)
from apps.stages.tests.conftest import doc  # noqa: F401  (fixture)

pytestmark = pytest.mark.django_db


def connecter(client, user):
    assert client.login(username=user.email, password=MOT_DE_PASSE)


# --- Ouverture automatique (event « affectation confirmée ») ---------------------


def test_dossier_ouvert_a_l_acceptation_startup(dossier, lina, ens1):
    assert dossier.encadrant == ens1 and dossier.statut == StatutDossier.EN_COURS
    titres = list(dossier.livrables.values_list("titre", flat=True))
    assert "Rapport final (mémoire)" in titres and "Business plan" in titres  # deliverables Startup en more
    assert dossier.rapport_final().type == TypeLivrable.RAPPORT
    assert dossier.journal is not None
    assert all(l.date_limite <= dossier.date_fin_prevue for l in dossier.livrables.all())
    assert Notification.objects.filter(destinataire=lina, titre="Votre espace projet est ouvert").exists()


def test_dossier_ouvert_a_la_publication_classique_et_suit_un_recours(db, isi, ens1, ens2, resp_isi):
    from apps.pfe import services as pfe
    from apps.pfe import services_classique as sc
    from apps.pfe.models import CampagneAffectation, StatutSujet, SujetPFE, TypeSujet
    from apps.accounts.tests.factories import EtudiantFactory

    aujourd_hui = timezone.localdate()
    c = CampagneAffectation.objects.create(annee_universitaire="2026-2027", type=TypeSujet.CLASSIQUE, capacite_max_sujet=2,
                                           date_ouverture=aujourd_hui - datetime.timedelta(days=9),
                                           date_cloture=aujourd_hui + datetime.timedelta(days=3))
    s1 = SujetPFE.objects.create(titre="S1", description="…", type=TypeSujet.CLASSIQUE, statut=StatutSujet.PUBLIE,
                                 annee_universitaire="2026-2027", enseignant=ens1, filiere=isi, campagne=c)
    s2 = SujetPFE.objects.create(titre="S2", description="…", type=TypeSujet.CLASSIQUE, statut=StatutSujet.PUBLIE,
                                 annee_universitaire="2026-2027", enseignant=ens2, filiere=isi, campagne=c)
    etu = EtudiantFactory(filiere=isi, moyenne=15)
    b = pfe.creer_binome(etu, c)
    sc.classer_voeux(b, [s1, s2], etu)
    c.cloturer()
    sc.lancer_affectation(c, isi, resp_isi)
    assert not DossierProjet.objects.exists()  # results provisoires : not again of folder
    sc.publier_affectation(c, isi, resp_isi)
    d = DossierProjet.objects.get(affectation__binome=b)
    assert d.encadrant == ens1
    recours = sc.deposer_recours(b, "Je souhaite changer de sujet pour une raison détaillée et sérieuse.", etu)
    sc.traiter_recours(recours, resp_isi, True, "Accepté.", s2)
    d.refresh_from_db()
    assert d.encadrant == ens2


# --- deliverables -------------------------------------------------------------------------


def test_depot_validation_et_corrections(dossier, lina, omar, ens1, doc):
    livrable = dossier.livrables.get(titre="Cahier des charges")
    v1 = services.deposer_version(livrable, doc("cdc-v1.pdf"), lina, "Première version")
    livrable.refresh_from_db()
    assert v1.numero == 1 and livrable.statut == StatutLivrable.DEPOSE
    assert Notification.objects.filter(destinataire=ens1, titre__contains="version 1").exists()
    with pytest.raises(PermissionDenied):  # seul l'encadrant décide
        services.valider_livrable(livrable, omar)
    with pytest.raises(ValidationError):
        services.demander_correction(livrable, ens1, "")
    services.demander_correction(livrable, ens1, "Précisez les acteurs du système.")
    livrable.refresh_from_db()
    assert livrable.statut == StatutLivrable.A_CORRIGER and livrable.commentaires.count() == 1
    v2 = services.deposer_version(livrable, doc("cdc-v2.pdf"), omar)
    assert v2.numero == 2
    services.valider_livrable(livrable, ens1)
    livrable.refresh_from_db()
    assert livrable.statut == StatutLivrable.VALIDE
    with pytest.raises(ValidationError):  # a deliverable validated is figé
        services.deposer_version(livrable, doc(), lina)
    assert dossier.calculer_avancement() > 0


def test_seuls_les_membres_deposent(dossier, meriem, ens1, doc):
    livrable = dossier.livrables.first()
    with pytest.raises(PermissionDenied):
        services.deposer_version(livrable, doc(), meriem)
    with pytest.raises(PermissionDenied):  # l'encadrant relit, il not dépose not
        services.deposer_version(livrable, doc(), ens1)


def test_livrable_ajoute_par_l_encadrant(dossier, lina, ens1, doc):
    from apps.suivi.models import Livrable

    nouveau = services.enregistrer_livrable(Livrable(dossier=dossier, titre="Maquettes", type=TypeLivrable.AUTRE,
                                                     date_limite=timezone.localdate()), ens1)
    assert Notification.objects.filter(destinataire=lina, titre__startswith="Nouveau livrable attendu").exists()
    with pytest.raises(PermissionDenied):
        services.enregistrer_livrable(Livrable(dossier=dossier, titre="X", type=TypeLivrable.AUTRE), lina)
    services.deposer_version(nouveau, doc(), lina)
    with pytest.raises(ValidationError):  # already of versions
        services.supprimer_livrable(nouveau, ens1)


# --- log and rencontres ------------------------------------------------------------------


def test_journal_de_bord(dossier, lina, ens1):
    services.ajouter_entree(dossier, lina, timezone.localdate(), "Modélisation UML", "Choix du SGBD")
    assert dossier.journal.entrees.count() == 1
    with pytest.raises(ValidationError):
        services.ajouter_entree(dossier, lina, timezone.localdate() + datetime.timedelta(days=2), "Futur")
    with pytest.raises(PermissionDenied):
        services.ajouter_entree(dossier, ens1, timezone.localdate(), "L'encadrant n'écrit pas le journal")


def test_rencontre_demandee_puis_confirmee_et_compte_rendu(dossier, lina, ens1):
    demain = timezone.now() + datetime.timedelta(days=1)
    r = services.planifier_rencontre(dossier, lina, {"date": demain, "mode": "EN_LIGNE",
                                                     "lieu_ou_lien": "https://meet.example/pfe"})
    assert r.statut == StatutRencontre.DEMANDEE
    assert Notification.objects.filter(destinataire=ens1, titre__startswith="Demande de rencontre").exists()
    services.confirmer_rencontre(r, ens1)
    services.rediger_compte_rendu(r, ens1, "Validation du diagramme de classes.")
    r.refresh_from_db()
    assert r.statut == StatutRencontre.TENUE and r.participants.count() == 3
    with pytest.raises(ValidationError):
        services.planifier_rencontre(dossier, ens1, {"date": timezone.now() - datetime.timedelta(hours=2),
                                                     "mode": "PRESENTIEL"})


# --- Messagerie --------------------------------------------------------------------------------


def test_messagerie_projet_et_directe(client, dossier, lina, omar, ens1, meriem):
    services.envoyer_message(lina, "Bonjour Monsieur, voici notre planning.", dossier=dossier)
    assert services.nb_messages_non_lus(ens1) == 1 and services.nb_messages_non_lus(omar) == 1
    with pytest.raises(PermissionDenied):
        services.envoyer_message(meriem, "Je ne suis pas du projet", dossier=dossier)
    services.envoyer_message(meriem, "Bonjour Lina", destinataire=lina)
    fils = services.conversations(lina)
    assert {f["type"] for f in fils} == {"dossier", "direct"}

    connecter(client, ens1)
    assert client.get(reverse("notifications:compteurs")).json()["messages"] == 1
    assert client.get(reverse("suivi:discussion_dossier", args=[dossier.pk])).status_code == 200
    assert services.nb_messages_non_lus(ens1) == 0  # lu à l'ouverture
    client.post(reverse("suivi:discussion_dossier", args=[dossier.pk]), {"contenu": "Bien reçu."})
    assert services.nb_messages_non_lus(lina) == 2  # the Response + the message direct of Meriem
    r = client.get(reverse("suivi:contacts"), {"q": "Meriem"})
    assert r.json()["resultats"][0]["nom"] == meriem.nom_complet


def test_conversation_directe_ouverte_et_marquee_lue(client, lina, omar, meriem):
    services.envoyer_message(meriem, "Bonjour Lina", destinataire=lina)
    services.envoyer_message(omar, "Un autre fil", destinataire=lina)
    connecter(client, lina)
    with CaptureQueriesContext(connection) as requetes:
        page = client.get(reverse("suivi:discussion_directe", args=[meriem.pk]))
    assert page.status_code == 200 and "Bonjour Lina" in page.content.decode()
    assert services.nb_messages_non_lus(lina) == 1  # seul le fil ouvert est lu
    # MySQL refuse un UPDATE dont la sous-requête relit la même table ; SQLite l'accepte, d'où ce contrôle
    maj = [r["sql"] for r in requetes if r["sql"].startswith("UPDATE") and "messagedestinataire" in r["sql"]]
    assert maj and not any("SELECT" in sql for sql in maj)


# --- Retards ------------------------------------------------------------------------------------


def test_suivi_quotidien_retard_et_rappels(dossier, lina, ens1):
    livrable = dossier.livrables.get(titre="Cahier des charges")
    livrable.date_limite = timezone.localdate() - datetime.timedelta(days=1)
    livrable.save()
    resume = services.suivi_quotidien()
    dossier.refresh_from_db()
    assert dossier.statut == StatutDossier.EN_RETARD and resume["en_retard"] == 1
    assert Notification.objects.filter(destinataire=ens1, titre__startswith="Projet en retard").exists()
    livrable.date_limite = timezone.localdate() + datetime.timedelta(days=3)
    livrable.save()
    resume = services.suivi_quotidien()
    dossier.refresh_from_db()
    assert dossier.statut == StatutDossier.EN_COURS and resume["rappels"] >= 1
    assert Notification.objects.filter(destinataire=lina, titre__startswith="Échéance dans 3 jours").exists()


# --- Archivage -----------------------------------------------------------------------------------


def _rapport_valide(dossier, lina, ens1, doc):
    rapport = dossier.rapport_final()
    services.deposer_version(rapport, doc("memoire.pdf"), lina)
    services.valider_livrable(rapport, ens1)
    return rapport


def test_archivage_conforme_et_resoumission(dossier, lina, ens1, biblio, doc):
    rapport = _rapport_valide(dossier, lina, ens1, doc)
    assert not services.rapports_a_archiver().exists()  # project not again soutenu
    DossierProjet.objects.filter(pk=dossier.pk).update(statut=StatutDossier.SOUTENU)
    assert list(services.rapports_a_archiver()) == [dossier]

    with pytest.raises(ValidationError):
        services.archiver_rapport(dossier, biblio, False, "")
    services.archiver_rapport(dossier, biblio, False, "Page de garde non conforme au modèle.")
    rapport.refresh_from_db()
    assert rapport.statut == StatutLivrable.A_CORRIGER
    assert Notification.objects.filter(destinataire=lina, titre__contains="non conforme").exists()

    services.deposer_version(rapport, doc("memoire-v2.pdf"), lina)
    services.valider_livrable(rapport, ens1)
    archive = services.archiver_rapport(dossier, biblio, True, resume="Résumé.", mots_cles="Django, IA")
    assert archive.reference.startswith("BIB-PFE-2027-") and archive.liste_mots_cles == ["Django", "IA"]
    with pytest.raises(ValidationError):
        services.archiver_rapport(dossier, biblio, True)
    assert ArchiveRapport.objects.filter(dossier=dossier).count() == 2


# --- Vues ---------------------------------------------------------------------------------------------


def test_pages_du_suivi(client, dossier, lina, ens1, resp_isi, meriem, biblio, doc):
    livrable = dossier.livrables.first()
    services.deposer_version(livrable, doc(), lina)
    connecter(client, lina)
    assert client.get(reverse("suivi:mon_projet")).url == reverse("suivi:dossier", args=[dossier.pk])
    for onglet in ("livrables", "journal", "rencontres"):
        assert client.get(reverse("suivi:dossier", args=[dossier.pk]), {"onglet": onglet}).status_code == 200
    assert client.get(reverse("suivi:livrable", args=[livrable.pk])).status_code == 200
    r = client.get(reverse("suivi:exporter_journal", args=[dossier.pk]))
    assert r["Content-Type"] == "application/pdf"
    for nom in ("suivi:messagerie", "suivi:archives"):
        assert client.get(reverse(nom)).status_code == 200

    client.logout()
    connecter(client, ens1)
    assert client.get(reverse("suivi:projets")).status_code == 200
    assert client.get(reverse("suivi:creer_livrable", args=[dossier.pk])).status_code == 200
    client.logout()
    connecter(client, resp_isi)
    assert client.get(reverse("suivi:projets_filiere")).status_code == 200
    assert client.get(reverse("suivi:dossier", args=[dossier.pk])).status_code == 200  # consultation
    client.logout()
    connecter(client, meriem)
    assert client.get(reverse("suivi:dossier", args=[dossier.pk])).status_code == 403
    assert client.get(reverse("suivi:livrable", args=[livrable.pk])).status_code == 403
    client.logout()
    connecter(client, biblio)
    assert client.get(reverse("suivi:a_archiver")).status_code == 200
