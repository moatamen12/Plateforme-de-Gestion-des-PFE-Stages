"""Règles du circuit PFE Startup (cahier des charges, section 3)."""

import pytest
from django.core.exceptions import ValidationError

from apps.accounts.tests.factories import EnseignantFactory
from apps.core.models import JournalAudit
from apps.notifications.models import Notification
from apps.pfe import services
from apps.pfe.models import (
    Affectation,
    DecisionAvis,
    OrigineSujet,
    StatutCandidature,
    StatutSujet,
)

from .conftest import IDEE

pytestmark = pytest.mark.django_db


# --- Idée proposée par l'étudiant -------------------------------------------


def test_idee_acceptee_devient_sujet_affecte(binome_lina, lina, ens1):
    idee = services.proposer_idee(binome_lina, IDEE, [ens1], lina)
    services.accepter(idee, ens1)
    idee.refresh_from_db()
    assert idee.statut == StatutCandidature.ACCEPTEE
    sujet = idee.sujet
    assert sujet.origine == OrigineSujet.ETUDIANT
    assert sujet.statut == StatutSujet.AFFECTE
    assert sujet.enseignant == ens1 and sujet.titre == "AgriSense"
    assert Affectation.objects.get(binome=binome_lina).sujet == sujet
    assert Notification.objects.filter(destinataire=lina, titre__startswith="Candidature acceptée").exists()


def test_refus_transmet_au_choix_suivant_puis_refus_final(binome_lina, lina, ens1, ens2, ens3):
    idee = services.proposer_idee(binome_lina, IDEE, [ens1, ens2, ens3], lina)
    services.refuser(idee, ens1, "Pas disponible cette année.")
    idee.refresh_from_db()
    assert idee.statut == StatutCandidature.DEPOSEE and idee.encadrant_pressenti == ens2
    assert Notification.objects.filter(destinataire=ens2, titre__startswith="Nouvelle idée").exists()
    with pytest.raises(ValidationError, match="ne vous est pas adressée"):
        services.accepter(idee, ens1)  # l'ancien encadrant ne peut plus décider
    services.refuser(idee, ens2, "Hors de mon domaine.")
    services.refuser(idee, ens3, "Projet trop ambitieux.")
    idee.refresh_from_db()
    assert idee.statut == StatutCandidature.REFUSEE
    assert idee.motif_decision == "Projet trop ambitieux."
    assert JournalAudit.objects.filter(cible=idee.cible_audit, action="CANDIDATURE_TRANSMISE").count() == 2


def test_refus_sans_motif_interdit(binome_lina, lina, ens1):
    idee = services.proposer_idee(binome_lina, IDEE, [ens1], lina)
    with pytest.raises(ValidationError, match="motif"):
        services.refuser(idee, ens1, "  ")


def test_demande_de_modification_puis_resoumission(binome_lina, lina, ens1):
    idee = services.proposer_idee(binome_lina, IDEE, [ens1], lina)
    services.demander_modification(idee, ens1, "Précisez le marché visé.")
    idee.refresh_from_db()
    assert idee.statut == StatutCandidature.A_MODIFIER
    with pytest.raises(ValidationError):
        services.accepter(idee, ens1)  # pas en attente de décision
    services.resoumettre(idee, lina, {"objectifs": "Agriculteurs de la région de Mostaganem."})
    idee.refresh_from_db()
    assert idee.statut == StatutCandidature.DEPOSEE and "Mostaganem" in idee.objectifs


def test_une_seule_idee_en_cours(binome_lina, lina, ens1, ens2):
    services.proposer_idee(binome_lina, IDEE, [ens1], lina)
    with pytest.raises(ValidationError, match="déjà une idée"):
        services.proposer_idee(binome_lina, {**IDEE, "titre_idee": "Autre"}, [ens2], lina)


def test_encadrants_distincts(binome_lina, lina, ens1):
    with pytest.raises(ValidationError, match="différents"):
        services.proposer_idee(binome_lina, IDEE, [ens1, ens1], lina)


# --- Sujet proposé par l'enseignant -----------------------------------------


def test_acceptation_annule_les_autres_candidatures(binome_lina, lina, ens1, ens2, sujet_publie):
    postulation = services.postuler(binome_lina, sujet_publie, "Très motivée par la mobilité urbaine.", lina)
    idee = services.proposer_idee(binome_lina, IDEE, [ens2], lina)
    services.accepter(postulation, ens1)
    idee.refresh_from_db()
    sujet_publie.refresh_from_db()
    assert idee.statut == StatutCandidature.ANNULEE
    assert "acceptée" in idee.motif_decision
    assert sujet_publie.statut == StatutSujet.AFFECTE  # capacité 1 atteinte
    assert Notification.objects.filter(destinataire=ens2, titre__startswith="Candidature annulée").exists()


