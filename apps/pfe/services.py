"""
Couche service of circuit PFE (unité of travail = transaction.atomic).

each function applique a règle métier complète : contrôles, changements
d'status, log d'audit and notifications. the vues not font qu'appeler these
functions and display the Result ; a violation of règle lève
ValidationError with a message destiné à l'user.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.accounts.models import Etudiant
from apps.accounts.rbac import utilisateurs_avec_droit
from apps.core.audit import journaliser
from apps.core.textes import en_francais
from apps.notifications.services import notifier

from .models import (
    STATUTS_ACTIFS,
    STATUTS_INVITATION_EN_COURS,
    TAILLES_PAR_DEFAUT,
    Affectation,
    AvisIncubateur,
    Binome,
    CampagneAffectation,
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


def verrouiller_binome(binome):
    """Le groupe a pu disparaître entre-temps : l'encadrant d'un autre projet vient d'y prendre le seul membre."""
    verrouille = Binome.objects.select_for_update().filter(pk=binome.pk).first()
    if verrouille is None:
        raise ValidationError(_("Votre groupe vient de changer : rechargez la page et réessayez."))
    return verrouille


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


def etudiants_libres(filiere, annee_universitaire):
    """Étudiants de la filière qu'un encadrant peut ajouter sans leur demander : ils n'ont ni groupe ni choix à perdre."""
    return (Etudiant.objects.filter(filiere=filiere, is_active=True)
            .exclude(pk__in=membres_engages(annee_universitaire).values("etudiant_id")).order_by("nom_complet"))


def membres_avec_projet(annee_universitaire):
    """
    Membres que personne ne peut plus inviter cette année : leur groupe a un sujet, ou ses vœux attendent l'affectation
    (campagne clôturée). Tous les autres peuvent encore changer de groupe.
    """
    affectations = Affectation.objects.filter(binome=OuterRef("binome"))
    voeux = Candidature.objects.filter(binome=OuterRef("binome"), type_candidature=TypeCandidature.VOEU_CLASSIQUE,
                                       statut__in=STATUTS_ACTIFS)
    return MembreBinome.objects.filter(campagne__annee_universitaire=annee_universitaire).filter(
        Exists(affectations) | (Q(campagne__date_cloture__lt=timezone.localdate()) & Exists(voeux)))


def a_un_projet(etudiant, annee_universitaire):
    return membres_avec_projet(annee_universitaire).filter(etudiant=etudiant).exists()


def etudiants_invitables(filiere, annee_universitaire):
    """Étudiants de la filière qu'un groupe peut inviter : tous ceux qui n'ont pas encore de projet."""
    return (Etudiant.objects.filter(filiere=filiere, is_active=True)
            .exclude(pk__in=membres_avec_projet(annee_universitaire).values("etudiant_id")).order_by("nom_complet"))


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


def _verifier_depart_possible(binome):
    """Bouton « Quitter le groupe ». Rejoindre un autre groupe sur invitation suit d'autres règles (_changer_de_groupe)."""
    if binome.affectations.exists():
        raise ValidationError(_("Le groupe a déjà un sujet affecté : sa composition ne peut plus changer."))
    if binome.a_des_candidatures_en_cours():
        raise ValidationError(_("Pour quitter le groupe, retirez d'abord ses candidatures en cours."))
    if (binome.campagne.type == TypeSujet.CLASSIQUE and not binome.campagne.est_ouverte()
            and binome.candidatures.filter(statut__in=STATUTS_ACTIFS).exists()):
        raise ValidationError(_("La campagne est clôturée : la composition du groupe est figée jusqu'à l'affectation."))


def _motif(verifier, binome):
    try:
        verifier(binome)
    except ValidationError as e:
        return e.messages[0]
    return ""


def motif_depart_impossible(binome):
    """Pourquoi le bouton « Quitter le groupe » est bloqué, ou chaîne vide."""
    return _motif(_verifier_depart_possible, binome)


def motif_invitation_impossible(binome):
    """Pourquoi le groupe ne peut plus inviter personne (le maximum mis à part), ou chaîne vide."""
    return _motif(_verifier_ajout_possible, binome)


# --- Projet déjà accepté : le groupe peut encore s'agrandir, avec l'accord de l'encadrant ---


def projet_de(binome):
    """Dossier de projet du groupe une fois son sujet affecté et publié, sinon None."""
    return getattr(binome.affectation(), "dossier", None)


