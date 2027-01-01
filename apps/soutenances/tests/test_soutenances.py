"""defenses : conflits, juries, grilles, notation, délibération, PV, publication, BP/BMC, accès and écrans."""

import datetime
from decimal import Decimal
from io import BytesIO

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from pypdf import PdfReader

from apps.accounts.tests.factories import MOT_DE_PASSE, EtudiantFactory
from apps.core.models import JournalAudit, ParametrePlateforme
from apps.notifications.models import Notification
from apps.pfe import services as pfe
from apps.pfe.evenements import publier_confirmation
from apps.pfe.models import Affectation, Binome, MembreBinome, StatutSujet, SujetPFE, TailleGroupe
from apps.soutenances import services
from apps.soutenances.generateurs import GenerateurPV
from apps.soutenances.models import (
    ElementGrille,
    GrilleEvaluation,
    ResultatFinal,
    RoleJury,
    Salle,
    SessionSoutenance,
    Soutenance,
    StatutSoutenance,
)
from apps.suivi import services as suivi
from apps.suivi.models import DossierProjet, StatutDossier, StatutLivrable
from apps.stages.tests.conftest import doc  # noqa: F401  (fixture)

from .conftest import creer_grille, noter

pytestmark = pytest.mark.django_db
JOUR = datetime.timedelta(days=1)


def connecter(client, user):
    assert client.login(username=user.email, password=MOT_DE_PASSE)


def projet(campagne, filiere, enseignant, *membres, titre="Second projet"):
    sujet = SujetPFE.objects.create(titre=titre, description="…", type=campagne.type, statut=StatutSujet.AFFECTE,
                                    annee_universitaire="2026-2027", enseignant=enseignant, filiere=filiere,
                                    campagne=campagne)
    binome = Binome.objects.create(campagne=campagne)
    for e in membres:
        MembreBinome.objects.create(binome=binome, etudiant=e, campagne=campagne)
    affectation = Affectation.objects.create(campagne=campagne, binome=binome, sujet=sujet)
    publier_confirmation([affectation])
    return DossierProjet.objects.get(affectation=affectation)


# --- Planification and conflits (patron Spécification) --------------------------------------


@pytest.fixture
def second(campagne, isi, ens3, meriem):
    return projet(campagne, isi, ens3, meriem)


def test_conflit_de_salle_et_de_jury(soutenance, second, salle, jury, session, ens1, ens2, ens3, resp_isi, aujourd_hui):
    autre_salle = Salle.objects.create(code="A2", capacite=20)
    autre_jury = services.constituer_jury(session, "Jury 2", [(ens3, RoleJury.PRESIDENT), (resp_isi, RoleJury.EXAMINATEUR)],
                                          resp_isi)

    def essayer(s, j, heure):
        return services.planifier(session, second, s, j, aujourd_hui, heure, 45, resp_isi)

    with pytest.raises(ValidationError):  # same salle, créneaux which themselves chevauchent
        essayer(salle, jury, datetime.time(9, 30))
    with pytest.raises(ValidationError):  # other salle, but ens3 is already invité in the jury 1
        essayer(autre_salle, autre_jury, datetime.time(9, 30))
    s, _ = essayer(salle, autre_jury, datetime.time(9, 45))  # créneau which commence à the end of previous
    assert s.statut == StatutSoutenance.PLANIFIEE


def test_conflit_d_etudiant(soutenance, campagne_classique, session, isi, ens3, lina, resp_isi, mi, aujourd_hui):
    from apps.accounts.tests.factories import EnseignantFactory

    d = projet(campagne_classique, isi, ens3, lina)
    membres = [(EnseignantFactory(departement=mi), RoleJury.PRESIDENT), (EnseignantFactory(departement=mi), RoleJury.EXAMINATEUR)]
    jury = services.constituer_jury(session, "Jury 2", membres, resp_isi)
    salle = Salle.objects.create(code="A2", capacite=20)
    with pytest.raises(ValidationError):
        services.planifier(session, d, salle, jury, aujourd_hui, datetime.time(9, 15), 45, resp_isi)


