from django import forms
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from apps.core.models import ParametrePlateforme

from .models import (
    AgentAdministratif,
    AttributionRole,
    ContactEntreprise,
    Departement,
    Enseignant,
    Etudiant,
    Filiere,
    RepresentantIncubateur,
)

CHAMPS_COMMUNS = ["matricule", "nom_complet", "email"]
# fields without `verbose_name` : leur libellé viendrait of name of l'attribut, therefore without traduction.
LIBELLES_COMPTE = {
    "matricule": _("Matricule"), "moyenne": _("Moyenne"), "rang": _("Rang"), "grade": _("Grade"),
    "email": pgettext_lazy("champ", "Email"),  # with context : Django traduit « Email » seul by « Courriel »
    "service": _("Service"), "fonction": _("Fonction"), "entreprise": _("Entreprise"), "poste": _("Poste"),
    "organisme": _("Organisme"),
}


def libeller_listes(form):
    """Remplace the « --------- » of Django by a invite claire in the listes déroulantes."""
    for champ in form.fields.values():
        invite = _("Choisir…") if champ.required else _("— Aucun —")
        if isinstance(champ, forms.ModelChoiceField):
            champ.empty_label = invite
        elif isinstance(champ, forms.ChoiceField) and champ.choices and champ.choices[0][0] == "":
            champ.choices = [("", invite)] + list(champ.choices)[1:]


class CompteFormBase(forms.ModelForm):
    def __init__(self, *args, filieres=None, departements=None, **kwargs):
        super().__init__(*args, **kwargs)
        if filieres is not None and "filiere" in self.fields:
            self.fields["filiere"].queryset = filieres.select_related("departement")
        if departements is not None and "departement" in self.fields:
            self.fields["departement"].queryset = departements
        libeller_listes(self)

    def clean_email(self):
        return self.cleaned_data["email"].lower()


class EtudiantForm(CompteFormBase):
    class Meta:
        model = Etudiant
        fields = CHAMPS_COMMUNS + ["filiere", "moyenne", "rang"]
        labels = LIBELLES_COMPTE


class EnseignantForm(CompteFormBase):
    class Meta:
        model = Enseignant
        fields = CHAMPS_COMMUNS + ["departement", "grade", "charge_max"]
        labels = LIBELLES_COMPTE


class AgentForm(CompteFormBase):
    class Meta:
        model = AgentAdministratif
        fields = CHAMPS_COMMUNS + ["service", "fonction"]
        labels = LIBELLES_COMPTE


class ContactEntrepriseForm(CompteFormBase):
    class Meta:
        model = ContactEntreprise
        fields = CHAMPS_COMMUNS + ["entreprise", "poste"]
        labels = LIBELLES_COMPTE


class RepresentantIncubateurForm(CompteFormBase):
    class Meta:
        model = RepresentantIncubateur
        fields = CHAMPS_COMMUNS + ["organisme"]
        labels = LIBELLES_COMPTE


# slug d'URL → (model, formulaire, libellé)
TYPES_COMPTE = {
    "etudiant": (Etudiant, EtudiantForm, _("Étudiant")),
    "enseignant": (Enseignant, EnseignantForm, _("Enseignant")),
    "agent": (AgentAdministratif, AgentForm, _("Agent administratif")),
    "entreprise": (ContactEntreprise, ContactEntrepriseForm, _("Contact entreprise")),
    "incubateur": (RepresentantIncubateur, RepresentantIncubateurForm, _("Représentant incubateur")),
}
SLUG_PAR_MODELE = {modele: slug for slug, (modele, _form, _libelle) in TYPES_COMPTE.items()}


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self, **kwargs):
        super().__init__(format="%Y-%m-%d", **kwargs)


class AttributionRoleForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        role = self.fields["role"]
        role.label_from_instance = lambda r: gettext(r.libelle)
        role.queryset = role.queryset.filter(code__in=self.instance.utilisateur.roles_attribuables())
        role.error_messages["invalid_choice"] = _("Ce compte ne peut pas recevoir ce rôle.")
        libeller_listes(self)

    class Meta:
        model = AttributionRole
        fields = ["role", "portee", "departement", "filiere", "date_debut", "date_fin"]
        widgets = {"date_debut": DateInput(), "date_fin": DateInput()}
        help_texts = {
            "departement": _("Uniquement pour une portée Département."),
            "filiere": _("Uniquement pour une portée Filière."),
        }


class DepartementForm(forms.ModelForm):
    class Meta:
        model = Departement
        fields = ["code", "nom"]
        labels = {"code": _("Code"), "nom": _("Nom")}


class FiliereForm(forms.ModelForm):
    class Meta:
        model = Filiere
        fields = ["code", "nom", "niveau", "departement"]
        labels = {"code": _("Code"), "nom": _("Nom"), "niveau": _("Niveau")}

    def __init__(self, *args, departements=None, **kwargs):
        super().__init__(*args, **kwargs)
        if departements is not None:
            self.fields["departement"].queryset = departements
        libeller_listes(self)


class ImportCSVForm(forms.Form):
    TYPES = [("etudiants", _("Étudiants")), ("enseignants", _("Enseignants"))]

    type_import = forms.ChoiceField(label=_("Type de comptes"), choices=TYPES)
    fichier = forms.FileField(label=_("Fichier CSV"), help_text=_("Séparateur virgule ou point-virgule, UTF-8."))
    envoyer_activation = forms.BooleanField(
        label=_("Envoyer le lien d'activation aux nouveaux comptes"), required=False, initial=True
    )

    def clean_fichier(self):
        fichier = self.cleaned_data["fichier"]
        if not fichier.name.lower().endswith(".csv"):
            raise forms.ValidationError(_("Le fichier doit être au format .csv"))
        if fichier.size > 5 * 1024 * 1024:
            raise forms.ValidationError(_("Fichier trop volumineux (5 Mo maximum)."))
        return fichier


class ParametresForm(forms.Form):
    """a field by parameter existant."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for p in ParametrePlateforme.objects.all():
            self.fields[p.cle] = forms.CharField(
                label=p.cle, initial=p.valeur, max_length=1000, help_text=_(p.description) if p.description else "",
            )
