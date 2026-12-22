"""
Vues des soutenances : planification (sessions, salles, jurys, planning),
déroulement (évaluation, délibération, procès-verbal), incubateur (BP/BMC),
publication des résultats, grilles d'évaluation et page de l'étudiant.

Les vues contrôlent l'accès puis délèguent aux services ; une ValidationError
métier devient un message d'erreur.
"""

from itertools import groupby

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.accounts import rbac
from apps.accounts.models import Enseignant, Etudiant
from apps.accounts.permissions import permission_requise
from apps.core.documents import enregistrer_document, reponse_document
from apps.core.models import JournalAudit, ParametrePlateforme
from apps.core.vues import executer, profil_requis
from apps.suivi.models import DossierProjet, StatutDossier
from apps.suivi.views import role_sur as role_sur_dossier

from . import services
from .forms import (
    BpBmcForm,
    DeliberationForm,
    ElementForm,
    EvaluationForm,
    GrilleForm,
    JuryForm,
    MotifAnnulationForm,
    PlanificationForm,
    ReprogrammationForm,
    SalleForm,
    SessionForm,
)
from .generateurs import GenerateurPV
from .models import (
    ElementGrille,
    GrilleEvaluation,
    Jury,
    ResultatFinal,
    RoleJury,
    Salle,
    SessionSoutenance,
    Soutenance,
    StatutSoutenance,
)

# ============================================================================
# Accès
# ============================================================================


def _charger(qs):
    return qs.select_related("session__filiere", "salle", "jury", "dossier__affectation__sujet",
                             "dossier__affectation__binome", "dossier__affectation__campagne", "dossier__encadrant",
                             "proces_verbal", "evaluation_bp_bmc").prefetch_related("jury__participations__utilisateur")


def roles_sur(user, soutenance):
    """Sous-ensemble de {planificateur, publication, approbation, jury, president, incubateur, encadrant}."""
    filiere = soutenance.session.filiere
    roles = {role for role, code in [("planificateur", "soutenance.planifier"), ("publication", "notes.publier"),
                                     ("approbation", "jury.approuver")] if user.a_droit(code, filiere)}
    if not roles and not soutenance.session.planning_publie:
        return set()  # rien n'est communiqué avant la publication du planning
    participation = services.participation_de(soutenance, user)
    if participation is not None:
        roles.add("jury")
        if participation.role_jury == RoleJury.PRESIDENT:
            roles.add("president")
    if soutenance.dossier.est_encadrant(user):
        roles.add("encadrant")
    if soutenance.est_startup and user.a_droit("incubateur.evaluer"):
        roles.add("incubateur")
    return roles


def _soutenance(request, pk):
    s = get_object_or_404(_charger(Soutenance.objects), pk=pk)
    roles = roles_sur(request.user, s)
    if not roles:
        raise PermissionDenied
    return s, roles


def _session(request, pk):
    session = get_object_or_404(SessionSoutenance.objects.select_related("filiere"), pk=pk)
    if not request.user.a_droit("soutenance.planifier", session.filiere):
        raise PermissionDenied
    return session


def _erreurs(request, form):
    for erreurs in form.errors.values():
        for e in erreurs:
            messages.error(request, e)


# ============================================================================
# Planification
# ============================================================================


@permission_requise("soutenance.planifier")
def sessions(request):
    filieres = rbac.filieres_couvertes(request.user, "soutenance.planifier")
    qs = SessionSoutenance.objects.filter(filiere__in=filieres).select_related("filiere").annotate(
        nb=Count("soutenances", filter=~Q(soutenances__statut=StatutSoutenance.ANNULEE), distinct=True),
        nb_jurys=Count("jurys", distinct=True),
        nb_a_approuver=Count("jurys", filter=Q(jurys__approuve=False), distinct=True))
    return render(request, "soutenances/planning/sessions.html", {"sessions": qs, "nb_salles": Salle.objects.count()})


