"""Formulaires des soutenances (écrans du personnel, en français)."""

from django import forms

from apps.accounts.forms import libeller_listes
from apps.accounts.models import Enseignant
from apps.core.forms import DateInput

from .models import GrilleEvaluation, RoleJury, Salle, SessionSoutenance, TypeElement


class HeureInput(forms.TimeInput):
    input_type = "time"

    def __init__(self, **kwargs):
        super().__init__(format="%H:%M", **kwargs)


class SessionForm(forms.ModelForm):
    class Meta:
        model = SessionSoutenance
        fields = ["filiere", "intitule", "annee_universitaire", "date_debut", "date_fin"]
        widgets = {"date_debut": DateInput(), "date_fin": DateInput()}

    def __init__(self, *args, filieres=None, **kwargs):
        super().__init__(*args, **kwargs)
        if filieres is not None:
            self.fields["filiere"].queryset = filieres
        libeller_listes(self)


class SalleForm(forms.ModelForm):
    class Meta:
        model = Salle
        fields = ["code", "batiment", "capacite"]


class JuryForm(forms.Form):
    """Désignation + jusqu'à 5 membres (enseignant, rôle)."""

    NB_MEMBRES = 5
    designation = forms.CharField(label="Désignation", max_length=150)

    def __init__(self, *args, jury=None, **kwargs):
        super().__init__(*args, **kwargs)
        enseignants = Enseignant.objects.filter(is_active=True).order_by("nom_complet")
        existants = list(jury.membres()) if jury else []
        if jury and not self.is_bound:
            self.fields["designation"].initial = jury.designation
        for i in range(self.NB_MEMBRES):
            self.fields[f"membre_{i}"] = forms.ModelChoiceField(label=f"Membre {i + 1}", queryset=enseignants,
                                                                required=False, empty_label="—")
            self.fields[f"role_{i}"] = forms.ChoiceField(label="Rôle", choices=RoleJury.choices, required=False,
                                                         initial=RoleJury.PRESIDENT if i == 0 else RoleJury.EXAMINATEUR)
            if i < len(existants):
                self.fields[f"membre_{i}"].initial = existants[i].utilisateur_id
                self.fields[f"role_{i}"].initial = existants[i].role_jury

    def lignes(self):
        return [(self[f"membre_{i}"], self[f"role_{i}"]) for i in range(self.NB_MEMBRES)]

    def membres(self):
        return [(self.cleaned_data[f"membre_{i}"], self.cleaned_data[f"role_{i}"] or RoleJury.EXAMINATEUR)
                for i in range(self.NB_MEMBRES) if self.cleaned_data.get(f"membre_{i}")]


class PlanificationForm(forms.Form):
    dossier = forms.ModelChoiceField(label="Projet", queryset=None)
    salle = forms.ModelChoiceField(label="Salle", queryset=Salle.objects.all())
    jury = forms.ModelChoiceField(label="Jury", queryset=None)
    date = forms.DateField(label="Date", widget=DateInput())
    heure = forms.TimeField(label="Heure", widget=HeureInput())
    duree = forms.IntegerField(label="Durée (min)", min_value=15, max_value=180, initial=45)

    def __init__(self, *args, session=None, dossiers=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["dossier"].queryset = dossiers
        self.fields["dossier"].label_from_instance = lambda d: f"{d.binome.nom} — {d.titre[:60]}"
        self.fields["jury"].queryset = session.jurys.all()
        libeller_listes(self)


class ReprogrammationForm(forms.Form):
    salle = forms.ModelChoiceField(label="Salle", queryset=Salle.objects.all())
    jury = forms.ModelChoiceField(label="Jury", queryset=None)
    date = forms.DateField(label="Date", widget=DateInput())
    heure = forms.TimeField(label="Heure", widget=HeureInput())
    duree = forms.IntegerField(label="Durée (min)", min_value=15, max_value=180)

    def __init__(self, *args, soutenance=None, **kwargs):
        kwargs.setdefault("initial", {"salle": soutenance.salle_id, "jury": soutenance.jury_id, "date": soutenance.date,
                                      "heure": soutenance.heure_debut, "duree": soutenance.duree})
        super().__init__(*args, **kwargs)
        self.fields["jury"].queryset = soutenance.session.jurys.all()


class GrilleForm(forms.ModelForm):
    class Meta:
        model = GrilleEvaluation
        fields = ["libelle", "annee", "type"]


class ElementForm(forms.Form):
    type_element = forms.ChoiceField(label="Type", choices=TypeElement.choices)
    libelle = forms.CharField(label="Libellé", max_length=200)
    ponderation = forms.DecimalField(label="Pondération (%)", min_value=0.01, max_value=100, decimal_places=2)
    note_max = forms.DecimalField(label="Note max.", min_value=0.5, max_value=100, decimal_places=2, required=False)
    parent = forms.IntegerField(required=False, widget=forms.HiddenInput)


class DeliberationForm(forms.Form):
    decisions = forms.CharField(label="Décisions et observations du jury", required=False,
                                widget=forms.Textarea(attrs={"rows": 3}),
                                help_text="Facultatif : un texte est proposé d'après la note.")
