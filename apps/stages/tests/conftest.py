import datetime

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.accounts.models import ContactEntreprise, Service
from apps.accounts.services import attribuer_role_de_base
from apps.accounts.tests.factories import (
    MOT_DE_PASSE,
    AgentFactory,
    EnseignantFactory,
    EtudiantFactory,
    FiliereFactory,
    donner_role,
)
from apps.core.documents import enregistrer_document
from apps.stages.models import Entreprise


def pdf(nom="document.pdf"):
    return SimpleUploadedFile(nom, b"%PDF-1.4 test", content_type="application/pdf")


@pytest.fixture
def doc(db):
    def creer(nom="document.pdf", user=None):
        return enregistrer_document(pdf(nom), user)
    return creer


@pytest.fixture
def numidia(db):
    return Entreprise.objects.create(raison_sociale="Numidia Soft", adresse="Mostaganem")


@pytest.fixture
def sonatrach(db):
    return Entreprise.objects.create(raison_sociale="SONATRACH", convention_propre=True)


@pytest.fixture
def sans_compte(db):
    return Entreprise.objects.create(raison_sociale="Atelier Bensalem")


@pytest.fixture
def contact(numidia):
    c = ContactEntreprise.objects.create_user("rh@numidia.test", MOT_DE_PASSE, nom_complet="Nassima RH",
                                              entreprise=numidia)
    attribuer_role_de_base(c)
    return c


@pytest.fixture
def contact_sonatrach(sonatrach):
    c = ContactEntreprise.objects.create_user("stages@sonatrach.test", MOT_DE_PASSE, nom_complet="Djamel Ouali",
                                              entreprise=sonatrach)
    attribuer_role_de_base(c)
    return c


@pytest.fixture
def stagiaire(mi):
    l3 = FiliereFactory(code="L3-INFO", niveau="L3", departement=mi)
    e = EtudiantFactory(filiere=l3, nom_complet="Amine Kherbouche")
    attribuer_role_de_base(e)
    return e


@pytest.fixture
def m1(mi):
    f = FiliereFactory(code="M1-ISI", niveau="M1", departement=mi)
    e = EtudiantFactory(filiere=f, nom_complet="Rania M1")
    attribuer_role_de_base(e)
    return e


@pytest.fixture
def encadrant(mi):
    e = EnseignantFactory(departement=mi, nom_complet="Yacine Larbi")
    attribuer_role_de_base(e)
    return e


@pytest.fixture
def resp_stages(db):
    a = AgentFactory(service=Service.STAGES, nom_complet="Hakim Brahimi")
    donner_role(a, "RESPONSABLE_STAGES")
    return a


@pytest.fixture
def vice_doyen(mi):
    v = EnseignantFactory(departement=mi, nom_complet="Nadia Mansouri")
    donner_role(v, "VICE_DOYEN")
    return v


@pytest.fixture
def doyen(mi):
    d = EnseignantFactory(departement=mi, nom_complet="Karim Benali")
    donner_role(d, "DOYEN")
    return d


@pytest.fixture
def compta(db):
    a = AgentFactory(service=Service.COMPTABILITE, nom_complet="Mourad Touati")
    donner_role(a, "AGENT_COMPTABILITE")
    return a


@pytest.fixture
def periode():
    debut = timezone.localdate() + datetime.timedelta(days=10)
    return debut, debut + datetime.timedelta(days=55)