def test_dates_et_doublon_refuses(soutenance, dossier, second, session, salle, jury, resp_isi, aujourd_hui):
    for date in (aujourd_hui - JOUR, aujourd_hui + 11 * JOUR):
        with pytest.raises(ValidationError):
            services.planifier(session, second, salle, jury, date, datetime.time(14, 0), 45, resp_isi)
    with pytest.raises(ValidationError, match="déjà une soutenance"):
        services.planifier(session, dossier, salle, jury, aujourd_hui, datetime.time(14, 0), 45, resp_isi)
    with pytest.raises(ValidationError, match="en dehors de ces dates"):
        session.date_debut = aujourd_hui + JOUR
        services.enregistrer_session(session, resp_isi)


def test_reprogrammer_annuler_replanifier_dans_une_autre_session(publiee, salle, resp_isi, chef_mi, ens1, ens2, isi, lina,
                                                                 aujourd_hui):
    services.planifier(publiee.session, publiee.dossier, salle, publiee.jury, aujourd_hui + JOUR, datetime.time(10, 0), 45,
                       resp_isi, soutenance=publiee)
    assert publiee.statut == StatutSoutenance.REPORTEE
    with pytest.raises(ValidationError, match="motif"):
        services.annuler(publiee, resp_isi, " ")
    services.annuler(publiee, resp_isi, "Salle indisponible")
    assert publiee.motif == "Salle indisponible"
    assert Notification.objects.filter(destinataire=lina, titre="Soutenance annulée").exists()

    septembre = services.enregistrer_session(SessionSoutenance(
        filiere=isi, intitule="Session de septembre", annee_universitaire="2026-2027", date_debut=aujourd_hui + 60 * JOUR,
        date_fin=aujourd_hui + 65 * JOUR), resp_isi)
    jury = services.constituer_jury(septembre, "Jury S", [(ens2, RoleJury.PRESIDENT), (ens1, RoleJury.EXAMINATEUR)], resp_isi)
    services.planifier(septembre, publiee.dossier, salle, jury, aujourd_hui + 61 * JOUR, datetime.time(10, 0), 45, resp_isi,
                       soutenance=publiee)
    s = Soutenance.objects.get()
    assert (s.session, s.motif, s.est_a_venir) == (septembre, "", True)


# --- juries and publication of schedule ------------------------------------------------------


def test_groupe_fige_quand_la_soutenance_est_planifiee(soutenance, dossier, ens1, resp_isi, isi):
    """Une fois la soutenance planifiée, l'encadrant n'ajoute plus d'étudiant ; son annulation rouvre le groupe."""
    TailleGroupe.objects.update_or_create(type="STARTUP", defaults={"minimum": 1, "maximum": 3})
    nouveau = EtudiantFactory(filiere=isi)
    with pytest.raises(ValidationError, match="soutenance est en préparation"):
        pfe.ajouter_etudiant(dossier.binome, nouveau, ens1)
    services.annuler(soutenance, resp_isi, "Salle indisponible")
    pfe.ajouter_etudiant(Binome.objects.get(pk=dossier.binome.pk), nouveau, ens1)
    assert nouveau in dossier.etudiants


def test_regles_du_jury(session, ens1, ens2, ens3, resp_isi):
    P, E, I = RoleJury.PRESIDENT, RoleJury.EXAMINATEUR, RoleJury.INVITE
    for membres in ([(ens1, P)], [(ens1, P), (ens2, P)], [(ens1, E), (ens2, E)], [(ens1, P), (ens1, E)],
                    [(ens1, P), (ens2, I), (ens3, I)]):  # the invités not comptent not
        with pytest.raises(ValidationError):
            services.constituer_jury(session, "Jury", membres, resp_isi)
    with pytest.raises(PermissionDenied):
        services.constituer_jury(session, "Jury", [(ens1, P), (ens2, E)], ens1)


def test_modifier_un_jury_retire_l_approbation(jury, chef_mi, ens1, ens2, resp_isi):
    services.approuver_jury(jury, chef_mi)
    services.constituer_jury(jury.session, "Jury 1", [(ens1, RoleJury.PRESIDENT), (ens2, RoleJury.EXAMINATEUR)], resp_isi, jury)
    jury.refresh_from_db()
    assert not jury.approuve and jury.approuve_par is None
    assert [p.role_jury for p in jury.membres()] == ["PRESIDENT", "EXAMINATEUR"]


