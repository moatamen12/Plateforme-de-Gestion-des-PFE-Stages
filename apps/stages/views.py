"""
Vues of module internships : student, company, responsable of internships,
encadrant, vice-doyen / doyen (signatures) and comptabilité.

the vues contrôlent l'accès puis délèguent to the services ; a ValidationError
métier devient a message d'error.
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop
from django.views.decorators.http import require_POST

from apps.accounts.models import ContactEntreprise, Enseignant, Etudiant
from apps.accounts.permissions import permission_requise
from apps.core.audit import journaliser
from apps.core.documents import enregistrer_document, reponse_document
from apps.core.models import JournalAudit, ParametrePlateforme
from apps.core.vues import executer, profil_requis

from . import services
from .forms import (
    AttestationForm,
    ControlePieceForm,
    ConventionForm,
    DecisionDemandeForm,
    DemandeForm,
    EntrepriseForm,
    EvaluationForm,
    MontantForm,
    MotifForm,
    OffreForm,
    PaiementForm,
    PieceForm,
    RapportForm,
    SignatureScanForm,
    StatuerRapportForm,
)
from .generateurs import GenerateurAttestation, GenerateurConvention
from .models import (
    PIECES_REQUISES,
    AttestationStage,
    ConventionStage,
    DemandeStage,
    DossierIndemnisation,
    Entreprise,
    EtatConvention,
    OffreStage,
    PieceJustificative,
    StatutAttestation,
    StatutDemande,
    StatutIndemnisation,
    TypePiece,
)

# ============================================================================
# student
# ============================================================================


@permission_requise("stage.demander")
@profil_requis(Etudiant)
def offres(request):
    q = request.GET.get("q", "").strip()
    qs = services.offres_ouvertes().annotate(nb_demandes=Count("demandes", filter=~Q(demandes__statut=StatutDemande.A_CONFIRMER)))
    if q:
        qs = qs.filter(Q(titre__icontains=q) | Q(description__icontains=q) | Q(competences__icontains=q)
                       | Q(entreprise__raison_sociale__icontains=q) | Q(lieu__icontains=q))
    deja = set(request.profil.demandes_stage.actives().exclude(offre=None).values_list("offre_id", flat=True))
    return render(request, "stages/etudiant/offres.html", {"offres": qs, "q": q, "deja": deja})


@permission_requise("stage.demander")
@profil_requis(Etudiant)
def nouvelle_demande(request):
    offre = None
    pk_offre = request.POST.get("offre") or request.GET.get("offre")
    if pk_offre and str(pk_offre).isdigit():
        offre = OffreStage.objects.ouvertes().filter(pk=pk_offre).select_related("entreprise").first()
    taille = services.taille_groupe()
    form = DemandeForm(request.POST or None, offre=offre, etudiant=request.profil, taille=taille)
    if request.method == "POST" and form.is_valid():
        try:
            demande = services.deposer_demande(request.profil, form.cleaned_data,
                                               ParametrePlateforme.lire("annee_universitaire"), form.camarades())
        except ValidationError as e:
            form.add_error(None, e)
        else:
            if demande.statut == StatutDemande.A_CONFIRMER:
                messages.success(request, _("Vos camarades sont prévenus : la demande partira à %(e)s quand tous auront "
                                            "donné leur accord.") % {"e": demande.entreprise})
            else:
                messages.success(request, _("Demande envoyée à %(e)s.") % {"e": demande.entreprise})
            return redirect("stages:mon_stage", demande.pk)
    return render(request, "stages/etudiant/demande_form.html", {"form": form, "offre": offre,
                                                                        "taille": taille})


@permission_requise("stage.demander")
@profil_requis(Etudiant)
def mes_stages(request):
    demandes = services.stages_de(request.profil)
    return render(request, "stages/etudiant/mes_stages.html", {
        "demandes": demandes, "en_cours": [d for d in demandes if d.est_active],
        "autres": [d for d in demandes if not d.est_active],
    })


def _ma_demande(request, pk):
    return get_object_or_404(DemandeStage.objects.select_related("entreprise", "offre", "encadrant",
                                                                 "etudiant__filiere"), pk=pk, etudiant=request.profil)


@permission_requise("stage.demander")
@profil_requis(Etudiant)
def mon_stage(request, pk):
    demande = _ma_demande(request, pk)
    convention = demande.get_convention()
    convention_signee = convention is not None and convention.etat == EtatConvention.SIGNEE
    attestation = demande.get_attestation()
    dossier = demande.get_indemnisation()
    pieces = list(demande.pieces.all())
    pieces_modifiables = demande.est_indemnisable and convention_signee and (
        dossier is None or dossier.statut in (StatutIndemnisation.DEPOSE, StatutIndemnisation.REJETE))
    rapport = demande.get_rapport()
    return render(request, "stages/etudiant/mon_stage.html", {
        "demande": demande, "etapes": services.etapes(demande), "convention": convention,
        "convention_signee": convention_signee, "rapport": rapport, "attestation": attestation,
        "dossier": dossier, "pieces": pieces, "pieces_requises": [TypePiece(t) for t in PIECES_REQUISES],
        "peut_retirer": demande.statut in (StatutDemande.A_CONFIRMER, StatutDemande.DEPOSEE, StatutDemande.VALIDEE)
                        and not demande.accord_attendu,
        "groupe": services.groupe_de(demande),
        "peut_deposer_rapport": convention_signee and attestation is None and not (rapport and rapport.valide),
        "pieces_modifiables": pieces_modifiables,
        "peut_deposer_dossier": pieces_modifiables and (dossier is None or dossier.statut == StatutIndemnisation.REJETE),
        "form_rapport": RapportForm(), "form_piece": PieceForm(),
    })


@require_POST
@permission_requise("stage.demander")
@profil_requis(Etudiant)
def repondre_groupe(request, pk, reponse):
    demande, accepter = _ma_demande(request, pk), reponse == "accepter"
    executer(request, lambda: services.repondre_groupe(demande, request.profil, accepter),
             _("Accord enregistré.") if accepter else _("Proposition refusée : le groupe est prévenu."))
    return redirect("stages:mon_stage", pk)


@require_POST
@permission_requise("stage.demander")
@profil_requis(Etudiant)
def retirer_demande(request, pk):
    demande = _ma_demande(request, pk)
    executer(request, lambda: services.retirer_demande(demande, request.profil), _("Demande retirée."))
    return redirect("stages:mon_stage", pk)


@require_POST
@permission_requise("stage.demander")
@profil_requis(Etudiant)
def deposer_rapport(request, pk):
    demande = _ma_demande(request, pk)
    form = RapportForm(request.POST, request.FILES)
    if not form.is_valid():
        for erreurs in form.errors.values():
            for e in erreurs:
                messages.error(request, e)
        return redirect("stages:mon_stage", pk)

    def action():
        document = enregistrer_document(form.cleaned_data["fichier"], request.user)
        services.deposer_rapport(demande, document, request.profil)

    executer(request, action, _("Rapport déposé : votre encadrant est notifié."))
    return redirect("stages:mon_stage", pk)


@require_POST
@permission_requise("stage.demander")
@profil_requis(Etudiant)
def deposer_piece(request, pk):
    demande = _ma_demande(request, pk)
    form = PieceForm(request.POST, request.FILES)
    if not form.is_valid():
        for erreurs in form.errors.values():
            for e in erreurs:
                messages.error(request, e)
        return redirect(f"{demande_url(demande)}#indemnisation")

    def action():
        document = enregistrer_document(form.cleaned_data["fichier"], request.user)
        services.deposer_piece(demande, form.cleaned_data["type"], document, request.profil)

    executer(request, action, _("Pièce ajoutée."))
    return redirect(f"{demande_url(demande)}#indemnisation")


@require_POST
@permission_requise("stage.demander")
@profil_requis(Etudiant)
def deposer_indemnisation(request, pk):
    demande = _ma_demande(request, pk)
    executer(request, lambda: services.deposer_indemnisation(demande, request.profil),
             _("Dossier d'indemnisation déposé."))
    return redirect(f"{demande_url(demande)}#indemnisation")


def demande_url(demande):
    return reverse("stages:mon_stage", args=[demande.pk])


# ============================================================================
# documents (accès contrôlé)
# ============================================================================


def roles_sur(user, demande):
    """this that l'user can make on this demande ; empty = none accès."""
    profil = user.profil
    roles = set()
    if isinstance(profil, Etudiant) and demande.etudiant_id == profil.pk:
        roles.add("etudiant")
    if demande.statut != StatutDemande.A_CONFIRMER and services.contact_de(user, demande.entreprise):
        roles.add("entreprise")  # l'entreprise ne voit la demande d'un groupe qu'une fois tous d'accord
    if isinstance(profil, Enseignant) and demande.encadrant_id == profil.pk:
        roles.add("encadrant")
    if user.a_droit("stage.gerer"):
        roles.add("gestion")
    if (user.a_droit("convention.signer") or user.a_droit("attestation.signer")) and demande.get_convention():
        roles.add("signataire")
    if user.a_droit("indemnisation.traiter") and demande.get_indemnisation() is not None:
        roles.add("comptabilite")
    return roles


