"""Couche service of accounts : creation, role of database, activation, import CSV."""

import csv
import io
import secrets
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.utils.translation import gettext as _

from apps.core.audit import journaliser

from .models import (
    AttributionRole,
    Enseignant,
    Etudiant,
    PorteeRole,
    Role,
    TypeRole,
    TypeUtilisateur,
    Utilisateur,
)

# --- role of database -----------------------------------------------------------


def attribuer_role_de_base(user):
    """Donne the role correspondant at type of Account, s'il not l'has not already."""
    profil = user.profil
    if user.type_utilisateur == TypeUtilisateur.ETUDIANT:
        role, portee = TypeRole.ETUDIANT, {"portee": PorteeRole.FILIERE, "filiere": profil.filiere}
    elif user.type_utilisateur == TypeUtilisateur.ENSEIGNANT:
        role, portee = TypeRole.ENSEIGNANT, {"portee": PorteeRole.DEPARTEMENT, "departement": profil.departement}
    elif user.type_utilisateur == TypeUtilisateur.CONTACT_ENTREPRISE:
        role, portee = TypeRole.ENTREPRISE, {"portee": PorteeRole.FACULTE}
    elif user.type_utilisateur == TypeUtilisateur.REPRESENTANT_INCUBATEUR:
        role, portee = TypeRole.RESPONSABLE_INCUBATEUR, {"portee": PorteeRole.FACULTE}
    else:
        return None  # agents : role attribué à the main selon leur function
    role = Role.objects.get(code=role)
    attribution = AttributionRole.objects.filter(
        utilisateur=user, role=role, date_fin__isnull=True
    ).first()
    if attribution is None:
        return AttributionRole.objects.create(utilisateur=user, role=role, **portee)
    # the role of database suit the profil (ex. student changé of program).
    voulu = {"departement": None, "filiere": None, **portee}
    if any(getattr(attribution, k) != v for k, v in voulu.items()):
        for k, v in voulu.items():
            setattr(attribution, k, v)
        attribution.save()
    return attribution


# --- Activation -------------------------------------------------------------


def preparer_compte_sans_mot_de_passe(user):
    """Mot of passe aléatoire inconnu of all : l'user choisit the sien via the lien."""
    user.set_password(secrets.token_urlsafe(32))


def envoyer_lien_activation(user, request):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    lien = request.build_absolute_uri(reverse("password_reset_confirm", args=[uid, token]))
    contexte = {"user": user, "lien": lien, "plateforme": settings.PLATEFORME_NOM}
    send_mail(
        subject=f"[{settings.PLATEFORME_NOM}] Activation de votre compte",
        message=render_to_string("accounts/email_activation.txt", contexte),
        from_email=None,
        recipient_list=[user.email],
    )


# --- Import CSV -------------------------------------------------------------

COLONNES = {
    "etudiants": ["matricule", "nom_complet", "email", "filiere", "moyenne", "rang"],
    "enseignants": ["matricule", "nom_complet", "email", "departement", "grade", "charge_max"],
}
OBLIGATOIRES = {"matricule", "nom_complet", "email"}


@dataclass
class ResultatImport:
    crees: list = field(default_factory=list)
    mis_a_jour: list = field(default_factory=list)
    erreurs: list = field(default_factory=list)  # (number of line, message)

    @property
    def ok(self):
        return not self.erreurs


def _lire_csv(fichier):
    brut = fichier.read()
    for encodage in ("utf-8-sig", "cp1252"):
        try:
            texte = brut.decode(encodage)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValidationError(_("Encodage du fichier non reconnu (utilisez UTF-8)."))
    try:
        dialecte = csv.Sniffer().sniff(texte.splitlines()[0] if texte else "", delimiters=",;\t")
    except csv.Error:
        dialecte = csv.excel
    lecteur = csv.DictReader(io.StringIO(texte), dialect=dialecte)
    if lecteur.fieldnames is None:
        raise ValidationError(_("Le fichier est vide."))
    lecteur.fieldnames = [c.strip().lower() for c in lecteur.fieldnames]
    return lecteur


def _decimal(valeur, minimum, maximum, nom):
    if valeur in ("", None):
        return None
    try:
        d = Decimal(valeur.replace(",", "."))
    except InvalidOperation:
        raise ValueError(_("%(nom)s invalide : « %(valeur)s »") % {"nom": nom, "valeur": valeur})
    if not minimum <= d <= maximum:
        raise ValueError(_("%(nom)s hors limites (%(minimum)s–%(maximum)s) : %(valeur)s") % {"nom": nom, "minimum": minimum, "maximum": maximum, "valeur": valeur})
    return d


def _entier(valeur, nom):
    if valeur in ("", None):
        return None
    if not valeur.isdigit():
        raise ValueError(_("%(nom)s invalide : « %(valeur)s »") % {"nom": nom, "valeur": valeur})
    return int(valeur)


