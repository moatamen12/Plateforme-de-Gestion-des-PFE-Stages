"""
Couche service of module internships (unité of travail = transaction.atomic).

each function applique a règle complète : contrôles, changement d'status,
signature éventuelle, log d'audit and notifications. a violation of
règle lève ValidationError with a message destiné à l'user.
"""

import uuid
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop

from apps.accounts.models import AgentAdministratif, ContactEntreprise
from apps.accounts.rbac import utilisateurs_avec_role
from apps.core.audit import journaliser
from apps.core.models import ParametrePlateforme, Signature
from apps.core.textes import en_francais
from apps.notifications.services import notifier
from apps.pfe.models import TailleGroupe, TypeGroupe

from .constructeur import ConstructeurConvention, prochaine_reference
from .generateurs import GenerateurAttestation
from .models import (
    PIECES_REQUISES,
    AttestationStage,
    ConventionStage,
    DemandeStage,
    DossierIndemnisation,
    EtatConvention,
    EvaluationStagiaire,
    ModeleConvention,
    OffreStage,
    PieceJustificative,
    RapportStage,
    StatutAttestation,
    StatutDemande,
    StatutIndemnisation,
    TypePiece,
    mention_pour,
)

MOTIF_ANNULATION_AUTO = "Annulée automatiquement : une convention a été établie pour un autre stage sur la même période."
MOTIF_GROUPE_INCOMPLET = "Groupe incomplet : il ne reste plus assez d'étudiants."
MOTIF_GROUPE_REFUSE = "Groupe refusé par l'étudiant."
MOTIF_OFFRE_FERMEE = "Envoi impossible : l'offre n'a plus assez de places ou n'accepte plus de candidatures."
MOTIFS_JAMAIS_ENVOYEE = (MOTIF_GROUPE_INCOMPLET, MOTIF_GROUPE_REFUSE, MOTIF_OFFRE_FERMEE)

QUALITE_VICE_DOYEN = "Vice-doyen chargé de la pédagogie"
QUALITE_DOYEN = "Doyen de la faculté"


# ============================================================================
# Outils
# ============================================================================


def lien_etudiant(demande):
    return reverse("stages:mon_stage", args=[demande.pk])


def lien_gestion(demande):
    return reverse("stages:demande", args=[demande.pk])


def responsables_stages():
    return utilisateurs_avec_role("RESPONSABLE_STAGES")


def contact_de(user, entreprise):
    """the Account is a contact active of this company, habilité on the portail company."""
    profil = getattr(user, "profil", None)
    return (isinstance(profil, ContactEntreprise) and profil.entreprise_id == entreprise.pk
            and user.a_droit("offre.gerer"))


def peut_agir_pour_entreprise(user, entreprise):
    """the contact of l'company, or the responsable of internships which saisit a return reçu hors platform."""
    return contact_de(user, entreprise) or user.a_droit("stage.gerer")


def _verifier_pour_entreprise(user, entreprise):
    if not peut_agir_pour_entreprise(user, entreprise):
        raise PermissionDenied


def _qualite_entreprise(user, entreprise):
    if contact_de(user, entreprise):
        return f"Pour {entreprise.raison_sociale}"
    return f"Signature de {entreprise.raison_sociale} reçue (exemplaire papier)"


def _signer(document, user, qualite):
    Signature.objects.get_or_create(document=document, signataire=user, qualite=qualite[:100])


def _contacts(entreprise):
    return list(entreprise.contacts_actifs())


def _charger_demande(pk):
    return DemandeStage.objects.select_for_update().select_related(
        "etudiant__filiere", "entreprise", "offre", "encadrant").get(pk=pk)


def duree_max_semaines():
    return ParametrePlateforme.lire_entier("duree_max_stage_semaines", 26)


def montant_propose(demande):
    taux = ParametrePlateforme.lire_decimal("indemnite_stage_jour_da", "300")
    return (taux * demande.duree_jours).quantize(Decimal("0.01"))


# ============================================================================
# Offres (portail company)
# ============================================================================


@transaction.atomic
def enregistrer_offre(offre, acteur):
    _verifier_pour_entreprise(acteur, offre.entreprise)
    creation = offre.pk is None
    if creation:
        offre.creee_par = acteur
    offre.full_clean()
    offre.save()
    journaliser(acteur, "OFFRE_CREEE" if creation else "OFFRE_MODIFIEE", f"Offre#{offre.pk}", offre.titre)
    return offre


@transaction.atomic
def publier_offre(offre, acteur):
    _verifier_pour_entreprise(acteur, offre.entreprise)
    if offre.date_limite and offre.date_limite < timezone.localdate():
        raise ValidationError(_("La date limite de candidature est dépassée : modifiez-la avant de publier."))
    offre.publier()
    journaliser(acteur, "OFFRE_PUBLIEE", f"Offre#{offre.pk}", offre.titre)
    return offre


@transaction.atomic
def cloturer_offre(offre, acteur):
    _verifier_pour_entreprise(acteur, offre.entreprise)
    offre.cloturer()
    journaliser(acteur, "OFFRE_CLOTUREE", f"Offre#{offre.pk}", offre.titre)
    return offre


# ============================================================================
# Demandes of internship
# ============================================================================


def taille_groupe():
    """Limites (minimum, maximum) d'un stage, fixées par le doyen ou le vice-doyen."""
    return TailleGroupe.pour(TypeGroupe.STAGE)


def groupe_de(demande):
    """Toutes les demandes du groupe, dans l'ordre de création ; vide pour une demande individuelle."""
    if demande.groupe is None:
        return []
    return list(DemandeStage.objects.filter(groupe=demande.groupe).select_related("etudiant__filiere").order_by("pk"))