def test_publication_bloquee_par_un_jury_non_approuve(soutenance, jury, chef_mi, resp_isi, lina, ens2, incubateur):
    with pytest.raises(ValidationError, match="Jury 1"):
        services.publier_planning(soutenance.session, resp_isi)
    assert not Notification.objects.filter(destinataire=lina, titre__startswith="Votre soutenance").exists()
    services.approuver_jury(jury, chef_mi)
    services.publier_planning(soutenance.session, resp_isi)
    for user in (lina, ens2, incubateur):  # students, jury and, for a PFE Startup, l'incubateur
        assert Notification.objects.filter(destinataire=user, titre__startswith="Votre soutenance").exists()
    with pytest.raises(ValidationError, match="déjà publié"):
        services.publier_planning(soutenance.session, resp_isi)


def test_planning_publie_exige_un_jury_approuve(publiee, second, salle, ens2, ens3, resp_isi, aujourd_hui):
    jury = services.constituer_jury(publiee.session, "Jury 2", [(ens3, RoleJury.PRESIDENT), (ens2, RoleJury.EXAMINATEUR)],
                                    resp_isi)
    with pytest.raises(ValidationError, match="approuvé"):
        services.planifier(publiee.session, second, salle, jury, aujourd_hui, datetime.time(15, 0), 45, resp_isi)


# --- Grille (patron Composite) and calculation (patron strategy) ----------------------------------


def test_anomalies_et_validation_de_la_grille(chef_mi):
    g = GrilleEvaluation.objects.create(libelle="G", annee="2026-2027", type="CLASSIQUE")
    assert g.anomalies() == ["La grille est vide."]
    groupe = services.ajouter_element(g, chef_mi, "GROUPE", "Rapport", 60)
    services.ajouter_element(g, chef_mi, "CRITERE", "Oral", 30, 20)
    assert len(g.anomalies()) == 2  # 90 % at first niveau, and a group empty
    with pytest.raises(ValidationError):
        services.valider_grille(g, chef_mi)
    services.ajouter_element(g, chef_mi, "CRITERE", "Fond", 100, 20, groupe)
    services.ajouter_element(g, chef_mi, "CRITERE", "Questions", 10, 5)
    services.valider_grille(g, chef_mi)
    with pytest.raises(ValidationError, match="dupliquez"):
        services.ajouter_element(g, chef_mi, "CRITERE", "Bonus", 5, 5)
    copie = services.dupliquer_grille(g, chef_mi)
    assert not copie.validee and copie.anomalies() == [] and len(copie.criteres()) == 3


def test_supprimer_un_groupe_et_une_grille_imbriques(chef_mi):
    """on MySQL, the cascade of Django viole the contrainte {xor} if the enfants not partent not d'abord."""
    g = creer_grille(chef_mi, "CLASSIQUE")
    rapport = g.elements.get(libelle="Rapport")
    sous_groupe = services.ajouter_element(g, chef_mi, "GROUPE", "Annexes", 10, parent=rapport)
    services.ajouter_element(g, chef_mi, "CRITERE", "Code", 100, 20, sous_groupe)
    services.supprimer_element(rapport, chef_mi)
    assert [e.libelle for e in g.elements.all()] == ["Oral"]
    copie = creer_grille(chef_mi, "CLASSIQUE")
    services.supprimer_grille(copie, chef_mi)
    assert not ElementGrille.objects.filter(grille_racine_id=copie.pk).exists()


def test_calcul_pondere(tenue, grille, ens2):
    # report : (16 + 14) / 2 = 15/20 → 0,75 × 40 % ; oral : 8/10 → 0,8 × 60 % ; total 0,78 → 15,60/20
    evaluation = noter(tenue, grille, ens2, 16, 14, 8)
    assert evaluation.note_finale == Decimal("15.60")


