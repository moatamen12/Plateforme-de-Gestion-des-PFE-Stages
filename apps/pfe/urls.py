from django.urls import path

from . import views, views_classique

app_name = "pfe"

urlpatterns = [
    # students
    path("binome/", views.binome, name="binome"),
    path("binome/creer/", views.creer_binome, name="creer_binome"),
    path("binome/inviter/", views.inviter, name="inviter"),
    path("binome/quitter/", views.quitter_binome, name="quitter_binome"),
    # « annuler » avant <str:reponse>, sinon la route suivante la prend pour une réponse
    path("binome/invitations/<int:pk>/annuler/", views.annuler_invitation, name="annuler_invitation"),
    path("binome/invitations/<int:pk>/<str:reponse>/", views.repondre_invitation, name="repondre_invitation"),
    path("sujets/", views.sujets, name="sujets"),
    path("sujets/<int:pk>/postuler/", views.postuler, name="postuler"),
    path("candidatures/", views.mes_candidatures, name="mes_candidatures"),
    path("candidatures/idee/", views.proposer_idee, name="proposer_idee"),
    path("candidatures/<int:pk>/", views.candidature, name="candidature"),
    path("candidatures/<int:pk>/modifier/", views.modifier_candidature, name="modifier_candidature"),
    path("candidatures/<int:pk>/retirer/", views.retirer_candidature, name="retirer_candidature"),
    path("candidatures/<int:pk>/documents/", views.deposer_documents, name="deposer_documents"),
    path("idees/<int:pk>/document/<str:piece>/", views.document_idee, name="document_idee"),
    path("voeux/", views_classique.voeux, name="voeux"),
    path("voeux/recours/", views_classique.deposer_recours, name="deposer_recours"),
    path("voeux/<str:action>/<int:pk>/", views_classique.modifier_voeux, name="modifier_voeux"),
    # teachers
    path("enseignant/sujets/", views.mes_sujets, name="mes_sujets"),
    path("enseignant/sujets/nouveau/", views.editer_sujet, name="creer_sujet"),
    path("enseignant/sujets/<int:pk>/", views.editer_sujet, name="modifier_sujet"),
    path("enseignant/sujets/<int:pk>/supprimer/", views.supprimer_sujet, name="supprimer_sujet"),
    path("enseignant/candidatures/", views.candidatures_recues, name="candidatures_recues"),
    path("enseignant/candidatures/<int:pk>/", views.decision, name="decision"),
    path("enseignant/binomes/", views_classique.binomes_encadres, name="binomes_encadres"),
    # Responsables of program
    path("validation/", views.validation_sujets, name="validation_sujets"),
    path("validation/publier-valides/", views.publier_valides, name="publier_valides"),
    path("validation/<int:pk>/<str:action>/", views.changer_statut_sujet, name="changer_statut_sujet"),
    path("affectation/", views_classique.affectation, name="affectation"),
    path("affectation/lancer/", views_classique.lancer_affectation, name="lancer_affectation"),
    path("affectation/publier/", views_classique.publier_affectation, name="publier_affectation"),
    path("affectation/binomes/<int:pk>/affecter/", views_classique.affecter_manuellement, name="affecter_manuellement"),
    path("affectation/<int:pk>/retirer/", views_classique.retirer_affectation, name="retirer_affectation"),
    path("recours/", views_classique.recours_liste, name="recours"),
    path("recours/<int:pk>/", views_classique.traiter_recours, name="traiter_recours"),
    # Campagnes and plan d'action
    path("campagnes/", views.campagnes, name="campagnes"),
    path("campagnes/nouvelle/", views.editer_campagne, name="creer_campagne"),
    path("campagnes/<int:pk>/", views.editer_campagne, name="modifier_campagne"),
    path("campagnes/<int:pk>/cloturer/", views.cloturer_campagne, name="cloturer_campagne"),
    path("tailles-groupes/", views.tailles_groupes, name="tailles_groupes"),
    path("plan-action/", views_classique.plan_action, name="plan_action"),
    # Incubateur
    path("incubateur/idees/", views.incubateur_idees, name="incubateur_idees"),
    path("incubateur/idees/<int:pk>/", views.incubateur_idee, name="incubateur_idee"),
    path("incubateur/formations/", views.formations, name="formations"),
    path("incubateur/formations/nouvelle/", views.editer_formation, name="creer_formation"),
    path("incubateur/formations/<int:pk>/", views.editer_formation, name="modifier_formation"),
    path("incubateur/formations/<int:pk>/cloturer/", views.cloturer_formation, name="cloturer_formation"),
]
