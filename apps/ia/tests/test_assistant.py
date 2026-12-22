"""Assistant : réponses locales, Gemini avec outils, repli en cas de panne, quota et vie privée."""

import urllib.error

import pytest
from django.urls import reverse
from django.utils import translation

from apps.accounts.tests.factories import MOT_DE_PASSE
from apps.core.models import ParametrePlateforme
from apps.ia.facade import FacadeIA
from apps.ia.models import AppelIA, EntreeBaseConnaissances
from apps.ia.outils import OUTILS, outils_pour
from apps.ia.strategies import StrategieChatbot

pytestmark = pytest.mark.django_db


def repondre(question, user, historique=()):
    return FacadeIA().repondre_question(question, user, historique)


# --- Sans Gemini ---------------------------------------------------------------------


@pytest.mark.parametrize("question, extrait", [
    ("J'ai oublié mon mot de passe", "Mot de passe oublié"),
    ("comment je fais un binome", "Mon binôme"),
    ("comment sont affectés les sujets", "ordre de mérite"),
    ("je veux faire un recours", "7 jours"),
    ("je suis payé pendant le stage ?", "RIB"),
    ("qui signe la convention", "signée par la faculté"),
    ("كيف أشكل ثنائيا", "ثنائيّي"),
])
def test_reponse_locale_tiree_du_reglement(lina, question, extrait):
    resultat = repondre(question, lina)
    assert extrait in resultat.explication and resultat.modele == "local" and resultat.sources


def test_les_parametres_de_la_plateforme_sont_a_jour_dans_la_reponse(lina):
    ParametrePlateforme.objects.filter(pk="nb_max_voeux").update(valeur="8")
    assert "jusqu'à 8 sujets" in repondre("Comment classer mes vœux ?", lina).explication


def test_reponse_locale_sur_la_situation_de_l_utilisateur(dossier, lina, ens1, meriem):
    resultat = repondre("Où en est mon projet ?", lina)
    assert dossier.titre in resultat.explication and reverse("suivi:mon_projet") in resultat.explication
    assert dossier.titre in repondre("Où en sont mes projets encadrés ?", ens1).explication
    assert dossier.titre not in repondre("Où en est mon projet ?", meriem).explication


def test_question_incomprise_propose_des_questions_proches(lina):
    resultat = repondre("je cherche un sujet blockchain", lina)
    assert not resultat.est_fiable() and resultat.details[0]["suggestions"]
    assert repondre("capitale du Japon", lina).details[0]["suggestions"] == []


def test_une_entree_desactivee_n_est_plus_utilisee(lina):
    EntreeBaseConnaissances.objects.filter(question__startswith="Comment déposer un recours").update(active=False)
    assert "un seul recours par campagne" not in repondre("Comment déposer un recours ?", lina).explication


# --- Outils ------------------------------------------------------------------------------


def test_outils_selon_le_profil(lina, ens1, admin_plateforme):
    noms = lambda u: {o.nom for o in outils_pour(u)}  # noqa: E731
    assert "mon_projet" in noms(lina) and "projets_encadres" not in noms(lina)
    assert "projets_encadres" in noms(ens1) and "mon_projet" not in noms(ens1)
    assert noms(admin_plateforme) == {"taches_et_echeances", "campagnes_pfe", "bibliotheque_pfe"}


@pytest.mark.parametrize("langue", ["fr", "ar"])
def test_aucun_outil_ne_donne_de_nom_ni_d_email(dossier, lina, omar, ens1, langue):
    with translation.override(langue):
        for user in (lina, ens1):
            for outil in outils_pour(user):
                sortie = str(outil.executer(user, "").pour_modele())
                for secret in ("Lina", "Haddad", "Omar", "Saidi", "Yacine", "Larbi", "@"):
                    assert secret not in sortie, outil.nom


def test_declarations_uniques_et_questions_types_dans_les_deux_langues():
    assert len({o.nom for o in OUTILS}) == len(OUTILS)
    for outil in OUTILS:
        assert outil.question_type("fr") != outil.question_type("ar")
        assert outil.declaration()["description"]


# --- Avec Gemini ----------------------------------------------------------------------------


