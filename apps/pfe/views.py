"""
Vues communes and circuit PFE Startup (the circuit classique is in views_classique.py).

the vues contrôlent l'accès (permission RBAC + type of profil) puis délèguent
to the services ; a ValidationError métier devient a message d'error.
"""

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, Exists, OuterRef, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.accounts import rbac
from apps.accounts.models import Enseignant, Etudiant
from apps.accounts.permissions import permission_requise
from apps.core.audit import journaliser
from apps.core.documents import enregistrer_document, reponse_document
from apps.core.models import JournalAudit, ParametrePlateforme
from apps.core.textes import en_francais
from apps.core.vues import executer as _executer
from apps.core.vues import profil_requis  # noqa: F401  (used aussi by views_classique)
from apps.ia.facade import FacadeIA

from . import services
from .forms import (
    AvisForm,
    CampagneForm,
    DecisionForm,
    DocumentsForm,
    FormationForm,
    IdeeForm,
    InvitationForm,
    ParticipantsForm,
    PostulerForm,
    RemarqueForm,
    SujetForm,
    TaillesGroupesForm,
)
from .models import (
    STATUTS_ACTIFS,
    STATUTS_INVITATION_EN_COURS,
    Affectation,
    Binome,
    CampagneAffectation,
    Candidature,
    CandidatureStartup,
    DecisionAvis,
    FormationStartup,
    InvitationBinome,
    QuotaFiliere,
    StatutCandidature,
    StatutInvitation,
    StatutSujet,
    SujetPFE,
    TailleGroupe,
    TypeCandidature,
    TypeSujet,
)

# ============================================================================
# Outils
# ============================================================================


def annee_courante():
    """year universitaire paramétrée ; à default, celle of the campagne the more récente."""
    annee = ParametrePlateforme.lire("annee_universitaire")
    if CampagneAffectation.objects.filter(annee_universitaire=annee).exists():
        return annee
    derniere = CampagneAffectation.objects.order_by("-date_ouverture").first()
    return derniere.annee_universitaire if derniere else annee


def campagne_courante(type_sujet):
    """Campagne ouverte of this type, otherwise celle of l'year, otherwise the more récente (consultation)."""
    campagnes = CampagneAffectation.objects.filter(type=type_sujet)
    return (campagnes.ouvertes().first() or campagnes.filter(annee_universitaire=annee_courante()).first()
            or campagnes.order_by("-date_ouverture").first())


def campagne_startup_courante():
    return campagne_courante(TypeSujet.STARTUP)


def autre_parcours(etudiant, campagne):
    """Binôme of l'student this year s'il is inscrit in l'other parcours (classique / Startup)."""
    if campagne is None:
        return None
    binome_an = services.binome_annee(etudiant, campagne.annee_universitaire)
    return binome_an if binome_an is not None and binome_an.campagne_id != campagne.pk else None


def _rediriger_sans_binome(request, campagne, texte):
    """not of binôme in this parcours : renvoie vers the bon écran with a explication."""
    autre = autre_parcours(request.profil, campagne)
    if autre is not None and autre.campagne.type == TypeSujet.CLASSIQUE:
        messages.info(request, _("Votre groupe suit le parcours PFE classique cette année : classez vos vœux."))
        return redirect("pfe:voeux")
    messages.info(request, texte)
    return redirect("pfe:binome")


def historique(candidature):
    return JournalAudit.objects.filter(cible=candidature.cible_audit).select_related("utilisateur").order_by("date")


def peut_consulter_candidature(user, c):
    if user.is_superuser:
        return True
    profil = user.profil
    if isinstance(profil, Etudiant):
        return c.binome.membres.filter(etudiant=profil).exists()
    if isinstance(profil, Enseignant):
        if c.sujet_id and c.sujet.enseignant_id == profil.pk:
            return True
        if c.type_candidature == TypeCandidature.IDEE_STARTUP:
            return c.candidaturestartup.choix_encadrants.filter(enseignant=profil).exists()
        return False
    if c.type_candidature == TypeCandidature.IDEE_STARTUP:
        return user.a_droit("incubateur.evaluer")
    return False


def _candidature_specialisee(pk):
    c = get_object_or_404(Candidature.objects.select_related("binome__campagne", "sujet__enseignant"), pk=pk)
    return c.candidaturestartup if c.type_candidature == TypeCandidature.IDEE_STARTUP else c


# ============================================================================
# student : binôme
# ============================================================================


