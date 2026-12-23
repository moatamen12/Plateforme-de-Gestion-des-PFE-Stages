"""Suivi of projects of l'year : a project active bien rempli, and a project en delay."""

import datetime

from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.core.audit import journaliser
from apps.suivi import services
from apps.suivi.models import DossierProjet, Livrable, ModeRencontre, TypeLivrable

from .outils import archive_code, document, horloge, jour, u


def _dossier(etudiant):
    return DossierProjet.objects.filter(affectation__binome__membres__etudiant=etudiant).first()


def remplir():
    ghiles, nihad, hana = u("etudiant20"), u("etudiant21"), u("etudiant23")
    projet, en_retard = _dossier(ghiles), _dossier(hana)
    if projet is None or en_retard is None:
        raise ValidationError("les projets Startup de démonstration n'existent pas.")
    if projet.messages.exists():
        return False
    _projet_actif(projet, ghiles, nihad)
    _projet_en_retard(en_retard, hana)
    services.suivi_quotidien()  # commande quotidienne : signale the retards and rappelle the échéances


def _projet_actif(projet, ghiles, nihad):
    encadrant, co_encadrant = projet.encadrant, u("enseignant2")
    cahier, avancement, code, bp, bmc = (projet.livrables.get(titre=t) for t in (
        "Cahier des charges", "Rapport d'avancement", "Code source", "Business plan", "Business model canvas"))

    with horloge(jour(-60)):
        projet.co_encadrant = co_encadrant
        projet.save(update_fields=["co_encadrant"])
        journaliser(encadrant, "DOSSIER_MODIFIE", projet.cible_audit,
                    f"co-encadrant : {co_encadrant} ; fin prévue : {projet.date_fin_prevue:%d/%m/%Y}")

    # log of bord
    for decalage, auteur, taches, difficultes in [
        (-56, ghiles, "Visite de deux parkings du centre-ville et entretiens avec les gardiens.", ""),
        (-45, nihad, "Rédaction du cahier des charges et maquettes des trois écrans principaux.",
         "Les horaires d'affluence varient beaucoup d'un site à l'autre."),
        (-31, ghiles, "Premier capteur ultrason relié à la carte ESP32, mesures envoyées en MQTT.",
         "Faux positifs quand il pleut."),
        (-17, nihad, "API Django des places et carte dans l'application mobile.", ""),
        (-5, ghiles, "Calibration du capteur : les faux positifs passent de 12 % à 3 %.", ""),
    ]:
        with horloge(jour(decalage), 18):
            services.ajouter_entree(projet, auteur, jour(decalage), taches, difficultes)

    # deliverables : validated after correction, validated, en relecture, à corriger, à déposer, supprimé
    with horloge(jour(-42)):
        services.deposer_version(cahier, document("cahier-des-charges-v1.pdf", "Cahier des charges — SmartParking", [
            "Objectif : afficher les places libres en temps réel."], ghiles), ghiles, "Première version.")
    with horloge(jour(-40)):
        services.demander_correction(cahier, encadrant, "Ajoutez les besoins non fonctionnels et le planning.")
    with horloge(jour(-37)):
        services.deposer_version(cahier, document("cahier-des-charges-v2.pdf", "Cahier des charges — SmartParking", [
            "Objectif : afficher les places libres en temps réel.",
            "Besoins non fonctionnels : réponse en moins de deux secondes, fonctionnement hors connexion.",
            "Planning : capteurs en décembre, application en février, essais en avril."], nihad), nihad,
            "Besoins non fonctionnels et planning ajoutés.")
    with horloge(jour(-36)):
        services.commenter(cahier, co_encadrant, "Version très claire, bravo.")
        services.valider_livrable(cahier, encadrant)
    with horloge(jour(-25)):
        services.deposer_version(bmc, document("bmc-v1.pdf", "Business model canvas", [
            "Segments : communes, parkings privés, hôpitaux."], ghiles), ghiles)
        services.commenter(bmc, ghiles, "Nous hésitons à garder les hôpitaux dans les segments visés.")
    with horloge(jour(-22)):
        services.commenter(bmc, encadrant, "Gardez-les : ils ont un besoin permanent.")
        services.valider_livrable(bmc, encadrant)
    with horloge(jour(-9)):
        services.deposer_version(avancement, document("rapport-avancement-v1.pdf", "Rapport d'avancement", [
            "Le prototype couvre un parking de vingt places."], nihad), nihad, "Pour un premier avis.")
    with horloge(jour(-7)):
        services.demander_correction(avancement, encadrant, "Décrivez le protocole d'essai et ajoutez les mesures.")
    with horloge(jour(-6)):
        services.deposer_version(bp, document("business-plan-v1.pdf", "Business plan", [
            "Coût d'équipement : 6 500 DA par place.", "Abonnement : 400 DA par mois et par place."], ghiles), ghiles,
            "Chiffres vérifiés avec l'incubateur.")
        services.deposer_version(code, archive_code("smartparking-0.1.zip", ghiles), ghiles, "Prototype.")
    with horloge(jour(-28)):
        maquettes = services.enregistrer_livrable(Livrable(
            dossier=projet, titre="Maquettes de l'application", type=TypeLivrable.AUTRE, date_limite=jour(3),
            description="Version finale des écrans, avec l'état « parking complet »."), encadrant)
        inutile = services.enregistrer_livrable(Livrable(
            dossier=projet, titre="Affiche de présentation", type=TypeLivrable.PRESENTATION), encadrant)
    with horloge(jour(-14)):
        maquettes.date_limite = jour(6)
        services.enregistrer_livrable(maquettes, encadrant)
        services.supprimer_livrable(inutile, encadrant)

    # Rencontres : tenues, annulée, planifiée, demandée
    def rencontre(quand, acteur, dans, mode, lieu, ordre):
        with horloge(jour(quand)):
            return services.planifier_rencontre(projet, acteur, {
                "date": timezone.now() + datetime.timedelta(days=dans, hours=2), "duree": 45, "mode": mode,
                "lieu_ou_lien": lieu, "ordre_du_jour": ordre})

    BUREAU, VISIO = "Bureau 12, bloc A", "https://meet.example.org/smartparking"
    r = rencontre(-52, encadrant, 4, ModeRencontre.PRESENTIEL, BUREAU, "Lancement du projet")
    with horloge(jour(-48), 12):
        services.rediger_compte_rendu(r, encadrant, "Périmètre fixé : un parking pilote de vingt places. Le binôme se "
                                                    "partage les capteurs (Ghiles) et l'application (Nihad).")
    r = rencontre(-22, nihad, 4, ModeRencontre.EN_LIGNE, VISIO, "Choix de la bibliothèque de cartes")
    with horloge(jour(-21)):
        services.confirmer_rencontre(r, encadrant)
    with horloge(jour(-18), 12):
        services.rediger_compte_rendu(r, encadrant, "Leaflet retenu pour la version web, Google Maps écarté (coût).")
    r = rencontre(-13, encadrant, 3, ModeRencontre.PRESENTIEL, BUREAU, "Point sur la calibration")
    with horloge(jour(-12)):
        services.annuler_rencontre(r, ghiles)
    rencontre(-4, encadrant, 7, ModeRencontre.PRESENTIEL, BUREAU, "Démonstration du prototype")
    rencontre(-1, ghiles, 9, ModeRencontre.EN_LIGNE, VISIO, "Relecture du business plan")

    # Discussion of project
    for decalage, auteur, texte in [
        (-47, ghiles, "Bonjour, nous avons obtenu l'accord du parking de la gare pour les essais."),
        (-47, encadrant, "Excellente nouvelle. Pensez à demander un écrit au gestionnaire."),
        (-16, nihad, "La carte s'affiche bien, mais elle est lente avec plus de cent places."),
        (-15, co_encadrant, "Regroupez les marqueurs selon le niveau de zoom, le gain est immédiat."),
        (-1, nihad, "Nous avons ajouté une demande de rencontre pour relire le business plan."),
    ]:
        with horloge(jour(decalage), 20):
            message = services.envoyer_message(auteur, texte, dossier=projet)
        if decalage < -10:
            message.remises.update(lu=True)


def _projet_en_retard(projet, hana):
    """Cahier of charges never déposé, none activité depuis sept semaines."""
    with horloge(jour(-52), 18):
        services.ajouter_entree(projet, hana, jour(-52), "Lecture d'articles sur la reconnaissance d'images.",
                                "Nous n'arrivons pas à constituer le jeu de photos.")
    with horloge(jour(-50)):
        services.envoyer_message(projet.encadrant, "Bonjour, où en est le cahier des charges ? N'hésitez pas à "
                                                   "demander une rencontre.", dossier=projet)
