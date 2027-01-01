import csv
import datetime
 
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST
 
from apps.core.audit import journaliser
from apps.core.models import JournalAudit, ParametrePlateforme
from apps.core.textes import en_francais, relire
 
from . import rbac
from .catalogue import PERMISSIONS
from .forms import (
    SLUG_PAR_MODELE,
    TYPES_COMPTE,
    AttributionRoleForm,
    DepartementForm,
    FiliereForm,
    ImportCSVForm,
    ParametresForm,
)
from .models import (
    AttributionRole,
    Departement,
    Filiere,
    Permission,
    Role,
    TypeRole,
    TypeUtilisateur,
    Utilisateur,
)
from .permissions import permission_requise
from .services import (
    COLONNES,
    attribuer_role_de_base,
    envoyer_lien_activation,
    importer_csv,
    preparer_compte_sans_mot_de_passe,
)
 
# permissions that the role Administrateur garde always (évite of themselves bloquer soi-même).
PERMISSIONS_VERROUILLEES_ADMIN = {"roles.configurer", "roles.attribuer", "comptes.gerer"}
 
 
# --- Mon Account -------------------------------------------------------------
 
 
@login_required
def mon_compte(request):
    attributions = (
        rbac.attributions_actives(request.user).select_related("role", "departement", "filiere")
    )
    return render(request, "accounts/mon_compte.html", {
        "profil": request.user.profil,
        "attributions": attributions,
    })
 
 
# --- Portée of management of accounts ------------------------------------------
 
 
def _gere_tous_les_comptes(user):
    return user.a_droit("comptes.gerer")
 
 
def comptes_visibles(user):
    if _gere_tous_les_comptes(user):
        return Utilisateur.objects.all()
    filieres = rbac.filieres_couvertes(user, "profils.gerer")
    departements = rbac.departements_couverts(user, "profils.gerer")
    return Utilisateur.objects.filter(
        Q(etudiant__filiere__in=filieres) | Q(enseignant__departement__in=departements)
    )
 
 
def peut_gerer_compte(user, compte):
    if _gere_tous_les_comptes(user):
        return True
    profil = compte.profil
    if compte.type_utilisateur == TypeUtilisateur.ETUDIANT:
        return user.a_droit("profils.gerer", profil.filiere)
    if compte.type_utilisateur == TypeUtilisateur.ENSEIGNANT:
        return user.a_droit("profils.gerer", profil.departement)
    return False
 
 
def _portee_formulaire(user):
    """Choix of filières/départements proposés in the formulaires of Account."""
    if _gere_tous_les_comptes(user):
        return {}
    return {
        "filieres": rbac.filieres_couvertes(user, "profils.gerer"),
        "departements": rbac.departements_couverts(user, "profils.gerer"),
    }
 
 
def types_creables(user):
    if _gere_tous_les_comptes(user):
        return list(TYPES_COMPTE)
    types = []
    if rbac.filieres_couvertes(user, "profils.gerer").exists():
        types.append("etudiant")
    if rbac.departements_couverts(user, "profils.gerer").exists():
        types.append("enseignant")
    return types
 
 
# --- users -----------------------------------------------------------
 
 
@permission_requise("comptes.gerer", "profils.gerer")
def utilisateurs(request):
    qs = comptes_visibles(request.user)
    q = request.GET.get("q", "").strip()
    type_filtre = request.GET.get("type", "")
    actif = request.GET.get("actif", "")
    if q:
        qs = qs.filter(Q(nom_complet__icontains=q) | Q(email__icontains=q) | Q(matricule__icontains=q))
    if type_filtre:
        qs = qs.filter(type_utilisateur=type_filtre)
    if actif in ("1", "0"):
        qs = qs.filter(is_active=actif == "1")
    page = Paginator(qs.order_by("nom_complet"), 25).get_page(request.GET.get("page"))
    creables = [(slug, TYPES_COMPTE[slug][2]) for slug in types_creables(request.user)]
    return render(request, "accounts/admin/utilisateurs.html", {
        "page": page,
        "q": q,
        "type_filtre": type_filtre,
        "actif": actif,
        "types": TypeUtilisateur.choices,
        "types_creables": creables,
        "filtres_url": _sans_page(request),
    })
 
 
def _sans_page(request):
    params = request.GET.copy()
    params.pop("page", None)
    return params.urlencode()
 
 
@permission_requise("comptes.gerer", "profils.gerer")
def creer_utilisateur(request, type_compte):
    if type_compte not in TYPES_COMPTE:
        raise Http404
    if type_compte not in types_creables(request.user):
        raise PermissionDenied
    _modele, form_class, libelle = TYPES_COMPTE[type_compte]
    form = form_class(request.POST or None, **_portee_formulaire(request.user))
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            compte = form.save(commit=False)
            preparer_compte_sans_mot_de_passe(compte)
            compte.save()
            attribuer_role_de_base(compte)
            journaliser(request.user, "COMPTE_CREE", compte.email, f"type={compte.type_utilisateur}")
        envoyer_lien_activation(compte, request)
        messages.success(request, _("Compte créé. Un lien d'activation a été envoyé à %(email)s.") % {"email": compte.email})
        return redirect("accounts:fiche_utilisateur", pk=compte.pk)
    return render(request, "accounts/admin/form_simple.html", {
        "titre": _("Nouveau compte — %(libelle)s") % {"libelle": libelle},
        "form": form,
        "retour": "accounts:utilisateurs",
        "bouton": _("Créer le compte"),
    })
 
 
