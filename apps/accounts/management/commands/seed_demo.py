"""
Données de démonstration : départements, filières, entreprises et un compte par rôle.

    python manage.py seed_demo

Idempotent (relançable). Tous les comptes ont le mot de passe « demo1234 ».
Réservé au développement : refuse de s'exécuter si DEBUG=False (sauf --force).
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
from apps.stages.models import Entreprise

MOT_DE_PASSE = "demo1234"
DOMAINE = "pfe.local"


class Command(BaseCommand):
    help = "Crée des données de démonstration (un compte par rôle)."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="Exécuter même si DEBUG=False.")

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG and not options["force"]:
            raise CommandError("DEBUG=False : données de démo refusées (utilisez --force si voulu).")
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
                user = modele.objects.create_user(email=email, password=MOT_DE_PASSE, nom_complet=nom, **champs)
                attribuer_role_de_base(user)
            for code_role, portee, cible in roles:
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
        for i, (nom, moyenne, rang) in enumerate([
            ("Lina Haddad", "15.40", 1), ("Omar Saidi", "14.85", 2),
            ("Meriem Kaci", "13.10", 3), ("Walid Ferhat", "12.75", 4),
        ], start=1):
            compte(Etudiant, f"etudiant{i}", nom, filiere=filieres["M2-ISI"],
                   moyenne=Decimal(moyenne), rang=rang, matricule=f"E202600{i}")
        compte(AgentAdministratif, "stages", "Hakim Brahimi", service=Service.STAGES, matricule="A0002",
               fonction="Responsable des stages", roles=[("RESPONSABLE_STAGES", F, None)])
        compte(AgentAdministratif, "biblio", "Fatima Zerrouki", service=Service.BIBLIOTHEQUE, matricule="A0003",
               fonction="Responsable de la bibliothèque", roles=[("RESPONSABLE_BIBLIOTHEQUE", F, None)])
        compte(AgentAdministratif, "compta", "Mourad Touati", service=Service.COMPTABILITE, matricule="A0004",
               fonction="Agent de comptabilité", roles=[("AGENT_COMPTABILITE", F, None)])
        compte(AgentAdministratif, "scolarite", "Souad Belkacem", service=Service.SCOLARITE, matricule="A0005",
               fonction="Agent de scolarité", roles=[("AGENT_SCOLARITE", F, None)])
        compte(RepresentantIncubateur, "incubateur", "Sofiane Rahmani", organisme="Incubateur UMAB")
        compte(ContactEntreprise, "entreprise", "Djamel Ouali", entreprise=sonatrach, poste="Chargé des stages")

        self.stdout.write(self.style.SUCCESS(f"Données de démo prêtes — mot de passe : {MOT_DE_PASSE}"))
        largeur = max(len(e) for e, _ in comptes)
        for email, roles in comptes:
            self.stdout.write(f"  {email.ljust(largeur)}  {roles}")
