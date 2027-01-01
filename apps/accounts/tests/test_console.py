import pytest
from django.core import mail
from django.urls import reverse

from apps.accounts.models import AttributionRole, Etudiant, Utilisateur
from apps.core.models import JournalAudit

from .factories import MOT_DE_PASSE, AgentFactory, EtudiantFactory

pytestmark = pytest.mark.django_db


def connecter(client, user):
    assert client.login(username=user.email, password=MOT_DE_PASSE)
    return client


def test_connexion_par_email_journalisee(client, etudiant):
    r = client.post(reverse("login"), {"username": etudiant.email, "password": MOT_DE_PASSE})
    assert r.status_code == 302 and r.url == reverse("dashboard:accueil")
    assert JournalAudit.objects.filter(action="CONNEXION", utilisateur=etudiant).exists()


def test_echec_connexion_journalise_sans_mot_de_passe(client, etudiant):
    client.post(reverse("login"), {"username": etudiant.email, "password": "secret-faux"})
    entree = JournalAudit.objects.get(action="ECHEC_CONNEXION")
    assert entree.cible == etudiant.email
    assert "secret-faux" not in entree.details


def test_console_interdite_a_un_etudiant(client, etudiant):
    connecter(client, etudiant)
    for nom in ["utilisateurs", "matrice_roles", "parametres", "journal_audit", "import_csv"]:
        assert client.get(reverse(f"accounts:{nom}")).status_code == 403


def test_console_redirige_un_anonyme(client, db):
    r = client.get(reverse("accounts:utilisateurs"))
    assert r.status_code == 302 and reverse("login") in r.url


def test_admin_voit_toute_la_console(client, admin_plateforme):
    connecter(client, admin_plateforme)
    for nom in ["utilisateurs", "matrice_roles", "parametres", "journal_audit", "import_csv", "referentiels"]:
        assert client.get(reverse(f"accounts:{nom}")).status_code == 200


def test_chef_ne_voit_que_son_departement(client, chef_mi, isi, phy):
    dedans = EtudiantFactory(filiere=isi, nom_complet="Dans Le Departement")
    dehors = EtudiantFactory(filiere=phy, nom_complet="Hors Departement")
    connecter(client, chef_mi)
    contenu = client.get(reverse("accounts:utilisateurs")).content.decode()
    assert dedans.nom_complet in contenu and dehors.nom_complet not in contenu
    assert client.get(reverse("accounts:fiche_utilisateur", args=[dehors.pk])).status_code == 403
    assert client.get(reverse("accounts:fiche_utilisateur", args=[dedans.pk])).status_code == 200
    # not can create that of students / teachers
    assert client.get(reverse("accounts:creer_utilisateur", args=["agent"])).status_code == 403


def test_creation_etudiant_role_de_base_et_email(client, admin_plateforme, isi):
    connecter(client, admin_plateforme)
    r = client.post(reverse("accounts:creer_utilisateur", args=["etudiant"]), {
        "matricule": "E2026999", "nom_complet": "Nouvel Etudiant", "email": "Nouvel@Test.local",
        "filiere": isi.pk, "moyenne": "13.50", "rang": "7",
    })
    assert r.status_code == 302
    e = Etudiant.objects.get(matricule="E2026999")
    assert e.email == "nouvel@test.local"
    assert e.a_role("ETUDIANT")
    assert AttributionRole.objects.get(utilisateur=e).filiere == isi
    assert len(mail.outbox) == 1 and "/comptes/reset/" in mail.outbox[0].body
    assert JournalAudit.objects.filter(action="COMPTE_CREE", cible=e.email).exists()


def test_chef_ne_peut_pas_creer_hors_portee(client, chef_mi, isi, phy):
    connecter(client, chef_mi)
    r = client.post(reverse("accounts:creer_utilisateur", args=["etudiant"]), {
        "matricule": "X1", "nom_complet": "Hors Portee", "email": "x1@test.local", "filiere": phy.pk,
    })
    assert r.status_code == 200  # formulaire réaffiché : program hors choix
    assert not Etudiant.objects.filter(matricule="X1").exists()


