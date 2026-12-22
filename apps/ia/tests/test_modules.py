"""Doublons, pertinence, risque de retard, résumés, alertes et administration."""

import datetime
import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.urls import reverse
from django.utils import timezone

from apps.accounts.tests.factories import MOT_DE_PASSE
from apps.core.documents import enregistrer_document
from apps.core.models import JournalAudit, ParametrePlateforme
from apps.ia.facade import FacadeIA
from apps.ia.models import AppelIA, EntreeBaseConnaissances
from apps.ia.services import alerter_risques
from apps.notifications.models import Notification
from apps.pfe import services as pfe
from apps.pfe.models import StatutSujet, SujetPFE, TypeSujet
from apps.suivi import services as suivi
from apps.suivi.models import DossierProjet, StatutLivrable

pytestmark = pytest.mark.django_db

RAPPORT = """Résumé
Ce mémoire présente une plateforme de détection de la fraude bancaire. La solution repose sur un modèle de gradient \
boosting entraîné sur des transactions anonymisées. Les essais montrent une précision de 94 % sur la fraude bancaire.
Mots-clés : fraude, banque

Introduction
Lina Haddad remercie son encadrant. La fraude bancaire coûte cher aux banques et aux clients. Le modèle de gradient \
boosting apprend à partir des transactions. Chaque transaction reçoit un score de fraude bancaire."""


def connecter(client, user):
    assert client.login(username=user.email, password=MOT_DE_PASSE)


