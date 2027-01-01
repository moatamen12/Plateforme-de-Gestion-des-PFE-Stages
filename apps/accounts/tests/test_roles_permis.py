"""Qui peut avoir quel rôle (ROLES_PAR_TYPE) : page utilisateur, /admin/, menus et commande verifier_roles."""

import datetime

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import (
    AttributionRole,
    PorteeRole,
    RepresentantIncubateur,
    Role,
    TypeRole,
    Utilisateur,
)
from apps.core.models import JournalAudit
from apps.core.navigation import menu_pour
from apps.stages.models import Entreprise

from .factories import MOT_DE_PASSE, AgentFactory, EnseignantFactory, EtudiantFactory, donner_role

pytestmark = pytest.mark.django_db
BUREAU = {"RESPONSABLE_BIBLIOTHEQUE", "AGENT_COMPTABILITE"}
ENSEIGNANTS = {"ENSEIGNANT", "DOYEN", "VICE_DOYEN", "CHEF_DEPARTEMENT", "RESPONSABLE_FILIERE", "RESPONSABLE_STAGES",
               "AGENT_SCOLARITE", "RESPONSABLE_INCUBATEUR"}


@pytest.fixture
def comptes():
    from apps.accounts.models import ContactEntreprise

    dahra = Entreprise.objects.create(raison_sociale="Dahra", adresse="Mostaganem")
    return {
        "etudiant": EtudiantFactory(),
        "enseignant": EnseignantFactory(),
        "agent": AgentFactory(),
        "entreprise": ContactEntreprise.objects.create_user(
            "contact@test.local", MOT_DE_PASSE, nom_complet="Contact", entreprise=dahra),
        "incubateur": RepresentantIncubateur.objects.create_user(
            "incubateur@test.local", MOT_DE_PASSE, nom_complet="Incubateur"),
        "technique": Utilisateur.objects.create_superuser("technique@test.local", MOT_DE_PASSE),
    }


def proposer(client, compte, code, **champs):
    return client.post(reverse("accounts:ajouter_attribution", args=[compte.pk]), {
        "role": Role.objects.get(code=code).pk, "portee": "FACULTE", "date_debut": timezone.localdate(), **champs})


def roles(compte):
    return set(AttributionRole.objects.non_terminees().filter(utilisateur=compte).values_list("role__code", flat=True))


def verifier(capsys, **options):
    call_command("verifier_roles", **options)
    return capsys.readouterr().out


@pytest.mark.parametrize("nom, permis", [
    ("etudiant", {"ETUDIANT"}),
    ("entreprise", {"ENTREPRISE"}),
    ("incubateur", {"RESPONSABLE_INCUBATEUR"}),
    ("technique", {"ADMINISTRATEUR"}),
    ("agent", {"ADMINISTRATEUR"} | BUREAU),
    ("enseignant", ENSEIGNANTS),
])
def test_chaque_type_de_compte(client, admin_plateforme, comptes, nom, permis):
    """Les 13 rôles sont essayés un par un sur chaque type de compte, par la page utilisateur."""
    client.force_login(Utilisateur.objects.get(pk=admin_plateforme.pk))
    for code in TypeRole.values:
        AttributionRole.objects.filter(utilisateur=comptes[nom]).delete()
        proposer(client, comptes[nom], code)
        assert roles(comptes[nom]) == ({code} if code in permis else set()), code
    assert {v for v in TypeRole.values} == ENSEIGNANTS | BUREAU | {"ADMINISTRATEUR", "ETUDIANT", "ENTREPRISE"}


def test_un_enseignant_a_plusieurs_roles_mais_pas_les_autres_comptes(client, admin_plateforme, comptes):
    client.force_login(Utilisateur.objects.get(pk=admin_plateforme.pk))
    for code in ("ENSEIGNANT", "DOYEN", "RESPONSABLE_STAGES"):
        proposer(client, comptes["enseignant"], code)
    assert roles(comptes["enseignant"]) == {"ENSEIGNANT", "DOYEN", "RESPONSABLE_STAGES"}

    agent = comptes["agent"]
    for code in ("RESPONSABLE_BIBLIOTHEQUE", "AGENT_COMPTABILITE", "ADMINISTRATEUR"):
        proposer(client, agent, code)
    assert roles(agent) == {"RESPONSABLE_BIBLIOTHEQUE"}
    client.post(reverse("accounts:retirer_attribution", args=[agent.attributions.get().pk]))
    proposer(client, agent, "ADMINISTRATEUR")
    proposer(client, agent, "AGENT_COMPTABILITE")
    assert roles(agent) == {"ADMINISTRATEUR"}


def test_la_regle_tient_aussi_sans_le_formulaire(comptes):
    """AttributionRole.clean refuse : type de compte, second rôle, et second rôle prévu plus tard."""
    def essai(compte, code, **champs):
        AttributionRole(utilisateur=compte, role=Role.objects.get(code=code), portee="FACULTE", **champs).full_clean()

    with pytest.raises(ValidationError, match="Ce type de compte"):
        essai(comptes["etudiant"], "ADMINISTRATEUR")
    demain = timezone.localdate() + datetime.timedelta(days=1)
    donner_role(comptes["agent"], "AGENT_COMPTABILITE", date_debut=demain)
    with pytest.raises(ValidationError, match="Seul un enseignant"):
        essai(comptes["agent"], "ADMINISTRATEUR")
    essai(comptes["agent"], "ADMINISTRATEUR", date_fin=timezone.localdate())  # fini avant le suivant


