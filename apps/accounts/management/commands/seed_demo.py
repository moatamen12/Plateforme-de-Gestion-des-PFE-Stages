"""
data of démonstration : a Account by role, and at less a data by cas d'usage.

    python manage.py seed_demo

this commande crée the accounts and the premiers scénarios of each phase ; `apps/core/demo` complète
with a year 2025-2026 entière and the others situations of l'year en cours.
Relançable : rien n'is supprimé, and a scénario already en place n'is not rejoué.
all the accounts have the mot of passe « demo1234 ». none email n'is envoyé.
Réservé at développement : refuse of s'exécuter if DEBUG=False (sauf --force).
"""

from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import (
    AgentAdministratif,
    AttributionRole,
    ContactEntreprise,
    Departement,
    Enseignant,
    Etudiant,
    Filiere,
    PorteeRole,
    RepresentantIncubateur,
    Role,
    Service,
    Utilisateur,
)
from apps.accounts.rbac import synchroniser_rbac
from apps.accounts.services import attribuer_role_de_base
from apps.core import demo
from apps.core.demo.outils import DOMAINE, MOT_DE_PASSE, classer_promotion, empreinte_mot_de_passe, sans_emails
from apps.stages.models import Entreprise

A_ESSAYER = [
    ("chef.mi", "campagnes, jurys à approuver, notes à publier, recours"),
    ("resp.rsd", "recours à traiter, soutenance à délibérer, planning"),
    ("resp.isi", "sujets à valider, jury et planning des soutenances"),
    ("enseignant3", "projet suivi de bout en bout, candidature à examiner, notes à saisir"),
    ("etudiant20", "projet actif : livrables, rencontres, discussion, journal"),
    ("etudiant24", "candidature à modifier"),
    ("etudiant28", "invitation à rejoindre un groupe"),
    ("incubateur", "avis à donner, formation, note BP/BMC"),
    ("dahra", "entreprise : offres, demandes, convention et attestation à signer"),
    ("stages", "conventions, attestations et indemnisations à préparer"),
    ("vicedoyen", "conventions et attestations à viser, quotas"),
    ("compta", "indemnité à mettre en paiement"),
    ("biblio", "mémoires de 2025-2026 à contrôler et à archiver"),
    ("admin", "comptes, rôles, paramètres, journal d'audit"),
]


