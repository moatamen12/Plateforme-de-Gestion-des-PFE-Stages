"""Champs et widgets de formulaire partagés par les modules (dates, documents)."""

from django import forms
from django.utils.translation import gettext_lazy as _

from .documents import valider_fichier


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self, **kwargs):
        super().__init__(format="%Y-%m-%d", **kwargs)


class DateHeureInput(forms.DateTimeInput):
    input_type = "datetime-local"

    def __init__(self, **kwargs):
        super().__init__(format="%Y-%m-%dT%H:%M", **kwargs)


class ChampDocument(forms.FileField):
    """Fichier facultatif contrôlé (extension, taille) par apps.core.documents."""

    def __init__(self, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("help_text", _("PDF, Word, PowerPoint ou image."))
        super().__init__(**kwargs)

    def validate(self, valeur):
        super().validate(valeur)
        if valeur:
            valider_fichier(valeur)
