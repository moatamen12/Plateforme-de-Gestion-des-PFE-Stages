"""Procès-verbal de soutenance en PDF (sous-classe de GenerateurDocument, patron Méthode de gabarit)."""

from apps.core.generateurs import GenerateurDocument


class GenerateurPV(GenerateurDocument):
    modele = "soutenances/pdf/pv.html"
    prefixe_fichier = "proces-verbal"

    def remplir(self, pv):
        s = pv.soutenance
        evaluations = list(s.evaluations.filter(validee=True).select_related("evaluateur__utilisateur"))
        return {
            "pv": pv, "s": s, "d": s.dossier, "jury": s.jury.membres(), "bp": s.evaluation_bp_bmc_ou_none(),
            "evaluations": [(e, e.calculer_note_finale()) for e in evaluations],
            "resultats": s.resultats.select_related("etudiant"),
            "signatures": list(pv.document.signatures.select_related("signataire")) if pv.document_id else [],
        }

    def nom_fichier(self, pv):
        return f"pv-{pv.reference.replace('/', '-')}.pdf"