def motif_projet_ferme(dossier):
    """Pourquoi ce projet ne peut plus accueillir d'étudiant, ou chaîne vide."""
    from .views import annee_courante

    if not dossier.est_actif or dossier.affectation.campagne.annee_universitaire != annee_courante():
        return _("Le projet est terminé : le groupe ne peut plus changer.")
    soutenance = getattr(dossier, "soutenance", None)
    if soutenance is not None and soutenance.statut != "ANNULEE":
        return _("La soutenance est en préparation : le groupe ne peut plus changer.")
    return ""


def _verifier_ajout_possible(binome):
    """
    Sans sujet affecté : il suffit que la campagne soit ouverte. Projet en cours : renvoie son dossier, car
    l'arrivée d'un étudiant dépend alors de l'encadrant.
    """
    dossier = projet_de(binome)
    if dossier is None:
        _verifier_campagne_ouverte(binome.campagne)
        if binome.affectations.exists():
            raise ValidationError(_("Le groupe a déjà un sujet affecté : sa composition ne peut plus changer."))
    elif motif := motif_projet_ferme(dossier):
        raise ValidationError(motif)
    return dossier


def _verrouiller_campagnes(*campagnes):
    """
    Premier verrou de toute action qui change un groupe ou décide d'une candidature. L'ordre est toujours le même :
    campagnes, groupes, étudiant, candidatures et invitations. Deux actions simultanées ne se bloquent donc jamais.
    """
    list(CampagneAffectation.objects.select_for_update().filter(pk__in=set(campagnes)).order_by("pk"))


def _verrouiller_etudiant(etudiant):
    """Un étudiant n'entre que dans un groupe à la fois, même si plusieurs personnes l'ajoutent au même moment."""
    list(Etudiant.objects.select_for_update().filter(pk=etudiant.pk).order_by().values_list("pk", flat=True))


def _verrouiller_arrivee(binome_id, etudiant, annee):
    """
    Verrouille les groupes (celui qui accueille et celui que l'étudiant quitterait) et l'étudiant.
    Renvoie (groupe qui accueille, groupe actuel ou None).
    """
    actuel = binome_annee(etudiant, annee)
    _verrouiller_campagnes(*Binome.objects.filter(
        pk__in=[binome_id, *([actuel.pk] if actuel else [])]).values_list("campagne_id", flat=True))
    groupes = {b.pk: b for b in Binome.objects.select_for_update().order_by("pk").filter(
        pk__in=[binome_id, *([actuel.pk] if actuel else [])])}
    _verrouiller_etudiant(etudiant)
    actuel = binome_annee(etudiant, annee)
    if binome_id not in groupes:
        raise ValidationError(_("Cette invitation n'est plus valable."))
    if actuel and actuel.pk not in groupes:
        raise ValidationError(_("Le groupe de cet étudiant vient de changer : rechargez la page et réessayez."))
    return groupes[binome_id], actuel


def _prevenir_decideurs(binome, message):
    """Les enseignants qui examinent une candidature du groupe apprennent que sa composition a changé."""
    for c in binome.candidatures.filter(statut__in=STATUTS_ACTIFS).exclude(
            type_candidature=TypeCandidature.VOEU_CLASSIQUE):
        notifier([c.decideur()], f"Groupe modifié : « {c.titre} »", message, _lien_candidature_enseignant(c),
                 icone="user-group")


def _changer_de_groupe(ancien, etudiant):
    """
    L'étudiant part rejoindre un autre groupe. Ceux qui restent gardent leurs vœux et leurs candidatures ; s'il était
    seul, elles sont retirées et le groupe disparaît.
    """
    restants = [e for e in ancien.etudiants if e.pk != etudiant.pk]
    journaliser(etudiant, "BINOME_QUITTE", f"Binome#{ancien.pk}")
    if not restants:
        for c in ancien.candidatures.filter(statut__in=STATUTS_ACTIFS).exclude(
                type_candidature=TypeCandidature.VOEU_CLASSIQUE):
            retirer(c, etudiant)
        ancien.delete()
        return
    ancien.membres.filter(etudiant=etudiant).delete()
    ancien.invitations.filter(invite_par=etudiant, statut__in=STATUTS_INVITATION_EN_COURS).update(
        statut=StatutInvitation.ANNULEE)
    notifier(restants, f"{etudiant.nom_complet} a quitté le groupe",
             "Départ vers un autre groupe. Vous pouvez inviter un autre camarade.", reverse("pfe:binome"), icone="user-group")
    _prevenir_decideurs(ancien, f"{etudiant.nom_complet} a quitté le groupe {ancien.nom}.")


