"""
Patron status of diagramme of classes : EtatConvention ← ConventionEnAttente,
ConventionValidee, ConventionSignee (+ ConventionResiliee).

each status décide of actions permises ; a action interdite lève
TransitionInterdite. Remplace the trigger trg_convention_etat of schéma SQL :

    EN_ATTENTE ──validate()──▶ VALIDEE ──signer()──▶ SIGNEE
         └──────────── resilier() (while that the internship n'is not clôturé) ──▶ RESILIEE

L'object status modifie the convention en mémoire ; the service l'saves,
journalise and notifie (unité of travail).
"""

from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .models import EtatConvention as Code


class TransitionInterdite(ValidationError):
    pass


class EtatConvention:
    code = None
    libelle = ""
    actions = ()

    def _refuser(self, action):
        raise TransitionInterdite(_("Action « %(action)s » impossible : la convention est « %(libelle)s ».") % {"action": action, "libelle": self.libelle})

    def valider(self, convention, acteur):
        self._refuser(_("signer pour la faculté"))

    def signer(self, convention, acteur, document_signe=None):
        self._refuser(_("signer pour l'entreprise"))

    def resilier(self, convention, acteur, motif):
        self._refuser("résilier")

    @staticmethod
    def _resilier(convention, motif):
        motif = (motif or "").strip()
        if not motif:
            raise ValidationError(_("Indiquez le motif de la résiliation."))
        convention.etat = Code.RESILIEE
        convention.date_resiliation = timezone.now()
        convention.motif_resiliation = motif[:500]


class ConventionEnAttente(EtatConvention):
    code = Code.EN_ATTENTE
    libelle = _("en attente de signature de la faculté")
    actions = ("valider", "resilier")

    def valider(self, convention, acteur):
        convention.etat = Code.VALIDEE
        convention.date_validation = timezone.now()
        convention.valide_par = acteur

    def resilier(self, convention, acteur, motif):
        self._resilier(convention, motif)


class ConventionValidee(EtatConvention):
    code = Code.VALIDEE
    libelle = _("signée par la faculté")
    actions = ("signer", "resilier")

    def signer(self, convention, acteur, document_signe=None):
        convention.etat = Code.SIGNEE
        convention.date_signature = timezone.now()
        convention.signee_par = acteur
        if document_signe is not None:
            convention.document_signe = document_signe

    def resilier(self, convention, acteur, motif):
        self._resilier(convention, motif)


class ConventionSignee(EtatConvention):
    code = Code.SIGNEE
    libelle = _("signée par les deux parties")
    actions = ("resilier",)

    def resilier(self, convention, acteur, motif):
        if convention.demande.get_attestation() is not None:
            raise TransitionInterdite(_("Le stage est attesté : la convention ne peut plus être résiliée."))
        self._resilier(convention, motif)


class ConventionResiliee(EtatConvention):
    code = Code.RESILIEE
    libelle = "résiliée"
    actions = ()


_ETATS = {e.code: e() for e in (ConventionEnAttente, ConventionValidee, ConventionSignee, ConventionResiliee)}


def etat_de(convention):
    return _ETATS[convention.etat]
