from django.contrib import admin

from .models import ArchiveRapport, DossierProjet, EntreeJournal, Livrable, Message, Rencontre, VersionLivrable


class LivrableInline(admin.TabularInline):
    model = Livrable
    extra = 0
    fields = ["titre", "type", "statut", "date_limite", "est_rapport_final"]


@admin.register(DossierProjet)
class DossierProjetAdmin(admin.ModelAdmin):
    list_display = ["__str__", "encadrant", "statut", "date_fin_prevue", "derniere_activite"]
    list_filter = ["statut"]
    raw_id_fields = ["affectation", "encadrant", "co_encadrant"]
    inlines = [LivrableInline]


@admin.register(ArchiveRapport)
class ArchiveRapportAdmin(admin.ModelAdmin):
    list_display = ["__str__", "dossier", "conforme", "date_archivage", "agent"]
    list_filter = ["conforme"]
    search_fields = ["reference", "mots_cles"]


admin.site.register([VersionLivrable, EntreeJournal, Rencontre, Message])
