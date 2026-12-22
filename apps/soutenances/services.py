"""
Couche service des soutenances (unité de travail = transaction.atomic).

  planificateur (soutenance.planifier) : sessions, salles, jurys, planning, publication
  chef de département (jury.approuver) : approbation des jurys
  membres du jury : évaluation sur la grille ; le président délibère et établit le PV
  chef de département (notes.publier) : publication des résultats
"""

from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.accounts.rbac import utilisateurs_avec_droit, utilisateurs_avec_role
from apps.core.audit import journaliser
from apps.core.models import ParametrePlateforme, Signature
from apps.core.textes import en_francais
from apps.notifications.services import notifier
from apps.stages.constructeur import prochaine_reference
from apps.stages.models import mention_pour
from apps.suivi.models import Commentaire, DossierProjet, StatutDossier, StatutLivrable

from .calcul import arrondir, note_du_jury
from .generateurs import GenerateurPV
from .models import (
    ElementGrille,
    Evaluation,
    EvaluationBpBmc,
    GrilleEvaluation,
    Jury,
    NoteCritere,
    ParticipationJury,
    ProcesVerbal,
    ResultatFinal,
    RoleJury,
    SessionSoutenance,
    Soutenance,
    StatutSoutenance,
    TypeElement,
)
from .specifications import SpecConflitEtudiant, SpecConflitJury, SpecConflitSalle

# ============================================================================
# Contrôles
# ============================================================================


def _verifier_planificateur(user, session):
    if not user.a_droit("soutenance.planifier", session.filiere):
        raise PermissionDenied


def _fr(note):
    """Note en écriture française : 14,35 (« … » tant qu'elle n'est pas calculable)."""
    return "…" if note is None else f"{note:.2f}".replace(".", ",")


def _lien_soutenance(soutenance):
    return reverse("soutenances:soutenance", args=[soutenance.pk])


# ============================================================================
# Sessions et jurys
# ============================================================================


@transaction.atomic
def enregistrer_session(session, acteur):
    _verifier_planificateur(acteur, session)
    creation = session.pk is None
    session.full_clean()
    if not creation and session.soutenances.exclude(statut=StatutSoutenance.ANNULEE).exclude(
            date__range=(session.date_debut, session.date_fin)).exists():
        raise ValidationError(_("Des soutenances sont planifiées en dehors de ces dates : reprogrammez-les d'abord."))
    session.save()
    journaliser(acteur, "SESSION_CREEE" if creation else "SESSION_MODIFIEE", session.cible_audit, str(session))
    return session


@transaction.atomic
def cloturer_session(session, acteur):
    _verifier_planificateur(acteur, session)
    session = SessionSoutenance.objects.select_for_update().get(pk=session.pk)
    if session.cloturee:
        raise ValidationError(_("La session est déjà clôturée."))
    if session.soutenances.a_venir().exists():
        raise ValidationError(_("Des soutenances sont encore à venir dans cette session."))
    if (session.soutenances.filter(statut=StatutSoutenance.TENUE, proces_verbal__isnull=True).exists()
            or ResultatFinal.objects.filter(soutenance__session=session, publie=False).exists()):
        raise ValidationError(_("Des résultats restent à délibérer ou à publier dans cette session."))
    session.cloturee = True
    session.save(update_fields=["cloturee"])
    journaliser(acteur, "SESSION_CLOTUREE", session.cible_audit, str(session))
    return session


