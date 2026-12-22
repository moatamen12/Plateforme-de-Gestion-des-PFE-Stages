"""
Année 2025-2026 rejouée du début à la fin : campagnes, vœux, affectation par mérite, recours, suivi,
soutenances (session de juin et rattrapage), résultats publiés et bibliothèque.
"""

import datetime
from decimal import Decimal

from django.utils import timezone

from apps.accounts.models import Etudiant, Filiere
from apps.core.audit import journaliser
from apps.core.textes import en_francais
from apps.pfe import services as pfe
from apps.pfe import services_classique as classique
from apps.pfe.models import CampagneAffectation, DecisionAvis, FormationStartup, SujetPFE, TypeSujet
from apps.soutenances import services as soutenances
from apps.soutenances.models import GrilleEvaluation, RoleJury, Salle, SessionSoutenance, Soutenance, TypeElement
from apps.suivi import services as suivi
from apps.suivi.models import DossierProjet, ModeRencontre

from .comptes import RENTREE
from .outils import ANNEE_PASSEE, archive_code, binome, compte, document, horloge, parametres, sujet, u

ANCIENS = [
    ("Hichem Bensaid", "M2-ISI", "15.80"), ("Rania Ouldali", "M2-ISI", "14.90"),
    ("Zakaria Messaoudi", "M2-ISI", "14.20"), ("Amel Khelifi", "M2-ISI", "13.80"),
    ("Nassim Rezki", "M2-ISI", "13.10"), ("Dounia Larbaoui", "M2-ISI", "12.30"), ("Tarek Boukhari", "M2-ISI", "12.00"),
    ("Selma Benyahia", "M2-RSD", "14.40"), ("Fares Mokrani", "M2-RSD", "13.60"),
    ("Ilyes Hadjadj", "M2-ISI", "13.90"), ("Maya Sellami", "M2-ISI", "13.50"), ("Aymen Djelloul", "M2-ISI", "12.80"),
    ("Nesrine Amrani", "L3-INFO", "14.60"), ("Samy Kebir", "L3-INFO", "13.30"),
]


def d(mois, jour, annee=2026):
    return datetime.date(annee, mois, jour)


def remplir():
    if CampagneAffectation.objects.filter(annee_universitaire=ANNEE_PASSEE).exists():
        return False
    isi, rsd = Filiere.objects.get(code="M2-ISI"), Filiere.objects.get(code="M2-RSD")
    with horloge(RENTREE):
        for i, (nom, filiere, moyenne) in enumerate(ANCIENS, 1):
            compte(Etudiant, f"ancien{i}", nom, filiere=Filiere.objects.get(code=filiere), moyenne=Decimal(moyenne),
                   matricule=f"E2025{i:03d}")
    # Valeurs de l'époque : la date de fin des PFE, surtout, fixe les échéances des livrables.
    with parametres(date_fin_pfe="2026-06-15", delai_recours_jours="7", nb_max_voeux="5", taille_min_jury="2"):
        _classique(isi, rsd)
        _startup(isi)
        for dossier in DossierProjet.objects.filter(affectation__campagne__annee_universitaire=ANNEE_PASSEE):
            _derouler(dossier)
        _soutenances(isi, rsd)
        _bibliotheque()


def _campagne(type_, ouverture, cloture, capacite):
    campagne = CampagneAffectation.objects.create(annee_universitaire=ANNEE_PASSEE, type=type_, capacite_max_sujet=capacite,
                                                  date_ouverture=ouverture, date_cloture=cloture)
    journaliser(u("chef.mi"), "CAMPAGNE_CREEE", f"Campagne#{campagne.pk}", en_francais(campagne.__str__))
    return campagne


# --- PFE classique : vœux, affectation par mérite, recours -----------------------------------------------------------