def _reponse_pdf(octets, nom):
    reponse = HttpResponse(octets, content_type="application/pdf")
    reponse["Content-Disposition"] = f'attachment; filename="{nom}"'
    return reponse


@login_required
def document_demande(request, pk, quoi):
    demande = get_object_or_404(DemandeStage.objects.select_related("entreprise", "etudiant__filiere", "encadrant"),
                                pk=pk)
    roles = roles_sur(request.user, demande)
    if not roles:
        raise PermissionDenied
    if quoi in ("convention", "convention_signee"):
        convention = demande.get_convention()
        if convention is None:
            raise PermissionDenied
        if quoi == "convention_signee":
            if convention.document_signe is None:
                raise PermissionDenied
            return reponse_document(convention.document_signe)
        if convention.est_generee:  # exemplaire à day, with the signatures already apposées
            generateur = GenerateurConvention()
            return _reponse_pdf(generateur.rendre_pdf(convention), generateur.nom_fichier(convention))
        return reponse_document(convention.document)
    if quoi == "attestation":
        attestation = demande.get_attestation()
        if attestation is None or ("etudiant" in roles and not attestation.est_delivree and len(roles) == 1):
            raise PermissionDenied
        if attestation.delivree_par_entreprise:
            return reponse_document(attestation.document)
        generateur = GenerateurAttestation()
        return _reponse_pdf(generateur.rendre_pdf(attestation), generateur.nom_fichier(attestation))
    if quoi == "rapport":
        rapport = demande.get_rapport()
        if rapport is None or roles == {"comptabilite"}:
            raise PermissionDenied
        return reponse_document(rapport.document)
    raise PermissionDenied