@permission_requise("candidature.deposer")
@profil_requis(Etudiant)
def binome(request):
    """a binôme by year : l'student choisit its parcours (classique or Startup) en the créant."""
    etudiant = request.profil
    annee = annee_courante()
    mon_binome = services.binome_annee(etudiant, annee)
    campagne = mon_binome.campagne if mon_binome else None
    invitations = (InvitationBinome.objects.filter(invite=etudiant, binome__campagne__annee_universitaire=annee,
                                                   statut=StatutInvitation.EN_ATTENTE)
                   .select_related("invite_par", "binome__campagne"))
    demandes = (InvitationBinome.objects.filter(invite=etudiant, statut=StatutInvitation.A_VALIDER,
                                                binome__campagne__annee_universitaire=annee).select_related("binome"))
    invitations_envoyees = (
        mon_binome.invitations.filter(statut__in=STATUTS_INVITATION_EN_COURS).select_related("invite").order_by("date")
        if mon_binome else []
    )
    motif_ferme = services.motif_invitation_impossible(mon_binome) if mon_binome else ""
    form = (InvitationForm(etudiant=etudiant, campagne=campagne, binome=mon_binome)
            if mon_binome and not motif_ferme and mon_binome.places_libres else None)
    parcours = [] if mon_binome else list(CampagneAffectation.objects.filter(annee_universitaire=annee).order_by("type"))
    for c in parcours:
        c.taille = TailleGroupe.pour(c.type)
    nb_masques = 0  # camarades absents de la liste, pour que l'étudiant comprenne pourquoi
    if form is not None:
        nb_masques = (services.membres_avec_projet(annee)
                      .filter(etudiant__filiere=etudiant.filiere, etudiant__is_active=True)
                      .exclude(binome=mon_binome).count())
    return render(request, "pfe/etudiant/binome.html", {
        "campagne": campagne, "binome": mon_binome,
        "invitations": [(i, services.projet_de(i.binome)) for i in invitations],
        "invitations_envoyees": invitations_envoyees, "form": form,
        "projet": services.projet_de(mon_binome) if mon_binome else None,  # accepté : l'encadrant valide les arrivées
        "motif_ferme": motif_ferme,
        "motif_depart": services.motif_depart_impossible(mon_binome) if mon_binome else "",
        "demandes": [(d, services.projet_de(d.binome)) for d in demandes],
        "parcours": parcours, "nb_masques": nb_masques,
        # ce que l'étudiant perd s'il accepte une invitation
        "groupe_seul": bool(mon_binome) and len(mon_binome.etudiants) == 1,
        "choix_en_cours": bool(mon_binome) and mon_binome.candidatures.filter(statut__in=STATUTS_ACTIFS).exists(),
        "annee": annee,
    })


@require_POST
@permission_requise("candidature.deposer")
@profil_requis(Etudiant)
def creer_binome(request):
    ouvertes = CampagneAffectation.objects.ouvertes().filter(annee_universitaire=annee_courante())
    choix = request.POST.get("campagne", "")
    if choix:
        campagne = ouvertes.filter(pk=choix).first() if choix.isdigit() else None
    else:  # a seule campagne ouverte : not of choix à make
        campagne = ouvertes.first() if ouvertes.count() == 1 else None
    if campagne is None:
        messages.error(request, _("Choisissez un parcours dont la campagne est ouverte."))
    else:
        _executer(request, lambda: services.creer_binome(request.profil, campagne), _("Votre groupe est créé."))
    return redirect("pfe:binome")


def _mon_binome_annee(request):
    return services.binome_annee(request.profil, annee_courante())


@require_POST
@permission_requise("candidature.deposer")
@profil_requis(Etudiant)
def inviter(request):
    mon_binome = _mon_binome_annee(request)
    if mon_binome is None:
        raise Http404
    campagne = mon_binome.campagne
    form = InvitationForm(request.POST, etudiant=request.profil, campagne=campagne, binome=mon_binome)
    if form.is_valid():
        invite = form.cleaned_data["etudiant"]
        _executer(request, lambda: services.inviter(mon_binome, request.profil, invite),
                  _("Invitation envoyée à %(nom)s.") % {"nom": invite.nom_complet})
    else:
        messages.error(request, _("Choisissez un étudiant de votre filière sans groupe."))
    return redirect("pfe:binome")