def _compte_gerable(request, pk):
    compte = get_object_or_404(Utilisateur, pk=pk)
    if not peut_gerer_compte(request.user, compte):
        raise PermissionDenied
    return compte
 
 
def _rendre_fiche(request, compte, form=None, form_attribution=None):
    profil = compte.profil
    if form is None and profil is not None:
        form_class = TYPES_COMPTE[SLUG_PAR_MODELE[type(profil)]][1]
        form = form_class(instance=profil, **_portee_formulaire(request.user))
    peut_attribuer = request.user.a_droit("roles.attribuer")
    if form_attribution is None and peut_attribuer:
        form_attribution = AttributionRoleForm(instance=AttributionRole(utilisateur=compte))
    aujourd_hui = timezone.localdate()
    attributions = compte.attributions.select_related("role", "departement", "filiere")
    return render(request, "accounts/admin/fiche_utilisateur.html", {
        "compte": compte,
        "form": form,
        "form_attribution": form_attribution if compte.roles_attribuables() else None,
        "peut_attribuer": peut_attribuer,
        "attributions": [(a, a.est_active(aujourd_hui)) for a in attributions],
        "audit": JournalAudit.objects.filter(Q(cible=compte.email) | Q(utilisateur=compte))[:10]
        if request.user.a_droit("audit.consulter") else None,
    })
 
 
@permission_requise("comptes.gerer", "profils.gerer")
def fiche_utilisateur(request, pk):
    compte = _compte_gerable(request, pk)
    profil = compte.profil
    if request.method == "POST" and profil is not None:
        form_class = TYPES_COMPTE[SLUG_PAR_MODELE[type(profil)]][1]
        form = form_class(request.POST, instance=profil, **_portee_formulaire(request.user))
        if form.is_valid():
            with transaction.atomic():
                form.save()
                attribuer_role_de_base(profil)
                journaliser(request.user, "COMPTE_MODIFIE", compte.email,
                            "champs=" + ",".join(form.changed_data))
            messages.success(request, _("Profil enregistré."))
            return redirect("accounts:fiche_utilisateur", pk=compte.pk)
        return _rendre_fiche(request, compte, form=form)
    return _rendre_fiche(request, compte)
 
 
@require_POST
@permission_requise("comptes.gerer", "profils.gerer")
def basculer_actif(request, pk):
    compte = _compte_gerable(request, pk)
    if compte.pk == request.user.pk:
        messages.error(request, _("Vous ne pouvez pas désactiver votre propre compte."))
    else:
        compte.is_active = not compte.is_active
        compte.save(update_fields=["is_active"])
        action = "COMPTE_ACTIVE" if compte.is_active else "COMPTE_DESACTIVE"
        journaliser(request.user, action, compte.email)
        messages.success(request, _("Compte activé.") if compte.is_active else _("Compte désactivé."))
    return redirect("accounts:fiche_utilisateur", pk=compte.pk)
 
 
@require_POST
@permission_requise("comptes.gerer", "profils.gerer")
def renvoyer_activation(request, pk):
    compte = _compte_gerable(request, pk)
    envoyer_lien_activation(compte, request)
    journaliser(request.user, "LIEN_ACTIVATION_ENVOYE", compte.email)
    messages.success(request, _("Lien envoyé à %(email)s.") % {"email": compte.email})
    return redirect("accounts:fiche_utilisateur", pk=compte.pk)
 
 
# --- Attributions of roles ---------------------------------------------------
 
 
def _un_seul_changement_de_role():
    """Verrou commun : le second administrateur attend que le premier ait terminé."""
    Role.objects.select_for_update().get(code=TypeRole.ADMINISTRATEUR)
 
 
@require_POST
@permission_requise("roles.attribuer")
@transaction.atomic
def ajouter_attribution(request, pk):
    _un_seul_changement_de_role()
    compte = get_object_or_404(Utilisateur, pk=pk)
    form = AttributionRoleForm(request.POST, instance=AttributionRole(utilisateur=compte))
    if form.is_valid():
        attribution = form.save()
        journaliser(request.user, "ROLE_ATTRIBUE", compte.email, en_francais(attribution.__str__))
        messages.success(request, _("Rôle « %(role)s » attribué.") % {"role": _(attribution.role.libelle)})
        return redirect("accounts:fiche_utilisateur", pk=compte.pk)
    messages.error(request, _("L'attribution n'a pas été enregistrée : corrigez le formulaire."))
    return _rendre_fiche(request, compte, form_attribution=form)
 
 
def _reste_un_administrateur(compte):
    """Un autre compte actif peut-il encore gérer la plateforme ?"""
    admins = AttributionRole.objects.actives().filter(role__code=TypeRole.ADMINISTRATEUR)
    return (Utilisateur.objects.filter(is_active=True).exclude(pk=compte.pk)
            .filter(Q(is_superuser=True) | Q(pk__in=admins.values("utilisateur_id"))).exists())
 
 
