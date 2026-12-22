from django import forms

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


def libeller_listes(form):
    """Remplace le « --------- » de Django par une invite claire dans les listes déroulantes."""
    for champ in form.fields.values():
        invite = "Choisir…" if champ.required else "— Aucun —"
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


class EnseignantForm(CompteFormBase):
    class Meta:
        model = Enseignant
        fields = CHAMPS_COMMUNS + ["departement", "grade", "charge_max"]


class AgentForm(CompteFormBase):
    class Meta:
        model = AgentAdministratif
        fields = CHAMPS_COMMUNS + ["service", "fonction"]


class ContactEntrepriseForm(CompteFormBase):
    class Meta:
        model = ContactEntreprise
        fields = CHAMPS_COMMUNS + ["entreprise", "poste"]


class RepresentantIncubateurForm(CompteFormBase):
    class Meta:
        model = RepresentantIncubateur
        fields = CHAMPS_COMMUNS + ["organisme"]


# slug d'URL → (modèle, formulaire, libellé)
TYPES_COMPTE = {
    "etudiant": (Etudiant, EtudiantForm, "Étudiant"),
    "enseignant": (Enseignant, EnseignantForm, "Enseignant"),
    "agent": (AgentAdministratif, AgentForm, "Agent administratif"),
    "entreprise": (ContactEntreprise, ContactEntrepriseForm, "Contact entreprise"),
    "incubateur": (RepresentantIncubateur, RepresentantIncubateurForm, "Représentant incubateur"),
}
SLUG_PAR_MODELE = {modele: slug for slug, (modele, _, _) in TYPES_COMPTE.items()}


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self, **kwargs):
        super().__init__(format="%Y-%m-%d", **kwargs)


class AttributionRoleForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        libeller_listes(self)

    class Meta:
        model = AttributionRole
        fields = ["role", "portee", "departement", "filiere", "date_debut", "date_fin"]
        widgets = {"date_debut": DateInput(), "date_fin": DateInput()}
        help_texts = {
            "departement": "Uniquement pour une portée Département.",
            "filiere": "Uniquement pour une portée Filière.",
        }


class DepartementForm(forms.ModelForm):
    class Meta:
        model = Departement
        fields = ["code", "nom"]


class FiliereForm(forms.ModelForm):
    class Meta:
        model = Filiere
        fields = ["code", "nom", "niveau", "departement"]

    def __init__(self, *args, departements=None, **kwargs):
        super().__init__(*args, **kwargs)
        if departements is not None:
            self.fields["departement"].queryset = departements
        libeller_listes(self)


class ImportCSVForm(forms.Form):
    TYPES = [("etudiants", "Étudiants"), ("enseignants", "Enseignants")]

    type_import = forms.ChoiceField(label="Type de comptes", choices=TYPES)
    fichier = forms.FileField(label="Fichier CSV", help_text="Séparateur virgule ou point-virgule, UTF-8.")
    envoyer_activation = forms.BooleanField(
        label="Envoyer le lien d'activation aux nouveaux comptes", required=False, initial=True
    )

    def clean_fichier(self):
        fichier = self.cleaned_data["fichier"]
        if not fichier.name.lower().endswith(".csv"):
            raise forms.ValidationError("Le fichier doit être au format .csv")
        if fichier.size > 5 * 1024 * 1024:
            raise forms.ValidationError("Fichier trop volumineux (5 Mo maximum).")
        return fichier


class ParametresForm(forms.Form):
    """Un champ par paramètre existant."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for p in ParametrePlateforme.objects.all():
            self.fields[p.cle] = forms.CharField(
                label=p.cle, initial=p.valeur, max_length=1000, help_text=p.description
            )