@require_POST
@permission_requise("candidature.deposer")
@profil_requis(Etudiant)
def repondre_invitation(request, pk, reponse):
    invitation = get_object_or_404(InvitationBinome, pk=pk, invite=request.profil)
    accepter = reponse == "accepter"
    if not accepter:
        succes = _("Invitation déclinée.")
    elif services.projet_de(invitation.binome):
        succes = _("Votre accord est envoyé : l'encadrant du projet doit maintenant vous accepter.")
    else:
        succes = _("Vous avez rejoint le groupe.")
    _executer(request, lambda: services.repondre_invitation(invitation, request.profil, accepter), succes)
    return redirect("pfe:binome")


@require_POST
@permission_requise("candidature.deposer")
@profil_requis(Etudiant)
def annuler_invitation(request, pk):
    invitation = get_object_or_404(InvitationBinome, pk=pk)
    if invitation.invite_id != request.profil.pk and not invitation.binome.membres.filter(etudiant=request.profil).exists():
        raise Http404
    _executer(request, lambda: services.annuler_invitation(invitation, request.profil), _("Invitation annulée."))
    return redirect("pfe:binome")


@require_POST
@permission_requise("candidature.deposer")
@profil_requis(Etudiant)
def quitter_binome(request):
    mon_binome = _mon_binome_annee(request)
    if mon_binome is None:
        raise Http404
    _executer(request, lambda: services.quitter_binome(mon_binome, request.profil), _("Vous avez quitté le groupe."))
    return redirect("pfe:binome")


# ============================================================================
# student : topics, applications, idée Startup
# ============================================================================


@permission_requise("candidature.deposer")
@profil_requis(Etudiant)
def sujets(request):
    etudiant = request.profil
    campagne = campagne_startup_courante()
    mon_binome = services.binome_de(etudiant, campagne) if campagne else None
    qs = SujetPFE.objects.none()
    if campagne:
        qs = (SujetPFE.objects.avec_places()
              .filter(campagne=campagne, filiere=etudiant.filiere, statut=StatutSujet.PUBLIE,
                      origine="ENSEIGNANT")
              .select_related("enseignant"))
        q = request.GET.get("q", "").strip()
        if q:
            qs = qs.filter(Q(titre__icontains=q) | Q(description__icontains=q) | Q(technologies__icontains=q)
                           | Q(enseignant__nom_complet__icontains=q))
        if mon_binome:
            qs = qs.annotate(deja_candidat=Exists(Candidature.objects.filter(
                binome=mon_binome, sujet=OuterRef("pk"), statut__in=[*STATUTS_ACTIFS, StatutCandidature.ACCEPTEE])))
    return render(request, "pfe/etudiant/sujets.html", {
        "campagne": campagne, "binome": mon_binome, "sujets": qs, "q": request.GET.get("q", ""),
        "affecte": bool(mon_binome and mon_binome.affectations.exists()),
        "autre_parcours": autre_parcours(etudiant, campagne),
    })


@permission_requise("candidature.deposer")
@profil_requis(Etudiant)
def postuler(request, pk):
    sujet = get_object_or_404(SujetPFE.objects.select_related("enseignant", "campagne"), pk=pk,
                              statut=StatutSujet.PUBLIE)
    if sujet.type != TypeSujet.STARTUP:  # the topics classiques themselves classent en vœux
        return redirect("pfe:voeux")
    mon_binome = services.binome_de(request.profil, sujet.campagne)
    if mon_binome is None:
        return _rediriger_sans_binome(request, sujet.campagne,
                                      _("Formez d'abord votre groupe pour postuler."))
    form = PostulerForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        resultat = {}
        if _executer(request, lambda: resultat.update(c=services.postuler(
                mon_binome, sujet, form.cleaned_data["motivation"], request.user)),
                _("Candidature envoyée. L'enseignant va l'examiner.")):
            return redirect("pfe:candidature", pk=resultat["c"].pk)
    return render(request, "pfe/etudiant/postuler.html", {"sujet": sujet, "form": form, "binome": mon_binome})


@permission_requise("candidature.deposer")
@profil_requis(Etudiant)
def mes_candidatures(request):
    campagne = campagne_startup_courante()
    mon_binome = services.binome_de(request.profil, campagne) if campagne else None
    candidatures = (mon_binome.candidatures.select_related("sujet__enseignant", "candidaturestartup__encadrant_pressenti")
                    if mon_binome else [])
    return render(request, "pfe/etudiant/candidatures.html", {
        "campagne": campagne, "binome": mon_binome, "candidatures": candidatures,
        "affectation": mon_binome.affectation() if mon_binome else None,
        "formations": mon_binome.formations.order_by("date_debut") if mon_binome else [],
        "idee_en_cours": bool(mon_binome and mon_binome.candidatures.filter(
            type_candidature=TypeCandidature.IDEE_STARTUP, statut__in=STATUTS_ACTIFS).exists()),
        "autre_parcours": autre_parcours(request.profil, campagne),
    })


