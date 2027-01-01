from django import forms
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext

from apps.accounts.forms import libeller_listes
from apps.accounts.models import Enseignant, Etudiant
from apps.core.forms import ChampDocument, DateHeureInput, DateInput  # noqa: F401  (réexport)

from .models import (
    STATUTS_INVITATION_EN_COURS,
    TAILLE_GROUPE_PLAFOND,
    Binome,
    CampagneAffectation,
    CandidatureStartup,
    DecisionAvis,
    FormationStartup,
    InvitationBinome,
    StatutInvitation,
    SujetPFE,
)
from .services import etudiants_libres


# --- teachers ---------------------------------------------------------------


class SujetForm(forms.ModelForm):
    class Meta:
        model = SujetPFE
        fields = ["campagne", "titre", "description", "technologies", "filiere", "capacite_max"]
        widgets = {"description": forms.Textarea(attrs={"rows": 6})}
        labels = {"campagne": _("Campagne"), "titre": _("Titre"), "description": _("Description"),
                  "technologies": _("Technologies")}
        help_texts = {"campagne": _("Seules les campagnes non clôturées sont proposées.")}

    def __init__(self, *args, enseignant=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["campagne"].queryset = CampagneAffectation.objects.filter(date_cloture__gte=timezone.localdate())
        if enseignant is not None:
            self.fields["filiere"].queryset = enseignant.departement.filieres.all()
        libeller_listes(self)


class DecisionForm(forms.Form):
    ACTIONS = [("accepter", _("Accepter")), ("modifier", _("Demander des modifications")), ("refuser", _("Refuser"))]
    action = forms.ChoiceField(choices=ACTIONS, widget=forms.RadioSelect)
    motif = forms.CharField(
        label=_("Message au groupe"), required=False, widget=forms.Textarea(attrs={"rows": 4}),
        help_text=_("Obligatoire pour un refus ou une demande de modifications."),
    )

    def clean(self):
        donnees = super().clean()
        if donnees.get("action") in ("refuser", "modifier") and not donnees.get("motif", "").strip():
            self.add_error("motif", _("Expliquez votre décision au groupe."))
        return donnees


class RemarqueForm(forms.Form):
    remarque = forms.CharField(label=_("Motif"), required=False, max_length=500,
                               widget=forms.Textarea(attrs={"rows": 3}))


# --- students -----------------------------------------------------------------


class InvitationForm(forms.Form):
    etudiant = forms.ModelChoiceField(queryset=Etudiant.objects.none(), label=_("Camarade à inviter"))

    def __init__(self, *args, etudiant=None, campagne=None, binome=None, **kwargs):
        super().__init__(*args, **kwargs)
        if etudiant is not None:
            self.fields["etudiant"].queryset = (
                # un seul groupe par an, tous parcours confondus
                etudiants_libres(etudiant.filiere, campagne.annee_universitaire)
                .exclude(pk=etudiant.pk)
                .exclude(pk__in=InvitationBinome.objects.filter(  # déjà invités par ce groupe
                    binome=binome, statut__in=STATUTS_INVITATION_EN_COURS).values("invite_id"))
            )
        self.fields["etudiant"].empty_label = _("Choisir un étudiant de votre filière…")


class AjoutEtudiantForm(forms.Form):
    """L'encadrant ajoute un étudiant au groupe d'un projet en cours."""

    etudiant = forms.ModelChoiceField(queryset=Etudiant.objects.none(), label=_("Étudiant à ajouter"))

    def __init__(self, *args, binome, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["etudiant"].queryset = (
            etudiants_libres(binome.filiere, binome.campagne.annee_universitaire)
            .exclude(pk__in=binome.invitations.filter(statut=StatutInvitation.A_VALIDER).values("invite_id")))
        self.fields["etudiant"].empty_label = _("Choisir un étudiant…")


class PostulerForm(forms.Form):
    motivation = forms.CharField(
        label=_("Motivation"), min_length=30, widget=forms.Textarea(attrs={"rows": 6}),
        help_text=_("Pourquoi ce sujet ? Quelles compétences apportez-vous ? (30 caractères minimum)"),
    )


class IdeeForm(forms.ModelForm):
    encadrant_1 = forms.ModelChoiceField(queryset=Enseignant.objects.none(), label=_("Encadrant souhaité (1er choix)"))
    encadrant_2 = forms.ModelChoiceField(queryset=Enseignant.objects.none(), label=_("2e choix"), required=False,
                                         help_text=_("Sollicité si le 1er choix refuse."))
    encadrant_3 = forms.ModelChoiceField(queryset=Enseignant.objects.none(), label=_("3e choix"), required=False)
    business_plan = ChampDocument(label=_("Business plan (BP)"))
    bmc = ChampDocument(label=_("Business model canvas (BMC)"))

    class Meta:
        model = CandidatureStartup
        fields = ["titre_idee", "description", "objectifs", "technologies"]
        labels = {"titre_idee": _("Titre de l'idée"), "description": _("Description de l'idée"),
                  "objectifs": _("Objectifs"), "technologies": _("Technologies")}
        help_texts = {"technologies": _("Séparées par des virgules, ex. Django, React, PostgreSQL.")}
        widgets = {"description": forms.Textarea(attrs={"rows": 5}), "objectifs": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, avec_encadrants=True, **kwargs):
        super().__init__(*args, **kwargs)
        enseignants = Enseignant.objects.filter(is_active=True).select_related("departement").order_by("nom_complet")
        if avec_encadrants:
            for i in (1, 2, 3):
                self.fields[f"encadrant_{i}"].queryset = enseignants
                self.fields[f"encadrant_{i}"].label_from_instance = lambda e: f"{e.nom_complet} — {e.grade or e.departement.code}"
        else:
            for i in (1, 2, 3):
                del self.fields[f"encadrant_{i}"]
            del self.fields["business_plan"], self.fields["bmc"]
        libeller_listes(self)
        if avec_encadrants:
            self.fields["encadrant_1"].empty_label = _("Choisir un enseignant…")

    def encadrants(self):
        return [self.cleaned_data.get(f"encadrant_{i}") for i in (1, 2, 3)]

    def clean(self):
        donnees = super().clean()
        if "encadrant_1" in self.fields:
            choisis = [e for e in self.encadrants() if e]
            if len({e.pk for e in choisis}) != len(choisis):
                raise forms.ValidationError(_("Choisissez trois encadrants différents (ou laissez les choix 2 et 3 vides)."))
            if not donnees.get("encadrant_2") and donnees.get("encadrant_3"):
                self.add_error("encadrant_3", _("Renseignez d'abord le 2e choix."))
        return donnees


class DocumentsForm(forms.Form):
    business_plan = ChampDocument(label=_("Nouveau business plan (BP)"))
    bmc = ChampDocument(label=_("Nouveau business model canvas (BMC)"))

    def clean(self):
        donnees = super().clean()
        if not donnees.get("business_plan") and not donnees.get("bmc"):
            raise forms.ValidationError(_("Ajoutez au moins un document."))
        return donnees


class RecoursForm(forms.Form):
    motif = forms.CharField(
        label=_("Motif du recours"), min_length=30, widget=forms.Textarea(attrs={"rows": 6}),
        help_text=_("Expliquez précisément ce que vous contestez et pourquoi (30 caractères minimum)."),
    )


# --- Circuit classique (responsable of program, vice-doyen) -------------------


def _libelle_sujet(sujet):
    places = sujet.capacite_max - getattr(sujet, "nb_affectes", 0)
    restantes = ngettext("%(n)d place restante", "%(n)d places restantes", places) % {"n": places}
    return f"{sujet.titre} — {sujet.enseignant.nom_complet} ({restantes})"


class AffectationManuelleForm(forms.Form):
    sujet = forms.ModelChoiceField(queryset=SujetPFE.objects.none(), label=_("Sujet attribué"))

    def __init__(self, *args, sujets=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["sujet"].queryset = sujets if sujets is not None else SujetPFE.objects.none()
        self.fields["sujet"].label_from_instance = _libelle_sujet
        self.fields["sujet"].empty_label = _("Choisir un sujet avec des places…")


class TraitementRecoursForm(forms.Form):
    DECISIONS = [("rejeter", _("Rejeter le recours")), ("accepter", _("Accepter et réaffecter le groupe"))]
    decision = forms.ChoiceField(choices=DECISIONS, widget=forms.RadioSelect, label=_("Décision"))
    nouveau_sujet = forms.ModelChoiceField(queryset=SujetPFE.objects.none(), required=False, label=_("Nouveau sujet"),
                                           help_text=_("Seuls les sujets ayant encore une place sont proposés."))
    reponse = forms.CharField(label=_("Réponse au groupe"), widget=forms.Textarea(attrs={"rows": 4}))

    def __init__(self, *args, sujets=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["nouveau_sujet"].queryset = sujets if sujets is not None else SujetPFE.objects.none()
        self.fields["nouveau_sujet"].label_from_instance = _libelle_sujet
        self.fields["nouveau_sujet"].empty_label = _("Choisir un sujet…")

    def clean(self):
        donnees = super().clean()
        if donnees.get("decision") == "accepter" and not donnees.get("nouveau_sujet"):
            self.add_error("nouveau_sujet", _("Choisissez le nouveau sujet du groupe."))
        return donnees


class QuotasForm(forms.Form):
    """a field « quota » by program ; empty = not of plafond."""

    def __init__(self, *args, filieres=(), quotas=None, **kwargs):
        super().__init__(*args, **kwargs)
        quotas = quotas or {}
        self.filieres = list(filieres)
        for filiere in self.filieres:
            self.fields[f"quota_{filiere.pk}"] = forms.IntegerField(
                label=_("Quota %(filiere)s") % {"filiere": filiere.code}, required=False, min_value=1, max_value=500,
                initial=quotas.get(filiere.pk), widget=forms.NumberInput(attrs={"placeholder": "—"}),
            )

    def champ(self, filiere):
        return self[f"quota_{filiere.pk}"]

    def quotas(self):
        return {f: self.cleaned_data.get(f"quota_{f.pk}") for f in self.filieres}


class TaillesGroupesForm(forms.Form):
    """Nombre minimal et maximal d'étudiants : PFE classique, PFE Startup et stage."""

    def __init__(self, *args, tailles, **kwargs):
        super().__init__(*args, **kwargs)
        self.tailles = tailles
        for type_, taille in tailles.items():
            for borne, libelle in (("minimum", _("Minimum")), ("maximum", _("Maximum"))):
                self.fields[f"{borne}_{type_.value}"] = forms.IntegerField(
                    label=libelle, min_value=1, max_value=TAILLE_GROUPE_PLAFOND, initial=getattr(taille, borne),
                    widget=forms.NumberInput(attrs={"inputmode": "numeric"}))

    def lignes(self):
        return [{"type": t, "taille": taille, "champs": [self[f"minimum_{t.value}"], self[f"maximum_{t.value}"]]}
                for t, taille in self.tailles.items()]

    def clean(self):
        donnees = super().clean()
        for t in self.tailles:
            minimum, maximum = donnees.get(f"minimum_{t.value}"), donnees.get(f"maximum_{t.value}")
            if minimum and maximum and minimum > maximum:
                self.add_error(f"maximum_{t.value}", _("Le maximum doit être supérieur ou égal au minimum."))
        return donnees

    def valeurs(self):
        return {t: (self.cleaned_data[f"minimum_{t.value}"], self.cleaned_data[f"maximum_{t.value}"])
                for t in self.tailles}


# --- Incubateur ----------------------------------------------------------------


class AvisForm(forms.Form):
    decision = forms.ChoiceField(choices=DecisionAvis.choices, widget=forms.RadioSelect, label=_("Avis"))
    remarques = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 4}),
                                help_text=_("Obligatoires sauf avis favorable : elles sont transmises au groupe."))


class FormationForm(forms.ModelForm):
    class Meta:
        model = FormationStartup
        fields = ["intitule", "date_debut", "date_fin", "lieu", "description"]
        labels = {"lieu": _("Lieu"), "description": _("Description")}
        widgets = {"date_debut": DateHeureInput(), "date_fin": DateHeureInput(),
                   "description": forms.Textarea(attrs={"rows": 4})}


class ParticipantsForm(forms.Form):
    binomes = forms.ModelMultipleChoiceField(
        queryset=Binome.objects.none(), required=False, widget=forms.CheckboxSelectMultiple(attrs={"class": "checkbox"}),
        label=_("Groupes inscrits")
    )

    def __init__(self, *args, binomes=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["binomes"].queryset = binomes if binomes is not None else Binome.objects.none()
        self.fields["binomes"].label_from_instance = lambda b: b.nom


# --- Campagnes ----------------------------------------------------------------


class CampagneForm(forms.ModelForm):
    class Meta:
        model = CampagneAffectation
        fields = ["annee_universitaire", "type", "date_ouverture", "date_cloture", "capacite_max_sujet"]
        labels = {"type": _("Type")}
        widgets = {"date_ouverture": DateInput(), "date_cloture": DateInput()}

    def __init__(self, *args, peut_fixer_capacite=True, **kwargs):
        super().__init__(*args, **kwargs)
        if not peut_fixer_capacite:
            self.fields["capacite_max_sujet"].disabled = True
            self.fields["capacite_max_sujet"].help_text = _("Fixée par le vice-doyen chargé de la pédagogie.")
        if self.instance.pk:
            self.fields["type"].disabled = True  # the topics and binômes en dépendent
        libeller_listes(self)
