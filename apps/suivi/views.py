"""
Vues of suivi of project, of the messagerie and of the bibliothèque of PFE.

Accès à a folder : members of binôme, encadrant and co-encadrant, and en
lecture the responsables which détiennent « suivi.consulter » on the program
(and the members of jury of the defense).
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.accounts import rbac
from apps.accounts.models import Enseignant, Etudiant, Utilisateur
from apps.accounts.permissions import permission_requise
from apps.core.documents import enregistrer_document, reponse_document
from apps.core.generateurs import GenerateurDocument
from apps.core.vues import executer, profil_requis
from apps.ia.facade import FacadeIA
from apps.pfe import services as services_pfe
from apps.pfe.forms import AjoutEtudiantForm
from apps.pfe.models import InvitationBinome, StatutInvitation

from . import services
from .forms import (
    ArchivageForm,
    CommentaireForm,
    CompteRenduForm,
    CorrectionForm,
    DossierForm,
    EntreeJournalForm,
    LivrableForm,
    MessageForm,
    RencontreForm,
    VersionForm,
)
from .models import (
    ArchiveRapport,
    DossierProjet,
    Livrable,
    Rencontre,
    StatutDossier,
    StatutLivrable,
    StatutRencontre,
    VersionLivrable,
)

# ============================================================================
# Accès
# ============================================================================


def role_sur(user, dossier):
    """« encadrant », « member », « jury », « consultation » or None."""
    if dossier.est_encadrant(user):
        return "encadrant"
    if dossier.est_membre(user):
        return "membre"
    if user.a_droit("suivi.consulter", dossier.affectation.sujet.filiere):
        return "consultation"
    soutenance = getattr(dossier, "soutenance", None) if hasattr(dossier, "soutenance") else None
    if soutenance is not None and soutenance.jury.participations.filter(utilisateur_id=user.pk).exists():
        return "jury"
    if user.a_droit("archive.gerer"):
        return "consultation"
    return None


def _dossier(request, pk):
    dossier = get_object_or_404(DossierProjet.objects.charges(), pk=pk)
    role = role_sur(request.user, dossier)
    if role is None:
        raise PermissionDenied
    return dossier, role


def _soutenance_du_dossier(user, dossier, membre):
    """Créneau of defense (a fois the schedule publié) and lien vers the fiche if l'user y has accès."""
    from apps.soutenances.views import roles_sur

    soutenance = getattr(dossier, "soutenance", None)
    if soutenance is None or not soutenance.session.planning_publie:
        return {}
    if membre:
        lien = reverse("soutenances:ma_soutenance")
    else:
        lien = reverse("soutenances:soutenance", args=[soutenance.pk]) if roles_sur(user, soutenance) else ""
    return {"soutenance": soutenance, "lien_soutenance": lien}


def _equipe(dossier, encadrant):
    """Membres du groupe, avec pour l'encadrant les demandes reçues et l'ajout d'un étudiant."""
    binome, membres = dossier.binome, dossier.etudiants
    contexte = {"membres": membres, "taille_max": binome.taille.maximum}
    if encadrant:
        contexte["motif_ferme"] = services_pfe.motif_projet_ferme(dossier)
        contexte["places"] = max(0, contexte["taille_max"] - len(membres))
        if not contexte["motif_ferme"]:
            contexte["demandes"] = (binome.invitations.filter(statut=StatutInvitation.A_VALIDER)
                                    .select_related("invite__filiere", "invite_par").order_by("date"))
            if contexte["places"]:
                contexte["form_ajout"] = AjoutEtudiantForm(binome=binome)
    return contexte


def _erreurs(request, form):
    for erreurs in form.errors.values():
        for e in erreurs:
            messages.error(request, e)


# ============================================================================
# Espace project
# ============================================================================


@login_required
@profil_requis(Etudiant)
def mon_projet(request):
    dossiers = list(DossierProjet.objects.de_etudiant(request.profil).charges())
    if dossiers:
        actif = next((d for d in dossiers if d.est_actif), dossiers[0])
        return redirect("suivi:dossier", actif.pk)
    return render(request, "suivi/mon_projet_vide.html")


@login_required
@profil_requis(Enseignant)
def projets(request):
    dossiers = list(DossierProjet.objects.de_encadrant(request.profil).avec_avancement().charges())
    risques = _risques(dossiers)
    return render(request, "suivi/projets.html", {
        "dossiers": dossiers, "risques": risques, "titre": _("Projets encadrés"),
        "sous_titre": _("Avancement de vos groupes : livrables, activité et risque de retard estimé par l'assistant."),
        "vue_encadrant": True,
    })


