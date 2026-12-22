from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserChangeForm, UserCreationForm
from django.contrib.auth.models import Group
from django.utils.translation import gettext_lazy as _

from .models import (
    AgentAdministratif,
    AttributionRole,
    ContactEntreprise,
    Departement,
    Enseignant,
    Etudiant,
    Filiere,
    Permission,
    RepresentantIncubateur,
    Role,
    Utilisateur,
)

# Les groupes Django ne sont pas utilisés : les habilitations passent par Role/AttributionRole.
admin.site.unregister(Group)


class AttributionInline(admin.TabularInline):
    model = AttributionRole
    extra = 0
    autocomplete_fields = ["role"]


class CreationForm(UserCreationForm):
    class Meta:
        model = Utilisateur
        fields = ("email", "nom_complet")


class ModificationForm(UserChangeForm):
    class Meta:
        model = Utilisateur
        fields = "__all__"


@admin.register(Utilisateur)
class UtilisateurAdmin(UserAdmin):
    form = ModificationForm
    add_form = CreationForm
    ordering = ["nom_complet"]
    list_display = ["nom_complet", "email", "matricule", "type_utilisateur", "is_active", "is_staff"]
    list_filter = ["type_utilisateur", "is_active", "is_staff", "is_superuser"]
    search_fields = ["nom_complet", "email", "matricule"]
    readonly_fields = ["type_utilisateur", "last_login", "date_creation"]
    fieldsets = [
        (None, {"fields": ["email", "password"]}),
        (_("Identité"), {"fields": ["nom_complet", "matricule", "type_utilisateur"]}),
        (_("Accès"), {"fields": ["is_active", "is_staff", "is_superuser"]}),
        (_("Dates"), {"fields": ["last_login", "date_creation"]}),
    ]
    add_fieldsets = [(None, {"classes": ["wide"], "fields": ["email", "nom_complet", "password1", "password2"]})]
    filter_horizontal = []
    inlines = [AttributionInline]


class ProfilAdmin(admin.ModelAdmin):
    search_fields = ["nom_complet", "email", "matricule"]
    exclude = ["password", "last_login", "groups", "user_permissions", "is_superuser", "type_utilisateur"]


@admin.register(Etudiant)
class EtudiantAdmin(ProfilAdmin):
    list_display = ["nom_complet", "matricule", "filiere", "moyenne", "rang"]
    list_filter = ["filiere"]


@admin.register(Enseignant)
class EnseignantAdmin(ProfilAdmin):
    list_display = ["nom_complet", "grade", "departement", "charge_max"]
    list_filter = ["departement", "grade"]


@admin.register(AgentAdministratif)
class AgentAdmin(ProfilAdmin):
    list_display = ["nom_complet", "service", "fonction"]
    list_filter = ["service"]


@admin.register(ContactEntreprise)
class ContactEntrepriseAdmin(ProfilAdmin):
    list_display = ["nom_complet", "entreprise", "poste"]


@admin.register(RepresentantIncubateur)
class RepresentantIncubateurAdmin(ProfilAdmin):
    list_display = ["nom_complet", "organisme"]


@admin.register(Departement)
class DepartementAdmin(admin.ModelAdmin):
    list_display = ["code", "nom"]
    search_fields = ["code", "nom"]


@admin.register(Filiere)
class FiliereAdmin(admin.ModelAdmin):
    list_display = ["code", "nom", "niveau", "departement"]
    list_filter = ["departement", "niveau"]
    search_fields = ["code", "nom"]


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = ["code", "libelle"]
    search_fields = ["code", "libelle"]
    filter_horizontal = ["permissions"]


@admin.register(Permission)
class PermissionAdmin(admin.ModelAdmin):
    list_display = ["code", "description"]
    search_fields = ["code"]


@admin.register(AttributionRole)
class AttributionRoleAdmin(admin.ModelAdmin):
    list_display = ["utilisateur", "role", "portee", "departement", "filiere", "date_debut", "date_fin"]
    list_filter = ["role", "portee"]
    search_fields = ["utilisateur__nom_complet", "utilisateur__email"]
    autocomplete_fields = ["utilisateur", "role"]