@transaction.atomic
def constituer_jury(session, designation, membres, acteur, jury=None):
    """`membres` : [(utilisateur, role)]. Modifier un jury approuvé lui retire son approbation."""
    _verifier_planificateur(acteur, session)
    membres = [(u, r) for u, r in membres if u is not None]
    utilisateurs = [u.pk for u, _role in membres]
    if len(set(utilisateurs)) != len(utilisateurs):
        raise ValidationError(_("Un même enseignant figure deux fois dans le jury."))
    if sum(1 for _u, r in membres if r == RoleJury.PRESIDENT) != 1:
        raise ValidationError(_("Le jury compte un et un seul président."))
    minimum = ParametrePlateforme.lire_entier("taille_min_jury", 2)
    if sum(1 for _u, r in membres if r != RoleJury.INVITE) < minimum:
        raise ValidationError(_("Un jury compte au moins %(minimum)s membres votants.") % {"minimum": minimum})
    creation = jury is None
    if creation:
        jury = Jury.objects.create(session=session, designation=designation.strip())
    else:
        if jury.soutenances.filter(statut=StatutSoutenance.TENUE).exists():
            raise ValidationError(_("Ce jury a déjà siégé : sa composition est figée."))
        jury.designation = designation.strip()
        jury.approuve, jury.approuve_par, jury.date_approbation = False, None, None
        jury.save()
        jury.participations.all().delete()
    ParticipationJury.objects.bulk_create(ParticipationJury(jury=jury, utilisateur=u, role_jury=r) for u, r in membres)
    # Les créneaux déjà planifiés doivent rester sans conflit avec la nouvelle composition
    for s in jury.soutenances.exclude(statut=StatutSoutenance.ANNULEE):
        spec = SpecConflitJury()
        if not spec.est_satisfaite_par(s):
            raise ValidationError(spec.message)
    journaliser(acteur, "JURY_CONSTITUE" if creation else "JURY_MODIFIE", jury.cible_audit,
                f"{jury.designation} : " + ", ".join(f"{u.nom_complet} ({en_francais(lambda r=r: RoleJury(r).label)})" for u, r in membres))
    notifier(utilisateurs_avec_droit("jury.approuver", session.filiere), f"Jury à approuver : {jury.designation}",
             f"{session} — {len(membres)} membres.", reverse("soutenances:jurys_a_approuver"), icone="user-group")
    return jury


@transaction.atomic
def approuver_jury(jury, acteur):
    jury = Jury.objects.select_for_update().select_related("session__filiere").get(pk=jury.pk)
    if not acteur.a_droit("jury.approuver", jury.session.filiere):
        raise PermissionDenied
    if jury.approuve:
        raise ValidationError(_("Ce jury est déjà approuvé."))
    if not jury.est_complet():
        raise ValidationError(_("Le jury est incomplet : vérifiez le nombre de membres et le président."))
    jury.approuve, jury.approuve_par, jury.date_approbation = True, acteur, timezone.now()
    jury.save(update_fields=["approuve", "approuve_par", "date_approbation"])
    journaliser(acteur, "JURY_APPROUVE", jury.cible_audit, jury.designation)
    return jury


# ============================================================================
# Planification (spécifications de conflit)
# ============================================================================


def avertissements(soutenance):
    """Points d'attention non bloquants."""
    resultat = []
    d = soutenance.dossier
    membres = set(soutenance.jury.participations.values_list("utilisateur_id", flat=True))
    if d.encadrant_id not in membres:
        resultat.append(_("L'encadrant (%(encadrant)s) ne fait pas partie du jury.") % {"encadrant": d.encadrant.nom_complet})
    rapport = d.rapport_final()
    if rapport is None or rapport.statut != "VALIDE":
        resultat.append(_("Le rapport final n'est pas encore validé par l'encadrant."))
    if not soutenance.jury.approuve:
        resultat.append(_("Le jury n'est pas encore approuvé par le chef de département."))
    return resultat