@login_required
def piece(request, pk):
    p = get_object_or_404(PieceJustificative.objects.select_related("demande__entreprise", "document"), pk=pk)
    roles = roles_sur(request.user, p.demande)
    if not roles & {"etudiant", "gestion", "comptabilite"}:
        raise PermissionDenied
    return reponse_document(p.document)


# ============================================================================
# Fiche d'a demande (responsable of internships, company, encadrant, comptabilité)
# ============================================================================


@login_required
def demande(request, pk):
    d = get_object_or_404(DemandeStage.objects.select_related("entreprise", "offre", "encadrant", "etudiant__filiere",
                                                              "decide_par"), pk=pk)
    roles = roles_sur(request.user, d) - {"etudiant"}
    if not roles:
        raise PermissionDenied
    convention = d.get_convention()
    attestation = d.get_attestation()
    rapport = d.get_rapport()
    dossier = d.get_indemnisation()
    gestion, entreprise = "gestion" in roles, "entreprise" in roles
    pour_entreprise = gestion or entreprise
    contexte = {
        "d": d, "roles": roles, "etapes": services.etapes(d), "convention": convention, "attestation": attestation,
        "rapport": rapport, "peut_lire_rapport": roles != {"comptabilite"}, "evaluation": d.get_evaluation(), "dossier": dossier,
        "pieces": d.pieces.select_related("document", "controlee_par"), "saisie_papier": gestion and not entreprise,
        "signatures_convention": convention.document.signatures.select_related("signataire") if convention else [],
        "signatures_attestation": (attestation.document.signatures.select_related("signataire")
                                   if attestation else []),
        "groupe": [m for m in services.groupe_de(d)
                   if gestion or m.motif_refus not in services.MOTIFS_JAMAIS_ENVOYEE], "liens_groupe": pour_entreprise,
        "historique": JournalAudit.objects.filter(cible=d.cible_audit).select_related("utilisateur")[:30],
    }
    if pour_entreprise and d.statut == StatutDemande.DEPOSEE:
        contexte["form_decision"] = DecisionDemandeForm()
    if gestion and d.statut == StatutDemande.VALIDEE and convention is None:
        contexte["form_convention"] = ConventionForm(demande=d)
    if pour_entreprise and convention and convention.peut("signer"):
        contexte["form_signature"] = SignatureScanForm(obligatoire=not entreprise)
    if gestion and convention and convention.peut("resilier") and attestation is None:
        contexte["form_resiliation"] = MotifForm()
    convention_signee = convention is not None and convention.etat == EtatConvention.SIGNEE
    if pour_entreprise and convention_signee and attestation is None:
        contexte["form_evaluation"] = EvaluationForm(initial={
            "note": contexte["evaluation"].note, "appreciation": contexte["evaluation"].appreciation,
        } if contexte["evaluation"] else None)
    if "encadrant" in roles and rapport and not rapport.valide:
        contexte["form_rapport"] = StatuerRapportForm()
    if gestion and convention_signee and attestation is None and rapport and rapport.valide:
        contexte["peut_etablir_attestation"] = True
        if d.entreprise.convention_propre:
            contexte["form_attestation"] = AttestationForm()
    if pour_entreprise and attestation and attestation.statut == StatutAttestation.EN_ATTENTE_ENTREPRISE:
        contexte["form_signature_attestation"] = SignatureScanForm(obligatoire=not entreprise)
    if dossier:
        if gestion and dossier.statut == StatutIndemnisation.DEPOSE:
            contexte["peut_transmettre"] = dossier.verifier_pieces()
            contexte["form_rejet"] = MotifForm()
        if "comptabilite" in roles and dossier.statut == StatutIndemnisation.PIECES_VERIFIEES:
            contexte["form_montant"] = MontantForm(initial={"montant": dossier.montant})
            contexte["form_rejet"] = MotifForm()
        if "comptabilite" in roles and dossier.statut == StatutIndemnisation.VALIDE:
            contexte["form_paiement"] = PaiementForm()
    contexte["controle_pieces"] = gestion and (dossier is None or dossier.statut in (
        StatutIndemnisation.DEPOSE, StatutIndemnisation.REJETE))
    return render(request, "stages/demande.html", contexte)


