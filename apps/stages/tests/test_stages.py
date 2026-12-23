"""module internships : demandes, convention (patron status), attestation, indemnisation and droits d'accès."""

import datetime
from decimal import Decimal
from io import BytesIO

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse
from django.utils import timezone
from pypdf import PdfReader

from apps.accounts.tests.factories import MOT_DE_PASSE
from apps.core.models import Signature
from apps.notifications.models import Notification
from apps.stages import services
from apps.stages.etats import TransitionInterdite
from apps.stages.models import (
    ConventionStage,
    DemandeStage,
    EtatConvention,
    ModeleConvention,
    OffreStage,
    StatutAttestation,
    StatutDemande,
    StatutIndemnisation,
    TypePiece,
)

from .conftest import pdf

pytestmark = pytest.mark.django_db


def deposer(etudiant, entreprise, periode, offre=None, sujet="Développement d'un module de facturation"):
    debut, fin = periode
    return services.deposer_demande(etudiant, {
        "entreprise": entreprise, "offre": offre, "sujet_stage": sujet, "motivation": "",
        "periode_debut": debut, "periode_fin": fin}, "2026-2027")


def convention_signee(stagiaire, numidia, contact, resp_stages, encadrant, vice_doyen, periode):
    d = deposer(stagiaire, numidia, periode)
    services.decider_demande(d, contact, True)
    c = services.etablir_convention(d, resp_stages, encadrant)
    services.signer_convention_faculte(c, vice_doyen)
    services.signer_convention_entreprise(c, contact)
    return DemandeStage.objects.get(pk=d.pk)


def texte_pdf(octets):
    return "".join(page.extract_text() for page in PdfReader(BytesIO(octets)).pages)


# --- Cycle complet -------------------------------------------------------------------


def test_cycle_complet_entreprise_avec_compte(stagiaire, numidia, contact, resp_stages, encadrant, vice_doyen,
                                              doyen, periode, doc):
    d = deposer(stagiaire, numidia, periode)
    assert d.statut == StatutDemande.DEPOSEE
    assert Notification.objects.filter(destinataire=contact, titre__contains="Nouvelle demande").exists()

    services.decider_demande(d, contact, True)
    c = services.etablir_convention(d, resp_stages, encadrant)
    assert c.modele == ModeleConvention.STANDARD and c.etat == EtatConvention.EN_ATTENTE
    assert c.reference.startswith(f"FSEI/ST/{timezone.localdate().year}/")
    assert c.document.fichier.read(5) == b"%PDF-"
    assert Notification.objects.filter(destinataire=vice_doyen, titre__contains="Convention à signer").exists()

    services.signer_convention_faculte(c, vice_doyen)
    services.signer_convention_entreprise(c, contact)
    c.refresh_from_db()
    assert c.etat == EtatConvention.SIGNEE
    assert Signature.objects.filter(document=c.document).count() == 2

    services.deposer_rapport(d, doc("rapport.pdf", stagiaire), stagiaire)
    services.statuer_rapport(d.rapport, encadrant, True)
    services.evaluer_stagiaire(d, contact, Decimal("16.5"), "Stagiaire autonome et rigoureux.")
    a = services.etablir_attestation(d, resp_stages)
    assert a.statut == StatutAttestation.EN_ATTENTE_ENTREPRISE and a.mention == "Très bien"

    services.signer_attestation_entreprise(a, contact)
    services.viser_attestation(a, vice_doyen)
    services.signer_attestation_doyen(a, doyen)
    a.refresh_from_db()
    d.refresh_from_db()
    assert a.statut == StatutAttestation.SIGNEE and a.date_signature_finale
    assert d.statut == StatutDemande.TERMINEE
    assert Notification.objects.filter(destinataire=stagiaire, titre="Attestation de stage délivrée").exists()


def test_le_pdf_reproduit_les_signatures(stagiaire, numidia, contact, resp_stages, encadrant, vice_doyen, periode):
    from apps.stages.generateurs import GenerateurConvention

    d = deposer(stagiaire, numidia, periode)
    services.decider_demande(d, contact, True)
    c = services.etablir_convention(d, resp_stages, encadrant)
    assert "En attente de signature" in texte_pdf(GenerateurConvention().rendre_pdf(c))
    services.signer_convention_faculte(c, vice_doyen)
    texte = texte_pdf(GenerateurConvention().rendre_pdf(ConventionStage.objects.get(pk=c.pk)))
    assert "Nadia Mansouri" in texte and stagiaire.nom_complet in texte


# --- Patron status -------------------------------------------------------------------