@transaction.atomic
def planifier(session, dossier, salle, jury, date, heure, duree, acteur, soutenance=None):
    """Planifie (ou reprogramme) la soutenance d'un dossier ; renvoie (soutenance, avertissements)."""
    _verifier_planificateur(acteur, session)
    dossier = DossierProjet.objects.select_for_update().get(pk=dossier.pk)
    if dossier.affectation.sujet.filiere_id != session.filiere_id:
        raise ValidationError(_("Ce projet n'appartient pas à la filière de la session."))
    if jury.session_id != session.pk:
        raise ValidationError(_("Choisissez un jury de cette session."))
    if not (session.date_debut <= date <= session.date_fin):
        raise ValidationError(_("La date doit être comprise entre le %(date_debut)s et le %(date_fin)s.") % {"date_debut": f"{session.date_debut:%d/%m/%Y}", "date_fin": f"{session.date_fin:%d/%m/%Y}"})
    if session.cloturee:
        raise ValidationError(_("La session est clôturée."))
    if dossier.statut == StatutDossier.SOUTENU:
        raise ValidationError(_("Ce projet est déjà soutenu."))
    if session.planning_publie and not jury.approuve:
        raise ValidationError(_("Le planning est publié : « %(designation)s » doit d'abord être approuvé.") % {"designation": jury.designation})
    reprogrammation = soutenance is not None
    if date < timezone.localdate() and not (reprogrammation and soutenance.date == date):
        raise ValidationError(_("Choisissez une date à venir."))
    if not reprogrammation:
        if Soutenance.objects.filter(dossier=dossier).exists():
            raise ValidationError(_("Ce projet a déjà une soutenance planifiée."))
        soutenance = Soutenance(session=session, dossier=dossier)
    elif soutenance.statut == StatutSoutenance.TENUE:
        raise ValidationError(_("Cette soutenance a déjà eu lieu."))
    ancienne = (soutenance.date, soutenance.heure_debut) if reprogrammation else None
    soutenance.session = session  # une soutenance non tenue peut passer à une autre session
    soutenance.salle, soutenance.jury, soutenance.date, soutenance.heure_debut, soutenance.duree = (
        salle, jury, date, heure, duree)
    spec = SpecConflitSalle() & SpecConflitJury() & SpecConflitEtudiant()
    if not spec.est_satisfaite_par(soutenance):
        raise ValidationError(spec.message)
    if reprogrammation and ancienne != (date, heure):
        soutenance.statut = StatutSoutenance.REPORTEE
    elif soutenance.statut == StatutSoutenance.ANNULEE:
        soutenance.statut = StatutSoutenance.PLANIFIEE
    soutenance.motif = ""
    soutenance.save()
    quand = f"{date:%d/%m/%Y} à {heure:%H:%M}"
    journaliser(acteur, "SOUTENANCE_REPORTEE" if reprogrammation else "SOUTENANCE_PLANIFIEE",
                soutenance.cible_audit, f"{dossier.binome.nom} — {quand}, salle {salle.code}, {jury.designation}")
    if session.planning_publie:
        _notifier_planning([soutenance], "Soutenance reprogrammée" if reprogrammation else "Soutenance planifiée")
    return soutenance, avertissements(soutenance)


@transaction.atomic
def annuler(soutenance, acteur, motif):
    _verifier_planificateur(acteur, soutenance.session)
    motif = (motif or "").strip()
    if not motif:
        raise ValidationError(_("Indiquez le motif de l'annulation."))
    if not soutenance.est_a_venir:
        raise ValidationError(_("Cette soutenance n'est plus à venir."))
    soutenance.statut, soutenance.motif = StatutSoutenance.ANNULEE, motif[:500]
    soutenance.save(update_fields=["statut", "motif"])
    journaliser(acteur, "SOUTENANCE_ANNULEE", soutenance.cible_audit, f"{soutenance.dossier.binome.nom} — {motif}")
    if soutenance.session.planning_publie:
        titre, message = "Soutenance annulée", f"{soutenance.dossier.titre} — {soutenance.date:%d/%m/%Y}. {motif}"
        notifier(soutenance.dossier.etudiants, titre, message, reverse("soutenances:ma_soutenance"), icone="x-circle")
        notifier([*_membres(soutenance), *_incubateur(soutenance)], titre, message, _lien_soutenance(soutenance),
                 icone="x-circle")
    return soutenance


def _membres(soutenance):
    return [p.utilisateur for p in soutenance.jury.participations.select_related("utilisateur")]


def _incubateur(soutenance):
    """Un PFE Startup se planifie avec l'incubateur, qui désigne l'évaluateur du BP/BMC."""
    return list(utilisateurs_avec_role("RESPONSABLE_INCUBATEUR")) if soutenance.est_startup else []


