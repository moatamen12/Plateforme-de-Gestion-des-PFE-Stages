from django.urls import path

from . import views

app_name = "soutenances"

urlpatterns = [
    # Étudiant
    path("ma-soutenance/", views.ma_soutenance, name="ma_soutenance"),
    # Planification
    path("sessions/", views.sessions, name="sessions"),
    path("sessions/nouvelle/", views.editer_session, name="creer_session"),
    path("sessions/<int:pk>/", views.session, name="session"),
    path("sessions/<int:pk>/modifier/", views.editer_session, name="modifier_session"),
    path("sessions/<int:pk>/publier/", views.publier_planning, name="publier_planning"),
    path("sessions/<int:pk>/cloturer/", views.cloturer_session, name="cloturer_session"),
    path("sessions/<int:session_pk>/jurys/nouveau/", views.editer_jury, name="creer_jury"),
    path("salles/", views.salles, name="salles"),
    path("salles/<int:pk>/", views.salles, name="modifier_salle"),
    path("jurys/<int:pk>/", views.editer_jury, name="modifier_jury"),
    # Chef de département, vice-doyen
    path("jurys/a-approuver/", views.jurys_a_approuver, name="jurys_a_approuver"),
    path("jurys/<int:pk>/approuver/", views.approuver_jury, name="approuver_jury"),
    path("resultats/", views.publication_notes, name="publication_notes"),
    path("resultats/<int:pk>/publier/", views.publier_resultats, name="publier_resultats"),
    # Grilles
    path("grilles/", views.grilles, name="grilles"),
    path("grilles/<int:pk>/", views.grille, name="grille"),
    path("grilles/<int:pk>/<str:action>/", views.action_grille, name="action_grille"),
    path("grilles/elements/<int:pk>/supprimer/", views.supprimer_element, name="supprimer_element"),
    # Jury et incubateur
    path("mes-soutenances/", views.mes_soutenances, name="mes_soutenances"),
    path("startup/", views.soutenances_startup, name="startup"),
    path("<int:pk>/", views.soutenance, name="soutenance"),
    path("<int:pk>/reprogrammer/", views.reprogrammer, name="reprogrammer"),
    path("<int:pk>/evaluer/", views.evaluer, name="evaluer"),
    path("<int:pk>/deliberer/", views.deliberer, name="deliberer"),
    path("<int:pk>/pv/", views.telecharger_pv, name="telecharger_pv"),
    path("<int:pk>/bp-bmc/", views.enregistrer_bp_bmc, name="enregistrer_bp_bmc"),
    path("<int:pk>/bp-bmc/fiche/", views.fiche_bp_bmc, name="fiche_bp_bmc"),
    path("<int:pk>/action/<str:action>/", views.action_soutenance, name="action_soutenance"),
]