def _charger_groupe(demande):
    """Verrouille la demande et celles de son groupe, toujours dans le même ordre : (demande, [groupe])."""
    qs = DemandeStage.objects.select_for_update()
    qs = qs.filter(groupe=demande.groupe) if demande.groupe else qs.filter(pk=demande.pk)
    membres = list(qs.order_by("pk"))
    return next(m for m in membres if m.pk == demande.pk), membres


def _noms(demandes):
    return ", ".join(d.etudiant.nom_complet for d in demandes)


def places_restantes(offre):
    """Places de l'offre que l'entreprise n'a pas encore accordées."""
    accordees = offre.demandes.filter(statut__in=[StatutDemande.VALIDEE, StatutDemande.CONVENTION_GENEREE,
                                                  StatutDemande.TERMINEE]).count()
    return max(0, offre.nb_places - accordees)


def _verifier_sans_demande_en_cours(etudiant, entreprise):
    """Une proposition de groupe restée sans réponse ne compte pas."""
    en_cours = etudiant.demandes_stage.actives().filter(entreprise=entreprise).exclude(
        statut=StatutDemande.A_CONFIRMER, date_accord__isnull=True)
    if en_cours.exists():
        raise ValidationError(_("Vous avez déjà une demande en cours auprès de cette entreprise."))


def _verifier_groupe(etudiant, camarades, offre):
    taille, nb = taille_groupe(), 1 + len(camarades)
    if len({e.pk for e in [etudiant, *camarades]}) != nb:
        raise ValidationError(_("Choisissez des camarades différents."))
    if nb < taille.minimum:
        raise ValidationError(_("Un stage réunit au moins %(minimum)s étudiants : choisissez vos camarades.") % {
            "minimum": taille.minimum})
    if nb > taille.maximum:
        raise ValidationError(_("Un stage réunit au plus %(maximum)s étudiant(s).") % {"maximum": taille.maximum})
    if any(c.filiere_id != etudiant.filiere_id or not c.is_active for c in camarades):
        raise ValidationError(_("Choisissez des camarades de votre filière."))
    if camarades and offre is not None and places_restantes(offre) < nb:
        raise ValidationError(_("Cette offre n'a plus que %(places)s place(s).") % {"places": places_restantes(offre)})


@transaction.atomic
def deposer_demande(etudiant, donnees, annee_universitaire, camarades=()):
    """
    `donnees` : entreprise, offre (facultative), sujet_stage, motivation, periode_debut, periode_fin.
    `camarades` : les autres étudiants du même stage ; l'entreprise n'est prévenue qu'une fois tous d'accord.
    """
    entreprise, offre = donnees["entreprise"], donnees.get("offre")
    debut, fin = donnees["periode_debut"], donnees["periode_fin"]
    camarades = list(camarades)
    if offre is not None:
        if offre.entreprise_id != entreprise.pk:
            raise ValidationError(_("L'offre choisie n'appartient pas à cette entreprise."))
        if not offre.est_ouverte:
            raise ValidationError(_("Cette offre n'accepte plus de candidatures."))
    if fin < debut:
        raise ValidationError(_("La fin du stage doit suivre son début."))
    if debut < timezone.localdate():
        raise ValidationError(_("Le stage ne peut pas commencer dans le passé."))
    if (fin - debut).days + 1 > duree_max_semaines() * 7:
        raise ValidationError(_("Un stage dure au plus %(duree_max_semaines)s semaines.") % {"duree_max_semaines": duree_max_semaines()})
    _verifier_sans_demande_en_cours(etudiant, entreprise)
    _verifier_groupe(etudiant, camarades, offre)

    groupe = uuid.uuid4() if camarades else None
    demandes = [DemandeStage.objects.create(
        etudiant=e, entreprise=entreprise, offre=offre, sujet_stage=donnees["sujet_stage"].strip(),
        motivation=(donnees.get("motivation") or "").strip(), periode_debut=debut, periode_fin=fin,
        annee_universitaire=annee_universitaire, groupe=groupe,
        statut=StatutDemande.A_CONFIRMER if groupe else StatutDemande.DEPOSEE,
        date_accord=timezone.now() if groupe and e.pk == etudiant.pk else None,
    ) for e in [etudiant, *camarades]]
    demande = demandes[0]
    if groupe is None:
        journaliser(etudiant, "DEMANDE_STAGE_DEPOSEE", demande.cible_audit, f"{entreprise} — {demande.sujet_stage}")
        _transmettre_a_entreprise(demandes)
        return demande
    for invitee in demandes[1:]:
        journaliser(etudiant, "STAGE_GROUPE_PROPOSE", invitee.cible_audit, invitee.etudiant.nom_complet)
        notifier([invitee.etudiant], f"{etudiant.nom_complet} vous propose un stage en groupe",
                 f"{demande.sujet_stage} — {entreprise}, du {debut:%d/%m/%Y} au {fin:%d/%m/%Y}.",
                 lien_etudiant(invitee), icone="user-group")
    return demande


def _transmettre_a_entreprise(demandes):
    """L'entreprise est notifiée une seule fois, même pour un groupe."""
    demande, noms = demandes[0], _noms(demandes)
    contacts = _contacts(demande.entreprise)
    if contacts:
        notifier(contacts, f"Nouvelle demande de stage : {noms}",
                 f"{demande.sujet_stage} — du {demande.periode_debut:%d/%m/%Y} au {demande.periode_fin:%d/%m/%Y}.",
                 lien_gestion(demande), icone="inbox-arrow-down")
    else:
        notifier(responsables_stages(), f"Demande de stage à transmettre à {demande.entreprise}",
                 f"{noms} — {demande.sujet_stage}. L'entreprise n'a pas de compte : saisissez sa "
                 "décision dès réception.", lien_gestion(demande), icone="inbox-arrow-down")