def _notifier_planning(soutenances, titre):
    for s in soutenances:
        quand = f"le {s.date:%d/%m/%Y} à {s.heure_debut:%H:%M}, salle {s.salle.code}"
        notifier(s.dossier.etudiants, f"{titre} : {quand}",
                 f"Jury : {', '.join(f'{p.utilisateur.nom_complet} ({en_francais(p.get_role_jury_display)})' for p in s.jury.membres())}.",
                 reverse("soutenances:ma_soutenance"), icone="presentation-chart-line")
        notifier(_membres(s), f"{titre} : {s.dossier.binome.nom}, {quand}", s.dossier.titre,
                 _lien_soutenance(s), icone="presentation-chart-line")
        notifier(_incubateur(s), f"{titre} (Startup) : {s.dossier.binome.nom}, {quand}",
                 "Désignez l'évaluateur du BP/BMC.", _lien_soutenance(s), icone="rocket-launch")


@transaction.atomic
def publier_planning(session, acteur):
    _verifier_planificateur(acteur, session)
    session = SessionSoutenance.objects.select_for_update().get(pk=session.pk)
    if session.planning_publie:
        raise ValidationError(_("Le planning est déjà publié : chaque modification est notifiée au fur et à mesure."))
    soutenances = list(session.soutenances.exclude(statut=StatutSoutenance.ANNULEE)
                       .select_related("jury", "salle", "dossier__affectation__binome"))
    if not soutenances:
        raise ValidationError(_("Aucune soutenance planifiée dans cette session."))
    non_approuves = {s.jury.designation for s in soutenances if not s.jury.approuve}
    if non_approuves:
        raise ValidationError(_("Jury(s) en attente d'approbation : %(liste)s.") % {"liste": ', '.join(sorted(non_approuves))})
    session.planning_publie, session.date_publication = True, timezone.now()
    session.save(update_fields=["planning_publie", "date_publication"])
    journaliser(acteur, "PLANNING_PUBLIE", session.cible_audit, f"{len(soutenances)} soutenance(s)")
    _notifier_planning(soutenances, "Votre soutenance")
    return session


@transaction.atomic
def constater_absence(soutenance, acteur, observation=""):
    """Le binôme ne s'est pas présenté : la soutenance n'est pas tenue, le cas est signalé au planificateur."""
    _verifier_ouverture_seance(soutenance, acteur)
    observation = (observation or "").strip()
    soutenance.statut = StatutSoutenance.ANNULEE
    soutenance.motif = f"Binôme absent{f' : {observation}' if observation else ''}"[:500]
    soutenance.save(update_fields=["statut", "motif"])
    journaliser(acteur, "SOUTENANCE_NON_TENUE", soutenance.cible_audit,
                f"{soutenance.dossier.binome.nom} — {soutenance.motif}")
    notifier(utilisateurs_avec_droit("soutenance.planifier", soutenance.session.filiere),
             f"Soutenance non tenue : {soutenance.dossier.binome.nom}", soutenance.motif, _lien_soutenance(soutenance),
             icone="exclamation-triangle")
    notifier(soutenance.dossier.etudiants, "Soutenance non tenue",
             f"{soutenance.motif}. Contactez votre responsable de filière.", reverse("soutenances:ma_soutenance"),
             icone="exclamation-triangle")
    return soutenance


def _verifier_ouverture_seance(soutenance, acteur):
    est_president = soutenance.jury.participations.filter(utilisateur=acteur, role_jury=RoleJury.PRESIDENT).exists()
    if not (est_president or acteur.a_droit("soutenance.planifier", soutenance.session.filiere)):
        raise PermissionDenied
    if not soutenance.peut_etre_tenue:
        raise ValidationError(_("La séance ne peut être ouverte qu'à partir de la date de la soutenance."))
    if not soutenance.session.planning_publie:
        raise ValidationError(_("Publiez d'abord le planning de la session."))
    if not soutenance.jury.approuve:
        raise ValidationError(_("La composition du jury a changé : il doit être approuvé avant la séance."))


@transaction.atomic
def marquer_tenue(soutenance, acteur):
    _verifier_ouverture_seance(soutenance, acteur)
    soutenance.statut = StatutSoutenance.TENUE
    soutenance.save(update_fields=["statut"])
    journaliser(acteur, "SOUTENANCE_TENUE", soutenance.cible_audit, soutenance.dossier.binome.nom)
    votants = soutenance.jury.participations.exclude(role_jury=RoleJury.INVITE).select_related("utilisateur")
    notifier([p.utilisateur for p in votants if p.utilisateur_id != acteur.pk],
             f"Évaluation à saisir : {soutenance.dossier.binome.nom}",
             "Notez la soutenance sur la grille, puis validez votre évaluation.",
             reverse("soutenances:evaluer", args=[soutenance.pk]), icone="clipboard-document-check")
    return soutenance