@permission_requise("candidature.deposer")
@profil_requis(Etudiant)
def proposer_idee(request):
    campagne = campagne_startup_courante()
    mon_binome = services.binome_de(request.profil, campagne) if campagne else None
    if mon_binome is None:
        return _rediriger_sans_binome(request, campagne,
                                      _("Formez d'abord votre groupe pour proposer une idée."))
    form = IdeeForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        resultat = {}

        def deposer():
            bp = enregistrer_document(form.cleaned_data["business_plan"], request.user) if form.cleaned_data["business_plan"] else None
            bmc = enregistrer_document(form.cleaned_data["bmc"], request.user) if form.cleaned_data["bmc"] else None
            donnees = {k: form.cleaned_data[k] for k in ("titre_idee", "description", "objectifs", "technologies")}
            resultat["c"] = services.proposer_idee(mon_binome, donnees, form.encadrants(), request.user, bp, bmc)

        if _executer(request, deposer, _("Idée envoyée à votre 1er choix d'encadrant.")):
            return redirect("pfe:candidature", pk=resultat["c"].pk)
    return render(request, "pfe/etudiant/idee_form.html", {"form": form, "binome": mon_binome, "campagne": campagne})


@permission_requise("candidature.deposer")
@profil_requis(Etudiant)
def candidature(request, pk):
    c = _candidature_specialisee(pk)
    if not c.binome.membres.filter(etudiant=request.profil).exists():
        raise Http404
    est_idee = c.type_candidature == TypeCandidature.IDEE_STARTUP
    return render(request, "pfe/etudiant/candidature.html", {
        "c": c, "est_idee": est_idee, "historique": historique(c),
        "avis": c.avis.select_related("representant") if est_idee else [],
        "form_documents": DocumentsForm() if est_idee and c.statut not in ("ANNULEE", "REFUSEE") else None,
    })


@permission_requise("candidature.deposer")
@profil_requis(Etudiant)
def modifier_candidature(request, pk):
    c = _candidature_specialisee(pk)
    if not c.binome.membres.filter(etudiant=request.profil).exists():
        raise Http404
    if c.statut != StatutCandidature.A_MODIFIER:
        messages.info(request, _("Cette candidature n'attend pas de modification."))
        return redirect("pfe:candidature", pk=c.pk)
    if c.type_candidature == TypeCandidature.IDEE_STARTUP:
        form = IdeeForm(request.POST or None, instance=c, avec_encadrants=False)
    else:
        form = PostulerForm(request.POST or None, initial={"motivation": c.motivation})
    if request.method == "POST" and form.is_valid():
        champs = ("titre_idee", "description", "objectifs", "technologies") if isinstance(form, IdeeForm) else ("motivation",)
        donnees = {k: form.cleaned_data[k] for k in champs}
        if _executer(request, lambda: services.resoumettre(c, request.user, donnees),
                     _("Candidature renvoyée à l'enseignant.")):
            return redirect("pfe:candidature", pk=c.pk)
    return render(request, "pfe/etudiant/modifier.html", {"c": c, "form": form})


@require_POST
@permission_requise("candidature.deposer")
@profil_requis(Etudiant)
def retirer_candidature(request, pk):
    c = get_object_or_404(Candidature, pk=pk, binome__membres__etudiant=request.profil)
    _executer(request, lambda: services.retirer(c, request.user), _("Candidature retirée."))
    return redirect("pfe:candidature", pk=c.pk)


@require_POST
@permission_requise("candidature.deposer")
@profil_requis(Etudiant)
def deposer_documents(request, pk):
    idee = get_object_or_404(CandidatureStartup, pk=pk, binome__membres__etudiant=request.profil)
    form = DocumentsForm(request.POST, request.FILES)
    if form.is_valid():
        def deposer():
            bp = enregistrer_document(form.cleaned_data["business_plan"], request.user) if form.cleaned_data["business_plan"] else None
            bmc = enregistrer_document(form.cleaned_data["bmc"], request.user) if form.cleaned_data["bmc"] else None
            services.mettre_a_jour_documents(idee, request.user, bp, bmc)
        _executer(request, deposer, _("Documents mis à jour."))
    else:
        for erreurs in form.errors.values():
            for e in erreurs:
                messages.error(request, e)
    return redirect("pfe:candidature", pk=idee.pk)