@permission_requise("suivi.consulter")
def projets_filiere(request):
    filieres = rbac.filieres_couvertes(request.user, "suivi.consulter")
    qs = DossierProjet.objects.filter(affectation__sujet__filiere__in=filieres).avec_avancement().charges()
    statut = request.GET.get("statut", "")
    if statut:
        qs = qs.filter(statut=statut)
    filiere = request.GET.get("filiere", "")
    if filiere:
        qs = qs.filter(affectation__sujet__filiere__code=filiere)
    dossiers = list(qs)
    return render(request, "suivi/projets.html", {
        "dossiers": dossiers, "risques": _risques(dossiers), "titre": _("Suivi des projets"),
        "sous_titre": _("Tous les projets de votre portée : avancement, retards et risque estimé."),
        "statut": statut, "statuts": StatutDossier.choices, "filieres": filieres, "filiere": filiere,
    })


def _risques(dossiers):
    """risk of delay estimé of each folder active."""
    facade = FacadeIA()
    return {d.pk: facade.predire_retard(d) for d in dossiers if d.est_actif}


@login_required
def dossier(request, pk):
    d, role = _dossier(request, pk)
    onglet = request.GET.get("onglet", "livrables")
    encadrant, membre = role == "encadrant", role == "membre"
    actif = d.statut != StatutDossier.SOUTENU
    contexte = {
        "d": d, "role": role, "onglet": onglet, "encadrant": encadrant, "membre": membre, "actif": actif,
        "livrables": d.livrables.prefetch_related("versions"),
        "avancement": d.calculer_avancement(),
        "nb_retard": d.livrables_en_retard().count(),
        "peut_lister": request.user.a_droit("suivi.consulter"), **_equipe(d, encadrant),
        **_soutenance_du_dossier(request.user, d, membre),
    }
    if onglet == "journal":
        contexte["entrees"] = d.journal.entrees.select_related("auteur") if hasattr(d, "journal") else []
        if membre and actif:
            contexte["form_entree"] = EntreeJournalForm()
    elif onglet == "rencontres":
        contexte["rencontres"] = d.rencontres.select_related("demandee_par")
        if (membre or encadrant) and actif:
            contexte["form_rencontre"] = RencontreForm()
        contexte["form_compte_rendu"] = CompteRenduForm() if encadrant else None
    if encadrant:
        contexte["form_dossier"] = DossierForm(instance=d)
        contexte["risque"] = _risques([d]).get(d.pk)
    return render(request, "suivi/dossier.html", contexte)


@require_POST
@login_required
def modifier_dossier(request, pk):
    d, role = _dossier(request, pk)
    if role != "encadrant":
        raise PermissionDenied
    form = DossierForm(request.POST, instance=d)
    if form.is_valid():
        form.save()
        from apps.core.audit import journaliser
        journaliser(request.user, "DOSSIER_MODIFIE", d.cible_audit,
                    f"co-encadrant : {d.co_encadrant or '—'} ; fin prévue : {d.date_fin_prevue:%d/%m/%Y}")
        messages.success(request, _("Dossier mis à jour."))
    else:
        _erreurs(request, form)
    return redirect("suivi:dossier", pk)


def _dossier_encadre(request, pk):
    d, role = _dossier(request, pk)
    if role != "encadrant":
        raise PermissionDenied
    return d


@require_POST
@login_required
def ajouter_etudiant(request, pk):
    d = _dossier_encadre(request, pk)
    form = AjoutEtudiantForm(request.POST, binome=d.binome)
    if form.is_valid():
        etudiant = form.cleaned_data["etudiant"]
        executer(request, lambda: services_pfe.ajouter_etudiant(d.binome, etudiant, request.user),
                 _("%(nom)s fait maintenant partie du groupe.") % {"nom": etudiant.nom_complet})
    else:
        messages.error(request, _("Choisissez dans la liste un étudiant encore disponible."))
    return redirect("suivi:dossier", pk)


@require_POST
@login_required
def decider_ajout(request, pk, invitation_pk, reponse):
    d = _dossier_encadre(request, pk)
    invitation = get_object_or_404(InvitationBinome, pk=invitation_pk, binome=d.binome)
    if reponse not in ("accepter", "refuser"):
        raise Http404
    nom, accepter = {"nom": invitation.invite.nom_complet}, reponse == "accepter"
    executer(request, lambda: services_pfe.decider_ajout(invitation, request.user, accepter),
             _("%(nom)s fait maintenant partie du groupe.") % nom if accepter else _("Demande de %(nom)s refusée.") % nom)
    return redirect("suivi:dossier", pk)