def test_brouillon_incomplet_et_bornes(tenue, grille, ens1, ens2, ens3, lina):
    structure = next(c for c in grille.criteres() if c.libelle == "Structure")
    e = services.evaluer(tenue, ens2, {structure.pk: Decimal(12)}, "", valider=False)
    assert not e.validee and e.note_finale is None
    with pytest.raises(ValidationError, match="Critères non notés"):
        services.evaluer(tenue, ens2, {}, "", valider=True)
    with pytest.raises(ValidationError, match="comprise entre"):
        services.evaluer(tenue, ens2, {structure.pk: Decimal(21)}, "", valider=False)
    for intrus in (ens3, lina):  # invité without vote, student
        with pytest.raises((PermissionDenied, ValidationError)):
            services.evaluer(tenue, intrus, {structure.pk: Decimal(12)}, "", valider=False)


def test_le_jury_garde_la_meme_grille(tenue, grille, ens1, ens2, chef_mi):
    noter(tenue, grille, ens2, 16, 14, 8)
    services.valider_grille(services.dupliquer_grille(grille, chef_mi), chef_mi)  # new grille en cours of notation
    assert services.grille_pour(tenue) == grille


# --- session, délibération, procès-verbal, publication -------------------------------------------


def test_binome_absent(publiee, ens2, resp_isi, lina, chef_mi, salle, aujourd_hui):
    services.constater_absence(publiee, ens2, "aucune justification")
    assert publiee.statut == StatutSoutenance.ANNULEE and publiee.motif == "Groupe absent : aucune justification"
    assert Notification.objects.filter(destinataire=resp_isi, titre__startswith="Soutenance non tenue").exists()
    assert Notification.objects.filter(destinataire=lina, titre="Soutenance non tenue").exists()
    assert JournalAudit.objects.filter(action="SOUTENANCE_NON_TENUE").exists()
    services.planifier(publiee.session, publiee.dossier, salle, publiee.jury, aujourd_hui + JOUR, datetime.time(9, 0), 45,
                       resp_isi, soutenance=publiee)
    assert publiee.est_a_venir


def test_seance_ouverte_seulement_par_le_president_a_la_bonne_date(publiee, ens1, ens2, resp_isi, salle, aujourd_hui):
    with pytest.raises(PermissionDenied):
        services.marquer_tenue(publiee, ens1)
    services.planifier(publiee.session, publiee.dossier, salle, publiee.jury, aujourd_hui + JOUR, datetime.time(9, 0), 45,
                       resp_isi, soutenance=publiee)
    with pytest.raises(ValidationError):
        services.marquer_tenue(publiee, ens2)


def test_flux_complet_jusqu_a_la_note_de_l_etudiant(evaluee, ens1, ens2, chef_mi, lina, omar, client):
    # jury : (15,60 + 12,00) / 2 = 13,80 ; BP/BMC 16 à 25 % → 14,35
    pv = services.deliberer(evaluee, ens2)
    assert pv.note_jury == Decimal("14.35") and pv.reference.startswith("FSEI/PV")
    assert set(ResultatFinal.objects.values_list("etudiant__nom_complet", "note_finale", "mention", "publie")) == {
        ("Lina Haddad", Decimal("14.35"), "Bien", False), ("Omar Saidi", Decimal("14.35"), "Bien", False)}
    evaluee.dossier.refresh_from_db()
    assert evaluee.dossier.statut == StatutDossier.SOUTENU
    with pytest.raises(ValidationError):
        services.deliberer(evaluee, ens2)  # a seule fois
    with pytest.raises(ValidationError):
        noter(evaluee, services.grille_pour(evaluee), ens1, 20, 20, 10)  # more of grade after the PV

    texte = PdfReader(BytesIO(GenerateurPV().rendre_pdf(pv))).pages[0].extract_text()
    for attendu in (pv.reference, "Lina Haddad", "14,35", "Signé électroniquement", "Nadia Mansouri"):
        assert attendu in texte

    connecter(client, lina)
    page = client.get(reverse("soutenances:ma_soutenance")).content.decode()
    assert "14,35" not in page and "dès sa publication" in page
    services.publier_resultats(evaluee.session, chef_mi)
    page = client.get(reverse("soutenances:ma_soutenance")).content.decode()
    assert "14,35" in page and "Bien" in page
    assert Notification.objects.filter(destinataire=omar, titre="Résultat de votre soutenance publié").exists()


