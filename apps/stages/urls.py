from django.urls import path

from . import views

app_name = "stages"

urlpatterns = [
    # student
    path("offres/", views.offres, name="offres"),
    path("mes-stages/", views.mes_stages, name="mes_stages"),
    path("mes-stages/nouvelle/", views.nouvelle_demande, name="nouvelle_demande"),
    path("mes-stages/<int:pk>/", views.mon_stage, name="mon_stage"),
    path("mes-stages/<int:pk>/groupe/<str:reponse>/", views.repondre_groupe, name="repondre_groupe"),
    path("mes-stages/<int:pk>/retirer/", views.retirer_demande, name="retirer_demande"),
    path("mes-stages/<int:pk>/rapport/", views.deposer_rapport, name="deposer_rapport"),
    path("mes-stages/<int:pk>/pieces/", views.deposer_piece, name="deposer_piece"),
    path("mes-stages/<int:pk>/indemnisation/", views.deposer_indemnisation, name="deposer_indemnisation"),
    # documents (droits vérifiés in the vue)
    path("demandes/<int:pk>/document/<str:quoi>/", views.document_demande, name="document_demande"),
    path("pieces/<int:pk>/", views.piece, name="piece"),
    # Fiche d'a demande and actions
    path("demandes/", views.demandes, name="demandes"),
    path("demandes/<int:pk>/", views.demande, name="demande"),
    path("demandes/<int:pk>/decider/", views.decider, name="decider"),
    path("demandes/<int:pk>/convention/", views.etablir_convention, name="etablir_convention"),
    path("demandes/<int:pk>/convention/signer/", views.signer_convention_entreprise, name="signer_convention_entreprise"),
    path("demandes/<int:pk>/convention/resilier/", views.resilier_convention, name="resilier_convention"),
    path("demandes/<int:pk>/evaluation/", views.evaluer, name="evaluer"),
    path("demandes/<int:pk>/rapport/", views.statuer_rapport, name="statuer_rapport"),
    path("demandes/<int:pk>/attestation/", views.etablir_attestation, name="etablir_attestation"),
    path("demandes/<int:pk>/attestation/signer/", views.signer_attestation_entreprise,
         name="signer_attestation_entreprise"),
    path("pieces/<int:pk>/controler/", views.controler_piece, name="controler_piece"),
    path("indemnisations/", views.indemnisations, name="indemnisations"),
    path("indemnisations/<int:pk>/transmettre/", views.transmettre_indemnisation, name="transmettre_indemnisation"),
    path("indemnisations/<int:pk>/valider/", views.valider_indemnisation, name="valider_indemnisation"),
    path("indemnisations/<int:pk>/payer/", views.payer_indemnisation, name="payer_indemnisation"),
    path("indemnisations/<int:pk>/rejeter/", views.rejeter_indemnisation, name="rejeter_indemnisation"),
    # Responsable of internships
    path("documents/", views.documents, name="documents"),
    path("entreprises/", views.entreprises, name="entreprises"),
    path("entreprises/nouvelle/", views.editer_entreprise, name="creer_entreprise"),
    path("entreprises/<int:pk>/", views.editer_entreprise, name="modifier_entreprise"),
    # Encadrant
    path("encadrement/", views.stagiaires_encadres, name="stagiaires_encadres"),
    # Vice-doyen and doyen
    path("signatures/", views.a_signer, name="a_signer"),
    # Portail company
    path("entreprise/offres/", views.mes_offres, name="mes_offres"),
    path("entreprise/offres/nouvelle/", views.editer_offre, name="creer_offre"),
    path("entreprise/offres/<int:pk>/", views.editer_offre, name="modifier_offre"),
    path("entreprise/offres/<int:pk>/<str:action>/", views.basculer_offre, name="basculer_offre"),
    path("entreprise/demandes/", views.demandes_recues, name="demandes_recues"),
    path("entreprise/stagiaires/", views.stagiaires, name="stagiaires"),
]