# ============================================================================
# deliverables
# ============================================================================


@login_required
def editer_livrable(request, pk=None, dossier_pk=None):
    if pk:
        livrable = get_object_or_404(Livrable.objects.select_related("dossier"), pk=pk)
        d = livrable.dossier
    else:
        d = get_object_or_404(DossierProjet, pk=dossier_pk)
        livrable = Livrable(dossier=d)
    if not d.est_encadrant(request.user):
        raise PermissionDenied
    form = LivrableForm(request.POST or None, instance=livrable)
    if request.method == "POST" and form.is_valid():
        executer(request, lambda: services.enregistrer_livrable(form.save(commit=False), request.user),
                 _("Livrable enregistré."))
        return redirect("suivi:dossier", d.pk)
    return render(request, "suivi/livrable_form.html", {"form": form, "livrable": livrable, "d": d})


@require_POST
@login_required
def supprimer_livrable(request, pk):
    livrable = get_object_or_404(Livrable.objects.select_related("dossier"), pk=pk)
    executer(request, lambda: services.supprimer_livrable(livrable, request.user), _("Livrable supprimé."))
    return redirect("suivi:dossier", livrable.dossier_id)


@login_required
def livrable(request, pk):
    l = get_object_or_404(Livrable.objects.select_related("dossier__affectation__sujet__filiere",
                                                          "dossier__affectation__binome"), pk=pk)
    role = role_sur(request.user, l.dossier)
    if role is None:
        raise PermissionDenied
    actif = l.dossier.statut != StatutDossier.SOUTENU
    contexte = {
        "l": l, "d": l.dossier, "role": role,
        "versions": l.versions.select_related("document", "depose_par"),
        "commentaires": l.commentaires.select_related("auteur", "version"),
        "form_version": VersionForm() if role == "membre" and l.deposable and (actif or l.est_rapport_final) else None,
        "form_commentaire": CommentaireForm() if role in ("membre", "encadrant") else None,
        "form_correction": CorrectionForm() if role == "encadrant" and l.statut == StatutLivrable.DEPOSE else None,
    }
    return render(request, "suivi/livrable.html", contexte)


@require_POST
@login_required
def deposer_version(request, pk):
    l = get_object_or_404(Livrable.objects.select_related("dossier"), pk=pk)
    form = VersionForm(request.POST, request.FILES)
    if form.is_valid():
        def action():
            document = enregistrer_document(form.cleaned_data["fichier"], request.user)
            services.deposer_version(l, document, request.user, form.cleaned_data["note"])
        executer(request, action, _("Version déposée : votre encadrant est notifié."))
    else:
        _erreurs(request, form)
    return redirect("suivi:livrable", pk)


@require_POST
@login_required
def valider_livrable(request, pk):
    l = get_object_or_404(Livrable, pk=pk)
    executer(request, lambda: services.valider_livrable(l, request.user), _("Livrable validé."))
    return redirect("suivi:livrable", pk)


@require_POST
@login_required
def corriger_livrable(request, pk):
    l = get_object_or_404(Livrable, pk=pk)
    form = CorrectionForm(request.POST)
    if form.is_valid():
        executer(request, lambda: services.demander_correction(l, request.user, form.cleaned_data["motif"]),
                 _("Corrections demandées au groupe."))
    else:
        _erreurs(request, form)
    return redirect("suivi:livrable", pk)


@require_POST
@login_required
def commenter(request, pk):
    l = get_object_or_404(Livrable.objects.select_related("dossier"), pk=pk)
    form = CommentaireForm(request.POST)
    if form.is_valid():
        executer(request, lambda: services.commenter(l, request.user, form.cleaned_data["texte"]), None)
    else:
        _erreurs(request, form)
    return redirect(reverse("suivi:livrable", args=[pk]) + "#commentaires")


@login_required
def document_version(request, pk):
    v = get_object_or_404(VersionLivrable.objects.select_related("livrable__dossier", "document"), pk=pk)
    if role_sur(request.user, v.livrable.dossier) is None:
        raise PermissionDenied
    return reponse_document(v.document)


