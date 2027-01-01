"""PFE of l'year en cours : affectation publiée and recours (M2-RSD), topics à traiter, applications Startup."""

import datetime

from apps.accounts.models import Etudiant, Filiere
from apps.core.audit import journaliser
from apps.core.textes import en_francais
from apps.pfe import services
from apps.pfe import services_classique as classique
from apps.pfe.models import (
    CampagneAffectation,
    DecisionAvis,
    LancementAffectation,
    MembreBinome,
    QuotaFiliere,
    SujetPFE,
    TypeSujet,
)

from .outils import (
    ANNEE,
    binome,
    classer_promotion,
    compte,
    document,
    existe,
    horloge,
    jour,
    parametres,
    sujet,
    u,
)


def campagne_de(type_):
    return CampagneAffectation.objects.get(annee_universitaire=ANNEE, type=type_)


def ouvrir_plus_tot(campagne, date):
    """the campagne of démonstration vient d'ouvrir : on avance its ouverture for y placer a historique."""
    if campagne.date_ouverture > date:
        campagne.date_ouverture = date
        campagne.save(update_fields=["date_ouverture"])
        journaliser(u("chef.mi"), "CAMPAGNE_MODIFIEE", f"Campagne#{campagne.pk}", en_francais(campagne.__str__))


# --- M2-RSD : results publiés, a recours à traiter, a binôme resté without topic --------------------------------------

def affectation_rsd():
    """
    the program M2-RSD has a avance on M2-ISI : vœux, affectation and publication are faits, puis the
    campagne is prolongée for the others filières. a recours attend `resp.rsd`, and Reda n'has not of topic.
    """
    campagne, rsd = campagne_de(TypeSujet.CLASSIQUE), Filiere.objects.get(code="M2-RSD")
    if LancementAffectation.objects.filter(campagne=campagne, filiere=rsd).exists():
        return False
    cloture = campagne.date_cloture
    ouvrir_plus_tot(campagne, jour(-45))
    campagne.date_cloture = jour(-10)
    campagne.save(update_fields=["date_cloture"])
    resp = u("resp.rsd")
    e = {i: u(f"etudiant{i}") for i in range(30, 35)}
    with parametres(delai_recours_jours="7", nb_max_voeux="5"):
        with horloge(jour(-38)):
            classique.fixer_quotas(campagne, {rsd: 5}, u("vicedoyen"))
            iot, wan, _edge = [
                sujet(campagne, rsd, u(enseignant), titre, description, technologies, valide_par=resp)
                for enseignant, titre, description, technologies in [
                    ("enseignant3", "Sécurisation d'un réseau IoT universitaire",
                     "Segmenter les objets connectés du campus, détecter les comportements anormaux et automatiser "
                     "la mise en quarantaine.", "Zeek, Python, VLAN"),
                    ("enseignant5", "Mesure de la qualité de service des liaisons entre sites",
                     "Sonder les liaisons de l'université et prévoir leur saturation.", "SmokePing, InfluxDB, Grafana"),
                    ("resp.rsd", "Orchestration de conteneurs en périphérie de réseau",
                     "Répartir des conteneurs entre serveurs centraux et équipements proches des utilisateurs.",
                     "K3s, Go, MQTT")]]
        with horloge(jour(-30)):
            classique.classer_voeux(binome(campagne, e[30], e[31]), [iot, wan], e[30])
            b2 = binome(campagne, e[32], e[33])
            classique.classer_voeux(b2, [iot, wan], e[32])
            classique.classer_voeux(binome(campagne, e[34]), [iot], e[34])
        with horloge(jour(-9)):
            classique.lancer_affectation(campagne, rsd, resp)
        with horloge(jour(-4)):
            classique.publier_affectation(campagne, rsd, resp)
        with horloge(jour(-2)):
            classique.deposer_recours(b2, "Nous avons déjà réalisé un projet de supervision réseau en M1 et "
                                          "souhaitons travailler sur la sécurité ou la conteneurisation.", e[32])
    campagne.date_cloture = cloture
    campagne.save(update_fields=["date_cloture"])
    with horloge(jour(-8)):
        journaliser(u("chef.mi"), "CAMPAGNE_MODIFIEE", f"Campagne#{campagne.pk}", en_francais(campagne.__str__))


# --- topics in all leurs états, and the program of department Physique and Chimie ------------------------------------