def clore_invitations_recues(binomes):
    """Ces groupes ont un projet : leurs membres ne peuvent plus répondre aux invitations des autres groupes."""
    membres = list(MembreBinome.objects.filter(binome__in=[b.pk for b in binomes]).values_list(
        "etudiant_id", "campagne__annee_universitaire"))
    for annee in {a for _etudiant, a in membres}:
        InvitationBinome.objects.filter(
            invite__in=[e for e, a in membres if a == annee], statut__in=STATUTS_INVITATION_EN_COURS,
            binome__campagne__annee_universitaire=annee).update(statut=StatutInvitation.ANNULEE)


def _integrer(binome, etudiant, actuel):
    """Ajoute l'étudiant au groupe. Il quitte l'ancien, et ses autres invitations disparaissent."""
    if actuel:
        _changer_de_groupe(actuel, etudiant)
    MembreBinome.objects.create(binome=binome, etudiant=etudiant, campagne=binome.campagne)
    en_cours = InvitationBinome.objects.filter(statut__in=STATUTS_INVITATION_EN_COURS)
    en_cours.filter(binome=binome, invite=etudiant).update(statut=StatutInvitation.ACCEPTEE)
    en_cours.filter(invite=etudiant, binome__campagne__annee_universitaire=binome.campagne.annee_universitaire
                    ).update(statut=StatutInvitation.ANNULEE)


@transaction.atomic
def creer_binome(etudiant, campagne):
    _verifier_campagne_ouverte(campagne)
    _verrouiller_campagnes(campagne.pk)
    _verrouiller_etudiant(etudiant)
    _verifier_sans_binome_cette_annee(etudiant, campagne)
    binome = Binome.objects.create(campagne=campagne)
    MembreBinome.objects.create(binome=binome, etudiant=etudiant, campagne=campagne)
    journaliser(etudiant, "BINOME_CREE", f"Binome#{binome.pk}", en_francais(campagne.__str__))
    return binome


@transaction.atomic
def inviter(binome, invite_par, invite):
    binome = verrouiller_binome(binome)
    _verrouiller_etudiant(invite)
    dossier = _verifier_ajout_possible(binome)
    if binome.est_complet:
        raise ValidationError(_("Le groupe est déjà complet."))
    if binome.places_libres < 1:
        raise ValidationError(_("Toutes les places sont déjà proposées : attendez une réponse ou annulez une invitation."))
    if binome.invitations.filter(invite=invite, statut__in=STATUTS_INVITATION_EN_COURS).exists():
        raise ValidationError(_("%(nom)s a déjà reçu votre invitation.") % {"nom": invite.nom_complet})
    if invite.pk == invite_par.pk:
        raise ValidationError(_("Vous ne pouvez pas vous inviter vous-même."))
    if binome.membres.filter(etudiant=invite).exists():
        raise ValidationError(_("%(nom)s fait déjà partie de votre groupe.") % {"nom": invite.nom_complet})
    if invite.filiere_id != invite_par.filiere_id:
        raise ValidationError(_("Tous les membres d'un groupe doivent être de la même filière."))
    if a_un_projet(invite, binome.campagne.annee_universitaire):
        raise ValidationError(_("%(nom)s a déjà un projet, ou attend le résultat de ses vœux.") % {"nom": invite.nom_complet})
    invitation = InvitationBinome.objects.create(binome=binome, invite=invite, invite_par=invite_par)
    journaliser(invite_par, "INVITATION_ENVOYEE", f"Binome#{binome.pk}", invite.email)
    if dossier is not None:
        notifier([invite], f"{invite_par.nom_complet} vous invite à rejoindre son projet",
                 f"Projet : « {dossier.titre} ». Répondez depuis la page « Mon groupe » ; l'encadrant devra ensuite vous accepter.",
                 reverse("pfe:binome"), icone="user-group")
        return invitation
    notifier([invite], f"{invite_par.nom_complet} vous invite à former un groupe",
             f"Campagne : {en_francais(binome.campagne.__str__)}. Acceptez ou refusez l'invitation depuis la page « Mon groupe ».",
             reverse("pfe:binome"), icone="user-group")
    return invitation


def _charger_invitation(pk, statut):
    invitation = InvitationBinome.objects.select_for_update().filter(pk=pk).first()
    if invitation is None or invitation.statut != statut:
        raise ValidationError(_("Cette invitation n'est plus valable."))
    return invitation


