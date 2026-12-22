"""Formulaires des soutenances (écrans du personnel)."""

from django import forms
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.accounts.forms import libeller_listes
from apps.accounts.models import Enseignant
from apps.core.forms import ChampDocument, DateInput

from .models import GrilleEvaluation, Jury, RoleJury, Salle, SessionSoutenance, TypeElement


class HeureInput(forms.TimeInput):
    input_type = "time"

    def __init__(self, **kwargs):
        super().__init__(format="%H:%M", **kwargs)


class SessionForm(forms.ModelForm):
    class Meta:
        model = SessionSoutenance
        fields = ["filiere", "intitule", "annee_universitaire", "date_debut", "date_fin"]
        labels = {"annee_universitaire": _("Année universitaire")}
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
        labels = {"code": _("Code")}


class JuryForm(forms.Form):
    """Désignation + jusqu'à 5 membres (enseignant, rôle)."""

    NB_MEMBRES = 5
    designation = forms.CharField(label=_("Désignation"), max_length=150)

    def __init__(self, *args, jury=None, **kwargs):
        super().__init__(*args, **kwargs)
        enseignants = Enseignant.objects.filter(is_active=True).order_by("nom_complet")
        existants = list(jury.membres()) if jury else []
        if jury and not self.is_bound:
            self.fields["designation"].initial = jury.designation
        for i in range(self.NB_MEMBRES):
            self.fields[f"membre_{i}"] = forms.ModelChoiceField(label=_("Membre %(valeur)s") % {"valeur": i + 1}, queryset=enseignants,
                                                                required=False, empty_label="—")
            self.fields[f"membre_{i}"].label_from_instance = _libelle_enseignant
            self.fields[f"role_{i}"] = forms.ChoiceField(label=_("Rôle"), choices=RoleJury.choices, required=False,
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
    dossier = forms.ModelChoiceField(label=_("Projet"), queryset=None)
    salle = forms.ModelChoiceField(label=_("Salle"), queryset=Salle.objects.all())
    jury = forms.ModelChoiceField(label=_("Jury"), queryset=None)
    date = forms.DateField(label=_("Date"), widget=DateInput())
    heure = forms.TimeField(label=_("Heure"), widget=HeureInput())
    duree = forms.IntegerField(label=_("Durée (min)"), min_value=15, max_value=180, initial=45)

    def __init__(self, *args, session=None, dossiers=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["dossier"].queryset = dossiers
        self.fields["dossier"].label_from_instance = lambda d: f"{d.binome.nom} — {d.titre[:60]}"
        self.fields["jury"].queryset = session.jurys.all()
        self.fields["jury"].label_from_instance = _libelle_jury
        self.fields["date"].widget.attrs.update(min=session.date_debut.isoformat(), max=session.date_fin.isoformat())
        libeller_listes(self)


def _libelle_enseignant(enseignant):
    return f"{enseignant.nom_complet}{f' ({enseignant.grade})' if enseignant.grade else ''}"


def _libelle_jury(jury):
    return jury.designation if jury.approuve else _("%(jury)s (à approuver)") % {"jury": jury.designation}


class ReprogrammationForm(forms.Form):
    """Le jury choisi détermine la session : une soutenance non tenue peut passer à la session suivante."""

    salle = forms.ModelChoiceField(label=_("Salle"), queryset=Salle.objects.all())
    jury = forms.ModelChoiceField(label=_("Jury"), queryset=None)
    date = forms.DateField(label=_("Date"), widget=DateInput())
    heure = forms.TimeField(label=_("Heure"), widget=HeureInput())
    duree = forms.IntegerField(label=_("Durée (min)"), min_value=15, max_value=180)

    def __init__(self, *args, soutenance=None, **kwargs):
        kwargs.setdefault("initial", {"salle": soutenance.salle_id, "jury": soutenance.jury_id, "date": soutenance.date,
                                      "heure": soutenance.heure_debut, "duree": soutenance.duree})
        super().__init__(*args, **kwargs)
        self.fields["jury"].queryset = (Jury.objects.filter(session__filiere=soutenance.session.filiere,
                                                            session__cloturee=False).select_related("session"))
        self.fields["jury"].label_from_instance = lambda j: f"{_libelle_jury(j)} — {j.session.intitule}"


class GrilleForm(forms.ModelForm):
    class Meta:
        model = GrilleEvaluation
        fields = ["libelle", "annee", "type"]
        labels = {"type": _("Type")}


class ElementForm(forms.Form):
    type_element = forms.ChoiceField(label=_("Type"), choices=TypeElement.choices)
    libelle = forms.CharField(label=_("Libellé"), max_length=200)
    ponderation = forms.DecimalField(label=_("Pondération (%)"), min_value=0.01, max_value=100, decimal_places=2)
    note_max = forms.DecimalField(label=_("Note max."), min_value=0.5, max_value=100, decimal_places=2, required=False)
    parent = forms.IntegerField(required=False)  # liste des groupes, rendue par le template

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["note_max"].initial = 20

    def visible_fields(self):
        return [champ for champ in super().visible_fields() if champ.name != "parent"]


class EvaluationForm(forms.Form):
    """Un champ par critère de la grille ; `arbre()` restitue le Composite pour l'affichage."""

    appreciation = forms.CharField(label=_("Appréciation générale"), required=False,
                                   widget=forms.Textarea(attrs={"rows": 3}))

    def __init__(self, *args, grille, evaluation=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.grille = grille
        notes = evaluation.notes_par_critere() if evaluation else {}
        self.fields["appreciation"].initial = evaluation.appreciation if evaluation else ""
        for c in grille.criteres():
            self.fields[f"critere_{c.pk}"] = forms.DecimalField(
                label=c.libelle, min_value=0, max_value=c.note_max, decimal_places=2, required=False,
                initial=notes.get(c.pk), widget=forms.NumberInput(attrs={"step": "0.25", "inputmode": "decimal"}))

    def arbre(self):
        def noeud(element):
            if element.type_element == TypeElement.CRITERE:
                return {"element": element, "champ": self[f"critere_{element.pk}"]}
            return {"element": element, "enfants": [noeud(e) for e in element.enfants.all()]}

        return [noeud(e) for e in self.grille.racines()]

    def notes(self):
        return {int(nom.removeprefix("critere_")): valeur for nom, valeur in self.cleaned_data.items()
                if nom.startswith("critere_") and valeur is not None}


class BpBmcForm(forms.Form):
    evaluateur = forms.CharField(label=_("Évaluateur du BP/BMC"), max_length=150,
                                 help_text=_("Enseignant désigné par l'incubateur ; son nom est communiqué au jury."))
    note = forms.DecimalField(label=_("Note sur 20"), min_value=0, max_value=20, decimal_places=2, required=False)
    appreciation = forms.CharField(label=_("Appréciation"), required=False, widget=forms.Textarea(attrs={"rows": 2}))
    fiche = ChampDocument(label=_("Fiche d'évaluation"), required=False)

    def __init__(self, *args, soutenance, **kwargs):
        bp = soutenance.evaluation_bp_bmc_ou_none()
        if bp:
            kwargs.setdefault("initial", {"evaluateur": bp.evaluateur, "note": bp.note, "appreciation": bp.appreciation})
        super().__init__(*args, **kwargs)
        if soutenance.date > timezone.localdate():  # avant la soutenance, seul l'évaluateur est communiqué
            for nom in ("note", "appreciation", "fiche"):
                del self.fields[nom]


class MotifAnnulationForm(forms.Form):
    motif = forms.CharField(label=_("Motif de l'annulation"), max_length=500, widget=forms.Textarea(attrs={"rows": 2}))


class DeliberationForm(forms.Form):
    decisions = forms.CharField(label=_("Décisions et observations du jury"), required=False,
                                widget=forms.Textarea(attrs={"rows": 3}),
                                help_text=_("Facultatif : un texte est proposé d'après la note."))
    corrections = forms.CharField(label=_("Corrections du rapport demandées"), required=False,
                                  widget=forms.Textarea(attrs={"rows": 3}),
                                  help_text=_("Laissez vide si aucune correction n'est demandée."))
    date_limite = forms.DateField(label=_("Rapport corrigé attendu avant le"), required=False, widget=DateInput(),
                                  help_text=_("Obligatoire si des corrections sont demandées."))

    def clean(self):
        donnees = super().clean()
        if donnees.get("corrections", "").strip() and not donnees.get("date_limite"):
            self.add_error("date_limite", _("Indiquez la date limite de dépôt du rapport corrigé."))
        return donnees
