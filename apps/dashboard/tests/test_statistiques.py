"""Statistiques : chiffres exacts, portée of each role, filtres and page in the deux langues."""

import datetime
import re

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import AttributionRole, PorteeRole
from apps.accounts.tests.factories import (
    MOT_DE_PASSE,
    AgentFactory,
    EnseignantFactory,
    EtudiantFactory,
    FiliereFactory,
    donner_role,
)
from apps.core.models import Document
from apps.core.navigation import menu_pour
from apps.dashboard.statistiques import TableauStatistiques
from apps.pfe.models import Affectation, Binome, CampagneAffectation, MembreBinome, StatutSujet, SujetPFE, TypeSujet
from apps.soutenances.models import Jury, ResultatFinal, Salle, SessionSoutenance, Soutenance, StatutSoutenance
from apps.stages.models import (
    ConventionStage,
    DemandeStage,
    DossierIndemnisation,
    Entreprise,
    EtatConvention,
    StatutDemande,
    StatutIndemnisation,
)
from apps.suivi.models import DossierProjet, Livrable, StatutDossier, StatutLivrable

pytestmark = pytest.mark.django_db
URL = "/statistiques/"
JOUR = datetime.date(2027, 6, 10)


def campagne(annee="2026-2027", type_sujet=TypeSujet.CLASSIQUE):
    aujourd_hui = timezone.localdate()
    return CampagneAffectation.objects.create(
        annee_universitaire=annee, type=type_sujet, capacite_max_sujet=2, date_ouverture=aujourd_hui,
        date_cloture=aujourd_hui + datetime.timedelta(days=30))


def sujet(c, filiere, enseignant, statut=StatutSujet.PUBLIE):
    return SujetPFE.objects.create(titre="Sujet", description="…", type=c.type, statut=statut, filiere=filiere,
                                   annee_universitaire=c.annee_universitaire, enseignant=enseignant, campagne=c)


def binome(c, filiere, nombre=2):
    b = Binome.objects.create(campagne=c)
    for _i in range(nombre):
        MembreBinome.objects.create(binome=b, etudiant=EtudiantFactory(filiere=filiere), campagne=c)
    return b


def projet(c, filiere, enseignant, rang=1, statut=StatutDossier.EN_COURS, valides=0, prevus=2, confirmee=True):
    """Binôme affecté, with its folder of suivi (sauf affectation not again publiée)."""
    b = binome(c, filiere)
    a = Affectation.objects.create(campagne=c, binome=b, sujet=sujet(c, filiere, enseignant, StatutSujet.AFFECTE),
                                   rang_voeu_obtenu=rang, manuelle=rang is None, confirmee=confirmee)
    if not confirmee:
        return None
    dossier = DossierProjet.objects.create(affectation=a, encadrant=enseignant, statut=statut, date_fin_prevue=JOUR)
    for i in range(prevus):
        Livrable.objects.create(dossier=dossier, titre=f"Livrable {i}", date_limite=JOUR,
                                statut=StatutLivrable.VALIDE if i < valides else StatutLivrable.BROUILLON)
    return dossier


def soutenir(dossier, *notes, publie=True, statut=StatutSoutenance.TENUE):
    filiere = dossier.sujet.filiere
    session = SessionSoutenance.objects.create(filiere=filiere, intitule="Juin", annee_universitaire="2026-2027",
                                               date_debut=JOUR, date_fin=JOUR)
    s = Soutenance.objects.create(
        session=session, dossier=dossier, jury=Jury.objects.create(session=session, designation="Jury"),
        salle=Salle.objects.get_or_create(code="S1", defaults={"capacite": 20})[0], date=JOUR,
        heure_debut=datetime.time(9), statut=statut)
    for etudiant, note in zip(dossier.etudiants, notes):
        ResultatFinal.objects.create(soutenance=s, etudiant=etudiant, note_finale=note, publie=publie,
                                     date_publication=timezone.now() if publie else None)


