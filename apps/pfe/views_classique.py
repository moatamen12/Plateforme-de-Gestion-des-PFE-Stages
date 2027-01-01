"""
Vues of circuit PFE classique (phase 2) : vœux of binômes, affectation by
mérite (responsable of program), recours, plan d'action (vice-doyen) and
binômes encadrés (teacher).
"""

from collections import Counter

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Prefetch, Q, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from apps.accounts import rbac
from apps.accounts.models import Enseignant, Etudiant
from apps.accounts.permissions import permission_requise

from . import services, services_classique
from .forms import AffectationManuelleForm, QuotasForm, RecoursForm, TraitementRecoursForm
from .models import (
    Affectation,
    Binome,
    CampagneAffectation,
    MembreBinome,
    OrigineSujet,
    QuotaFiliere,
    Recours,
    StatutRecours,
    StatutSujet,
    SujetPFE,
    TypeSujet,
)
from .services import demandes_pour, motif_projet_ferme
from .strategies import binomes_par_merite
from .views import _executer, annee_courante, autre_parcours, campagne_courante, profil_requis

# ============================================================================
# student : vœux classés
# ============================================================================


def _binome_classique(etudiant):
    campagne = campagne_courante(TypeSujet.CLASSIQUE)
    return campagne, (services.binome_de(etudiant, campagne) if campagne else None)


@permission_requise("candidature.deposer")
@profil_requis(Etudiant)
def voeux(request):
    etudiant = request.profil
    campagne, mon_binome = _binome_classique(etudiant)
    contexte = {
        "campagne": campagne, "binome": mon_binome, "autre_parcours": autre_parcours(etudiant, campagne),
        "nb_max": services_classique.nb_max_voeux(),
    }
    if mon_binome is not None:
        lancement = services_classique.lancement_de(campagne, mon_binome.filiere)
        publie = bool(lancement and lancement.est_publie)
        mes_voeux = list(mon_binome.voeux())
        modifiable = campagne.est_ouverte() and not mon_binome.affectations.exists()
        affectation = mon_binome.affectation() if publie else None
        recours = mon_binome.recours.select_related("nouveau_sujet").first()
        contexte.update({
            "voeux": mes_voeux, "modifiable": modifiable,
            "publie": publie, "lancement": lancement, "affectation": affectation, "recours": recours,
            "peut_recourir": bool(affectation and lancement.recours_ouverts() and recours is None),
        })
        if modifiable:
            sujets = (SujetPFE.objects.filter(campagne=campagne, filiere=mon_binome.filiere,
                                              statut=StatutSujet.PUBLIE, origine=OrigineSujet.ENSEIGNANT)
                      .select_related("enseignant").order_by("titre"))
            q = request.GET.get("q", "").strip()
            if q:
                sujets = sujets.filter(Q(titre__icontains=q) | Q(description__icontains=q)
                                       | Q(technologies__icontains=q) | Q(enseignant__nom_complet__icontains=q))
            rangs = {v.sujet_id: v.rang for v in mes_voeux}
            contexte.update({"sujets": [(s, rangs.get(s.pk)) for s in sujets], "q": q,
                             "complet": len(mes_voeux) >= contexte["nb_max"]})
    return render(request, "pfe/etudiant/voeux.html", contexte)


@require_POST
@permission_requise("candidature.deposer")
@profil_requis(Etudiant)
def modifier_voeux(request, action, pk):
    sujet = get_object_or_404(SujetPFE, pk=pk, type=TypeSujet.CLASSIQUE)
    mon_binome = services.binome_de(request.profil, sujet.campagne)
    if mon_binome is None:
        raise Http404
    acteur = request.user
    operations = {
        "ajouter": (lambda: services_classique.ajouter_voeu(mon_binome, sujet, acteur),
                    _("« %(titre)s » ajouté à vos vœux.") % {"titre": sujet.titre}),
        "monter": (lambda: services_classique.deplacer_voeu(mon_binome, sujet, -1, acteur), None),
        "descendre": (lambda: services_classique.deplacer_voeu(mon_binome, sujet, +1, acteur), None),
        "retirer": (lambda: services_classique.retirer_voeu(mon_binome, sujet, acteur), _("Vœu retiré.")),
    }
    if action not in operations:
        raise Http404
    operation, succes = operations[action]
    _executer(request, operation, succes)
    ancre = f"#sujet-{sujet.pk}" if action == "ajouter" else "#mes-voeux"
    return redirect(reverse("pfe:voeux") + ancre)