def _classique(isi, rsd):
    a = {i: u(f"ancien{i}") for i in range(1, 10)}
    chef, resp_isi, resp_rsd = u("chef.mi"), u("resp.isi"), u("resp.rsd")

    with horloge(d(11, 20, 2025)):
        campagne = _campagne(TypeSujet.CLASSIQUE, d(12, 1, 2025), d(12, 21, 2025), 1)
        classique.fixer_quotas(campagne, {isi: 5, rsd: 3}, u("vicedoyen"))
    with horloge(d(11, 24, 2025)):
        ged, sentiments, anomalies, absences, emplois = [
            sujet(campagne, isi, u(enseignant), titre, description, technologies, valide_par=resp_isi)
            for enseignant, titre, description, technologies in [
                ("enseignant1", "Gestion électronique de documents pour la faculté",
                 "Numériser, classer et rechercher les dossiers administratifs, avec droits d'accès par service.",
                 "Django, Elasticsearch, Tesseract"),
                ("enseignant2", "Analyse de sentiments en dialecte algérien",
                 "Constituer un corpus de commentaires et comparer des modèles de classification multilingues.",
                 "Python, Transformers, FastAPI"),
                ("enseignant3", "Détection d'anomalies dans les transactions électroniques",
                 "Repérer les opérations suspectes par apprentissage non supervisé et expliquer chaque alerte.",
                 "Python, scikit-learn, PostgreSQL"),
                ("enseignant4", "Application mobile de suivi des absences",
                 "Pointage par QR code, justification en ligne et statistiques pour les enseignants.",
                 "Flutter, Django REST"),
                ("resp.isi", "Optimisation des emplois du temps par algorithme génétique",
                 "Produire un emploi du temps sans conflit en respectant les contraintes des salles et des enseignants.",
                 "Java, OptaPlanner"),
            ]]
        refuse = sujet(campagne, isi, u("enseignant4"), "Site vitrine d'une association",
                       "Réaliser le site web de présentation d'une association locale.", "WordPress")
        pfe.changer_statut_sujet(refuse, "refuser", resp_isi, "Le sujet est trop limité pour un projet de Master 2.")
        kubernetes = sujet(campagne, rsd, resp_rsd, "Déploiement automatisé d'un cluster Kubernetes",
                           "Automatiser l'installation, la supervision et la mise à jour d'un cluster universitaire.",
                           "Ansible, Kubernetes, Prometheus", valide_par=resp_rsd)
        capteurs = sujet(campagne, rsd, u("enseignant5"), "Routage économe en énergie pour réseaux de capteurs",
                         "Comparer par simulation plusieurs protocoles de routage et proposer une variante hybride.",
                         "OMNeT++, Python", valide_par=resp_rsd)

    with horloge(d(12, 3, 2025)):
        b1 = binome(campagne, a[1], a[2])
        for s in (sentiments, anomalies, ged):
            classique.ajouter_voeu(b1, s, a[1])
        classique.deplacer_voeu(b1, anomalies, -1, a[2])
        b2 = pfe.creer_binome(a[3], campagne)
        pfe.repondre_invitation(pfe.inviter(b2, a[3], a[5]), a[5], False)  # Nassim préfère travailler seul
        pfe.repondre_invitation(pfe.inviter(b2, a[3], a[4]), a[4], True)
        classique.classer_voeux(b2, [anomalies, absences, ged], a[3])
        b3 = pfe.creer_binome(a[5], campagne)
        for s in (sentiments, ged, absences):
            classique.ajouter_voeu(b3, s, a[5])
        classique.retirer_voeu(b3, absences, a[5])
        essai = binome(campagne, a[6], a[7])
        pfe.quitter_binome(essai, a[7])  # Tarek quitte le binôme, puis revient
        pfe.repondre_invitation(pfe.inviter(essai, a[6], a[7]), a[7], True)
        b4 = essai
        classique.classer_voeux(b4, [anomalies, sentiments], a[6])
        b5 = binome(campagne, a[8], a[9])
        classique.classer_voeux(b5, [kubernetes, capteurs], a[8])

    with horloge(d(12, 19, 2025)):
        pfe.cloturer_campagne(campagne, chef)
        campagne.refresh_from_db()
    with horloge(d(12, 20, 2025)):
        classique.lancer_affectation(campagne, isi, resp_isi)
        # Dounia et Tarek n'ont obtenu aucun vœu : le responsable essaie un sujet, le retire, puis en choisit un autre.
        provisoire = classique.affecter_manuellement(b4, ged, resp_isi)
        classique.retirer_affectation(provisoire, resp_isi)
        classique.affecter_manuellement(b4, emplois, resp_isi)
        classique.lancer_affectation(campagne, isi, resp_isi)
        classique.lancer_affectation(campagne, rsd, resp_rsd)
    with horloge(d(12, 22, 2025)):
        classique.publier_affectation(campagne, isi, resp_isi)
        classique.publier_affectation(campagne, rsd, resp_rsd)
    with horloge(d(12, 24, 2025)):
        accepte = classique.deposer_recours(
            b2, "Le sujet obtenu porte sur le développement mobile, que nous n'avons jamais étudié ; la gestion "
                "documentaire figure aussi dans nos vœux.", a[3])
        rejete = classique.deposer_recours(b4, "Nous aurions préféré un sujet sur l'analyse de données.", a[6])
    with horloge(d(12, 28, 2025)):
        classique.traiter_recours(accepte, resp_isi, True, "Le sujet demandé est encore libre : il vous est attribué.",
                                  nouveau_sujet=SujetPFE.objects.get(pk=ged.pk))
        classique.traiter_recours(rejete, resp_isi, False, "Les sujets d'analyse de données sont attribués à des "
                                                           "binômes mieux classés ; votre affectation est maintenue.")


