"""Formulaires du module Stages. Ceux des étudiants sont traduits ; les autres restent en français."""

import datetime

from django import forms
from django.utils.translation import gettext_lazy as _

from apps.accounts.forms import libeller_listes
from apps.accounts.models import Enseignant
from apps.core.forms import ChampDocument, DateInput

from .models import Entreprise, OffreStage, TypePiece, periode_par_defaut

# --- Étudiant ----------------------------------------------------------------------


class DemandeForm(forms.Form):
    entreprise = forms.ModelChoiceField(label=_("Entreprise d'accueil"), queryset=Entreprise.objects.all())
    offre = forms.ModelChoiceField(queryset=None, required=False, widget=forms.HiddenInput)
    sujet_stage = forms.CharField(label=_("Sujet du stage"), max_length=255,
                                  help_text=_("Missions prévues, telles que convenues avec l'entreprise."))
    periode_debut = forms.DateField(label=_("Début du stage"), widget=DateInput())
    periode_fin = forms.DateField(label=_("Fin du stage"), widget=DateInput())
    motivation = forms.CharField(label=_("Motivation"), required=False, widget=forms.Textarea(attrs={"rows": 5}),
                                 help_text=_("Facultatif : vos compétences et ce que vous attendez du stage."))

    def __init__(self, *args, offre=None, **kwargs):
        initial = kwargs.setdefault("initial", {})
        debut, fin = periode_par_defaut()
        if offre is not None:
            initial.update(entreprise=offre.entreprise, offre=offre, sujet_stage=offre.titre)
            fin = debut + datetime.timedelta(weeks=offre.duree, days=-1)
        initial.setdefault("periode_debut", debut)
        initial.setdefault("periode_fin", fin)
        super().__init__(*args, **kwargs)
        self.fields["offre"].queryset = OffreStage.objects.ouvertes()
        self.fields["entreprise"].empty_label = _("Choisir…")

    def clean(self):
        donnees = super().clean()
        debut, fin = donnees.get("periode_debut"), donnees.get("periode_fin")
        if debut and fin and fin < debut:
            self.add_error("periode_fin", _("La fin du stage doit suivre son début."))
        return donnees


class RapportForm(forms.Form):
    fichier = ChampDocument(label=_("Rapport de stage"), required=True,
                            help_text=_("PDF de préférence (20 Mo maximum)."))


class PieceForm(forms.Form):
    type = forms.ChoiceField(label=_("Type de pièce"), choices=[("", _("Choisir…"))] + [
        (v, l) for v, l in TypePiece.choices if v != TypePiece.CONVENTION])
    fichier = ChampDocument(label=_("Fichier"), required=True)


# --- Entreprise -------------------------------------------------------------------


class OffreForm(forms.ModelForm):
    class Meta:
        model = OffreStage
        fields = ["titre", "description", "competences", "duree", "nb_places", "lieu", "date_limite"]
        widgets = {"description": forms.Textarea(attrs={"rows": 6}), "date_limite": DateInput()}


class DecisionDemandeForm(forms.Form):
    decision = forms.ChoiceField(choices=[("accepter", "Accepter le stagiaire"), ("refuser", "Refuser")],
                                 widget=forms.RadioSelect)
    motif = forms.CharField(label="Motif (en cas de refus)", required=False, max_length=1000,
                            widget=forms.Textarea(attrs={"rows": 3}))

    def clean(self):
        donnees = super().clean()
        if donnees.get("decision") == "refuser" and not (donnees.get("motif") or "").strip():
            self.add_error("motif", "Indiquez le motif du refus : il est communiqué à l'étudiant.")
        return donnees


class SignatureScanForm(forms.Form):
    """Exemplaire signé : facultatif pour le contact de l'entreprise, obligatoire pour une saisie papier."""

    scan = ChampDocument(label="Exemplaire signé (scan)", help_text="PDF ou image de l'exemplaire signé.")

    def __init__(self, *args, obligatoire=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["scan"].required = obligatoire


class EvaluationForm(forms.Form):
    note = forms.DecimalField(label="Note du stagiaire (sur 20)", min_value=0, max_value=20, decimal_places=2)
    appreciation = forms.CharField(label="Appréciation", widget=forms.Textarea(attrs={"rows": 4}))


# --- Responsable des stages ---------------------------------------------------------


class EntrepriseForm(forms.ModelForm):
    class Meta:
        model = Entreprise
        fields = ["raison_sociale", "secteur", "adresse", "email", "telephone", "convention_propre"]


class ConventionForm(forms.Form):
    encadrant = forms.ModelChoiceField(label="Encadrant académique", queryset=Enseignant.objects.none(),
                                       help_text="Il suit le stagiaire et valide son rapport.")
    document_entreprise = ChampDocument(label="Convention fournie par l'entreprise",
                                        help_text="Obligatoire pour une entreprise qui impose sa propre convention.")

    def __init__(self, *args, demande=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["encadrant"].queryset = Enseignant.objects.filter(is_active=True).order_by("nom_complet")
        if demande is not None:
            self.fields["encadrant"].initial = demande.encadrant_id
            if demande.entreprise.convention_propre:
                self.fields["document_entreprise"].required = True
            else:
                del self.fields["document_entreprise"]
        libeller_listes(self)


class AttestationForm(forms.Form):
    document_entreprise = ChampDocument(label="Attestation délivrée par l'entreprise", required=True)


class MotifForm(forms.Form):
    motif = forms.CharField(label="Motif", max_length=1000, widget=forms.Textarea(attrs={"rows": 3}))


class ControlePieceForm(forms.Form):
    decision = forms.ChoiceField(choices=[("accepter", "Accepter"), ("refuser", "Refuser")])
    remarque = forms.CharField(required=False, max_length=500)


# --- Encadrant / comptabilité ----------------------------------------------------------


class StatuerRapportForm(forms.Form):
    decision = forms.ChoiceField(choices=[("valider", "Valider le rapport"), ("corriger", "Demander des corrections")],
                                 widget=forms.RadioSelect)
    remarque = forms.CharField(label="Corrections attendues", required=False, max_length=1000,
                               widget=forms.Textarea(attrs={"rows": 3}))


class MontantForm(forms.Form):
    montant = forms.DecimalField(label="Montant à verser (DA)", min_value=0, max_digits=12, decimal_places=2)


class PaiementForm(forms.Form):
    reference = forms.CharField(label="Référence du virement", max_length=50)
