"""internships : a demande à each étape, of the application at paiement of l'indemnité."""

import datetime
from decimal import Decimal

from apps.accounts.models import ContactEntreprise
from apps.core.audit import journaliser
from apps.pfe.models import TypeGroupe
from apps.pfe.services import fixer_tailles
from apps.stages import services
from apps.stages.models import DemandeStage, Entreprise, OffreStage, TypePiece

from .outils import ANNEE, ANNEE_PASSEE, compte, document, existe, horloge, jour, u

# Étapes in l'ordre, with leur date : after the dépôt (« d ») or after the end of internship (« f »).
ETAPES = [("accord", "d", 2), ("convention", "d", 4), ("signee_faculte", "d", 6), ("signee_entreprise", "d", 8),
          ("evaluation", "f", 1), ("rapport", "f", 2), ("rapport_valide", "f", 4), ("attestation", "f", 5),
          ("attestation_entreprise", "f", 6), ("attestation_visee", "f", 7), ("attestation_signee", "f", 8),
          ("indemnisation", "f", 9), ("transmise", "f", 11), ("validee", "f", 13), ("payee", "f", 16)]


def _entreprises():
    stages = u("stages")
    with horloge(jour(-120)):
        for raison, secteur, adresse, email, telephone in [
            ("Dahra Télécom", "Télécommunications", "Mostaganem", "contact@dahra-telecom.example", "045 00 00 01"),
            ("Clinique El Amel", "Santé", "Relizane", "stages@clinique-el-amel.example", "046 00 00 02"),
        ]:
            entreprise = Entreprise.objects.create(raison_sociale=raison, secteur=secteur, adresse=adresse, email=email,
                                                   telephone=telephone)
            journaliser(stages, "ENTREPRISE_CREEE", f"Entreprise#{entreprise.pk}", entreprise.raison_sociale)
        dahra = Entreprise.objects.get(raison_sociale="Dahra Télécom")
        compte(ContactEntreprise, "dahra", "Nawal Benkhedda", entreprise=dahra, poste="Responsable des ressources humaines")
    return dahra, Entreprise.objects.get(raison_sociale="Clinique El Amel")


def _offres(dahra, contact):
    """Offres publiée, en brouillon, pourvue, expirée and clôturée."""
    def offre(date, titre, description, competences, duree, places, limite=60, publier=True):
        with horloge(jour(date)):
            o = services.enregistrer_offre(OffreStage(
                entreprise=dahra, titre=titre, description=description, competences=competences, duree=duree,
                nb_places=places, lieu="Mostaganem", date_limite=jour(limite)), contact)
            return services.publier_offre(o, contact) if publier else o

    fibre = offre(-30, "Supervision d'un réseau de fibre optique", "Suivre l'état des liaisons et alerter les équipes.",
                  "Réseaux, SNMP, Python", 8, 3)
    offre(-3, "Application mobile de relève des compteurs", "Concevoir le premier prototype.", "Flutter, API REST", 10, 2,
          publier=False)
    pourvue = offre(-40, "Automatisation des tests d'un portail client", "Écrire des tests de bout en bout.",
                    "Python, Playwright", 6, 1)
    offre(-70, "Inventaire des équipements actifs", "Recenser les équipements et documenter leur configuration.",
          "Réseaux", 6, 1, limite=-15)
    with horloge(jour(-28)):
        fibre.nb_places = 4  # a place of more, à the demande of service technique
        services.enregistrer_offre(fibre, contact)
    annulee = offre(-50, "Refonte de l'intranet", "Moderniser l'intranet de l'entreprise.", "Django, HTML", 8, 1)
    with horloge(jour(-25)):
        services.cloturer_offre(annulee, contact)
    return fibre, pourvue