@require_POST
@permission_requise("roles.attribuer")
@transaction.atomic
def retirer_attribution(request, pk):
    _un_seul_changement_de_role()
    aujourd_hui = timezone.localdate()
    attribution = AttributionRole.objects.select_related("role", "utilisateur").filter(pk=pk).first()
    if attribution is None:
        messages.error(request, _("Ce rôle a déjà été retiré."))
        return redirect("accounts:utilisateurs")
    compte = attribution.utilisateur
    erreur = None
    if attribution.date_fin and attribution.date_fin < aujourd_hui:
        erreur = _("Ce rôle a déjà été retiré.")
    elif attribution.role.code == TypeRole.ADMINISTRATEUR:
        if compte.pk == request.user.pk:
            erreur = _("Vous ne pouvez pas retirer votre propre rôle Administrateur.")
        elif not _reste_un_administrateur(compte):
            erreur = _("Impossible : c'est le dernier administrateur de la plateforme.")
    if erreur:
        messages.error(request, erreur)
        return redirect("accounts:fiche_utilisateur", pk=compte.pk)
    libelle = en_francais(attribution.__str__)
    attribution.terminer()
    journaliser(request.user, "ROLE_RETIRE", compte.email, libelle)
    messages.success(request, _("Rôle retiré : %(libelle)s.") % {"libelle": relire(libelle)})
    return redirect("accounts:fiche_utilisateur", pk=compte.pk)
 
 
@permission_requise("roles.configurer")
def matrice_roles(request):
    roles = list(Role.objects.prefetch_related("permissions").order_by("libelle"))
    permissions = list(Permission.objects.order_by("code"))
    if request.method == "POST":
        changements = []
        with transaction.atomic():
            for role in roles:
                voulues = {int(i) for i in request.POST.getlist(f"role_{role.pk}") if i.isdigit()}
                if role.code == TypeRole.ADMINISTRATEUR:
                    voulues |= {p.pk for p in permissions if p.code in PERMISSIONS_VERROUILLEES_ADMIN}
                actuelles = {p.pk for p in role.permissions.all()}
                if voulues != actuelles:
                    role.permissions.set(voulues)
                    changements.append(f"{role.code}: +{len(voulues - actuelles)} -{len(actuelles - voulues)}")
            if changements:
                journaliser(request.user, "PERMISSIONS_MODIFIEES", "matrice des rôles", "; ".join(changements))
        messages.success(request, _("Permissions enregistrées.") if changements else _("Aucune modification."))
        return redirect("accounts:matrice_roles")
    accordees = {(r.pk, p.pk) for r in roles for p in r.permissions.all()}
    lignes = [
        (p, [(r, (r.pk, p.pk) in accordees,
              r.code == TypeRole.ADMINISTRATEUR and p.code in PERMISSIONS_VERROUILLEES_ADMIN)
             for r in roles])
        for p in permissions
    ]
    return render(request, "accounts/admin/matrice_roles.html", {
        "roles": roles, "lignes": lignes, "catalogue": PERMISSIONS,
    })
 
 
# --- Référentiels (départements, filières) ----------------------------------
 
 
@permission_requise("referentiels.gerer")
def referentiels(request):
    user = request.user
    departements = Departement.objects.annotate(
        nb_enseignants=Count("enseignants", distinct=True),
    ).prefetch_related(
        Prefetch("filieres", queryset=Filiere.objects.annotate(nb_etudiants=Count("etudiants")))
    )
    return render(request, "accounts/admin/referentiels.html", {
        "departements": [
            (d, user.a_droit("referentiels.gerer", d),
             [(f, user.a_droit("referentiels.gerer", f)) for f in d.filieres.all()])
            for d in departements
        ],
        "peut_creer_departement": user.a_droit("referentiels.gerer", rbac.FACULTE),
        "peut_creer_filiere": rbac.departements_couverts(user, "referentiels.gerer").exists()
        or rbac.filieres_couvertes(user, "referentiels.gerer").exists(),
    })
 
 
def _formulaire_referentiel(request, form, titre, action, cible):
    if request.method == "POST" and form.is_valid():
        objet = form.save()
        journaliser(request.user, action, str(objet), cible)
        messages.success(request, _("« %(objet)s » enregistré.") % {"objet": objet})
        return redirect("accounts:referentiels")
    return render(request, "accounts/admin/form_simple.html", {
        "titre": titre, "form": form, "retour": "accounts:referentiels", "bouton": _("Enregistrer"),
    })
 
 
@permission_requise("referentiels.gerer")
def editer_departement(request, pk=None):
    departement = get_object_or_404(Departement, pk=pk) if pk else None
    cible = departement if departement else rbac.FACULTE
    if not request.user.a_droit("referentiels.gerer", cible):
        raise PermissionDenied
    form = DepartementForm(request.POST or None, instance=departement)
    titre = _("Modifier %(departement)s") % {"departement": departement} if departement else _("Nouveau département")
    return _formulaire_referentiel(request, form, titre, "REFERENTIEL_MODIFIE", "departement")
 
 