def test_transitions_interdites(stagiaire, numidia, contact, resp_stages, encadrant, vice_doyen, periode):
    d = deposer(stagiaire, numidia, periode)
    services.decider_demande(d, contact, True)
    c = services.etablir_convention(d, resp_stages, encadrant)
    with pytest.raises(TransitionInterdite):  # l'company not signe not before the faculté
        services.signer_convention_entreprise(c, contact)
    services.signer_convention_faculte(c, vice_doyen)
    with pytest.raises(TransitionInterdite):
        services.signer_convention_faculte(c, vice_doyen)
    assert c.etat_courant.actions == ("valider", "resilier")
    c.refresh_from_db()
    assert c.peut("signer") and not c.peut("valider")


def test_resiliation_annule_le_stage(stagiaire, numidia, contact, resp_stages, encadrant, vice_doyen, periode):
    d = deposer(stagiaire, numidia, periode)
    services.decider_demande(d, contact, True)
    c = services.etablir_convention(d, resp_stages, encadrant)
    with pytest.raises(ValidationError):
        services.resilier_convention(c, resp_stages, "")
    services.resilier_convention(c, resp_stages, "Stage interrompu à la demande de l'entreprise.")
    c.refresh_from_db()
    d.refresh_from_db()
    assert c.etat == EtatConvention.RESILIEE and d.statut == StatutDemande.ANNULEE
    with pytest.raises(TransitionInterdite):
        services.signer_convention_faculte(c, vice_doyen)


# --- Cas SONATRACH and company without Account ------------------------------------------


def test_convention_et_attestation_propres_a_l_entreprise(stagiaire, sonatrach, contact_sonatrach, resp_stages,
                                                         encadrant, vice_doyen, periode, doc):
    d = deposer(stagiaire, sonatrach, periode)
    services.decider_demande(d, contact_sonatrach, True)
    with pytest.raises(ValidationError):  # the convention SONATRACH must be jointe
        services.etablir_convention(d, resp_stages, encadrant)
    c = services.etablir_convention(d, resp_stages, encadrant, doc("convention-sonatrach.pdf"))
    assert c.modele == ModeleConvention.ENTREPRISE and c.document.nom == "convention-sonatrach.pdf"
    services.signer_convention_faculte(c, vice_doyen)
    services.signer_convention_entreprise(c, contact_sonatrach)
    services.deposer_rapport(d, doc("rapport.pdf"), stagiaire)
    services.statuer_rapport(d.rapport, encadrant, True)
    with pytest.raises(ValidationError):
        services.etablir_attestation(d, resp_stages)
    a = services.etablir_attestation(d, resp_stages, doc("attestation-sonatrach.pdf"))
    d.refresh_from_db()
    assert a.statut == StatutAttestation.SIGNEE and a.delivree_par_entreprise
    assert d.statut == StatutDemande.TERMINEE


def test_entreprise_sans_compte_saisie_par_le_responsable(stagiaire, sans_compte, resp_stages, encadrant,
                                                          vice_doyen, periode, doc):
    d = deposer(stagiaire, sans_compte, periode)
    assert Notification.objects.filter(destinataire=resp_stages, titre__contains="à transmettre").exists()
    services.decider_demande(d, resp_stages, True)
    c = services.etablir_convention(d, resp_stages, encadrant)
    services.signer_convention_faculte(c, vice_doyen)
    with pytest.raises(ValidationError):  # saisie papier : the scan signé is exigé
        services.signer_convention_entreprise(c, resp_stages)
    services.signer_convention_entreprise(c, resp_stages, doc("convention-signee.pdf"))
    c.refresh_from_db()
    assert c.etat == EtatConvention.SIGNEE and c.document_signe.nom == "convention-signee.pdf"
    assert "reçue" in Signature.objects.get(document=c.document, signataire=resp_stages).qualite


# --- Règles of management -------------------------------------------------------------------


def test_refus_exige_un_motif_et_notifie(stagiaire, numidia, contact, periode):
    d = deposer(stagiaire, numidia, periode)
    with pytest.raises(ValidationError):
        services.decider_demande(d, contact, False, "")
    services.decider_demande(d, contact, False, "Aucune place sur cette période.")
    d.refresh_from_db()
    assert d.statut == StatutDemande.REFUSEE
    assert Notification.objects.filter(destinataire=stagiaire, titre__contains="refusée").exists()