def pdf(texte, user, nom="memoire.pdf"):
    from reportlab.pdfgen import canvas

    tampon = io.BytesIO()
    page = canvas.Canvas(tampon)
    for i, ligne in enumerate(texte.split("\n")):
        for j in range(0, len(ligne), 95):
            page.drawString(40, 800 - 16 * i - 12 * (j // 95) - 60 * (i > 1), ligne[j:j + 95])
    page.save()
    return enregistrer_document(SimpleUploadedFile(nom, tampon.getvalue(), "application/pdf"), user)


# --- Sujets similaires --------------------------------------------------------------------


@pytest.fixture
def fraude(campagne, ens1, isi):
    return SujetPFE.objects.create(
        titre="Détection de fraude bancaire par apprentissage automatique", type=TypeSujet.STARTUP,
        description="Repérer les transactions frauduleuses par carte bancaire.", technologies="Python, XGBoost",
        statut=StatutSujet.PUBLIE, annee_universitaire="2026-2027", enseignant=ens1, filiere=isi, campagne=campagne)


def test_doublons_signales_au_dessus_du_seuil(fraude, sujet_publie):
    facade = FacadeIA()
    proche = facade.detecter_doublons("Repérer la fraude bancaire", "Transactions frauduleuses", "Python")
    assert proche.est_fiable() and proche.details[0]["titre"] == fraude.titre
    assert not facade.detecter_doublons("Irrigation des palmeraies", "Capteurs d'humidité").details
    assert not facade.detecter_doublons(fraude.titre, fraude.description, ignorer=fraude.pk).details  # pas avec lui-même
    ParametrePlateforme.objects.filter(pk="ia_seuil_similarite").update(valeur="0.99")
    assert not facade.detecter_doublons("Repérer la fraude bancaire").details


def test_doublons_pendant_la_saisie_et_a_la_validation(client, fraude, ens1, isi, campagne, resp_isi, lina):
    donnees = {"titre": "Détection de la fraude bancaire", "description": "Cartes bancaires", "technologies": ""}
    connecter(client, ens1)
    assert client.post(reverse("ia:sujets_similaires"), donnees).json()["sujets"][0]["titre"] == fraude.titre
    assert client.post(reverse("ia:sujets_similaires"), {"titre": "Court"}).json() == {"sujets": []}
    SujetPFE.objects.create(titre="Fraude bancaire et apprentissage automatique", description="Transactions bancaires",
                            type=TypeSujet.STARTUP, statut=StatutSujet.PROPOSE, annee_universitaire="2026-2027",
                            enseignant=ens1, filiere=isi, campagne=campagne)
    connecter(client, resp_isi)
    assert "1 sujet similaire" in client.get(reverse("pfe:validation_sujets")).content.decode()
    connecter(client, lina)
    assert client.post(reverse("ia:sujets_similaires"), donnees).status_code == 403


# --- Pertinence des candidatures --------------------------------------------------------------


def test_candidatures_classees_sans_decider(client, binome_lina, lina, omar, meriem, campagne, fraude, sujet_publie, ens1):
    faible = pfe.postuler(binome_lina, sujet_publie, "Bonjour, je suis intéressé par ce sujet, merci beaucoup.", lina)
    binome = pfe.creer_binome(meriem, campagne)
    forte = pfe.postuler(binome, fraude, (
        "La détection de fraude bancaire par apprentissage automatique me passionne : j'ai déjà comparé XGBoost et des "
        "réseaux de neurones sur des transactions par carte bancaire, en Python, avec une validation croisée et une étude "
        "des faux positifs. Je souhaite poursuivre ce travail et livrer un prototype exploitable par une banque locale."),
        meriem)
    classees = FacadeIA().classer_candidatures([faible, forte], ens1)
    assert [c for c, _r in classees] == [forte, faible]
    assert all(0 <= r.score <= 1 and sum(d["poids"] for d in r.details) in (99, 100, 101) for _c, r in classees)
    faible.refresh_from_db()
    assert faible.statut == "DEPOSEE"

    connecter(client, ens1)
    par_pertinence = client.get(reverse("pfe:candidatures_recues")).content.decode()
    par_date = client.get(reverse("pfe:candidatures_recues"), {"tri": "date"}).content.decode()
    assert "Pertinence" in par_pertinence
    assert par_pertinence.index(fraude.titre) < par_pertinence.index(sujet_publie.titre)
    assert par_date.index(sujet_publie.titre) < par_date.index(fraude.titre)
    assert client.get(reverse("pfe:candidatures_recues"), {"onglet": "traitees"}).status_code == 200


# --- Risque de retard ----------------------------------------------------------------------------


def _mettre_en_difficulte(dossier):
    il_y_a = timezone.now() - datetime.timedelta(days=60)
    DossierProjet.objects.filter(pk=dossier.pk).update(
        date_creation=il_y_a, derniere_activite=timezone.now() - datetime.timedelta(days=30),
        date_fin_prevue=timezone.localdate() + datetime.timedelta(days=30))
    dossier.livrables.update(date_limite=timezone.localdate() - datetime.timedelta(days=5))
    dossier.refresh_from_db()


def test_risque_faible_au_debut_eleve_quand_tout_s_arrete(dossier):
    facade = FacadeIA()
    assert facade.predire_retard(dossier).niveau == "faible"
    _mettre_en_difficulte(dossier)
    risque = facade.predire_retard(dossier)
    assert risque.niveau == "eleve" and risque.score <= 1
    assert "en retard" in risque.explication and "journal de bord vide" in risque.explication


def test_alerte_hebdomadaire_a_l_encadrant(dossier, ens1, lina):
    assert alerter_risques() == 0
    _mettre_en_difficulte(dossier)
    assert alerter_risques() == 1 and alerter_risques() == 0  # pas deux fois dans la semaine
    alerte = Notification.objects.get(titre__startswith="Risque de retard élevé")
    assert alerte.destinataire_id == ens1.pk and alerte.lien == reverse("suivi:dossier", args=[dossier.pk])
    Notification.objects.filter(pk=alerte.pk).update(date_creation=timezone.now() - datetime.timedelta(days=8))
    assert alerter_risques() == 1


def test_risque_visible_par_l_encadrant_seulement(client, dossier, ens1, lina):
    _mettre_en_difficulte(dossier)
    connecter(client, ens1)
    assert "Élevé" in client.get(reverse("suivi:projets")).content.decode()
    assert "Risque élevé" in client.get(reverse("suivi:dossier", args=[dossier.pk])).content.decode()
    connecter(client, lina)
    assert "Risque de retard" not in client.get(reverse("suivi:dossier", args=[dossier.pk])).content.decode()


# --- Résumé des rapports ----------------------------------------------------------------------------


def test_resume_local_reprend_celui_des_auteurs(lina):
    resultat = FacadeIA().resumer_document(pdf(RAPPORT, lina), lina)
    assert resultat.est_fiable() and resultat.modele == "local"
    assert resultat.explication.startswith("Ce mémoire présente") and "Introduction" not in resultat.explication
    assert "fraude bancaire" in resultat.sources


def test_documents_illisibles_expliques(lina, doc):
    facade = FacadeIA()
    assert not facade.resumer_document(pdf("Vide", lina), lina).est_fiable()
    assert not facade.resumer_document(doc("faux.pdf"), lina).est_fiable()  # contenu qui n'est pas un vrai PDF


def test_un_rapport_ne_part_chez_google_que_si_l_administrateur_l_autorise(gemini, lina):
    document = pdf(RAPPORT, lina)
    assert FacadeIA().resumer_document(document, lina).modele == "local" and not gemini.requetes

    ParametrePlateforme.objects.filter(pk="ia_documents_externes").update(valeur="1")
    gemini.texte('{"resume": "Une plateforme contre la fraude.", "mots_cles": ["fraude", "banque"]}')
    resultat = FacadeIA().resumer_document(document, lina)
    assert resultat.explication == "Une plateforme contre la fraude." and resultat.sources == ["fraude", "banque"]
    assert "gradient" in gemini.envoye and "Lina" not in gemini.envoye and "Haddad" not in gemini.envoye
    assert FacadeIA().resumer_document(document, lina).explication == resultat.explication
    assert len(gemini.requetes) == 1  # servi par le cache


def test_resume_local_si_gemini_repond_mal(gemini, lina):
    ParametrePlateforme.objects.filter(pk="ia_documents_externes").update(valeur="1")
    gemini.texte("pas du JSON")
    assert FacadeIA().resumer_document(pdf(RAPPORT, lina), lina).explication.startswith("Ce mémoire présente")


def test_resume_a_la_demande_et_prerempli_a_l_archivage(client, dossier, lina, ens1, meriem, biblio, doc):
    rapport = dossier.rapport_final()
    version = suivi.deposer_version(rapport, pdf(RAPPORT, lina), lina)
    connecter(client, lina)
    donnees = client.get(reverse("suivi:resumer_version", args=[version.pk])).json()
    assert donnees["fiable"] and donnees["resume"].startswith("Ce mémoire")
    connecter(client, meriem)
    assert client.get(reverse("suivi:resumer_version", args=[version.pk])).status_code == 403

    suivi.valider_livrable(rapport, ens1)
    DossierProjet.objects.filter(pk=dossier.pk).update(statut="SOUTENU")
    connecter(client, biblio)
    adresse = reverse("suivi:archiver", args=[dossier.pk])
    assert client.get(adresse).context["form"].initial["resume"].startswith("Ce mémoire")
    # Un document illisible ne remplit pas le résumé avec un message d'erreur
    rapport.statut = StatutLivrable.A_CORRIGER
    rapport.save()
    suivi.deposer_version(rapport, doc("illisible.pdf"), lina)
    suivi.valider_livrable(rapport, ens1)
    assert "resume" not in client.get(adresse).context["form"].initial


# --- Administration et commandes ------------------------------------------------------------------------


def test_administration_reservee(client, lina, admin_plateforme):
    for nom in ("ia:administration", "ia:ajouter_entree"):
        connecter(client, lina)
        assert client.get(reverse(nom)).status_code == 403
        connecter(client, admin_plateforme)
        assert client.get(reverse(nom)).status_code == 200


def test_gestion_des_reponses_officielles(client, admin_plateforme):
    connecter(client, admin_plateforme)
    donnees = {"categorie": "STAGE", "question": "Où déposer la convention papier ?", "reponse": "Au bureau 12.",
               "question_ar": "", "reponse_ar": "", "mots_cles": "guichet", "active": "on"}
    client.post(reverse("ia:ajouter_entree"), donnees)
    entree = EntreeBaseConnaissances.objects.get(question=donnees["question"])
    assert "bureau 12" in FacadeIA().repondre_question("où déposer la convention papier", admin_plateforme).explication

    adresse = reverse("ia:modifier_entree", args=[entree.pk])
    assert "Paramètre inconnu" in client.post(adresse, {**donnees, "reponse": "{inconnu}"}).content.decode()
    assert "en arabe" in client.post(adresse, {**donnees, "question_ar": "سؤال"}).content.decode()
    client.post(adresse, {**donnees, "reponse": "Au bureau 14."})
    assert "bureau 14" in client.get(reverse("ia:administration"), {"q": "guichet"}).content.decode()
    client.post(reverse("ia:supprimer_entree", args=[entree.pk]))
    assert not EntreeBaseConnaissances.objects.filter(pk=entree.pk).exists()
    assert JournalAudit.objects.filter(action="FAQ_MODIFIEE").count() == 3


def test_test_de_connexion_sans_montrer_la_cle(client, gemini, admin_plateforme):
    connecter(client, admin_plateforme)
    gemini.texte("prêt").erreur(404, "models/modele-b is not found")
    page = client.post(reverse("ia:tester"), follow=True).content.decode()
    assert "Le modèle répond." in page and "Modèle Gemini introuvable" in page and "cle-secrete" not in page
    assert AppelIA.objects.filter(fonction="TEST").count() == 2


def test_commande_tester_ia(gemini, settings, capsys):
    gemini.texte("prêt").texte("prêt")
    call_command("tester_ia")
    assert capsys.readouterr().out.count("Le modèle répond.") == 2
    settings.GEMINI_API_KEY = ""
    with pytest.raises(CommandError):
        call_command("tester_ia")
    assert "GEMINI_API_KEY" in capsys.readouterr().out


def test_base_de_connaissances_installee_et_complete():
    entrees = list(EntreeBaseConnaissances.objects.all())
    assert len(entrees) >= 20
    for e in entrees:
        assert e.question_ar and e.reponse_ar and "{" not in e.reponse_pour("fr") + e.reponse_pour("ar"), e.question