def _annuler(demandes, motif, acteur):
    for d in demandes:
        d.statut, d.motif_refus = StatutDemande.ANNULEE, motif
        d.save(update_fields=["statut", "motif_refus"])
        journaliser(acteur, "DEMANDE_STAGE_ANNULEE", d.cible_audit, motif)
        notifier([d.etudiant], f"Demande de stage annulée : {d.entreprise}", motif, lien_etudiant(d), icone="no-symbol")


def _avancer_groupe(membres, acteur):
    """Après une réponse ou un départ : envoie la demande si tous sont d'accord, l'annule si le groupe est trop petit."""
    restants = [m for m in membres if m.statut == StatutDemande.A_CONFIRMER]
    if not restants:
        return
    if len(restants) < max(2, taille_groupe().minimum):
        _annuler(restants, MOTIF_GROUPE_INCOMPLET, acteur)
        return
    if any(m.date_accord is None for m in restants):
        return
    offre = restants[0].offre
    if offre is not None and (not offre.est_ouverte or places_restantes(offre) < len(restants)):
        _annuler(restants, MOTIF_OFFRE_FERMEE, acteur)
        return
    for m in restants:
        m.statut, m.date_depot = StatutDemande.DEPOSEE, timezone.now()
        m.save(update_fields=["statut", "date_depot"])
        journaliser(m.etudiant, "DEMANDE_STAGE_DEPOSEE", m.cible_audit, f"{m.entreprise} — {m.sujet_stage}")
        notifier([m.etudiant], f"Demande de stage envoyée à {m.entreprise}",
                 "Tous les membres du groupe ont donné leur accord.", lien_etudiant(m), icone="paper-airplane")
    _transmettre_a_entreprise(restants)


@transaction.atomic
def repondre_groupe(demande, etudiant, accepter):
    """Un camarade accepte ou refuse le stage en groupe qu'on lui a proposé."""
    demande, membres = _charger_groupe(demande)
    if demande.etudiant_id != etudiant.pk:
        raise PermissionDenied
    if not demande.accord_attendu:
        raise ValidationError(_("Cette proposition de stage n'attend plus votre réponse."))
    if accepter:
        if demande.periode_debut < timezone.localdate():
            raise ValidationError(_("Le stage ne peut pas commencer dans le passé."))
        _verifier_sans_demande_en_cours(etudiant, demande.entreprise)
        demande.date_accord = timezone.now()
        demande.save(update_fields=["date_accord"])
        journaliser(etudiant, "STAGE_GROUPE_ACCEPTE", demande.cible_audit, str(demande.entreprise))
    else:
        demande.statut, demande.motif_refus = StatutDemande.ANNULEE, MOTIF_GROUPE_REFUSE
        demande.save(update_fields=["statut", "motif_refus"])
        journaliser(etudiant, "STAGE_GROUPE_REFUSE", demande.cible_audit, str(demande.entreprise))
        _prevenir_groupe(membres, f"{etudiant.nom_complet} a refusé le stage en groupe")
    _avancer_groupe(membres, etudiant)
    return demande


def _prevenir_groupe(membres, titre):
    """Prévient les membres qui ont déjà dit oui, chacun sur sa propre page."""
    for m in membres:
        if m.est_active and not m.accord_attendu:
            notifier([m.etudiant], titre, m.sujet_stage, lien_etudiant(m), icone="user-group")


def _apres_depart(partant, membres, acteur):
    """Un membre quitte le groupe (retrait, ou convention établie ailleurs) : que deviennent les autres ?"""
    if partant.groupe is None:
        return
    _prevenir_groupe(membres, f"{partant.etudiant.nom_complet} a quitté le groupe de stage")
    _avancer_groupe(membres, acteur)
    envoyees = [m for m in membres if m.statut == StatutDemande.DEPOSEE]
    if envoyees and len(envoyees) < taille_groupe().minimum:  # pas encore acceptée : le minimum vaut toujours
        _annuler(envoyees, MOTIF_GROUPE_INCOMPLET, acteur)
        notifier(_contacts(partant.entreprise), f"Demande de stage annulée : {_noms(envoyees)}",
                 MOTIF_GROUPE_INCOMPLET, lien_gestion(envoyees[0]), icone="no-symbol")


@transaction.atomic
def retirer_demande(demande, etudiant):
    demande, membres = _charger_groupe(demande)
    if demande.etudiant_id != etudiant.pk:
        raise PermissionDenied
    if demande.statut not in (StatutDemande.A_CONFIRMER, StatutDemande.DEPOSEE, StatutDemande.VALIDEE):
        raise ValidationError(_("Une demande dont la convention est établie ne peut plus être retirée."))
    connue_de_l_entreprise = demande.statut != StatutDemande.A_CONFIRMER
    demande.statut = StatutDemande.ANNULEE
    demande.motif_refus = "Retirée par l'étudiant."
    demande.save(update_fields=["statut", "motif_refus"])
    journaliser(etudiant, "DEMANDE_STAGE_RETIREE", demande.cible_audit, str(demande.entreprise))
    if connue_de_l_entreprise:
        notifier(_contacts(demande.entreprise), f"Demande de stage retirée : {etudiant.nom_complet}",
                 demande.sujet_stage, lien_gestion(demande), icone="no-symbol")
    _apres_depart(demande, membres, etudiant)
    return demande


