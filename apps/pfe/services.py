"""
Couche service of circuit PFE (unité of travail = transaction.atomic).

each function applique a règle métier complète : contrôles, changements
d'status, log d'audit and notifications. the vues not font qu'appeler these
functions and display the Result ; a violation of règle lève
ValidationError with a message destiné à l'user.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.accounts.rbac import utilisateurs_avec_droit
from apps.core.audit import journaliser
from apps.core.textes import en_francais
from apps.notifications.services import notifier

from .models import (
    STATUTS_ACTIFS,
    TAILLES_PAR_DEFAUT,
    Affectation,
    AvisIncubateur,
    Binome,
    Candidature,
    CandidatureStartup,
    ChoixEncadrant,
    DecisionAvis,
    InvitationBinome,
    MembreBinome,
    OrigineSujet,
    QuotaFiliere,
    StatutCandidature,
    StatutInvitation,
    StatutSujet,
    SujetPFE,
    TailleGroupe,
    TypeCandidature,
    TypeGroupe,
    TypeSujet,
)
from .evenements import publier_confirmation
from .specifications import SpecCapaciteDisponible, SpecChargeEncadrant

MOTIF_ANNULATION_AUTO = "Annulée automatiquement : une autre candidature du groupe a été acceptée."
MOTIF_SUJET_COMPLET = "Le sujet a atteint sa capacité : il n'a plus de place disponible."


def _lien_candidature_etudiant(c):
    return reverse("pfe:candidature", args=[c.pk])


def _lien_candidature_enseignant(c):
    return reverse("pfe:decision", args=[c.pk])


# ============================================================================
# Taille des groupes (doyen, vice-doyen)
# ============================================================================


def tailles_groupes():
    """{type: TailleGroupe} pour les trois types, dans l'ordre d'affichage."""
    return {t: TailleGroupe.pour(t) for t in TypeGroupe}


def empreinte_tailles(tailles):
    """Résumé des valeurs affichées : il change si quelqu'un d'autre les a modifiées entre-temps."""
    return ",".join(f"{t.minimum}-{t.maximum}" for t in tailles.values())


@transaction.atomic
def fixer_tailles(nouvelles, acteur, empreinte=None):
    """`nouvelles` : {type: (minimum, maximum)}. Renvoie les types modifiés. Les groupes déjà formés ne changent pas."""
    for t, (minimum, maximum) in TAILLES_PAR_DEFAUT.items():
        TailleGroupe.objects.get_or_create(type=t, defaults={"minimum": minimum, "maximum": maximum})
    actuelles = {t.type: t for t in TailleGroupe.objects.select_for_update().order_by("pk")}
    actuelles = {t: actuelles[t] for t in TypeGroupe}
    if empreinte is not None and empreinte != empreinte_tailles(actuelles):
        raise ValidationError(_("Une autre personne vient de modifier ces nombres : vérifiez les valeurs actuelles, "
                                "puis enregistrez à nouveau."))
    changees = []
    for t, (minimum, maximum) in nouvelles.items():
        taille = actuelles[TypeGroupe(t)]
        if (taille.minimum, taille.maximum) == (minimum, maximum):
            continue
        ancienne = taille.intervalle
        taille.minimum, taille.maximum = minimum, maximum
        taille.modifiee_par, taille.date_modification = acteur, timezone.now()
        taille.full_clean()
        taille.save()
        journaliser(acteur, "TAILLE_GROUPE_MODIFIEE", f"TailleGroupe#{taille.pk}",
                    f"{en_francais(taille.get_type_display)} : {ancienne} → {taille.intervalle} étudiant(s)")
        changees.append(taille)
    return changees


# ============================================================================
# Binômes
# ============================================================================


def binome_de(etudiant, campagne):
    membre = MembreBinome.objects.filter(etudiant=etudiant, campagne=campagne).select_related("binome").first()
    return membre.binome if membre else None


def binome_annee(etudiant, annee_universitaire):
    """
    Binôme of l'student for l'year, which that soit the parcours : a student
    makes SOIT a PFE classique, SOIT a PFE Startup (a seule affectation by an).
    """
    membre = (MembreBinome.objects.filter(etudiant=etudiant, campagne__annee_universitaire=annee_universitaire)
              .select_related("binome__campagne").first())
    return membre.binome if membre else None


def membres_engages(annee_universitaire):
    """
    Membres qui ne peuvent plus rejoindre un autre groupe cette année : ils sont plusieurs, ou leur groupe a déjà
    un vœu, une candidature ou un sujet. Un étudiant seul dans un groupe vide reste donc libre.
    """
    autres = MembreBinome.objects.filter(binome=OuterRef("binome")).exclude(pk=OuterRef("pk"))
    candidatures = Candidature.objects.filter(binome=OuterRef("binome")).exclude(statut=StatutCandidature.ANNULEE)
    affectations = Affectation.objects.filter(binome=OuterRef("binome"))
    return MembreBinome.objects.filter(campagne__annee_universitaire=annee_universitaire).filter(
        Exists(autres) | Exists(candidatures) | Exists(affectations))


def est_engage(etudiant, annee_universitaire):
    return membres_engages(annee_universitaire).filter(etudiant=etudiant).exists()


def _verifier_sans_binome_cette_annee(etudiant, campagne, vous=True):
    existant = binome_annee(etudiant, campagne.annee_universitaire)
    if existant is not None:
        parcours = existant.campagne.get_type_display()
        if vous:
            constat = _("Vous faites déjà partie d'un groupe cette année (%(parcours)s).") % {"parcours": parcours}
        else:
            constat = _("%(nom)s fait déjà partie d'un groupe cette année (%(parcours)s).") % {
                "nom": etudiant.nom_complet, "parcours": parcours}
        regle = _("Un étudiant ne suit qu'un seul parcours PFE par année universitaire.")
        raise ValidationError(f"{constat} {regle}")


def _verifier_campagne_ouverte(campagne):
    if not campagne.est_ouverte():
        raise ValidationError(_("La campagne « %(campagne)s » n'est pas ouverte (du %(date_ouverture)s au %(date_cloture)s).") % {"campagne": campagne, "date_ouverture": f"{campagne.date_ouverture:%d/%m/%Y}", "date_cloture": f"{campagne.date_cloture:%d/%m/%Y}"})


def _verifier_composition_modifiable(binome):
    if binome.affectations.exists():
        raise ValidationError(_("Le groupe a déjà un sujet affecté : sa composition ne peut plus changer."))
    if binome.a_des_candidatures_en_cours():
        raise ValidationError(_("Retirez d'abord les candidatures en cours : la composition du groupe est verrouillée "
                                 "tant qu'une candidature est examinée."))
    if (binome.campagne.type == TypeSujet.CLASSIQUE and not binome.campagne.est_ouverte()
            and binome.candidatures.filter(statut__in=STATUTS_ACTIFS).exists()):
        raise ValidationError(_("La campagne est clôturée : la composition du groupe est figée jusqu'à l'affectation."))


def composition_verrouillee(binome):
    """message expliquant pourquoi the composition not can more changer, or string empty."""
    try:
        _verifier_composition_modifiable(binome)
    except ValidationError as e:
        return e.messages[0]
    return ""


@transaction.atomic
def creer_binome(etudiant, campagne):
    _verifier_campagne_ouverte(campagne)
    _verifier_sans_binome_cette_annee(etudiant, campagne)
    binome = Binome.objects.create(campagne=campagne)
    MembreBinome.objects.create(binome=binome, etudiant=etudiant, campagne=campagne)
    journaliser(etudiant, "BINOME_CREE", f"Binome#{binome.pk}", en_francais(campagne.__str__))
    return binome


@transaction.atomic
def inviter(binome, invite_par, invite):
    binome = Binome.objects.select_for_update().get(pk=binome.pk)
    _verifier_campagne_ouverte(binome.campagne)
    _verifier_composition_modifiable(binome)
    if binome.est_complet:
        raise ValidationError(_("Le groupe est déjà complet."))
    if binome.places_libres < 1:
        raise ValidationError(_("Toutes les places sont déjà proposées : attendez une réponse ou annulez une invitation."))
    if binome.invitations.filter(invite=invite, statut=StatutInvitation.EN_ATTENTE).exists():
        raise ValidationError(_("%(nom)s a déjà reçu votre invitation.") % {"nom": invite.nom_complet})
    if invite.pk == invite_par.pk:
        raise ValidationError(_("Vous ne pouvez pas vous inviter vous-même."))
    if invite.filiere_id != invite_par.filiere_id:
        raise ValidationError(_("Tous les membres d'un groupe doivent être de la même filière."))
    if est_engage(invite, binome.campagne.annee_universitaire):
        _verifier_sans_binome_cette_annee(invite, binome.campagne, vous=False)
    invitation = InvitationBinome.objects.create(binome=binome, invite=invite, invite_par=invite_par)
    journaliser(invite_par, "INVITATION_ENVOYEE", f"Binome#{binome.pk}", invite.email)
    notifier([invite], f"{invite_par.nom_complet} vous invite à former un groupe",
             f"Campagne : {en_francais(binome.campagne.__str__)}. Acceptez ou refusez l'invitation depuis la page « Mon groupe ».",
             reverse("pfe:binome"), icone="user-group")
    return invitation


@transaction.atomic
def repondre_invitation(invitation, etudiant, accepter):
    annee = invitation.binome.campagne.annee_universitaire
    actuel = binome_annee(etudiant, annee)
    # Les groupes d'abord, toujours dans le même ordre : deux étudiants peuvent s'inviter l'un l'autre
    groupes = {b.pk: b for b in Binome.objects.select_for_update().order_by("pk").filter(
        pk__in=[invitation.binome_id, *([actuel.pk] if actuel else [])])}
    invitation = InvitationBinome.objects.select_for_update().filter(pk=invitation.pk).first()
    if invitation is None or invitation.invite_id != etudiant.pk or invitation.statut != StatutInvitation.EN_ATTENTE:
        raise ValidationError(_("Cette invitation n'est plus valable."))
    binome = groupes[invitation.binome_id]
    if not accepter:
        invitation.statut = StatutInvitation.REFUSEE
        invitation.save(update_fields=["statut"])
        journaliser(etudiant, "INVITATION_REFUSEE", f"Binome#{binome.pk}")
        notifier([invitation.invite_par], f"{etudiant.nom_complet} a décliné votre invitation",
                 "Vous pouvez inviter un autre camarade ou travailler seul.", reverse("pfe:binome"), icone="user-group")
        return None
    _verifier_campagne_ouverte(binome.campagne)
    actuel = binome_annee(etudiant, annee)
    if actuel and (actuel.pk not in groupes or est_engage(etudiant, annee)):
        raise ValidationError(_("Quittez d'abord votre groupe actuel pour accepter cette invitation."))
    _verifier_composition_modifiable(binome)
    if binome.est_complet:
        raise ValidationError(_("Ce groupe est déjà complet."))
    if actuel:  # il y était seul, sans vœu ni candidature
        journaliser(etudiant, "BINOME_QUITTE", f"Binome#{actuel.pk}")
        actuel.delete()
    anciens = binome.etudiants
    MembreBinome.objects.create(binome=binome, etudiant=etudiant, campagne=binome.campagne)
    invitation.statut = StatutInvitation.ACCEPTEE
    invitation.save(update_fields=["statut"])
    InvitationBinome.objects.filter(  # the others invitations reçues for l'year deviennent caduques
        invite=etudiant, binome__campagne__annee_universitaire=binome.campagne.annee_universitaire,
        statut=StatutInvitation.EN_ATTENTE,
    ).update(statut=StatutInvitation.ANNULEE)
    journaliser(etudiant, "INVITATION_ACCEPTEE", f"Binome#{binome.pk}")
    notifier(anciens, f"{etudiant.nom_complet} a rejoint votre groupe",
             "Vous pouvez maintenant postuler ensemble.", reverse("pfe:binome"), icone="user-group")
    return binome


@transaction.atomic
def annuler_invitation(invitation, etudiant):
    """Tout membre du groupe peut annuler une invitation : son auteur a pu partir."""
    invitation = InvitationBinome.objects.select_for_update().get(pk=invitation.pk)
    est_membre = MembreBinome.objects.filter(binome=invitation.binome_id, etudiant=etudiant).exists()
    if not est_membre or invitation.statut != StatutInvitation.EN_ATTENTE:
        raise ValidationError(_("Cette invitation ne peut plus être annulée."))
    invitation.statut = StatutInvitation.ANNULEE
    invitation.save(update_fields=["statut"])


@transaction.atomic
def quitter_binome(binome, etudiant):
    binome = Binome.objects.select_for_update().get(pk=binome.pk)
    _verifier_composition_modifiable(binome)
    membre = binome.membres.filter(etudiant=etudiant).first()
    if membre is None:
        raise ValidationError(_("Vous ne faites pas partie de ce groupe."))
    minimum, restants = binome.taille.minimum, binome.membres.count() - 1
    if 0 < restants < minimum and binome.voeux().filter(statut__in=STATUTS_ACTIFS).exists():
        raise ValidationError(_("Après votre départ, le groupe serait trop petit (minimum : %(minimum)s). Retirez d'abord "
                                "tous ses vœux, puis quittez-le.") % {"minimum": minimum})
    membre.delete()
    binome.invitations.filter(statut=StatutInvitation.EN_ATTENTE).update(statut=StatutInvitation.ANNULEE)
    journaliser(etudiant, "BINOME_QUITTE", f"Binome#{binome.pk}")
    restants = binome.etudiants
    if restants:
        notifier(restants, f"{etudiant.nom_complet} a quitté le groupe",
                 "Vous pouvez inviter un autre camarade ou continuer seul.", reverse("pfe:binome"), icone="user-group")
    else:
        binome.delete()


# ============================================================================
# Dépôt of applications (students)
# ============================================================================


def _verifier_taille_minimale(binome):
    """Le minimum compte au moment de postuler ; les candidatures déjà déposées restent valables."""
    minimum, membres = binome.taille.minimum, binome.membres.count()
    if membres < minimum:
        raise ValidationError(_("Votre groupe est trop petit : %(membres)s membre(s), minimum %(minimum)s. "
                                "Invitez d'autres étudiants.") % {"membres": membres, "minimum": minimum})


def _verifier_peut_candidater(binome):
    _verifier_campagne_ouverte(binome.campagne)
    if binome.affectations.exists():
        raise ValidationError(_("Votre groupe a déjà un sujet affecté."))
    _verifier_taille_minimale(binome)
    if binome.invitations.filter(statut=StatutInvitation.EN_ATTENTE).exists():
        raise ValidationError(_("Une invitation de groupe est en attente : attendez la réponse ou annulez-la avant de postuler."))


def _deciseurs_incubateur():
    return utilisateurs_avec_droit("incubateur.evaluer")


@transaction.atomic
def postuler(binome, sujet, motivation, acteur):
    binome = Binome.objects.select_for_update().get(pk=binome.pk)
    _verifier_peut_candidater(binome)
    if sujet.campagne_id != binome.campagne_id:
        raise ValidationError(_("Ce sujet n'appartient pas à la campagne de votre groupe."))
    if sujet.filiere_id != binome.filiere.pk:
        raise ValidationError(_("Ce sujet est destiné à une autre filière."))
    if not SpecCapaciteDisponible().est_satisfaite_par(sujet):
        raise ValidationError(SpecCapaciteDisponible.message)
    if binome.candidatures.filter(sujet=sujet, statut__in=[*STATUTS_ACTIFS, StatutCandidature.ACCEPTEE]).exists():
        raise ValidationError(_("Vous avez déjà postulé à ce sujet."))
    candidature = Candidature.objects.create(
        type_candidature=TypeCandidature.POSTULATION, binome=binome, sujet=sujet, motivation=motivation.strip()
    )
    journaliser(acteur, "CANDIDATURE_DEPOSEE", candidature.cible_audit, f"Sujet : {sujet.titre}")
    notifier([sujet.enseignant], f"Nouvelle candidature sur « {sujet.titre} »",
             f"Groupe : {binome.nom}.", _lien_candidature_enseignant(candidature), icone="inbox-arrow-down")
    return candidature


@transaction.atomic
def proposer_idee(binome, donnees, encadrants, acteur, business_plan=None, bmc=None):
    """`encadrants` : 1 à 3 teachers in l'ordre of préférence."""
    binome = Binome.objects.select_for_update().get(pk=binome.pk)
    _verifier_peut_candidater(binome)
    if binome.candidatures.filter(type_candidature=TypeCandidature.IDEE_STARTUP, statut__in=STATUTS_ACTIFS).exists():
        raise ValidationError(_("Votre groupe a déjà une idée Startup en cours d'examen."))
    encadrants = [e for e in encadrants if e is not None]
    if not encadrants:
        raise ValidationError(_("Choisissez au moins un encadrant."))
    if len({e.pk for e in encadrants}) != len(encadrants):
        raise ValidationError(_("Choisissez des encadrants différents."))
    idee = CandidatureStartup.objects.create(
        type_candidature=TypeCandidature.IDEE_STARTUP, binome=binome, encadrant_pressenti=encadrants[0],
        business_plan=business_plan, bmc=bmc, **donnees,
    )
    for rang, enseignant in enumerate(encadrants, start=1):
        ChoixEncadrant.objects.create(candidature=idee, enseignant=enseignant, rang=rang)
    journaliser(acteur, "CANDIDATURE_DEPOSEE", idee.cible_audit,
                f"Idée « {idee.titre_idee} » adressée à {encadrants[0].nom_complet}")
    notifier([encadrants[0]], f"Nouvelle idée Startup : « {idee.titre_idee} »",
             f"Le groupe {binome.nom} vous propose d'encadrer son projet.",
             _lien_candidature_enseignant(idee), icone="rocket-launch")
    notifier(_deciseurs_incubateur(), f"Nouvelle idée Startup à examiner : « {idee.titre_idee} »",
             f"Groupe : {binome.nom}.", reverse("pfe:incubateur_idee", args=[idee.pk]), icone="rocket-launch")
    return idee


