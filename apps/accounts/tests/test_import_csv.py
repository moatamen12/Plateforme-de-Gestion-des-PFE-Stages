import pytest
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from apps.accounts.models import Enseignant, Etudiant

from .factories import MOT_DE_PASSE, EtudiantFactory

pytestmark = pytest.mark.django_db


def envoyer(client, contenu, type_import="etudiants", encodage="utf-8"):
    fichier = SimpleUploadedFile("import.csv", contenu.encode(encodage), content_type="text/csv")
    return client.post(reverse("accounts:import_csv"), {
        "type_import": type_import, "fichier": fichier, "envoyer_activation": "on",
    })


@pytest.fixture
def client_admin(client, admin_plateforme):
    client.login(username=admin_plateforme.email, password=MOT_DE_PASSE)
    return client


def test_import_etudiants_point_virgule_et_virgule_decimale(client_admin, isi):
    r = envoyer(client_admin,
                "matricule;nom_complet;email;filiere;moyenne;rang\n"
                "E1;Lina Haddad;lina@test.local;m2-isi;15,40;1\n"
                "E2;Omar Saidi;omar@test.local;M2-ISI;14.85;2\n")
    assert r.status_code == 200
    assert Etudiant.objects.count() == 2
    assert str(Etudiant.objects.get(matricule="E1").moyenne) == "15.40"
    assert Etudiant.objects.get(matricule="E2").a_role("ETUDIANT")
    assert len(mail.outbox) == 2


def test_une_ligne_invalide_bloque_tout(client_admin, isi):
    r = envoyer(client_admin,
                "matricule,nom_complet,email,filiere,moyenne,rang\n"
                "E1,Lina,lina@test.local,M2-ISI,15,1\n"
                "E2,Omar,pas-un-email,M2-ISI,25,2\n")
    contenu = r.content.decode()
    assert "Ligne 3" in contenu
    assert Etudiant.objects.count() == 0 and len(mail.outbox) == 0


def test_mise_a_jour_par_matricule(client_admin, isi):
    EtudiantFactory(matricule="E1", filiere=isi, email="lina@test.local", moyenne=10)
    envoyer(client_admin, "matricule,nom_complet,email,filiere,moyenne,rang\n"
                          "E1,Lina Haddad,lina@test.local,M2-ISI,16,1\n")
    assert Etudiant.objects.count() == 1
    assert Etudiant.objects.get(matricule="E1").moyenne == 16
    assert len(mail.outbox) == 0  # pas de lien pour un compte existant


def test_colonnes_manquantes(client_admin, isi):
    r = envoyer(client_admin, "matricule,email\nE1,a@test.local\n")
    assert "Colonnes manquantes" in r.content.decode()


def test_import_enseignants_cp1252(client_admin, mi):
    envoyer(client_admin, "matricule;nom_complet;email;departement;grade;charge_max\n"
                          "P1;Hélène Bénard;helene@test.local;MI;MCA;5\n",
            type_import="enseignants", encodage="cp1252")
    ens = Enseignant.objects.get(matricule="P1")
    assert ens.nom_complet == "Hélène Bénard" and ens.charge_max == 5


def test_chef_ne_peut_pas_importer_hors_departement(client, chef_mi, isi, phy):
    client.login(username=chef_mi.email, password=MOT_DE_PASSE)
    r = envoyer(client, "matricule,nom_complet,email,filiere,moyenne,rang\n"
                        "E9,Hors Portee,e9@test.local,M2-PHY,12,1\n")
    assert "hors de votre portée" in r.content.decode()
    assert not Etudiant.objects.exists()


def test_modele_csv_telechargeable(client_admin):
    r = client_admin.get(reverse("accounts:modele_csv", args=["etudiants"]))
    assert r.status_code == 200 and "matricule;nom_complet" in r.content.decode("utf-8-sig")
