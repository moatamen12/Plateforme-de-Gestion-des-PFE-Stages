from django.contrib import admin

from .models import AppelIA, EntreeBaseConnaissances


@admin.register(EntreeBaseConnaissances)
class EntreeBaseConnaissancesAdmin(admin.ModelAdmin):
    list_display = ["question", "categorie", "active", "date_modification"]
    list_filter = ["categorie", "active"]
    search_fields = ["question", "reponse", "mots_cles"]


@admin.register(AppelIA)
class AppelIAAdmin(admin.ModelAdmin):
    list_display = ["date", "utilisateur", "fonction", "modele", "reussi", "erreur", "duree_ms"]
    list_filter = ["fonction", "reussi", "modele"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
