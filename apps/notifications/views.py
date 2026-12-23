from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .models import Notification


@login_required
def liste(request):
    qs = request.user.notifications.all()
    if request.GET.get("filtre") == "non_lues":
        qs = qs.non_lues()
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(request, "notifications/liste.html", {
        "page": page, "filtre": request.GET.get("filtre", ""),
        "nb_non_lues": request.user.notifications.non_lues().count(),
    })


@login_required
def ouvrir(request, pk):
    notification = get_object_or_404(Notification, pk=pk, destinataire=request.user)
    if not notification.lu:
        notification.lu = True
        notification.save(update_fields=["lu"])
    lien = notification.lien
    if lien and url_has_allowed_host_and_scheme(lien, allowed_hosts={request.get_host()}):
        return redirect(lien)
    return redirect("notifications:liste")


@require_POST
@login_required
def tout_marquer_lu(request):
    request.user.notifications.non_lues().update(lu=True)
    suivant = request.POST.get("next", "")
    if suivant and url_has_allowed_host_and_scheme(suivant, allowed_hosts={request.get_host()}):
        return redirect(suivant)
    return redirect("notifications:liste")


@login_required
def compteurs(request):
    """Compteurs of the barre supérieure, relus périodiquement by app.js (cloche and messagerie)."""
    from apps.suivi.services import nb_messages_non_lus

    dernieres = request.user.notifications.non_lues()[:1]
    return JsonResponse({
        "notifications": request.user.notifications.non_lues().count(),
        "messages": nb_messages_non_lus(request.user),
        "derniere": dernieres[0].titre if dernieres else "",
    })