def test_gemini_consulte_un_outil_puis_repond(gemini, dossier, lina):
    gemini.outil("mon_projet").texte("Votre projet avance bien.")
    resultat = repondre("Où en est mon projet ?", lina)
    assert resultat.explication == "Votre projet avance bien." and resultat.modele == "modele-a"
    assert resultat.sources == ["Votre projet"]

    premiere, seconde = (r["corps"] for r in gemini.requetes)
    assert premiere["store"] is False
    assert "mon_projet" in {f["name"] for f in premiere["tools"][0]["functionDeclarations"]}
    question, appel, retour = seconde["contents"]
    assert appel["parts"][0]["thoughtSignature"] == "signature"  # exigée par Gemini au tour suivant
    assert retour["parts"][0]["functionResponse"]["id"] == "a1"
    assert dossier.titre in str(retour["parts"][0]["functionResponse"]["response"])
    # La clé ne voyage que dans l'en-tête, jamais dans l'adresse (elle finirait dans des journaux)
    assert "cle-secrete" not in gemini.requetes[0]["url"] and "cle-secrete" not in gemini.envoye
    assert gemini.requetes[0]["entetes"]["X-goog-api-key"] == "cle-secrete"


def test_un_outil_reserve_a_un_autre_profil_n_est_pas_execute(gemini, dossier, lina):
    gemini.outil("projets_encadres").texte("Je ne peux pas consulter cela.")
    repondre("Montre les projets encadrés", lina)
    assert gemini.requetes[1]["corps"]["contents"][-1]["parts"][0]["functionResponse"]["response"] == {"erreur": "outil inconnu"}


def test_boucle_d_outils_limitee(gemini, dossier, lina):
    for _i in range(StrategieChatbot.TOURS_MAX - 1):
        gemini.outil("mon_projet")
    gemini.texte("Voilà.")
    assert repondre("Où en est mon projet ?", lina).explication == "Voilà."
    assert gemini.requetes[-1]["corps"]["toolConfig"]["functionCallingConfig"]["mode"] == "NONE"
    assert gemini.requetes[0]["corps"]["toolConfig"]["functionCallingConfig"]["mode"] == "AUTO"


def test_rien_de_personnel_ne_part_vers_google(gemini, dossier, lina, omar, ens1):
    gemini.outil("mon_projet").texte("ok")
    repondre("Je suis Lina Haddad, mon mail est lina@univ.dz et mon numéro 0550123456", lina,
             [{"role": "utilisateur", "texte": "Bonjour, c'est Lina"}, {"role": "assistant", "texte": "Bonjour"}])
    for secret in ("Lina", "Haddad", "univ.dz", "0550123456", "Omar", "Saidi", "Larbi", lina.email, ens1.email):
        assert secret not in gemini.envoye, secret


def test_les_extraits_du_reglement_accompagnent_la_question(gemini, lina):
    gemini.texte("Vous avez 7 jours.")
    resultat = repondre("Comment déposer un recours ?", lina)
    consigne = gemini.requetes[0]["corps"]["systemInstruction"]["parts"][0]["text"]
    assert "un binôme ne peut déposer qu'un seul recours" in consigne and reverse("pfe:voeux") in consigne
    assert resultat.sources == ["Comment déposer un recours ?"]


# --- Pannes : l'assistant répond quand même ---------------------------------------------------


@pytest.mark.parametrize("statut, message, details, code, nb_essais", [
    (429, "Quota exceeded", [{"retryDelay": "17s"}], "quota", 2),
    (404, "model not found", [], "modele", 2),
    (503, "overloaded", [], "service", 2),
    (400, "API key not valid", [{"reason": "API_KEY_INVALID"}], "cle_refusee", 1),
    (401, "invalid credentials", [], "cle_refusee", 1),
    (400, "User location is not supported for the API use.", [], "region", 1),
])
def test_repli_local_selon_la_panne(gemini, lina, statut, message, details, code, nb_essais):
    for _i in range(nb_essais):
        gemini.erreur(statut, message, details)
    resultat = repondre("Comment déposer un recours ?", lina)
    assert "7 jours" in resultat.explication and resultat.modele == "local"
    assert resultat.details == [{"indisponible": code}] and len(gemini.requetes) == nb_essais
    appel = AppelIA.objects.get()
    assert not appel.reussi and appel.erreur == code and "cle-secrete" not in appel.detail


