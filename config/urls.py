from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "PFE-Connect — back-office technique"
admin.site.site_title = "PFE-Connect"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("i18n/", include("django.conf.urls.i18n")),  # set_language (bouton FR/AR)
    path("comptes/", include("django.contrib.auth.urls")),
    path("", include("apps.accounts.urls")),
    path("pfe/", include("apps.pfe.urls")),
    path("stages/", include("apps.stages.urls")),
    path("suivi/", include("apps.suivi.urls")),
    path("soutenances/", include("apps.soutenances.urls")),
    path("assistant/", include("apps.ia.urls")),
    path("notifications/", include("apps.notifications.urls")),
    path("", include("apps.dashboard.urls")),
]

# Les fichiers téléversés (MEDIA) ne sont volontairement PAS servis en accès direct :
# chaque téléchargement passe par une vue qui vérifie les droits (voir apps/core/documents.py).