@permission_requise("referentiels.gerer")
def editer_filiere(request, pk=None):
    filiere = get_object_or_404(Filiere, pk=pk) if pk else None
    if filiere and not request.user.a_droit("referentiels.gerer", filiere):
        raise PermissionDenied
    departements = rbac.departements_couverts(request.user, "referentiels.gerer")
    if filiere:  # a responsable à portée program garde the department current
        departements = departements | Departement.objects.filter(pk=filiere.departement_id)
    elif not departements.exists():
        raise PermissionDenied
    form = FiliereForm(request.POST or None, instance=filiere, departements=departements.distinct())
    titre = _("Modifier %(filiere)s") % {"filiere": filiere} if filiere else _("Nouvelle filière")
    return _formulaire_referentiel(request, form, titre, "REFERENTIEL_MODIFIE", "filiere")
 
 
# --- Import CSV --------------------------------------------------------------
 
 
@permission_requise("comptes.gerer", "profils.gerer")
def import_csv(request):
    form = ImportCSVForm(request.POST or None, request.FILES or None)
    resultat = None
    if request.method == "POST" and form.is_valid():
        if _gere_tous_les_comptes(request.user):
            filieres, departements = Filiere.objects.all(), Departement.objects.all()
        else:
            filieres = rbac.filieres_couvertes(request.user, "profils.gerer")
            departements = rbac.departements_couverts(request.user, "profils.gerer")
        resultat = importer_csv(
            form.cleaned_data["fichier"], form.cleaned_data["type_import"],
            request.user, filieres, departements,
        )
        if resultat.ok:
            if form.cleaned_data["envoyer_activation"]:
                for compte in resultat.crees:
                    envoyer_lien_activation(compte, request)
            messages.success(
                request,
                _("Import terminé : %(crees)s compte(s) créé(s), %(mis_a_jour)s mis à jour.") % {"crees": len(resultat.crees), "mis_a_jour": len(resultat.mis_a_jour)},
            )
    return render(request, "accounts/admin/import_csv.html", {
        "form": form, "resultat": resultat, "colonnes": COLONNES,
    })
 
 
@permission_requise("comptes.gerer", "profils.gerer")
def modele_csv(request, type_import):
    if type_import not in COLONNES:
        raise Http404
    exemples = {
        "etudiants": ["E2026001", "Nom Prénom", "etudiant@exemple.dz", "M2-ISI", "14.25", "3"],
        "enseignants": ["P1001", "Nom Prénom", "enseignant@exemple.dz", "MI", "MCA", "4"],
    }
    reponse = HttpResponse(content_type="text/csv; charset=utf-8")
    reponse["Content-Disposition"] = f'attachment; filename="modele_{type_import}.csv"'
    reponse.write("\ufeff")  # BOM : Excel ouvre correctement the accents
    ecrivain = csv.writer(reponse, delimiter=";")
    ecrivain.writerow(COLONNES[type_import])
    ecrivain.writerow(exemples[type_import])
    return reponse
 
 
# --- parameters --------------------------------------------------------------
 
 
@permission_requise("parametres.gerer")
def parametres(request):
    form = ParametresForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            for cle in form.changed_data:
                parametre = ParametrePlateforme.objects.get(pk=cle)
                ancienne = parametre.valeur
                parametre.modifier(form.cleaned_data[cle])
                journaliser(request.user, "PARAMETRE_MODIFIE", cle, f"{ancienne} → {parametre.valeur}")
        messages.success(request, _("Paramètres enregistrés.") if form.changed_data else _("Aucune modification."))
        return redirect("accounts:parametres")
    return render(request, "accounts/admin/form_simple.html", {
        "titre": _("Paramètres de la plateforme"), "form": form, "bouton": _("Enregistrer"),
    })
 
 
# --- log d'audit ---------------------------------------------------------
 
 
def _date_ou_none(texte):
    try:
        return parse_date(texte) if texte else None
    except ValueError:
        return None
 
 
def _minuit(date):
    return timezone.make_aware(datetime.datetime.combine(date, datetime.time.min))
 
 
@permission_requise("audit.consulter")
def journal_audit(request):
    qs = JournalAudit.objects.select_related("utilisateur")
    action = request.GET.get("action", "")
    q = request.GET.get("q", "").strip()
    du, au = request.GET.get("du", ""), request.GET.get("au", "")
    if action:
        qs = qs.filter(action=action)
    if q:
        qs = qs.filter(Q(cible__icontains=q) | Q(utilisateur__email__icontains=q) | Q(details__icontains=q))
    date_du = _date_ou_none(du)
    date_au = _date_ou_none(au)
    # Bornes calculées ici : « date__date » not renvoie rien on a MySQL without tables of fuseaux horaires.
    if date_du:
        qs = qs.filter(date__gte=_minuit(date_du))
    if date_au:
        qs = qs.filter(date__lt=_minuit(date_au + datetime.timedelta(days=1)))
    page = Paginator(qs, 50).get_page(request.GET.get("page"))
    return render(request, "accounts/admin/journal_audit.html", {
        "page": page,
        "actions": JournalAudit.objects.order_by("action").values_list("action", flat=True).distinct(),
        "action": action, "q": q, "du": du, "au": au,
        "filtres_url": _sans_page(request),
    })
 


# import csv
# import datetime