@transaction.atomic
def decider_demande(demande, acteur, accepter, motif=""):
    """La réponse de l'entreprise vaut pour tout le groupe."""
    demande, membres = _charger_groupe(demande)
    _verifier_pour_entreprise(acteur, demande.entreprise)
    if demande.statut != StatutDemande.DEPOSEE:
        raise ValidationError(_("Cette demande a déjà reçu une réponse."))
    motif = (motif or "").strip()
    if not accepter and not motif:
        raise ValidationError(_("Indiquez le motif du refus : il est communiqué à l'étudiant."))
    concernees = [m for m in membres if m.statut == StatutDemande.DEPOSEE]
    for d in concernees:
        d.date_decision, d.decide_par = timezone.now(), acteur
        d.statut, d.motif_refus = (StatutDemande.VALIDEE, "") if accepter else (StatutDemande.REFUSEE, motif)
        d.save(update_fields=["statut", "motif_refus", "date_decision", "decide_par"])
        journaliser(acteur, "DEMANDE_STAGE_ACCEPTEE" if accepter else "DEMANDE_STAGE_REFUSEE", d.cible_audit,
                    f"{d.entreprise}" + ("" if accepter else f" — {motif}"))
        if accepter:
            notifier([d.etudiant], f"Stage accepté par {d.entreprise}",
                     "Le responsable des stages va établir votre convention.", lien_etudiant(d), icone="check-circle")
        else:
            notifier([d.etudiant], f"Demande de stage refusée par {d.entreprise}", motif, lien_etudiant(d),
                     icone="x-circle")

    if accepter:
        offre = demande.offre
        if offre is not None and not offre.cloturee and places_restantes(offre) == 0:
            offre.cloturer()  # all the places are pourvues
        notifier(responsables_stages(), f"Convention à établir : {_noms(concernees)}",
                 f"{demande.entreprise} a accepté le stage « {demande.sujet_stage} ».", lien_gestion(demande),
                 icone="document-duplicate")
    return demande


# ============================================================================
# Convention (patron Constructeur + patron status)
# ============================================================================


@transaction.atomic
def etablir_convention(demande, acteur, encadrant, document_entreprise=None):
    demande = _charger_demande(demande.pk)
    if encadrant is None:
        raise ValidationError(_("Désignez l'encadrant académique du stage."))
    modele = ModeleConvention.ENTREPRISE if demande.entreprise.convention_propre else ModeleConvention.STANDARD
    demande.encadrant = encadrant
    demande.save(update_fields=["encadrant"])
    convention = (ConstructeurConvention().avec_demande(demande)
                  .avec_modele(modele, document=document_entreprise).construire(acteur))
    demande.statut = StatutDemande.CONVENTION_GENEREE
    demande.save(update_fields=["statut"])

    # as sp_accepter_candidature : a internship retenu annule the demandes concurrentes of the same period.
    concurrentes = (DemandeStage.objects.filter(etudiant=demande.etudiant,
                                                statut__in=[StatutDemande.A_CONFIRMER, StatutDemande.DEPOSEE,
                                                            StatutDemande.VALIDEE],
                                                periode_debut__lte=demande.periode_fin,
                                                periode_fin__gte=demande.periode_debut)
                    .exclude(pk=demande.pk).select_related("entreprise"))
    for autre in concurrentes:
        autre, son_groupe = _charger_groupe(autre)
        connue_de_l_entreprise = autre.statut != StatutDemande.A_CONFIRMER
        autre.statut, autre.motif_refus = StatutDemande.ANNULEE, MOTIF_ANNULATION_AUTO
        autre.save(update_fields=["statut", "motif_refus"])
        journaliser(acteur, "DEMANDE_STAGE_ANNULEE", autre.cible_audit, MOTIF_ANNULATION_AUTO)
        if connue_de_l_entreprise:
            notifier(_contacts(autre.entreprise), f"Demande de stage annulée : {autre.etudiant.nom_complet}",
                     MOTIF_ANNULATION_AUTO, lien_gestion(autre), icone="no-symbol")
        _apres_depart(autre, son_groupe, acteur)

    journaliser(acteur, "CONVENTION_ETABLIE", convention.cible_audit,
                f"{convention.reference} — {en_francais(convention.get_modele_display)}")
    notifier(utilisateurs_avec_role("VICE_DOYEN"), f"Convention à signer : {convention.reference}",
             f"Stage de {demande.etudiant.nom_complet} chez {demande.entreprise}.", reverse("stages:a_signer"),
             icone="pencil-square")
    notifier([demande.etudiant], "Votre convention de stage est établie",
             f"Référence {convention.reference}. Elle est transmise au vice-doyen pour signature.",
             lien_etudiant(demande), icone="document-duplicate")
    notifier([encadrant], f"Encadrement du stage de {demande.etudiant.nom_complet}",
             f"{demande.sujet_stage} — {demande.entreprise}, du {demande.periode_debut:%d/%m/%Y} au "
             f"{demande.periode_fin:%d/%m/%Y}.", reverse("stages:stagiaires_encadres"), icone="briefcase")
    return convention


def _charger_convention(pk):
    return ConventionStage.objects.select_for_update().select_related(
        "demande__etudiant", "demande__entreprise", "demande__encadrant", "document").get(pk=pk)


@transaction.atomic
def signer_convention_faculte(convention, acteur):
    """Signature of vice-doyen : EN_ATTENTE → VALIDEE."""
    if not acteur.a_droit("convention.signer"):
        raise PermissionDenied
    convention = _charger_convention(convention.pk)
    convention.valider(acteur)
    convention.save()
    _signer(convention.document, acteur, QUALITE_VICE_DOYEN)
    demande = convention.demande
    journaliser(acteur, "CONVENTION_VALIDEE", convention.cible_audit, convention.reference)
    contacts = _contacts(demande.entreprise)
    notifier([demande.etudiant], "Convention signée par la faculté",
             "Elle doit maintenant être signée par l'entreprise d'accueil.", lien_etudiant(demande),
             icone="pencil-square")
    notifier(contacts or responsables_stages(), f"Convention à signer : {demande.etudiant.nom_complet}",
             f"Référence {convention.reference}, signée par la faculté.", lien_gestion(demande),
             icone="pencil-square")
    return convention