def test_sujet_complet_refuse_les_autres_binomes(campagne, binome_lina, lina, omar, ens1, sujet_publie):
    binome_omar = services.creer_binome(omar, campagne)
    c1 = services.postuler(binome_lina, sujet_publie, "Motivation détaillée du binôme Lina.", lina)
    c2 = services.postuler(binome_omar, sujet_publie, "Motivation détaillée du binôme Omar.", omar)
    services.accepter(c1, ens1)
    c2.refresh_from_db()
    assert c2.statut == StatutCandidature.REFUSEE and "capacité" in c2.motif_decision
    with pytest.raises(ValidationError, match="place"):
        services.postuler(binome_omar, sujet_publie, "Nouvelle tentative de candidature.", omar)


def test_charge_maximale_de_l_encadrant(campagne, lina, omar, mi):
    enseignant = EnseignantFactory(departement=mi, charge_max=1)
    services.accepter(services.proposer_idee(services.creer_binome(lina, campagne), IDEE, [enseignant], lina), enseignant)
    idee2 = services.proposer_idee(services.creer_binome(omar, campagne), {**IDEE, "titre_idee": "B"}, [enseignant], omar)
    with pytest.raises(ValidationError, match="charge maximale"):
        services.accepter(idee2, enseignant)


def test_double_candidature_sur_le_meme_sujet(binome_lina, lina, sujet_publie):
    services.postuler(binome_lina, sujet_publie, "Première candidature motivée.", lina)
    with pytest.raises(ValidationError, match="déjà postulé"):
        services.postuler(binome_lina, sujet_publie, "Seconde candidature motivée.", lina)


def test_binome_affecte_ne_peut_plus_postuler(binome_lina, lina, ens1, sujet_publie):
    services.accepter(services.proposer_idee(binome_lina, IDEE, [ens1], lina), ens1)
    with pytest.raises(ValidationError, match="déjà un sujet"):
        services.postuler(binome_lina, sujet_publie, "Encore une candidature motivée.", lina)


def test_retrait_par_le_binome(binome_lina, lina, sujet_publie):
    c = services.postuler(binome_lina, sujet_publie, "Candidature à retirer ensuite.", lina)
    services.retirer(c, lina)
    c.refresh_from_db()
    assert c.statut == StatutCandidature.ANNULEE


# --- Incubateur ----------------------------------------------------------------


def test_avis_incubateur_notifie_binome_et_encadrant(binome_lina, lina, ens1, incubateur):
    idee = services.proposer_idee(binome_lina, IDEE, [ens1], lina)
    with pytest.raises(ValidationError, match="remarques"):
        services.donner_avis(idee, incubateur, DecisionAvis.A_CORRIGER, "")
    services.donner_avis(idee, incubateur, DecisionAvis.A_CORRIGER, "Le BMC doit détailler les coûts.")
    assert idee.dernier_avis().decision == DecisionAvis.A_CORRIGER
    assert Notification.objects.filter(destinataire=lina, titre__contains="incubateur").exists()
    assert Notification.objects.filter(destinataire=ens1, titre__contains="incubateur").exists()


# --- Sujets -------------------------------------------------------------------


def test_cycle_de_validation_d_un_sujet(campagne, ens1, isi, resp_isi):
    from apps.pfe.models import SujetPFE

    sujet = SujetPFE(titre="Marketplace artisanale", description="…", campagne=campagne, filiere=isi, capacite_max=2)
    services.soumettre_sujet(sujet, ens1)
    assert Notification.objects.filter(destinataire=resp_isi, titre__startswith="Sujet à valider").exists()
    services.changer_statut_sujet(sujet, "valider", resp_isi)
    services.changer_statut_sujet(sujet, "publier", resp_isi)
    sujet.refresh_from_db()
    assert sujet.statut == StatutSujet.PUBLIE
    with pytest.raises(ValidationError):
        services.changer_statut_sujet(sujet, "valider", resp_isi)  # transition interdite


def test_capacite_limitee_par_la_campagne(campagne, ens1, isi):
    from apps.pfe.models import SujetPFE

    sujet = SujetPFE(titre="T", description="D", campagne=campagne, filiere=isi, capacite_max=5)
    with pytest.raises(ValidationError, match="Maximum autorisé"):
        services.soumettre_sujet(sujet, ens1)