def _rattache_a(profil, filieres, departements):
    """Le compte existant est-il dans la portée ? Sinon, l'import permettrait de le reprendre par son matricule."""
    if isinstance(profil, Etudiant):
        return profil.filiere_id in {f.pk for f in filieres}
    return profil.departement_id in {d.pk for d in departements}


def importer_csv(fichier, type_import, acteur, filieres_autorisees, departements_autorises):
    """
    valid all the lines d'abord ; n'importe rien s'il y has the moindre error.
    puts à day a Account existant (same matricule) of same type, otherwise the crée.
    Retourne a ResultatImport ; the new accounts are in resultat.crees.
    """
    resultat = ResultatImport()
    try:
        lecteur = _lire_csv(fichier)
    except ValidationError as e:
        resultat.erreurs.append((0, e.messages[0]))
        return resultat

    manquantes = set(COLONNES[type_import]) - set(lecteur.fieldnames)
    if manquantes:
        resultat.erreurs.append((1, _("Colonnes manquantes : %(liste)s") % {"liste": ', '.join(sorted(manquantes))}))
        return resultat

    filieres = {f.code.upper(): f for f in filieres_autorisees}
    departements = {d.code.upper(): d for d in departements_autorises}
    modele = Etudiant if type_import == "etudiants" else Enseignant
    lignes, vus = [], set()

    for num, ligne in enumerate(lecteur, start=2):
        ligne = {k: (v or "").strip() for k, v in ligne.items() if k}
        if not any(ligne.values()):
            continue
        try:
            for col in OBLIGATOIRES:
                if not ligne[col]:
                    raise ValueError(_("« %(col)s » est obligatoire") % {"col": col})
            email = ligne["email"].lower()
            validate_email(email)
            if ligne["matricule"] in vus or email in vus:
                raise ValueError(_("matricule ou email en double dans le fichier"))
            vus.update({ligne["matricule"], email})

            existant = Utilisateur.objects.filter(matricule=ligne["matricule"]).first()
            if existant and existant.type_utilisateur != modele.TYPE:
                raise ValueError(_("le matricule %(valeur)s appartient à un autre type de compte") % {"valeur": ligne['matricule']})
            if existant and not _rattache_a(existant.profil, filieres.values(), departements.values()):
                raise ValueError(_("le matricule %(valeur)s appartient à un compte hors de votre portée") % {"valeur": ligne['matricule']})
            autre = Utilisateur.objects.filter(email=email).exclude(pk=getattr(existant, "pk", None))
            if autre.exists():
                raise ValueError(_("l'email %(email)s est déjà utilisé") % {"email": email})

            valeurs = {"nom_complet": ligne["nom_complet"], "email": email}
            if modele is Etudiant:
                filiere = filieres.get(ligne["filiere"].upper())
                if filiere is None:
                    raise ValueError(_("filière inconnue ou hors de votre portée : « %(valeur)s »") % {"valeur": ligne['filiere']})
                valeurs.update(
                    filiere=filiere,
                    moyenne=_decimal(ligne["moyenne"], 0, 20, "moyenne"),
                    rang=_entier(ligne["rang"], "rang"),
                )
            else:
                departement = departements.get(ligne["departement"].upper())
                if departement is None:
                    raise ValueError(
                        _("département inconnu ou hors de votre portée : « %(valeur)s »") % {"valeur": ligne['departement']}
                    )
                valeurs.update(departement=departement, grade=ligne["grade"])
                charge = _entier(ligne["charge_max"], "charge_max")
                if charge is not None:
                    valeurs["charge_max"] = charge
            lignes.append((ligne["matricule"], valeurs))
        except (ValueError, ValidationError) as e:
            message = e.messages[0] if isinstance(e, ValidationError) else str(e)
            resultat.erreurs.append((num, message))

    if resultat.erreurs:
        return resultat
    if not lignes:
        resultat.erreurs.append((0, _("Aucune ligne à importer.")))
        return resultat

    with transaction.atomic():
        for matricule, valeurs in lignes:
            compte = modele.objects.filter(matricule=matricule).first()
            if compte:
                for k, v in valeurs.items():
                    setattr(compte, k, v)
                compte.save()
                attribuer_role_de_base(compte)
                resultat.mis_a_jour.append(compte)
            else:
                compte = modele(matricule=matricule, **valeurs)
                preparer_compte_sans_mot_de_passe(compte)
                compte.save()
                attribuer_role_de_base(compte)
                resultat.crees.append(compte)
        journaliser(
            acteur, "IMPORT_CSV", cible=type_import,
            details=f"{len(resultat.crees)} créés, {len(resultat.mis_a_jour)} mis à jour",
        )
    return resultat