@transaction.atomic
def signer_convention_entreprise(convention, acteur, document_signe=None):
    """Signature of l'company (on the platform, or exemplaire papier saisi by the responsable of internships)."""
    convention = _charger_convention(convention.pk)
    demande = convention.demande
    _verifier_pour_entreprise(acteur, demande.entreprise)
    if not contact_de(acteur, demande.entreprise) and document_signe is None:
        raise ValidationError(_("Joignez le scan de l'exemplaire signé par l'entreprise."))
    convention.signer(acteur, document_signe)
    convention.save()
    _signer(convention.document, acteur, _qualite_entreprise(acteur, demande.entreprise))
    journaliser(acteur, "CONVENTION_SIGNEE", convention.cible_audit, convention.reference)
    notifier([demande.etudiant], "Convention signée : votre stage peut commencer",
             f"Stage du {demande.periode_debut:%d/%m/%Y} au {demande.periode_fin:%d/%m/%Y} chez {demande.entreprise}.",
             lien_etudiant(demande), icone="check-badge")
    notifier([u for u in [demande.encadrant] if u] + responsables_stages(),
             f"Convention signée : {demande.etudiant.nom_complet}", convention.reference, lien_gestion(demande),
             icone="check-badge")
    return convention


@transaction.atomic
def resilier_convention(convention, acteur, motif):
    if not acteur.a_droit("stage.gerer"):
        raise PermissionDenied
    convention = _charger_convention(convention.pk)
    convention.resilier(acteur, motif)
    convention.save()
    demande = convention.demande
    demande.statut, demande.motif_refus = StatutDemande.ANNULEE, f"Convention résiliée : {convention.motif_resiliation}"
    demande.save(update_fields=["statut", "motif_refus"])
    journaliser(acteur, "CONVENTION_RESILIEE", convention.cible_audit, convention.motif_resiliation)
    for destinataires, lien in (([demande.etudiant], lien_etudiant(demande)),
                                ([*([demande.encadrant] if demande.encadrant else []), *_contacts(demande.entreprise)],
                                 lien_gestion(demande))):
        notifier(destinataires, f"Convention résiliée : {convention.reference}", convention.motif_resiliation, lien,
                 icone="no-symbol")
    return convention


# ============================================================================
# report and évaluation
# ============================================================================


def _verifier_convention_signee(demande):
    convention = demande.get_convention()
    if convention is None or convention.etat != EtatConvention.SIGNEE:
        raise ValidationError(_("Disponible une fois la convention signée par les deux parties."))
    return convention


@transaction.atomic
def deposer_rapport(demande, document, etudiant):
    demande = _charger_demande(demande.pk)
    if demande.etudiant_id != etudiant.pk:
        raise PermissionDenied
    _verifier_convention_signee(demande)
    if demande.get_attestation() is not None:
        raise ValidationError(_("Le stage est attesté : le rapport ne peut plus être remplacé."))
    rapport = demande.get_rapport()
    if rapport is not None and rapport.valide:
        raise ValidationError(_("Votre rapport est déjà validé par l'encadrant."))
    if rapport is None:
        rapport = RapportStage(demande=demande)
    rapport.document, rapport.date_depot, rapport.valide, rapport.remarque = document, timezone.now(), False, ""
    rapport.save()
    journaliser(etudiant, "RAPPORT_STAGE_DEPOSE", demande.cible_audit, document.nom)
    if demande.encadrant:
        notifier([demande.encadrant], f"Rapport de stage à valider : {etudiant.nom_complet}", demande.sujet_stage,
                 reverse("stages:stagiaires_encadres"), icone="document-text")
    return rapport


@transaction.atomic
def statuer_rapport(rapport, enseignant, valider, remarque=""):
    rapport = RapportStage.objects.select_for_update().select_related("demande__etudiant").get(pk=rapport.pk)
    demande = rapport.demande
    if demande.encadrant_id != enseignant.pk:
        raise PermissionDenied
    if rapport.valide:
        raise ValidationError(_("Ce rapport est déjà validé."))
    remarque = (remarque or "").strip()
    if valider:
        rapport.valide, rapport.remarque = True, ""
        rapport.date_validation, rapport.valide_par = timezone.now(), enseignant
    else:
        if not remarque:
            raise ValidationError(_("Précisez les corrections attendues."))
        rapport.remarque = remarque[:1000]
    rapport.save()
    journaliser(enseignant, "RAPPORT_STAGE_VALIDE" if valider else "RAPPORT_STAGE_A_CORRIGER",
                demande.cible_audit, remarque)
    if valider:
        notifier([demande.etudiant], "Rapport de stage validé par votre encadrant", demande.sujet_stage,
                 lien_etudiant(demande), icone="check-circle")
        notifier(responsables_stages(), f"Attestation à établir : {demande.etudiant.nom_complet}",
                 "Le rapport de stage est validé par l'encadrant.", lien_gestion(demande), icone="document-check")
    else:
        notifier([demande.etudiant], "Corrections demandées sur votre rapport de stage", remarque,
                 lien_etudiant(demande), icone="pencil-square")
    return rapport


@transaction.atomic
def evaluer_stagiaire(demande, acteur, note, appreciation):
    demande = _charger_demande(demande.pk)
    _verifier_pour_entreprise(acteur, demande.entreprise)
    _verifier_convention_signee(demande)
    if demande.get_attestation() is not None:
        raise ValidationError(_("L'attestation est établie : l'évaluation ne peut plus être modifiée."))
    evaluation, creee = EvaluationStagiaire.objects.update_or_create(
        demande=demande, defaults={"note": note, "appreciation": appreciation.strip(), "redigee_par": acteur,
                                   "date": timezone.localdate()})
    journaliser(acteur, "STAGIAIRE_EVALUE", demande.cible_audit, f"{note}/20")
    notifier(responsables_stages(), f"Stagiaire évalué : {demande.etudiant.nom_complet}",
             f"{demande.entreprise} — {note}/20.", lien_gestion(demande), icone="clipboard-document-check")
    return evaluation