def test_deliberation_reservee_au_president_et_complete(tenue, grille, ens1, ens2, incubateur):
    with pytest.raises(PermissionDenied):
        services.deliberer(tenue, ens1)
    noter(tenue, grille, ens2, 16, 14, 8)
    with pytest.raises(ValidationError, match="Yacine Larbi"):
        services.deliberer(tenue, ens2)
    noter(tenue, grille, ens1, 12, 12, 6)
    with pytest.raises(ValidationError, match="BP/BMC"):
        services.deliberer(tenue, ens2)
    ParametrePlateforme.objects.filter(cle="poids_note_bp_bmc").delete()
    ParametrePlateforme.objects.create(cle="poids_note_bp_bmc", valeur="0", description="…")
    assert services.deliberer(tenue, ens2).note_jury == Decimal("13.80")


def test_corrections_demandees_puis_rapport_corrige_a_archiver(evaluee, ens1, ens2, lina, doc, aujourd_hui):  # noqa: F811
    with pytest.raises(ValidationError, match="date limite"):
        services.deliberer(evaluee, ens2, corrections="Revoir le chapitre 2")
    pv = services.deliberer(evaluee, ens2, corrections="Revoir le chapitre 2", date_limite=aujourd_hui + 10 * JOUR)
    rapport = evaluee.dossier.rapport_final()
    assert rapport.statut == StatutLivrable.A_CORRIGER and rapport.date_limite == pv.date_limite_corrections
    assert "Revoir le chapitre 2" in rapport.commentaires.last().texte
    notification = Notification.objects.get(destinataire=lina, titre__startswith="Corrections du rapport")
    assert "14" not in notification.message  # the grade reste confidentielle jusqu'à its publication
    assert not suivi.rapports_a_archiver().exists()
    suivi.deposer_version(rapport, doc(), lina)
    rapport.refresh_from_db()
    suivi.valider_livrable(rapport, ens1)
    assert suivi.rapports_a_archiver().get() == evaluee.dossier


def test_bp_bmc(soutenance, publiee, incubateur, ens2, resp_isi, salle, aujourd_hui, campagne_classique, isi, ens3, meriem):
    services.enregistrer_bp_bmc(publiee, incubateur, "Nadia Mansouri")
    assert Notification.objects.filter(destinataire=ens2, titre__startswith="Évaluateur BP/BMC désigné").exists()
    with pytest.raises(PermissionDenied):
        services.enregistrer_bp_bmc(publiee, ens2, "Nadia Mansouri", Decimal(12))
    with pytest.raises(ValidationError):
        services.enregistrer_bp_bmc(publiee, incubateur, "Nadia Mansouri", Decimal(21))
    services.enregistrer_bp_bmc(publiee, incubateur, "Nadia Mansouri", Decimal(12))
    assert Notification.objects.filter(destinataire=ens2, titre__startswith="Note BP/BMC transmise").exists()
    with pytest.raises(ValidationError, match="Startup"):
        classique = projet(campagne_classique, isi, ens3, meriem)
        s, _ = services.planifier(publiee.session, classique, salle, publiee.jury, aujourd_hui, datetime.time(11, 0), 45, resp_isi)
        services.enregistrer_bp_bmc(s, incubateur, "Nadia Mansouri")


def test_publication_reservee_au_departement(evaluee, ens2, resp_isi, chef_mi, pc):
    services.deliberer(evaluee, ens2)
    with pytest.raises(PermissionDenied):
        services.publier_resultats(evaluee.session, resp_isi)
    services.publier_resultats(evaluee.session, chef_mi)
    with pytest.raises(ValidationError):
        services.publier_resultats(evaluee.session, chef_mi)
    services.cloturer_session(evaluee.session, resp_isi)
    assert SessionSoutenance.objects.get().cloturee


# --- Accès and écrans -----------------------------------------------------------------------------