@transaction.atomic
def resoumettre(candidature, acteur, donnees=None):
    """after a demande of modifications : puts à day the fiche (or the motivation) and the renvoie."""
    candidature = Candidature.objects.select_for_update().get(pk=candidature.pk)
    if candidature.statut != StatutCandidature.A_MODIFIER:
        raise ValidationError(_("Seule une candidature à modifier peut être soumise à nouveau."))
    cible = candidature.candidaturestartup if candidature.type_candidature == TypeCandidature.IDEE_STARTUP else candidature
    for champ, valeur in (donnees or {}).items():
        setattr(cible, champ, valeur)
    cible.statut = StatutCandidature.DEPOSEE
    cible.motif_decision = ""
    cible.save()
    journaliser(acteur, "CANDIDATURE_RESOUMISE", candidature.cible_audit)
    notifier([cible.decideur()], f"Candidature modifiée : « {cible.titre} »",
             "Le groupe a pris en compte vos remarques.", _lien_candidature_enseignant(cible), icone="pencil-square")
    return cible


@transaction.atomic
def mettre_a_jour_documents(idee, acteur, business_plan=None, bmc=None):
    if idee.statut in (StatutCandidature.ANNULEE, StatutCandidature.REFUSEE):
        raise ValidationError(_("Cette idée n'est plus en cours."))
    champs = []
    if business_plan:
        idee.business_plan = business_plan
        champs.append("business_plan")
    if bmc:
        idee.bmc = bmc
        champs.append("bmc")
    if not champs:
        raise ValidationError(_("Ajoutez au moins un document."))
    idee.save(update_fields=champs)
    journaliser(acteur, "DOCUMENTS_MIS_A_JOUR", idee.cible_audit, ", ".join(champs))
    avis = idee.dernier_avis()
    if avis and avis.decision == DecisionAvis.A_CORRIGER:
        notifier([avis.representant], f"Documents corrigés : « {idee.titre_idee} »",
                 "Le groupe a déposé une nouvelle version de ses documents.",
                 reverse("pfe:incubateur_idee", args=[idee.pk]), icone="document-text")
    return idee


