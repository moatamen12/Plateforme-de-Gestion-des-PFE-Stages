"""Un compte modifié est déconnecté à sa prochaine page (apps/accounts/middleware.py)."""

import datetime

import pytest
from django.contrib.auth import SESSION_KEY
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import AttributionRole, Departement, Enseignant, Filiere, PorteeRole, Role, Utilisateur
from apps.accounts.services import importer_csv

from .factories import MOT_DE_PASSE, AgentFactory, EnseignantFactory, donner_role

pytestmark = pytest.mark.django_db
ACCUEIL, CONNEXION = "/", "/comptes/login/"


@pytest.fixture
def enseignant(client):
    """Un enseignant connecté qui a déjà ouvert une page."""
    compte = EnseignantFactory()
    donner_role(compte, "ENSEIGNANT", PorteeRole.DEPARTEMENT, compte.departement)
    client.force_login(Utilisateur.objects.get(pk=compte.pk))
    assert client.get(ACCUEIL).status_code == 200
    return compte


def deconnecte(client):
    r = client.get(ACCUEIL)
    return r.status_code == 302 and r["Location"] == CONNEXION and SESSION_KEY not in client.session


def test_rien_n_a_change(client, enseignant):
    enseignant.save()
    assert client.get(ACCUEIL).status_code == 200


def test_role_ajoute_puis_retire(client, enseignant):
    role = donner_role(enseignant, "CHEF_DEPARTEMENT", PorteeRole.DEPARTEMENT, enseignant.departement)
    assert deconnecte(client)
    page = client.get(CONNEXION).content.decode()
    assert "Votre compte a été modifié" in page

    client.force_login(Utilisateur.objects.get(pk=enseignant.pk))
    assert client.get(ACCUEIL).status_code == 200
    role.delete()
    assert deconnecte(client)


def test_role_arrive_a_sa_date_de_fin(client, enseignant):
    AttributionRole.objects.filter(utilisateur=enseignant).update(
        date_debut=timezone.localdate() - datetime.timedelta(days=9),
        date_fin=timezone.localdate() - datetime.timedelta(days=1))
    assert deconnecte(client)


@pytest.mark.parametrize("champ, valeur", [
    ("email", "nouveau@test.local"), ("nom_complet", "Nouveau Nom"), ("charge_max", 9), ("is_staff", True),
    ("is_active", False),
])
def test_champ_modifie(client, enseignant, champ, valeur):
    compte = Enseignant.objects.get(pk=enseignant.pk)
    setattr(compte, champ, valeur)
    compte.save()
    assert deconnecte(client)


def test_import_csv(client, enseignant):
    def importer(grade):
        texte = ("matricule,nom_complet,email,departement,grade,charge_max\n"
                 f"{enseignant.matricule},{enseignant.nom_complet},{enseignant.email},"
                 f"{enseignant.departement.code},{grade},{enseignant.charge_max}\n")
        assert importer_csv(SimpleUploadedFile("e.csv", texte.encode()), "enseignants", AgentFactory(),
                            Filiere.objects.all(), Departement.objects.all()).ok

    importer(enseignant.grade)
    assert client.get(ACCUEIL).status_code == 200  # ligne identique : rien ne change
    importer("Professeur")
    assert deconnecte(client)


def test_droits_d_un_role(client, enseignant):
    """La matrice des rôles ne modifie aucun compte : les droits changent sans déconnexion."""
    Role.objects.get(code="ENSEIGNANT").permissions.clear()
    assert client.get(ACCUEIL).status_code == 200


def test_page_deja_ouverte(client, enseignant):
    """Les compteurs relus par app.js reçoivent 401 : la page part à la connexion."""
    donner_role(enseignant, "CHEF_DEPARTEMENT", PorteeRole.DEPARTEMENT, enseignant.departement)
    r = client.get(reverse("notifications:compteurs"), headers={"accept": "application/json"})
    assert r.status_code == 401 and "modifié" in r.json()["erreur"]
    assert "Votre compte a été modifié" in client.get(CONNEXION).content.decode()


def test_lien_d_activation_reste_accessible(client, enseignant):
    donner_role(enseignant, "CHEF_DEPARTEMENT", PorteeRole.DEPARTEMENT, enseignant.departement)
    assert client.get(reverse("password_reset")).status_code == 200


def test_changer_son_mot_de_passe(client, enseignant):
    r = client.post(reverse("password_change"), {
        "old_password": MOT_DE_PASSE, "new_password1": "Autre-Secret-2027", "new_password2": "Autre-Secret-2027"})
    assert r.status_code == 302
    assert client.get(ACCUEIL).status_code == 200
