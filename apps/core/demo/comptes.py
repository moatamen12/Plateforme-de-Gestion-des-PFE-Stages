"""Gérer les comptes, les rôles et l'import CSV."""

import datetime
from io import BytesIO

from apps.accounts.models import (
    AgentAdministratif,
    AttributionRole,
    Departement,
    Enseignant,
    Etudiant,
    Filiere,
    PorteeRole,
    Role,
    Service,
    Utilisateur,
)
from apps.core.audit import journaliser
from apps.core.textes import en_francais

from .outils import DOMAINE, classer_promotion, compte, empreinte_mot_de_passe, existe, horloge, jour, u

RENTREE = datetime.date(2025, 9, 15)

ETUDIANTS = [  # (numéro, nom, filière, moyenne)
    (20, "Ghiles Amrouche", "M2-ISI", "14.70"), (21, "Nihad Bouzar", "M2-ISI", "14.20"),
    (22, "Abdelkader Sahli", "M2-ISI", "12.60"), (23, "Hana Mebrouk", "M2-ISI", "12.90"),
    (24, "Racim Touil", "M2-ISI", "13.40"), (25, "Lamia Cheikh", "M2-ISI", "13.00"),
    (26, "Mounir Dahmani", "M2-ISI", "12.20"), (27, "Asma Rahal", "M2-ISI", "13.70"),
    (28, "Yacine Hamlaoui", "M2-ISI", "12.70"), (29, "Billel Ouali", "M2-ISI", "11.80"),
    (30, "Khaled Zenati", "M2-RSD", "15.10"), (31, "Ines Ferradj", "M2-RSD", "14.60"),
    (32, "Sami Bakhti", "M2-RSD", "13.30"), (33, "Nawel Attia", "M2-RSD", "13.00"),
    (34, "Reda Mansour", "M2-RSD", "12.40"),
    (35, "Siham Belhadj", "M2-PHY", "14.00"), (36, "Anouar Kaddour", "M2-PHY", "13.20"),
    (37, "Rym Bouzidi", "M2-RSD", "14.10"), (38, "Hakim Djebbari", "M2-RSD", "13.80"),
    (39, "Celia Oukaci", "M2-RSD", "15.30"), (40, "Amine Laouar", "M2-RSD", "14.90"),
    (41, "Meryem Tahar", "M2-RSD", "12.80"), (42, "Sofiane Guerroudj", "M2-RSD", "12.50"),
    (43, "Nadir Bouchama", "M2-RSD", "11.70"),
    (44, "Loubna Hamidou", "M2-RSD", "13.90"), (45, "Ryad Senouci", "M2-RSD", "13.60"),
    (46, "Katia Mammeri", "M2-RSD", "16.10"), (47, "Younes Aissaoui", "M2-RSD", "15.40"),
    (48, "Feriel Baghdadi", "M2-ISI", "14.40"), (49, "Oussama Cherfaoui", "M2-ISI", "13.95"),
]
STAGIAIRES = [
    "Adem Boukhalfa", "Chaima Rezig", "Ishak Medjahed", "Lyna Ait Ali", "Massinissa Hocine", "Nour El Houda Saadi",
    "Wassim Bettahar", "Dalila Gherbi", "Islam Mazouz", "Sabrina Khaldi", "Toufik Benali", "Yousra Meghraoui",
    "Zine Eddine Fellah",
]