def document_idee(request, pk, piece):
    """Téléchargement of BP or of BMC, after contrôle d'accès."""
    if not request.user.is_authenticated:
        raise PermissionDenied
    idee = get_object_or_404(CandidatureStartup, pk=pk)
    if not peut_consulter_candidature(request.user, idee):
        raise PermissionDenied
    document = {"bp": idee.business_plan, "bmc": idee.bmc}.get(piece)
    if document is None:
        raise Http404
    return reponse_document(document)


# ============================================================================
# teacher : topics and décisions
# ============================================================================


@permission_requise("sujet.proposer")
@profil_requis(Enseignant)
def mes_sujets(request):
    voeu = Q(candidatures__type_candidature=TypeCandidature.VOEU_CLASSIQUE)
    qs = (SujetPFE.objects.avec_places().filter(enseignant=request.profil)
          .select_related("filiere", "campagne")
          .annotate(nb_candidatures=Count("candidatures", filter=Q(candidatures__statut="DEPOSEE") & ~voeu, distinct=True),
                    nb_voeux=Count("candidatures", filter=voeu, distinct=True)))
    return render(request, "pfe/enseignant/mes_sujets.html", {"sujets": qs})


@permission_requise("sujet.proposer")
@profil_requis(Enseignant)
def editer_sujet(request, pk=None):
    sujet = get_object_or_404(SujetPFE, pk=pk, enseignant=request.profil) if pk else None
    if sujet and sujet.statut not in (StatutSujet.PROPOSE, StatutSujet.ARCHIVE):
        messages.error(request, _("Un sujet validé ou publié ne peut plus être modifié."))
        return redirect("pfe:mes_sujets")
    form = SujetForm(request.POST or None, instance=sujet, enseignant=request.profil)
    if request.method == "POST" and form.is_valid():
        if _executer(request, lambda: services.soumettre_sujet(form.save(commit=False), request.profil),
                     _("Sujet envoyé au responsable de filière pour validation.")):
            return redirect("pfe:mes_sujets")
    titre = _("Modifier le sujet") if sujet else _("Proposer un sujet")
    return render(request, "pfe/enseignant/sujet_form.html", {"form": form, "sujet": sujet, "titre": titre})


@require_POST
@permission_requise("sujet.proposer")
@profil_requis(Enseignant)
def supprimer_sujet(request, pk):
    sujet = get_object_or_404(SujetPFE, pk=pk, enseignant=request.profil)
    if sujet.statut != StatutSujet.PROPOSE or sujet.candidatures.exists():
        messages.error(request, _("Seul un sujet proposé, sans candidature, peut être supprimé."))
    else:
        journaliser(request.user, "SUJET_SUPPRIME", f"Sujet#{sujet.pk}", sujet.titre)
        sujet.delete()
        messages.success(request, _("Sujet supprimé."))
    return redirect("pfe:mes_sujets")


def _candidatures_enseignant(enseignant):
    """applications that l'teacher examine (the vœux classiques are tranchés by l'affectation by mérite)."""
    return Candidature.objects.filter(
        Q(sujet__enseignant=enseignant)
        | Q(candidaturestartup__choix_encadrants__enseignant=enseignant)
    ).exclude(type_candidature=TypeCandidature.VOEU_CLASSIQUE).distinct().select_related(
        "binome", "sujet", "candidaturestartup__encadrant_pressenti")


def a_traiter_par(enseignant):
    return Candidature.objects.filter(statut=StatutCandidature.DEPOSEE).filter(
        Q(type_candidature=TypeCandidature.POSTULATION, sujet__enseignant=enseignant)
        | Q(type_candidature=TypeCandidature.IDEE_STARTUP, candidaturestartup__encadrant_pressenti=enseignant)
    )


@permission_requise("sujet.proposer")
@profil_requis(Enseignant)
def candidatures_recues(request):
    onglet = request.GET.get("onglet", "a_traiter")
    if onglet == "traitees":
        qs = _candidatures_enseignant(request.profil).exclude(pk__in=a_traiter_par(request.profil))
    else:
        qs = a_traiter_par(request.profil).select_related("binome", "sujet", "candidaturestartup")
    contexte = {"candidatures": qs, "onglet": onglet, "nb_a_traiter": a_traiter_par(request.profil).count()}
    if onglet != "traitees":
        # Aide à the lecture only : the score not décide of rien and l'teacher can revenir à l'ordre of dépôt.
        contexte["tri"] = "date" if request.GET.get("tri") == "date" else "pertinence"
        classees = FacadeIA().classer_candidatures(qs, request.profil)
        if contexte["tri"] == "date":
            classees.sort(key=lambda couple: couple[0].date_depot)
        contexte["candidatures"] = [c for c, _resultat in classees]
        contexte["pertinences"] = {c.pk: resultat for c, resultat in classees}
    return render(request, "pfe/enseignant/candidatures.html", contexte)


