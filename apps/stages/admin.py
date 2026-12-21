from django.contrib import admin

from .models import Entreprise


@admin.register(Entreprise)
class EntrepriseAdmin(admin.ModelAdmin):
    list_display = ["raison_sociale", "secteur", "convention_propre"]
    list_filter = ["convention_propre"]
    search_fields = ["raison_sociale"]