# ============================================================================
# Attestation : company → vice-doyen → doyen
# ============================================================================


@transaction.atomic
def etablir_attestation(demande, acteur, document_entreprise=None):
    if not acteur.a_droit("stage.gerer"):
        raise PermissionDenied
    demande = _charger_demande(demande.pk)
    _verifier_convention_signee(demande)
    if demande.get_attestation() is not None:
        raise ValidationError(_("L'attestation de ce stage est déjà établie."))
    rapport = demande.get_rapport()
    if rapport is None or not rapport.valide:
        raise ValidationError(_("Le rapport de stage doit d'abord être validé par l'encadrant."))
    evaluation = demande.get_evaluation()
    propre = demande.entreprise.convention_propre
    if propre and document_entreprise is None:
        raise ValidationError(_("Joignez l'attestation délivrée par %(entreprise)s.") % {"entreprise": demande.entreprise})

    attestation = AttestationStage(
        demande=demande, reference=prochaine_reference("FSEI/AT", AttestationStage), date_fin=demande.periode_fin,
        mention=mention_pour(evaluation.note) if evaluation else "", etablie_par=acteur,
        delivree_par_entreprise=propre,
    )
    if propre:
        attestation.document = document_entreprise
        attestation.statut = StatutAttestation.SIGNEE
        attestation.date_signature_finale = timezone.now()
    else:
        attestation.document = GenerateurAttestation().generer(attestation, acteur)
    attestation.save()
    journaliser(acteur, "ATTESTATION_ETABLIE", attestation.cible_audit, attestation.reference)
    if propre:
        _cloturer_stage(demande, acteur)
    else:
        notifier(_contacts(demande.entreprise) or responsables_stages(),
                 f"Attestation à signer : {demande.etudiant.nom_complet}", attestation.reference,
                 lien_gestion(demande), icone="pencil-square")
    return attestation


def _charger_attestation(pk):
    return AttestationStage.objects.select_for_update().select_related(
        "demande__etudiant", "demande__entreprise", "demande__encadrant", "document").get(pk=pk)


def _verifier_statut(attestation, attendu):
    if attestation.statut != attendu:
        raise ValidationError(_("Cette attestation est « %(statut)s ».") % {"statut": attestation.get_statut_display().lower()})


@transaction.atomic
def signer_attestation_entreprise(attestation, acteur, document_signe=None):
    attestation = _charger_attestation(attestation.pk)
    demande = attestation.demande
    _verifier_pour_entreprise(acteur, demande.entreprise)
    _verifier_statut(attestation, StatutAttestation.EN_ATTENTE_ENTREPRISE)
    if not contact_de(acteur, demande.entreprise) and document_signe is None:
        raise ValidationError(_("Joignez le scan de l'attestation signée par l'entreprise."))
    attestation.statut = StatutAttestation.EN_ATTENTE_VICE_DOYEN
    attestation.save(update_fields=["statut"])
    _signer(attestation.document, acteur, _qualite_entreprise(acteur, demande.entreprise))
    journaliser(acteur, "ATTESTATION_SIGNEE_ENTREPRISE", attestation.cible_audit, attestation.reference)
    notifier(utilisateurs_avec_role("VICE_DOYEN"), f"Attestation à viser : {demande.etudiant.nom_complet}",
             attestation.reference, reverse("stages:a_signer"), icone="pencil-square")
    return attestation


@transaction.atomic
def viser_attestation(attestation, acteur):
    if not acteur.a_droit("convention.signer"):
        raise PermissionDenied
    attestation = _charger_attestation(attestation.pk)
    _verifier_statut(attestation, StatutAttestation.EN_ATTENTE_VICE_DOYEN)
    attestation.statut = StatutAttestation.EN_ATTENTE_DOYEN
    attestation.save(update_fields=["statut"])
    _signer(attestation.document, acteur, QUALITE_VICE_DOYEN)
    journaliser(acteur, "ATTESTATION_VISEE", attestation.cible_audit, attestation.reference)
    notifier(utilisateurs_avec_role("DOYEN"), f"Attestation à signer : {attestation.demande.etudiant.nom_complet}",
             attestation.reference, reverse("stages:a_signer"), icone="pencil-square")
    return attestation


@transaction.atomic
def signer_attestation_doyen(attestation, acteur):
    if not acteur.a_droit("attestation.signer"):
        raise PermissionDenied
    attestation = _charger_attestation(attestation.pk)
    _verifier_statut(attestation, StatutAttestation.EN_ATTENTE_DOYEN)
    attestation.statut, attestation.date_signature_finale = StatutAttestation.SIGNEE, timezone.now()
    attestation.save(update_fields=["statut", "date_signature_finale"])
    _signer(attestation.document, acteur, QUALITE_DOYEN)
    journaliser(acteur, "ATTESTATION_SIGNEE", attestation.cible_audit, attestation.reference)
    _cloturer_stage(attestation.demande, acteur)
    return attestation


def _cloturer_stage(demande, acteur):
    demande.statut = StatutDemande.TERMINEE
    demande.save(update_fields=["statut"])
    message = "Téléchargez-la depuis votre espace stage."
    if demande.est_indemnisable and demande.get_indemnisation() is None:
        message += " Pensez à déposer votre dossier d'indemnisation (RIB et attestation de présence)."
    notifier([demande.etudiant], "Attestation de stage délivrée", message, lien_etudiant(demande),
             icone="document-check")
    notifier(responsables_stages(), f"Stage clôturé : {demande.etudiant.nom_complet}",
             f"Attestation délivrée — {demande.entreprise}.", lien_gestion(demande), icone="document-check")