# from django.contrib import messages
# from django.contrib.auth.decorators import login_required
# from django.core.exceptions import PermissionDenied
# from django.core.paginator import Paginator
# from django.db import transaction
# from django.db.models import Count, Prefetch, Q
# from django.http import Http404, HttpResponse
# from django.shortcuts import get_object_or_404, redirect, render
# from django.utils import timezone
# from django.utils.dateparse import parse_date
# from django.utils.translation import gettext as _
# from django.views.decorators.http import require_POST

# from apps.core.audit import journaliser
# from apps.core.models import JournalAudit, ParametrePlateforme
# from apps.core.textes import en_francais, relire

# from . import rbac
# from .catalogue import PERMISSIONS
# from .forms import (
#     SLUG_PAR_MODELE,
#     TYPES_COMPTE,
#     AttributionRoleForm,
#     DepartementForm,
#     FiliereForm,
#     ImportCSVForm,
#     ParametresForm,
# )
# from .models import (
#     AttributionRole,
#     Departement,
#     Filiere,
#     Permission,
#     Role,
#     TypeRole,
#     TypeUtilisateur,
#     Utilisateur,
# )
# from .permissions import permission_requise
# from .services import (
#     COLONNES,
#     attribuer_role_de_base,
#     envoyer_lien_activation,
#     importer_csv,
#     preparer_compte_sans_mot_de_passe,
# )

# # permissions that the role Administrateur garde always (évite of themselves bloquer soi-même).
# PERMISSIONS_VERROUILLEES_ADMIN = {"roles.configurer", "roles.attribuer", "comptes.gerer"}


# # --- Mon Account -------------------------------------------------------------


# @login_required
# def mon_compte(request):
#     attributions = (
#         rbac.attributions_actives(request.user).select_related("role", "departement", "filiere")
#     )
#     return render(request, "accounts/mon_compte.html", {
#         "profil": request.user.profil,
#         "attributions": attributions,
#     })


# # --- Portée of management of accounts ------------------------------------------


# def _gere_tous_les_comptes(user):
#     return user.a_droit("comptes.gerer")


# def comptes_visibles(user):
#     if _gere_tous_les_comptes(user):
#         return Utilisateur.objects.all()
#     filieres = rbac.filieres_couvertes(user, "profils.gerer")
#     departements = rbac.departements_couverts(user, "profils.gerer")
#     return Utilisateur.objects.filter(
#         Q(etudiant__filiere__in=filieres) | Q(enseignant__departement__in=departements)
#     )


# def peut_gerer_compte(user, compte):
#     if _gere_tous_les_comptes(user):
#         return True
#     profil = compte.profil
#     if compte.type_utilisateur == TypeUtilisateur.ETUDIANT:
#         return user.a_droit("profils.gerer", profil.filiere)
#     if compte.type_utilisateur == TypeUtilisateur.ENSEIGNANT:
#         return user.a_droit("profils.gerer", profil.departement)
#     return False


# def _portee_formulaire(user):
#     """Choix of filières/départements proposés in the formulaires of Account."""
#     if _gere_tous_les_comptes(user):
#         return {}
#     return {
#         "filieres": rbac.filieres_couvertes(user, "profils.gerer"),
#         "departements": rbac.departements_couverts(user, "profils.gerer"),
#     }


# def types_creables(user):
#     if _gere_tous_les_comptes(user):
#         return list(TYPES_COMPTE)
#     types = []
#     if rbac.filieres_couvertes(user, "profils.gerer").exists():
#         types.append("etudiant")
#     if rbac.departements_couverts(user, "profils.gerer").exists():
#         types.append("enseignant")
#     return types


# # --- users -----------------------------------------------------------


# @permission_requise("comptes.gerer", "profils.gerer")
# def utilisateurs(request):
#     qs = comptes_visibles(request.user)
#     q = request.GET.get("q", "").strip()
#     type_filtre = request.GET.get("type", "")
#     actif = request.GET.get("actif", "")
#     if q:
#         qs = qs.filter(Q(nom_complet__icontains=q) | Q(email__icontains=q) | Q(matricule__icontains=q))
#     if type_filtre:
#         qs = qs.filter(type_utilisateur=type_filtre)
#     if actif in ("1", "0"):
#         qs = qs.filter(is_active=actif == "1")
#     page = Paginator(qs.order_by("nom_complet"), 25).get_page(request.GET.get("page"))
#     creables = [(slug, TYPES_COMPTE[slug][2]) for slug in types_creables(request.user)]
#     return render(request, "accounts/admin/utilisateurs.html", {
#         "page": page,
#         "q": q,
#         "type_filtre": type_filtre,
#         "actif": actif,
#         "types": TypeUtilisateur.choices,
#         "types_creables": creables,
#         "filtres_url": _sans_page(request),
#     })


# def _sans_page(request):
#     params = request.GET.copy()
#     params.pop("page", None)
#     return params.urlencode()