@transaction.atomic
def retirer(candidature, acteur):
    candidature = Candidature.objects.select_for_update().get(pk=candidature.pk)
    if not candidature.est_active:
        raise ValidationError(_("Cette candidature n'est plus en cours."))
    candidature.statut = StatutCandidature.ANNULEE
    candidature.motif_decision = "Retirée par le groupe."
    candidature.date_decision = timezone.now()
    candidature.save(update_fields=["statut", "motif_decision", "date_decision"])
    journaliser(acteur, "CANDIDATURE_RETIREE", candidature.cible_audit)
    notifier([candidature.decideur()], f"Candidature retirée : « {candidature.titre} »",
             f"Le groupe {candidature.binome.nom} a retiré sa candidature.", icone="arrow-uturn-left")


# ============================================================================
# Décisions of teachers
# ============================================================================


def _verifier_decideur(candidature, enseignant):
    if candidature.decideur() is None or candidature.decideur().pk != enseignant.pk:
        raise ValidationError(_("Cette candidature ne vous est pas adressée."))
    if candidature.statut != StatutCandidature.DEPOSEE:
        raise ValidationError(_("Cette candidature n'est pas en attente de décision."))


def _charger(candidature_pk):
    c = Candidature.objects.select_for_update().select_related("binome__campagne", "sujet").get(pk=candidature_pk)
    return c.candidaturestartup if c.type_candidature == TypeCandidature.IDEE_STARTUP else c