# --- Startup : idée, avis de l'incubateur, formation -----------------------------------------------------------------

def _startup(isi):
    ilyes, maya, aymen = u("ancien10"), u("ancien11"), u("ancien12")
    incubateur, enseignant2, enseignant5 = u("incubateur"), u("enseignant2"), u("enseignant5")
    with horloge(d(11, 10, 2025)):
        campagne = _campagne(TypeSujet.STARTUP, d(11, 15, 2025), d(1, 15), 1)
        serre = sujet(campagne, isi, enseignant5, "Serre connectée pour jeunes agriculteurs",
                      "Piloter l'arrosage et la ventilation d'une serre depuis un téléphone, avec un modèle de location.",
                      "ESP32, MQTT, Django", valide_par=u("resp.isi"))
    with horloge(d(11, 25, 2025)):
        b6 = binome(campagne, ilyes, maya)
        idee = pfe.proposer_idee(b6, {
            "titre_idee": "KhedmaLink — artisans et particuliers",
            "description": "Application qui met en relation des particuliers et des artisans vérifiés de la wilaya.",
            "objectifs": "Réduire le délai de recherche d'un artisan et fiabiliser les avis des clients.",
            "technologies": "Flutter, Django REST, PostgreSQL",
        }, [enseignant2, u("enseignant4")], ilyes,
            business_plan=document("business-plan-khedmalink.pdf", "Business plan — KhedmaLink", [
                "Marché : 40 000 foyers à Mostaganem.", "Revenus : commission de 8 % par intervention."], ilyes),
            bmc=document("bmc-khedmalink.pdf", "Business model canvas — KhedmaLink", [
                "Segments : particuliers, artisans indépendants."], ilyes))
        b7 = binome(campagne, aymen)
        candidature = pfe.postuler(b7, serre, "Ma famille exploite une serre à Mazagran.", aymen)
    with horloge(d(11, 29, 2025)):
        pfe.donner_avis(idee, incubateur, DecisionAvis.A_CORRIGER, "Chiffrez le coût d'acquisition des artisans.")
        pfe.demander_modification(candidature, enseignant5, "Décrivez vos compétences en électronique.")
    with horloge(d(12, 3, 2025)):
        pfe.mettre_a_jour_documents(idee, maya, bmc=document(
            "bmc-khedmalink-v2.pdf", "Business model canvas — KhedmaLink (v2)", [
                "Coût d'acquisition estimé : 1 200 DA par artisan."], maya))
        pfe.resoumettre(candidature, aymen, {"motivation": "Ma famille exploite une serre à Mazagran et j'ai déjà "
                                                           "programmé des cartes ESP32 pendant ma licence."})
    with horloge(d(12, 8, 2025)):
        pfe.donner_avis(idee, incubateur, DecisionAvis.FAVORABLE, "Modèle convaincant, à tester sur un quartier pilote.")
        pfe.accepter(idee, enseignant2)
        pfe.accepter(candidature, enseignant5)
    with horloge(d(1, 5)):
        debut = timezone.now().replace(hour=9, minute=0, second=0, microsecond=0) + datetime.timedelta(days=13)
        formation = FormationStartup.objects.create(
            intitule="Présenter son projet à des investisseurs", description="Structurer un pitch de cinq minutes.",
            date_debut=debut, date_fin=debut + datetime.timedelta(hours=4), lieu="Incubateur UMAB, salle 1",
            representant=incubateur)
        journaliser(incubateur, "FORMATION_CREEE", f"Formation#{formation.pk}", formation.intitule)
        pfe.inscrire_participants(formation, [b6, b7], incubateur)
    with horloge(d(1, 19)):
        formation.cloturee = True
        formation.save(update_fields=["cloturee"])
        journaliser(incubateur, "FORMATION_CLOTUREE", f"Formation#{formation.pk}", formation.intitule)