# @permission_requise("comptes.gerer", "profils.gerer")
# def creer_utilisateur(request, type_compte):
#     if type_compte not in TYPES_COMPTE:
#         raise Http404
#     if type_compte not in types_creables(request.user):
#         raise PermissionDenied
#     _modele, form_class, libelle = TYPES_COMPTE[type_compte]
#     form = form_class(request.POST or None, **_portee_formulaire(request.user))
#     if request.method == "POST" and form.is_valid():
#         with transaction.atomic():
#             compte = form.save(commit=False)
#             preparer_compte_sans_mot_de_passe(compte)
#             compte.save()
#             attribuer_role_de_base(compte)
#             journaliser(request.user, "COMPTE_CREE", compte.email, f"type={compte.type_utilisateur}")
#         envoyer_lien_activation(compte, request)
#         messages.success(request, _("Compte créé. Un lien d'activation a été envoyé à %(email)s.") % {"email": compte.email})
#         return redirect("accounts:fiche_utilisateur", pk=compte.pk)
#     return render(request, "accounts/admin/form_simple.html", {
#         "titre": _("Nouveau compte — %(libelle)s") % {"libelle": libelle},
#         "form": form,
#         "retour": "accounts:utilisateurs",
#         "bouton": _("Créer le compte"),
#     })


# def _compte_gerable(request, pk):
#     compte = get_object_or_404(Utilisateur, pk=pk)
#     if not peut_gerer_compte(request.user, compte):
#         raise PermissionDenied
#     return compte


# def _rendre_fiche(request, compte, form=None, form_attribution=None):
#     profil = compte.profil
#     if form is None and profil is not None:
#         form_class = TYPES_COMPTE[SLUG_PAR_MODELE[type(profil)]][1]
#         form = form_class(instance=profil, **_portee_formulaire(request.user))
#     peut_attribuer = request.user.a_droit("roles.attribuer")
#     if form_attribution is None and peut_attribuer:
#         form_attribution = AttributionRoleForm()
#     aujourd_hui = timezone.localdate()
#     attributions = compte.attributions.select_related("role", "departement", "filiere")
#     return render(request, "accounts/admin/fiche_utilisateur.html", {
#         "compte": compte,
#         "form": form,
#         "form_attribution": form_attribution,
#         "peut_attribuer": peut_attribuer,
#         "attributions": [(a, a.est_active(aujourd_hui)) for a in attributions],
#         "audit": JournalAudit.objects.filter(Q(cible=compte.email) | Q(utilisateur=compte))[:10]
#         if request.user.a_droit("audit.consulter") else None,
#     })


# @permission_requise("comptes.gerer", "profils.gerer")
# def fiche_utilisateur(request, pk):
#     compte = _compte_gerable(request, pk)
#     profil = compte.profil
#     if request.method == "POST" and profil is not None:
#         form_class = TYPES_COMPTE[SLUG_PAR_MODELE[type(profil)]][1]
#         form = form_class(request.POST, instance=profil, **_portee_formulaire(request.user))
#         if form.is_valid():
#             with transaction.atomic():
#                 form.save()
#                 attribuer_role_de_base(profil)
#                 journaliser(request.user, "COMPTE_MODIFIE", compte.email,
#                             "champs=" + ",".join(form.changed_data))
#             messages.success(request, _("Profil enregistré."))
#             return redirect("accounts:fiche_utilisateur", pk=compte.pk)
#         return _rendre_fiche(request, compte, form=form)
#     return _rendre_fiche(request, compte)


# @require_POST
# @permission_requise("comptes.gerer", "profils.gerer")
# def basculer_actif(request, pk):
#     compte = _compte_gerable(request, pk)
#     if compte.pk == request.user.pk:
#         messages.error(request, _("Vous ne pouvez pas désactiver votre propre compte."))
#     else:
#         compte.is_active = not compte.is_active
#         compte.save(update_fields=["is_active"])
#         action = "COMPTE_ACTIVE" if compte.is_active else "COMPTE_DESACTIVE"
#         journaliser(request.user, action, compte.email)
#         messages.success(request, _("Compte activé.") if compte.is_active else _("Compte désactivé."))
#     return redirect("accounts:fiche_utilisateur", pk=compte.pk)


# @require_POST
# @permission_requise("comptes.gerer", "profils.gerer")
# def renvoyer_activation(request, pk):
#     compte = _compte_gerable(request, pk)
#     envoyer_lien_activation(compte, request)
#     journaliser(request.user, "LIEN_ACTIVATION_ENVOYE", compte.email)
#     messages.success(request, _("Lien envoyé à %(email)s.") % {"email": compte.email})
#     return redirect("accounts:fiche_utilisateur", pk=compte.pk)


# # --- Attributions of roles ---------------------------------------------------


# @require_POST
# @permission_requise("roles.attribuer")
# def ajouter_attribution(request, pk):
#     compte = get_object_or_404(Utilisateur, pk=pk)
#     form = AttributionRoleForm(request.POST, instance=AttributionRole(utilisateur=compte))
#     if form.is_valid():
#         attribution = form.save()
#         journaliser(request.user, "ROLE_ATTRIBUE", compte.email, en_francais(attribution.__str__))
#         messages.success(request, _("Rôle « %(role)s » attribué.") % {"role": _(attribution.role.libelle)})
#         return redirect("accounts:fiche_utilisateur", pk=compte.pk)
#     messages.error(request, _("L'attribution n'a pas été enregistrée : corrigez le formulaire."))
#     return _rendre_fiche(request, compte, form_attribution=form)