@transaction.atomic
def accepter(candidature, enseignant):
    """
    strategy AffectationStartup : crée l'affectation, marque the topic « affecté »
    s'il is complet, annule the others applications of binôme and notifie.
    """
    candidature = _charger(candidature.pk)
    _verifier_decideur(candidature, enseignant)
    binome = Binome.objects.select_for_update().get(pk=candidature.binome_id)
    campagne = binome.campagne
    if binome.affectations.exists():
        raise ValidationError(_("Ce groupe a déjà un sujet affecté."))
    charge = SpecChargeEncadrant(campagne.annee_universitaire)
    if not charge.est_satisfaite_par(enseignant):
        raise ValidationError(charge.message)

    if candidature.type_candidature == TypeCandidature.IDEE_STARTUP:
        # L'idée acceptée devient a topic « affecté » à this binôme.
        sujet = SujetPFE.objects.create(
            titre=candidature.titre_idee,
            description=f"{candidature.description}\n\nObjectifs :\n{candidature.objectifs}",
            technologies=candidature.technologies, type=TypeSujet.STARTUP, origine=OrigineSujet.ETUDIANT,
            capacite_max=1, statut=StatutSujet.PUBLIE, annee_universitaire=campagne.annee_universitaire,
            enseignant=enseignant, filiere=binome.filiere, campagne=campagne,
        )
        candidature.sujet = sujet
    else:
        sujet = SujetPFE.objects.select_for_update().get(pk=candidature.sujet_id)
        if not SpecCapaciteDisponible().est_satisfaite_par(sujet):
            raise ValidationError(SpecCapaciteDisponible.message)

    affectation = Affectation.objects.create(campagne=campagne, binome=binome, sujet=sujet, candidature=candidature)
    candidature.statut = StatutCandidature.ACCEPTEE
    candidature.date_decision = timezone.now()
    candidature.motif_decision = ""
    candidature.save()
    journaliser(enseignant, "CANDIDATURE_ACCEPTEE", candidature.cible_audit, f"Sujet : {sujet.titre}")

    if sujet.affectations.count() >= sujet.capacite_max:
        sujet.statut = StatutSujet.AFFECTE
        sujet.save(update_fields=["statut"])
        _refuser_candidatures_sujet_complet(sujet, enseignant)

    _annuler_autres_candidatures(binome, candidature, enseignant)
    binome.invitations.filter(statut=StatutInvitation.EN_ATTENTE).update(statut=StatutInvitation.ANNULEE)
    notifier(binome.etudiants, f"Candidature acceptée : « {sujet.titre} »",
             f"{enseignant.nom_complet} encadrera votre PFE. Vos autres candidatures ont été annulées.",
             _lien_candidature_etudiant(candidature), icone="check-circle")
    publier_confirmation([affectation])  # ouverture of folder of project
    return candidature


