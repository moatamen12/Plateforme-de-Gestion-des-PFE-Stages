from django.contrib import admin

from .models import (
    Affectation,
    AvisIncubateur,
    Binome,
    CampagneAffectation,
    Candidature,
    CandidatureStartup,
    ChoixEncadrant,
    FormationStartup,
    InvitationBinome,
    LancementAffectation,
    MembreBinome,
    QuotaFiliere,
    Recours,
    SujetPFE,
    VoeuClassique,
)


@admin.register(CampagneAffectation)
class CampagneAdmin(admin.ModelAdmin):
    list_display = ["__str__", "date_ouverture", "date_cloture", "capacite_max_sujet"]


@admin.register(SujetPFE)
class SujetAdmin(admin.ModelAdmin):
    list_display = ["titre", "type", "statut", "enseignant", "filiere", "capacite_max"]
    list_filter = ["type", "statut", "origine", "filiere"]
    search_fields = ["titre", "description"]


class MembreInline(admin.TabularInline):
    model = MembreBinome
    extra = 0


@admin.register(Binome)
class BinomeAdmin(admin.ModelAdmin):
    list_display = ["__str__", "campagne", "date_creation"]
    inlines = [MembreInline]


class ChoixInline(admin.TabularInline):
    model = ChoixEncadrant
    extra = 0


@admin.register(CandidatureStartup)
class CandidatureStartupAdmin(admin.ModelAdmin):
    list_display = ["titre_idee", "binome", "statut", "encadrant_pressenti", "date_depot"]
    list_filter = ["statut"]
    inlines = [ChoixInline]


@admin.register(Candidature)
class CandidatureAdmin(admin.ModelAdmin):
    list_display = ["__str__", "type_candidature", "statut", "date_depot"]
    list_filter = ["type_candidature", "statut"]


@admin.register(VoeuClassique)
class VoeuAdmin(admin.ModelAdmin):
    list_display = ["__str__", "rang", "sujet", "statut"]
    list_filter = ["statut"]


@admin.register(Affectation)
class AffectationAdmin(admin.ModelAdmin):
    list_display = ["__str__", "campagne", "rang_voeu_obtenu", "manuelle", "confirmee", "date_affectation"]
    list_filter = ["campagne", "manuelle", "confirmee"]


@admin.register(LancementAffectation)
class LancementAdmin(admin.ModelAdmin):
    list_display = ["__str__", "date_lancement", "lance_par", "date_publication", "publie_par"]


@admin.register(Recours)
class RecoursAdmin(admin.ModelAdmin):
    list_display = ["__str__", "sujet_conteste", "statut", "date_depot", "date_traitement"]
    list_filter = ["statut"]


admin.site.register([InvitationBinome, AvisIncubateur, FormationStartup, QuotaFiliere])