@permission_requise("soutenance.planifier")
def editer_session(request, pk=None):
    session = _session(request, pk) if pk else SessionSoutenance(
        annee_universitaire=ParametrePlateforme.lire("annee_universitaire"))
    form = SessionForm(request.POST or None, instance=session,
                       filieres=rbac.filieres_couvertes(request.user, "soutenance.planifier"))
    if pk:
        form.fields["filiere"].disabled = True
    if request.method == "POST" and form.is_valid():
        try:
            session = services.enregistrer_session(form.save(commit=False), request.user)
        except ValidationError as e:
            form.add_error(None, e.messages)
        else:
            messages.success(request, _("Session enregistrée."))
            return redirect("soutenances:session", session.pk)
    return render(request, "soutenances/planning/session_form.html", {"form": form, "session": session})


def _projets_a_planifier(session):
    """Projets de la filière sans soutenance (à planifier) et projets dont la soutenance n'a pas eu lieu."""
    dossiers = (DossierProjet.objects.filter(affectation__sujet__filiere=session.filiere)
                .exclude(statut=StatutDossier.SOUTENU).charges())
    return (dossiers.filter(soutenance__isnull=True),
            _charger(Soutenance.objects.filter(dossier__in=dossiers, statut=StatutSoutenance.ANNULEE)))


@permission_requise("soutenance.planifier")
def session(request, pk):
    se = _session(request, pk)
    a_planifier, a_reprogrammer = _projets_a_planifier(se)
    form = PlanificationForm(request.POST or None, session=se, dossiers=a_planifier,
                             initial={"dossier": request.GET.get("projet"), "date": max(se.date_debut, timezone.localdate()),
                                      "heure": "09:00"})
    if request.method == "POST" and form.is_valid():
        c = form.cleaned_data
        try:
            _s, avertissements = services.planifier(se, c["dossier"], c["salle"], c["jury"], c["date"], c["heure"],
                                                    c["duree"], request.user)
        except ValidationError as e:
            form.add_error(None, e.messages)
        else:
            messages.success(request, _("Soutenance planifiée."))
            for a in avertissements:
                messages.warning(request, a)
            return redirect("soutenances:session", pk)
    soutenances = list(_charger(se.soutenances.exclude(statut=StatutSoutenance.ANNULEE)))
    jurys = se.jurys.prefetch_related("participations__utilisateur")
    return render(request, "soutenances/planning/session.html", {
        "session": se, "form": form, "jours": [(j, list(g)) for j, g in groupby(soutenances, key=lambda s: s.date)],
        "nb": len(soutenances), "jurys": jurys, "nb_jurys_a_approuver": sum(not s.jury.approuve for s in soutenances),
        "a_planifier": [{"d": d, "rapport": d.rapport_final()} for d in a_planifier],
        "a_reprogrammer": a_reprogrammer, "salles": Salle.objects.exists(),
        "terminee": se.date_fin < timezone.localdate(),
    })


@require_POST
@permission_requise("soutenance.planifier")
def publier_planning(request, pk):
    se = _session(request, pk)
    executer(request, lambda: services.publier_planning(se, request.user),
             _("Planning publié : étudiants, jurys et incubateur sont notifiés."))
    return redirect("soutenances:session", pk)


@require_POST
@permission_requise("soutenance.planifier")
def cloturer_session(request, pk):
    se = _session(request, pk)
    executer(request, lambda: services.cloturer_session(se, request.user), _("Session clôturée."))
    return redirect("soutenances:session", pk)


@permission_requise("soutenance.planifier")
def salles(request, pk=None):
    salle = get_object_or_404(Salle, pk=pk) if pk else None
    form = SalleForm(request.POST or None, instance=salle)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, _("Salle enregistrée."))
        return redirect("soutenances:salles")
    return render(request, "soutenances/planning/salles.html", {
        "form": form, "salle": salle, "salles": Salle.objects.annotate(nb=Count("soutenances"))})


