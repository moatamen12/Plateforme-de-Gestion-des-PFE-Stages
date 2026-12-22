"""
Patron Constructeur du diagramme de classes : ConstructeurConvention.

Construit une convention pas à pas : à partir d'une demande acceptée, avec
le modèle de la faculté (PDF généré) ou la convention propre de l'entreprise
(document fourni — cas SONATRACH).

    convention = (ConstructeurConvention()
                  .avec_demande(demande)
                  .avec_modele(ModeleConvention.ENTREPRISE, document=fichier_sonatrach)
                  .construire(acteur))
"""

from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.translation import gettext as _

from .generateurs import GenerateurConvention
from .models import ConventionStage, ModeleConvention, StatutDemande


def prochaine_reference(prefixe, modele):
    """FSEI/ST/2026/0007 : numéro d'ordre dans l'année (la contrainte d'unicité protège des doublons)."""
    annee = timezone.localdate().year
    debut = f"{prefixe}/{annee}/"
    n = modele.objects.filter(reference__startswith=debut).count() + 1
    while modele.objects.filter(reference=f"{debut}{n:04d}").exists():
        n += 1
    return f"{debut}{n:04d}"


class ConstructeurConvention:
    def __init__(self):
        self._demande = None
        self._modele = ModeleConvention.STANDARD
        self._document = None

    def avec_demande(self, demande):
        self._demande = demande
        return self

    def avec_modele(self, modele, document=None):
        self._modele = modele
        self._document = document
        return self

    def construire(self, acteur):
        demande = self._demande
        if demande is None:
            raise ValidationError(_("Aucune demande de stage fournie."))
        if demande.statut != StatutDemande.VALIDEE:
            raise ValidationError(_("La convention s'établit pour une demande acceptée par l'entreprise."))
        if demande.get_convention() is not None:
            raise ValidationError(_("Cette demande a déjà une convention."))
        if self._modele == ModeleConvention.ENTREPRISE and self._document is None:
            raise ValidationError(_("Joignez la convention fournie par l'entreprise."))

        convention = ConventionStage(
            demande=demande, reference=prochaine_reference("FSEI/ST", ConventionStage), modele=self._modele,
            etablie_par=acteur if getattr(acteur, "is_authenticated", False) else None,
        )
        if self._modele == ModeleConvention.STANDARD:
            convention.document = GenerateurConvention().generer(convention, acteur)
        else:
            convention.document = self._document
        convention.save()
        return convention
