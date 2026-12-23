"""defenses en cours : à noter, à délibérer, reportée, annulée, à venir, publiée, grade BP/BMC attendue."""

import datetime
from decimal import Decimal


from apps.accounts.models import Filiere
from apps.core.audit import journaliser
from apps.pfe.evenements import publier_confirmation
from apps.pfe.models import Affectation, Binome, MembreBinome, StatutSujet, SujetPFE, TypeSujet
from apps.soutenances import services
from apps.soutenances.models import GrilleEvaluation, RoleJury, Salle, SessionSoutenance, Soutenance
from apps.suivi import services as suivi
from apps.suivi.models import DossierProjet

from .annee_passee import tenir
from .outils import ANNEE, document, horloge, jour, u
from .pfe import campagne_de

P, R, E, I = RoleJury.PRESIDENT, RoleJury.RAPPORTEUR, RoleJury.EXAMINATEUR, RoleJury.INVITE


def _projet(campagne, filiere, titre, description, technologies, enseignant, membres):
    """
    project prêt à soutenir : report final déposé and validated. Écrit directement, car a affectation not themselves
    crée by the services that campagne ouverte and before the publication of results of the program.
    """
    with horloge(jour(-40)):
        sujet = SujetPFE.objects.create(
            titre=titre, description=description, technologies=technologies, type=campagne.type, capacite_max=1,
            statut=StatutSujet.AFFECTE, annee_universitaire=ANNEE, enseignant=enseignant, filiere=filiere,
            campagne=campagne)
        binome = Binome.objects.create(campagne=campagne)
        for etudiant in membres:
            MembreBinome.objects.create(binome=binome, etudiant=etudiant, campagne=campagne)
        affectation = Affectation.objects.create(campagne=campagne, binome=binome, sujet=sujet, manuelle=True)
        publier_confirmation([affectation])
    dossier = DossierProjet.objects.get(affectation=affectation)
    cahier, rapport = dossier.livrables.get(titre="Cahier des charges"), dossier.rapport_final()
    nom = membres[0].nom_complet.split()[-1].lower()
    with horloge(jour(-36)):
        suivi.deposer_version(cahier, document(f"cahier-{nom}.pdf", "Cahier des charges", [description], membres[0]),
                              membres[0])
    with horloge(jour(-35)):
        suivi.valider_livrable(cahier, enseignant)
    with horloge(jour(-12)):
        suivi.deposer_version(rapport, document(f"memoire-{nom}.pdf", titre, [
            description, f"Technologies : {technologies}."], membres[0]), membres[0], "Version soumise au jury.")
    with horloge(jour(-10)):
        suivi.valider_livrable(rapport, enseignant)
    return dossier