@permission_requise("soutenance.planifier")
def editer_jury(request, session_pk=None, pk=None):
    jury = get_object_or_404(Jury.objects.select_related("session__filiere"), pk=pk) if pk else None
    se = _session(request, jury.session_id if jury else session_pk)
    form = JuryForm(request.POST or None, jury=jury)
    if request.method == "POST" and form.is_valid():
        try:
            services.constituer_jury(se, form.cleaned_data["designation"], form.membres(), request.user, jury)
        except ValidationError as e:
            form.add_error(None, e.messages)
        else:
            messages.success(request, _("Jury enregistré : il est transmis pour approbation."))
            return redirect("soutenances:session", se.pk)
    return render(request, "soutenances/planning/jury_form.html", {"form": form, "jury": jury, "session": se})


# ============================================================================
# Approbation des jurys
# ============================================================================


@permission_requise("jury.approuver")
def jurys_a_approuver(request):
    filieres = rbac.filieres_couvertes(request.user, "jury.approuver")
    qs = (Jury.objects.filter(session__filiere__in=filieres).select_related("session__filiere", "approuve_par")
          .prefetch_related("participations__utilisateur", "soutenances__dossier__affectation__binome",
                            "soutenances__dossier__encadrant"))
    return render(request, "soutenances/jurys_a_approuver.html", {
        "jurys": qs.filter(approuve=False), "approuves": qs.filter(approuve=True).order_by("-date_approbation")[:10]})


@require_POST
@permission_requise("jury.approuver")
def approuver_jury(request, pk):
    jury = get_object_or_404(Jury, pk=pk)
    executer(request, lambda: services.approuver_jury(jury, request.user), _("« %(designation)s » est approuvé.") % {"designation": jury.designation})
    return redirect("soutenances:jurys_a_approuver")


# ============================================================================
# Fiche d'une soutenance
# ============================================================================


@login_required
def soutenance(request, pk):
    if isinstance(request.user.profil, Etudiant):
        return redirect("soutenances:ma_soutenance")
    s, roles = _soutenance(request, pk)
    pv = s.proces_verbal_ou_none()
    participation = services.participation_de(s, request.user) if "jury" in roles else None
    mon_evaluation = s.evaluations.filter(evaluateur=participation).first() if participation else None
    etat = services.etat_deliberation(s)
    # Avant la délibération, seul le président voit les notes déjà validées ; chacun note en indépendance.
    voit_notes = "president" in roles or (pv is not None and roles - {"encadrant", "incubateur"})
    lignes = [{"p": p, "evaluation": etat["validees"].get(p.pk),
               "note": etat["validees"][p.pk].note_finale if voit_notes and p.pk in etat["validees"] else None}
              for p in s.jury.membres()]
    planificateur = "planificateur" in roles
    return render(request, "soutenances/soutenance.html", {
        "s": s, "d": s.dossier, "roles": roles, "pv": pv, "etat": etat, "lignes": lignes,
        "rapport": s.dossier.rapport_final(), "voit_dossier": role_sur_dossier(request.user, s.dossier) is not None,
        "resultats": s.resultats.select_related("etudiant") if pv and roles - {"incubateur"} else [],
        "voit_pv": pv is not None and _peut_lire_pv(s, roles),
        "a_evaluer": participation is not None and participation.vote and s.statut == StatutSoutenance.TENUE
        and pv is None and not (mon_evaluation and mon_evaluation.validee),
        "mon_evaluation": mon_evaluation,
        "peut_ouvrir": s.peut_etre_tenue and s.session.planning_publie and s.jury.approuve
        and roles & {"president", "planificateur"},
        "avertissements": services.avertissements(s) if planificateur and s.est_a_venir else [],
        "form_reprogrammer": ReprogrammationForm(soutenance=s) if planificateur and _reprogrammable(s) else None,
        "form_annuler": MotifAnnulationForm() if planificateur and s.est_a_venir else None,
        "form_deliberer": DeliberationForm() if "president" in roles and pv is None and etat["prete"] else None,
        "note_provisoire": services.note_finale(s, etat) if "president" in roles and pv is None and etat["prete"] else None,
        "form_bp_bmc": BpBmcForm(soutenance=s) if "incubateur" in roles and pv is None
        and s.statut != StatutSoutenance.ANNULEE else None,
        "voit_bp_bmc": roles != {"encadrant"},
        "poids_bp_bmc": int(services.poids_bp_bmc() * 100),
        # Sans les évaluations : leurs détails révéleraient les notes individuelles avant la délibération
        "historique": JournalAudit.objects.filter(cible=s.cible_audit).exclude(action__startswith="EVALUATION_")
        .select_related("utilisateur")[:12]
        if planificateur else [],
    })