def demande(filiere, entreprise, statut=StatutDemande.DEPOSEE, annee="2026-2027"):
    return DemandeStage.objects.create(
        etudiant=EtudiantFactory(filiere=filiere), entreprise=entreprise, sujet_stage="Stage", periode_debut=JOUR,
        periode_fin=JOUR + datetime.timedelta(days=30), statut=statut, annee_universitaire=annee,
        motif_refus="Complet" if statut == StatutDemande.REFUSEE else "")


@pytest.fixture
def rsd(mi):
    return FiliereFactory(code="M2-RSD", departement=mi)


@pytest.fixture
def donnees(isi, rsd, phy, mi, pc):
    """Deux filières of MI and a of PC, with of chiffres choisis for be distincts."""
    c = campagne()
    ens = EnseignantFactory(nom_complet="Amina Pleine", departement=mi, charge_max=3)
    libre = EnseignantFactory(nom_complet="Karim Libre", departement=mi, charge_max=4)
    ailleurs = EnseignantFactory(nom_complet="Yacine Physique", departement=pc, charge_max=2)
    p1 = projet(c, isi, ens, rang=1, statut=StatutDossier.SOUTENU, valides=2)
    projet(c, isi, ens, rang=1, statut=StatutDossier.EN_RETARD)
    p3 = projet(c, rsd, ens, rang=2, valides=1)
    p4 = projet(c, phy, ailleurs, rang=None, statut=StatutDossier.SOUTENU, valides=2)
    sujet(c, isi, libre)
    sujet(c, isi, libre, StatutSujet.PROPOSE)
    binome(c, isi, 1)  # en attente d'a topic
    soutenir(p1, 14, 16)
    soutenir(p3, 8, 9, publie=False)
    soutenir(p4, 11, 12)
    entreprises = {n: Entreprise.objects.create(raison_sociale=n) for n in ("Numidia", "Dahra")}
    demande(isi, entreprises["Dahra"])
    demande(isi, entreprises["Dahra"], StatutDemande.REFUSEE)
    signee = demande(isi, entreprises["Numidia"], StatutDemande.CONVENTION_GENEREE)
    close = demande(phy, entreprises["Numidia"], StatutDemande.TERMINEE)
    fichier = Document.objects.create(fichier="convention.pdf", nom="convention.pdf", type_mime="application/pdf", taille=1)
    ConventionStage.objects.create(demande=signee, reference="C1", etat=EtatConvention.EN_ATTENTE, document=fichier)
    ConventionStage.objects.create(demande=close, reference="C2", etat=EtatConvention.SIGNEE, document=fichier,
                                   date_validation=timezone.now(), date_signature=timezone.now())
    DossierIndemnisation.objects.create(demande=close, montant=9000, statut=StatutIndemnisation.PAYE,
                                        date_paiement=timezone.now())
    # L'year d'before not must never themselves mélanger
    ancienne = campagne("2025-2026")
    projet(ancienne, isi, libre, rang=3, statut=StatutDossier.SOUTENU, valides=2)
    demande(isi, entreprises["Dahra"], StatutDemande.TERMINEE, "2025-2026")
    return c


@pytest.fixture
def doyen(mi):
    compte = EnseignantFactory(email="doyen@test.local", nom_complet="Nadia Doyenne", departement=mi, charge_max=1)
    donner_role(compte, "DOYEN")
    return compte


def tableau(user, **filtres):
    return TableauStatistiques(user, **filtres)


def tuiles(t):
    return {x.libelle: (x.valeur, x.detail) for x in t.tuiles}


def lignes(t, titre):
    """array d'a graphique : {first cellule: others cellules}."""
    g = next(g for s in t.sections for g in s.graphiques if g.titre == titre)
    return {ligne[0]: ligne[1:] for ligne in g.lignes}