@permission_requise("candidature.deposer")
@profil_requis(Etudiant)
def deposer_recours(request):
    campagne, mon_binome = _binome_classique(request.profil)
    if mon_binome is None:
        raise Http404
    lancement = services_classique.lancement_de(campagne, mon_binome.filiere)
    affectation = mon_binome.affectation()
    if not (lancement and lancement.est_publie and affectation) or not lancement.recours_ouverts() \
            or mon_binome.recours.exists():
        messages.info(request, _("Le dépôt d'un recours n'est pas possible pour votre groupe."))
        return redirect("pfe:voeux")
    form = RecoursForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if _executer(request, lambda: services_classique.deposer_recours(mon_binome, form.cleaned_data["motif"],
                                                                         request.user),
                     _("Recours envoyé au responsable de filière. Vous serez notifié de sa réponse.")):
            return redirect("pfe:voeux")
    return render(request, "pfe/etudiant/recours.html", {
        "form": form, "affectation": affectation, "limite": lancement.date_limite_recours(),
    })


# ============================================================================
# Responsable of program : affectation by mérite
# ============================================================================


def _choix_campagne_filiere(request):
    """
    Campagne classique and program demandées, limitées à the portée of l'user.
    En consultation (GET), on retombe on the campagne courante and the first program ;
    a action (POST) must désigner exactement a campagne and a program of its portée.
    """
    donnees = request.POST if request.method == "POST" else request.GET
    filieres = rbac.filieres_couvertes(request.user, "affectation.lancer").order_by("code")
    campagnes = CampagneAffectation.objects.filter(type=TypeSujet.CLASSIQUE).order_by("-annee_universitaire")
    choix_c, choix_f = donnees.get("campagne", ""), donnees.get("filiere", "")
    campagne = campagnes.filter(pk=choix_c).first() if choix_c.isdigit() else None
    filiere = filieres.filter(pk=choix_f).first() if choix_f.isdigit() else None
    if request.method == "POST":
        if campagne is None or filiere is None:
            raise PermissionDenied
    else:
        campagne = campagne or campagne_courante(TypeSujet.CLASSIQUE)
        filiere = filiere or filieres.first()
    return campagnes, filieres, campagne, filiere


def _retour_affectation(campagne, filiere):
    params = f"?campagne={campagne.pk}&filiere={filiere.pk}" if campagne and filiere else ""
    return redirect(reverse("pfe:affectation") + params)


def _etape(campagne, lancement):
    if campagne.etat != "CLOTUREE":
        return 1
    if lancement is None:
        return 2
    return 4 if lancement.est_publie else 3


@permission_requise("affectation.lancer")
def affectation(request):
    campagnes, filieres, campagne, filiere = _choix_campagne_filiere(request)
    contexte = {"campagnes": campagnes, "filieres": filieres, "campagne": campagne, "filiere": filiere}
    if campagne is None or filiere is None:
        return render(request, "pfe/filiere/affectation.html", contexte)

    lancement = services_classique.lancement_de(campagne, filiere)
    simulation = lancement is None
    resultat = (services_classique.simuler_affectation(campagne, filiere) if simulation
                else services_classique.classement(campagne, filiere))

    occupation = Counter(ligne.affectation.sujet_id for ligne in resultat.affectes)
    sujets = (SujetPFE.objects.filter(campagne=campagne, filiere=filiere, origine=OrigineSujet.ENSEIGNANT,
                                      statut__in=[StatutSujet.PUBLIE, StatutSujet.AFFECTE])
              .select_related("enseignant").order_by("titre"))
    lignes_sujets = [{"sujet": s, "occupees": occupation.get(s.pk, 0),
                      "libres": max(s.capacite_max - occupation.get(s.pk, 0), 0)} for s in sujets]
    nb_affectes = len(resultat.affectes)
    repartition = resultat.par_rang_obtenu()
    contexte.update({
        "lancement": lancement, "simulation": simulation, "resultat": resultat, "etape": _etape(campagne, lancement),
        "lignes_sujets": lignes_sujets,
        "places_total": sum(s.capacite_max for s in sujets),
        "places_libres": sum(ligne["libres"] for ligne in lignes_sujets),
        "repartition": [(rang, n, round(100 * n / nb_affectes) if nb_affectes else 0) for rang, n in repartition.items()],
        "taux_premier_voeu": round(100 * repartition.get(1, 0) / nb_affectes) if nb_affectes else None,
        "choix_sujets": list(AffectationManuelleForm(sujets=SujetPFE.objects.disponibles().filter(
            campagne=campagne, filiere=filiere, origine=OrigineSujet.ENSEIGNANT).select_related("enseignant")
        ).fields["sujet"].choices),
        "nb_recours": Recours.objects.filter(binome__in=Binome.objects.filter(campagne=campagne).de_filiere(filiere),
                                             statut=StatutRecours.EN_ATTENTE).count(),
    })
    return render(request, "pfe/filiere/affectation.html", contexte)


def _verifier_portee(request, filiere):
    if filiere is None or not request.user.a_droit("affectation.lancer", filiere):
        raise PermissionDenied