def _reprogrammable(s):
    return s.statut != StatutSoutenance.TENUE and s.dossier.statut != StatutDossier.SOUTENU


@require_POST
@login_required
def reprogrammer(request, pk):
    s, _roles = _soutenance(request, pk)
    form = ReprogrammationForm(request.POST, soutenance=s)
    if form.is_valid():
        c = form.cleaned_data

        def action():
            _s, avertissements = services.planifier(c["jury"].session, s.dossier, c["salle"], c["jury"], c["date"],
                                                    c["heure"], c["duree"], request.user, soutenance=s)
            for a in avertissements:
                messages.warning(request, a)

        executer(request, action, _("Soutenance reprogrammée."))
    else:
        _erreurs(request, form)
    return redirect("soutenances:soutenance", pk)


@require_POST
@login_required
def action_soutenance(request, pk, action):
    s, _roles = _soutenance(request, pk)
    if action == "annuler":
        executer(request, lambda: services.annuler(s, request.user, request.POST.get("motif", "")),
                 _("Soutenance annulée : les personnes concernées sont notifiées."))
    elif action == "tenue":
        executer(request, lambda: services.marquer_tenue(s, request.user),
                 _("Séance ouverte : les membres du jury peuvent noter."))
    elif action == "absence":
        executer(request, lambda: services.constater_absence(s, request.user, request.POST.get("observation", "")),
                 _("Absence consignée : le responsable du planning est prévenu."))
    else:
        raise Http404
    return redirect("soutenances:soutenance", pk)


# ============================================================================
# Jury : évaluation, délibération, procès-verbal
# ============================================================================


@login_required
@profil_requis(Enseignant)
def mes_soutenances(request):
    qs = _charger(Soutenance.objects.filter(session__planning_publie=True).filter(
        Q(jury__participations__utilisateur=request.user) | Q(dossier__encadrant=request.profil)
        | Q(dossier__co_encadrant=request.profil)).distinct())
    lignes = []
    for s in qs:
        p = next((p for p in s.jury.participations.all() if p.utilisateur_id == request.user.pk), None)
        evaluation = s.evaluations.filter(evaluateur=p).first() if p else None
        lignes.append({
            "s": s, "p": p, "evaluation": evaluation,
            "a_evaluer": p is not None and p.vote and s.statut == StatutSoutenance.TENUE
            and s.proces_verbal_ou_none() is None and not (evaluation and evaluation.validee)})
    a_venir = [x for x in lignes if x["s"].est_a_venir or x["a_evaluer"]]
    return render(request, "soutenances/mes_soutenances.html", {
        "a_venir": a_venir, "passees": [x for x in lignes if x not in a_venir][::-1]})


@login_required
def evaluer(request, pk):
    s, _roles = _soutenance(request, pk)
    participation = services.participation_de(s, request.user)
    if participation is None or not participation.vote:
        raise PermissionDenied
    grille = services.grille_pour(s)
    evaluation = s.evaluations.filter(evaluateur=participation).first()
    if evaluation and evaluation.validee:
        messages.info(request, _("Votre évaluation est validée."))
        return redirect("soutenances:soutenance", pk)
    if s.statut != StatutSoutenance.TENUE or grille is None or s.proces_verbal_ou_none() is not None:
        messages.error(request, _("Aucune grille d'évaluation validée pour ce type de projet et cette année.")
                       if grille is None else _("L'évaluation n'est pas ouverte pour cette soutenance."))
        return redirect("soutenances:soutenance", pk)
    form = EvaluationForm(request.POST or None, grille=grille, evaluation=evaluation)
    if request.method == "POST" and form.is_valid():
        valider = "valider" in request.POST
        try:
            services.evaluer(s, request.user, form.notes(), form.cleaned_data["appreciation"], valider)
        except ValidationError as e:
            form.add_error(None, e.messages)
        else:
            messages.success(request, _("Évaluation validée.") if valider else _("Brouillon enregistré."))
            return redirect("soutenances:soutenance" if valider else "soutenances:evaluer", pk)
    return render(request, "soutenances/evaluer.html", {
        "s": s, "d": s.dossier, "form": form, "grille": grille, "participation": participation,
        "rapport": s.dossier.rapport_final()})


