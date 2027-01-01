"""the commande seed_demo remplit each cas d'usage, and reste relançable without doublon."""

from collections import Counter

import pytest
from django.apps import apps
from django.core import mail
from django.core.management import call_command
from django.db import transaction
from django.utils import timezone

pytestmark = pytest.mark.django_db

# values qu'none scénario not can produire honnêtement
SANS_DEMO = {
    "accounts.AgentAdministratif.service",  # stages et scolarité : rôles tenus par des enseignants
    "ia.AppelIA.fonction",  # the appels réels à Gemini : the démo n'en invente not
    "stages.PieceJustificative.type",  # pièces facultatives
    "suivi.DossierProjet.statut",  # « Terminé » n'is posé by none traitement
}


@pytest.fixture(scope="module")
def demo(django_db_setup, django_db_blocker):
    """database remplie deux fois of suite, commune to the tests of module (the commande prend quelques secondes)."""
    with django_db_blocker.unblock(), transaction.atomic():
        call_command("seed_demo", "--force", verbosity=0)
        premier = _comptages()
        call_command("seed_demo", "--force", verbosity=0)
        yield premier
        transaction.set_rollback(True)


def _modeles():
    return [m for m in apps.get_models() if m.__module__.startswith("apps.")]


def _comptages():
    return {m._meta.label: m.objects.count() for m in _modeles()}


def _taches(local):
    from apps.accounts.models import Utilisateur
    from apps.pfe.taches import taches_pour
    from apps.soutenances.taches import taches_soutenances
    from apps.stages.taches import taches_stages
    from apps.suivi.taches import taches_suivi

    user = Utilisateur.objects.get(email=f"{local}@pfe.local")
    return [t["texte"] for t in taches_pour(user) + taches_stages(user) + taches_suivi(user) + taches_soutenances(user)]


def test_relance_sans_doublon(demo):
    assert _comptages() == demo


def test_chaque_table_et_chaque_statut_ont_un_exemple(demo):
    vides = [m._meta.label for m in _modeles() if not m.objects.exists() and m._meta.label != "ia.AppelIA"]
    assert not vides
    manquants = {}
    for modele in _modeles():
        for champ in modele._meta.local_fields:
            cle = f"{modele._meta.label}.{champ.name}"
            if champ.choices and cle not in SANS_DEMO:
                presents = Counter(modele.objects.values_list(champ.name, flat=True))
                if absents := [valeur for valeur, _libelle in champ.flatchoices if valeur not in presents]:
                    manquants[cle] = absents
    assert not manquants


@pytest.mark.parametrize("local", [
    "admin", "doyen", "vicedoyen", "chef.mi", "resp.isi", "resp.rsd", "chef.pc", "enseignant1", "enseignant3",
    "enseignant4", "incubateur", "stages", "biblio", "compta", "entreprise", "dahra", "etudiant3", "etudiant20",
    "etudiant22", "etudiant24", "etudiant28", "stagiaire7", "stagiaire8", "stagiaire13"])
def test_chaque_role_a_une_action_a_mener(demo, local):
    assert _taches(local)


def test_scenarios_des_premieres_phases_inchanges(demo):
    """Lina and Omar attendent always a Response, and the campagne classique reste ouverte."""
    from apps.pfe.models import CampagneAffectation, Candidature

    assert Candidature.objects.filter(binome__membres__etudiant__email="etudiant1@pfe.local", statut="DEPOSEE").exists()
    campagne = CampagneAffectation.objects.get(type="CLASSIQUE", annee_universitaire="2026-2027")
    assert campagne.etat == "OUVERTE" and campagne.date_cloture > timezone.localdate()


def test_historique_au_passe_et_sans_email(demo):
    from apps.core.models import JournalAudit, ParametrePlateforme
    from apps.notifications.models import Notification

    assert not mail.outbox
    assert not JournalAudit.objects.filter(date__gt=timezone.now()).exists()
    assert not Notification.objects.filter(date_creation__gt=timezone.now()).exists()
    # parameters changés the time of rejouer 2025-2026, puis rétablis
    assert not ParametrePlateforme.objects.filter(cle="date_fin_pfe", valeur__startswith="2026-06").exists()


def test_scenario_impossible_ignore_sans_bloquer_les_autres(monkeypatch):
    from django.core.exceptions import ValidationError

    from apps.core import demo as jeu

    def impossible():
        raise ValidationError("campagne clôturée")

    monkeypatch.setattr(jeu, "SCENARIOS", [("A", impossible), ("B", lambda: None), ("C", lambda: False)])
    assert jeu.remplir() == [("A", "ignoré : campagne clôturée"), ("B", "créé"), ("C", "déjà en place")]


def test_projet_affecte_sans_rappel_de_voeux(demo):
    """a binôme already affecté n'has more of vœux à classer, same if the campagne is ouverte."""
    assert not [t for t in _taches("etudiant18") if "vœux" in t]


@pytest.mark.parametrize("local", ["compta", "dahra", "enseignant2", "enseignant4", "enseignant5"])
def test_pages_sans_lien_interdit(demo, client, local):
    """Parcourt all the pages accessibles d'a Account : none lien not mène à a error."""
    import re

    from apps.accounts.models import Utilisateur

    client.force_login(Utilisateur.objects.get(email=f"{local}@pfe.local"))
    a_voir, vus, erreurs = [("/", "")], set(), []
    while a_voir:
        url, origine = a_voir.pop()
        if url in vus:
            continue
        vus.add(url)
        reponse = client.get(url)
        if reponse.status_code >= 400:
            erreurs.append(f"{reponse.status_code} {url} (depuis {origine})")
        elif reponse.status_code == 200 and "html" in reponse["Content-Type"]:
            liens = re.findall(r'href="(/[^"#]*)', reponse.content.decode())
            a_voir += [(lien.replace("&amp;", "&"), url) for lien in liens
                       if not re.search(r"^/(static|media|admin|i18n)|deconnexion|logout|\.csv", lien)]
        elif reponse.status_code == 302 and reponse["Location"].startswith("/"):
            a_voir.append((reponse["Location"].split("#")[0], url))
    assert len(vus) > 15 and not erreurs


def test_journal_audit_filtre_par_date(demo, client):
    from django.urls import reverse

    from apps.accounts.models import Utilisateur

    client.force_login(Utilisateur.objects.get(email="admin@pfe.local"))
    page = client.get(reverse("accounts:journal_audit"), {"du": "2026-06-17", "au": "2026-06-17"}).context["page"]
    jours = {timezone.localtime(ligne.date).date().isoformat() for ligne in page.paginator.object_list}
    assert jours == {"2026-06-17"}