def _demande_avec_roles(request, pk, *roles_autorises):
    d = get_object_or_404(DemandeStage.objects.select_related("entreprise", "etudiant", "encadrant"), pk=pk)
    if not roles_sur(request.user, d) & set(roles_autorises):
        raise PermissionDenied
    return d


def _erreurs_formulaire(request, form):
    for erreurs in form.errors.values():
        for e in erreurs:
            messages.error(request, e)


def _retour(d, ancre=""):
    return redirect(reverse("stages:demande", args=[d.pk]) + (f"#{ancre}" if ancre else ""))


@require_POST
@login_required
def decider(request, pk):
    d = _demande_avec_roles(request, pk, "gestion", "entreprise")
    form = DecisionDemandeForm(request.POST)
    if form.is_valid():
        accepter = form.cleaned_data["decision"] == "accepter"
        executer(request, lambda: services.decider_demande(d, request.user, accepter, form.cleaned_data["motif"]),
                 _("Stage accepté : l'étudiant et le responsable des stages sont notifiés.") if accepter
                 else _("Demande refusée : l'étudiant est notifié."))
    else:
        _erreurs_formulaire(request, form)
    return _retour(d)


@require_POST
@permission_requise("stage.gerer")
def etablir_convention(request, pk):
    d = get_object_or_404(DemandeStage.objects.select_related("entreprise"), pk=pk)
    form = ConventionForm(request.POST, request.FILES, demande=d)
    if form.is_valid():
        def action():
            fichier = form.cleaned_data.get("document_entreprise")
            document = enregistrer_document(fichier, request.user) if fichier else None
            services.etablir_convention(d, request.user, form.cleaned_data["encadrant"], document)
        executer(request, action, _("Convention établie et transmise au vice-doyen pour signature."))
    else:
        _erreurs_formulaire(request, form)
    return _retour(d, "convention")


@require_POST
@login_required
def signer_convention_entreprise(request, pk):
    d = _demande_avec_roles(request, pk, "gestion", "entreprise")
    convention = get_object_or_404(ConventionStage, demande=d)
    form = SignatureScanForm(request.POST, request.FILES, obligatoire=not services.contact_de(request.user, d.entreprise))
    if form.is_valid():
        def action():
            fichier = form.cleaned_data.get("scan")
            document = enregistrer_document(fichier, request.user) if fichier else None
            services.signer_convention_entreprise(convention, request.user, document)
        executer(request, action, _("Convention signée : le stage peut commencer."))
    else:
        _erreurs_formulaire(request, form)
    return _retour(d, "convention")