# --- Suivi : livrables, journal, rencontres --------------------------------------------------------------------------

def _derouler(dossier):
    """Un projet mené à son terme : chaque livrable déposé puis validé, journal tenu, rencontres faites."""
    etudiants, encadrant = dossier.etudiants, dossier.encadrant
    auteur, nom = etudiants[0], etudiants[0].nom_complet.split()[-1].lower()
    for quand, taches, difficultes in [
        (d(1, 18), "Étude de l'existant et rédaction du cahier des charges.", ""),
        (d(3, 8), "Conception de la base de données et premier prototype.", "Peu de données de test disponibles."),
        (d(4, 26), "Développement des fonctions principales et tests avec des utilisateurs.", ""),
        (d(5, 20), "Corrections et rédaction du mémoire.", "Mise en forme de la bibliographie."),
    ]:
        with horloge(quand, 18):
            suivi.ajouter_entree(dossier, auteur, quand, taches, difficultes)
    for quand, compte_rendu in [
        (d(1, 25), "Cahier des charges relu ensemble ; le périmètre est réduit à trois modules."),
        (d(4, 12), "Démonstration du prototype. Priorité aux tests avant d'ajouter des fonctions."),
    ]:
        with horloge(quand - datetime.timedelta(days=4)):
            rencontre = suivi.planifier_rencontre(dossier, encadrant, {
                "date": timezone.now() + datetime.timedelta(days=4), "duree": 45, "mode": ModeRencontre.PRESENTIEL,
                "lieu_ou_lien": "Bureau 12, bloc A", "ordre_du_jour": "Avancement et prochaines étapes"})
        with horloge(quand, 11):
            suivi.rediger_compte_rendu(rencontre, encadrant, compte_rendu)
    for livrable in dossier.livrables.order_by("date_limite", "ordre"):
        depot = livrable.date_limite - datetime.timedelta(days=4)
        fichier = f"{livrable.get_type_display().lower().replace(' ', '-')}-{nom}"
        with horloge(depot, 16):
            if livrable.type == "CODE":
                piece = archive_code(f"{fichier}.zip", auteur)
            else:
                piece = document(f"{fichier}.pdf", f"{livrable.titre} — {dossier.titre}",
                                 [dossier.sujet.description, f"Technologies : {dossier.sujet.technologies}."], auteur)
            suivi.deposer_version(livrable, piece, auteur, "Version relue par le binôme.")
        with horloge(depot + datetime.timedelta(days=2), 10):
            suivi.valider_livrable(livrable, encadrant)


# --- Soutenances : session de juin, absence, rattrapage --------------------------------------------------------------