@require_POST
@login_required
def deliberer(request, pk):
    s, roles = _soutenance(request, pk)
    if "president" not in roles:
        raise PermissionDenied
    form = DeliberationForm(request.POST)
    if form.is_valid():
        c = form.cleaned_data
        executer(request, lambda: services.deliberer(s, request.user, c["decisions"], c["corrections"], c["date_limite"]),
                 _("Procès-verbal établi et signé : il est transmis au chef de département."))
    else:
        _erreurs(request, form)
    return redirect("soutenances:soutenance", pk)


def _peut_lire_pv(s, roles):
    if roles - {"encadrant", "incubateur"}:
        return True
    return "encadrant" in roles and s.resultats.filter(publie=True).exists()


@login_required
def telecharger_pv(request, pk):
    """Le PDF est rendu à la volée pour reproduire la signature électronique du président."""
    s, roles = _soutenance(request, pk)
    pv = s.proces_verbal_ou_none()
    if pv is None:
        raise Http404
    if not _peut_lire_pv(s, roles):
        raise PermissionDenied
    generateur = GenerateurPV()
    reponse = HttpResponse(generateur.rendre_pdf(pv), content_type="application/pdf")
    reponse["Content-Disposition"] = f'attachment; filename="{generateur.nom_fichier(pv)}"'
    return reponse


# ============================================================================
# Incubateur (PFE Startup)
# ============================================================================


@permission_requise("incubateur.evaluer")
def soutenances_startup(request):
    qs = _charger(Soutenance.objects.filter(session__planning_publie=True, dossier__affectation__campagne__type="STARTUP")
                  .exclude(statut=StatutSoutenance.ANNULEE))
    return render(request, "soutenances/startup.html", {"soutenances": qs, "aujourd_hui": timezone.localdate()})


@require_POST
@permission_requise("incubateur.evaluer")
def enregistrer_bp_bmc(request, pk):
    s, _roles = _soutenance(request, pk)
    form = BpBmcForm(request.POST, request.FILES, soutenance=s)
    if form.is_valid():
        c = form.cleaned_data

        def action():
            fiche = enregistrer_document(c["fiche"], request.user) if c.get("fiche") else None
            services.enregistrer_bp_bmc(s, request.user, c["evaluateur"], c.get("note"), c.get("appreciation", ""), fiche)

        executer(request, action, _("Évaluation BP/BMC enregistrée : le jury est informé."))
    else:
        _erreurs(request, form)
    return redirect("soutenances:soutenance", pk)


@login_required
def fiche_bp_bmc(request, pk):
    s, roles = _soutenance(request, pk)
    bp = s.evaluation_bp_bmc_ou_none()
    if bp is None or bp.fiche is None:
        raise Http404
    if roles == {"encadrant"}:
        raise PermissionDenied
    return reponse_document(bp.fiche)


# ============================================================================
# Publication des résultats
# ============================================================================


@permission_requise("notes.publier")
def publication_notes(request):
    filieres = rbac.filieres_couvertes(request.user, "notes.publier")
    resultats = (ResultatFinal.objects.filter(soutenance__session__filiere__in=filieres)
                 .select_related("etudiant", "soutenance__session__filiere", "soutenance__proces_verbal",
                                 "soutenance__dossier__affectation__sujet")
                 .order_by("-soutenance__session__date_debut", "soutenance__session_id", "etudiant__nom_complet"))
    groupes = []
    for se, lignes in groupby(resultats, key=lambda r: r.soutenance.session):
        lignes = list(lignes)
        groupes.append({"session": se, "resultats": lignes, "nb_a_publier": sum(not r.publie for r in lignes)})
    return render(request, "soutenances/publication_notes.html", {"groupes": groupes})