# ============================================================================
# Grilles (patron Composite)
# ============================================================================


def grille_pour(soutenance):
    """Grille déjà utilisée par ce jury ; sinon la plus récente grille validée du type et de l'année du projet."""
    entamee = soutenance.evaluations.select_related("grille").first()
    if entamee is not None:
        return entamee.grille
    campagne = soutenance.dossier.affectation.campagne
    return (GrilleEvaluation.objects.filter(validee=True, type=campagne.type, annee=campagne.annee_universitaire)
            .order_by("-pk").first())


def _verifier_grille_modifiable(grille, acteur):
    if not acteur.a_droit("grille.gerer"):
        raise PermissionDenied
    if grille.validee:
        raise ValidationError(_("La grille est validée : dupliquez-la pour la modifier."))


@transaction.atomic
def ajouter_element(grille, acteur, type_element, libelle, ponderation, note_max=None, parent=None):
    _verifier_grille_modifiable(grille, acteur)
    if parent is not None and (parent.grille_racine_id != grille.pk or parent.type_element != TypeElement.GROUPE):
        raise ValidationError(_("Le parent doit être un groupe de cette grille."))
    if type_element == TypeElement.CRITERE and not note_max:
        raise ValidationError(_("Indiquez la note maximale du critère."))
    freres = grille.elements.filter(parent=parent) if parent else grille.racines()
    element = ElementGrille.objects.create(
        type_element=type_element, libelle=libelle.strip(), ponderation=ponderation,
        note_max=note_max if type_element == TypeElement.CRITERE else None,
        grille=None if parent else grille, grille_racine=grille, parent=parent, ordre=freres.count() + 1)
    journaliser(acteur, "GRILLE_MODIFIEE", grille.cible_audit, f"+ {element.libelle} ({ponderation} %)")
    return element


@transaction.atomic
def supprimer_element(element, acteur):
    grille = element.grille_racine
    _verifier_grille_modifiable(grille, acteur)
    journaliser(acteur, "GRILLE_MODIFIEE", grille.cible_audit, f"− {element.libelle}")
    _supprimer_sous_arbre(element)


def _supprimer_sous_arbre(element):
    """
    Enfants d'abord : sur MySQL, la cascade de Django commence par mettre `parent` à NULL,
    ce que refuse la contrainte {xor} grille/parent.
    """
    for enfant in element.enfants.all():
        _supprimer_sous_arbre(enfant)
    element.delete()


@transaction.atomic
def supprimer_grille(grille, acteur):
    _verifier_grille_modifiable(grille, acteur)
    for racine in grille.racines():
        _supprimer_sous_arbre(racine)
    journaliser(acteur, "GRILLE_MODIFIEE", grille.cible_audit, f"Suppression de {grille}")
    grille.delete()


@transaction.atomic
def valider_grille(grille, acteur):
    _verifier_grille_modifiable(grille, acteur)
    anomalies = grille.anomalies()
    if anomalies:
        raise ValidationError(anomalies)
    grille.validee = True
    grille.save(update_fields=["validee"])
    journaliser(acteur, "GRILLE_VALIDEE", grille.cible_audit, str(grille))
    return grille


@transaction.atomic
def dupliquer_grille(grille, acteur, annee=None):
    if not acteur.a_droit("grille.gerer"):
        raise PermissionDenied
    copie = GrilleEvaluation.objects.create(libelle=f"{grille.libelle} (copie)", annee=annee or grille.annee,
                                            type=grille.type)

    def copier(element, parent=None):
        nouveau = ElementGrille.objects.create(
            type_element=element.type_element, libelle=element.libelle, ponderation=element.ponderation,
            note_max=element.note_max, grille=None if parent else copie, grille_racine=copie, parent=parent,
            ordre=element.ordre)
        for enfant in element.enfants.all():
            copier(enfant, nouveau)

    for racine in grille.racines():
        copier(racine)
    journaliser(acteur, "GRILLE_MODIFIEE", copie.cible_audit, f"Copie de {grille}")
    return copie


