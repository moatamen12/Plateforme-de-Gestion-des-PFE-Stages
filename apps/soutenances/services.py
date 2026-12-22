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

from apps.accounts.rbac import utilisateurs_avec_droit
from apps.core.audit import journaliser
from apps.core.models import Signature
from apps.notifications.services import notifier
from apps.stages.constructeur import prochaine_reference
from apps.stages.models import mention_pour
from apps.suivi.models import DossierProjet, StatutDossier

from .calcul import note_du_jury
from .generateurs import GenerateurPV
from .models import (
    ElementGrille,
    Evaluation,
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
    session.save()
    journaliser(acteur, "SESSION_CREEE" if creation else "SESSION_MODIFIEE", session.cible_audit, str(session))
    return session


@transaction.atomic
def constituer_jury(session, designation, membres, acteur, jury=None):
    """`membres` : [(utilisateur, role)]. Modifier un jury approuvé lui retire son approbation."""
    _verifier_planificateur(acteur, session)
    membres = [(u, r) for u, r in membres if u is not None]
    utilisateurs = [u.pk for u, _ in membres]
    if len(set(utilisateurs)) != len(utilisateurs):
        raise ValidationError("Un même enseignant figure deux fois dans le jury.")
    if sum(1 for _, r in membres if r == RoleJury.PRESIDENT) != 1:
        raise ValidationError("Le jury compte un et un seul président.")
    from apps.core.models import ParametrePlateforme

    minimum = ParametrePlateforme.lire_entier("taille_min_jury", 2)
    if sum(1 for _, r in membres if r != RoleJury.INVITE) < minimum:
        raise ValidationError(f"Un jury compte au moins {minimum} membres votants.")
    creation = jury is None
    if creation:
        jury = Jury.objects.create(session=session, designation=designation.strip())
    else:
        if jury.soutenances.filter(statut=StatutSoutenance.TENUE).exists():
            raise ValidationError("Ce jury a déjà siégé : sa composition est figée.")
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
                f"{jury.designation} : " + ", ".join(f"{u.nom_complet} ({RoleJury(r).label})" for u, r in membres))
    notifier(utilisateurs_avec_droit("jury.approuver", session.filiere), f"Jury à approuver : {jury.designation}",
             f"{session} — {len(membres)} membres.", reverse("soutenances:jurys_a_approuver"), icone="user-group")
    return jury


@transaction.atomic
def approuver_jury(jury, acteur):
    jury = Jury.objects.select_for_update().select_related("session__filiere").get(pk=jury.pk)
    if not acteur.a_droit("jury.approuver", jury.session.filiere):
        raise PermissionDenied
    if jury.approuve:
        raise ValidationError("Ce jury est déjà approuvé.")
    if not jury.est_complet():
        raise ValidationError("Le jury est incomplet : vérifiez le nombre de membres et le président.")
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
        resultat.append(f"L'encadrant ({d.encadrant.nom_complet}) ne fait pas partie du jury.")
    rapport = d.rapport_final()
    if rapport is None or rapport.statut != "VALIDE":
        resultat.append("Le rapport final n'est pas encore validé par l'encadrant.")
    if not soutenance.jury.approuve:
        resultat.append("Le jury n'est pas encore approuvé par le chef de département.")
    return resultat


