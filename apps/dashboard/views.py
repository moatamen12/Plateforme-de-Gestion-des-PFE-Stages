from django.shortcuts import render

from apps.accounts.rbac import attributions_actives


def accueil(request):
    if not request.user.is_authenticated:
        return render(request, "dashboard/accueil.html")
    attributions = attributions_actives(request.user).select_related("role", "departement", "filiere")
    return render(request, "dashboard/tableau_de_bord.html", {"attributions": attributions})