# ============================================================================
# Évaluation, délibération, publication
# ============================================================================


def poids_bp_bmc():
    """Part (0 à 1) de la note BP/BMC dans la note finale d'un PFE Startup."""
    return min(ParametrePlateforme.lire_decimal("poids_note_bp_bmc", 25), Decimal(100)) / 100


@transaction.atomic
def enregistrer_bp_bmc(soutenance, acteur, evaluateur, note=None, appreciation="", fiche=None):
    """L'incubateur communique l'évaluateur du BP/BMC, puis sa note et sa fiche au jury."""
    if not acteur.a_droit("incubateur.evaluer"):
        raise PermissionDenied
    soutenance = Soutenance.objects.select_for_update().get(pk=soutenance.pk)
    if not soutenance.est_startup:
        raise ValidationError(_("L'évaluation BP/BMC concerne les PFE Startup."))
    if not soutenance.session.planning_publie or soutenance.statut == StatutSoutenance.ANNULEE:
        raise ValidationError(_("Cette soutenance n'est pas au planning publié."))
    if soutenance.proces_verbal_ou_none() is not None:
        raise ValidationError(_("Le jury a délibéré : l'évaluation BP/BMC est close."))
    evaluateur = (evaluateur or "").strip()
    if not evaluateur:
        raise ValidationError(_("Indiquez l'évaluateur du BP/BMC."))
    if note is not None:
        if not (0 <= Decimal(note) <= 20):
            raise ValidationError(_("La note BP/BMC doit être comprise entre 0 et 20."))
        if soutenance.date > timezone.localdate():
            raise ValidationError(_("Le BP et le BMC sont notés à partir du jour de la soutenance."))
    bp = soutenance.evaluation_bp_bmc_ou_none() or EvaluationBpBmc(soutenance=soutenance)
    if note is None and bp.note is not None:
        raise ValidationError(_("La note est déjà transmise : corrigez-la, mais ne la laissez pas vide."))
    nouvel_evaluateur, nouvelle_note = bp.evaluateur != evaluateur, note is not None and bp.note != note
    bp.evaluateur, bp.appreciation, bp.saisie_par = evaluateur, (appreciation or "").strip(), acteur
    bp.fiche = fiche or bp.fiche
    if nouvelle_note:
        bp.note, bp.date_note = note, timezone.now()
    bp.save()
    binome = soutenance.dossier.binome.nom
    if nouvel_evaluateur:
        journaliser(acteur, "BP_BMC_EVALUATEUR", soutenance.cible_audit, f"{binome} — {evaluateur}")
    if nouvelle_note:
        journaliser(acteur, "BP_BMC_NOTE", soutenance.cible_audit, f"{binome} — {_fr(note)}/20")
        notifier(_membres(soutenance), f"Note BP/BMC transmise : {binome}", f"Évaluateur : {evaluateur}.",
                 _lien_soutenance(soutenance), icone="rocket-launch")
    elif nouvel_evaluateur:
        notifier(_membres(soutenance), f"Évaluateur BP/BMC désigné : {binome}", evaluateur,
                 _lien_soutenance(soutenance), icone="rocket-launch")
    return bp


def participation_de(soutenance, user):
    return soutenance.jury.participations.filter(utilisateur=user).first()