def remplir():
    if MembreBinome.objects.filter(etudiant=u("etudiant37")).exists():
        return False
    chef, resp_rsd, resp_isi = u("chef.mi"), u("resp.rsd"), u("resp.isi")
    e3, e4, e5 = u("enseignant3"), u("enseignant4"), u("enseignant5")
    rsd, isi = Filiere.objects.get(code="M2-RSD"), Filiere.objects.get(code="M2-ISI")
    classique, startup = campagne_de(TypeSujet.CLASSIQUE), campagne_de(TypeSujet.STARTUP)

    def e(*numeros):
        return [u(f"etudiant{n}") for n in numeros]

    a_noter = _projet(classique, rsd, "Équilibrage de charge pour serveurs web",
                      "Comparer plusieurs algorithmes d'équilibrage sous une charge réaliste.", "HAProxy, Locust", e4, e(37, 38))
    a_deliberer = _projet(classique, rsd, "Détection d'intrusions par analyse de journaux",
                          "Corréler les journaux de plusieurs serveurs pour repérer une attaque.", "Wazuh, Python", resp_rsd, e(39, 40))
    reporte = _projet(classique, rsd, "Voix sur IP pour l'administration",
                      "Déployer un service de téléphonie interne et mesurer sa qualité.", "Asterisk, SIP", e5, e(41, 42))
    annule = _projet(classique, rsd, "Cache distribué pour bibliothèque numérique",
                     "Réduire le temps d'accès aux documents les plus consultés.", "Redis, Nginx", e4, e(43))
    a_venir = _projet(classique, rsd, "Authentification unique pour les services du campus",
                      "Un seul compte pour la messagerie, la scolarité et la bibliothèque.", "Keycloak, OIDC", e3, e(44, 45))
    publie = _projet(classique, rsd, "Sauvegarde chiffrée hors site",
                     "Automatiser des sauvegardes chiffrées et vérifier leur restauration.", "Restic, MinIO", resp_rsd, e(46, 47))
    bp_attendu = _projet(startup, isi, "AgroLink — vente directe de produits agricoles",
                         "Mettre en relation producteurs et restaurateurs, avec livraison groupée.",
                         "Flutter, Django REST", e5, e(48, 49))

    with horloge(jour(-9)):
        labo, creee = Salle.objects.get_or_create(code="Labo 3", defaults={"batiment": "Bloc C", "capacite": 25})
        if creee:
            journaliser(resp_rsd, "SALLE_MODIFIEE", labo.code, str(labo))

        def session(filiere, intitule, acteur):
            return services.enregistrer_session(SessionSoutenance(
                filiere=filiere, intitule=intitule, annee_universitaire=ANNEE, date_debut=jour(-6), date_fin=jour(20)), acteur)

        def jury(session_, designation, membres, acteur):
            return services.approuver_jury(services.constituer_jury(session_, designation, membres, acteur), chef)

        s_rsd = session(rsd, "Session anticipée RSD", resp_rsd)
        jury_1 = jury(s_rsd, "Jury 1 — Réseaux", [(e5, P), (e3, R), (e4, E)], resp_rsd)
        # Composition modifiée before the publication : the jury must be approuvé a seconde fois.
        jury_2 = jury(s_rsd, "Jury 2 — Services", [(resp_rsd, P), (e3, R)], resp_rsd)
        jury_2 = services.approuver_jury(services.constituer_jury(
            s_rsd, "Jury 2 — Services", [(resp_rsd, P), (e3, R), (u("enseignant2"), I)], resp_rsd, jury=jury_2), chef)
        h = datetime.time
        prevues = {cle: services.planifier(s_rsd, dossier, labo, j, date, heure, 45, resp_rsd)[0]
                   for cle, dossier, j, date, heure in [
                       ("publie", publie, jury_1, jour(-5), h(9)), ("a_noter", a_noter, jury_1, jour(-1), h(9)),
                       ("a_deliberer", a_deliberer, jury_2, jour(-1), h(10)), ("annule", annule, jury_1, jour(2), h(9)),
                       ("reporte", reporte, jury_1, jour(3), h(9)), ("a_venir", a_venir, jury_2, jour(7), h(9))]}
        services.publier_planning(s_rsd, resp_rsd)

        s_isi = session(isi, "Session anticipée Startup", resp_isi)
        jury_3 = jury(s_isi, "Jury Startup", [(e4, P), (e5, E)], resp_isi)
        prevues["bp"] = services.planifier(s_isi, bp_attendu, labo, jury_3, jour(-1), h(14), 45, resp_isi)[0]
        services.publier_planning(s_isi, resp_isi)

    def actuelle(cle):
        return Soutenance.objects.get(pk=prevues[cle].pk)

    tenir(prevues["publie"], jour(-5), 9, ("17", "16.5", "17.5"))
    with horloge(jour(-4)):
        services.publier_resultats(s_rsd, chef)
    with horloge(jour(-3)):
        services.planifier(actuelle("reporte").session, reporte, labo, actuelle("reporte").jury, jour(8), datetime.time(9),
                           45, resp_rsd, soutenance=actuelle("reporte"))
        services.annuler(actuelle("annule"), resp_rsd, "L'étudiant est hospitalisé : une nouvelle date sera fixée.")

    with horloge(jour(-1), 9):  # enseignant5 has validated ; enseignant4 has a brouillon ; enseignant3 n'has not commencé
        s = actuelle("a_noter")
        services.marquer_tenue(s, e5)
        criteres = services.grille_pour(s).criteres()
        services.evaluer(s, e5, {c.pk: Decimal("14.5") for c in criteres}, "Bonne maîtrise des outils.", valider=True)
        services.evaluer(s, e4, {c.pk: Decimal("13") for c in criteres[:2]}, "À compléter après relecture du rapport.")
    with horloge(jour(-1), 10):  # all the votants have validated : resp.rsd can délibérer
        s = actuelle("a_deliberer")
        services.marquer_tenue(s, resp_rsd)
        for membre, note in ((resp_rsd, "16"), (e3, "15.5")):
            services.evaluer(s, membre, {c.pk: Decimal(note) for c in criteres}, "Démarche rigoureuse.", valider=True)
    with horloge(jour(-6)):
        services.enregistrer_bp_bmc(actuelle("bp"), u("incubateur"), "Sofiane Rahmani")
    with horloge(jour(-1), 14):  # the jury has noté ; il manque the grade BP/BMC of l'incubateur
        s = actuelle("bp")
        services.marquer_tenue(s, e4)
        for membre, note in ((e4, "14"), (e5, "15")):
            services.evaluer(s, membre, {c.pk: Decimal(note) for c in services.grille_pour(s).criteres()},
                             "Prototype convaincant.", valider=True)

    # Grille of l'an prochain : copie en brouillon, à relire puis à validate
    grille = GrilleEvaluation.objects.filter(annee=ANNEE, type=TypeSujet.CLASSIQUE, validee=True).first()
    if grille and not GrilleEvaluation.objects.filter(annee="2027-2028").exists():
        services.dupliquer_grille(grille, chef, annee="2027-2028")
