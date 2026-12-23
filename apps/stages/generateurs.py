"""Gabarits PDF of documents of internship (sous-classes of GenerateurDocument)."""

from apps.core.generateurs import GenerateurDocument


def _signatures(document):
    """Signatures of document, rangées by signataire attendu : vice-doyen, doyen, company."""
    from .services import QUALITE_DOYEN, QUALITE_VICE_DOYEN

    signatures = list(document.signatures.select_related("signataire")) if document is not None else []
    rang = {"sig_vice_doyen": None, "sig_doyen": None, "sig_entreprise": None}
    for s in signatures:
        cle = {QUALITE_VICE_DOYEN: "sig_vice_doyen", QUALITE_DOYEN: "sig_doyen"}.get(s.qualite, "sig_entreprise")
        rang[cle] = rang[cle] or s
    return {"signatures": signatures, **rang}


class GenerateurConvention(GenerateurDocument):
    modele = "stages/pdf/convention.html"
    prefixe_fichier = "convention"

    def remplir(self, convention):
        demande = convention.demande
        return {
            "convention": convention, "demande": demande, "etudiant": demande.etudiant,
            "entreprise": demande.entreprise, "encadrant": demande.encadrant,
            **_signatures(convention.document if convention.pk and convention.document_id else None),
        }

    def nom_fichier(self, convention):
        return f"convention-{convention.reference.replace('/', '-')}.pdf"


class GenerateurAttestation(GenerateurDocument):
    modele = "stages/pdf/attestation.html"
    prefixe_fichier = "attestation"

    def remplir(self, attestation):
        demande = attestation.demande
        return {
            "attestation": attestation, "demande": demande, "etudiant": demande.etudiant,
            "entreprise": demande.entreprise, "evaluation": demande.get_evaluation(),
            **_signatures(attestation.document if attestation.pk and attestation.document_id else None),
        }

    def nom_fichier(self, attestation):
        return f"attestation-{attestation.reference.replace('/', '-')}.pdf"
