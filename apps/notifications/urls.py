from django.urls import path

from . import views

app_name = "notifications"

urlpatterns = [
    path("", views.liste, name="liste"),
    path("<int:pk>/", views.ouvrir, name="ouvrir"),
    path("tout-lu/", views.tout_marquer_lu, name="tout_marquer_lu"),
    path("compteurs/", views.compteurs, name="compteurs"),
]