def test_page_utilisateur(client, admin_plateforme, comptes):
    """La liste ne montre que les rôles possibles ; un compte à rôle unique n'a plus de formulaire."""
    client.force_login(Utilisateur.objects.get(pk=admin_plateforme.pk))

    def page(compte):
        return client.get(reverse("accounts:fiche_utilisateur", args=[compte.pk]))

    proposes = page(comptes["agent"]).context["form_attribution"].fields["role"].queryset
    assert {r.code for r in proposes} == {"ADMINISTRATEUR"} | BUREAU
    demain = timezone.localdate() + datetime.timedelta(days=1)
    role = donner_role(comptes["agent"], "ADMINISTRATEUR", date_debut=demain)
    html = page(comptes["agent"]).content.decode()
    assert "Seul un enseignant peut en avoir plusieurs" in html
    retirer = reverse("accounts:retirer_attribution", args=[role.pk])
    assert retirer in html  # un rôle à venir bloque les autres : il doit pouvoir être retiré
    client.post(retirer)
    assert not roles(comptes["agent"])


def test_admin_django(client, comptes):
    """/admin/ montre les rôles sans les modifier, et refuse l'accès technique aux autres comptes."""
    client.force_login(comptes["technique"])
    assert client.get(reverse("admin:accounts_attributionrole_add")).status_code == 403
    compte = comptes["enseignant"]
    donner_role(compte, "ENSEIGNANT")
    url = reverse("admin:accounts_utilisateur_change", args=[compte.pk])
    donnees = {"email": compte.email, "nom_complet": "Nom changé", "is_active": "on",
               "attributions-TOTAL_FORMS": 0, "attributions-INITIAL_FORMS": 0}
    r = client.post(url, {**donnees, "is_superuser": "on"})
    assert r.status_code == 200 and "Seul un compte administrateur" in r.content.decode()
    client.post(url, donnees)
    compte.refresh_from_db()
    assert (compte.nom_complet, compte.is_superuser) == ("Nom changé", False)


@pytest.mark.parametrize("code", sorted(ENSEIGNANTS))
def test_un_enseignant_ouvre_toutes_les_pages_de_son_role(client, comptes, code):
    compte = comptes["enseignant"]
    donner_role(compte, "ENSEIGNANT", PorteeRole.DEPARTEMENT, compte.departement)
    if code != "ENSEIGNANT":
        donner_role(compte, code)
    compte = Utilisateur.objects.get(pk=compte.pk)
    client.force_login(compte)
    for _titre, entrees in menu_pour(compte):
        for entree in entrees:
            if entree.url:
                assert client.get(reverse(entree.url), follow=True).status_code == 200, entree.url


# --- Commande verifier_roles ------------------------------------------------


def test_commande_rien_a_signaler(admin_plateforme, comptes, capsys):
    donner_role(comptes["enseignant"], "DOYEN")
    assert "Tous les comptes respectent" in verifier(capsys, corriger=True)
    assert roles(comptes["enseignant"]) == {"DOYEN"}


def test_commande_liste_puis_corrige(admin_plateforme, comptes, capsys):
    hier = timezone.localdate() - datetime.timedelta(days=1)
    donner_role(comptes["etudiant"], "ETUDIANT", date_debut=hier)
    donner_role(comptes["etudiant"], "ADMINISTRATEUR", date_debut=hier)
    donner_role(comptes["enseignant"], "AGENT_COMPTABILITE", date_debut=hier)
    donner_role(comptes["agent"], "ADMINISTRATEUR", date_debut=hier)
    donner_role(comptes["agent"], "RESPONSABLE_BIBLIOTHEQUE", date_debut=hier)

    sortie = verifier(capsys)
    assert "3 rôle(s) à retirer" in sortie and "Plus personne n'a le rôle" in sortie
    assert roles(comptes["etudiant"]) == {"ETUDIANT", "ADMINISTRATEUR"}

    assert "3 rôle(s) retiré(s), 0 cas" in verifier(capsys, corriger=True)
    assert roles(comptes["etudiant"]) == {"ETUDIANT"}
    assert roles(comptes["enseignant"]) == set()
    assert roles(comptes["agent"]) == {"ADMINISTRATEUR"}
    assert AttributionRole.objects.filter(utilisateur=comptes["etudiant"]).count() == 2  # l'historique reste
    assert JournalAudit.objects.filter(action="ROLE_RETIRE").count() == 3
    assert "Tous les comptes respectent" in verifier(capsys)


def test_commande_ne_retire_jamais_le_dernier_administrateur(comptes, capsys):
    Utilisateur.objects.filter(is_superuser=True).delete()
    donner_role(comptes["enseignant"], "ADMINISTRATEUR")
    donner_role(comptes["etudiant"], "ADMINISTRATEUR")
    sortie = verifier(capsys, corriger=True)
    assert "0 rôle(s)" in sortie and "2 cas" in sortie and "dernier administrateur" in sortie
    donner_role(comptes["agent"], "ADMINISTRATEUR")
    assert "2 rôle(s) retiré(s)" in verifier(capsys, corriger=True)
    assert roles(comptes["agent"]) == {"ADMINISTRATEUR"}


def test_commande_cas_a_regler_a_la_main(admin_plateforme, comptes, capsys):
    donner_role(comptes["agent"], "RESPONSABLE_BIBLIOTHEQUE")
    donner_role(comptes["agent"], "AGENT_COMPTABILITE")
    Utilisateur.objects.filter(pk=comptes["etudiant"].pk).update(is_superuser=True)
    sortie = verifier(capsys, corriger=True)
    assert "gardez-en un seul" in sortie and "superutilisateur" in sortie and "2 cas" in sortie
    assert roles(comptes["agent"]) == BUREAU
