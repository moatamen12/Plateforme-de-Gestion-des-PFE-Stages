"""Formulaires of module internships (students, personnel and companies)."""

import datetime

from django import forms
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from apps.accounts.forms import libeller_listes
from apps.accounts.models import Enseignant, Etudiant
from apps.core.forms import ChampDocument, DateInput

from .models import Entreprise, OffreStage, TypePiece, periode_par_defaut

# --- student ----------------------------------------------------------------------


class DemandeForm(forms.Form):
    entreprise = forms.ModelChoiceField(label=_("Entreprise d'accueil"), queryset=Entreprise.objects.all())
    offre = forms.ModelChoiceField(queryset=None, required=False, widget=forms.HiddenInput)
    sujet_stage = forms.CharField(label=_("Sujet du stage"), max_length=255,
                                  help_text=_("Missions prévues, telles que convenues avec l'entreprise."))
    periode_debut = forms.DateField(label=_("Début du stage"), widget=DateInput())
    periode_fin = forms.DateField(label=_("Fin du stage"), widget=DateInput())
    motivation = forms.CharField(label=_("Motivation"), required=False, widget=forms.Textarea(attrs={"rows": 5}),
                                 help_text=_("Facultatif : vos compétences et ce que vous attendez du stage."))

    def __init__(self, *args, offre=None, etudiant=None, taille=None, **kwargs):
        """`etudiant` et `taille` (TailleGroupe) : une liste « Camarade » par autre place du groupe."""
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
        self.nb_camarades = taille.maximum - 1 if etudiant is not None and taille is not None else 0
        for i in range(1, self.nb_camarades + 1):
            obligatoire = i < taille.minimum
            self.fields[f"camarade_{i}"] = forms.ModelChoiceField(
                queryset=Etudiant.objects.filter(filiere=etudiant.filiere_id, is_active=True).exclude(pk=etudiant.pk)
                .order_by("nom_complet"),
                label=_("Camarade %(numero)s") % {"numero": i}, required=obligatoire,
                empty_label=_("Choisir…") if obligatoire else _("Aucun"))

    def camarades(self):
        choisis = (self.cleaned_data.get(f"camarade_{i}") for i in range(1, self.nb_camarades + 1))
        return [c for c in choisis if c is not None]

    def clean(self):
        donnees = super().clean()
        if len({c.pk for c in self.camarades()}) != len(self.camarades()):
            raise forms.ValidationError(_("Choisissez des camarades différents."))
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


# --- company -------------------------------------------------------------------


class OffreForm(forms.ModelForm):
    class Meta:
        model = OffreStage
        fields = ["titre", "description", "competences", "duree", "nb_places", "lieu", "date_limite"]
        labels = {"titre": _("Titre"), "description": _("Description"), "lieu": _("Lieu")}
        widgets = {"description": forms.Textarea(attrs={"rows": 6}), "date_limite": DateInput()}


class DecisionDemandeForm(forms.Form):
    decision = forms.ChoiceField(choices=[("accepter", _("Accepter le stagiaire")), ("refuser", _("Refuser"))],
                                 widget=forms.RadioSelect)
    motif = forms.CharField(label=_("Motif (en cas de refus)"), required=False, max_length=1000,
                            widget=forms.Textarea(attrs={"rows": 3}))

    def clean(self):
        donnees = super().clean()
        if donnees.get("decision") == "refuser" and not (donnees.get("motif") or "").strip():
            self.add_error("motif", _("Indiquez le motif du refus : il est communiqué à l'étudiant."))
        return donnees


class SignatureScanForm(forms.Form):
    """Exemplaire signé : optional for the contact of l'company, required for a saisie papier."""

    scan = ChampDocument(label=_("Exemplaire signé (scan)"), help_text=_("PDF ou image de l'exemplaire signé."))

    def __init__(self, *args, obligatoire=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["scan"].required = obligatoire


class EvaluationForm(forms.Form):
    note = forms.DecimalField(label=_("Note du stagiaire (sur 20)"), min_value=0, max_value=20, decimal_places=2)
    appreciation = forms.CharField(label=_("Appréciation"), widget=forms.Textarea(attrs={"rows": 4}))


# --- Responsable of internships ---------------------------------------------------------


class EntrepriseForm(forms.ModelForm):
    class Meta:
        model = Entreprise
        fields = ["raison_sociale", "secteur", "adresse", "email", "telephone", "convention_propre"]
        labels = {"secteur": _("Secteur"), "adresse": _("Adresse"), "email": pgettext_lazy("champ", "Email")}


class ConventionForm(forms.Form):
    encadrant = forms.ModelChoiceField(label=_("Encadrant académique"), queryset=Enseignant.objects.none(),
                                       help_text=_("Il suit le stagiaire et valide son rapport."))
    document_entreprise = ChampDocument(label=_("Convention fournie par l'entreprise"),
                                        help_text=_("Obligatoire pour une entreprise qui impose sa propre convention."))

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
    document_entreprise = ChampDocument(label=_("Attestation délivrée par l'entreprise"), required=True)


class MotifForm(forms.Form):
    motif = forms.CharField(label=_("Motif"), max_length=1000, widget=forms.Textarea(attrs={"rows": 3}))


class ControlePieceForm(forms.Form):
    decision = forms.ChoiceField(choices=[("accepter", _("Accepter")), ("refuser", _("Refuser"))])
    remarque = forms.CharField(required=False, max_length=500)


# --- Encadrant / comptabilité ----------------------------------------------------------


class StatuerRapportForm(forms.Form):
    decision = forms.ChoiceField(choices=[("valider", _("Valider le rapport")), ("corriger", _("Demander des corrections"))],
                                 widget=forms.RadioSelect)
    remarque = forms.CharField(label=_("Corrections attendues"), required=False, max_length=1000,
                               widget=forms.Textarea(attrs={"rows": 3}))


class MontantForm(forms.Form):
    montant = forms.DecimalField(label=_("Montant à verser (DA)"), min_value=0, max_digits=12, decimal_places=2)


class PaiementForm(forms.Form):
    reference = forms.CharField(label=_("Référence du virement"), max_length=50)