# ============================================================================
# Pièces justificatives and indemnisation (L3, M2)
# ============================================================================


def _verifier_indemnisable(demande):
    if not demande.est_indemnisable:
        raise ValidationError(_("L'indemnisation concerne les étudiants de L3 et de M2."))
    _verifier_convention_signee(demande)


@transaction.atomic
def deposer_piece(demande, type_piece, document, etudiant):
    demande = _charger_demande(demande.pk)
    if demande.etudiant_id != etudiant.pk:
        raise PermissionDenied
    _verifier_indemnisable(demande)
    dossier = demande.get_indemnisation()
    if dossier is not None and dossier.statut not in (StatutIndemnisation.DEPOSE, StatutIndemnisation.REJETE):
        raise ValidationError(_("Votre dossier est à la comptabilité : les pièces ne peuvent plus être modifiées."))
    if demande.pieces.filter(type=type_piece, valide=True).exists() and type_piece != TypePiece.AUTRE:
        raise ValidationError(_("Cette pièce a déjà été contrôlée et acceptée."))
    piece = PieceJustificative.objects.create(demande=demande, type=type_piece, document=document)
    journaliser(etudiant, "PIECE_DEPOSEE", demande.cible_audit, en_francais(piece.get_type_display))
    return piece


@transaction.atomic
def controler_piece(piece, acteur, valide, remarque=""):
    if not acteur.a_droit("stage.gerer"):
        raise PermissionDenied
    piece = PieceJustificative.objects.select_for_update().select_related("demande__etudiant").get(pk=piece.pk)
    remarque = (remarque or "").strip()
    if not valide and not remarque:
        raise ValidationError(_("Indiquez pourquoi la pièce est refusée."))
    piece.valide, piece.remarque, piece.controlee_par = valide, ("" if valide else remarque[:500]), acteur
    piece.save(update_fields=["valide", "remarque", "controlee_par"])
    journaliser(acteur, "PIECE_CONTROLEE", piece.demande.cible_audit,
                f"{en_francais(piece.get_type_display)} : {'acceptée' if valide else 'refusée — ' + remarque}")
    if not valide:
        notifier([piece.demande.etudiant], f"Pièce refusée : {en_francais(piece.get_type_display)}", remarque,
                 lien_etudiant(piece.demande), icone="x-circle")
    return piece


@transaction.atomic
def deposer_indemnisation(demande, etudiant):
    demande = _charger_demande(demande.pk)
    if demande.etudiant_id != etudiant.pk:
        raise PermissionDenied
    _verifier_indemnisable(demande)
    deposees = set(demande.pieces.exclude(remarque__gt="", valide=False).values_list("type", flat=True))
    manquantes = [TypePiece(t).label for t in PIECES_REQUISES if t not in deposees]
    if manquantes:
        raise ValidationError(_("Pièces à joindre d'abord : %(liste)s.") % {"liste": ', '.join(str(m) for m in manquantes)})
    dossier = demande.get_indemnisation()
    if dossier is None:
        dossier = DossierIndemnisation.objects.create(demande=demande)
    elif dossier.statut == StatutIndemnisation.REJETE:
        dossier.statut, dossier.motif_rejet, dossier.date_depot = StatutIndemnisation.DEPOSE, "", timezone.now()
        dossier.save(update_fields=["statut", "motif_rejet", "date_depot"])
    else:
        raise ValidationError(_("Votre dossier d'indemnisation est déjà déposé."))
    journaliser(etudiant, "INDEMNISATION_DEPOSEE", dossier.cible_audit, str(demande.entreprise))
    notifier(responsables_stages(), f"Dossier d'indemnisation à vérifier : {etudiant.nom_complet}",
             "Contrôlez les pièces puis transmettez le dossier à la comptabilité.", lien_gestion(demande),
             icone="banknotes")
    return dossier


def _charger_dossier(pk):
    return DossierIndemnisation.objects.select_for_update().select_related("demande__etudiant__filiere").get(pk=pk)


@transaction.atomic
def transmettre_indemnisation(dossier, acteur):
    if not acteur.a_droit("stage.gerer"):
        raise PermissionDenied
    dossier = _charger_dossier(dossier.pk)
    if dossier.statut != StatutIndemnisation.DEPOSE:
        raise ValidationError(_("Seul un dossier déposé peut être transmis."))
    if not dossier.verifier_pieces():
        manquantes = ", ".join(str(TypePiece(t).label) for t in dossier.pieces_manquantes())
        raise ValidationError(_("Pièces non contrôlées ou manquantes : %(manquantes)s.") % {"manquantes": manquantes})
    dossier.statut = StatutIndemnisation.PIECES_VERIFIEES
    dossier.date_transmission, dossier.transmis_par = timezone.now(), acteur
    dossier.montant = montant_propose(dossier.demande)
    dossier.save(update_fields=["statut", "date_transmission", "transmis_par", "montant"])
    journaliser(acteur, "INDEMNISATION_TRANSMISE", dossier.cible_audit, f"{dossier.montant} DA proposés")
    notifier(utilisateurs_avec_role("AGENT_COMPTABILITE"),
             f"Indemnisation à traiter : {dossier.demande.etudiant.nom_complet}",
             f"Montant proposé : {dossier.montant} DA ({dossier.demande.duree_jours} jours).",
             reverse("stages:indemnisations"), icone="banknotes")
    notifier([dossier.demande.etudiant], "Dossier d'indemnisation transmis à la comptabilité", "",
             lien_etudiant(dossier.demande), icone="banknotes")
    return dossier