@require_POST
@permission_requise("stage.gerer")
def resilier_convention(request, pk):
    d = get_object_or_404(DemandeStage, pk=pk)
    convention = get_object_or_404(ConventionStage, demande=d)
    form = MotifForm(request.POST)
    if form.is_valid():
        executer(request, lambda: services.resilier_convention(convention, request.user, form.cleaned_data["motif"]),
                 _("Convention résiliée."))
    else:
        _erreurs_formulaire(request, form)
    return _retour(d, "convention")


@require_POST
@login_required
def evaluer(request, pk):
    d = _demande_avec_roles(request, pk, "gestion", "entreprise")
    form = EvaluationForm(request.POST)
    if form.is_valid():
        executer(request, lambda: services.evaluer_stagiaire(d, request.user, form.cleaned_data["note"],
                                                             form.cleaned_data["appreciation"]),
                 _("Évaluation enregistrée."))
    else:
        _erreurs_formulaire(request, form)
    return _retour(d, "evaluation")


@require_POST
@login_required
def statuer_rapport(request, pk):
    d = _demande_avec_roles(request, pk, "encadrant")
    rapport = d.get_rapport()
    form = StatuerRapportForm(request.POST)
    if rapport is None:
        raise PermissionDenied
    if form.is_valid():
        valider = form.cleaned_data["decision"] == "valider"
        executer(request, lambda: services.statuer_rapport(rapport, request.user.profil, valider,
                                                           form.cleaned_data["remarque"]),
                 _("Rapport validé.") if valider else _("Corrections demandées à l'étudiant."))
    else:
        _erreurs_formulaire(request, form)
    return _retour(d, "rapport")


@require_POST
@permission_requise("stage.gerer")
def etablir_attestation(request, pk):
    d = get_object_or_404(DemandeStage.objects.select_related("entreprise"), pk=pk)
    fichier = None
    if d.entreprise.convention_propre:
        form = AttestationForm(request.POST, request.FILES)
        if not form.is_valid():
            _erreurs_formulaire(request, form)
            return _retour(d, "attestation")
        fichier = form.cleaned_data["document_entreprise"]

    def action():
        document = enregistrer_document(fichier, request.user) if fichier else None
        services.etablir_attestation(d, request.user, document)

    executer(request, action, _("Attestation établie."))
    return _retour(d, "attestation")


@require_POST
@login_required
def signer_attestation_entreprise(request, pk):
    d = _demande_avec_roles(request, pk, "gestion", "entreprise")
    attestation = get_object_or_404(AttestationStage, demande=d)
    form = SignatureScanForm(request.POST, request.FILES, obligatoire=not services.contact_de(request.user, d.entreprise))
    if form.is_valid():
        def action():
            fichier = form.cleaned_data.get("scan")
            document = enregistrer_document(fichier, request.user) if fichier else None
            services.signer_attestation_entreprise(attestation, request.user, document)
        executer(request, action, _("Attestation signée : transmise au vice-doyen."))
    else:
        _erreurs_formulaire(request, form)
    return _retour(d, "attestation")


@require_POST
@permission_requise("stage.gerer")
def controler_piece(request, pk):
    p = get_object_or_404(PieceJustificative.objects.select_related("demande"), pk=pk)
    form = ControlePieceForm(request.POST)
    if form.is_valid():
        valide = form.cleaned_data["decision"] == "accepter"
        executer(request, lambda: services.controler_piece(p, request.user, valide, form.cleaned_data["remarque"]),
                 _("Pièce acceptée.") if valide else _("Pièce refusée : l'étudiant est notifié."))
    else:
        _erreurs_formulaire(request, form)
    return _retour(p.demande, "indemnisation")


def _dossier(request, pk):
    return get_object_or_404(DossierIndemnisation.objects.select_related("demande"), pk=pk)


@require_POST
@permission_requise("stage.gerer")
def transmettre_indemnisation(request, pk):
    dossier = _dossier(request, pk)
    executer(request, lambda: services.transmettre_indemnisation(dossier, request.user),
             _("Dossier transmis à la comptabilité."))
    return _retour(dossier.demande, "indemnisation")


@require_POST
@permission_requise("indemnisation.traiter")
def valider_indemnisation(request, pk):
    dossier = _dossier(request, pk)
    form = MontantForm(request.POST)
    if form.is_valid():
        executer(request, lambda: services.valider_indemnisation(dossier, request.user, form.cleaned_data["montant"]),
                 _("Dossier validé pour paiement."))
    else:
        _erreurs_formulaire(request, form)
    return _retour(dossier.demande, "indemnisation")