def _annuler_autres_candidatures(binome, acceptee, acteur):
    for autre in binome.candidatures.filter(statut__in=STATUTS_ACTIFS).exclude(pk=acceptee.pk):
        autre.statut = StatutCandidature.ANNULEE
        autre.motif_decision = MOTIF_ANNULATION_AUTO
        autre.date_decision = timezone.now()
        autre.save(update_fields=["statut", "motif_decision", "date_decision"])
        journaliser(acteur, "CANDIDATURE_ANNULEE", autre.cible_audit, MOTIF_ANNULATION_AUTO)
        decideur = autre.decideur()
        notifier([decideur], f"Candidature annulée : « {autre.titre} »",
                 f"Le groupe {binome.nom} a obtenu un autre sujet.", icone="arrow-uturn-left")


def _refuser_candidatures_sujet_complet(sujet, acteur):
    for autre in sujet.candidatures.filter(statut__in=STATUTS_ACTIFS):
        autre.statut = StatutCandidature.REFUSEE
        autre.motif_decision = MOTIF_SUJET_COMPLET
        autre.date_decision = timezone.now()
        autre.save(update_fields=["statut", "motif_decision", "date_decision"])
        journaliser(acteur, "CANDIDATURE_REFUSEE", autre.cible_audit, MOTIF_SUJET_COMPLET)
        notifier(autre.binome.etudiants, f"Sujet complet : « {sujet.titre} »",
                 "Ce sujet n'a plus de place. Vous pouvez postuler à un autre sujet.",
                 _lien_candidature_etudiant(autre), icone="x-circle")


