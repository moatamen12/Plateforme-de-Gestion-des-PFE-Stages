from django.urls import path

from . import views

app_name = "ia"

urlpatterns = [
    # Assistant (tous les comptes)
    path("conversation/", views.conversation, name="conversation"),
    path("question/", views.question, name="question"),
    path("effacer/", views.effacer, name="effacer"),
    # Aide à la rédaction d'un sujet (enseignants)
    path("sujets-similaires/", views.sujets_similaires, name="sujets_similaires"),
    # Administration
    path("administration/", views.administration, name="administration"),
    path("administration/tester/", views.tester, name="tester"),
    path("administration/reponses/ajouter/", views.modifier_entree, name="ajouter_entree"),
    path("administration/reponses/<int:pk>/", views.modifier_entree, name="modifier_entree"),
    path("administration/reponses/<int:pk>/supprimer/", views.supprimer_entree, name="supprimer_entree"),
]