@login_required
def resumer_version(request, pk):
    """summary and keywords d'a version (assistant IA) — JSON for l'display à the demande."""
    v = get_object_or_404(VersionLivrable.objects.select_related("livrable__dossier", "document"), pk=pk)
    if role_sur(request.user, v.livrable.dossier) is None:
        raise PermissionDenied
    resultat = FacadeIA().resumer_document(v.document, utilisateur=request.user)
    return JsonResponse({"resume": resultat.explication, "mots_cles": resultat.sources, "fiable": resultat.est_fiable()})


# ============================================================================
# log of bord and rencontres
# ============================================================================


@require_POST
@login_required
def ajouter_entree(request, pk):
    d, role = _dossier(request, pk)
    form = EntreeJournalForm(request.POST)
    if form.is_valid():
        c = form.cleaned_data
        executer(request, lambda: services.ajouter_entree(d, request.user, c["date"], c["taches"], c["difficultes"]),
                 _("Entrée ajoutée au journal de bord."))
    else:
        _erreurs(request, form)
    return redirect(reverse("suivi:dossier", args=[pk]) + "?onglet=journal")


class GenerateurJournal(GenerateurDocument):
    modele = "suivi/pdf/journal.html"
    prefixe_fichier = "journal-de-bord"

    def remplir(self, dossier):
        return {"d": dossier, "entrees": dossier.journal.entrees.select_related("auteur").order_by("date"),
                "rencontres": dossier.rencontres.filter(statut=StatutRencontre.TENUE).order_by("date")}


@login_required
def exporter_journal(request, pk):
    d, _role = _dossier(request, pk)
    reponse = HttpResponse(GenerateurJournal().rendre_pdf(d), content_type="application/pdf")
    reponse["Content-Disposition"] = f'attachment; filename="journal-de-bord-{d.pk}.pdf"'
    return reponse


@require_POST
@login_required
def nouvelle_rencontre(request, pk):
    d, role = _dossier(request, pk)
    form = RencontreForm(request.POST)
    if form.is_valid():
        executer(request, lambda: services.planifier_rencontre(d, request.user, form.cleaned_data),
                 _("Rencontre planifiée.") if role == "encadrant" else _("Demande de rencontre envoyée."))
    else:
        _erreurs(request, form)
    return redirect(reverse("suivi:dossier", args=[pk]) + "?onglet=rencontres")


@require_POST
@login_required
def action_rencontre(request, pk, action):
    r = get_object_or_404(Rencontre.objects.select_related("dossier"), pk=pk)
    if action == "confirmer":
        executer(request, lambda: services.confirmer_rencontre(r, request.user), _("Rencontre confirmée."))
    elif action == "annuler":
        executer(request, lambda: services.annuler_rencontre(r, request.user), _("Rencontre annulée."))
    elif action == "compte-rendu":
        form = CompteRenduForm(request.POST)
        if form.is_valid():
            executer(request, lambda: services.rediger_compte_rendu(r, request.user, form.cleaned_data["compte_rendu"]),
                     _("Compte rendu enregistré."))
        else:
            _erreurs(request, form)
    else:
        raise PermissionDenied
    return redirect(reverse("suivi:dossier", args=[r.dossier_id]) + "?onglet=rencontres")


# ============================================================================
# Messagerie
# ============================================================================


@login_required
def messagerie(request):
    return render(request, "suivi/messagerie.html", {"fils": services.conversations(request.user)})


@login_required
def discussion_dossier(request, pk):
    d, role = _dossier(request, pk)
    if role not in ("membre", "encadrant"):
        raise PermissionDenied
    if request.method == "POST":
        form = MessageForm(request.POST)
        if form.is_valid():
            executer(request, lambda: services.envoyer_message(request.user, form.cleaned_data["contenu"], dossier=d),
                     None)
        return redirect(reverse("suivi:discussion_dossier", args=[pk]) + "#fin")
    fil = d.messages.select_related("expediteur")
    services.marquer_lus(request.user, fil)
    return render(request, "suivi/discussion.html", {
        "fil": fil, "d": d, "titre": d.titre, "participants": d.participants(), "form": MessageForm(),
        "fils": services.conversations(request.user),
    })