@transaction.atomic
def refuser(candidature, enseignant, motif):
    motif = (motif or "").strip()
    if not motif:
        raise ValidationError(_("Indiquez le motif du refus : il sera communiqué au groupe."))
    candidature = _charger(candidature.pk)
    _verifier_decideur(candidature, enseignant)
    etudiants = candidature.binome.etudiants

    if candidature.type_candidature == TypeCandidature.IDEE_STARTUP:
        suivant = candidature.encadrant_suivant()
        if suivant is not None:
            candidature.encadrant_pressenti = suivant
            candidature.save(update_fields=["encadrant_pressenti"])
            journaliser(enseignant, "CANDIDATURE_TRANSMISE", candidature.cible_audit,
                        f"Refusée par {enseignant.nom_complet} ({motif}) ; transmise à {suivant.nom_complet}")
            notifier(etudiants, f"Idée transmise à {suivant.nom_complet}",
                     f"{enseignant.nom_complet} a décliné l'encadrement : « {motif} ». "
                     f"Votre fiche est transmise à votre choix suivant.",
                     _lien_candidature_etudiant(candidature), icone="arrows-right-left")
            notifier([suivant], f"Nouvelle idée Startup : « {candidature.titre_idee} »",
                     f"Le groupe {candidature.binome.nom} vous propose d'encadrer son projet.",
                     _lien_candidature_enseignant(candidature), icone="rocket-launch")
            return candidature

    candidature.statut = StatutCandidature.REFUSEE
    candidature.motif_decision = motif
    candidature.date_decision = timezone.now()
    candidature.save(update_fields=["statut", "motif_decision", "date_decision"])
    journaliser(enseignant, "CANDIDATURE_REFUSEE", candidature.cible_audit, motif)
    notifier(etudiants, f"Candidature refusée : « {candidature.titre} »", f"Motif : {motif}",
             _lien_candidature_etudiant(candidature), icone="x-circle")
    return candidature


