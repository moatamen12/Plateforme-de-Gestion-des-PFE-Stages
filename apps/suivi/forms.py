"""Formulaires du suivi de projet (pages partagées binôme / encadrant : libellés traduits)."""

from django import forms
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.accounts.forms import libeller_listes
from apps.accounts.models import Enseignant
from apps.core.forms import ChampDocument, DateHeureInput, DateInput

from .models import DossierProjet, Livrable, ModeRencontre


class LivrableForm(forms.ModelForm):
    class Meta:
        model = Livrable
        fields = ["titre", "type", "date_limite", "description", "est_rapport_final"]
        labels = {"titre": _("Titre"), "type": _("Type"), "date_limite": _("Échéance"),
                  "description": _("Consignes"), "est_rapport_final": _("Rapport final (mémoire)")}
        help_texts = {"description": _("Facultatif : ce que vous attendez du binôme."),
                      "est_rapport_final": _("Le mémoire transmis à la bibliothèque après la soutenance.")}
        widgets = {"date_limite": DateInput(), "description": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        libeller_listes(self)


class VersionForm(forms.Form):
    fichier = ChampDocument(label=_("Fichier"), required=True)
    note = forms.CharField(label=_("Message"), required=False, max_length=500,
                           help_text=_("Facultatif : ce qui a changé dans cette version."))


class CommentaireForm(forms.Form):
    texte = forms.CharField(label=_("Commentaire"), max_length=3000, widget=forms.Textarea(attrs={"rows": 3}))


class CorrectionForm(forms.Form):
    motif = forms.CharField(label=_("Corrections attendues"), max_length=3000, widget=forms.Textarea(attrs={"rows": 3}))


class EntreeJournalForm(forms.Form):
    date = forms.DateField(label=_("Date"), widget=DateInput(), initial=timezone.localdate)
    taches = forms.CharField(label=_("Travail réalisé"), max_length=4000, widget=forms.Textarea(attrs={"rows": 3}))
    difficultes = forms.CharField(label=_("Difficultés rencontrées"), required=False, max_length=4000,
                                  widget=forms.Textarea(attrs={"rows": 2}))


class RencontreForm(forms.Form):
    date = forms.DateTimeField(label=_("Date et heure"), widget=DateHeureInput())
    duree = forms.IntegerField(label=_("Durée (minutes)"), min_value=15, max_value=240, initial=60)
    mode = forms.ChoiceField(label=_("Mode"), choices=ModeRencontre.choices)
    lieu_ou_lien = forms.CharField(label=_("Lieu ou lien de visioconférence"), required=False, max_length=500)
    ordre_du_jour = forms.CharField(label=_("Ordre du jour"), required=False, max_length=2000,
                                    widget=forms.Textarea(attrs={"rows": 2}))


class CompteRenduForm(forms.Form):
    compte_rendu = forms.CharField(label=_("Compte rendu"), max_length=5000, widget=forms.Textarea(attrs={"rows": 4}))


class DossierForm(forms.ModelForm):
    class Meta:
        model = DossierProjet
        fields = ["co_encadrant", "date_fin_prevue"]
        labels = {"co_encadrant": _("Co-encadrant"), "date_fin_prevue": _("Fin prévue")}
        widgets = {"date_fin_prevue": DateInput()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["co_encadrant"].queryset = Enseignant.objects.filter(is_active=True).exclude(
            pk=self.instance.encadrant_id).order_by("nom_complet")
        libeller_listes(self)


class MessageForm(forms.Form):
    contenu = forms.CharField(label=_("Message"), max_length=5000, widget=forms.Textarea(attrs={"rows": 2}))


class ArchivageForm(forms.Form):
    conforme = forms.TypedChoiceField(choices=[("1", "Conforme : archiver"), ("0", "Non conforme : demander une "
                                                                                    "nouvelle soumission")],
                                      coerce=lambda v: v == "1", widget=forms.RadioSelect)
    motif = forms.CharField(label="Motif de non-conformité", required=False, max_length=500,
                            widget=forms.Textarea(attrs={"rows": 2}))
    resume = forms.CharField(label="Résumé", required=False, widget=forms.Textarea(attrs={"rows": 5}),
                             help_text="Pré-rempli par l'assistant : relisez-le avant d'archiver.")
    mots_cles = forms.CharField(label="Mots-clés", required=False, max_length=500,
                                help_text="Séparés par des virgules ; servent à la recherche dans la bibliothèque.")

    def clean(self):
        donnees = super().clean()
        if donnees.get("conforme") is False and not (donnees.get("motif") or "").strip():
            self.add_error("motif", "Indiquez ce que le binôme doit corriger.")
        return donnees