def _stage(etudiant, entreprise, sujet, debut, duree, encadrant, jusqu_a="", offre=None, annee=ANNEE, acteur=None):
    """
    Joue the demande depuis its dépôt (20 days before the start) jusqu'à l'étape `jusqu_a` incluse.
    `acteur` : contact of l'company, or responsable of internships if elle n'has not of Account.
    """
    stages, etudiant, encadrant = u("stages"), u(etudiant), u(encadrant)
    acteur = acteur or stages
    papier = acteur is stages  # l'company signe on papier : the scan is joint
    nom = etudiant.nom_complet.split()[-1].lower()
    depot, fin = debut - datetime.timedelta(days=20), debut + datetime.timedelta(days=duree - 1)

    def scan(genre, titre):
        return document(f"{genre}-{nom}.pdf", titre, [f"{etudiant.nom_complet} — {entreprise}."]) if papier else None

    def pieces():
        for type_, genre in ((TypePiece.RIB, "rib"), (TypePiece.ATTESTATION_ENTREPRISE, "presence"),
                             (TypePiece.ASSURANCE, "assurance")):
            piece = services.deposer_piece(d, type_, document(f"{genre}-{nom}.pdf", str(type_.label), [
                "Pièce justificative de démonstration."], etudiant), etudiant)
            if ordre.index(jusqu_a) >= ordre.index("transmise"):
                services.controler_piece(piece, stages, True)

    actions = {
        "accord": lambda: services.decider_demande(d, acteur, True),
        "convention": lambda: services.etablir_convention(d, stages, encadrant),
        "signee_faculte": lambda: services.signer_convention_faculte(d.convention, u("vicedoyen")),
        "signee_entreprise": lambda: services.signer_convention_entreprise(
            d.convention, acteur, scan("convention-signee", "Convention signée (scan)")),
        "evaluation": lambda: services.evaluer_stagiaire(d, acteur, Decimal("15"), "Stagiaire autonome et ponctuel."),
        "rapport": lambda: services.deposer_rapport(d, document(f"rapport-stage-{nom}.pdf", "Rapport de stage", [
            f"Ce rapport présente le travail réalisé : {sujet.lower()}."], etudiant), etudiant),
        "rapport_valide": lambda: services.statuer_rapport(d.rapport, encadrant, True),
        "attestation": lambda: services.etablir_attestation(d, stages),
        "attestation_entreprise": lambda: services.signer_attestation_entreprise(
            d.attestation, acteur, scan("attestation-signee", "Attestation signée (scan)")),
        "attestation_visee": lambda: services.viser_attestation(d.attestation, u("vicedoyen")),
        "attestation_signee": lambda: services.signer_attestation_doyen(d.attestation, u("doyen")),
        "indemnisation": lambda: (pieces(), services.deposer_indemnisation(d, etudiant)),
        "transmise": lambda: services.transmettre_indemnisation(d.indemnisation, stages),
        "validee": lambda: services.valider_indemnisation(d.indemnisation, u("compta"), d.indemnisation.montant),
        "payee": lambda: services.payer_indemnisation(d.indemnisation, u("compta"), f"VIR-{fin:%Y%m}-{d.pk:04d}"),
    }
    with horloge(depot):
        d = services.deposer_demande(etudiant, {
            "entreprise": entreprise, "offre": offre, "sujet_stage": sujet, "periode_debut": debut, "periode_fin": fin,
            "motivation": "Ce stage prolonge les projets réalisés pendant ma formation."}, annee)
    ordre = [etape for etape, _repere, _jours in ETAPES]
    for etape, repere, jours in ETAPES[:ordre.index(jusqu_a) + 1] if jusqu_a else []:
        with horloge((depot if repere == "d" else fin) + datetime.timedelta(days=jours)):
            d = DemandeStage.objects.get(pk=d.pk)
            actions[etape]()
    return DemandeStage.objects.get(pk=d.pk)