@transaction.atomic
def evaluer(soutenance, acteur, notes, appreciation="", valider=False):
    """`notes` : {critere_id: Decimal}. Brouillon possible ; validée, l'évaluation est figée."""
    soutenance = Soutenance.objects.select_for_update().get(pk=soutenance.pk)
    participation = participation_de(soutenance, acteur)
    if participation is None or not participation.vote:
        raise PermissionDenied
    if soutenance.statut != StatutSoutenance.TENUE:
        raise ValidationError(_("L'évaluation s'ouvre une fois la soutenance déclarée tenue."))
    if soutenance.proces_verbal_ou_none() is not None:
        raise ValidationError(_("Le jury a délibéré : les évaluations sont closes."))
    grille = grille_pour(soutenance)
    if grille is None:
        raise ValidationError(_("Aucune grille d'évaluation validée pour ce type de projet et cette année."))
    evaluation, _creee = Evaluation.objects.get_or_create(soutenance=soutenance, evaluateur=participation,
                                                     defaults={"grille": grille})
    if evaluation.validee:
        raise ValidationError(_("Votre évaluation est déjà validée."))
    criteres = {c.pk: c for c in grille.criteres()}
    for critere_id, valeur in notes.items():
        critere = criteres.get(int(critere_id))
        if critere is None or valeur is None:
            continue
        if not (0 <= Decimal(valeur) <= critere.note_max):
            raise ValidationError(_("« %(libelle)s » : la note doit être comprise entre 0 et %(note_max)s.") % {"libelle": critere.libelle, "note_max": critere.note_max})
        NoteCritere.objects.update_or_create(evaluation=evaluation, critere=critere, defaults={"valeur": valeur})
    evaluation.appreciation = (appreciation or "").strip()
    evaluation.date_evaluation = timezone.now()
    if valider:
        manquants = [c.libelle for pk, c in criteres.items() if not evaluation.notes.filter(critere_id=pk).exists()]
        if manquants:
            raise ValidationError(_("Critères non notés : %(liste)s.") % {"liste": ', '.join(manquants)})
        evaluation.validee = True
    evaluation.save()
    journaliser(acteur, "EVALUATION_VALIDEE" if valider else "EVALUATION_ENREGISTREE", soutenance.cible_audit,
                f"{en_francais(participation.get_role_jury_display)} — {_fr(evaluation.calculer_note_finale())}/20")
    if valider:
        president = soutenance.jury.president()
        if president and president.pk != acteur.pk and etat_deliberation(soutenance)["prete"]:
            notifier([president], f"Délibération possible : {soutenance.dossier.binome.nom}",
                     "Toutes les évaluations sont validées.", _lien_soutenance(soutenance), icone="scale")
    return evaluation


def etat_deliberation(soutenance):
    votants = list(soutenance.jury.participations.exclude(role_jury=RoleJury.INVITE).select_related("utilisateur"))
    validees = {e.evaluateur_id: e for e in soutenance.evaluations.filter(validee=True)}
    bp = soutenance.evaluation_bp_bmc_ou_none() if soutenance.est_startup else None
    attend_bp_bmc = soutenance.est_startup and poids_bp_bmc() > 0 and (bp is None or bp.note is None)
    return {
        "votants": votants, "validees": validees,
        "manquants": [p.utilisateur for p in votants if p.pk not in validees],
        "bp_bmc": bp, "attend_bp_bmc": attend_bp_bmc,
        "prete": bool(votants) and all(p.pk in validees for p in votants) and not attend_bp_bmc,
    }


def note_finale(soutenance, etat):
    """Moyenne du jury, combinée à la note BP/BMC de l'incubateur pour un PFE Startup."""
    note = note_du_jury(etat["validees"].values())
    if note is not None and etat["bp_bmc"] is not None and etat["bp_bmc"].note is not None:
        poids = poids_bp_bmc()
        note = arrondir(note * (1 - poids) + etat["bp_bmc"].note * poids)
    return note