def test_un_modele_epuise_laisse_la_place_au_suivant(gemini, lina):
    gemini.erreur(429, "Quota exceeded").texte("Réponse du second.").texte("Encore lui.")
    assert repondre("Bonjour, une question", lina).modele == "modele-b"
    assert repondre("Une autre question", lina).modele == "modele-b"
    assert ["modele-a" in r["url"] for r in gemini.requetes] == [True, False, False]  # modele-a est mis en pause


def test_reseau_coupe(gemini, lina):
    gemini._ajouter(urllib.error.URLError("réseau injoignable"))
    assert repondre("Comment déposer un recours ?", lina).details == [{"indisponible": "reseau"}]
    assert repondre("Comment déposer un recours ?", lina).details == [{"indisponible": "reseau"}]
    assert len(gemini.requetes) == 1  # on ne fait pas attendre chaque question pendant la coupure


def test_reponse_bloquee_ou_vide(gemini, lina):
    gemini.texte("", finishReason="SAFETY").texte("")
    assert repondre("Comment déposer un recours ?", lina).details == [{"indisponible": "bloque"}]
    assert repondre("Comment déposer un recours ?", lina).details == [{"indisponible": "vide"}]


def test_quota_quotidien_par_utilisateur(gemini, lina, omar):
    ParametrePlateforme.objects.filter(pk="ia_quota_quotidien").update(valeur="2")
    gemini.texte("1").texte("2").texte("3")
    repondre("Question une", lina), repondre("Question deux", lina)
    refus = repondre("Comment déposer un recours ?", lina)
    assert refus.details == [{"indisponible": "quota_utilisateur"}] and "7 jours" in refus.explication
    assert repondre("Question une", omar).explication == "3"


# --- Vues ---------------------------------------------------------------------------------------


def test_conversation_complete(client, lina):
    client.login(username=lina.email, password=MOT_DE_PASSE)
    page = client.get(reverse("dashboard:accueil")).content.decode()
    assert "data-assistant" in page and "Google Gemini" not in page  # sans clé, on ne promet pas Gemini

    reponse = client.post(reverse("ia:question"), {"question": "Comment déposer un recours ?"}).json()
    assert reponse["role"] == "assistant" and "7 jours" in reponse["texte"] and not reponse["gemini"]
    assert reponse["note"] == ""
    messages = client.get(reverse("ia:conversation")).json()["messages"]
    assert [m["role"] for m in messages] == ["utilisateur", "assistant"]
    client.post(reverse("ia:effacer"))
    assert client.get(reverse("ia:conversation")).json()["messages"] == []


def test_une_panne_est_expliquee_a_l_utilisateur(client, gemini, lina):
    client.login(username=lina.email, password=MOT_DE_PASSE)
    assert "Google Gemini" in client.get(reverse("dashboard:accueil")).content.decode()
    gemini.erreur(503).erreur(503)
    reponse = client.post(reverse("ia:question"), {"question": "Comment déposer un recours ?"}).json()
    assert "indisponible" in reponse["note"]


def test_questions_refusees(client, lina):
    assert client.post(reverse("ia:question"), {"question": "?"}).status_code == 302  # visiteur
    assert "data-assistant" not in client.get(reverse("login")).content.decode()
    client.login(username=lina.email, password=MOT_DE_PASSE)
    assert client.post(reverse("ia:question"), {"question": "  "}).status_code == 400
    assert client.post(reverse("ia:question"), {"question": "a" * 1001}).status_code == 400
    assert client.get(reverse("ia:question")).status_code == 405


def test_assistant_en_arabe(client, lina):
    client.login(username=lina.email, password=MOT_DE_PASSE)
    client.post(reverse("set_language"), {"language": "ar", "next": "/"})
    page = client.get(reverse("dashboard:accueil")).content.decode()
    assert "اطرح سؤالك" in page and "Posez votre question" not in page
    assert "حملة" in client.post(reverse("ia:question"), {"question": "متى تنتهي الحملة؟"}).json()["texte"]
