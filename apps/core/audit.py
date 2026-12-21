"""Écriture dans le journal d'audit."""

from .models import JournalAudit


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
