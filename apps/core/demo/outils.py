"""Outils of scénarios of démonstration : horloge, accounts and documents."""

import datetime
import hashlib
from contextlib import contextmanager
from functools import lru_cache
from io import BytesIO

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.core.files.base import ContentFile
from django.utils import timezone
from django.utils.html import escape

from apps.core.models import Document, ParametrePlateforme

MOT_DE_PASSE = "demo1234"
DOMAINE = "pfe.local"
ANNEE = "2026-2027"
ANNEE_PASSEE = "2025-2026"


# --- Dates -----------------------------------------------------------------------------------------------------------

def jour(decalage=0):
    """date réelle décalée : day(-3) = il y has trois days."""
    maintenant = datetime.datetime.now(timezone.get_default_timezone())  # l'time réelle, same sous horloge()
    return maintenant.date() + datetime.timedelta(days=decalage)


@contextmanager
def horloge(date, heure=9, minute=0):
    """
    Joue the bloc as if l'on était à this date : all this which lit l'time by django.utils.timezone
    (dates by default, contrôles of services, log d'audit) voit this date. L'horloge avance d'a
    seconde à each lecture, for garder l'ordre of actions.
    """
    depart = datetime.datetime.combine(date, datetime.time(heure, minute), tzinfo=timezone.get_default_timezone())
    lectures = iter(range(24 * 3600))

    class Horloge(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            instant = depart + datetime.timedelta(seconds=next(lectures))
            return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)

    precedente, timezone.datetime = timezone.datetime, Horloge
    try:
        yield
    finally:
        timezone.datetime = precedente


@contextmanager
def parametres(**valeurs):
    """values of parameters the time d'a scénario ; celles of the platform are ensuite rétablies."""
    avant = {p.pk: p.valeur for p in ParametrePlateforme.objects.filter(pk__in=valeurs)}
    for cle, valeur in valeurs.items():
        ParametrePlateforme.objects.update_or_create(cle=cle, defaults={"valeur": valeur})
    yield  # a exception annule the transaction of scénario, therefore aussi these values
    for cle in valeurs:
        if cle in avant:
            ParametrePlateforme.objects.filter(pk=cle).update(valeur=avant[cle])
        else:
            ParametrePlateforme.objects.filter(pk=cle).delete()


@contextmanager
def sans_emails():
    """the notifications are created, but none email not part vers the accounts fictifs."""
    precedent, settings.EMAIL_BACKEND = settings.EMAIL_BACKEND, "django.core.mail.backends.dummy.EmailBackend"
    try:
        yield
    finally:
        settings.EMAIL_BACKEND = precedent


# --- accounts ---------------------------------------------------------------------------------------------------------

def existe(local):
    from apps.accounts.models import Utilisateur

    return Utilisateur.objects.filter(email=f"{local}@{DOMAINE}").exists()


def u(local):
    """Profil (Etudiant, teacher…) d'a Account of démonstration."""
    from apps.accounts.models import Utilisateur

    return Utilisateur.objects.get(email=f"{local}@{DOMAINE}").profil


@lru_cache(maxsize=1)
def empreinte_mot_de_passe():
    """a seule empreinte for all the accounts : the calculate 50 fois prendrait près d'a minute."""
    return make_password(MOT_DE_PASSE)


def compte(modele, local, nom, roles=(), **champs):
    """Crée the Account s'il n'existe not, with its role of database and `roles` : [(code, portée, department or program)]."""
    from apps.accounts.models import AttributionRole, PorteeRole, Role
    from apps.accounts.services import attribuer_role_de_base
    from apps.core.audit import journaliser

    if existe(local):
        return u(local)
    user = modele(email=f"{local}@{DOMAINE}", nom_complet=nom, password=empreinte_mot_de_passe(), **champs)
    user.save()
    attribuer_role_de_base(user)
    journaliser(u("admin"), "COMPTE_CREE", user.email, f"type={user.type_utilisateur}")
    for code, portee, cible in roles:
        AttributionRole.objects.create(
            utilisateur=user, role=Role.objects.get(code=code), portee=portee,
            departement=cible if portee == PorteeRole.DEPARTEMENT else None,
            filiere=cible if portee == PorteeRole.FILIERE else None)
    return user


def classer_promotion(filiere):
    """Rang of ranking d'after the moyennes ; the diplômés of l'an last (old…) gardent the leur."""
    from apps.accounts.models import Etudiant

    promotion = Etudiant.objects.filter(filiere=filiere).exclude(email__startswith="ancien")
    for rang, etudiant in enumerate(promotion.order_by("-moyenne", "pk"), 1):
        if etudiant.rang != rang:
            etudiant.rang = rang
            etudiant.save(update_fields=["rang"])


# --- documents -------------------------------------------------------------------------------------------------------

def _enregistrer(octets, nom, type_mime, auteur):
    return Document.objects.create(fichier=ContentFile(octets, name=nom), nom=nom, type_mime=type_mime,
                                   taille=len(octets), empreinte=hashlib.sha256(octets).hexdigest(), depose_par=auteur)


def document(nom, titre, paragraphes, auteur=None):
    """Petit PDF of démonstration (report, scan, pièce) enregistré as document."""
    from xhtml2pdf import pisa

    html = (f"<html><body style='font-family:Helvetica;font-size:11pt'><h1>{escape(titre)}</h1>"
            + "".join(f"<p>{escape(p)}</p>" for p in paragraphes) + "</body></html>")
    tampon = BytesIO()
    pisa.CreatePDF(html, dest=tampon, encoding="utf-8")
    return _enregistrer(tampon.getvalue(), nom, "application/pdf", auteur)


def archive_code(nom, auteur=None):
    """Petite archive .zip for the deliverables « code source »."""
    import zipfile

    tampon = BytesIO()
    with zipfile.ZipFile(tampon, "w") as z:
        z.writestr("README.md", "# Projet de démonstration\n\nArchive créée par la commande seed_demo.\n")
    return _enregistrer(tampon.getvalue(), nom, "application/zip", auteur)


# --- Raccourcis communs to the scénarios --------------------------------------------------------------------------------

def binome(campagne, *membres):
    """Binôme formé by invitation acceptée (or student seul)."""
    from apps.pfe import services

    b = services.creer_binome(membres[0], campagne)
    if len(membres) > 1:
        services.repondre_invitation(services.inviter(b, membres[0], membres[1]), membres[1], True)
    return b


def sujet(campagne, filiere, enseignant, titre, description, technologies, capacite=1, valide_par=None):
    """topic proposé by l'teacher, and publié if `valide_par` is donné."""
    from apps.pfe import services
    from apps.pfe.models import SujetPFE

    s = services.soumettre_sujet(SujetPFE(titre=titre, description=description, technologies=technologies,
                                          capacite_max=capacite, filiere=filiere, campagne=campagne), enseignant)
    return services.changer_statut_sujet(s, "publier", valide_par) if valide_par else s