class Command(BaseCommand):
    help = "Crée des données de démonstration (un compte par rôle)."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="Exécuter même si DEBUG=False.")

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG and not options["force"]:
            raise CommandError("DEBUG=False : données de démo refusées (utilisez --force si voulu).")
        with sans_emails():
            comptes = self._scenarios_de_base()
            bilan = demo.remplir()
        self.stdout.write(self.style.SUCCESS(f"Données de démo prêtes — mot de passe : {MOT_DE_PASSE}"))
        self._tableau(comptes)
        self.stdout.write("\nScénarios complémentaires :")
        self._tableau(bilan)
        self.stdout.write("\nÀ essayer en premier :")
        self._tableau([(f"{local}@{DOMAINE}", quoi) for local, quoi in A_ESSAYER])

    def _tableau(self, lignes):
        largeur = max(len(gauche) for gauche, _ in lignes)
        for gauche, droite in lignes:
            self.stdout.write(f"  {gauche.ljust(largeur)}  {droite}")

    def _scenarios_de_base(self):
        """a Account by role and the scénarios of phases 2 à 6 ; renvoie [(email, roles)]."""
        synchroniser_rbac()

        mi, _ = Departement.objects.get_or_create(code="MI", defaults={"nom": "Mathématiques et Informatique"})
        pc, _ = Departement.objects.get_or_create(code="PC", defaults={"nom": "Physique et Chimie"})
        filieres = {}
        for code, nom, niveau, dep in [
            ("L3-INFO", "Licence Informatique", "L3", mi),
            ("M2-ISI", "Ingénierie des Systèmes d'Information", "M2", mi),
            ("M2-RSD", "Réseaux et Systèmes Distribués", "M2", mi),
            ("M2-PHY", "Physique des Matériaux", "M2", pc),
        ]:
            filieres[code], _ = Filiere.objects.get_or_create(
                code=code, defaults={"nom": nom, "niveau": niveau, "departement": dep}
            )
        sonatrach, _ = Entreprise.objects.get_or_create(
            raison_sociale="SONATRACH",
            defaults={"secteur": "Énergie", "adresse": "Arzew, Oran", "convention_propre": True},
        )
        Entreprise.objects.get_or_create(
            raison_sociale="Numidia Soft", defaults={"secteur": "Services numériques", "adresse": "Mostaganem"}
        )

        comptes = []

        def compte(modele, local, nom, roles=(), **champs):
            email = f"{local}@{DOMAINE}"
            user = Utilisateur.objects.filter(email=email).first()
            if user is None:
                user = modele.objects.create_user(email=email, nom_complet=nom, **champs)
                user.password = empreinte_mot_de_passe()
                user.save(update_fields=["password"])
                attribuer_role_de_base(user)
            for code_role, portee, cible in roles:
                if code_role not in user.roles_permis():
                    continue  # compte créé par une ancienne version des données de démo
                AttributionRole.objects.get_or_create(
                    utilisateur=user, role=Role.objects.get(code=code_role), portee=portee,
                    departement=cible if portee == PorteeRole.DEPARTEMENT else None,
                    filiere=cible if portee == PorteeRole.FILIERE else None,
                    date_fin=None,
                )
            comptes.append((email, ", ".join(r.libelle for r in user.roles_actifs())))
            return user

        F, D, P = PorteeRole.FACULTE, PorteeRole.DEPARTEMENT, PorteeRole.FILIERE
        admin = compte(AgentAdministratif, "admin", "Administrateur Système", service=Service.SYSTEME,
                       fonction="Administrateur de la plateforme", matricule="A0001",
                       roles=[("ADMINISTRATEUR", F, None)])
        if not admin.is_staff:
            admin.is_staff = admin.is_superuser = True
            admin.save(update_fields=["is_staff", "is_superuser"])
        compte(Enseignant, "doyen", "Karim Benali", departement=mi, grade="Professeur", matricule="P0001",
               roles=[("DOYEN", F, None)])
        compte(Enseignant, "vicedoyen", "Nadia Mansouri", departement=mi, grade="Professeur", matricule="P0002",
               roles=[("VICE_DOYEN", F, None)])
        compte(Enseignant, "chef.mi", "Rachid Hamidi", departement=mi, grade="MCA", matricule="P0003",
               roles=[("CHEF_DEPARTEMENT", D, mi)])
        compte(Enseignant, "resp.isi", "Samira Bouzid", departement=mi, grade="MCA", matricule="P0004",
               roles=[("RESPONSABLE_FILIERE", P, filieres["M2-ISI"])])
        compte(Enseignant, "enseignant1", "Yacine Larbi", departement=mi, grade="MCB", matricule="P0005")
        compte(Enseignant, "enseignant2", "Amina Cherifi", departement=mi, grade="MAA", matricule="P0006", charge_max=3)
        for i, (nom, moyenne) in enumerate([
            ("Lina Haddad", "15.40"), ("Omar Saidi", "14.85"), ("Meriem Kaci", "13.10"), ("Walid Ferhat", "12.75"),
            # Parcours PFE classique (phase 2)
            ("Yasmine Belaid", "16.20"), ("Anis Mebarki", "14.30"), ("Sarah Djebbar", "13.60"),
            ("Karim Ziani", "12.40"), ("Ines Boudiaf", "11.90"), ("Bilal Hamdi", "11.20"),
        ], start=1):
            compte(Etudiant, f"etudiant{i}", nom, filiere=filieres["M2-ISI"],
                   moyenne=Decimal(moyenne), matricule=f"E2026{i:03d}")
        classer_promotion(filieres["M2-ISI"])
        compte(Enseignant, "stages", "Hakim Brahimi", departement=mi, grade="MCB", matricule="P0007",
               roles=[("RESPONSABLE_STAGES", F, None)])
        compte(AgentAdministratif, "biblio", "Fatima Zerrouki", service=Service.BIBLIOTHEQUE, matricule="A0003",
               fonction="Responsable de la bibliothèque", roles=[("RESPONSABLE_BIBLIOTHEQUE", F, None)])
        compte(AgentAdministratif, "compta", "Mourad Touati", service=Service.COMPTABILITE, matricule="A0004",
               fonction="Agent de comptabilité", roles=[("AGENT_COMPTABILITE", F, None)])
        compte(Enseignant, "scolarite", "Souad Belkacem", departement=mi, grade="MAA", matricule="P0008",
               roles=[("AGENT_SCOLARITE", F, None)])
        compte(RepresentantIncubateur, "incubateur", "Sofiane Rahmani", organisme="Incubateur UMAB")
        compte(ContactEntreprise, "entreprise", "Djamel Ouali", entreprise=sonatrach, poste="Chargé des stages")
        numidia = Entreprise.objects.get(raison_sociale="Numidia Soft")
        compte(ContactEntreprise, "numidia", "Leila Saadi", entreprise=numidia, poste="Responsable RH")
        Entreprise.objects.get_or_create(raison_sociale="Atelier Web Bensalem",
                                         defaults={"secteur": "Agence web", "adresse": "Oran"})
        # Phase 4 — stagiaires (L3 and M2 : indemnisés)
        for i, nom, code, moyenne in [(11, "Amine Kherbouche", "L3-INFO", "13.40"), (12, "Kenza Mokhtari", "M2-RSD", "14.90"),
                                      (13, "Yanis Belkacem", "L3-INFO", "12.10")]:
            compte(Etudiant, f"etudiant{i}", nom, filiere=filieres[code], moyenne=Decimal(moyenne),
                   matricule=f"E2026{i:03d}")

        # Phase 6 — binômes whose the project touche à its end (defenses)
        for i, nom, code, moyenne in [(14, "Nour Benamar", "M2-ISI", "14.10"), (15, "Rayan Meziane", "M2-ISI", "13.75"),
                                      (16, "Imene Slimani", "M2-ISI", "13.20"), (17, "Sofia Taleb", "M2-ISI", "12.95"),
                                      (18, "Adel Bouras", "M2-RSD", "14.60"), (19, "Lydia Cherif", "M2-RSD", "13.90")]:
            compte(Etudiant, f"etudiant{i}", nom, filiere=filieres[code], moyenne=Decimal(moyenne),
                   matricule=f"E2026{i:03d}")

        self._circuit_startup()
        self._circuit_classique()
        self._stages()
        self._soutenances()
        return comptes

    def _circuit_startup(self):
        """Campagne Startup ouverte with topics, binômes, applications, avis and training."""
        import datetime

        from django.utils import timezone

        from apps.pfe import services
        from apps.pfe.models import CampagneAffectation, DecisionAvis, FormationStartup, StatutSujet, SujetPFE, TypeSujet

        aujourd_hui = timezone.localdate()
        campagne, creee = CampagneAffectation.objects.get_or_create(
            annee_universitaire="2026-2027", type=TypeSujet.STARTUP,
            defaults={"date_ouverture": aujourd_hui - datetime.timedelta(days=7),
                      "date_cloture": aujourd_hui + datetime.timedelta(days=30), "capacite_max_sujet": 2},
        )
        if not creee:
            return  # scénario already en place
        u = {e.split("@")[0]: Utilisateur.objects.get(email=e).profil for e in [
            f"{n}@{DOMAINE}" for n in ("enseignant1", "enseignant2", "chef.mi", "resp.isi", "incubateur",
                                       "etudiant1", "etudiant2", "etudiant3")]}
        isi = Filiere.objects.get(code="M2-ISI")

        def sujet(titre, description, technologies, enseignant, capacite, statut):
            return SujetPFE.objects.create(
                titre=titre, description=description, technologies=technologies, type=TypeSujet.STARTUP,
                capacite_max=capacite, statut=statut, annee_universitaire=campagne.annee_universitaire,
                enseignant=enseignant, filiere=isi, campagne=campagne,
            )

        covoiturage = sujet(
            "Application de covoiturage pour étudiants",
            "Concevoir une application mobile qui met en relation les étudiants de l'UMAB pour partager leurs trajets "
            "quotidiens, avec un système de réputation et un modèle économique viable.",
            "Flutter, Django REST, PostgreSQL", u["enseignant1"], 1, StatutSujet.PUBLIE)
        sujet("Marketplace de l'artisanat local",
              "Plateforme e-commerce permettant aux artisans de Mostaganem de vendre en ligne, avec paiement à la "
              "livraison et tableau de bord des ventes.", "React, Django, Stripe", u["enseignant1"], 2, StatutSujet.PUBLIE)
        sujet("Plateforme de tutorat entre pairs",
              "Mettre en relation des étudiants tuteurs et tutorés, planifier les séances et mesurer la progression.",
              "Vue.js, Django", u["enseignant2"], 1, StatutSujet.PROPOSE)

        # Binôme Lina + Omar : application en attente on the covoiturage
        b1 = services.creer_binome(u["etudiant1"], campagne)
        services.repondre_invitation(services.inviter(b1, u["etudiant1"], u["etudiant2"]), u["etudiant2"], True)
        services.postuler(b1, covoiturage, "Nous utilisons le covoiturage chaque jour et avons déjà réalisé une "
                                           "application Flutter en M1. Nous souhaitons en faire une vraie startup.",
                          u["etudiant1"])

        # Meriem (seule) : idée refusée by its 1er choix, transmise at 2e, BMC à corriger
        b2 = services.creer_binome(u["etudiant3"], campagne)
        idee = services.proposer_idee(b2, {
            "titre_idee": "AgriSense — irrigation intelligente",
            "description": "Capteurs d'humidité connectés et application qui déclenche l'irrigation au bon moment.",
            "objectifs": "Réduire de 30 % la consommation d'eau des exploitations maraîchères de la région.",
            "technologies": "IoT, ESP32, Django, React",
        }, [u["enseignant1"], u["enseignant2"]], u["etudiant3"])
        services.refuser(idee, u["enseignant1"], "Ma charge d'encadrement est complète sur l'IoT cette année.")
        services.donner_avis(idee, u["incubateur"], DecisionAvis.A_CORRIGER,
                             "Le BMC doit préciser les segments de clientèle et la structure des coûts.")

        debut = timezone.now().replace(hour=10, minute=0, second=0, microsecond=0) + datetime.timedelta(days=7)
        formation = FormationStartup.objects.create(
            intitule="Atelier Business Model Canvas", description="Construire et tester son BMC en équipe.",
            date_debut=debut, date_fin=debut + datetime.timedelta(hours=3), lieu="Incubateur UMAB, salle 2",
            representant=u["incubateur"],
        )
        services.inscrire_participants(formation, [b2], u["incubateur"])

    def _circuit_classique(self):
        """
        Campagne classique ouverte : topics publiés, quota of the program, quatre
        binômes with leurs vœux. Walid (etudiant4) n'has not of binôme : il can en
        create a and classer its vœux. the chef of department can clôturer the
        campagne, puis the responsable of program lancer and publier l'affectation.
        """
        import datetime

        from django.utils import timezone

        from apps.pfe import services
        from apps.pfe.models import CampagneAffectation, QuotaFiliere, StatutSujet, SujetPFE, TypeSujet
        from apps.pfe.services_classique import classer_voeux

        aujourd_hui = timezone.localdate()
        campagne, creee = CampagneAffectation.objects.get_or_create(
            annee_universitaire="2026-2027", type=TypeSujet.CLASSIQUE,
            defaults={"date_ouverture": aujourd_hui - datetime.timedelta(days=10),
                      "date_cloture": aujourd_hui + datetime.timedelta(days=7), "capacite_max_sujet": 2},
        )
        if not creee:
            return  # scénario already en place
        u = {n: Utilisateur.objects.get(email=f"{n}@{DOMAINE}").profil for n in (
            "enseignant1", "enseignant2", "chef.mi", "resp.isi",
            "etudiant5", "etudiant6", "etudiant7", "etudiant8", "etudiant9", "etudiant10")}
        isi = Filiere.objects.get(code="M2-ISI")
        QuotaFiliere.objects.create(campagne=campagne, filiere=isi, nb_sujets=6)

        def sujet(titre, description, technologies, enseignant, capacite=1, statut=StatutSujet.PUBLIE):
            return SujetPFE.objects.create(
                titre=titre, description=description, technologies=technologies, type=TypeSujet.CLASSIQUE,
                capacite_max=capacite, statut=statut, annee_universitaire=campagne.annee_universitaire,
                enseignant=enseignant, filiere=isi, campagne=campagne,
            )

        fraude = sujet("Détection de fraude bancaire par apprentissage automatique",
                       "Comparer plusieurs modèles (forêts aléatoires, XGBoost, réseaux de neurones) sur des "
                       "transactions anonymisées et proposer un tableau de bord d'alertes.",
                       "Python, scikit-learn, XGBoost", u["enseignant1"])
        chatbot = sujet("Chatbot d'orientation pour les nouveaux bacheliers",
                        "Assistant conversationnel qui répond aux questions sur les filières de la faculté à partir "
                        "des documents officiels (RAG).", "Python, LangChain, Django", u["enseignant2"])
        bi = sujet("Tableau de bord décisionnel pour la scolarité",
                   "Entrepôt de données des inscriptions et des résultats, indicateurs de réussite par filière.",
                   "PostgreSQL, Power BI, ETL", u["resp.isi"], capacite=2)
        stocks = sujet("Application de gestion des stocks pour PME",
                       "Application web de gestion des entrées, sorties et inventaires avec alertes de seuil.",
                       "Laravel, Vue.js, MySQL", u["chef.mi"])
        sujet("Plateforme d'e-learning adaptative",
              "Parcours d'apprentissage qui s'adaptent aux résultats des quiz de chaque étudiant.",
              "Django, React", u["enseignant1"])
        sujet("Système de recommandation de cours",
              "Recommander des ressources pédagogiques à partir de l'historique de consultation.",
              "Python, Surprise, FastAPI", u["enseignant2"], statut=StatutSujet.VALIDE)

        def binome(membres, voeux):
            b = services.creer_binome(membres[0], campagne)
            if len(membres) > 1:
                services.repondre_invitation(services.inviter(b, membres[0], membres[1]), membres[1], True)
            classer_voeux(b, voeux, membres[0])

        binome([u["etudiant5"], u["etudiant9"]], [fraude, chatbot, bi])      # Yasmine + Ines : 14,05
        binome([u["etudiant6"], u["etudiant8"]], [fraude, chatbot, stocks])  # Anis + Karim : 13,35
        binome([u["etudiant7"]], [fraude, bi, stocks])                        # Sarah : 13,60
        binome([u["etudiant10"]], [fraude, chatbot])                          # Bilal : 11,20 → without topic

    # ------------------------------------------------------------------------
    # Phase 4 — internships
    # ------------------------------------------------------------------------

    @staticmethod
    def _document(nom, titre, paragraphes, auteur=None):
        """Petit PDF of démonstration (report, scan, pièce) enregistré as document."""
        import hashlib
        from io import BytesIO

        from django.core.files.base import ContentFile
        from django.utils.html import escape
        from xhtml2pdf import pisa

        from apps.core.models import Document

        html = (f"<html><body style='font-family:Helvetica;font-size:11pt'><h1>{escape(titre)}</h1>"
                + "".join(f"<p>{escape(p)}</p>" for p in paragraphes) + "</body></html>")
        tampon = BytesIO()
        pisa.CreatePDF(html, dest=tampon, encoding="utf-8")
        octets = tampon.getvalue()
        return Document.objects.create(fichier=ContentFile(octets, name=nom), nom=nom, type_mime="application/pdf",
                                       taille=len(octets), empreinte=hashlib.sha256(octets).hexdigest(),
                                       depose_par=auteur)

    def _stages(self):
        """
        Offres publiées, and a internship à each étape for that each role ait a action à mener :
        Walid → SONATRACH (Response attendue of l'company) ; Amine → Numidia (convention à signer by
        the vice-doyen) ; Yanis → SONATRACH (report à validate by enseignant1) ; Kenza → Atelier Web
        Bensalem, without Account (attestation à signer by the doyen, indemnisation à the comptabilité).
        """
        import datetime

        from django.utils import timezone

        from apps.stages import services
        from apps.stages.models import DemandeStage, Entreprise, OffreStage, StatutDemande, TypePiece

        if DemandeStage.objects.exists():
            return  # scénario already en place
        u = {n: Utilisateur.objects.get(email=f"{n}@{DOMAINE}").profil for n in (
            "etudiant4", "etudiant11", "etudiant12", "etudiant13", "enseignant1", "enseignant2", "stages",
            "vicedoyen", "doyen", "entreprise", "numidia")}
        sonatrach = Entreprise.objects.get(raison_sociale="SONATRACH")
        numidia = Entreprise.objects.get(raison_sociale="Numidia Soft")
        atelier = Entreprise.objects.get(raison_sociale="Atelier Web Bensalem")
        aujourd_hui = timezone.localdate()
        jours = datetime.timedelta

        def offre(entreprise, titre, description, competences, duree, places, lieu, publiee=True):
            return OffreStage.objects.create(entreprise=entreprise, titre=titre, description=description,
                                             competences=competences, duree=duree, nb_places=places, lieu=lieu,
                                             publiee=publiee, date_limite=aujourd_hui + jours(45))

        securite = offre(sonatrach, "Sécurité des systèmes industriels (SCADA)",
                         "Audit de la segmentation réseau d'un site de production et rédaction de recommandations "
                         "de durcissement des automates.", "Réseaux, Linux, sécurité", 12, 2, "Arzew, Oran")
        offre(sonatrach, "Analyse de données de production",
              "Tableaux de bord de suivi de la production et détection d'anomalies sur les capteurs.",
              "Python, SQL, Power BI", 8, 1, "Hassi Messaoud")
        web = offre(numidia, "Développeur web Django", "Participer au développement d'un ERP pour PME : modules "
                    "de facturation et de gestion des stocks.", "Python, Django, JavaScript", 8, 2, "Mostaganem")
        offre(numidia, "Stage UX design", "Refonte de l'interface d'une application mobile.", "Figma, UX", 6, 1,
              "Mostaganem", publiee=False)

        # Walid → SONATRACH : en attente of the Response of l'company (Account company@pfe.local)
        services.deposer_demande(u["etudiant4"], {
            "entreprise": sonatrach, "offre": securite, "sujet_stage": securite.titre,
            "motivation": "Passionné de sécurité, j'ai réalisé un audit de réseau dans le cadre de mon M1.",
            "periode_debut": aujourd_hui + jours(40), "periode_fin": aujourd_hui + jours(40 + 83)}, "2026-2027")

        # Amine → Numidia : convention établie, à signer by the vice-doyen
        d = services.deposer_demande(u["etudiant11"], {
            "entreprise": numidia, "offre": web, "sujet_stage": "Module de facturation d'un ERP pour PME",
            "motivation": "", "periode_debut": aujourd_hui + jours(20), "periode_fin": aujourd_hui + jours(20 + 55)},
            "2026-2027")
        services.decider_demande(d, u["numidia"], True)
        services.etablir_convention(d, u["stages"], u["enseignant2"])

        def stage_passe(etudiant, entreprise, sujet, debut, duree):
            return DemandeStage.objects.create(
                etudiant=etudiant, entreprise=entreprise, sujet_stage=sujet, periode_debut=debut,
                periode_fin=debut + jours(duree - 1), annee_universitaire="2026-2027")

        # Yanis → SONATRACH (convention propre) : internship terminé, report à validate by enseignant1
        d = stage_passe(u["etudiant13"], sonatrach, "Inventaire automatisé du parc informatique",
                        aujourd_hui - jours(70), 56)
        services.decider_demande(d, u["entreprise"], True)
        c = services.etablir_convention(d, u["stages"], u["enseignant1"], self._document(
            "convention-sonatrach-belkacem.pdf", "Convention de stage SONATRACH",
            ["Convention établie selon le modèle propre à SONATRACH."]))
        services.signer_convention_faculte(c, u["vicedoyen"])
        services.signer_convention_entreprise(c, u["entreprise"])
        services.deposer_rapport(d, self._document("rapport-stage-belkacem.pdf", "Rapport de stage", [
            "Ce rapport présente l'automatisation de l'inventaire du parc informatique de la direction régionale.",
            "Un agent léger collecte la configuration des postes et l'envoie à une application web Django.",
            "Le tableau de bord signale les postes obsolètes et prépare les plans de renouvellement."]),
            u["etudiant13"])

        # Kenza → Atelier Web Bensalem (without Account) : attestation à signer by the doyen ; indemnisation transmise
        d = stage_passe(u["etudiant12"], atelier, "Supervision réseau d'une agence web", aujourd_hui - jours(90), 60)
        services.decider_demande(d, u["stages"], True)
        c = services.etablir_convention(d, u["stages"], u["enseignant2"])
        services.signer_convention_faculte(c, u["vicedoyen"])
        services.signer_convention_entreprise(c, u["stages"], self._document(
            "convention-signee-mokhtari.pdf", "Convention signée (scan)", ["Exemplaire signé par l'entreprise."]))
        services.deposer_rapport(d, self._document("rapport-stage-mokhtari.pdf", "Rapport de stage", [
            "Mise en place d'une supervision Zabbix des serveurs et des liaisons de l'agence."]), u["etudiant12"])
        services.statuer_rapport(d.rapport, u["enseignant2"], True)
        services.evaluer_stagiaire(d, u["stages"], Decimal("15.50"), "Stagiaire sérieuse, autonome et force de "
                                                                     "proposition.")
        a = services.etablir_attestation(d, u["stages"])
        services.signer_attestation_entreprise(a, u["stages"], self._document(
            "attestation-signee-mokhtari.pdf", "Attestation signée (scan)", ["Signée par l'entreprise."]))
        services.viser_attestation(a, u["vicedoyen"])
        for type_piece, nom in [(TypePiece.RIB, "rib-mokhtari.pdf"), (TypePiece.ATTESTATION_ENTREPRISE,
                                                                       "presence-mokhtari.pdf")]:
            piece = services.deposer_piece(d, type_piece, self._document(nom, str(TypePiece(type_piece).label),
                                                                         ["Pièce justificative."]), u["etudiant12"])
            services.controler_piece(piece, u["stages"], True)
        services.transmettre_indemnisation(services.deposer_indemnisation(d, u["etudiant12"]), u["stages"])
        assert DemandeStage.objects.get(pk=d.pk).statut == StatutDemande.CONVENTION_GENEREE

    # ------------------------------------------------------------------------
    # Phase 6 — defenses
    # ------------------------------------------------------------------------

    def _projet(self, campagne, filiere, titre, description, technologies, enseignant, membres, statut_rapport):
        """project affecté whose the report final is déposé (DEPOSE) or validated (valid) by l'encadrant."""
        from apps.pfe.evenements import publier_confirmation
        from apps.pfe.models import Affectation, Binome, MembreBinome, StatutSujet, SujetPFE
        from apps.suivi import services as suivi
        from apps.suivi.models import DossierProjet

        # Écrit directement : the campagne can be clôturée quand the commande is relancée more tard.
        sujet = SujetPFE.objects.create(
            titre=titre, description=description, technologies=technologies, type=campagne.type, capacite_max=1,
            statut=StatutSujet.AFFECTE, annee_universitaire=campagne.annee_universitaire, enseignant=enseignant,
            filiere=filiere, campagne=campagne)
        binome = Binome.objects.create(campagne=campagne)
        for etudiant in membres:
            MembreBinome.objects.create(binome=binome, etudiant=etudiant, campagne=campagne)
        affectation = Affectation.objects.create(campagne=campagne, binome=binome, sujet=sujet, manuelle=True)
        publier_confirmation([affectation])  # ouvre the folder of project and its deliverables
        dossier = DossierProjet.objects.get(affectation=affectation)
        rapport = dossier.rapport_final()
        nom = f"memoire-{membres[0].nom_complet.split()[-1].lower()}.pdf"
        suivi.deposer_version(rapport, self._document(nom, titre, [description, f"Technologies : {technologies}."],
                                                      membres[0]), membres[0], "Version soumise au jury.")
        if statut_rapport == "VALIDE":
            suivi.valider_livrable(rapport, enseignant)
        return dossier

    def _soutenances(self):
        """
        Grilles validées, salles and deux sessions, for that each role ait a action à mener :
        Nour + Rayan (Startup) soutiennent aujourd'hui devant enseignant1 (chair) and enseignant2 ;
        Imene + Sofia (Startup) restent à planifier by resp.isi, with a jury that chef.mi must approuver ;
        Adel + Lydia (classique, M2-RSD) have soutenu : corrections demandées, grade à publier by chef.mi.
        """
        import datetime

        from django.utils import timezone

        from apps.pfe.models import CampagneAffectation, TypeSujet
        from apps.soutenances import services
        from apps.soutenances.models import GrilleEvaluation, RoleJury, Salle, SessionSoutenance, TypeElement

        if SessionSoutenance.objects.exists():
            return  # scénario already en place
        u = {n: Utilisateur.objects.get(email=f"{n}@{DOMAINE}").profil for n in (
            "chef.mi", "resp.isi", "vicedoyen", "enseignant1", "enseignant2",
            "etudiant14", "etudiant15", "etudiant16", "etudiant17", "etudiant18", "etudiant19")}
        chef, resp = u["chef.mi"], u["resp.isi"]
        isi, rsd = Filiere.objects.get(code="M2-ISI"), Filiere.objects.get(code="M2-RSD")
        startup, classique = (CampagneAffectation.objects.get(annee_universitaire="2026-2027", type=t)
                              for t in (TypeSujet.STARTUP, TypeSujet.CLASSIQUE))

        for type_, libelle in [(TypeSujet.CLASSIQUE, "Grille PFE classique"), (TypeSujet.STARTUP, "Grille PFE Startup")]:
            if GrilleEvaluation.objects.filter(annee="2026-2027", type=type_).exists():
                continue
            grille = GrilleEvaluation.objects.create(libelle=libelle, annee="2026-2027", type=type_)
            for groupe, poids, criteres in [
                ("Rapport écrit", 40, [("Structure et rédaction", 50), ("Contenu scientifique et technique", 50)]),
                ("Présentation orale", 30, [("Exposé et supports", 60), ("Respect du temps", 40)]),
                ("Réponses aux questions", 30, [("Maîtrise du sujet", 100)]),
            ]:
                parent = services.ajouter_element(grille, chef, TypeElement.GROUPE, groupe, poids)
                for critere, part in criteres:
                    services.ajouter_element(grille, chef, TypeElement.CRITERE, critere, part, 20, parent)
            services.valider_grille(grille, chef)
        a1, amphi = (Salle.objects.get_or_create(code=code, defaults={"batiment": bat, "capacite": places})[0]
                     for code, bat, places in [("A1", "Bloc A", 40), ("Amphi B", "Bloc B", 120)])
        Salle.objects.get_or_create(code="A2", defaults={"batiment": "Bloc A", "capacite": 30})

        aujourd_hui = timezone.localdate()
        jours = datetime.timedelta

        def session(filiere, intitule, fin, acteur):
            return services.enregistrer_session(SessionSoutenance(
                filiere=filiere, intitule=intitule, annee_universitaire="2026-2027", date_debut=aujourd_hui,
                date_fin=aujourd_hui + jours(fin)), acteur)

        # Adel + Lydia : defense tenue this matin, procès-verbal signé, grade à publier
        dossier = self._projet(
            classique, rsd, "Supervision d'un réseau de campus par télémétrie",
            "Collecte des compteurs des équipements par télémétrie, détection d'anomalies et tableaux de bord "
            "pour l'équipe réseau de l'université.", "gNMI, Prometheus, Grafana",
            u["enseignant1"], [u["etudiant18"], u["etudiant19"]], "VALIDE")
        s_rsd = session(rsd, "Session principale RSD", 5, chef)
        jury = services.constituer_jury(s_rsd, "Jury Réseaux", [
            (u["enseignant2"], RoleJury.PRESIDENT), (u["enseignant1"], RoleJury.EXAMINATEUR)], chef)
        services.approuver_jury(jury, chef)
        s, _ = services.planifier(s_rsd, dossier, a1, jury, aujourd_hui, datetime.time(9, 0), 45, chef)
        services.publier_planning(s_rsd, chef)
        s.refresh_from_db()
        services.marquer_tenue(s, u["enseignant2"])
        criteres = services.grille_pour(s).criteres()
        for membre, notes, avis in [
            (u["enseignant2"], (15, 14, 16, 18, 15), "Bonne démarche expérimentale ; la bibliographie reste à compléter."),
            (u["enseignant1"], (16, 15, 15, 17, 16), "Travail sérieux et régulier tout au long de l'année."),
        ]:
            services.evaluer(s, membre, {c.pk: Decimal(n) for c, n in zip(criteres, notes)}, avis, valider=True)
        services.deliberer(s, u["enseignant2"], corrections="Compléter la bibliographie et numéroter les figures du "
                                                            "chapitre 3.", date_limite=aujourd_hui + jours(10))

        # Nour + Rayan : defense aujourd'hui, schedule publié
        dossier = self._projet(
            startup, isi, "MediRappel — suivi des traitements chroniques",
            "Application mobile qui rappelle les prises de médicaments et alerte l'aidant en cas d'oubli, avec un "
            "modèle par abonnement destiné aux pharmacies.", "Flutter, Django REST, Firebase",
            u["enseignant2"], [u["etudiant14"], u["etudiant15"]], "VALIDE")
        s_isi = session(isi, "Session principale ISI", 14, resp)
        jury = services.constituer_jury(s_isi, "Jury 1 — Applications mobiles", [
            (u["enseignant1"], RoleJury.PRESIDENT), (u["enseignant2"], RoleJury.EXAMINATEUR),
            (resp, RoleJury.INVITE)], resp)
        services.approuver_jury(jury, chef)
        services.planifier(s_isi, dossier, amphi, jury, aujourd_hui, datetime.time(14, 0), 45, resp)
        services.publier_planning(s_isi, resp)

        # Imene + Sofia : à planifier, with a second jury à approuver
        self._projet(
            startup, isi, "RecyclO — collecte des déchets électroniques",
            "Mise en relation des particuliers et des centres de recyclage, tournées optimisées et points de fidélité.",
            "Vue.js, Django, OR-Tools", u["enseignant1"], [u["etudiant16"], u["etudiant17"]], "DEPOSE")
        services.constituer_jury(s_isi, "Jury 2 — Systèmes d'information", [
            (u["vicedoyen"], RoleJury.PRESIDENT), (u["enseignant2"], RoleJury.RAPPORTEUR),
            (u["enseignant1"], RoleJury.EXAMINATEUR)], resp)