@require_POST
@permission_requise("affectation.lancer")
def lancer_affectation(request):
    _campagnes, _filieres, campagne, filiere = _choix_campagne_filiere(request)
    _verifier_portee(request, filiere)
    resultat = {}
    if _executer(request, lambda: resultat.update(r=services_classique.lancer_affectation(campagne, filiere,
                                                                                          request.user)), None):
        r = resultat["r"]
        messages.success(request, _("Affectation calculée : %(affectes)s groupe(s) affecté(s), %(non_affectes)s sans sujet. "
                                     "Vérifiez les résultats puis publiez-les.") % {"affectes": len(r.affectes), "non_affectes": len(r.non_affectes)})
    return _retour_affectation(campagne, filiere)


@require_POST
@permission_requise("affectation.lancer")
def publier_affectation(request):
    _campagnes, _filieres, campagne, filiere = _choix_campagne_filiere(request)
    _verifier_portee(request, filiere)
    _executer(request, lambda: services_classique.publier_affectation(campagne, filiere, request.user),
              _("Résultats publiés : les groupes et les encadrants sont notifiés."))
    return _retour_affectation(campagne, filiere)


@require_POST
@permission_requise("affectation.lancer")
def affecter_manuellement(request, pk):
    binome = get_object_or_404(Binome.objects.select_related("campagne"), pk=pk)
    filiere = binome.filiere
    _verifier_portee(request, filiere)
    sujets = SujetPFE.objects.filter(campagne=binome.campagne, filiere=filiere)
    form = AffectationManuelleForm(request.POST, sujets=sujets)
    if form.is_valid():
        sujet = form.cleaned_data["sujet"]
        _executer(request, lambda: services_classique.affecter_manuellement(binome, sujet, request.user),
                  _("Groupe %(binome)s affecté à « %(sujet)s ».") % {"binome": binome.nom, "sujet": sujet.titre})
    else:
        messages.error(request, _("Choisissez un sujet ayant encore une place."))
    return _retour_affectation(binome.campagne, filiere)


@require_POST
@permission_requise("affectation.lancer")
def retirer_affectation(request, pk):
    affectation_ = get_object_or_404(Affectation.objects.select_related("binome", "campagne"), pk=pk)
    filiere = affectation_.binome.filiere
    _verifier_portee(request, filiere)
    _executer(request, lambda: services_classique.retirer_affectation(affectation_, request.user),
              _("Affectation retirée : la place est libérée."))
    return _retour_affectation(affectation_.campagne, filiere)


# ============================================================================
# Responsable of program : recours
# ============================================================================


def _recours_de_portee(user):
    filieres = rbac.filieres_couvertes(user, "affectation.lancer")
    binomes = Binome.objects.filter(membres__etudiant__filiere__in=filieres).values("pk")
    return Recours.objects.filter(binome__in=binomes).select_related(
        "binome__campagne", "sujet_conteste__enseignant", "nouveau_sujet", "traite_par")


@permission_requise("affectation.lancer")
def recours_liste(request):
    onglet = request.GET.get("onglet", "en_attente")
    qs = _recours_de_portee(request.user)
    nb_en_attente = qs.filter(statut=StatutRecours.EN_ATTENTE).count()
    qs = qs.filter(statut=StatutRecours.EN_ATTENTE) if onglet == "en_attente" else qs.exclude(
        statut=StatutRecours.EN_ATTENTE)
    return render(request, "pfe/filiere/recours.html", {"recours": qs, "onglet": onglet,
                                                        "nb_en_attente": nb_en_attente})


@permission_requise("affectation.lancer")
def traiter_recours(request, pk):
    recours = get_object_or_404(_recours_de_portee(request.user), pk=pk)
    binome = recours.binome
    filiere = binome.filiere
    _verifier_portee(request, filiere)
    disponibles = (SujetPFE.objects.disponibles().filter(campagne=binome.campagne, filiere=filiere,
                                                         origine=OrigineSujet.ENSEIGNANT)
                   .exclude(pk=recours.sujet_conteste_id).select_related("enseignant"))
    form = TraitementRecoursForm(request.POST or None, sujets=disponibles)
    if request.method == "POST":
        if recours.traite:
            raise PermissionDenied
        if form.is_valid():
            accepter = form.cleaned_data["decision"] == "accepter"
            if _executer(request, lambda: services_classique.traiter_recours(
                    recours, request.user, accepter, form.cleaned_data["reponse"], form.cleaned_data["nouveau_sujet"]),
                    _("Recours traité : le groupe est notifié.")):
                return redirect("pfe:recours")
    classement_ids = list(binomes_par_merite(binome.campagne, filiere).values_list("pk", flat=True))
    return render(request, "pfe/filiere/traiter_recours.html", {
        "r": recours, "form": form, "membres": binome.etudiants, "voeux": binome.voeux(),
        "rang_merite": classement_ids.index(binome.pk) + 1 if binome.pk in classement_ids else None,
        "nb_binomes": len(classement_ids), "moyenne": binome.moyenne,
    })