@transaction.atomic
def demander_modification(candidature, enseignant, motif):
    motif = (motif or "").strip()
    if not motif:
        raise ValidationError(_("Précisez les modifications attendues."))
    candidature = _charger(candidature.pk)
    _verifier_decideur(candidature, enseignant)
    candidature.statut = StatutCandidature.A_MODIFIER
    candidature.motif_decision = motif
    candidature.save(update_fields=["statut", "motif_decision"])
    journaliser(enseignant, "MODIFICATION_DEMANDEE", candidature.cible_audit, motif)
    notifier(candidature.binome.etudiants, f"Modifications demandées : « {candidature.titre} »", motif,
             _lien_candidature_etudiant(candidature), icone="pencil-square")
    return candidature


# ============================================================================
# Incubateur
# ============================================================================


@transaction.atomic
def donner_avis(idee, representant, decision, remarques):
    remarques = (remarques or "").strip()
    if idee.statut in (StatutCandidature.ANNULEE, StatutCandidature.REFUSEE):
        raise ValidationError(_("Cette idée n'est plus en cours d'examen."))
    if decision != DecisionAvis.FAVORABLE and not remarques:
        raise ValidationError(_("Expliquez votre avis : les remarques sont obligatoires sauf avis favorable."))
    avis = AvisIncubateur.objects.create(candidature=idee, representant=representant,
                                         decision=decision, remarques=remarques)
    journaliser(representant, "AVIS_INCUBATEUR", idee.cible_audit, f"{en_francais(avis.get_decision_display)} — {remarques}")
    for destinataires, lien in ((idee.binome.etudiants, _lien_candidature_etudiant(idee)),
                                ([idee.encadrant_pressenti], _lien_candidature_enseignant(idee))):
        notifier(destinataires, f"Avis de l'incubateur : {en_francais(avis.get_decision_display).lower()}",
                 f"Idée « {idee.titre_idee} ». {remarques}", lien, icone="rocket-launch")
    return avis


# ============================================================================
# topics (teachers, responsables of program)
# ============================================================================


def responsables_de(filiere):
    return utilisateurs_avec_droit("sujet.valider", filiere)


@transaction.atomic
def soumettre_sujet(sujet, enseignant):
    sujet.enseignant = enseignant
    sujet.annee_universitaire = sujet.campagne.annee_universitaire
    sujet.type = sujet.campagne.type
    est_nouveau = sujet.pk is None
    sujet.statut = StatutSujet.PROPOSE
    sujet.remarque = ""
    sujet.full_clean()
    sujet.save()
    journaliser(enseignant, "SUJET_PROPOSE" if est_nouveau else "SUJET_MODIFIE", f"Sujet#{sujet.pk}", sujet.titre)
    notifier(responsables_de(sujet.filiere), f"Sujet à valider : « {sujet.titre} »",
             f"Proposé par {enseignant.nom_complet} pour la filière {sujet.filiere.code}.",
             reverse("pfe:validation_sujets"), icone="check-badge")
    return sujet


def sujets_publies(campagne, filiere):
    """topics d'teachers publiés (or already pourvus) : this that Account the quota of the program."""
    return SujetPFE.objects.filter(campagne=campagne, filiere=filiere, origine=OrigineSujet.ENSEIGNANT,
                                   statut__in=[StatutSujet.PUBLIE, StatutSujet.AFFECTE])