def test_rien_n_est_visible_avant_la_publication(soutenance, lina, ens2, incubateur, client):
    fiche = reverse("soutenances:soutenance", args=[soutenance.pk])
    connecter(client, lina)
    assert "pas encore planifiée" in client.get(reverse("soutenances:ma_soutenance")).content.decode()
    assert "Voir la soutenance" not in client.get(reverse("suivi:dossier", args=[soutenance.dossier_id])).content.decode()
    for user in (ens2, incubateur):
        connecter(client, user)
        assert client.get(fiche).status_code == 403


def test_acces_refuses(evaluee, ens1, ens2, ens3, incubateur, lina, meriem, client, phy, pc):
    from apps.accounts.models import PorteeRole
    from apps.accounts.tests.factories import EnseignantFactory, donner_role

    pv = reverse("soutenances:telecharger_pv", args=[evaluee.pk])
    evaluer = reverse("soutenances:evaluer", args=[evaluee.pk])
    fiche = reverse("soutenances:soutenance", args=[evaluee.pk])
    services.deliberer(evaluee, ens2)
    chef_pc = EnseignantFactory(departement=pc)
    donner_role(chef_pc, "CHEF_DEPARTEMENT", PorteeRole.DEPARTEMENT, pc)
    for user, url, attendu in [
        (ens3, evaluer, 403), (lina, evaluer, 403), (lina, pv, 403), (incubateur, pv, 403), (chef_pc, fiche, 403),
        (chef_pc, reverse("soutenances:session", args=[evaluee.session_id]), 403), (meriem, fiche, 302), (ens3, pv, 200),
        (lina, reverse("soutenances:sessions"), 403), (ens1, reverse("soutenances:grilles"), 403),
        (ens1, reverse("soutenances:publication_notes"), 403),
    ]:
        connecter(client, user)
        assert client.get(url).status_code == attendu, (user.nom_complet, url)


def test_notes_des_membres_confidentielles_avant_la_deliberation(tenue, grille, ens1, ens2, resp_isi, client):
    noter(tenue, grille, ens2, 16, 14, 8)
    fiche = reverse("soutenances:soutenance", args=[tenue.pk])
    for user, visible in [(ens1, False), (resp_isi, False), (ens2, True)]:
        connecter(client, user)
        page = client.get(fiche).content.decode()
        assert ("15,60" in page or "15.60" in page) is visible, user.nom_complet


def test_parcours_dans_les_ecrans(client, dossier, salle, ens1, ens2, resp_isi, chef_mi, incubateur, lina, isi, grille, aujourd_hui):
    """the same circuit, but by the formulaires and the boutons of pages."""
    def poster(user, nom, *args, **donnees):
        connecter(client, user)
        reponse = client.post(reverse(f"soutenances:{nom}", args=args), donnees, follow=True)
        assert reponse.status_code == 200, nom
        erreurs = [str(m) for m in reponse.context["messages"] if m.level_tag == "error"] if reponse.context else []
        assert not erreurs, erreurs
        return reponse

    poster(resp_isi, "creer_session", filiere=isi.pk, intitule="Session de juin", annee_universitaire="2026-2027",
           date_debut=aujourd_hui, date_fin=aujourd_hui + JOUR)
    se = SessionSoutenance.objects.get()
    poster(resp_isi, "creer_jury", se.pk, designation="Jury 1", membre_0=ens2.pk, role_0="PRESIDENT", membre_1=ens1.pk,
           role_1="EXAMINATEUR")
    jury = se.jurys.get()
    poster(resp_isi, "session", se.pk, dossier=dossier.pk, salle=salle.pk, jury=jury.pk, date=aujourd_hui, heure="09:00", duree=45)
    s = Soutenance.objects.get()
    poster(chef_mi, "approuver_jury", jury.pk)
    poster(resp_isi, "publier_planning", se.pk)
    poster(ens2, "action_soutenance", s.pk, "tenue")
    champs = {f"critere_{c.pk}": "8" for c in grille.criteres()}
    poster(ens2, "evaluer", s.pk, **champs, appreciation="Bien", brouillon="1")
    assert not s.evaluations.get().validee
    for membre in (ens2, ens1):
        poster(membre, "evaluer", s.pk, **champs, appreciation="Bien", valider="1")
    fiche = SimpleUploadedFile("fiche.pdf", b"%PDF-1.4 fiche", content_type="application/pdf")
    poster(incubateur, "enregistrer_bp_bmc", s.pk, evaluateur="Nadia Mansouri", note="14", appreciation="Clair", fiche=fiche)
    poster(ens2, "deliberer", s.pk, decisions="", corrections="Figures à numéroter", date_limite=aujourd_hui + 5 * JOUR)
    poster(chef_mi, "publier_resultats", se.pk)
    connecter(client, lina)
    page = client.get(reverse("soutenances:ma_soutenance")).content.decode()
    assert "Figures à numéroter" in page and "Déposer le rapport corrigé" in page
    connecter(client, ens2)
    assert client.get(reverse("soutenances:telecharger_pv", args=[s.pk])).content.startswith(b"%PDF")
    assert client.get(reverse("soutenances:fiche_bp_bmc", args=[s.pk])).status_code == 200