@transaction.atomic
def repondre_invitation(invitation, etudiant, accepter):
    """Renvoie le groupe rejoint, ou None : invitation déclinée, ou accord de l'encadrant encore attendu."""
    if invitation.invite_id != etudiant.pk:
        raise ValidationError(_("Cette invitation n'est plus valable."))
    if not accepter:
        invitation = _charger_invitation(invitation.pk, StatutInvitation.EN_ATTENTE)
        invitation.statut = StatutInvitation.REFUSEE
        invitation.save(update_fields=["statut"])
        journaliser(etudiant, "INVITATION_REFUSEE", f"Binome#{invitation.binome_id}")
        notifier([invitation.invite_par], f"{etudiant.nom_complet} a décliné votre invitation",
                 "Vous pouvez inviter un autre camarade ou travailler seul.", reverse("pfe:binome"), icone="user-group")
        return None
    annee = invitation.binome.campagne.annee_universitaire
    binome, actuel = _verrouiller_arrivee(invitation.binome_id, etudiant, annee)
    invitation = _charger_invitation(invitation.pk, StatutInvitation.EN_ATTENTE)
    if a_un_projet(etudiant, annee):
        raise ValidationError(_("Vous avez déjà un projet, ou vos vœux attendent l'affectation : vous ne pouvez plus "
                                "changer de groupe."))
    dossier = _verifier_ajout_possible(binome)
    if binome.est_complet:
        raise ValidationError(_("Ce groupe est déjà complet."))
    journaliser(etudiant, "INVITATION_ACCEPTEE", f"Binome#{binome.pk}")
    if dossier is not None:
        invitation.statut = StatutInvitation.A_VALIDER
        invitation.save(update_fields=["statut"])
        notifier(dossier.encadrants(), f"Étudiant à accepter : « {dossier.titre} »",
                 f"{etudiant.nom_complet} veut rejoindre le groupe {binome.nom}. Acceptez ou refusez sur la page du projet.",
                 reverse("suivi:dossier", args=[dossier.pk]), icone="user-group")
        notifier([invitation.invite_par], f"{etudiant.nom_complet} a accepté votre invitation",
                 "Votre encadrant doit maintenant accepter son arrivée.", reverse("pfe:binome"), icone="user-group")
        return None
    anciens = binome.etudiants
    _integrer(binome, etudiant, actuel)
    notifier(anciens, f"{etudiant.nom_complet} a rejoint votre groupe",
             "Vous pouvez maintenant postuler ensemble.", reverse("pfe:binome"), icone="user-group")
    _prevenir_decideurs(binome, f"{etudiant.nom_complet} a rejoint le groupe {binome.nom}.")
    return binome


@transaction.atomic
def annuler_invitation(invitation, etudiant):
    """Tout membre du groupe peut annuler une invitation : son auteur a pu partir. L'invité peut retirer son accord."""
    invitation = InvitationBinome.objects.select_for_update().get(pk=invitation.pk)
    est_membre = MembreBinome.objects.filter(binome=invitation.binome_id, etudiant=etudiant).exists()
    attend_encadrant = invitation.invite_id == etudiant.pk and invitation.statut == StatutInvitation.A_VALIDER
    if not (attend_encadrant or (est_membre and invitation.statut in STATUTS_INVITATION_EN_COURS)):
        raise ValidationError(_("Cette invitation ne peut plus être annulée."))
    invitation.statut = StatutInvitation.ANNULEE
    invitation.save(update_fields=["statut"])


def demandes_pour(enseignant):
    """Étudiants qui attendent l'accord de cet encadrant (ou co-encadrant) pour rejoindre un de ses projets."""
    return (InvitationBinome.objects.filter(statut=StatutInvitation.A_VALIDER, binome__affectations__confirmee=True)
            .filter(Q(binome__affectations__dossier__encadrant=enseignant)
                    | Q(binome__affectations__dossier__co_encadrant=enseignant)).distinct())


def _projet_encadre(binome, enseignant):
    dossier = projet_de(binome)
    if dossier is None or not dossier.est_encadrant(enseignant):
        raise ValidationError(_("Vous n'encadrez pas ce projet."))
    return dossier