@permission_requise("sujet.proposer")
@profil_requis(Enseignant)
def decision(request, pk):
    c = _candidature_specialisee(pk)
    if not peut_consulter_candidature(request.user, c):
        raise Http404
    enseignant = request.profil
    peut_decider = c.statut == StatutCandidature.DEPOSEE and c.decideur() and c.decideur().pk == enseignant.pk
    form = DecisionForm(request.POST or None)
    if request.method == "POST":
        if not peut_decider:
            raise PermissionDenied
        if form.is_valid():
            action, motif = form.cleaned_data["action"], form.cleaned_data["motif"]
            operations = {
                "accepter": (lambda: services.accepter(c, enseignant), _("Candidature acceptée : le groupe est notifié.")),
                "refuser": (lambda: services.refuser(c, enseignant, motif), _("Décision enregistrée et transmise au groupe.")),
                "modifier": (lambda: services.demander_modification(c, enseignant, motif),
                             _("Demande de modifications envoyée au groupe.")),
            }
            operation, succes = operations[action]
            if _executer(request, operation, succes):
                return redirect("pfe:candidatures_recues")
    est_idee = c.type_candidature == TypeCandidature.IDEE_STARTUP
    return render(request, "pfe/enseignant/decision.html", {
        "c": c, "est_idee": est_idee, "form": form, "peut_decider": peut_decider,
        "historique": historique(c), "avis": c.avis.select_related("representant") if est_idee else [],
        "membres": c.binome.etudiants,
        "charge_actuelle": Affectation.objects.filter(
            sujet__enseignant=enseignant, campagne__annee_universitaire=c.binome.campagne.annee_universitaire).count(),
        "charge_max": enseignant.charge_max,
    })


# ============================================================================
# Responsable of program : validation of topics
# ============================================================================


@permission_requise("sujet.valider")
def validation_sujets(request):
    filieres = rbac.filieres_couvertes(request.user, "sujet.valider")
    statut = request.GET.get("statut", "A_TRAITER")
    qs = SujetPFE.objects.avec_places().filter(filiere__in=filieres, origine="ENSEIGNANT").select_related(
        "enseignant", "filiere", "campagne")
    compteurs = {
        "A_TRAITER": qs.filter(statut__in=[StatutSujet.PROPOSE, StatutSujet.VALIDE]).count(),
        "PUBLIE": qs.filter(statut__in=[StatutSujet.PUBLIE, StatutSujet.AFFECTE]).count(),
        "ARCHIVE": qs.filter(statut=StatutSujet.ARCHIVE).count(),
    }
    filtres = {"A_TRAITER": [StatutSujet.PROPOSE, StatutSujet.VALIDE], "PUBLIE": [StatutSujet.PUBLIE, StatutSujet.AFFECTE],
               "ARCHIVE": [StatutSujet.ARCHIVE]}
    qs = qs.filter(statut__in=filtres.get(statut, filtres["A_TRAITER"]))
    quotas = [
        (q, services.sujets_publies(q.campagne, q.filiere).count())
        for q in QuotaFiliere.objects.filter(filiere__in=filieres, campagne__date_cloture__gte=timezone.localdate())
        .select_related("campagne", "filiere")
    ]
    similaires = {}
    if statut not in ("PUBLIE", "ARCHIVE"):
        similaires = FacadeIA().doublons_de(qs)
    return render(request, "pfe/filiere/validation.html", {
        "sujets": qs, "statut": statut, "compteurs": compteurs, "form_remarque": RemarqueForm(), "quotas": quotas,
        "similaires": similaires,
    })


@require_POST
@permission_requise("sujet.valider")
def changer_statut_sujet(request, pk, action):
    if action not in services.TRANSITIONS_SUJET:
        raise Http404
    sujet = get_object_or_404(SujetPFE, pk=pk)
    if not request.user.a_droit("sujet.valider", sujet.filiere):
        raise PermissionDenied
    libelles = {"valider": _("Sujet validé."), "publier": _("Sujet publié : les étudiants peuvent postuler."),
                "refuser": _("Sujet refusé : l'enseignant est notifié.")}
    _executer(request, lambda: services.changer_statut_sujet(sujet, action, request.user, request.POST.get("remarque", "")),
              libelles[action])
    retour = request.POST.get("retour", "")
    if retour and url_has_allowed_host_and_scheme(retour, allowed_hosts={request.get_host()}):
        return redirect(retour)
    return redirect("pfe:validation_sujets")


