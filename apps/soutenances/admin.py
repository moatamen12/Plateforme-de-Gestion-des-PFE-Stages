from django.contrib import admin

from .models import (
    ElementGrille,
    Evaluation,
    EvaluationBpBmc,
    GrilleEvaluation,
    Jury,
    NoteCritere,
    ParticipationJury,
    ProcesVerbal,
    ResultatFinal,
    Salle,
    SessionSoutenance,
    Soutenance,
)


@admin.register(Salle)
class SalleAdmin(admin.ModelAdmin):
    list_display = ["code", "batiment", "capacite"]
    search_fields = ["code", "batiment"]


@admin.register(SessionSoutenance)
class SessionSoutenanceAdmin(admin.ModelAdmin):
    list_display = ["__str__", "annee_universitaire", "date_debut", "date_fin", "planning_publie", "cloturee"]
    list_filter = ["planning_publie", "cloturee", "filiere"]


class ParticipationInline(admin.TabularInline):
    model = ParticipationJury
    extra = 0
    raw_id_fields = ["utilisateur"]


@admin.register(Jury)
class JuryAdmin(admin.ModelAdmin):
    list_display = ["designation", "session", "approuve", "approuve_par"]
    list_filter = ["approuve"]
    raw_id_fields = ["approuve_par"]
    inlines = [ParticipationInline]


@admin.register(Soutenance)
class SoutenanceAdmin(admin.ModelAdmin):
    list_display = ["__str__", "session", "salle", "jury", "statut"]
    list_filter = ["statut", "session"]
    raw_id_fields = ["dossier"]


@admin.register(GrilleEvaluation)
class GrilleAdmin(admin.ModelAdmin):
    list_display = ["libelle", "annee", "type", "validee"]
    list_filter = ["type", "validee"]


@admin.register(ElementGrille)
class ElementGrilleAdmin(admin.ModelAdmin):
    list_display = ["libelle", "type_element", "ponderation", "note_max", "grille_racine", "parent"]
    list_filter = ["type_element", "grille_racine"]


class NoteInline(admin.TabularInline):
    model = NoteCritere
    extra = 0


@admin.register(Evaluation)
class EvaluationAdmin(admin.ModelAdmin):
    list_display = ["soutenance", "evaluateur", "validee", "date_evaluation"]
    list_filter = ["validee"]
    inlines = [NoteInline]


@admin.register(ProcesVerbal)
class ProcesVerbalAdmin(admin.ModelAdmin):
    list_display = ["reference", "soutenance", "note_jury", "date", "redige_par"]
    search_fields = ["reference"]


@admin.register(ResultatFinal)
class ResultatFinalAdmin(admin.ModelAdmin):
    list_display = ["etudiant", "note_finale", "mention", "publie", "date_publication"]
    list_filter = ["publie"]


admin.site.register(EvaluationBpBmc)
