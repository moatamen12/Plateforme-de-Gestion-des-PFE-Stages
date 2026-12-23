"""
FacadeIA : seul point d'Input of modules d'IA for the reste of the platform.

the others applications not connaissent ni the strategies, ni the model of langage,
ni the search by similarity.
"""

from django.core.cache import cache
from django.utils.translation import gettext as _

from apps.core.models import ParametrePlateforme

from .domaine import EntreeIA
from .fournisseurs import ProxyModeleIA
from .models import EntreeBaseConnaissances, FonctionIA
from .strategies import (
    StrategieChatbot,
    StrategieClassementPertinence,
    StrategieDetectionDoublons,
    StrategiePredictionRetard,
    StrategieResumeDocument,
)


def _texte_sujet(titre, description="", technologies=""):
    # the titre Account double : c'is lui which distingue the mieux deux topics.
    return f"{titre} {titre} {description} {technologies} {technologies}"


class FacadeIA:
    DUREE_CACHE_RESUME = 30 * 24 * 3600

    # --- assistant ----------------------------------------------------------------

    def repondre_question(self, question, utilisateur, historique=()):
        from .outils import outils_pour

        strategie = StrategieChatbot(
            llm=ProxyModeleIA(utilisateur, FonctionIA.CHATBOT),
            base_connaissances=EntreeBaseConnaissances.objects.filter(active=True),
            outils=outils_pour(utilisateur),
        )
        return strategie.executer(EntreeIA("question", question, {
            "utilisateur": utilisateur, "historique": list(historique)}))

    # --- documents ------------------------------------------------------------------

    def resumer_document(self, document, utilisateur=None):
        externe = ParametrePlateforme.lire("ia_documents_externes", "0").strip() == "1"
        cle = f"ia:resume:{document.empreinte}:{'externe' if externe else 'local'}"
        resultat = cache.get(cle)
        if resultat is None:
            llm = ProxyModeleIA(utilisateur, FonctionIA.RESUME) if externe else None
            resultat = StrategieResumeDocument(llm).executer(
                EntreeIA("document", document, {"noms": self._noms_lies(document)}))
            # a summary local rendu à the place of Gemini (panne passagère) n'is not retenu.
            if resultat.est_fiable() and (not externe or resultat.modele != "local"):
                cache.set(cle, resultat, self.DUREE_CACHE_RESUME)
        return resultat

    @staticmethod
    def _noms_lies(document):
        """names à masquer before a sending : the déposant, and l'équipe of project s'il s'agit d'a deliverable."""
        from apps.suivi.models import VersionLivrable

        noms = {document.depose_par.get_full_name()} if document.depose_par else set()
        version = VersionLivrable.objects.filter(document=document).select_related("livrable__dossier").first()
        if version:
            noms |= {p.nom_complet for p in version.livrable.dossier.participants()}
        return noms

    # --- topics and applications --------------------------------------------------------

    def _detecteur(self):
        """Détecteur prêt à comparer, on all the topics no refusés and the mémoires archivés."""
        from apps.pfe.models import StatutSujet, SujetPFE
        from apps.suivi.models import ArchiveRapport

        documents, archives = [], {}
        for a in ArchiveRapport.objects.filter(conforme=True).select_related("dossier__affectation"):
            archives[a.dossier.affectation.sujet_id] = a
        sujets = SujetPFE.objects.exclude(statut=StatutSujet.ARCHIVE).select_related("filiere")
        for s in sujets:
            archive = archives.get(s.pk)
            texte = _texte_sujet(s.titre, s.description, s.technologies)
            documents.append({
                "cle": s.pk, "titre": s.titre,
                "texte": f"{texte} {archive.resume} {archive.mots_cles}" if archive else texte,
                "origine": _("Mémoire archivé") if archive else _("Sujet existant"),
                "precision": f"{s.filiere.code}, {s.annee_universitaire}",
            })
        return StrategieDetectionDoublons(ParametrePlateforme.lire_decimal("ia_seuil_similarite", "0.35"), documents)

    def detecter_doublons(self, titre, description="", technologies="", ignorer=None):
        return self._detecteur().executer(EntreeIA(
            "sujet", _texte_sujet(titre, description, technologies), {"ignorer": [ignorer] if ignorer else []}))

    def doublons_de(self, sujets):
        """{pk of topic: ResultatIA} for a list of topics, with a seul calculation of l'index."""
        detecteur = self._detecteur()
        return {s.pk: detecteur.executer(EntreeIA("sujet", _texte_sujet(s.titre, s.description, s.technologies),
                                                  {"ignorer": [s.pk]})) for s in sujets}

    def classer_candidatures(self, candidatures, enseignant):
        """[(application, ResultatIA)], of the more pertinente à the less pertinente."""
        from apps.pfe.models import SujetPFE, TypeCandidature

        textes = [_texte_sujet(s.titre, s.description, s.technologies)
                  for s in SujetPFE.objects.filter(enseignant=enseignant, origine="ENSEIGNANT")]
        strategie = StrategieClassementPertinence(textes)
        classees = []
        for c in candidatures:
            idee = c.candidaturestartup if c.type_candidature == TypeCandidature.IDEE_STARTUP else None
            texte = (_texte_sujet(idee.titre_idee, f"{idee.description} {idee.objectifs}", idee.technologies) if idee
                     else c.motivation)
            classees.append((c, strategie.executer(EntreeIA("candidature", c, {"idee": idee, "texte": texte}))))
        return sorted(classees, key=lambda couple: (-couple[1].score, couple[0].date_depot))

    # --- projects -------------------------------------------------------------------------

    def predire_retard(self, dossier):
        seuil = ParametrePlateforme.lire_decimal("ia_seuil_retard", "0.6")
        return StrategiePredictionRetard(seuil).executer(EntreeIA("dossier", dossier))