def _grilles(chef):
    with horloge(d(4, 20)):
        for type_, libelle in [(TypeSujet.CLASSIQUE, "Grille PFE classique"), (TypeSujet.STARTUP, "Grille PFE Startup")]:
            grille = GrilleEvaluation.objects.create(libelle=libelle, annee=ANNEE_PASSEE, type=type_)
            for groupe, poids, criteres in [("Mémoire", 50, [("Rédaction", 40), ("Contenu technique", 60)]),
                                            ("Soutenance", 50, [("Exposé", 50), ("Réponses aux questions", 50)])]:
                parent = soutenances.ajouter_element(grille, chef, TypeElement.GROUPE, groupe, poids)
                for critere, part in criteres:
                    soutenances.ajouter_element(grille, chef, TypeElement.CRITERE, critere, part, 20, parent)
            soutenances.valider_grille(grille, chef)


def tenir(soutenance, date, heure, notes, note_bp=None, corrections="", date_limite=None):
    """Séance ouverte, évaluée par tous les votants, puis délibérée par le président. `notes` : une par votant."""
    soutenance = Soutenance.objects.get(pk=soutenance.pk)  # planning et jury à jour
    president = soutenance.jury.president()
    with horloge(date, heure):
        soutenances.marquer_tenue(soutenance, president)
        if note_bp is not None:
            soutenances.enregistrer_bp_bmc(soutenance, u("incubateur"), "Sofiane Rahmani", Decimal(note_bp),
                                           "Modèle économique cohérent et marché bien étudié.")
        criteres = soutenances.grille_pour(soutenance).criteres()
        votants = [p.utilisateur for p in soutenance.jury.membres() if p.vote]
        for membre, note in zip(votants, notes):
            soutenances.evaluer(soutenance, membre, {c.pk: Decimal(note) + i % 2 for i, c in enumerate(criteres)},
                                "Travail sérieux, présentation claire.", valider=True)
        return soutenances.deliberer(soutenance, president, corrections=corrections, date_limite=date_limite)


def _dossier(numero):
    return DossierProjet.objects.get(affectation__binome__membres__etudiant=u(f"ancien{numero}"))