def sujets_et_voeux():
    campagne = campagne_de(TypeSujet.CLASSIQUE)
    if SujetPFE.objects.filter(campagne=campagne, enseignant=u("enseignant4")).exists():
        return False
    ouvrir_plus_tot(campagne, jour(-45))
    isi, rsd, phy = (Filiere.objects.get(code=c) for c in ("M2-ISI", "M2-RSD", "M2-PHY"))
    enseignant4, resp_phy = u("enseignant4"), u("resp.phy")
    with horloge(min(jour(-6), campagne.date_cloture)):
        # validated, but not again publié ; corrigé a fois by l'teacher
        s = sujet(campagne, isi, u("enseignant5"), "Aide à la décision pour les emplois du temps",
                  "Construire des emplois du temps sans conflit de salle ni d'enseignant.", "OR-Tools, Django")
        s.description += " Le prototype sera essayé sur les données d'un semestre."
        services.changer_statut_sujet(services.soumettre_sujet(s, u("enseignant5")), "valider", u("resp.isi"))
        # very proche d'a topic publié and d'a mémoire archivé : l'alerte of similarity s'displays à the validation.
        sujet(campagne, isi, enseignant4, "Détection de la fraude bancaire par apprentissage automatique",
              "Comparer des modèles d'apprentissage (forêts aléatoires, XGBoost) sur des transactions anonymisées et "
              "proposer un tableau de bord d'alertes.", "Python, scikit-learn")
        refuse = sujet(campagne, isi, enseignant4, "Page de présentation du laboratoire",
                       "Créer une page web qui présente les activités du laboratoire.", "HTML, CSS")
        services.changer_statut_sujet(refuse, "refuser", u("resp.isi"), "Élargissez le périmètre : une page statique "
                                                                       "ne suffit pas pour un projet de Master 2.")
        sujet(campagne, rsd, u("enseignant3"), "Réseau privé virtuel à base de WireGuard pour le télétravail",
              "Déployer, superviser et documenter un accès distant pour le personnel.", "WireGuard, Ansible")

        if not QuotaFiliere.objects.filter(campagne=campagne, filiere=phy).exists():
            classique.fixer_quotas(campagne, {phy: 3}, u("vicedoyen"))
        couches = sujet(campagne, phy, resp_phy, "Simulation de couches minces pour cellules solaires",
                        "Modéliser l'absorption de couches minces et comparer aux mesures du laboratoire.",
                        "Python, COMSOL", valide_par=u("chef.pc"))
        alliages = sujet(campagne, phy, u("chef.pc"), "Caractérisation d'alliages à mémoire de forme",
                         "Étudier la transition de phase d'alliages nickel-titane par diffraction de rayons X.",
                         "Diffraction X, Origin", valide_par=resp_phy)
        sujet(campagne, phy, resp_phy, "Capteur de gaz à base d'oxyde de zinc",
              "Élaborer un capteur et mesurer sa sensibilité à plusieurs gaz.", "Dépôt par spray, Labview")
    with horloge(min(jour(-3), campagne.date_cloture)):
        siham, anouar = u("etudiant35"), u("etudiant36")
        classique.classer_voeux(binome(campagne, siham, anouar), [couches, alliages], siham)


# --- Startup : each status of application and each avis of l'incubateur --------------------------------------------