def test_ecrans(evaluee, ens1, ens2, chef_mi, resp_isi, incubateur, lina, meriem, client, admin_plateforme):
    brouillon = creer_grille(chef_mi, "CLASSIQUE")
    ecrans = {
        resp_isi: [("sessions",), ("creer_session",), ("session", evaluee.session_id), ("modifier_session", evaluee.session_id),
                   ("creer_jury", evaluee.session_id), ("modifier_jury", evaluee.jury_id), ("salles",),
                   ("modifier_salle", evaluee.salle_id), ("soutenance", evaluee.pk)],
        chef_mi: [("jurys_a_approuver",), ("publication_notes",), ("grilles",), ("grille", brouillon.pk),
                  ("grille", services.grille_pour(evaluee).pk), ("soutenance", evaluee.pk)],
        ens2: [("mes_soutenances",), ("soutenance", evaluee.pk)],
        ens1: [("mes_soutenances",), ("soutenance", evaluee.pk)],
        incubateur: [("startup",), ("soutenance", evaluee.pk)],
        lina: [("ma_soutenance",)], meriem: [("ma_soutenance",)],
    }
    for etape in ("avant", "après"):
        for user, pages in ecrans.items():
            connecter(client, user)
            assert client.get(reverse("dashboard:accueil")).status_code == 200
            for nom, *args in pages:
                assert client.get(reverse(f"soutenances:{nom}", args=args)).status_code == 200, (etape, user.nom_complet, nom)
        if etape == "avant":
            services.deliberer(evaluee, ens2)
    connecter(client, lina)
    client.cookies["django_language"] = "ar"
    assert 'dir="rtl"' in client.get(reverse("soutenances:ma_soutenance")).content.decode()


def test_actions_des_grilles_dans_les_ecrans(chef_mi, client):
    connecter(client, chef_mi)
    client.post(reverse("soutenances:grilles"), {"libelle": "G", "annee": "2026-2027", "type": "CLASSIQUE"})
    g = GrilleEvaluation.objects.get()
    url = reverse("soutenances:grille", args=[g.pk])
    client.post(url, {"type_element": "GROUPE", "libelle": "Rapport", "ponderation": "100", "parent": ""})
    groupe = g.elements.get()
    client.post(url, {"type_element": "CRITERE", "libelle": "Fond", "ponderation": "100", "note_max": "20", "parent": groupe.pk})
    assert groupe.enfants.count() == 1
    client.post(reverse("soutenances:action_grille", args=[g.pk, "valider"]))
    client.post(reverse("soutenances:action_grille", args=[g.pk, "dupliquer"]))
    client.post(reverse("soutenances:action_grille", args=[g.pk, "supprimer"]))  # validée : conservée
    copie = GrilleEvaluation.objects.get(validee=False)
    client.post(reverse("soutenances:supprimer_element", args=[copie.elements.get(parent=None).pk]))
    client.post(reverse("soutenances:action_grille", args=[copie.pk, "supprimer"]))
    assert list(GrilleEvaluation.objects.all()) == [g]