@transaction.atomic
def planifier(session, dossier, salle, jury, date, heure, duree, acteur, soutenance=None):
    """Planifie (ou reprogramme) la soutenance d'un dossier ; renvoie (soutenance, avertissements)."""
    _verifier_planificateur(acteur, session)
    dossier = DossierProjet.objects.select_for_update().get(pk=dossier.pk)
    if dossier.affectation.sujet.filiere_id != session.filiere_id:
        raise ValidationError("Ce projet n'appartient pas à la filière de la session.")
    if jury.session_id != session.pk:
        raise ValidationError("Choisissez un jury de cette session.")
    if not (session.date_debut <= date <= session.date_fin):
        raise ValidationError(f"La date doit être comprise entre le {session.date_debut:%d/%m/%Y} et le "
                              f"{session.date_fin:%d/%m/%Y}.")
    if session.cloturee:
        raise ValidationError("La session est clôturée.")
    reprogrammation = soutenance is not None
    if not reprogrammation:
        if Soutenance.objects.filter(dossier=dossier).exists():
            raise ValidationError("Ce projet a déjà une soutenance planifiée.")
        soutenance = Soutenance(session=session, dossier=dossier)
    elif soutenance.statut == StatutSoutenance.TENUE:
        raise ValidationError("Cette soutenance a déjà eu lieu.")
    ancienne = (soutenance.date, soutenance.heure_debut) if reprogrammation else None
    soutenance.salle, soutenance.jury, soutenance.date, soutenance.heure_debut, soutenance.duree = (
        salle, jury, date, heure, duree)
    spec = SpecConflitSalle() & SpecConflitJury() & SpecConflitEtudiant()
    if not spec.est_satisfaite_par(soutenance):
        raise ValidationError(spec.message)
    if reprogrammation and ancienne != (date, heure):
        soutenance.statut = StatutSoutenance.REPORTEE
    elif soutenance.statut == StatutSoutenance.ANNULEE:
        soutenance.statut = StatutSoutenance.PLANIFIEE
    soutenance.save()
    quand = f"{date:%d/%m/%Y} à {heure:%H:%M}"
    journaliser(acteur, "SOUTENANCE_REPORTEE" if reprogrammation else "SOUTENANCE_PLANIFIEE",
                soutenance.cible_audit, f"{dossier.binome.nom} — {quand}, salle {salle.code}, {jury.designation}")
    if session.planning_publie:
        _notifier_planning([soutenance], "Soutenance reprogrammée" if reprogrammation else "Soutenance planifiée")
    return soutenance, avertissements(soutenance)


@transaction.atomic
def annuler(soutenance, acteur):
    _verifier_planificateur(acteur, soutenance.session)
    if soutenance.statut == StatutSoutenance.TENUE:
        raise ValidationError("Cette soutenance a déjà eu lieu.")
    soutenance.statut = StatutSoutenance.ANNULEE
    soutenance.save(update_fields=["statut"])
    journaliser(acteur, "SOUTENANCE_ANNULEE", soutenance.cible_audit, soutenance.dossier.binome.nom)
    if soutenance.session.planning_publie:
        notifier([*soutenance.dossier.etudiants, *_membres(soutenance)], "Soutenance annulée",
                 f"{soutenance.dossier.titre} — {soutenance.date:%d/%m/%Y}.", _lien_soutenance(soutenance),
                 icone="x-circle")
    return soutenance


def _membres(soutenance):
    return [p.utilisateur for p in soutenance.jury.participations.select_related("utilisateur")]


def _notifier_planning(soutenances, titre):
    for s in soutenances:
        quand = f"le {s.date:%d/%m/%Y} à {s.heure_debut:%H:%M}, salle {s.salle.code}"
        notifier(s.dossier.etudiants, f"{titre} : {quand}",
                 f"Jury : {', '.join(f'{p.utilisateur.nom_complet} ({p.get_role_jury_display()})' for p in s.jury.membres())}.",
                 reverse("soutenances:ma_soutenance"), icone="presentation-chart-line")
        notifier(_membres(s), f"{titre} : {s.dossier.binome.nom}, {quand}", s.dossier.titre,
                 _lien_soutenance(s), icone="presentation-chart-line")


@transaction.atomic
def publier_planning(session, acteur):
    _verifier_planificateur(acteur, session)
    session = SessionSoutenance.objects.select_for_update().get(pk=session.pk)
    soutenances = list(session.soutenances.exclude(statut=StatutSoutenance.ANNULEE)
                       .select_related("jury", "salle", "dossier__affectation__binome"))
    if not soutenances:
        raise ValidationError("Aucune soutenance planifiée dans cette session.")
    non_approuves = {s.jury.designation for s in soutenances if not s.jury.approuve}
    if non_approuves:
        raise ValidationError(f"Jury(s) en attente d'approbation : {', '.join(sorted(non_approuves))}.")
    session.planning_publie, session.date_publication = True, timezone.now()
    session.save(update_fields=["planning_publie", "date_publication"])
    journaliser(acteur, "PLANNING_PUBLIE", session.cible_audit, f"{len(soutenances)} soutenance(s)")
    _notifier_planning(soutenances, "Votre soutenance")
    return session