def _soutenances(isi, rsd):
    chef, resp_isi, resp_rsd = u("chef.mi"), u("resp.isi"), u("resp.rsd")
    _grilles(chef)
    a1 = Salle.objects.get_or_create(code="A1", defaults={"batiment": "Bloc A", "capacite": 40})[0]
    a2 = Salle.objects.get_or_create(code="A2", defaults={"batiment": "Bloc A", "capacite": 30})[0]

    def session(filiere, intitule, debut, fin, acteur):
        return soutenances.enregistrer_session(SessionSoutenance(
            filiere=filiere, intitule=intitule, annee_universitaire=ANNEE_PASSEE, date_debut=debut, date_fin=fin), acteur)

    def jury(session_, designation, membres, acteur):
        j = soutenances.constituer_jury(session_, designation, [(u(m), r) for m, r in membres], acteur)
        return soutenances.approuver_jury(j, chef)

    P, R, E = RoleJury.PRESIDENT, RoleJury.RAPPORTEUR, RoleJury.EXAMINATEUR
    h = datetime.time
    with horloge(d(6, 5)):
        juin = session(isi, "Session de juin 2026", d(6, 14), d(6, 25), resp_isi)
        jury_a = jury(juin, "Jury A — Données et IA", [("enseignant5", P), ("enseignant3", R), ("enseignant2", E)], resp_isi)
        jury_b = jury(juin, "Jury B — Applications web", [("vicedoyen", P), ("enseignant1", R), ("resp.isi", E)], resp_isi)
        prevues = {n: soutenances.planifier(juin, _dossier(n), salle, j, date, heure, 45, resp_isi)[0]
                   for n, salle, j, date, heure in [
                       (1, a1, jury_a, d(6, 16), h(9)), (5, a1, jury_a, d(6, 16), h(10)),
                       (3, a2, jury_b, d(6, 16), h(9)), (6, a2, jury_b, d(6, 16), h(10)),
                       (10, a1, jury_a, d(6, 17), h(9)), (12, a2, jury_a, d(6, 17), h(10))]}
        soutenances.publier_planning(juin, resp_isi)
        juin_rsd = session(rsd, "Session de juin 2026", d(6, 14), d(6, 20), resp_rsd)
        jury_c = jury(juin_rsd, "Jury Réseaux et cloud", [("enseignant5", P), ("resp.rsd", R)], resp_rsd)
        prevues[8] = soutenances.planifier(juin_rsd, _dossier(8), a1, jury_c, d(6, 18), h(9), 45, resp_rsd)[0]
        soutenances.publier_planning(juin_rsd, resp_rsd)

    tenir(prevues[1], d(6, 16), 9, ("16", "17", "16.5"))
    tenir(prevues[5], d(6, 16), 10, ("13", "12.5", "14"), corrections="Compléter l'analyse des erreurs du modèle.",
          date_limite=d(7, 5))
    tenir(prevues[3], d(6, 16), 9, ("14", "15", "14.5"))
    with horloge(d(6, 16), 10):
        soutenances.constater_absence(Soutenance.objects.get(pk=prevues[6].pk), u("vicedoyen"), "aucun membre du binôme présent après 20 minutes")
    tenir(prevues[10], d(6, 17), 9, ("15", "16", "16"), note_bp="15.5")
    tenir(prevues[12], d(6, 17), 10, ("11", "12", "12.5"), note_bp="12")
    tenir(prevues[8], d(6, 18), 9, ("15", "14.5"))
    with horloge(d(6, 26)):
        soutenances.publier_resultats(juin, chef)
        soutenances.publier_resultats(juin_rsd, chef)
        soutenances.cloturer_session(juin_rsd, resp_rsd)

    # Rapport corrigé demandé par le jury : déposé puis validé, il attend la bibliothèque.
    corrige, auteur = _dossier(5), u("ancien5")
    with horloge(d(7, 2)):
        suivi.deposer_version(corrige.rapport_final(), document("memoire-rezki-corrige.pdf", corrige.titre, [
            corrige.sujet.description, "L'analyse des erreurs du modèle a été complétée."], auteur), auteur,
            "Corrections demandées par le jury.")
        suivi.valider_livrable(corrige.rapport_final(), corrige.encadrant)

    # Le binôme absent en juin soutient en septembre.
    with horloge(d(9, 1)):
        rattrapage = session(isi, "Session de rattrapage — septembre 2026", d(9, 10), d(9, 20), resp_isi)
        jury_d = jury(rattrapage, "Jury de rattrapage", [("enseignant5", P), ("resp.isi", R)], resp_isi)
        reportee, _ = soutenances.planifier(rattrapage, _dossier(6), a1, jury_d, d(9, 14), h(10), 45, resp_isi,
                                            soutenance=Soutenance.objects.get(pk=prevues[6].pk))
        soutenances.publier_planning(rattrapage, resp_isi)
        juin.refresh_from_db()
        soutenances.cloturer_session(juin, resp_isi)
    tenir(reportee, d(9, 14), 10, ("11", "11.5"))
    with horloge(d(9, 22)):
        soutenances.publier_resultats(rattrapage, chef)
        soutenances.cloturer_session(rattrapage, resp_isi)


# --- Bibliothèque ----------------------------------------------------------------------------------------------------

def _bibliotheque():
    """Quatre mémoires archivés, un renvoyé au binôme ; ceux de Nassim et de Dounia restent à contrôler."""
    biblio = u("biblio")
    for numero, date, mots_cles in [
        (1, d(7, 6), "apprentissage non supervisé, anomalies, paiement électronique"),
        (3, d(7, 6), "GED, recherche plein texte, OCR"),
        (8, d(7, 8), "Kubernetes, Ansible, supervision"),
        (10, d(7, 8), "startup, services à domicile, application mobile"),
    ]:
        dossier = _dossier(numero)
        with horloge(date):
            suivi.archiver_rapport(dossier, biblio, True, resume=dossier.sujet.description.split("\n\nObjectifs")[0],
                                   mots_cles=mots_cles)
    with horloge(d(7, 9)):
        suivi.archiver_rapport(_dossier(12), biblio, False, motif="La page de garde ne mentionne ni l'encadrant ni "
                                                                 "l'année universitaire.")
