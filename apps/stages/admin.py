from django.contrib import admin

from .models import (
    AttestationStage,
    ConventionStage,
    DemandeStage,
    DossierIndemnisation,
    Entreprise,
    EvaluationStagiaire,
    OffreStage,
    PieceJustificative,
    RapportStage,
)


@admin.register(Entreprise)
class EntrepriseAdmin(admin.ModelAdmin):
    list_display = ["raison_sociale", "secteur", "convention_propre"]
    list_filter = ["convention_propre"]
    search_fields = ["raison_sociale"]


@admin.register(OffreStage)
class OffreStageAdmin(admin.ModelAdmin):
    list_display = ["titre", "entreprise", "duree", "nb_places", "publiee", "cloturee"]
    list_filter = ["publiee", "cloturee"]
    search_fields = ["titre", "entreprise__raison_sociale"]


@admin.register(DemandeStage)
class DemandeStageAdmin(admin.ModelAdmin):
    list_display = ["etudiant", "entreprise", "periode_debut", "periode_fin", "statut", "encadrant"]
    list_filter = ["statut", "annee_universitaire"]
    search_fields = ["etudiant__nom_complet", "entreprise__raison_sociale", "sujet_stage"]
    raw_id_fields = ["etudiant", "encadrant", "offre"]


@admin.register(ConventionStage)
class ConventionStageAdmin(admin.ModelAdmin):
    list_display = ["reference", "demande", "modele", "etat", "date_generation"]
    list_filter = ["etat", "modele"]
    search_fields = ["reference"]
    # L'status not themselves change that by the transitions of patron status (services) :
    readonly_fields = ["etat", "date_validation", "date_signature", "date_resiliation"]


@admin.register(AttestationStage)
class AttestationStageAdmin(admin.ModelAdmin):
    list_display = ["reference", "demande", "statut", "date_etablissement"]
    list_filter = ["statut"]
    readonly_fields = ["statut", "date_signature_finale"]


@admin.register(DossierIndemnisation)
class DossierIndemnisationAdmin(admin.ModelAdmin):
    list_display = ["demande", "statut", "montant", "date_depot", "agent"]
    list_filter = ["statut"]


admin.site.register([PieceJustificative, RapportStage, EvaluationStagiaire])
