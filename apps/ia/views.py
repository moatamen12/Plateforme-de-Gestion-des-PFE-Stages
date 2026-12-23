from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_POST

from apps.accounts.permissions import permission_requise
from apps.core.models import ParametrePlateforme

from . import services
from .facade import FacadeIA
from .forms import EntreeForm
from .fournisseurs import CODES_ERREUR, gemini_configure
from .models import AppelIA, CategorieConnaissance, EntreeBaseConnaissances

# ============================================================================
# assistant
# ============================================================================

CLE_SESSION = "assistant"
MESSAGES_CONSERVES = 20
LONGUEUR_QUESTION = 1000


@require_GET
@login_required
def conversation(request):
    """messages already échangés pendant this session of connexion."""
    return JsonResponse({"messages": request.session.get(CLE_SESSION, [])})


@require_POST
@login_required
def question(request):
    texte = request.POST.get("question", "").strip()
    if not texte:
        return JsonResponse({"erreur": _("Écrivez une question.")}, status=400)
    if len(texte) > LONGUEUR_QUESTION:
        return JsonResponse({"erreur": _("Question trop longue : %(max)d caractères au plus.") % {
            "max": LONGUEUR_QUESTION}}, status=400)
    historique = request.session.get(CLE_SESSION, [])
    resultat = FacadeIA().repondre_question(texte, request.user, historique)
    reponse = {
        "role": "assistant", "texte": resultat.explication, "sources": [str(s) for s in resultat.sources[:3]],
        "gemini": resultat.modele != "local", "note": _note(resultat),
        "suggestions": next((d["suggestions"] for d in resultat.details if "suggestions" in d), []),
    }
    request.session[CLE_SESSION] = [*historique, {"role": "utilisateur", "texte": texte}, reponse][-MESSAGES_CONSERVES:]
    return JsonResponse(reponse)


def _note(resultat):
    """Pourquoi the Response vient of règlement and no of Gemini, dit simplement. Rien if none key n'is configurée."""
    code = next((d["indisponible"] for d in resultat.details if "indisponible" in d), None)
    if code in (None, "cle_absente"):
        return ""
    if code == "quota_utilisateur":
        return _("Vous avez atteint le nombre de questions du jour pour Gemini. Réponse tirée du règlement de la plateforme.")
    if code == "bloque":
        return _("Gemini n'a pas souhaité répondre. Réponse tirée du règlement de la plateforme.")
    return _("Gemini est indisponible pour le moment. Réponse tirée du règlement de la plateforme.")


@require_POST
@login_required
def effacer(request):
    request.session.pop(CLE_SESSION, None)
    return JsonResponse({"messages": []})


# ============================================================================
# topics similaires (pendant the rédaction, without bloquer l'sending)
# ============================================================================


@require_POST
@permission_requise("sujet.proposer")
def sujets_similaires(request):
    titre = request.POST.get("titre", "").strip()
    if len(titre) < 8:
        return JsonResponse({"sujets": []})
    ignorer = request.POST.get("ignorer", "")
    resultat = FacadeIA().detecter_doublons(
        titre[:300], request.POST.get("description", "")[:5000], request.POST.get("technologies", "")[:500],
        ignorer=int(ignorer) if ignorer.isdigit() else None)
    return JsonResponse({
        "explication": resultat.explication,
        "sujets": [
            {**{c: d[c] for c in ("titre", "origine", "precision", "pourcentage")},
             "ressemblance": _("%(pourcentage)s %% de ressemblance") % {"pourcentage": d["pourcentage"]}}
            for d in resultat.details
        ],
    })


# ============================================================================
# Administration (permission ia.configurer)
# ============================================================================


@permission_requise("ia.configurer")
def administration(request):
    recherche, categorie = request.GET.get("q", "").strip(), request.GET.get("categorie", "")
    usage = services.usage()
    erreur = AppelIA.objects.filter(reussi=False).first()
    dernier = AppelIA.objects.first()
    return render(request, "ia/administration.html", {
        "configure": gemini_configure(), "modeles": settings.GEMINI_MODELES, "usage": usage,
        # a error n'is affichée that if c'is the last appel : after a success, elle n'intéresse more personne.
        "erreur": CODES_ERREUR.get(erreur.erreur, erreur.erreur) if erreur and dernier == erreur else "",
        "erreur_detail": erreur.detail if erreur and dernier == erreur else "", "dernier": dernier,
        "quota": ParametrePlateforme.lire_entier("ia_quota_quotidien", 50),
        "documents_externes": ParametrePlateforme.lire("ia_documents_externes", "0").strip() == "1",
        "perms_parametres": request.user.a_droit("parametres.gerer"),
        "tests": request.session.pop("tests_ia", None),
        "entrees": services.entrees_filtrees(recherche, categorie), "q": recherche, "categorie": categorie,
        "categories": CategorieConnaissance.choices,
    })


@require_POST
@permission_requise("ia.configurer")
def tester(request):
    request.session["tests_ia"] = services.tester_fournisseur()
    return redirect("ia:administration")


@permission_requise("ia.configurer")
def modifier_entree(request, pk=None):
    entree = get_object_or_404(EntreeBaseConnaissances, pk=pk) if pk else None
    form = EntreeForm(request.POST or None, instance=entree)
    if request.method == "POST" and form.is_valid():
        services.enregistrer_entree(form, request.user)
        messages.success(request, _("Réponse enregistrée : l'assistant l'utilise dès maintenant."))
        return redirect("ia:administration")
    return render(request, "ia/entree_form.html", {
        "form": form, "entree": entree, "titre": _("Modifier une réponse") if entree else _("Ajouter une réponse"),
    })


@require_POST
@permission_requise("ia.configurer")
def supprimer_entree(request, pk):
    services.supprimer_entree(get_object_or_404(EntreeBaseConnaissances, pk=pk), request.user)
    messages.success(request, _("Réponse supprimée."))
    return redirect("ia:administration")