def remplir():
    if existe("enseignant3"):
        return False
    mi, pc = Departement.objects.get(code="MI"), Departement.objects.get(code="PC")
    filieres = {f.code: f for f in Filiere.objects.all()}
    # Les comptes de démonstration étaient déjà en poste l'an dernier (l'année 2025-2026 est rejouée plus loin).
    AttributionRole.objects.filter(utilisateur__email__endswith=f"@{DOMAINE}", date_debut__gt=RENTREE).update(
        date_debut=RENTREE)

    with horloge(RENTREE):
        for local, nom, departement, grade, matricule, roles in [
            ("enseignant3", "Hocine Meddah", mi, "MCB", "PD03", []),
            ("enseignant4", "Wassila Tounsi", mi, "MAA", "PD04", []),
            ("enseignant5", "Farid Guendouz", mi, "Professeur", "PD05", []),
            ("resp.rsd", "Nabil Ferhani", mi, "MCA", "PD06",
             [("RESPONSABLE_FILIERE", PorteeRole.FILIERE, filieres["M2-RSD"])]),
            ("chef.pc", "Zohra Kadri", pc, "MCA", "PD07", [("CHEF_DEPARTEMENT", PorteeRole.DEPARTEMENT, pc)]),
            ("resp.phy", "Rym Aouad", pc, "MCB", "PD08",
             [("RESPONSABLE_FILIERE", PorteeRole.FILIERE, filieres["M2-PHY"])]),
        ]:
            compte(Enseignant, local, nom, roles, departement=departement, grade=grade, matricule=matricule)
        _interim_et_depart(mi)

    with horloge(datetime.date(2026, 9, 20)):
        for numero, nom, filiere, moyenne in ETUDIANTS:
            compte(Etudiant, f"etudiant{numero}", nom, filiere=filieres[filiere], moyenne=moyenne,
                   matricule=f"E2026{numero:03d}")
        _import_csv()
        for code in ("M2-ISI", "M2-RSD", "M2-PHY"):
            classer_promotion(filieres[code])

    with horloge(jour(-2), 8):  # traces de connexion consultables dans le journal d'audit
        for local in ("chef.mi", "resp.rsd", "etudiant20", "stages"):
            journaliser(u(local), "CONNEXION", f"{local}@{DOMAINE}", "ip=127.0.0.1")
        journaliser(None, "ECHEC_CONNEXION", f"etudiant21@{DOMAINE}", "ip=127.0.0.1")


def _interim_et_depart(departement):
    """Un intérim terminé (rôle retiré) et un agent parti (compte désactivé)."""
    admin, enseignant = u("admin"), u("enseignant5")
    interim = AttributionRole.objects.create(
        utilisateur=enseignant, role=Role.objects.get(code="CHEF_DEPARTEMENT"), portee=PorteeRole.DEPARTEMENT,
        departement=departement)
    journaliser(admin, "ROLE_ATTRIBUE", enseignant.email, en_francais(interim.__str__))
    compte(AgentAdministratif, "ancien.agent", "Salima Bourouba", [("AGENT_COMPTABILITE", PorteeRole.FACULTE, None)],
           service=Service.COMPTABILITE, fonction="Agent de comptabilité (partie)", matricule="AD01")
    with horloge(datetime.date(2025, 10, 20)):
        interim.date_fin = datetime.date(2025, 10, 19)
        interim.save(update_fields=["date_fin"])
        journaliser(admin, "ROLE_RETIRE", enseignant.email, en_francais(interim.__str__))
    with horloge(datetime.date(2026, 7, 1)):
        agent = u("ancien.agent")
        agent.is_active = False
        agent.save(update_fields=["is_active"])
        journaliser(admin, "COMPTE_DESACTIVE", agent.email)


def _import_csv():
    """La scolarité importe la promotion de L3 depuis un fichier CSV."""
    from django.core.exceptions import ValidationError

    from apps.accounts.services import importer_csv

    lignes = ["matricule;nom_complet;email;filiere;moyenne;rang"]
    lignes += [f"E2026L{i:02d};{nom};stagiaire{i}@{DOMAINE};L3-INFO;{15 - i * 0.25:.2f};{i}"
               for i, nom in enumerate(STAGIAIRES, 1)]
    resultat = importer_csv(BytesIO("\n".join(lignes).encode()), "etudiants", u("scolarite"),
                            Filiere.objects.all(), Departement.objects.all())
    if not resultat.ok:
        raise ValidationError([message for _ligne, message in resultat.erreurs])
    # Un compte importé attend normalement son lien d'activation ; ici, le mot de passe de démonstration.
    Utilisateur.objects.filter(pk__in=[c.pk for c in resultat.crees]).update(password=empreinte_mot_de_passe())