# ============================================================================
# Vice-doyen : plan d'action and quotas
# ============================================================================


def _par_filiere(qs, **agregats):
    return {ligne["filiere"]: ligne for ligne in qs.values("filiere").annotate(**agregats)}


@permission_requise("quota.fixer")
def plan_action(request):
    campagnes = CampagneAffectation.objects.order_by("-annee_universitaire", "type")
    choix = request.POST.get("campagne") or request.GET.get("campagne", "")
    campagne = (campagnes.filter(pk=choix).first() if str(choix).isdigit() else None) or campagne_courante(
        TypeSujet.CLASSIQUE) or campagnes.first()
    contexte = {"campagnes": campagnes, "campagne": campagne}
    if campagne is None:
        return render(request, "pfe/plan/plan_action.html", contexte)

    filieres = list(rbac.filieres_couvertes(request.user, "quota.fixer").select_related("departement")
                    .order_by("departement__code", "code"))
    quotas = {q.filiere_id: q.nb_sujets for q in QuotaFiliere.objects.filter(campagne=campagne)}
    form = QuotasForm(request.POST or None, filieres=filieres, quotas=quotas)
    if request.method == "POST" and form.is_valid():
        resultat = {}
        if _executer(request, lambda: resultat.update(c=services_classique.fixer_quotas(campagne, form.quotas(),
                                                                                        request.user)), None):
            messages.success(request, _("Plan d'action enregistré (%(valeur)s quota(s) modifié(s)) ; les responsables de filière "
                                         "sont notifiés.") % {"valeur": len(resultat['c'])} if resultat["c"]
                             else _("Aucune modification."))
            return redirect(reverse("pfe:plan_action") + f"?campagne={campagne.pk}")

    sujets = SujetPFE.objects.filter(campagne=campagne, origine=OrigineSujet.ENSEIGNANT)
    proposes = _par_filiere(sujets.exclude(statut=StatutSujet.ARCHIVE), n=Count("pk"))
    publies = _par_filiere(sujets.filter(statut__in=[StatutSujet.PUBLIE, StatutSujet.AFFECTE]),
                           n=Count("pk"), places=Sum("capacite_max"))
    binomes = Counter(filiere_id for _binome_id, filiere_id in MembreBinome.objects.filter(campagne=campagne)
                      .order_by().values_list("binome_id", "etudiant__filiere_id").distinct())
    etudiants = dict(Etudiant.objects.filter(is_active=True).values("filiere").annotate(n=Count("pk"))
                     .values_list("filiere", "n"))
    lignes = []
    for f in filieres:
        nb_binomes = binomes.get(f.pk, 0)
        places = (publies.get(f.pk) or {}).get("places") or 0
        lignes.append({
            "filiere": f, "champ": form.champ(f), "etudiants": etudiants.get(f.pk, 0), "binomes": nb_binomes,
            "proposes": (proposes.get(f.pk) or {}).get("n", 0), "publies": (publies.get(f.pk) or {}).get("n", 0),
            "places": places, "couverture": None if not nb_binomes else places >= nb_binomes,
        })
    contexte.update({"form": form, "lignes": lignes,
                     "peut_capacite": request.user.a_droit("campagne.capacite")})
    return render(request, "pfe/plan/plan_action.html", contexte)


# ============================================================================
# teacher : binômes encadrés
# ============================================================================


@permission_requise("sujet.proposer")
@profil_requis(Enseignant)
def binomes_encadres(request):
    membres = Prefetch("binome__membres", queryset=MembreBinome.objects.select_related("etudiant__filiere"))
    affectations = (Affectation.objects.confirmees().filter(sujet__enseignant=request.profil)
                    .select_related("sujet", "campagne", "binome", "dossier").prefetch_related(membres)
                    .order_by("-campagne__annee_universitaire", "sujet__titre"))
    annee = annee_courante()
    attente = Counter(demandes_pour(request.profil).values_list("binome_id", flat=True))
    for a in affectations:
        a.nb_demandes = attente[a.binome_id]
        ouvert = hasattr(a, "dossier") and not motif_projet_ferme(a.dossier)
        a.places = max(0, a.binome.taille.maximum - len(a.binome.membres.all())) if ouvert else 0
    return render(request, "pfe/enseignant/binomes_encadres.html", {
        "affectations": affectations, "charge_max": request.profil.charge_max, "annee": annee,
        "charge_actuelle": sum(1 for a in affectations if a.campagne.annee_universitaire == annee),
    })