def test_attribuer_puis_retirer_un_role(client, admin_plateforme):
    agent = AgentFactory()
    connecter(client, admin_plateforme)
    client.post(reverse("accounts:ajouter_attribution", args=[agent.pk]), {
        "role": admin_plateforme.roles_actifs().get().pk, "portee": "FACULTE", "date_debut": "2026-01-01",
    })
    attribution = AttributionRole.objects.get(utilisateur=agent, role__code="ADMINISTRATEUR")
    assert Utilisateur.objects.get(pk=agent.pk).a_droit("comptes.gerer")
    client.post(reverse("accounts:retirer_attribution", args=[attribution.pk]))
    assert not Utilisateur.objects.get(pk=agent.pk).a_droit("comptes.gerer")


def test_attribution_portee_invalide_refusee(client, admin_plateforme, etudiant):
    connecter(client, admin_plateforme)
    r = client.post(reverse("accounts:ajouter_attribution", args=[etudiant.pk]), {
        "role": admin_plateforme.roles_actifs().get().pk, "portee": "DEPARTEMENT", "date_debut": "2026-01-01",
    })
    assert r.status_code == 200
    assert "Choisissez le département" in r.content.decode()


def test_admin_ne_peut_ni_se_desactiver_ni_retirer_son_role(client, admin_plateforme):
    connecter(client, admin_plateforme)
    client.post(reverse("accounts:basculer_actif", args=[admin_plateforme.pk]))
    attribution = AttributionRole.objects.get(utilisateur=admin_plateforme)
    client.post(reverse("accounts:retirer_attribution", args=[attribution.pk]))
    admin_plateforme.refresh_from_db()
    attribution.refresh_from_db()
    assert admin_plateforme.is_active and attribution.date_fin is None


def test_desactivation_empeche_la_connexion(client, admin_plateforme, etudiant):
    connecter(client, admin_plateforme)
    client.post(reverse("accounts:basculer_actif", args=[etudiant.pk]))
    client.logout()
    assert not client.login(username=etudiant.email, password=MOT_DE_PASSE)


def test_matrice_garde_les_permissions_verrouillees(client, admin_plateforme):
    connecter(client, admin_plateforme)
    client.post(reverse("accounts:matrice_roles"), {})  # all décoché
    admin_plateforme = Utilisateur.objects.get(pk=admin_plateforme.pk)
    assert admin_plateforme.a_droit("roles.configurer")
    assert not admin_plateforme.a_droit("audit.consulter")


def test_parametres_modifies_et_journalises(client, admin_plateforme):
    from apps.core.models import PARAMETRES_PAR_DEFAUT, ParametrePlateforme

    connecter(client, admin_plateforme)
    donnees = {cle: valeur for cle, (valeur, _) in PARAMETRES_PAR_DEFAUT.items()}
    client.post(reverse("accounts:parametres"), {**donnees, "annee_universitaire": "2027-2028"})
    assert ParametrePlateforme.lire("annee_universitaire") == "2027-2028"
    assert JournalAudit.objects.filter(action="PARAMETRE_MODIFIE", cible="annee_universitaire").exists()


def test_menu_selon_les_roles(client, etudiant, admin_plateforme):
    from apps.accounts.services import attribuer_role_de_base
    attribuer_role_de_base(etudiant)
    connecter(client, etudiant)
    page = client.get(reverse("dashboard:accueil")).content.decode()
    assert "Mon binôme" in page and "Journal d&#x27;audit" not in page and "Journal d'audit" not in page
    client.logout()
    connecter(client, admin_plateforme)
    assert "Journal d&#x27;audit" in client.get(reverse("dashboard:accueil")).content.decode()