@require_POST
@permission_requise("notes.publier")
def publier_resultats(request, pk):
    se = get_object_or_404(SessionSoutenance, pk=pk)
    executer(request, lambda: services.publier_resultats(se, request.user), _("Résultats publiés : les étudiants sont notifiés."))
    return redirect("soutenances:publication_notes")


# ============================================================================
# Grilles d'évaluation
# ============================================================================


@permission_requise("grille.gerer")
def grilles(request):
    form = GrilleForm(request.POST or None, initial={"annee": ParametrePlateforme.lire("annee_universitaire")})
    if request.method == "POST" and form.is_valid():
        return redirect("soutenances:grille", form.save().pk)
    return render(request, "soutenances/grilles/liste.html", {"form": form, "grilles": GrilleEvaluation.objects.annotate(
        nb_criteres=Count("elements", filter=Q(elements__type_element="CRITERE")))})


@permission_requise("grille.gerer")
def grille(request, pk):
    g = get_object_or_404(GrilleEvaluation, pk=pk)
    form = ElementForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        c = form.cleaned_data
        try:
            parent = get_object_or_404(ElementGrille, pk=c["parent"], grille_racine=g) if c["parent"] else None
            services.ajouter_element(g, request.user, c["type_element"], c["libelle"], c["ponderation"], c["note_max"], parent)
        except ValidationError as e:
            form.add_error(None, e.messages)
        else:
            return redirect("soutenances:grille", pk)
    return render(request, "soutenances/grilles/grille.html", {
        "grille": g, "form": form, "racines": g.racines(), "anomalies": [] if g.validee else g.anomalies(),
        "groupes": g.elements.filter(type_element="GROUPE"),
        "parent_choisi": request.POST.get("parent", request.GET.get("parent", ""))})


@require_POST
@permission_requise("grille.gerer")
def supprimer_element(request, pk):
    element = get_object_or_404(ElementGrille, pk=pk)
    grille_pk = element.grille_racine_id
    executer(request, lambda: services.supprimer_element(element, request.user), _("Élément supprimé."))
    return redirect("soutenances:grille", grille_pk)


@require_POST
@permission_requise("grille.gerer")
def action_grille(request, pk, action):
    g = get_object_or_404(GrilleEvaluation, pk=pk)
    if action == "valider":
        executer(request, lambda: services.valider_grille(g, request.user), _("Grille validée : les jurys peuvent l'utiliser."))
    elif action == "dupliquer":
        messages.success(request, _("Copie créée : modifiez-la puis validez-la."))
        return redirect("soutenances:grille", services.dupliquer_grille(g, request.user).pk)
    elif action == "supprimer":
        if executer(request, lambda: services.supprimer_grille(g, request.user), _("Grille supprimée.")):
            return redirect("soutenances:grilles")
    else:
        raise Http404
    return redirect("soutenances:grille", pk)


# ============================================================================
# Étudiant
# ============================================================================


@login_required
@profil_requis(Etudiant)
def ma_soutenance(request):
    """Date, salle et jury une fois le planning publié ; note et mention une fois les résultats publiés."""
    dossier = DossierProjet.objects.de_etudiant(request.profil).charges().first()
    s = _charger(Soutenance.objects.filter(dossier=dossier, session__planning_publie=True)).first() if dossier else None
    pv = s.proces_verbal_ou_none() if s else None
    return render(request, "soutenances/ma_soutenance.html", {
        "d": dossier, "s": s, "rapport": dossier.rapport_final() if dossier else None,
        "resultat": s.resultats.filter(etudiant=request.profil, publie=True).first() if s else None,
        "corrections": pv if pv and pv.corrections else None,
    })
