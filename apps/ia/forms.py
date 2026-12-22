import re

from django import forms
from django.utils.translation import gettext as _

from apps.core.models import PARAMETRES_PAR_DEFAUT

from .models import EntreeBaseConnaissances


class EntreeForm(forms.ModelForm):
    class Meta:
        model = EntreeBaseConnaissances
        fields = ["categorie", "question", "reponse", "question_ar", "reponse_ar", "mots_cles", "active"]
        widgets = {
            "question": forms.TextInput(attrs={"dir": "ltr", "lang": "fr"}),
            "reponse": forms.Textarea(attrs={"rows": 5, "dir": "ltr", "lang": "fr"}),
            "question_ar": forms.TextInput(attrs={"dir": "rtl", "lang": "ar"}),
            "reponse_ar": forms.Textarea(attrs={"rows": 5, "dir": "rtl", "lang": "ar"}),
        }

    def clean(self):
        donnees = super().clean()
        for champ in ("reponse", "reponse_ar"):
            inconnus = [c for c in re.findall(r"\{(\w+)\}", donnees.get(champ) or "") if c not in PARAMETRES_PAR_DEFAUT]
            if inconnus:
                self.add_error(champ, _("Paramètre inconnu : %(liste)s. Vérifiez son nom dans la page Paramètres.") % {"liste": ', '.join(inconnus)})
        if bool(donnees.get("question_ar")) != bool(donnees.get("reponse_ar")):
            manquant = "reponse_ar" if donnees.get("question_ar") else "question_ar"
            self.add_error(manquant, _("Renseignez la question et la réponse en arabe, ou aucune des deux."))
        return donnees