def startup():
    campagne, isi = campagne_de(TypeSujet.STARTUP), Filiere.objects.get(code="M2-ISI")
    e = {i: u(f"etudiant{i}") for i in range(20, 29)}
    if MembreBinome.objects.filter(etudiant=e[20], campagne=campagne).exists():
        return False
    ouvrir_plus_tot(campagne, jour(-75))
    enseignant3, enseignant4, enseignant5 = u("enseignant3"), u("enseignant4"), u("enseignant5")
    incubateur, resp = u("incubateur"), u("resp.isi")

    with horloge(jour(-74)):
        telemedecine = sujet(campagne, isi, enseignant3, "Télémédecine pour les zones rurales",
                             "Téléconsultation à faible débit, dossier patient partagé et prise de rendez-vous, avec un "
                             "modèle économique destiné aux communes.", "Django, WebRTC", valide_par=resp)
        dechets = sujet(campagne, isi, enseignant4, "Tri des déchets assisté par la caméra du téléphone",
                        "Reconnaître un déchet en photo, indiquer le bon bac et récompenser les gestes de tri.",
                        "Flutter, TensorFlow Lite", valide_par=resp)
        mentorat = sujet(campagne, isi, enseignant5, "Mentorat entre diplômés et étudiants",
                         "Mettre en relation des diplômés et des étudiants autour d'un projet professionnel.",
                         "Django, React", valide_par=resp)

    # Ghiles and Nihad : idée acceptée (the suivi of project is rempli by the scénario next)
    with horloge(jour(-72)):
        b = binome(campagne, e[20], e[21])
        idee = services.proposer_idee(b, {
            "titre_idee": "SmartParking — places libres en temps réel",
            "description": "Des capteurs signalent les places libres et l'application guide le conducteur.",
            "objectifs": "Réduire de moitié le temps passé à chercher une place au centre-ville.",
            "technologies": "Flutter, Django, MQTT, ESP32",
        }, [enseignant3, u("enseignant2")], e[20],
            business_plan=document("business-plan-smartparking.pdf", "Business plan — SmartParking", [
                "Clients : communes et parkings privés.", "Revenus : abonnement mensuel par place équipée."], e[20]),
            bmc=document("bmc-smartparking.pdf", "Business model canvas — SmartParking", [
                "Partenaires clés : communes, installateurs de capteurs."], e[20]))
    with horloge(jour(-68)):
        services.donner_avis(idee, incubateur, DecisionAvis.FAVORABLE, "Besoin réel, clients identifiés.")
    with horloge(jour(-64)):
        services.accepter(idee, enseignant3)

    # Abdelkader and Hana : topic obtenu, but project à l'arrêt (delay signalé)
    with horloge(jour(-63)):
        c = services.postuler(binome(campagne, e[22], e[23]), dechets, "Le tri nous tient à cœur.", e[22])
    with horloge(jour(-61)):
        services.accepter(c, enseignant4)

    # Lamia and Mounir : refus, avis défavorable, retrait, puis a new idée that personne n'has again examinée
    with horloge(jour(-30)):
        b = binome(campagne, e[25], e[26])
        c = services.postuler(b, telemedecine, "Nous voulons travailler dans la santé numérique.", e[25])
        idee = services.proposer_idee(b, {
            "titre_idee": "TouristDZ — guide des plages", "description": "Un guide des plages de la côte ouest.",
            "objectifs": "Faire connaître les plages peu fréquentées.", "technologies": "WordPress",
        }, [enseignant4], e[25])
    with horloge(jour(-26)):
        services.refuser(c, enseignant3, "Le sujet demande une expérience de la vidéo en temps réel que votre "
                                         "candidature ne montre pas.")
        services.donner_avis(idee, incubateur, DecisionAvis.DEFAVORABLE, "Le marché est saisonnier et aucun revenu "
                                                                         "n'est identifié.")
        services.refuser(idee, enseignant4, "L'incubateur a rendu un avis défavorable : revoyez le modèle économique.")
    with horloge(jour(-12)):
        c = services.postuler(b, mentorat, "Projet proche de notre expérience associative.", e[26])
    with horloge(jour(-11)):
        services.retirer(c, e[26])
    with horloge(jour(-3)):
        services.proposer_idee(b, {
            "titre_idee": "EduKit — kits de robotique pour collégiens",
            "description": "Des kits de montage en location, accompagnés de cours vidéo en arabe.",
            "objectifs": "Équiper dix collèges de la wilaya la première année.",
            "technologies": "Arduino, Django, Vue.js",
        }, [enseignant5, resp], e[25],
            bmc=document("bmc-edukit.pdf", "Business model canvas — EduKit", [
                "Segments : collèges, associations.", "Revenus : location trimestrielle."], e[25]))

    # Racim : modifications demandées by l'encadrant
    with horloge(jour(-8)):
        c = services.postuler(binome(campagne, e[24]), telemedecine, "Je suis motivé par ce sujet.", e[24])
    with horloge(jour(-6)):
        services.demander_modification(c, enseignant3, "Précisez vos compétences en développement web et votre "
                                                       "disponibilité pour les tests sur le terrain.")

    # Asma has annulé a first invitation and attend the Response of Yacine ; Billel (etudiant29) reste without binôme
    with horloge(jour(-2)):
        b = services.creer_binome(e[27], campagne)
        invitation = services.inviter(b, e[27], u("etudiant29"))
    with horloge(jour(-1)):
        services.annuler_invitation(invitation, e[27])
        services.inviter(b, e[27], e[28])


def arrivee_a_accepter():
    """Selma est seule sur un projet accepté : elle a invité Idir, qui a dit oui. `enseignant5` doit répondre."""
    if existe("etudiant50"):
        return False
    campagne, isi = campagne_de(TypeSujet.STARTUP), Filiere.objects.get(code="M2-ISI")
    enseignant5 = u("enseignant5")
    with horloge(datetime.date(2026, 9, 20)):
        selma, idir = (
            compte(Etudiant, f"etudiant{numero}", nom, filiere=isi, moyenne=moyenne, matricule=f"E2026{numero:03d}")
            for numero, nom, moyenne in [(50, "Selma Ghezali", "13.10"), (51, "Idir Benamara", "12.30")])
        classer_promotion(isi)
    with horloge(jour(-20)):
        covoiturage = sujet(campagne, isi, enseignant5, "Covoiturage entre les campus",
                            "Partager les trajets quotidiens entre les sites de l'université, avec un partage des frais.",
                            "Flutter, Django", valide_par=u("resp.isi"))
    with horloge(jour(-15)):
        candidature = services.postuler(binome(campagne, selma), covoiturage,
                                        "Je fais ce trajet tous les jours et plusieurs camarades sont intéressés.", selma)
    with horloge(jour(-12)):
        services.accepter(candidature, enseignant5)
    with horloge(jour(-2)):
        invitation = services.inviter(services.binome_de(selma, campagne), selma, idir)
    with horloge(jour(-1)):
        services.repondre_invitation(invitation, idir, True)