@require_POST
@permission_requise("indemnisation.traiter")
def payer_indemnisation(request, pk):
    dossier = _dossier(request, pk)
    form = PaiementForm(request.POST)
    if form.is_valid():
        executer(request, lambda: services.payer_indemnisation(dossier, request.user, form.cleaned_data["reference"]),
                 _("Paiement enregistré."))
    else:
        _erreurs_formulaire(request, form)
    return _retour(dossier.demande, "indemnisation")


@require_POST
@permission_requise("stage.gerer", "indemnisation.traiter")
def rejeter_indemnisation(request, pk):
    dossier = _dossier(request, pk)
    form = MotifForm(request.POST)
    if form.is_valid():
        executer(request, lambda: services.rejeter_indemnisation(dossier, request.user, form.cleaned_data["motif"]),
                 _("Dossier renvoyé à l'étudiant pour complément."))
    else:
        _erreurs_formulaire(request, form)
    return _retour(dossier.demande, "indemnisation")


# ============================================================================
# Listes
# ============================================================================

FILTRES_DEMANDES = [
    ("a_traiter", gettext_noop("À traiter"), None),
    ("en_cours", gettext_noop("En cours"), None),
    ("terminees", gettext_noop("Clôturées"), [StatutDemande.TERMINEE]),
    ("toutes", gettext_noop("Toutes"), None),
]


def _filtrer_gestion(qs, filtre):
    if filtre == "a_traiter":
        return qs.filter(
            Q(statut=StatutDemande.VALIDEE, convention__isnull=True)
            | Q(statut=StatutDemande.DEPOSEE, entreprise__contacts__isnull=True)
            | Q(convention__etat=EtatConvention.SIGNEE, rapport__valide=True, attestation__isnull=True)
            | Q(indemnisation__statut=StatutIndemnisation.DEPOSE)
        ).distinct()
    if filtre == "en_cours":
        return qs.filter(statut__in=[StatutDemande.DEPOSEE, StatutDemande.VALIDEE, StatutDemande.CONVENTION_GENEREE])
    if filtre == "terminees":
        return qs.filter(statut=StatutDemande.TERMINEE)
    return qs


def _page_demandes(request, qs, titre, sous_titre, filtres=True, defaut="a_traiter"):
    filtre = request.GET.get("filtre", defaut if filtres else "toutes")
    q = request.GET.get("q", "").strip()
    if filtres:
        qs = _filtrer_gestion(qs, filtre)
    if q:
        qs = qs.filter(Q(etudiant__nom_complet__icontains=q) | Q(entreprise__raison_sociale__icontains=q)
                       | Q(sujet_stage__icontains=q) | Q(etudiant__matricule__icontains=q))
    page = Paginator(qs.select_related("etudiant__filiere", "entreprise", "encadrant", "convention", "attestation"),
                     20).get_page(request.GET.get("page"))
    return render(request, "stages/liste_demandes.html", {
        "page": page, "titre": titre, "sous_titre": sous_titre, "filtre": filtre, "q": q,
        "filtres": FILTRES_DEMANDES if filtres else None,
        "filtres_url": "&".join(p for p in [f"filtre={filtre}" if filtres else "", f"q={q}" if q else ""] if p),
    })


@permission_requise("stage.gerer")
def demandes(request):
    return _page_demandes(request, DemandeStage.objects.all(), _("Demandes de stage"),
                          _("Conventions à établir, décisions à saisir pour les entreprises sans compte, "
                             "attestations et dossiers d'indemnisation."))


def _contact(request):
    profil = request.user.profil
    if not isinstance(profil, ContactEntreprise):
        raise PermissionDenied
    return profil


@permission_requise("offre.gerer")
def demandes_recues(request):
    contact = _contact(request)
    qs = DemandeStage.objects.filter(entreprise=contact.entreprise).exclude(
        statut__in=[StatutDemande.ANNULEE, StatutDemande.A_CONFIRMER])
    return _page_demandes(request, qs, _("Demandes reçues"), _("Candidatures de stage adressées à %(entreprise)s.") % {"entreprise": contact.entreprise},
                          filtres=False)


@permission_requise("offre.gerer")
def stagiaires(request):
    contact = _contact(request)
    qs = DemandeStage.objects.filter(entreprise=contact.entreprise, convention__isnull=False).exclude(
        statut=StatutDemande.ANNULEE)
    return _page_demandes(request, qs, _("Stagiaires"), _("Stagiaires dont la convention est établie : signatures, évaluation et attestation."), filtres=False)


