from django.contrib import admin

from .models import JournalAudit, ParametrePlateforme


@admin.register(JournalAudit)
class JournalAuditAdmin(admin.ModelAdmin):
    """Lecture seule : le journal est en ajout seul."""

    list_display = ["date", "action", "cible", "utilisateur"]
    list_filter = ["action"]
    search_fields = ["cible", "details", "utilisateur__email"]
    date_hierarchy = "date"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ParametrePlateforme)
class ParametrePlateformeAdmin(admin.ModelAdmin):
    list_display = ["cle", "valeur", "description"]

#python manage.py seed_demo