def connecter(client, user):
    assert client.login(username=user.email, password=MOT_DE_PASSE)


# --- Exactitude ----------------------------------------------------------------


def test_chiffres_de_toute_la_faculte(donnees, doyen):
    t = tableau(doyen)
    assert t.annee == "2026-2027" and t.portee == "Toute la faculté"
    assert tuiles(t) == {
        "Étudiants avec un sujet": ("89 %", "8 sur 9 en binôme"),
        "Sujets encore libres": ("1", "sur 6 sujets de l'année"),
        "Projets actifs": ("2", "dont en retard : 1"),
        "Stages acceptés": ("2", "dont clôturés : 1"),
        "Soutenances tenues": ("3", "à venir : 0"),
        "Moyenne des PFE": ("13,25", "notes publiées : 4"),
    }
    assert lignes(t, "Sujets par statut")["M2-ISI"] == [1, 0, 1, 2, 0, 4]
    assert lignes(t, "Vœu obtenu par les binômes") == {
        "Vœu n° 1": [2, "50 %"], "Vœu n° 2": [1, "25 %"], "Vœu n° 3": [0, "0 %"], "Hors vœux": [1, "25 %"]}
    assert lignes(t, "Étudiants avec un sujet, par filière")["M2-ISI"] == [4, 5, "80 %"]
    assert lignes(t, "Projets par statut")["En retard"] == [1, "25 %"]
    assert lignes(t, "Avancement des projets") == {
        "0 %": [1, "25 %"], "1 – 25 %": [0, "0 %"], "26 – 50 %": [1, "25 %"], "51 – 75 %": [0, "0 %"],
        "76 – 99 %": [0, "0 %"], "100 %": [2, "50 %"]}
    assert lignes(t, "Entreprises d'accueil") == {"Numidia": [2, "100 %"]}
    assert lignes(t, "Conventions")["Signée par les deux parties"] == [1, "50 %"]
    assert lignes(t, "État des soutenances")["Pas encore planifiée"] == [1, "25 %"]
    assert lignes(t, "Répartition des notes") == {
        "0 – 9,99": ["Sous la moyenne", 0, "0 %"], "10 – 11,99": ["Passable", 1, "25 %"],
        "12 – 13,99": ["Assez bien", 1, "25 %"], "14 – 15,99": ["Bien", 1, "25 %"], "16 – 20": ["Très bien", 1, "25 %"]}
    assert t.comparaison["lignes"] == [
        ["M2-ISI", 4, "4 / 5", 2, 1, 1, 1, "15,00"], ["M2-RSD", 1, "2 / 2", 1, 0, 0, 1, "—"],
        ["M2-PHY", 1, "2 / 2", 1, 0, 1, 1, "11,50"]]


def test_charge_des_encadrants(donnees, doyen):
    t = tableau(doyen)
    charges = lignes(t, "Charge des encadrants")
    assert list(charges)[0] == "Amina Pleine"  # the more chargée d'abord
    assert charges["Amina Pleine"] == ["MI", 3, 3, 0]
    assert charges["Yacine Physique"] == ["PC", 1, 2, 1]
    assert charges["Karim Libre"] == ["MI", 0, 4, 4]  # its project of l'an last not Account more
    assert lignes(t, "Disponibilité des encadrants") == {
        "Sans projet": [2, "50 %"], "Avec des places": [1, "25 %"], "Complets": [1, "25 %"]}


def test_charge_comptee_comme_a_l_affectation(donnees, isi, doyen):
    """a affectation not again publiée occupe a place chez l'encadrant, without compter in the results."""
    from apps.accounts.models import Enseignant

    projet(donnees, isi, Enseignant.objects.get(nom_complet="Karim Libre"), confirmee=False)
    t = tableau(doyen)
    assert lignes(t, "Charge des encadrants")["Karim Libre"] == ["MI", 1, 4, 3]
    assert tuiles(t)["Étudiants avec un sujet"] == ("73 %", "8 sur 11 en binôme")
    assert lignes(t, "Vœu obtenu par les binômes")["Vœu n° 1"][0] == 2