@login_required
@profil_requis(Enseignant)
def stagiaires_encadres(request):
    qs = DemandeStage.objects.filter(encadrant=request.profil).exclude(statut=StatutDemande.ANNULEE)
    return _page_demandes(request, qs, _("Stagiaires encadrés"),
                          _("Stages dont vous êtes l'encadrant académique : suivi et validation du rapport."),
                          filtres=False)


@permission_requise("stage.gerer")
def documents(request):
    onglet = request.GET.get("onglet", "conventions")
    if onglet == "attestations":
        objets = AttestationStage.objects.select_related("demande__etudiant", "demande__entreprise")
    else:
        onglet = "conventions"
        objets = ConventionStage.objects.select_related("demande__etudiant", "demande__entreprise", "valide_par")
    etat = request.GET.get("etat", "")
    if etat:
        objets = objets.filter(**({"statut": etat} if onglet == "attestations" else {"etat": etat}))
    page = Paginator(objets, 25).get_page(request.GET.get("page"))
    compteurs = {
        "conventions": dict(ConventionStage.objects.values_list("etat").annotate(n=Count("pk"))),
        "attestations": dict(AttestationStage.objects.values_list("statut").annotate(n=Count("pk"))),
    }
    return render(request, "stages/gestion/documents.html", {
        "onglet": onglet, "page": page, "etat": etat, "compteurs": compteurs,
        "etats": EtatConvention.choices if onglet == "conventions" else StatutAttestation.choices,
        "filtres_url": f"onglet={onglet}" + (f"&etat={etat}" if etat else ""),
    })


@permission_requise("stage.gerer", "indemnisation.traiter")
def indemnisations(request):
    gestion = request.user.a_droit("stage.gerer")
    qs = DossierIndemnisation.objects.select_related("demande__etudiant__filiere", "demande__entreprise", "agent")
    if not gestion:
        qs = qs.exclude(statut__in=[StatutIndemnisation.DEPOSE, StatutIndemnisation.REJETE])
    statut = request.GET.get("statut", "")
    if statut:
        qs = qs.filter(statut=statut)
    compteurs = dict(qs.model.objects.values_list("statut").annotate(n=Count("pk")))
    statuts = [(v, l, compteurs.get(v, 0)) for v, l in StatutIndemnisation.choices
               if gestion or v not in (StatutIndemnisation.DEPOSE, StatutIndemnisation.REJETE)]
    total_paye = sum((d.montant or 0) for d in DossierIndemnisation.objects.filter(statut=StatutIndemnisation.PAYE))
    return render(request, "stages/indemnisations.html", {
        "dossiers": qs, "statut": statut, "statuts": statuts, "gestion": gestion, "total_paye": total_paye,
    })


# ============================================================================
# Signatures (vice-doyen, doyen)
# ============================================================================


@permission_requise("convention.signer", "attestation.signer")
def a_signer(request):
    user = request.user
    conventions = attestations_visa = attestations_finales = []
    if user.a_droit("convention.signer"):
        conventions = ConventionStage.objects.filter(etat=EtatConvention.EN_ATTENTE).select_related(
            "demande__etudiant__filiere", "demande__entreprise", "demande__encadrant")
        attestations_visa = AttestationStage.objects.filter(statut=StatutAttestation.EN_ATTENTE_VICE_DOYEN)
    if user.a_droit("attestation.signer"):
        attestations_finales = AttestationStage.objects.filter(statut=StatutAttestation.EN_ATTENTE_DOYEN)
    if request.method == "POST":
        signees = 0
        for pk in request.POST.getlist("conventions"):
            c = ConventionStage.objects.filter(pk=pk).first()
            if c and executer(request, lambda c=c: services.signer_convention_faculte(c, user), None):
                signees += 1
        for pk in request.POST.getlist("attestations"):
            a = AttestationStage.objects.filter(pk=pk).first()
            if a is None:
                continue
            if a.statut == StatutAttestation.EN_ATTENTE_VICE_DOYEN and user.a_droit("convention.signer"):
                ok = executer(request, lambda a=a: services.viser_attestation(a, user), None)
            elif a.statut == StatutAttestation.EN_ATTENTE_DOYEN and user.a_droit("attestation.signer"):
                ok = executer(request, lambda a=a: services.signer_attestation_doyen(a, user), None)
            else:
                ok = False
            signees += ok
        if signees:
            messages.success(request, _("%(signees)s document(s) signé(s).") % {"signees": signees})
        elif not messages.get_messages(request):
            messages.warning(request, _("Sélectionnez au moins un document."))
        return redirect("stages:a_signer")
    relations = "demande__etudiant__filiere", "demande__entreprise"
    return render(request, "stages/signatures.html", {
        "conventions": conventions,
        "attestations_visa": attestations_visa.select_related(*relations) if attestations_visa else [],
        "attestations_finales": attestations_finales.select_related(*relations) if attestations_finales else [],
        "signees_recemment": JournalAudit.objects.filter(
            utilisateur=user, action__in=["CONVENTION_VALIDEE", "ATTESTATION_VISEE", "ATTESTATION_SIGNEE"])[:8],
    })