def test_une_convention_annule_les_demandes_concurrentes(stagiaire, numidia, sans_compte, contact, resp_stages,
                                                        encadrant, periode):
    retenue = deposer(stagiaire, numidia, periode)
    autre = deposer(stagiaire, sans_compte, periode)
    services.decider_demande(retenue, contact, True)
    services.etablir_convention(retenue, resp_stages, encadrant)
    autre.refresh_from_db()
    assert autre.statut == StatutDemande.ANNULEE and "automatiquement" in autre.motif_refus


def test_controles_au_depot(stagiaire, numidia, periode):
    deposer(stagiaire, numidia, periode)
    with pytest.raises(ValidationError):  # a seule demande active by company
        deposer(stagiaire, numidia, periode)
    hier = timezone.localdate() - datetime.timedelta(days=1)
    with pytest.raises(ValidationError):
        deposer(stagiaire, numidia, (hier, hier + datetime.timedelta(days=30)))


def test_offre_cloturee_quand_les_places_sont_pourvues(stagiaire, m1, numidia, contact, periode):
    offre = OffreStage.objects.create(entreprise=numidia, titre="Stage data", description="…", duree=8, nb_places=1)
    with pytest.raises(ValidationError):  # brouillon : not again of application possible
        deposer(stagiaire, numidia, periode, offre=offre)
    services.publier_offre(offre, contact)
    d = deposer(stagiaire, numidia, periode, offre=offre)
    services.decider_demande(d, contact, True)
    offre.refresh_from_db()
    assert offre.cloturee
    with pytest.raises(ValidationError):
        deposer(m1, numidia, periode, offre=offre)


def test_seul_l_encadrant_valide_le_rapport(stagiaire, numidia, contact, resp_stages, encadrant, vice_doyen,
                                           periode, doc, mi):
    from apps.accounts.tests.factories import EnseignantFactory

    d = convention_signee(stagiaire, numidia, contact, resp_stages, encadrant, vice_doyen, periode)
    services.deposer_rapport(d, doc(), stagiaire)
    with pytest.raises(PermissionDenied):
        services.statuer_rapport(d.rapport, EnseignantFactory(departement=mi), True)
    with pytest.raises(ValidationError):
        services.statuer_rapport(d.rapport, encadrant, False, "")
    services.statuer_rapport(d.rapport, encadrant, False, "Ajoutez la bibliographie.")
    d.rapport.refresh_from_db()
    assert d.rapport.statut == "A_CORRIGER"
    services.deposer_rapport(d, doc("v2.pdf"), stagiaire)
    d.rapport.refresh_from_db()
    assert d.rapport.statut == "DEPOSE"


# --- Indemnisation -------------------------------------------------------------------------


def test_indemnisation_complete(stagiaire, numidia, contact, resp_stages, encadrant, vice_doyen, compta, periode, doc):
    d = convention_signee(stagiaire, numidia, contact, resp_stages, encadrant, vice_doyen, periode)
    with pytest.raises(ValidationError):  # pièces manquantes
        services.deposer_indemnisation(d, stagiaire)
    rib = services.deposer_piece(d, TypePiece.RIB, doc("rib.pdf"), stagiaire)
    presence = services.deposer_piece(d, TypePiece.ATTESTATION_ENTREPRISE, doc("presence.pdf"), stagiaire)
    dossier = services.deposer_indemnisation(d, stagiaire)
    with pytest.raises(ValidationError):  # pièces not again contrôlées
        services.transmettre_indemnisation(dossier, resp_stages)
    services.controler_piece(rib, resp_stages, True)
    services.controler_piece(presence, resp_stages, True)
    services.transmettre_indemnisation(dossier, resp_stages)
    dossier.refresh_from_db()
    assert dossier.statut == StatutIndemnisation.PIECES_VERIFIEES
    assert dossier.montant == Decimal("300") * d.duree_jours
    with pytest.raises(PermissionDenied):
        services.valider_indemnisation(dossier, resp_stages, Decimal("100"))
    services.valider_indemnisation(dossier, compta, Decimal("15000"))
    services.payer_indemnisation(dossier, compta, "VIR-2027-0042")
    dossier.refresh_from_db()
    assert dossier.statut == StatutIndemnisation.PAYE and dossier.agent_id == compta.pk


def test_indemnisation_rejet_puis_nouveau_depot(stagiaire, numidia, contact, resp_stages, encadrant, vice_doyen,
                                               periode, doc):
    d = convention_signee(stagiaire, numidia, contact, resp_stages, encadrant, vice_doyen, periode)
    services.deposer_piece(d, TypePiece.RIB, doc(), stagiaire)
    services.deposer_piece(d, TypePiece.ATTESTATION_ENTREPRISE, doc(), stagiaire)
    dossier = services.deposer_indemnisation(d, stagiaire)
    services.rejeter_indemnisation(dossier, resp_stages, "Le RIB est illisible.")
    dossier.refresh_from_db()
    assert dossier.statut == StatutIndemnisation.REJETE
    services.deposer_indemnisation(d, stagiaire)
    dossier.refresh_from_db()
    assert dossier.statut == StatutIndemnisation.DEPOSE and dossier.motif_rejet == ""