@require_POST
@permission_requise("sujet.valider")
def publier_valides(request):
    filieres = rbac.filieres_couvertes(request.user, "sujet.valider")
    n, refus = 0, set()
    for sujet in SujetPFE.objects.filter(filiere__in=filieres, statut=StatutSujet.VALIDE).order_by("date_creation"):
        try:
            services.changer_statut_sujet(sujet, "publier", request.user)
            n += 1
        except ValidationError as e:
            refus.update(e.messages)  # ex. quota of the program atteint
    messages.success(request, _("%(n)s sujet(s) publié(s).") % {"n": n})
    for m in sorted(refus):
        messages.warning(request, m)
    return redirect("pfe:validation_sujets")


# ============================================================================
# Campagnes (chef of department, vice-doyen)
# ============================================================================


@permission_requise("campagne.gerer", "campagne.capacite")
def campagnes(request):
    qs = CampagneAffectation.objects.annotate(
        nb_sujets=Count("sujets", distinct=True), nb_binomes=Count("binomes", distinct=True),
        nb_affectations=Count("affectations", distinct=True),
    )
    return render(request, "pfe/campagnes/liste.html", {
        "campagnes": qs, "peut_creer": request.user.a_droit("campagne.gerer"),
        "peut_affecter": request.user.a_droit("affectation.lancer"),
    })


@permission_requise("campagne.gerer", "campagne.capacite")
def editer_campagne(request, pk=None):
    campagne = get_object_or_404(CampagneAffectation, pk=pk) if pk else None
    if campagne is None and not request.user.a_droit("campagne.gerer"):
        raise PermissionDenied
    peut_capacite = request.user.a_droit("campagne.capacite")
    form = CampagneForm(request.POST or None, instance=campagne, peut_fixer_capacite=peut_capacite)
    if not request.user.a_droit("campagne.gerer"):  # vice-doyen without droit calendrier : capacité seule
        for nom in ("annee_universitaire", "type", "date_ouverture", "date_cloture"):
            form.fields[nom].disabled = True
    if request.method == "POST" and form.is_valid():
        objet = form.save()
        journaliser(request.user, "CAMPAGNE_MODIFIEE" if campagne else "CAMPAGNE_CREEE", f"Campagne#{objet.pk}",
                    en_francais(objet.__str__))
        if campagne is None:
            services.diffuser_campagne(objet)
            messages.success(request, _("Campagne « %(objet)s » créée : le calendrier est notifié aux étudiants.") % {"objet": objet})
        else:
            messages.success(request, _("Campagne « %(objet)s » enregistrée.") % {"objet": objet})
        return redirect("pfe:campagnes")
    return render(request, "accounts/admin/form_simple.html", {
        "titre": _("Modifier %(campagne)s") % {"campagne": campagne} if campagne else _("Nouvelle campagne"),
        "sous_titre": _("Les étudiants forment leurs groupes et postulent entre l'ouverture et la clôture."),
        "form": form, "retour": "pfe:campagnes", "bouton": _("Enregistrer"),
    })


@require_POST
@permission_requise("campagne.gerer")
def cloturer_campagne(request, pk):
    campagne = get_object_or_404(CampagneAffectation, pk=pk)
    _executer(request, lambda: services.cloturer_campagne(campagne, request.user),
              _("Campagne « %(campagne)s » clôturée : les dépôts sont fermés.") % {"campagne": campagne})
    return redirect("pfe:campagnes")


# ============================================================================
# Taille des groupes (doyen, vice-doyen)
# ============================================================================


@permission_requise("groupe.taille")
def tailles_groupes(request):
    tailles = services.tailles_groupes()
    form = TaillesGroupesForm(request.POST or None, tailles=tailles)
    empreinte = request.POST.get("empreinte") or services.empreinte_tailles(tailles)
    if request.method == "POST" and form.is_valid():
        resultat = {}
        if _executer(request, lambda: resultat.update(
                c=services.fixer_tailles(form.valeurs(), request.user, empreinte)), None):
            messages.success(request, _("Nombre d'étudiants enregistré : il s'applique dès maintenant.")
                             if resultat["c"] else _("Aucune modification."))
        return redirect("pfe:tailles_groupes")  # après un refus aussi : la page affiche les valeurs en vigueur
    return render(request, "pfe/plan/tailles_groupes.html", {"form": form, "empreinte": empreinte})