# @require_POST
# @permission_requise("roles.attribuer")
# def retirer_attribution(request, pk):
#     attribution = get_object_or_404(AttributionRole.objects.select_related("role", "utilisateur"), pk=pk)
#     compte = attribution.utilisateur
#     if compte.pk == request.user.pk and attribution.role.code == TypeRole.ADMINISTRATEUR:
#         messages.error(request, _("Vous ne pouvez pas retirer votre propre rôle Administrateur."))
#         return redirect("accounts:fiche_utilisateur", pk=compte.pk)
#     aujourd_hui = timezone.localdate()
#     libelle = en_francais(attribution.__str__)
#     if attribution.date_debut >= aujourd_hui:
#         attribution.delete()  # never Input en vigueur : rien à historiser
#     else:
#         attribution.date_fin = aujourd_hui - datetime.timedelta(days=1)
#         attribution.save(update_fields=["date_fin"])
#     journaliser(request.user, "ROLE_RETIRE", compte.email, libelle)
#     messages.success(request, _("Rôle retiré : %(libelle)s.") % {"libelle": relire(libelle)})
#     return redirect("accounts:fiche_utilisateur", pk=compte.pk)


# @permission_requise("roles.configurer")
# def matrice_roles(request):
#     roles = list(Role.objects.prefetch_related("permissions").order_by("libelle"))
#     permissions = list(Permission.objects.order_by("code"))
#     if request.method == "POST":
#         changements = []
#         with transaction.atomic():
#             for role in roles:
#                 voulues = {int(i) for i in request.POST.getlist(f"role_{role.pk}") if i.isdigit()}
#                 if role.code == TypeRole.ADMINISTRATEUR:
#                     voulues |= {p.pk for p in permissions if p.code in PERMISSIONS_VERROUILLEES_ADMIN}
#                 actuelles = {p.pk for p in role.permissions.all()}
#                 if voulues != actuelles:
#                     role.permissions.set(voulues)
#                     changements.append(f"{role.code}: +{len(voulues - actuelles)} -{len(actuelles - voulues)}")
#             if changements:
#                 journaliser(request.user, "PERMISSIONS_MODIFIEES", "matrice des rôles", "; ".join(changements))
#         messages.success(request, _("Permissions enregistrées.") if changements else _("Aucune modification."))
#         return redirect("accounts:matrice_roles")
#     accordees = {(r.pk, p.pk) for r in roles for p in r.permissions.all()}
#     lignes = [
#         (p, [(r, (r.pk, p.pk) in accordees,
#               r.code == TypeRole.ADMINISTRATEUR and p.code in PERMISSIONS_VERROUILLEES_ADMIN)
#              for r in roles])
#         for p in permissions
#     ]
#     return render(request, "accounts/admin/matrice_roles.html", {
#         "roles": roles, "lignes": lignes, "catalogue": PERMISSIONS,
#     })


# # --- Référentiels (départements, filières) ----------------------------------


# @permission_requise("referentiels.gerer")
# def referentiels(request):
#     user = request.user
#     departements = Departement.objects.annotate(
#         nb_enseignants=Count("enseignants", distinct=True),
#     ).prefetch_related(
#         Prefetch("filieres", queryset=Filiere.objects.annotate(nb_etudiants=Count("etudiants")))
#     )
#     return render(request, "accounts/admin/referentiels.html", {
#         "departements": [
#             (d, user.a_droit("referentiels.gerer", d),
#              [(f, user.a_droit("referentiels.gerer", f)) for f in d.filieres.all()])
#             for d in departements
#         ],
#         "peut_creer_departement": user.a_droit("referentiels.gerer", rbac.FACULTE),
#         "peut_creer_filiere": rbac.departements_couverts(user, "referentiels.gerer").exists()
#         or rbac.filieres_couvertes(user, "referentiels.gerer").exists(),
#     })


# def _formulaire_referentiel(request, form, titre, action, cible):
#     if request.method == "POST" and form.is_valid():
#         objet = form.save()
#         journaliser(request.user, action, str(objet), cible)
#         messages.success(request, _("« %(objet)s » enregistré.") % {"objet": objet})
#         return redirect("accounts:referentiels")
#     return render(request, "accounts/admin/form_simple.html", {
#         "titre": titre, "form": form, "retour": "accounts:referentiels", "bouton": _("Enregistrer"),
#     })


# @permission_requise("referentiels.gerer")
# def editer_departement(request, pk=None):
#     departement = get_object_or_404(Departement, pk=pk) if pk else None
#     cible = departement if departement else rbac.FACULTE
#     if not request.user.a_droit("referentiels.gerer", cible):
#         raise PermissionDenied
#     form = DepartementForm(request.POST or None, instance=departement)
#     titre = _("Modifier %(departement)s") % {"departement": departement} if departement else _("Nouveau département")
#     return _formulaire_referentiel(request, form, titre, "REFERENTIEL_MODIFIE", "departement")