# ============================================================================
# Portail company : offres
# ============================================================================


@permission_requise("offre.gerer")
def mes_offres(request):
    contact = _contact(request)
    offres_ = contact.entreprise.offres.annotate(
        nb_demandes=Count("demandes", filter=~Q(demandes__statut__in=[StatutDemande.ANNULEE,
                                                                      StatutDemande.A_CONFIRMER])),
        nb_acceptees=Count("demandes", filter=Q(demandes__statut__in=[
            StatutDemande.VALIDEE, StatutDemande.CONVENTION_GENEREE, StatutDemande.TERMINEE])))
    return render(request, "stages/entreprise/offres.html", {"offres": offres_, "entreprise": contact.entreprise})


@permission_requise("offre.gerer")
def editer_offre(request, pk=None):
    contact = _contact(request)
    offre = get_object_or_404(OffreStage, pk=pk, entreprise=contact.entreprise) if pk else OffreStage(
        entreprise=contact.entreprise)
    form = OffreForm(request.POST or None, instance=offre)
    if request.method == "POST" and form.is_valid():
        offre = form.save(commit=False)
        try:
            services.enregistrer_offre(offre, request.user)
            if "publier" in request.POST and not offre.publiee:
                services.publier_offre(offre, request.user)
        except ValidationError as e:
            form.add_error(None, e)
        else:
            messages.success(request, _("Offre publiée.") if offre.publiee else _("Offre enregistrée (brouillon)."))
            return redirect("stages:mes_offres")
    return render(request, "stages/entreprise/offre_form.html", {"form": form, "offre": offre})


@require_POST
@permission_requise("offre.gerer")
def basculer_offre(request, pk, action):
    contact = _contact(request)
    offre = get_object_or_404(OffreStage, pk=pk, entreprise=contact.entreprise)
    if action == "publier":
        executer(request, lambda: services.publier_offre(offre, request.user), _("Offre publiée."))
    elif action == "cloturer":
        executer(request, lambda: services.cloturer_offre(offre, request.user), _("Offre clôturée."))
    return redirect("stages:mes_offres")


# ============================================================================
# Responsable of internships : companies
# ============================================================================


@permission_requise("stage.gerer")
def entreprises(request):
    q = request.GET.get("q", "").strip()
    qs = Entreprise.objects.annotate(
        nb_stages=Count("demandes", filter=~Q(demandes__statut__in=[StatutDemande.ANNULEE, StatutDemande.REFUSEE]),
                        distinct=True),
        nb_contacts=Count("contacts", filter=Q(contacts__is_active=True), distinct=True),
        nb_offres=Count("offres", filter=Q(offres__publiee=True, offres__cloturee=False), distinct=True))
    if q:
        qs = qs.filter(Q(raison_sociale__icontains=q) | Q(secteur__icontains=q) | Q(adresse__icontains=q))
    return render(request, "stages/gestion/entreprises.html", {"entreprises": qs, "q": q})


@permission_requise("stage.gerer")
def editer_entreprise(request, pk=None):
    entreprise = get_object_or_404(Entreprise, pk=pk) if pk else Entreprise()
    form = EntrepriseForm(request.POST or None, instance=entreprise)
    if request.method == "POST" and form.is_valid():
        creation = entreprise.pk is None
        entreprise = form.save()
        journaliser(request.user, "ENTREPRISE_CREEE" if creation else "ENTREPRISE_MODIFIEE",
                    f"Entreprise#{entreprise.pk}", entreprise.raison_sociale)
        messages.success(request, _("Entreprise enregistrée."))
        return redirect("stages:entreprises")
    return render(request, "stages/gestion/entreprise_form.html", {"form": form, "entreprise": entreprise})
