from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("comptes/mon-compte/", views.mon_compte, name="mon_compte"),
    # Console d'administration
    path("administration/utilisateurs/", views.utilisateurs, name="utilisateurs"),
    path("administration/utilisateurs/nouveau/<slug:type_compte>/", views.creer_utilisateur, name="creer_utilisateur"),
    path("administration/utilisateurs/<int:pk>/", views.fiche_utilisateur, name="fiche_utilisateur"),
    path("administration/utilisateurs/<int:pk>/actif/", views.basculer_actif, name="basculer_actif"),
    path("administration/utilisateurs/<int:pk>/activation/", views.renvoyer_activation, name="renvoyer_activation"),
    path("administration/utilisateurs/<int:pk>/roles/", views.ajouter_attribution, name="ajouter_attribution"),
    path("administration/attributions/<int:pk>/retirer/", views.retirer_attribution, name="retirer_attribution"),
    path("administration/roles/", views.matrice_roles, name="matrice_roles"),
    path("administration/referentiels/", views.referentiels, name="referentiels"),
    path("administration/referentiels/departements/nouveau/", views.editer_departement, name="creer_departement"),
    path("administration/referentiels/departements/<int:pk>/", views.editer_departement, name="modifier_departement"),
    path("administration/referentiels/filieres/nouvelle/", views.editer_filiere, name="creer_filiere"),
    path("administration/referentiels/filieres/<int:pk>/", views.editer_filiere, name="modifier_filiere"),
    path("administration/import/", views.import_csv, name="import_csv"),
    path("administration/import/modele/<slug:type_import>.csv", views.modele_csv, name="modele_csv"),
    path("administration/parametres/", views.parametres, name="parametres"),
    path("administration/audit/", views.journal_audit, name="journal_audit"),
]