@login_required
def discussion_directe(request, pk):
    autre = get_object_or_404(Utilisateur, pk=pk, is_active=True)
    if autre.pk == request.user.pk:
        return redirect("suivi:messagerie")
    if request.method == "POST":
        form = MessageForm(request.POST)
        if form.is_valid():
            executer(request, lambda: services.envoyer_message(request.user, form.cleaned_data["contenu"],
                                                               destinataire=autre), None)
        return redirect(reverse("suivi:discussion_directe", args=[pk]) + "#fin")
    fil = services.messages_directs(request.user, autre)
    services.marquer_lus(request.user, fil)
    return render(request, "suivi/discussion.html", {
        "fil": fil, "autre": autre, "titre": autre.nom_complet, "participants": [request.user, autre],
        "form": MessageForm(), "fils": services.conversations(request.user),
    })


@login_required
def contacts(request):
    """search of destinataires (JSON) for démarrer a conversation."""
    q = request.GET.get("q", "").strip()
    if len(q) < 2:
        return JsonResponse({"resultats": []})
    qs = services.interlocuteurs_possibles(request.user).filter(
        Q(nom_complet__icontains=q) | Q(email__icontains=q)).order_by("nom_complet")[:8]
    return JsonResponse({"resultats": [
        {"id": u.pk, "nom": u.nom_complet, "detail": u.get_type_utilisateur_display() or u.email,
         "url": reverse("suivi:discussion_directe", args=[u.pk])} for u in qs]})


# ============================================================================
# Bibliothèque of PFE
# ============================================================================


@login_required
def archives(request):
    q = request.GET.get("q", "").strip()
    annee = request.GET.get("annee", "")
    qs = ArchiveRapport.objects.filter(conforme=True).select_related(
        "dossier__affectation__sujet__filiere", "dossier__affectation__sujet__enseignant",
        "dossier__affectation__binome", "dossier__affectation__campagne")
    if q:
        qs = qs.filter(Q(dossier__affectation__sujet__titre__icontains=q) | Q(mots_cles__icontains=q)
                       | Q(resume__icontains=q) | Q(reference__icontains=q)
                       | Q(dossier__affectation__sujet__enseignant__nom_complet__icontains=q))
    if annee:
        qs = qs.filter(dossier__affectation__campagne__annee_universitaire=annee)
    annees = (ArchiveRapport.objects.filter(conforme=True)
              .values_list("dossier__affectation__campagne__annee_universitaire", flat=True).distinct())
    page = Paginator(qs, 12).get_page(request.GET.get("page"))
    return render(request, "suivi/archives.html", {
        "page": page, "q": q, "annee": annee, "annees": sorted(set(annees), reverse=True),
        "filtres_url": "&".join(p for p in [f"q={q}" if q else "", f"annee={annee}" if annee else ""] if p),
    })


@login_required
def archive_document(request, pk):
    archive = get_object_or_404(ArchiveRapport.objects.select_related("document"), pk=pk, conforme=True)
    return reponse_document(archive.document)


@permission_requise("archive.gerer")
def a_archiver(request):
    return render(request, "suivi/bibliotheque/a_archiver.html", {
        "dossiers": services.rapports_a_archiver(),
        "controles": ArchiveRapport.objects.select_related("dossier__affectation__sujet", "agent")[:10],
    })


@permission_requise("archive.gerer")
def archiver(request, pk):
    d = get_object_or_404(DossierProjet.objects.charges(), pk=pk)
    rapport = d.rapport_final()
    version = rapport.derniere_version() if rapport else None
    if version is None:
        messages.error(request, _("Ce projet n'a pas de rapport final déposé."))
        return redirect("suivi:a_archiver")
    form = ArchivageForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        c = form.cleaned_data
        try:
            archive = services.archiver_rapport(d, request.user, c["conforme"], c["motif"], c["resume"], c["mots_cles"])
        except ValidationError as e:
            form.add_error(None, e)
        else:
            messages.success(request, _("Rapport archivé sous la cote %(reference)s.") % {"reference": archive.reference} if archive.conforme
                             else _("Nouvelle soumission demandée au groupe."))
            return redirect("suivi:a_archiver")
    problemes = services.verifier_format(version.document)
    if request.method == "GET":
        initial = {"conforme": "0" if problemes else "1", "motif": " ".join(problemes)}
        analyse = FacadeIA().resumer_document(version.document, utilisateur=request.user)
        if analyse.est_fiable():  # otherwise l'explication dit pourquoi the document n'has not pu be lu
            initial.update(resume=analyse.explication, mots_cles=", ".join(analyse.sources))
        form = ArchivageForm(initial=initial)
    return render(request, "suivi/bibliotheque/archiver.html", {
        "d": d, "rapport": rapport, "version": version, "problemes": problemes, "form": form,
        "historique": d.archives.select_related("agent"),
    })