def test_un_etudiant_dans_deux_campagnes_ne_compte_qu_une_fois(donnees, isi, doyen):
    etudiant = Affectation.objects.filter(sujet__filiere=isi, campagne=donnees).first().binome.etudiants[0]
    startup = campagne(type_sujet=TypeSujet.STARTUP)
    MembreBinome.objects.create(binome=Binome.objects.create(campagne=startup), etudiant=etudiant, campagne=startup)
    assert tuiles(tableau(doyen))["Étudiants avec un sujet"] == ("89 %", "8 sur 9 en binôme")


def test_notes_non_publiees_jamais_moyennees(donnees, rsd, doyen):
    t = tableau(doyen, filiere="M2-RSD")
    assert tuiles(t)["Moyenne des PFE"] == ("—", "notes publiées : 0")
    notes = next(g for s in t.sections for g in s.graphiques if g.titre == "Répartition des notes")
    assert notes.vide


def test_filtres_annee_et_filiere(donnees, doyen):
    ancienne = tableau(doyen, annee="2025-2026")
    assert tuiles(ancienne)["Étudiants avec un sujet"] == ("100 %", "2 sur 2 en binôme")
    assert tuiles(ancienne)["Stages acceptés"] == ("1", "dont clôturés : 1")
    phy = tableau(doyen, filiere="M2-PHY")
    assert phy.portee.startswith("M2-PHY") and phy.comparaison is None
    assert tuiles(phy)["Moyenne des PFE"][0] == "11,50"
    inconnu = tableau(doyen, annee="1999-2000", filiere="M2-XYZ")
    assert (inconnu.annee, inconnu.filiere) == ("2026-2027", None)


# --- Portée --------------------------------------------------------------------


def test_responsable_de_filiere_limite_a_sa_filiere(donnees, isi, mi):
    compte = EnseignantFactory(departement=mi)
    donner_role(compte, "RESPONSABLE_FILIERE", PorteeRole.FILIERE, isi)
    t = tableau(compte, filiere="M2-PHY")  # a program hors portée is ignorée
    assert [f.code for f in t.filieres] == ["M2-ISI"] and t.filiere is None
    assert tuiles(t)["Étudiants avec un sujet"] == ("80 %", "4 sur 5 en binôme")
    assert tuiles(t)["Moyenne des PFE"] == ("15,00", "notes publiées : 2")
    assert tuiles(t)["Stages acceptés"][0] == "1"
    assert set(lignes(t, "Sujets par statut")) == {"M2-ISI"}
    assert lignes(t, "Charge des encadrants")["Amina Pleine"] == ["MI", 3, 3, 0]  # loads réelle, program RSD comprise
    assert "Yacine Physique" not in lignes(t, "Charge des encadrants")


def test_chef_de_departement_limite_a_son_departement(donnees, chef_mi):
    t = tableau(chef_mi)
    assert t.portee == "Mathématiques et Informatique"
    assert [ligne[0] for ligne in t.comparaison["lignes"]] == ["M2-ISI", "M2-RSD"]
    assert lignes(t, "Entreprises d'accueil") == {"Numidia": [1, "100 %"]}


def test_responsable_des_stages_ne_voit_que_les_stages(donnees, client):
    agent = AgentFactory(email="stages@test.local")
    donner_role(agent, "RESPONSABLE_STAGES")
    t = tableau(agent)
    assert [s.ancre for s in t.sections] == ["stages"] and t.comparaison is None
    assert tuiles(t) == {
        "Demandes de stage": ("4", "en attente de l'entreprise : 1"),
        "Stages acceptés": ("2", "dont clôturés : 1"),
        "Conventions signées": ("1", "sur 2 établies"),
        "Indemnités payées": ("9\xa0000 DA", "dossiers payés : 1"),
    }
    connecter(client, agent)
    page = client.get(URL).content.decode()
    assert "Répartition des notes" not in page and "Amina Pleine" not in page