# ============================================================================
# Incubateur
# ============================================================================


@permission_requise("incubateur.evaluer")
def incubateur_idees(request):
    onglet = request.GET.get("onglet", "a_examiner")
    qs = (CandidatureStartup.objects.exclude(statut=StatutCandidature.ANNULEE)
          .select_related("binome", "encadrant_pressenti").prefetch_related("avis__representant"))
    idees, nb_a_examiner = [], 0
    for idee in qs:
        avis = list(idee.avis.all())  # préchargés, of more récent at more old
        dernier = avis[0] if avis else None
        a_examiner = idee.statut != StatutCandidature.REFUSEE and (dernier is None or dernier.decision == DecisionAvis.A_CORRIGER)
        nb_a_examiner += a_examiner
        if onglet == "toutes" or a_examiner:
            idees.append((idee, dernier))
    return render(request, "pfe/incubateur/idees.html", {"idees": idees, "onglet": onglet, "nb_a_examiner": nb_a_examiner})


@permission_requise("incubateur.evaluer")
def incubateur_idee(request, pk):
    idee = get_object_or_404(CandidatureStartup.objects.select_related("binome__campagne", "encadrant_pressenti"), pk=pk)
    representant = request.user if request.user.a_role("RESPONSABLE_INCUBATEUR") else None
    form = AvisForm(request.POST or None)
    if request.method == "POST":
        if representant is None:
            raise PermissionDenied
        if form.is_valid():
            if _executer(request, lambda: services.donner_avis(
                    idee, representant, form.cleaned_data["decision"], form.cleaned_data["remarques"]),
                    _("Avis enregistré : le groupe et l'encadrant sont notifiés.")):
                return redirect("pfe:incubateur_idees")
    return render(request, "pfe/incubateur/idee.html", {
        "c": idee, "form": form, "peut_evaluer": representant is not None and idee.statut not in ("ANNULEE", "REFUSEE"),
        "avis": idee.avis.select_related("representant"), "historique": historique(idee), "membres": idee.binome.etudiants,
    })


def _binomes_startup():
    """Binômes of campagnes Startup ayant a idée en cours or a topic affecté."""
    return Binome.objects.filter(campagne__type=TypeSujet.STARTUP).filter(
        Q(affectations__isnull=False) | Q(candidatures__statut__in=STATUTS_ACTIFS)
    ).distinct()


@permission_requise("formation.gerer")
def formations(request):
    qs = FormationStartup.objects.annotate(nb_participants=Count("participants")).select_related("representant")
    maintenant = timezone.now()
    return render(request, "pfe/incubateur/formations.html", {
        "a_venir": qs.filter(cloturee=False, date_fin__gte=maintenant),
        "passees": qs.filter(Q(cloturee=True) | Q(date_fin__lt=maintenant)),
    })


@permission_requise("formation.gerer")
def editer_formation(request, pk=None):
    if not request.user.a_role("RESPONSABLE_INCUBATEUR"):
        raise PermissionDenied
    formation = get_object_or_404(FormationStartup, pk=pk) if pk else None
    form = FormationForm(request.POST or None, instance=formation)
    participants = ParticipantsForm(
        request.POST or None, binomes=_binomes_startup(),
        initial={"binomes": formation.participants.all() if formation else []}, prefix="p",
    )
    if request.method == "POST" and form.is_valid() and participants.is_valid():
        objet = form.save(commit=False)
        if formation is None:
            objet.representant = request.user
        objet.save()
        services.inscrire_participants(objet, list(participants.cleaned_data["binomes"]), request.user)
        journaliser(request.user, "FORMATION_MODIFIEE" if formation else "FORMATION_CREEE", f"Formation#{objet.pk}", objet.intitule)
        messages.success(request, _("Formation enregistrée ; les nouveaux participants sont notifiés."))
        return redirect("pfe:formations")
    return render(request, "pfe/incubateur/formation_form.html", {
        "form": form, "participants": participants, "formation": formation,
    })


@require_POST
@permission_requise("formation.gerer")
def cloturer_formation(request, pk):
    formation = get_object_or_404(FormationStartup, pk=pk)
    formation.cloturee = True
    formation.save(update_fields=["cloturee"])
    journaliser(request.user, "FORMATION_CLOTUREE", f"Formation#{formation.pk}", formation.intitule)
    messages.success(request, _("Formation clôturée."))
    return redirect("pfe:formations")
