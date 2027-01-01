"""
Couche service of circuit PFE classique (phase 2).

1. the binômes classent leurs vœux while that the campagne is ouverte.
2. after the clôture, the responsable of program lance l'affectation by mérite
   (strategy AffectationParMerite) : the results are PROVISOIRES.
3. Il the checks, affecte à the main the binômes restés without topic, puis publie :
   affectations confirmées, vœux statués, binômes and encadrants notifiés.
4. Pendant the délai of recours, a binôme can contester ; the responsable
   rejette or réaffecte.

the vice-doyen fixe the plan d'action (quota of topics publiés by program).
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop

from apps.accounts.rbac import utilisateurs_avec_droit
from apps.core.audit import journaliser
from apps.core.models import ParametrePlateforme
from apps.core.textes import en_francais
from apps.notifications.services import notifier

from .models import (
    Affectation,
    Binome,
    CampagneAffectation,
    LancementAffectation,
    QuotaFiliere,
    Recours,
    StatutCandidature,
    StatutRecours,
    StatutSujet,
    SujetPFE,
    TypeCandidature,
    TypeSujet,
    VoeuClassique,
)
from .evenements import publier_confirmation, publier_modification
from .services import _verifier_campagne_ouverte, _verifier_taille_minimale, sujets_publies
from .specifications import SpecCapaciteDisponible, SpecChargeEncadrant
from .strategies import (
    MOTIF_SANS_VOEU,
    MOTIF_VOEUX_PRIS,
    FabriqueStrategieAffectation,
    LigneClassement,
    ResultatAffectation,
    binomes_par_merite,
    marquer_si_complet,
    voeux_actifs,
)

# Motifs enregistrés en français ; marqués for be traduits for display ({% trans v.motif_decision %}).
MOTIF_VOEU_COMPLET = gettext_noop("Plus de place disponible à votre rang de mérite.")
MOTIF_VOEU_SUPERIEUR = gettext_noop("Un vœu mieux classé vous a été attribué.")
MOTIF_REMPLACE = gettext_noop("Sujet remplacé à la suite de votre recours.")


def nb_max_voeux():
    return ParametrePlateforme.lire_entier("nb_max_voeux", 5)


def lancement_de(campagne, filiere):
    if campagne is None or filiere is None:
        return None
    return LancementAffectation.objects.filter(campagne=campagne, filiere=filiere).first()


def _binomes_filiere(campagne, filiere):
    return Binome.objects.filter(campagne=campagne).de_filiere(filiere)


# ============================================================================
# Vœux (students)
# ============================================================================


def _verifier_voeux_modifiables(binome):
    if binome.campagne.type != TypeSujet.CLASSIQUE:
        raise ValidationError(_("Les vœux concernent les campagnes de PFE classique."))
    _verifier_campagne_ouverte(binome.campagne)
    if binome.affectations.exists():
        raise ValidationError(_("Votre groupe a déjà un sujet affecté."))


def _verifier_sujet_eligible(binome, sujet):
    if sujet.campagne_id != binome.campagne_id:
        raise ValidationError(_("Ce sujet n'appartient pas à la campagne de votre groupe."))
    filiere = binome.filiere
    if filiere is None or sujet.filiere_id != filiere.pk:
        raise ValidationError(_("Ce sujet est destiné à une autre filière."))
    if sujet.statut != StatutSujet.PUBLIE:
        raise ValidationError(_("Le sujet « %(sujet)s » n'est pas ouvert aux vœux.") % {"sujet": sujet.titre})


@transaction.atomic
def classer_voeux(binome, sujets, acteur=None):
    """Binome.classerVoeux : remplace the list ordonnée of vœux (the 1er is the préféré)."""
    binome = Binome.objects.select_for_update().select_related("campagne").get(pk=binome.pk)
    _verifier_voeux_modifiables(binome)
    sujets = list(sujets)
    if len({s.pk for s in sujets}) != len(sujets):
        raise ValidationError(_("Un sujet ne peut figurer qu'une fois dans vos vœux."))
    maximum = nb_max_voeux()
    if len(sujets) > maximum:
        raise ValidationError(_("Vous pouvez classer au plus %(maximum)s vœux.") % {"maximum": maximum})
    for sujet in sujets:
        _verifier_sujet_eligible(binome, sujet)

    existants = {v.sujet_id: v for v in voeux_actifs(binome)}
    voulus = {s.pk for s in sujets}
    if voulus - existants.keys():  # reclasser ou retirer un vœu reste toujours possible
        _verifier_taille_minimale(binome)
    for sujet_id, voeu in existants.items():
        if sujet_id not in voulus:
            voeu.delete()
    for rang, sujet in enumerate(sujets, start=1):
        voeu = existants.get(sujet.pk)
        if voeu is None:
            VoeuClassique.objects.create(type_candidature=TypeCandidature.VOEU_CLASSIQUE, binome=binome,
                                         sujet=sujet, rang=rang)
        elif voeu.rang != rang:
            voeu.rang = rang
            voeu.save(update_fields=["rang"])
    return list(voeux_actifs(binome))


def _ordre_actuel(binome):
    return [v.sujet for v in voeux_actifs(binome)]


@transaction.atomic
def ajouter_voeu(binome, sujet, acteur):
    Binome.objects.select_for_update().get(pk=binome.pk)
    ordre = _ordre_actuel(binome)
    if any(s.pk == sujet.pk for s in ordre):
        raise ValidationError(_("Ce sujet figure déjà dans vos vœux."))
    if len(ordre) >= nb_max_voeux():
        raise ValidationError(_("Vous avez classé %(ordre)s vœux, le maximum : retirez-en un pour en ajouter un autre.") % {"ordre": len(ordre)})
    voeux = classer_voeux(binome, ordre + [sujet], acteur)
    journaliser(acteur, "VOEU_AJOUTE", f"Binome#{binome.pk}", f"Vœu n°{len(voeux)} : {sujet.titre}")
    return voeux


@transaction.atomic
def deplacer_voeu(binome, sujet, sens, acteur):
    """sens : -1 for monter (meilleure priorité), +1 for descendre."""
    Binome.objects.select_for_update().get(pk=binome.pk)
    ordre = _ordre_actuel(binome)
    index = next((i for i, s in enumerate(ordre) if s.pk == sujet.pk), None)
    if index is None:
        raise ValidationError(_("Ce sujet ne figure pas dans vos vœux."))
    cible = index + sens
    if not 0 <= cible < len(ordre):
        return list(voeux_actifs(binome))
    ordre[index], ordre[cible] = ordre[cible], ordre[index]
    voeux = classer_voeux(binome, ordre, acteur)
    journaliser(acteur, "VOEUX_RECLASSES", f"Binome#{binome.pk}", f"{sujet.titre} → vœu n°{cible + 1}")
    return voeux


@transaction.atomic
def retirer_voeu(binome, sujet, acteur):
    Binome.objects.select_for_update().get(pk=binome.pk)
    ordre = _ordre_actuel(binome)
    if not any(s.pk == sujet.pk for s in ordre):
        raise ValidationError(_("Ce sujet ne figure pas dans vos vœux."))
    voeux = classer_voeux(binome, [s for s in ordre if s.pk != sujet.pk], acteur)
    journaliser(acteur, "VOEU_RETIRE", f"Binome#{binome.pk}", sujet.titre)
    return voeux


# ============================================================================
# Affectation by mérite (responsable of program)
# ============================================================================


def _verifier_lancement_possible(campagne):
    if campagne.type != TypeSujet.CLASSIQUE:
        raise ValidationError(_("L'affectation par mérite concerne les campagnes de PFE classique."))
    if campagne.etat != "CLOTUREE":
        raise ValidationError(_("Les groupes classent leurs vœux jusqu'au %(date_cloture)s : lancez l'affectation après "
                                 "la clôture.") % {"date_cloture": f"{campagne.date_cloture:%d/%m/%Y}"})


def simuler_affectation(campagne, filiere):
    """Aperçu without effet : l'algorithme s'exécute in a transaction aussitôt annulée."""
    strategie = FabriqueStrategieAffectation.creer(campagne.type)
    with transaction.atomic():
        resultat = strategie.affecter(campagne, filiere)
        transaction.set_rollback(True)
    return resultat


def classement(campagne, filiere):
    """Situation enregistrée (after lancement) : binômes by mérite and leur affectation."""
    binomes = list(binomes_par_merite(campagne, filiere))
    ids = [b.pk for b in binomes]
    affectations = {a.binome_id: a for a in Affectation.objects.filter(campagne=campagne, binome_id__in=ids)
                    .select_related("sujet__enseignant")}
    nb_voeux = {}
    for binome_id in VoeuClassique.objects.filter(binome_id__in=ids).values_list("binome_id", flat=True):
        nb_voeux[binome_id] = nb_voeux.get(binome_id, 0) + 1
    resultat = ResultatAffectation()
    for rang, binome in enumerate(binomes, start=1):
        ligne = LigneClassement(rang, binome, binome.moyenne_binome, nb_voeux.get(binome.pk, 0),
                                affectations.get(binome.pk))
        if not ligne.est_affecte:
            ligne.motif = MOTIF_VOEUX_PRIS if ligne.nb_voeux else MOTIF_SANS_VOEU
        resultat.lignes.append(ligne)
    return resultat


@transaction.atomic
def lancer_affectation(campagne, filiere, acteur):
    campagne = CampagneAffectation.objects.select_for_update().get(pk=campagne.pk)
    _verifier_lancement_possible(campagne)
    lancement = lancement_de(campagne, filiere)
    if lancement and lancement.est_publie:
        raise ValidationError(_("Les résultats de cette filière sont déjà publiés."))

    relance = lancement is not None
    if relance:  # on recalcule the affectations automatiques ; the manuelles are conservées
        provisoires = Affectation.objects.filter(campagne=campagne, confirmee=False, manuelle=False,
                                                 binome__in=_binomes_filiere(campagne, filiere))
        sujet_ids = set(provisoires.values_list("sujet_id", flat=True))
        provisoires.delete()
        for sujet in SujetPFE.objects.filter(pk__in=sujet_ids):
            marquer_si_complet(sujet)

    resultat = FabriqueStrategieAffectation.creer(campagne.type).affecter(campagne, filiere)
    if lancement is None:
        lancement = LancementAffectation.objects.create(campagne=campagne, filiere=filiere, lance_par=acteur)
    else:
        lancement.date_lancement = timezone.now()
        lancement.lance_par = acteur
        lancement.save(update_fields=["date_lancement", "lance_par"])
    journaliser(acteur, "AFFECTATION_RELANCEE" if relance else "AFFECTATION_LANCEE", f"Lancement#{lancement.pk}",
                f"{filiere.code} — {len(resultat.affectes)} groupe(s) affecté(s), "
                f"{len(resultat.non_affectes)} sans sujet")
    return resultat


def _verifier_sujet_attribuable(sujet, campagne, filiere):
    if sujet.campagne_id != campagne.pk or sujet.filiere_id != filiere.pk:
        raise ValidationError(_("Choisissez un sujet de la même campagne et de la même filière."))
    if not SpecCapaciteDisponible().est_satisfaite_par(sujet):
        raise ValidationError(_("« %(sujet)s » n'a plus de place disponible.") % {"sujet": sujet.titre})
    charge = SpecChargeEncadrant(campagne.annee_universitaire)
    if not charge.est_satisfaite_par(sujet.enseignant):
        raise ValidationError(charge.message)


@transaction.atomic
def affecter_manuellement(binome, sujet, acteur):
    """Affectation décidée by the responsable (binôme resté without topic)."""
    binome = Binome.objects.select_for_update().select_related("campagne").get(pk=binome.pk)
    campagne, filiere = binome.campagne, binome.filiere
    lancement = lancement_de(campagne, filiere)
    if lancement is None:
        raise ValidationError(_("Lancez d'abord l'affectation automatique de la filière."))
    if binome.affectations.exists():
        raise ValidationError(_("Ce groupe a déjà un sujet."))
    sujet = SujetPFE.objects.select_for_update().select_related("enseignant").get(pk=sujet.pk)
    _verifier_sujet_attribuable(sujet, campagne, filiere)
    voeu = VoeuClassique.objects.filter(binome=binome, sujet=sujet).first()
    affectation = Affectation.objects.create(
        campagne=campagne, binome=binome, sujet=sujet, candidature=voeu,
        rang_voeu_obtenu=voeu.rang if voeu else None, manuelle=True, confirmee=lancement.est_publie,
    )
    marquer_si_complet(sujet)
    journaliser(acteur, "AFFECTATION_MANUELLE", f"Binome#{binome.pk}", f"{binome.nom} → {sujet.titre}")
    if lancement.est_publie:  # results already publiés : the décision is immédiatement effective
        _statuer_voeux(binome, affectation)
        _notifier_binome_affecte(affectation, lancement)
        notifier([sujet.enseignant], f"Nouveau groupe affecté : « {sujet.titre} »",
                 f"Le responsable de filière vous a confié le groupe {binome.nom}.",
                 reverse("pfe:binomes_encadres"), icone="user-group")
        publier_confirmation([affectation])
    return affectation


@transaction.atomic
def retirer_affectation(affectation, acteur):
    """Libère a place before publication (for a affectation manuelle d'a other binôme)."""
    affectation = Affectation.objects.select_for_update().select_related("sujet", "binome", "campagne").get(
        pk=affectation.pk)
    if affectation.campagne.type != TypeSujet.CLASSIQUE:
        raise ValidationError(_("Seules les affectations du PFE classique se modifient ici."))
    if affectation.confirmee:
        raise ValidationError(_("Une affectation publiée ne peut être modifiée que par un recours."))
    sujet, binome = affectation.sujet, affectation.binome
    affectation.delete()
    marquer_si_complet(sujet)
    journaliser(acteur, "AFFECTATION_RETIREE", f"Binome#{binome.pk}", f"{binome.nom} → {sujet.titre}")


def _statuer_voeux(binome, affectation):
    """Fixe the status of each vœu d'after l'affectation obtenue (or its absence)."""
    maintenant = timezone.now()
    rang_obtenu = affectation.rang_voeu_obtenu if affectation else None
    for voeu in VoeuClassique.objects.filter(binome=binome):
        if affectation is not None and affectation.candidature_id == voeu.pk:
            statut, motif = StatutCandidature.ACCEPTEE, ""
        elif voeu.statut == StatutCandidature.ACCEPTEE:
            statut, motif = StatutCandidature.ANNULEE, MOTIF_REMPLACE
        elif affectation is not None and rang_obtenu is not None and voeu.rang > rang_obtenu:
            statut, motif = StatutCandidature.ANNULEE, MOTIF_VOEU_SUPERIEUR
        else:
            statut, motif = StatutCandidature.REFUSEE, MOTIF_VOEU_COMPLET
        if (voeu.statut, voeu.motif_decision) != (statut, motif):
            voeu.statut, voeu.motif_decision, voeu.date_decision = statut, motif, maintenant
            voeu.save(update_fields=["statut", "motif_decision", "date_decision"])


def _notifier_binome_affecte(affectation, lancement):
    sujet = affectation.sujet
    rang = f" — votre vœu n°{affectation.rang_voeu_obtenu}" if affectation.rang_voeu_obtenu else ""
    limite = lancement.date_limite_recours()
    notifier(affectation.binome.etudiants, f"Sujet de PFE affecté : « {sujet.titre} »",
             f"Encadrant : {sujet.enseignant.nom_complet}{rang}. En cas de désaccord, vous pouvez déposer un "
             f"recours jusqu'au {limite:%d/%m/%Y}.", reverse("pfe:voeux"), icone="check-badge")


@transaction.atomic
def publier_affectation(campagne, filiere, acteur):
    """Confirme the affectations of the program, statue the vœux and notifie (event AFFECTATION_CREEE)."""
    campagne = CampagneAffectation.objects.select_for_update().get(pk=campagne.pk)
    lancement = lancement_de(campagne, filiere)
    if lancement is None:
        raise ValidationError(_("Lancez d'abord l'affectation de la filière."))
    if lancement.est_publie:
        raise ValidationError(_("Les résultats de cette filière sont déjà publiés."))

    binomes = list(binomes_par_merite(campagne, filiere))
    affectations = {a.binome_id: a for a in Affectation.objects.filter(
        campagne=campagne, binome_id__in=[b.pk for b in binomes]).select_related("sujet__enseignant", "binome")}
    Affectation.objects.filter(pk__in=[a.pk for a in affectations.values()]).update(confirmee=True)
    for a in affectations.values():
        a.confirmee = True
    lancement.date_publication = timezone.now()
    lancement.publie_par = acteur
    lancement.save(update_fields=["date_publication", "publie_par"])

    par_enseignant = {}
    for binome in binomes:
        affectation = affectations.get(binome.pk)
        _statuer_voeux(binome, affectation)
        if affectation is None:
            notifier(binome.etudiants, "Affectation PFE : aucun de vos vœux n'était disponible",
                     "Le responsable de filière va vous attribuer un sujet parmi les places restantes. "
                     "Vous serez notifié dès que ce sera fait.", reverse("pfe:voeux"), icone="exclamation-triangle")
        else:
            _notifier_binome_affecte(affectation, lancement)
            par_enseignant.setdefault(affectation.sujet.enseignant, []).append(affectation)
    for enseignant, liste in par_enseignant.items():
        notifier([enseignant], f"{len(liste)} groupe(s) affecté(s) à vos sujets",
                 " ; ".join(f"{a.binome.nom} → {a.sujet.titre}" for a in liste),
                 reverse("pfe:binomes_encadres"), icone="user-group")
    publier_confirmation(affectations.values())  # ouverture of folders of project
    journaliser(acteur, "AFFECTATION_PUBLIEE", f"Lancement#{lancement.pk}",
                f"{filiere.code} — {len(affectations)} groupe(s) affecté(s), "
                f"{len(binomes) - len(affectations)} sans sujet")
    return lancement


# ============================================================================
# Recours
# ============================================================================


@transaction.atomic
def deposer_recours(binome, motif, acteur):
    binome = Binome.objects.select_for_update().select_related("campagne").get(pk=binome.pk)
    motif = (motif or "").strip()
    if not motif:
        raise ValidationError(_("Expliquez le motif de votre recours."))
    affectation = binome.affectations.filter(confirmee=True).select_related("sujet").first()
    if affectation is None or binome.campagne.type != TypeSujet.CLASSIQUE:
        raise ValidationError(_("Un recours porte sur une affectation de PFE classique publiée."))
    lancement = lancement_de(binome.campagne, binome.filiere)
    if lancement is None or not lancement.recours_ouverts():
        raise ValidationError(_("Le délai de recours est dépassé."))
    if binome.recours.exists():
        raise ValidationError(_("Votre groupe a déjà déposé un recours pour cette campagne."))
    recours = Recours.objects.create(binome=binome, affectation=affectation, sujet_conteste=affectation.sujet,
                                     motif=motif)
    journaliser(acteur, "RECOURS_DEPOSE", recours.cible_audit, f"Sujet contesté : {affectation.sujet.titre}")
    notifier(utilisateurs_avec_droit("affectation.lancer", binome.filiere), f"Nouveau recours : groupe {binome.nom}",
             f"Sujet contesté : « {affectation.sujet.titre} ».", reverse("pfe:traiter_recours", args=[recours.pk]),
             icone="hand-raised")
    return recours


@transaction.atomic
def traiter_recours(recours, acteur, accepter, reponse, nouveau_sujet=None):
    recours = Recours.objects.select_for_update().select_related("binome__campagne").get(pk=recours.pk)
    if recours.traite:
        raise ValidationError(_("Ce recours a déjà été traité."))
    reponse = (reponse or "").strip()
    if not reponse:
        raise ValidationError(_("Rédigez la réponse : elle est communiquée au groupe."))
    binome = recours.binome
    message = reponse

    if accepter:
        if nouveau_sujet is None:
            raise ValidationError(_("Choisissez le nouveau sujet attribué au groupe."))
        if recours.affectation_id is None:
            raise ValidationError(_("L'affectation contestée n'existe plus."))
        affectation = Affectation.objects.select_for_update().select_related("sujet__enseignant", "campagne").get(
            pk=recours.affectation_id)
        sujet = SujetPFE.objects.select_for_update().select_related("enseignant").get(pk=nouveau_sujet.pk)
        if sujet.pk == affectation.sujet_id:
            raise ValidationError(_("Choisissez un sujet différent du sujet contesté."))
        _verifier_sujet_attribuable(sujet, affectation.campagne, binome.filiere)
        ancien = affectation.sujet
        voeu = VoeuClassique.objects.filter(binome=binome, sujet=sujet).first()
        affectation.sujet, affectation.candidature = sujet, voeu
        affectation.rang_voeu_obtenu = voeu.rang if voeu else None
        affectation.manuelle = True
        affectation.save(update_fields=["sujet", "candidature", "rang_voeu_obtenu", "manuelle"])
        marquer_si_complet(SujetPFE.objects.get(pk=ancien.pk))
        marquer_si_complet(sujet)
        _statuer_voeux(binome, affectation)
        publier_modification(affectation)  # the folder of project change d'encadrant
        recours.nouveau_sujet = sujet
        recours.statut = StatutRecours.ACCEPTE
        message = f"{reponse}\nNouveau sujet : « {sujet.titre} » (encadrant : {sujet.enseignant.nom_complet})."
        if ancien.enseignant_id != sujet.enseignant_id:
            notifier([ancien.enseignant], f"Groupe réaffecté à la suite d'un recours : {binome.nom}",
                     f"Le groupe ne travaillera plus sur « {ancien.titre} ».", reverse("pfe:binomes_encadres"),
                     icone="arrows-right-left")
        notifier([sujet.enseignant], f"Nouveau groupe affecté : « {sujet.titre} »",
                 f"À la suite d'un recours, le groupe {binome.nom} vous est confié.",
                 reverse("pfe:binomes_encadres"), icone="user-group")
    else:
        recours.statut = StatutRecours.REJETE

    recours.decision = reponse
    recours.traite_par = acteur
    recours.date_traitement = timezone.now()
    recours.save()
    journaliser(acteur, "RECOURS_ACCEPTE" if accepter else "RECOURS_REJETE", recours.cible_audit, reponse)
    notifier(binome.etudiants, "Recours accepté" if accepter else "Recours rejeté", message, reverse("pfe:voeux"),
             icone="check-circle" if accepter else "x-circle")
    return recours


# ============================================================================
# Plan d'action (vice-doyen)
# ============================================================================


@transaction.atomic
def fixer_quotas(campagne, quotas, acteur):
    """`quotas` : {filiere: number of topics, or None for not not plafonner}."""
    changements = []
    for filiere, nb in quotas.items():
        existant = QuotaFiliere.objects.filter(campagne=campagne, filiere=filiere).first()
        if nb is None:
            if existant is not None:
                existant.delete()
                changements.append((filiere, None))
            continue
        publies = sujets_publies(campagne, filiere).count()
        if nb < publies:
            raise ValidationError(_("%(filiere)s : le quota (%(nb)s) ne peut pas être inférieur aux %(publies)s sujet(s) "
                                     "déjà publié(s).") % {"filiere": filiere.code, "nb": nb, "publies": publies})
        if existant is None:
            QuotaFiliere.objects.create(campagne=campagne, filiere=filiere, nb_sujets=nb)
        elif existant.nb_sujets != nb:
            existant.nb_sujets = nb
            existant.save(update_fields=["nb_sujets"])
        else:
            continue
        changements.append((filiere, nb))

    if changements:
        journaliser(acteur, "QUOTAS_FIXES", f"Campagne#{campagne.pk}", " ; ".join(
            f"{f.code} : {nb if nb is not None else 'sans plafond'}" for f, nb in changements))
        for filiere, nb in changements:
            texte = f"au plus {nb} sujet(s) publié(s)" if nb is not None else "plus de plafond"
            notifier(utilisateurs_avec_droit("sujet.valider", filiere),
                     f"Plan d'action {en_francais(campagne.__str__)} : {filiere.code}",
                     f"Quota de la filière : {texte}.", reverse("pfe:validation_sujets"),
                     icone="adjustments-horizontal")
    return changements