def _verifier_quota(sujet):
    quota = QuotaFiliere.objects.filter(campagne=sujet.campagne_id, filiere=sujet.filiere_id).first()
    if quota and sujets_publies(sujet.campagne, sujet.filiere).count() >= quota.nb_sujets:
        raise ValidationError(_("Quota atteint pour %(filiere)s : au plus %(nb_sujets)s sujet(s) publié(s) pour cette "
                                 "campagne (plan d'action du vice-doyen).") % {"filiere": sujet.filiere.code, "nb_sujets": quota.nb_sujets})


TRANSITIONS_SUJET = {
    "valider": ({StatutSujet.PROPOSE}, StatutSujet.VALIDE, "SUJET_VALIDE", "validé"),
    "publier": ({StatutSujet.PROPOSE, StatutSujet.VALIDE}, StatutSujet.PUBLIE, "SUJET_PUBLIE", "publié"),
    "refuser": ({StatutSujet.PROPOSE, StatutSujet.VALIDE}, StatutSujet.ARCHIVE, "SUJET_REFUSE", "refusé"),
}


@transaction.atomic
def changer_statut_sujet(sujet, action, acteur, remarque=""):
    autorises, nouveau, code_audit, verbe = TRANSITIONS_SUJET[action]
    sujet = SujetPFE.objects.select_for_update().get(pk=sujet.pk)
    if sujet.statut not in autorises:
        raise ValidationError(_("Action impossible dans l'état actuel du sujet (%(statut)s).") % {
            "statut": sujet.get_statut_display()})
    remarque = (remarque or "").strip()
    if action == "refuser" and not remarque:
        raise ValidationError(_("Indiquez le motif du refus : il sera communiqué à l'enseignant."))
    if action == "publier":
        _verifier_quota(sujet)
    sujet.statut = nouveau
    sujet.remarque = remarque
    sujet.save(update_fields=["statut", "remarque"])
    journaliser(acteur, code_audit, f"Sujet#{sujet.pk}", remarque or sujet.titre)
    notifier([sujet.enseignant], f"Votre sujet a été {verbe} : « {sujet.titre} »", remarque,
             reverse("pfe:mes_sujets"), icone="check-badge" if action != "refuser" else "x-circle")
    return sujet


# ============================================================================
# Campagnes (chef of department)
# ============================================================================


def diffuser_campagne(campagne):
    """Séquence 3 : the calendrier enregistré is notifié to the students."""
    from apps.accounts.models import Etudiant

    nom = en_francais(campagne.__str__)
    action = "classez vos vœux" if campagne.type == TypeSujet.CLASSIQUE else "postulez ou proposez votre idée"
    notifier(list(Etudiant.objects.filter(is_active=True)), f"Campagne {nom} : du "
             f"{campagne.date_ouverture:%d/%m/%Y} au {campagne.date_cloture:%d/%m/%Y}",
             f"Formez votre groupe puis {action} avant la clôture.", reverse("pfe:binome"), icone="megaphone")


@transaction.atomic
def cloturer_campagne(campagne, acteur):
    if campagne.etat != "OUVERTE":
        raise ValidationError(_("Seule une campagne ouverte peut être clôturée."))
    campagne.cloturer()
    journaliser(acteur, "CAMPAGNE_CLOTUREE", f"Campagne#{campagne.pk}", en_francais(campagne.__str__))
    if campagne.type == TypeSujet.CLASSIQUE:
        notifier(utilisateurs_avec_droit("affectation.lancer"), f"Vœux clôturés : {en_francais(campagne.__str__)}",
                 "Vous pouvez lancer l'affectation par mérite de vos filières.", reverse("pfe:affectation"),
                 icone="play")
    return campagne


# ============================================================================
# training Startup
# ============================================================================


@transaction.atomic
def inscrire_participants(formation, binomes, acteur):
    avant = set(formation.participants.values_list("pk", flat=True))
    formation.participants.set(binomes)
    nouveaux = [b for b in binomes if b.pk not in avant]
    for b in nouveaux:
        notifier(b.etudiants, f"Formation Startup : « {formation.intitule} »",
                 f"Le {timezone.localtime(formation.date_debut):%d/%m/%Y à %H:%M} — {formation.lieu}.",
                 reverse("pfe:mes_candidatures"), icone="presentation-chart-line")
    journaliser(acteur, "FORMATION_PARTICIPANTS", f"Formation#{formation.pk}", f"{len(binomes)} groupe(s)")
