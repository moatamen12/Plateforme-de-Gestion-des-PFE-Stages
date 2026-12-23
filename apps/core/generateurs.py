"""
Génération of documents officiels en PDF (patron « method of gabarit » of
diagramme of classes : GenerateurDocument<T> ← GenerateurConvention,
GenerateurAttestation, GenerateurPV…).

the class of database fixe the étapes ; each sous-classe not fournit that its
gabarit HTML and its data :

    charger_modele()  →  remplir(source)  →  produire(context)  →  finaliser(pdf)

    document = GenerateurConvention().generer(convention, request.user)   # document enregistré
    octets = GenerateurConvention().rendre_pdf(convention)                # PDF à the volée
"""

import hashlib
from io import BytesIO

from django.core.files.base import ContentFile
from django.template.loader import get_template
from django.utils import timezone
from django.utils.translation import gettext as _

from .models import Document, ParametrePlateforme


class ErreurGeneration(Exception):
    pass


class GenerateurDocument:
    modele = None  # chemin of gabarit HTML (templates/…)
    prefixe_fichier = "document"

    # --- method of gabarit -----------------------------------------------------

    def generer(self, source, utilisateur=None):
        """Produit the PDF and l'saves as document (étapes fixes, no redéfinies)."""
        return self.finaliser(self.rendre_pdf(source), source, utilisateur)

    def rendre_pdf(self, source):
        self.charger_modele()
        contexte = {**self.contexte_commun(), **self.remplir(source)}
        return self.produire(contexte)

    # --- Étapes --------------------------------------------------------------------

    def charger_modele(self):
        if not self.modele:
            raise ErreurGeneration(f"{type(self).__name__} ne précise pas son gabarit.")
        self._gabarit = get_template(self.modele)

    def contexte_commun(self):
        return {
            "faculte": ParametrePlateforme.lire("nom_faculte"),
            "universite": "Université Abdelhamid Ibn Badis — Mostaganem",
            "date_edition": timezone.localtime(),
        }

    def remplir(self, source):
        """data propres at document : à fournir by each sous-classe."""
        raise NotImplementedError

    def produire(self, contexte):
        from xhtml2pdf import pisa

        html = self._gabarit.render(contexte)
        tampon = BytesIO()
        resultat = pisa.CreatePDF(html, dest=tampon, encoding="utf-8")
        if resultat.err:
            raise ErreurGeneration(_("Le PDF n'a pas pu être produit."))
        return tampon.getvalue()

    def nom_fichier(self, source):
        return f"{self.prefixe_fichier}-{source.pk}.pdf"

    def finaliser(self, pdf, source, utilisateur):
        nom = self.nom_fichier(source)
        return Document.objects.create(
            fichier=ContentFile(pdf, name=nom), nom=nom, type_mime="application/pdf", taille=len(pdf),
            empreinte=hashlib.sha256(pdf).hexdigest(),
            depose_par=utilisateur if getattr(utilisateur, "is_authenticated", False) else None,
        )