def _agent(acteur):
    profil = acteur.profil
    return profil if isinstance(profil, AgentAdministratif) else None


@transaction.atomic
def valider_indemnisation(dossier, acteur, montant):
    if not acteur.a_droit("indemnisation.traiter"):
        raise PermissionDenied
    dossier = _charger_dossier(dossier.pk)
    if dossier.statut != StatutIndemnisation.PIECES_VERIFIEES:
        raise ValidationError(_("Seul un dossier transmis par le responsable des stages peut être validé."))
    if montant is None or montant < 0:
        raise ValidationError(_("Indiquez le montant à verser."))
    dossier.statut, dossier.montant = StatutIndemnisation.VALIDE, montant
    dossier.agent, dossier.date_validation = _agent(acteur), timezone.now()
    dossier.save(update_fields=["statut", "montant", "agent", "date_validation"])
    journaliser(acteur, "INDEMNISATION_VALIDEE", dossier.cible_audit, f"{montant} DA")
    notifier([dossier.demande.etudiant], "Indemnisation de stage validée",
             f"Montant : {montant} DA. Le virement est en cours de mise en paiement.",
             lien_etudiant(dossier.demande), icone="banknotes")
    return dossier


@transaction.atomic
def payer_indemnisation(dossier, acteur, reference):
    if not acteur.a_droit("indemnisation.traiter"):
        raise PermissionDenied
    dossier = _charger_dossier(dossier.pk)
    if dossier.statut != StatutIndemnisation.VALIDE:
        raise ValidationError(_("Validez d'abord le dossier."))
    reference = (reference or "").strip()
    if not reference:
        raise ValidationError(_("Indiquez la référence du virement."))
    dossier.statut, dossier.date_paiement, dossier.reference_paiement = StatutIndemnisation.PAYE, timezone.now(), reference[:50]
    dossier.agent = dossier.agent or _agent(acteur)
    dossier.save(update_fields=["statut", "date_paiement", "reference_paiement", "agent"])
    journaliser(acteur, "INDEMNISATION_PAYEE", dossier.cible_audit, f"{dossier.montant} DA — {reference}")
    notifier([dossier.demande.etudiant], "Indemnisation de stage versée",
             f"{dossier.montant} DA — virement {reference}.", lien_etudiant(dossier.demande), icone="banknotes")
    return dossier


@transaction.atomic
def rejeter_indemnisation(dossier, acteur, motif):
    dossier = _charger_dossier(dossier.pk)
    autorise = {
        StatutIndemnisation.DEPOSE: acteur.a_droit("stage.gerer"),
        StatutIndemnisation.PIECES_VERIFIEES: acteur.a_droit("indemnisation.traiter"),
        StatutIndemnisation.VALIDE: acteur.a_droit("indemnisation.traiter"),
    }
    if not autorise.get(dossier.statut, False):
        raise PermissionDenied
    motif = (motif or "").strip()
    if not motif:
        raise ValidationError(_("Précisez ce que l'étudiant doit compléter."))
    dossier.statut, dossier.motif_rejet = StatutIndemnisation.REJETE, motif[:1000]
    dossier.save(update_fields=["statut", "motif_rejet"])
    journaliser(acteur, "INDEMNISATION_REJETEE", dossier.cible_audit, motif)
    notifier([dossier.demande.etudiant], "Dossier d'indemnisation à compléter", motif,
             lien_etudiant(dossier.demande), icone="exclamation-triangle")
    return dossier


# ============================================================================
# Lecture
# ============================================================================


def etapes(demande):
    """Frise of internship : [(libellé, status)] where status ∈ makes / current / a_venir / echec."""
    convention = demande.get_convention()
    rapport = demande.get_rapport()
    attestation = demande.get_attestation()
    refus = demande.statut in (StatutDemande.REFUSEE, StatutDemande.ANNULEE)
    envoyee = demande.statut != StatutDemande.A_CONFIRMER and demande.motif_refus not in MOTIFS_JAMAIS_ENVOYEE
    sans_reponse = demande.statut == StatutDemande.DEPOSEE or (
        demande.statut == StatutDemande.ANNULEE and not demande.date_decision and not convention)
    accord_du_groupe = [(gettext_noop("Accord du groupe"), "fait" if envoyee else "echec" if refus else "a_venir")]
    liste = [
        *(accord_du_groupe if demande.groupe else []),
        (gettext_noop("Demande déposée"), "fait" if envoyee else "a_venir"),
        (gettext_noop("Accord de l'entreprise"), "echec" if demande.statut == StatutDemande.REFUSEE
         else "a_venir" if sans_reponse or not envoyee else "fait"),
        (gettext_noop("Convention établie"), "fait" if convention else "a_venir"),
        (gettext_noop("Signée par la faculté"), "fait" if convention and convention.date_validation else "a_venir"),
        (gettext_noop("Signée par l'entreprise"), "fait" if convention and convention.date_signature else "a_venir"),
        (gettext_noop("Rapport validé"), "fait" if rapport and rapport.valide else "a_venir"),
        (gettext_noop("Attestation délivrée"), "fait" if attestation and attestation.est_delivree else "a_venir"),
    ]
    if convention and convention.etat == EtatConvention.RESILIEE:
        liste.append((gettext_noop("Convention résiliée"), "echec"))
    if not refus:  # first étape no faite = étape courante
        for i, (libelle, etat) in enumerate(liste):
            if etat == "a_venir":
                liste[i] = (libelle, "courant")
                break
    return liste


def stages_de(etudiant):
    return (DemandeStage.objects.filter(etudiant=etudiant)
            .select_related("entreprise", "offre", "encadrant", "convention", "attestation"))


def offres_ouvertes():
    return OffreStage.objects.ouvertes().select_related("entreprise")
