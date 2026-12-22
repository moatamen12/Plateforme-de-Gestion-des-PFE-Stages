"""Outils des scénarios de démonstration : horloge, comptes et documents."""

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
    """Date réelle décalée : jour(-3) = il y a trois jours."""
    maintenant = datetime.datetime.now(timezone.get_default_timezone())  # l'heure réelle, même sous horloge()
    return maintenant.date() + datetime.timedelta(days=decalage)


@contextmanager
def horloge(date, heure=9, minute=0):
    """
    Joue le bloc comme si l'on était à cette date : tout ce qui lit l'heure par django.utils.timezone
    (dates par défaut, contrôles des services, journal d'audit) voit cette date. L'horloge avance d'une
    seconde à chaque lecture, pour garder l'ordre des actions.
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
    """Valeurs de paramètres le temps d'un scénario ; celles de la plateforme sont ensuite rétablies."""
    avant = {p.pk: p.valeur for p in ParametrePlateforme.objects.filter(pk__in=valeurs)}
    for cle, valeur in valeurs.items():
        ParametrePlateforme.objects.update_or_create(cle=cle, defaults={"valeur": valeur})
    yield  # une exception annule la transaction du scénario, donc aussi ces valeurs
    for cle in valeurs:
        if cle in avant:
            ParametrePlateforme.objects.filter(pk=cle).update(valeur=avant[cle])
        else:
            ParametrePlateforme.objects.filter(pk=cle).delete()


@contextmanager
def sans_emails():
    """Les notifications sont créées, mais aucun email ne part vers les comptes fictifs."""
    precedent, settings.EMAIL_BACKEND = settings.EMAIL_BACKEND, "django.core.mail.backends.dummy.EmailBackend"
    try:
        yield
    finally:
        settings.EMAIL_BACKEND = precedent


# --- Comptes ---------------------------------------------------------------------------------------------------------

def existe(local):
    from apps.accounts.models import Utilisateur

    return Utilisateur.objects.filter(email=f"{local}@{DOMAINE}").exists()


def u(local):
    """Profil (Etudiant, Enseignant…) d'un compte de démonstration."""
    from apps.accounts.models import Utilisateur

    return Utilisateur.objects.get(email=f"{local}@{DOMAINE}").profil


@lru_cache(maxsize=1)
def empreinte_mot_de_passe():
    """Une seule empreinte pour tous les comptes : la calculer 50 fois prendrait près d'une minute."""
    return make_password(MOT_DE_PASSE)


def compte(modele, local, nom, roles=(), **champs):
    """Crée le compte s'il n'existe pas, avec son rôle de base et `roles` : [(code, portée, département ou filière)]."""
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
    """Rang de classement d'après les moyennes ; les diplômés de l'an dernier (ancien…) gardent le leur."""
    from apps.accounts.models import Etudiant

    promotion = Etudiant.objects.filter(filiere=filiere).exclude(email__startswith="ancien")
    for rang, etudiant in enumerate(promotion.order_by("-moyenne", "pk"), 1):
        if etudiant.rang != rang:
            etudiant.rang = rang
            etudiant.save(update_fields=["rang"])


# --- Documents -------------------------------------------------------------------------------------------------------

def _enregistrer(octets, nom, type_mime, auteur):
    return Document.objects.create(fichier=ContentFile(octets, name=nom), nom=nom, type_mime=type_mime,
                                   taille=len(octets), empreinte=hashlib.sha256(octets).hexdigest(), depose_par=auteur)


def document(nom, titre, paragraphes, auteur=None):
    """Petit PDF de démonstration (rapport, scan, pièce) enregistré comme Document."""
    from xhtml2pdf import pisa

    html = (f"<html><body style='font-family:Helvetica;font-size:11pt'><h1>{escape(titre)}</h1>"
            + "".join(f"<p>{escape(p)}</p>" for p in paragraphes) + "</body></html>")
    tampon = BytesIO()
    pisa.CreatePDF(html, dest=tampon, encoding="utf-8")
    return _enregistrer(tampon.getvalue(), nom, "application/pdf", auteur)


def archive_code(nom, auteur=None):
    """Petite archive .zip pour les livrables « code source »."""
    import zipfile

    tampon = BytesIO()
    with zipfile.ZipFile(tampon, "w") as z:
        z.writestr("README.md", "# Projet de démonstration\n\nArchive créée par la commande seed_demo.\n")
    return _enregistrer(tampon.getvalue(), nom, "application/zip", auteur)


# --- Raccourcis communs aux scénarios --------------------------------------------------------------------------------

def binome(campagne, *membres):
    """Binôme formé par invitation acceptée (ou étudiant seul)."""
    from apps.pfe import services

    b = services.creer_binome(membres[0], campagne)
    if len(membres) > 1:
        services.repondre_invitation(services.inviter(b, membres[0], membres[1]), membres[1], True)
    return b


def sujet(campagne, filiere, enseignant, titre, description, technologies, capacite=1, valide_par=None):
    """Sujet proposé par l'enseignant, et publié si `valide_par` est donné."""
    from apps.pfe import services
    from apps.pfe.models import SujetPFE

    s = services.soumettre_sujet(SujetPFE(titre=titre, description=description, technologies=technologies,
                                          capacite_max=capacite, filiere=filiere, campagne=campagne), enseignant)
    return services.changer_statut_sujet(s, "publier", valide_par) if valide_par else s