def _accueillir(dossier, binome, etudiant, actuel, enseignant):
    """L'encadrant fait entrer l'étudiant ; le groupe et l'étudiant sont déjà verrouillés."""
    if motif := motif_projet_ferme(dossier):
        raise ValidationError(motif)
    if binome.est_complet:
        raise ValidationError(_("Ce groupe est déjà complet."))
    if etudiant.filiere_id != binome.filiere.pk:
        raise ValidationError(_("Tous les membres d'un groupe doivent être de la même filière."))
    if a_un_projet(etudiant, binome.campagne.annee_universitaire):
        raise ValidationError(_("%(nom)s a déjà un projet, ou attend le résultat de ses vœux.") % {"nom": etudiant.nom_complet})
    autres = [u for u in dossier.participants() if u.pk != enseignant.pk]
    _integrer(binome, etudiant, actuel)
    journaliser(enseignant, "MEMBRE_AJOUTE", f"Binome#{binome.pk}", etudiant.email)
    lien = reverse("suivi:dossier", args=[dossier.pk])
    notifier([etudiant], f"Vous avez rejoint un projet : « {dossier.titre} »",
             f"{enseignant.nom_complet} vous a ajouté au groupe.", lien, icone="user-group")
    notifier(autres, f"Nouvel étudiant dans le projet « {dossier.titre} »",
             f"{etudiant.nom_complet} a rejoint le groupe.", lien, icone="user-group")
    if binome.est_complet:
        restantes = list(binome.invitations.filter(statut__in=STATUTS_INVITATION_EN_COURS).select_related("invite"))
        binome.invitations.filter(pk__in=[i.pk for i in restantes]).update(statut=StatutInvitation.ANNULEE)
        notifier([i.invite for i in restantes], f"Arrivée refusée : « {dossier.titre} »", "Le groupe est complet.",
                 reverse("pfe:binome"), icone="x-circle")


@transaction.atomic
def ajouter_etudiant(binome, etudiant, enseignant):
    """
    L'encadrant ajoute lui-même un étudiant à un projet en cours, dans la limite du maximum. L'effet est immédiat :
    un étudiant qui a déjà des camarades ou des candidatures n'est donc pas concerné, c'est au groupe de l'inviter.
    """
    binome, actuel = _verrouiller_arrivee(binome.pk, etudiant, binome.campagne.annee_universitaire)
    dossier = _projet_encadre(binome, enseignant)
    if actuel and est_engage(etudiant, binome.campagne.annee_universitaire):
        _verifier_sans_binome_cette_annee(etudiant, binome.campagne, vous=False)
    _accueillir(dossier, binome, etudiant, actuel, enseignant)


@transaction.atomic
def decider_ajout(invitation, enseignant, accepter):
    """L'encadrant accepte ou refuse l'étudiant que le groupe a invité et qui a déjà dit oui."""
    etudiant = invitation.invite
    if accepter:
        binome, actuel = _verrouiller_arrivee(invitation.binome_id, etudiant,
                                              invitation.binome.campagne.annee_universitaire)
        dossier = _projet_encadre(binome, enseignant)
        _charger_invitation(invitation.pk, StatutInvitation.A_VALIDER)
        return _accueillir(dossier, binome, etudiant, actuel, enseignant)
    dossier = _projet_encadre(invitation.binome, enseignant)
    invitation = _charger_invitation(invitation.pk, StatutInvitation.A_VALIDER)
    invitation.statut = StatutInvitation.REFUSEE
    invitation.save(update_fields=["statut"])
    journaliser(enseignant, "AJOUT_REFUSE", f"Binome#{invitation.binome_id}", etudiant.email)
    notifier([etudiant, invitation.invite_par], f"Arrivée refusée : « {dossier.titre} »",
             f"{enseignant.nom_complet} n'a pas accepté {etudiant.nom_complet} dans le groupe.",
             reverse("pfe:binome"), icone="x-circle")


@transaction.atomic
def quitter_binome(binome, etudiant):
    binome = verrouiller_binome(binome)
    _verifier_depart_possible(binome)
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


def _deciseurs_incubateur():
    return utilisateurs_avec_droit("incubateur.evaluer")


@transaction.atomic
def postuler(binome, sujet, motivation, acteur):
    binome = verrouiller_binome(binome)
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
    binome = verrouiller_binome(binome)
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


def _verrouiller_groupe_de(candidature_pk):
    """La candidature a pu disparaître avec son groupe, si son seul membre vient d'en rejoindre un autre."""
    campagne, binome = (Candidature.objects.filter(pk=candidature_pk).values_list("binome__campagne_id", "binome_id").first()
                        or (None, None))
    _verrouiller_campagnes(campagne)
    list(Binome.objects.select_for_update().filter(pk=binome).order_by())
    if not Candidature.objects.filter(pk=candidature_pk).exists():
        raise ValidationError(_("Cette candidature vient d'être retirée par le groupe."))


@transaction.atomic
def resoumettre(candidature, acteur, donnees=None):
    """after a demande of modifications : puts à day the fiche (or the motivation) and the renvoie."""
    _verrouiller_groupe_de(candidature.pk)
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
    _verrouiller_groupe_de(candidature.pk)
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
    _verrouiller_groupe_de(candidature_pk)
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