def test_responsable_des_stages_et_de_filiere(donnees, isi):
    """the role « internships » couvre the faculté, but n'ouvre not the PFE of others filières."""
    agent = AgentFactory()
    donner_role(agent, "RESPONSABLE_STAGES")
    donner_role(agent, "RESPONSABLE_FILIERE", PorteeRole.FILIERE, isi)
    t = tableau(agent)
    assert [f.code for f in t.filieres_pfe] == ["M2-ISI"] and len(t.filieres_stages) == 3
    assert tuiles(t)["Projets actifs"][0] == "1" and tuiles(t)["Stages acceptés"][0] == "2"


def test_acces_reserve_a_la_permission(client, etudiant):
    assert client.get(URL).status_code == 302
    connecter(client, etudiant)
    assert client.get(URL).status_code == 403


def test_attribution_terminee_ferme_l_acces(client, doyen):
    hier = timezone.localdate() - datetime.timedelta(days=1)
    AttributionRole.objects.filter(utilisateur=doyen).update(date_debut=hier, date_fin=hier)
    connecter(client, doyen)
    assert client.get(URL).status_code == 403


# --- Menu and page ----------------------------------------------------------------


def test_menu_sans_doublon(chef_mi, admin_plateforme):
    """a seule Input by Account, same quand the role and the section Administration the proposent."""
    for compte, libelle in ((chef_mi, "Statistiques du département"), (admin_plateforme, "Statistiques")):
        entrees = [e.libelle for _titre, section in menu_pour(compte) for e in section
                   if e.url == "dashboard:statistiques"]
        assert entrees == [libelle]


def test_page_complete_et_en_lecture_seule(donnees, client, doyen):
    connecter(client, doyen)
    page = client.get(reverse("dashboard:statistiques"), {"annee": "2026-2027"}).content.decode()
    contenu = page[page.index('<main id="contenu"'):page.index("</main>")]
    for texte in ("Sujets et affectation", "Charge des encadrants", "Répartition des notes", "Comparaison des filières"):
        assert texte in contenu
    assert 'method="post"' not in contenu
    # Autant of tableaux that of graphiques remplis, more the comparaison
    assert contenu.count("<table") == contenu.count("data-graphique") + 1
    # a virgule décimale in a largeur casserait the barre
    assert not re.search(r"(?:width|--longueur): *[\d.]*,", contenu)


def test_page_sans_aucune_donnee(client, doyen, isi):
    connecter(client, doyen)
    reponse = client.get(URL)
    assert reponse.status_code == 200
    page = reponse.content.decode()
    assert "Aucune donnée pour ce choix." in page
    assert page.count("data-graphique") == 2  # restent the loads and the disponibilité of encadrants


def test_page_en_arabe(donnees, client, doyen):
    client.post(reverse("set_language"), {"language": "ar", "next": URL})
    connecter(client, doyen)
    page = client.get(URL).content.decode()
    contenu = page[page.index('<main id="contenu"'):page.index("</main>")]
    assert "الإحصائيات" in contenu and "عبء الإشراف لكل أستاذ" in contenu
    for francais in ("Sujets", "Vœu", "Projets", "Voir le tableau", "Aucune donnée", "du total"):
        assert francais not in contenu
    assert not re.search(r"(?:width|--longueur): *[\d.]*,", contenu)


def test_nombre_de_requetes_stable(donnees, doyen, isi, django_assert_max_num_queries):
    """the number of requests not dépend not of number of projects."""
    for _i in range(5):
        projet(donnees, isi, EnseignantFactory(departement=isi.departement))
    with django_assert_max_num_queries(25):
        t = tableau(doyen)
        assert t.tuiles and t.sections and t.comparaison and t.portee