@transaction.atomic
def marquer_tenue(soutenance, acteur):
    est_president = soutenance.jury.participations.filter(utilisateur=acteur, role_jury=RoleJury.PRESIDENT).exists()
    if not (est_president or acteur.a_droit("soutenance.planifier", soutenance.session.filiere)):
        raise PermissionDenied
    if not soutenance.peut_etre_tenue:
        raise ValidationError("La soutenance ne peut être déclarée tenue qu'à partir de sa date.")
    if not soutenance.session.planning_publie:
        raise ValidationError("Publiez d'abord le planning de la session.")
    soutenance.statut = StatutSoutenance.TENUE
    soutenance.save(update_fields=["statut"])
    journaliser(acteur, "SOUTENANCE_TENUE", soutenance.cible_audit, soutenance.dossier.binome.nom)
    notifier([u for u in _membres(soutenance) if u.pk != acteur.pk], f"Évaluation à saisir : {soutenance.dossier.binome.nom}",
             "Notez la soutenance sur la grille, puis validez votre évaluation.",
             reverse("soutenances:evaluer", args=[soutenance.pk]), icone="clipboard-document-check")
    return soutenance


# ============================================================================
# Grilles (patron Composite)
# ============================================================================


def grille_pour(soutenance):
    """Grille validée de l'année et du type du projet (la plus récente)."""
    campagne = soutenance.dossier.affectation.campagne
    return (GrilleEvaluation.objects.filter(validee=True, type=campagne.type, annee=campagne.annee_universitaire)
            .order_by("-pk").first())


def _verifier_grille_modifiable(grille, acteur):
    if not acteur.a_droit("grille.gerer"):
        raise PermissionDenied
    if grille.validee:
        raise ValidationError("La grille est validée : dupliquez-la pour la modifier.")


@transaction.atomic
def ajouter_element(grille, acteur, type_element, libelle, ponderation, note_max=None, parent=None):
    _verifier_grille_modifiable(grille, acteur)
    if parent is not None and (parent.grille_racine_id != grille.pk or parent.type_element != TypeElement.GROUPE):
        raise ValidationError("Le parent doit être un groupe de cette grille.")
    if type_element == TypeElement.CRITERE and not note_max:
        raise ValidationError("Indiquez la note maximale du critère.")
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
    element.delete()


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
        raise ValidationError("L'évaluation s'ouvre une fois la soutenance déclarée tenue.")
    if soutenance.proces_verbal_ou_none() is not None:
        raise ValidationError("Le jury a délibéré : les évaluations sont closes.")
    grille = grille_pour(soutenance)
    if grille is None:
        raise ValidationError("Aucune grille d'évaluation validée pour ce type de projet et cette année.")
    evaluation, _ = Evaluation.objects.get_or_create(soutenance=soutenance, evaluateur=participation,
                                                     defaults={"grille": grille})
    if evaluation.validee:
        raise ValidationError("Votre évaluation est déjà validée.")
    criteres = {c.pk: c for c in grille.criteres()}
    for critere_id, valeur in notes.items():
        critere = criteres.get(int(critere_id))
        if critere is None or valeur is None:
            continue
        if not (0 <= Decimal(valeur) <= critere.note_max):
            raise ValidationError(f"« {critere.libelle} » : la note doit être comprise entre 0 et {critere.note_max}.")
        NoteCritere.objects.update_or_create(evaluation=evaluation, critere=critere, defaults={"valeur": valeur})
    evaluation.appreciation = (appreciation or "").strip()
    evaluation.date_evaluation = timezone.now()
    if valider:
        manquants = [c.libelle for pk, c in criteres.items() if not evaluation.notes.filter(critere_id=pk).exists()]
        if manquants:
            raise ValidationError(f"Critères non notés : {', '.join(manquants)}.")
        evaluation.validee = True
    evaluation.save()
    journaliser(acteur, "EVALUATION_VALIDEE" if valider else "EVALUATION_ENREGISTREE", soutenance.cible_audit,
                f"{participation.get_role_jury_display()} — {evaluation.calculer_note_finale() or '…'}/20")
    if valider:
        president = soutenance.jury.president()
        if president and president.pk != acteur.pk and etat_deliberation(soutenance)["prete"]:
            notifier([president], f"Délibération possible : {soutenance.dossier.binome.nom}",
                     "Toutes les évaluations sont validées.", _lien_soutenance(soutenance), icone="scale")
    return evaluation


