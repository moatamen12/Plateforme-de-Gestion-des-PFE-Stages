"""Dépôt and service sécurisé of documents."""

import hashlib
import mimetypes
from pathlib import Path

from django.core.exceptions import ValidationError
from django.http import FileResponse
from django.utils.translation import gettext as _

from .models import Document, ParametrePlateforme

EXTENSIONS_AUTORISEES = {".pdf", ".docx", ".doc", ".pptx", ".ppt", ".xlsx", ".odt", ".odp", ".png", ".jpg", ".jpeg"}


def taille_max_octets():
    try:
        return int(ParametrePlateforme.lire("taille_max_fichier_mo", "20")) * 1024 * 1024
    except ValueError:
        return 20 * 1024 * 1024


def valider_fichier(fichier):
    """Lève ValidationError if l'extension or the taille n'is not acceptée."""
    extension = Path(fichier.name).suffix.lower()
    if extension not in EXTENSIONS_AUTORISEES:
        raise ValidationError(
            _("Format non accepté (%(ext)s). Formats autorisés : PDF, Word, PowerPoint, Excel, images."),
            params={"ext": extension or _("sans extension")},
        )
    maximum = taille_max_octets()
    if fichier.size > maximum:
        raise ValidationError(_("Fichier trop volumineux (%(max)s Mo maximum)."), params={"max": maximum // (1024 * 1024)})


def enregistrer_document(fichier, utilisateur):
    valider_fichier(fichier)
    empreinte = hashlib.sha256()
    for morceau in fichier.chunks():
        empreinte.update(morceau)
    fichier.seek(0)
    type_mime = getattr(fichier, "content_type", "") or mimetypes.guess_type(fichier.name)[0] or "application/octet-stream"
    return Document.objects.create(
        fichier=fichier, nom=Path(fichier.name).name[:255], type_mime=type_mime[:100],
        taille=fichier.size, empreinte=empreinte.hexdigest(),
        depose_par=utilisateur if getattr(utilisateur, "is_authenticated", False) else None,
    )


def reponse_document(document):
    """Téléchargement with the name d'origine. L'appelant must have vérifié the droits."""
    return FileResponse(document.fichier.open("rb"), as_attachment=True, filename=document.nom,
                        content_type=document.type_mime)
