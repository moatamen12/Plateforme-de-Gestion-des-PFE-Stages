"""Écriture dans le journal d'audit."""

from django.utils.translation import gettext_lazy as _

from .models import JournalAudit

# Libellés affichés à l'écran ; le code reste stocké tel quel dans le journal.
LIBELLES_ACTIONS = {
    "CONNEXION": _("Connexion"),
    "DECONNEXION": _("Déconnexion"),
    "ECHEC_CONNEXION": _("Échec de connexion"),
    "COMPTE_CREE": _("Compte créé"),
    "COMPTE_MODIFIE": _("Compte modifié"),
    "COMPTE_ACTIVE": _("Compte réactivé"),
    "COMPTE_DESACTIVE": _("Compte désactivé"),
    "LIEN_ACTIVATION_ENVOYE": _("Lien de mot de passe envoyé"),
    "ROLE_ATTRIBUE": _("Rôle attribué"),
    "ROLE_RETIRE": _("Rôle retiré"),
    "PERMISSIONS_MODIFIEES": _("Permissions modifiées"),
    "PARAMETRE_MODIFIE": _("Paramètre modifié"),
    "IMPORT_CSV": _("Import CSV"),
    "REFERENTIEL_MODIFIE": _("Référentiel modifié"),
}


def journaliser(utilisateur, action, cible="", details=""):
    """
    journaliser(request.user, "COMPTE_CREE", cible=str(compte), details="type=ETUDIANT")
    `utilisateur` peut être None (action système ou anonyme).
    """
    if utilisateur is not None and not getattr(utilisateur, "is_authenticated", False):
        utilisateur = None
    return JournalAudit.objects.create(
        utilisateur=utilisateur, action=action, cible=str(cible)[:150], details=details
    )
