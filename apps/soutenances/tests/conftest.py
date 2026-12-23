import datetime
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.pfe.models import CampagneAffectation, TypeSujet
from apps.pfe.tests.conftest import ens3, incubateur, meriem  # noqa: F401
from apps.soutenances import services
from apps.soutenances.models import GrilleEvaluation, RoleJury, Salle, SessionSoutenance, Soutenance, TypeElement
from apps.suivi.tests.conftest import (  # noqa: F401  (project Startup of Lina + Omar, encadré by ens1)
    binome_lina,
    campagne,
    dossier,
    ens1,
    ens2,
    lina,
    omar,
    resp_isi,
    sujet_publie,
)


@pytest.fixture
def aujourd_hui():
    return timezone.localdate()


@pytest.fixture
def salle(db):
    return Salle.objects.create(code="A1", batiment="Bloc A", capacite=40)


@pytest.fixture
def session(resp_isi, isi, aujourd_hui):  # noqa: F811
    return services.enregistrer_session(SessionSoutenance(
        filiere=isi, intitule="Session de juin", annee_universitaire="2026-2027", date_debut=aujourd_hui,
        date_fin=aujourd_hui + datetime.timedelta(days=10)), resp_isi)


@pytest.fixture
def jury(session, ens1, ens2, ens3, resp_isi):  # noqa: F811
    """ens2 préside, ens1 (l'encadrant) examine, ens3 is invité (without vote)."""
    return services.constituer_jury(session, "Jury 1", [
        (ens2, RoleJury.PRESIDENT), (ens1, RoleJury.EXAMINATEUR), (ens3, RoleJury.INVITE)], resp_isi)


def creer_grille(acteur, type_, annee="2026-2027"):
    """report 40 % (Structure 50 /20, Contenu 50 /20), Oral 60 % /10."""
    grille = GrilleEvaluation.objects.create(libelle=f"Grille {type_}", annee=annee, type=type_)
    rapport = services.ajouter_element(grille, acteur, TypeElement.GROUPE, "Rapport", 40)
    services.ajouter_element(grille, acteur, TypeElement.CRITERE, "Structure", 50, 20, rapport)
    services.ajouter_element(grille, acteur, TypeElement.CRITERE, "Contenu", 50, 20, rapport)
    services.ajouter_element(grille, acteur, TypeElement.CRITERE, "Oral", 60, 10)
    return grille


@pytest.fixture
def grille(chef_mi):
    return services.valider_grille(creer_grille(chef_mi, "STARTUP"), chef_mi)


@pytest.fixture
def soutenance(session, dossier, salle, jury, resp_isi, aujourd_hui):  # noqa: F811
    s, _ = services.planifier(session, dossier, salle, jury, aujourd_hui, datetime.time(9, 0), 45, resp_isi)
    return s


@pytest.fixture
def publiee(soutenance, jury, chef_mi, resp_isi):  # noqa: F811
    services.approuver_jury(jury, chef_mi)
    services.publier_planning(soutenance.session, resp_isi)
    return Soutenance.objects.get(pk=soutenance.pk)


@pytest.fixture
def tenue(publiee, ens2):  # noqa: F811
    services.marquer_tenue(publiee, ens2)
    return Soutenance.objects.get(pk=publiee.pk)


@pytest.fixture
def evaluee(tenue, grille, ens1, ens2, incubateur):  # noqa: F811
    """Deux évaluations validées (15,20 and 12,00) and the grade BP/BMC (16) of l'incubateur."""
    noter(tenue, grille, ens2, 16, 14, 8)
    noter(tenue, grille, ens1, 12, 12, 6)
    services.enregistrer_bp_bmc(tenue, incubateur, "Nadia Mansouri", Decimal(16), "Modèle économique clair.")
    return tenue


def noter(soutenance, grille, membre, structure, contenu, oral, valider=True):
    c = {c.libelle: c.pk for c in grille.criteres()}
    return services.evaluer(soutenance, membre, {c["Structure"]: structure, c["Contenu"]: contenu, c["Oral"]: oral},
                            "Bon travail.", valider)


@pytest.fixture
def campagne_classique(db, aujourd_hui):
    return CampagneAffectation.objects.create(
        annee_universitaire="2026-2027", type=TypeSujet.CLASSIQUE, capacite_max_sujet=1,
        date_ouverture=aujourd_hui - datetime.timedelta(days=5), date_cloture=aujourd_hui + datetime.timedelta(days=5))