def test_indemnisation_reservee_a_l3_et_m2(m1, numidia, contact, resp_stages, encadrant, vice_doyen, periode, doc):
    d = convention_signee(m1, numidia, contact, resp_stages, encadrant, vice_doyen, periode)
    assert not d.est_indemnisable
    with pytest.raises(ValidationError):
        services.deposer_piece(d, TypePiece.RIB, doc(), m1)


# --- Vues and droits d'accès -------------------------------------------------------------------


def connecter(client, user):
    assert client.login(username=user.email, password=MOT_DE_PASSE)


def test_parcours_http_etudiant_entreprise(client, stagiaire, numidia, contact, periode):
    connecter(client, stagiaire)
    assert client.get(reverse("stages:offres")).status_code == 200
    debut, fin = periode
    r = client.post(reverse("stages:nouvelle_demande"), {
        "entreprise": numidia.pk, "sujet_stage": "Refonte du site vitrine", "periode_debut": debut.isoformat(),
        "periode_fin": fin.isoformat(), "motivation": ""})
    d = DemandeStage.objects.get(etudiant=stagiaire)
    assert r.status_code == 302 and r.url == reverse("stages:mon_stage", args=[d.pk])
    assert client.get(reverse("stages:mon_stage", args=[d.pk])).status_code == 200

    client.logout()
    connecter(client, contact)
    assert client.get(reverse("stages:demandes_recues")).status_code == 200
    assert client.get(reverse("stages:demande", args=[d.pk])).status_code == 200
    client.post(reverse("stages:decider", args=[d.pk]), {"decision": "accepter", "motif": ""})
    d.refresh_from_db()
    assert d.statut == StatutDemande.VALIDEE


def test_cloisonnement(client, stagiaire, m1, numidia, sonatrach, contact, contact_sonatrach, periode):
    d = deposer(stagiaire, numidia, periode)
    connecter(client, m1)  # a other student
    assert client.get(reverse("stages:mon_stage", args=[d.pk])).status_code == 404
    assert client.get(reverse("stages:document_demande", args=[d.pk, "convention"])).status_code == 403
    client.logout()
    connecter(client, contact_sonatrach)  # contact d'a other company
    assert client.get(reverse("stages:demande", args=[d.pk])).status_code == 403
    assert client.post(reverse("stages:decider", args=[d.pk]), {"decision": "accepter"}).status_code == 403
    with pytest.raises(PermissionDenied):
        services.decider_demande(d, contact_sonatrach, True)


def test_ecrans_du_personnel(client, stagiaire, numidia, contact, resp_stages, encadrant, vice_doyen, doyen, compta,
                             periode):
    d = convention_signee(stagiaire, numidia, contact, resp_stages, encadrant, vice_doyen, periode)
    pages = {
        resp_stages: ["stages:demandes", "stages:documents", "stages:indemnisations", "stages:entreprises",
                      "stages:creer_entreprise"],
        vice_doyen: ["stages:a_signer"], doyen: ["stages:a_signer"], compta: ["stages:indemnisations"],
        contact: ["stages:mes_offres", "stages:creer_offre", "stages:stagiaires"],
        encadrant: ["stages:stagiaires_encadres"],
    }
    for user, noms in pages.items():
        client.logout()
        connecter(client, user)
        for nom in noms:
            assert client.get(reverse(nom)).status_code == 200, (user, nom)
    client.logout()
    connecter(client, resp_stages)
    r = client.get(reverse("stages:document_demande", args=[d.pk, "convention"]))
    assert r.status_code == 200 and r["Content-Type"] == "application/pdf"
    client.logout()
    connecter(client, stagiaire)
    assert client.get(reverse("stages:demandes")).status_code == 403


def test_signature_groupee(client, stagiaire, numidia, contact, resp_stages, encadrant, vice_doyen, periode):
    d = deposer(stagiaire, numidia, periode)
    services.decider_demande(d, contact, True)
    c = services.etablir_convention(d, resp_stages, encadrant)
    connecter(client, vice_doyen)
    client.post(reverse("stages:a_signer"), {"conventions": [c.pk]})
    c.refresh_from_db()
    assert c.etat == EtatConvention.VALIDEE and c.valide_par_id == vice_doyen.pk