def remplir():
    if existe("dahra"):
        return False
    dahra, clinique = _entreprises()
    contact, stages = u("dahra"), u("stages")
    fibre, pourvue = _offres(dahra, contact)

    # En attente of l'company, acceptée, refusée, retirée
    _stage("stagiaire1", dahra, fibre.titre, jour(19), 56, "enseignant3", offre=fibre, acteur=contact)
    _stage("stagiaire2", dahra, fibre.titre, jour(16), 56, "enseignant3", "accord", offre=fibre, acteur=contact)
    d = _stage("stagiaire3", dahra, fibre.titre, jour(12), 56, "enseignant3", offre=fibre, acteur=contact)
    with horloge(jour(-5)):
        services.decider_demande(d, contact, False, "Le profil recherché demande une première expérience des réseaux.")
    d = _stage("stagiaire3", clinique, "Gestion des rendez-vous d'une clinique", jour(18), 42, "enseignant3")
    with horloge(jour(-1)):
        services.retirer_demande(d, u("stagiaire3"))

    # Stage à plusieurs : le vice-doyen autorise deux étudiants, un camarade n'a pas encore répondu
    with horloge(jour(-7)):
        fixer_tailles({TypeGroupe.STAGE: (1, 2)}, u("vicedoyen"))
    with horloge(jour(-2)):
        services.deposer_demande(u("stagiaire3"), {
            "entreprise": clinique, "offre": None, "sujet_stage": "Dossier patient partagé entre deux services",
            "periode_debut": jour(20), "periode_fin": jour(61),
            "motivation": "Nous avons déjà travaillé ensemble sur une application de suivi médical."},
            ANNEE, [u("stagiaire1")])

    # Convention : à signer by l'company, internship en cours (l'other demande of the period is annulée), résiliée
    _stage("stagiaire4", dahra, "Documentation des procédures d'intervention", jour(13), 42, "enseignant4",
           "signee_faculte", acteur=contact)
    _stage("stagiaire5", clinique, "Archivage numérique des dossiers", jour(4), 42, "enseignant4")
    _stage("stagiaire5", dahra, pourvue.titre, jour(-12), 42, "enseignant4", "signee_entreprise", offre=pourvue,
           acteur=contact)
    d = _stage("stagiaire6", clinique, "Réseau sans fil d'une clinique", jour(-28), 56, "enseignant5", "signee_entreprise")
    with horloge(jour(-14)):
        services.resilier_convention(d.convention, stages, "La clinique ferme le service qui accueillait l'étudiante.")

    # report : à déposer, à corriger, validated (attestation à établir)
    _stage("stagiaire7", dahra, "Cartographie des équipements radio", jour(-48), 42, "enseignant3", "evaluation",
           acteur=contact)
    d = _stage("stagiaire8", dahra, "Supervision des onduleurs", jour(-52), 42, "enseignant4", "rapport", acteur=contact)
    with horloge(jour(-7)):
        services.statuer_rapport(d.rapport, u("enseignant4"), False, "Ajoutez une conclusion et les captures d'écran.")
    _stage("stagiaire9", dahra, "Portail de suivi des incidents", jour(-54), 42, "enseignant5", "rapport_valide",
           acteur=contact)

    # Attestation : à signer by l'company, à viser by the vice-doyen
    _stage("stagiaire10", dahra, "Analyse des appels du service client", jour(-55), 42, "enseignant5", "attestation",
           acteur=contact)
    _stage("stagiaire11", clinique, "Inventaire du matériel informatique", jour(-57), 42, "enseignant3",
           "attestation_entreprise")

    # Indemnisation : pièces à contrôler, à compléter, à put en paiement, payée
    _stage("stagiaire12", dahra, "Tableau de bord des interventions", jour(-70), 42, "enseignant4", "indemnisation",
           acteur=contact)
    d = _stage("stagiaire13", clinique, "Site de prise de rendez-vous", jour(-75), 42, "enseignant5", "indemnisation")
    with horloge(jour(-18)):
        services.controler_piece(d.pieces.get(type=TypePiece.RIB), stages, False, "Le RIB est illisible.")
        services.rejeter_indemnisation(d.indemnisation, stages, "Déposez un RIB lisible, puis renvoyez le dossier.")
    ete = datetime.date(2026, 7, 5)
    _stage("ancien13", clinique, "Dématérialisation des ordonnances", ete, 42, "enseignant1", "payee", annee=ANNEE_PASSEE)
    _stage("ancien14", dahra, "Mise à jour du référentiel réseau", ete, 35, "enseignant2", "validee", annee=ANNEE_PASSEE,
           acteur=contact)