@transaction.atomic
def deliberer(soutenance, acteur, decisions="", corrections="", date_limite=None):
    """Le président arrête la note, consigne les corrections éventuelles et signe le procès-verbal."""
    soutenance = Soutenance.objects.select_for_update().select_related("session", "dossier").get(pk=soutenance.pk)
    if not soutenance.jury.participations.filter(utilisateur=acteur, role_jury=RoleJury.PRESIDENT).exists():
        raise PermissionDenied
    if soutenance.proces_verbal_ou_none() is not None:
        raise ValidationError(_("Le procès-verbal est déjà établi."))
    etat = etat_deliberation(soutenance)
    if etat["manquants"]:
        raise ValidationError(_("Évaluations manquantes : %(liste)s.") % {"liste": ', '.join(u.nom_complet for u in etat['manquants'])})
    if not etat["prete"]:
        raise ValidationError(_("La note BP/BMC de l'incubateur est attendue avant la délibération."))
    corrections = (corrections or "").strip()
    if corrections:
        if date_limite is None:
            raise ValidationError(_("Indiquez la date limite de dépôt du rapport corrigé."))
        if date_limite < timezone.localdate():
            raise ValidationError(_("La date limite des corrections est déjà passée."))
    note = note_finale(soutenance, etat)
    mention = mention_pour(note)
    for etudiant in soutenance.dossier.etudiants:
        ResultatFinal.objects.update_or_create(soutenance=soutenance, etudiant=etudiant,
                                               defaults={"note_finale": note, "mention": mention})
    pv = ProcesVerbal(soutenance=soutenance, reference=prochaine_reference("FSEI/PV", ProcesVerbal),
                      decisions=(decisions or "").strip() or f"Le jury déclare le projet soutenu avec la note de "
                                                              f"{_fr(note)}/20 (mention {mention}).",
                      corrections=corrections, date_limite_corrections=date_limite if corrections else None,
                      note_jury=note, redige_par=acteur)
    pv.save()
    if corrections:
        _demander_rapport_corrige(soutenance, pv, acteur)
    pv.document = GenerateurPV().generer(pv, acteur)
    pv.save(update_fields=["document"])
    Signature.objects.create(document=pv.document, signataire=acteur, qualite="Président du jury")
    DossierProjet.objects.filter(pk=soutenance.dossier_id).update(statut=StatutDossier.SOUTENU)
    journaliser(acteur, "DELIBERATION", soutenance.cible_audit, f"{pv.reference} — {_fr(note)}/20 ({mention})")
    notifier(utilisateurs_avec_droit("notes.publier", soutenance.session.filiere),
             f"Résultat à publier : {soutenance.dossier.binome.nom}", f"{pv.reference} — {soutenance.session}",
             reverse("soutenances:publication_notes"), icone="clipboard-document-check")
    notifier([u for u in _membres(soutenance) if u.pk != acteur.pk], f"Procès-verbal établi : {soutenance.dossier.binome.nom}",
             pv.reference, _lien_soutenance(soutenance), icone="document-check")
    return pv


def _demander_rapport_corrige(soutenance, pv, acteur):
    """Le rapport final repasse « à corriger » : dépôt par le binôme, validation par l'encadrant, puis bibliothèque."""
    dossier = soutenance.dossier
    rapport = dossier.rapport_final()
    if rapport is None:
        raise ValidationError(_("Ce projet n'a pas de livrable « rapport final » : l'encadrant doit d'abord le créer."))
    rapport.statut, rapport.date_limite = StatutLivrable.A_CORRIGER, pv.date_limite_corrections
    rapport.save(update_fields=["statut", "date_limite"])
    Commentaire.objects.create(livrable=rapport, version=rapport.derniere_version(), auteur=acteur,
                               texte=f"Jury — corrections demandées : {pv.corrections}")
    notifier([*dossier.etudiants, *dossier.encadrants()],
             f"Corrections du rapport à déposer avant le {pv.date_limite_corrections:%d/%m/%Y}", pv.corrections,
             reverse("suivi:livrable", args=[rapport.pk]), icone="pencil-square")


@transaction.atomic
def publier_resultats(session, acteur):
    if not acteur.a_droit("notes.publier", session.filiere):
        raise PermissionDenied
    resultats = list(ResultatFinal.objects.filter(soutenance__session=session, publie=False)
                     .select_related("etudiant", "soutenance"))
    if not resultats:
        raise ValidationError(_("Aucun résultat délibéré en attente de publication dans cette session."))
    maintenant = timezone.now()
    for r in resultats:
        r.publie, r.date_publication = True, maintenant
        r.save(update_fields=["publie", "date_publication"])
        notifier([r.etudiant], "Résultat de votre soutenance publié",
                 f"Note : {_fr(r.note_finale)}/20 — mention {r.mention}.", reverse("soutenances:ma_soutenance"),
                 icone="trophy")
    journaliser(acteur, "RESULTATS_PUBLIES", session.cible_audit, f"{len(resultats)} résultat(s)")
    return resultats