def etat_deliberation(soutenance):
    votants = list(soutenance.jury.participations.exclude(role_jury=RoleJury.INVITE).select_related("utilisateur"))
    validees = {e.evaluateur_id: e for e in soutenance.evaluations.filter(validee=True)}
    return {
        "votants": votants, "validees": validees,
        "manquants": [p.utilisateur for p in votants if p.pk not in validees],
        "prete": bool(votants) and all(p.pk in validees for p in votants),
    }


@transaction.atomic
def deliberer(soutenance, acteur, decisions=""):
    soutenance = Soutenance.objects.select_for_update().select_related("session", "dossier").get(pk=soutenance.pk)
    if not soutenance.jury.participations.filter(utilisateur=acteur, role_jury=RoleJury.PRESIDENT).exists():
        raise PermissionDenied
    if soutenance.proces_verbal_ou_none() is not None:
        raise ValidationError("Le procès-verbal est déjà établi.")
    etat = etat_deliberation(soutenance)
    if not etat["prete"]:
        raise ValidationError(f"Évaluations manquantes : {', '.join(u.nom_complet for u in etat['manquants'])}.")
    note = note_du_jury(etat["validees"].values())
    mention = mention_pour(note)
    for etudiant in soutenance.dossier.etudiants:
        ResultatFinal.objects.update_or_create(soutenance=soutenance, etudiant=etudiant,
                                               defaults={"note_finale": note, "mention": mention})
    pv = ProcesVerbal(soutenance=soutenance, reference=prochaine_reference("FSEI/PV", ProcesVerbal),
                      decisions=(decisions or "").strip() or f"Le jury déclare le projet soutenu avec la note de "
                                                              f"{note}/20 (mention {mention}).",
                      note_jury=note, redige_par=acteur)
    pv.save()
    pv.document = GenerateurPV().generer(pv, acteur)
    pv.save(update_fields=["document"])
    Signature.objects.create(document=pv.document, signataire=acteur, qualite="Président du jury")
    DossierProjet.objects.filter(pk=soutenance.dossier_id).update(statut=StatutDossier.SOUTENU)
    journaliser(acteur, "DELIBERATION", soutenance.cible_audit, f"{pv.reference} — {note}/20 ({mention})")
    notifier(utilisateurs_avec_droit("notes.publier", soutenance.session.filiere),
             f"Résultat à publier : {soutenance.dossier.binome.nom}", f"{pv.reference} — {soutenance.session}",
             reverse("soutenances:publication_notes"), icone="clipboard-document-check")
    notifier([u for u in _membres(soutenance) if u.pk != acteur.pk], f"Procès-verbal établi : {soutenance.dossier.binome.nom}",
             pv.reference, _lien_soutenance(soutenance), icone="document-check")
    return pv


@transaction.atomic
def publier_resultats(session, acteur):
    if not acteur.a_droit("notes.publier", session.filiere):
        raise PermissionDenied
    resultats = list(ResultatFinal.objects.filter(soutenance__session=session, publie=False)
                     .select_related("etudiant", "soutenance"))
    if not resultats:
        raise ValidationError("Aucun résultat délibéré en attente de publication dans cette session.")
    maintenant = timezone.now()
    for r in resultats:
        r.publie, r.date_publication = True, maintenant
        r.save(update_fields=["publie", "date_publication"])
        notifier([r.etudiant], "Résultat de votre soutenance publié",
                 f"Note : {r.note_finale}/20 — mention {r.mention}.", reverse("soutenances:ma_soutenance"),
                 icone="trophy")
    journaliser(acteur, "RESULTATS_PUBLIES", session.cible_audit, f"{len(resultats)} résultat(s)")
    return resultats
