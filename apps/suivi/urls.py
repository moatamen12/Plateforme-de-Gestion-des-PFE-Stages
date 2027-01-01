from django.urls import path

from . import views

app_name = "suivi"

urlpatterns = [
    path("mon-projet/", views.mon_projet, name="mon_projet"),
    path("projets/", views.projets, name="projets"),
    path("projets/filiere/", views.projets_filiere, name="projets_filiere"),
    path("dossiers/<int:pk>/", views.dossier, name="dossier"),
    path("dossiers/<int:pk>/modifier/", views.modifier_dossier, name="modifier_dossier"),
    path("dossiers/<int:pk>/etudiants/ajouter/", views.ajouter_etudiant, name="ajouter_etudiant"),
    path("dossiers/<int:pk>/etudiants/<int:invitation_pk>/<str:reponse>/", views.decider_ajout, name="decider_ajout"),
    path("dossiers/<int:dossier_pk>/livrables/nouveau/", views.editer_livrable, name="creer_livrable"),
    path("dossiers/<int:pk>/journal/", views.ajouter_entree, name="ajouter_entree"),
    path("dossiers/<int:pk>/journal/pdf/", views.exporter_journal, name="exporter_journal"),
    path("dossiers/<int:pk>/rencontres/", views.nouvelle_rencontre, name="nouvelle_rencontre"),
    path("livrables/<int:pk>/", views.livrable, name="livrable"),
    path("livrables/<int:pk>/modifier/", views.editer_livrable, name="modifier_livrable"),
    path("livrables/<int:pk>/supprimer/", views.supprimer_livrable, name="supprimer_livrable"),
    path("livrables/<int:pk>/deposer/", views.deposer_version, name="deposer_version"),
    path("livrables/<int:pk>/valider/", views.valider_livrable, name="valider_livrable"),
    path("livrables/<int:pk>/corriger/", views.corriger_livrable, name="corriger_livrable"),
    path("livrables/<int:pk>/commenter/", views.commenter, name="commenter"),
    path("versions/<int:pk>/", views.document_version, name="document_version"),
    path("versions/<int:pk>/resume/", views.resumer_version, name="resumer_version"),
    path("rencontres/<int:pk>/<str:action>/", views.action_rencontre, name="action_rencontre"),
    # Messagerie
    path("messagerie/", views.messagerie, name="messagerie"),
    path("messagerie/projet/<int:pk>/", views.discussion_dossier, name="discussion_dossier"),
    path("messagerie/avec/<int:pk>/", views.discussion_directe, name="discussion_directe"),
    path("messagerie/contacts/", views.contacts, name="contacts"),
    # Bibliothèque
    path("bibliotheque/", views.archives, name="archives"),
    path("bibliotheque/<int:pk>/document/", views.archive_document, name="archive_document"),
    path("bibliotheque/a-archiver/", views.a_archiver, name="a_archiver"),
    path("bibliotheque/a-archiver/<int:pk>/", views.archiver, name="archiver"),
]