# @permission_requise("referentiels.gerer")
# def editer_filiere(request, pk=None):
#     filiere = get_object_or_404(Filiere, pk=pk) if pk else None
#     if filiere and not request.user.a_droit("referentiels.gerer", filiere):
#         raise PermissionDenied
#     departements = rbac.departements_couverts(request.user, "referentiels.gerer")
#     if filiere:  # a responsable à portée program garde the department current
#         departements = departements | Departement.objects.filter(pk=filiere.departement_id)
#     elif not departements.exists():
#         raise PermissionDenied
#     form = FiliereForm(request.POST or None, instance=filiere, departements=departements.distinct())
#     titre = _("Modifier %(filiere)s") % {"filiere": filiere} if filiere else _("Nouvelle filière")
#     return _formulaire_referentiel(request, form, titre, "REFERENTIEL_MODIFIE", "filiere")


# # --- Import CSV --------------------------------------------------------------


# @permission_requise("comptes.gerer", "profils.gerer")
# def import_csv(request):
#     form = ImportCSVForm(request.POST or None, request.FILES or None)
#     resultat = None
#     if request.method == "POST" and form.is_valid():
#         if _gere_tous_les_comptes(request.user):
#             filieres, departements = Filiere.objects.all(), Departement.objects.all()
#         else:
#             filieres = rbac.filieres_couvertes(request.user, "profils.gerer")
#             departements = rbac.departements_couverts(request.user, "profils.gerer")
#         resultat = importer_csv(
#             form.cleaned_data["fichier"], form.cleaned_data["type_import"],
#             request.user, filieres, departements,
#         )
#         if resultat.ok:
#             if form.cleaned_data["envoyer_activation"]:
#                 for compte in resultat.crees:
#                     envoyer_lien_activation(compte, request)
#             messages.success(
#                 request,
#                 _("Import terminé : %(crees)s compte(s) créé(s), %(mis_a_jour)s mis à jour.") % {"crees": len(resultat.crees), "mis_a_jour": len(resultat.mis_a_jour)},
#             )
#     return render(request, "accounts/admin/import_csv.html", {
#         "form": form, "resultat": resultat, "colonnes": COLONNES,
#     })


# @permission_requise("comptes.gerer", "profils.gerer")
# def modele_csv(request, type_import):
#     if type_import not in COLONNES:
#         raise Http404
#     exemples = {
#         "etudiants": ["E2026001", "Nom Prénom", "etudiant@exemple.dz", "M2-ISI", "14.25", "3"],
#         "enseignants": ["P1001", "Nom Prénom", "enseignant@exemple.dz", "MI", "MCA", "4"],
#     }
#     reponse = HttpResponse(content_type="text/csv; charset=utf-8")
#     reponse["Content-Disposition"] = f'attachment; filename="modele_{type_import}.csv"'
#     reponse.write("\ufeff")  # BOM : Excel ouvre correctement the accents
#     ecrivain = csv.writer(reponse, delimiter=";")
#     ecrivain.writerow(COLONNES[type_import])
#     ecrivain.writerow(exemples[type_import])
#     return reponse


# # --- parameters --------------------------------------------------------------


# @permission_requise("parametres.gerer")
# def parametres(request):
#     form = ParametresForm(request.POST or None)
#     if request.method == "POST" and form.is_valid():
#         with transaction.atomic():
#             for cle in form.changed_data:
#                 parametre = ParametrePlateforme.objects.get(pk=cle)
#                 ancienne = parametre.valeur
#                 parametre.modifier(form.cleaned_data[cle])
#                 journaliser(request.user, "PARAMETRE_MODIFIE", cle, f"{ancienne} → {parametre.valeur}")
#         messages.success(request, _("Paramètres enregistrés.") if form.changed_data else _("Aucune modification."))
#         return redirect("accounts:parametres")
#     return render(request, "accounts/admin/form_simple.html", {
#         "titre": _("Paramètres de la plateforme"), "form": form, "bouton": _("Enregistrer"),
#     })


# # --- log d'audit ---------------------------------------------------------


# def _date_ou_none(texte):
#     try:
#         return parse_date(texte) if texte else None
#     except ValueError:
#         return None


# def _minuit(date):
#     return timezone.make_aware(datetime.datetime.combine(date, datetime.time.min))


# @permission_requise("audit.consulter")
# def journal_audit(request):
#     qs = JournalAudit.objects.select_related("utilisateur")
#     action = request.GET.get("action", "")
#     q = request.GET.get("q", "").strip()
#     du, au = request.GET.get("du", ""), request.GET.get("au", "")
#     if action:
#         qs = qs.filter(action=action)
#     if q:
#         qs = qs.filter(Q(cible__icontains=q) | Q(utilisateur__email__icontains=q) | Q(details__icontains=q))
#     date_du = _date_ou_none(du)
#     date_au = _date_ou_none(au)
#     # Bornes calculées ici : « date__date » not renvoie rien on a MySQL without tables of fuseaux horaires.
#     if date_du:
#         qs = qs.filter(date__gte=_minuit(date_du))
#     if date_au:
#         qs = qs.filter(date__lt=_minuit(date_au + datetime.timedelta(days=1)))
#     page = Paginator(qs, 50).get_page(request.GET.get("page"))
#     return render(request, "accounts/admin/journal_audit.html", {
#         "page": page,
#         "actions": JournalAudit.objects.order_by("action").values_list("action", flat=True).distinct(),
#         "action": action, "q": q, "du": du, "au": au,
#         "filtres_url": _sans_page(request),
#     })
