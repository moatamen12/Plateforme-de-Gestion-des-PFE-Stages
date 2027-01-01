"""
Outils of l'assistant : this qu'il can consulter for répondre.

each outil lit of data, n'en modifie none, and themselves limite à this that l'user
connecté voit already in its propres pages. the results can partir chez Google :
ils not contiennent ni name of personne, ni email, ni grade.

the same outil sert to the deux modes : Gemini the choisit and l'appelle, or the Response
locale the reconnaît grâce à its `examples`.
"""

from dataclasses import dataclass, field

from django.urls import NoReverseMatch, reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop

from apps.accounts.models import Enseignant, Etudiant
from apps.accounts.rbac import a_un_droit

from .texte import est_arabe, mots
from .vectorielle import AdaptateurBaseVectorielle

LIGNES_MAX = 8


@dataclass
class ResultatOutil:
    titre: str
    lignes: list = field(default_factory=list)
    vide: str = ""  # phrase affichée quand il n'y has rien
    lien: str = ""
    libelle_lien: str = ""

    def pour_modele(self):
        donnees = {"titre": self.titre, "elements": self.lignes[:LIGNES_MAX] or [self.vide]}
        if self.lien:
            donnees["page"] = {"libelle": self.libelle_lien, "adresse": self.lien}
        return donnees

    def en_texte(self):
        """put en forme of the Response locale (Markdown simple)."""
        corps = "\n".join(f"- {ligne}" for ligne in self.lignes[:LIGNES_MAX]) if self.lignes else self.vide
        texte = f"**{self.titre}**\n{corps}" if self.lignes else corps
        return f"{texte}\n\n[{self.libelle_lien}]({self.lien})" if self.lien else texte


def _tous(user):
    return True


@dataclass(frozen=True)
class Outil:
    nom: str
    libelle: str  # msgid affiché as source of the Response
    description: str  # lue by the model
    fonction: object
    exemples: tuple  # questions types, for the reconnaissance locale (français and arabe)
    parametre: str = ""  # description of parameter « search », if l'outil en accepte a
    disponible: object = _tous

    def declaration(self):
        """Déclaration of function at format of l'API Gemini."""
        declaration = {"name": self.nom, "description": self.description}
        if self.parametre:
            declaration["parameters"] = {
                "type": "OBJECT", "properties": {"recherche": {"type": "STRING", "description": self.parametre}},
            }
        return declaration

    def question_type(self, langue):
        """first question type in the langue demandée, proposée quand the question n'has not été comprise."""
        return next((e for e in self.exemples if est_arabe(e) == (langue == "ar")), self.exemples[0])

    def executer(self, user, recherche=""):
        return self.fonction(user, str(recherche or "")[:200]) if self.parametre else self.fonction(user)


def _date(d):
    return f"{d:%d/%m/%Y}"


def _reste(d):
    jours = (d - timezone.localdate()).days
    if jours < 0:
        return _("dépassée")
    return _("aujourd'hui") if jours == 0 else _("dans %(n)d j") % {"n": jours}


def _extrait(texte, longueur=140):
    texte = " ".join((texte or "").split())
    return texte if len(texte) <= longueur else texte[:longueur].rsplit(" ", 1)[0] + "…"


def _etudiant(user):
    return isinstance(user.profil, Etudiant)


def _enseignant(user):
    return isinstance(user.profil, Enseignant)


def _plus_proches(recherche, objets, texte_de):
    """Objets which correspondent à the search, of more proche at less proche ; all if elle is empty."""
    objets = list(objets)
    if not mots(recherche):
        return objets
    base = AdaptateurBaseVectorielle((i, texte_de(o)) for i, o in enumerate(objets))
    return [objets[i] for i, _score in base.rechercher_similaires(base.vectoriser(recherche), k=LIGNES_MAX)]


# --- for all ------------------------------------------------------------------------


def campagnes(user):
    from apps.pfe.models import CampagneAffectation

    etats = {"A_VENIR": _("à venir"), "OUVERTE": _("ouverte"), "CLOTUREE": _("clôturée")}
    toutes = list(CampagneAffectation.objects.order_by("-annee_universitaire", "type"))
    annee = toutes[0].annee_universitaire if toutes else ""
    lignes = [
        _("%(campagne)s : du %(debut)s au %(fin)s (%(etat)s)") % {
            "campagne": c, "debut": _date(c.date_ouverture), "fin": _date(c.date_cloture), "etat": etats[c.etat]}
        for c in toutes if c.annee_universitaire == annee
    ]
    return ResultatOutil(_("Campagnes de PFE"), lignes, _("Aucune campagne n'est encore créée."))


def taches_et_echeances(user):
    from apps.pfe.taches import taches_pour
    from apps.soutenances.taches import taches_soutenances
    from apps.stages.taches import taches_stages
    from apps.suivi.models import DossierProjet, StatutLivrable
    from apps.suivi.taches import taches_suivi

    lignes = [str(t["texte"]) for t in
              taches_pour(user) + taches_stages(user) + taches_suivi(user) + taches_soutenances(user)]
    if _etudiant(user):
        for dossier in DossierProjet.objects.de_etudiant(user.profil).actifs():
            a_deposer = dossier.livrables.filter(
                statut__in=[StatutLivrable.BROUILLON, StatutLivrable.A_CORRIGER], date_limite__isnull=False)
            lignes += [
                _("À déposer : %(livrable)s, avant le %(date)s (%(reste)s)") % {
                    "livrable": _(livrable.titre), "date": _date(livrable.date_limite),
                    "reste": _reste(livrable.date_limite)}
                for livrable in a_deposer.order_by("date_limite")[:5]
            ]
    return ResultatOutil(_("Ce que vous avez à faire"), lignes, _("Rien ne vous attend pour le moment."),
                         reverse("dashboard:accueil"), _("Tableau de bord"))


def bibliotheque(user, recherche=""):
    from apps.suivi.models import ArchiveRapport

    archives = _plus_proches(
        recherche, ArchiveRapport.objects.filter(conforme=True).select_related("dossier__affectation__sujet",
                                                                              "dossier__affectation__campagne"),
        lambda a: f"{a.dossier.titre} {a.dossier.titre} {a.mots_cles} {a.resume}")
    lignes = [f"{a.dossier.titre} ({a.dossier.affectation.campagne.annee_universitaire}) · {_extrait(a.resume)}"
              for a in archives]
    return ResultatOutil(_("Anciens mémoires"), lignes, _("Aucun mémoire archivé ne correspond à cette recherche."),
                         reverse("suivi:archives"), _("Bibliothèque des PFE"))


# --- students --------------------------------------------------------------------------


def parcours_pfe(user):
    """where en is l'student : binôme, vœux or applications, topic affecté."""
    from apps.pfe.models import Candidature, TypeCandidature, TypeSujet
    from apps.pfe.services import binome_annee
    from apps.pfe.views import annee_courante

    titre = _("Votre parcours PFE")
    binome = binome_annee(user.profil, annee_courante())
    if binome is None:
        return ResultatOutil(titre, [], _("Vous n'avez pas encore de groupe cette année."),
                             reverse("pfe:binome"), _("Mon groupe"))
    classique = binome.campagne.type == TypeSujet.CLASSIQUE
    lignes = [
        _("Parcours : %(parcours)s, campagne du %(debut)s au %(fin)s") % {
            "parcours": binome.campagne.get_type_display(), "debut": _date(binome.campagne.date_ouverture),
            "fin": _date(binome.campagne.date_cloture)},
        _("Étudiants dans le groupe : %(nombre)s (autorisés : %(intervalle)s)") % {
            "nombre": binome.membres.count(), "intervalle": binome.taille.intervalle},
    ]
    affectation = binome.affectation()
    if affectation:
        lignes.append(_("Sujet affecté : %(sujet)s") % {"sujet": affectation.sujet.titre})
        return ResultatOutil(titre, lignes, "", reverse("suivi:mon_projet"), _("Mon projet"))
    if classique:
        voeux = list(binome.voeux())
        lignes += [_("Vœu %(rang)d : %(sujet)s") % {"rang": v.rang, "sujet": v.sujet.titre} for v in voeux]
        if not voeux:
            lignes.append(_("Aucun vœu classé"))
        return ResultatOutil(titre, lignes, "", reverse("pfe:voeux"), _("Mes vœux"))
    candidatures = Candidature.objects.filter(binome=binome).exclude(
        type_candidature=TypeCandidature.VOEU_CLASSIQUE).select_related("sujet", "candidaturestartup")
    lignes += [f"{c.titre} : {c.get_statut_display()}" for c in candidatures] or [_("Aucune candidature déposée")]
    return ResultatOutil(titre, lignes, "", reverse("pfe:mes_candidatures"), _("Mes candidatures"))


def sujets_disponibles(user, recherche=""):
    from apps.pfe.models import SujetPFE, TypeSujet

    sujets = SujetPFE.objects.disponibles().filter(filiere=user.profil.filiere).select_related("campagne")
    sujets = _plus_proches(recherche, [s for s in sujets if s.campagne.est_ouverte()],
                           lambda s: f"{s.titre} {s.titre} {s.technologies} {s.description}")
    lignes = [f"{s.titre} ({s.get_type_display()}{', ' + s.technologies if s.technologies else ''}) · "
              f"{_extrait(s.description)}" for s in sujets]
    startup = sujets and all(s.type == TypeSujet.STARTUP for s in sujets)
    return ResultatOutil(
        _("Sujets disponibles dans votre filière"), lignes, _("Aucun sujet disponible ne correspond à cette recherche."),
        reverse("pfe:sujets") if startup else reverse("pfe:voeux"),
        _("Sujets Startup") if startup else _("Mes vœux"))


def projet(user):
    from apps.suivi.models import DossierProjet, StatutRencontre

    titre, lien, libelle = _("Votre projet"), reverse("suivi:mon_projet"), _("Mon projet")
    dossier = DossierProjet.objects.de_etudiant(user.profil).charges().first()
    if dossier is None:
        return ResultatOutil(titre, [], _("Votre espace projet s'ouvrira quand un sujet vous sera affecté."), lien, libelle)
    lignes = [
        _("Sujet : %(sujet)s") % {"sujet": dossier.titre},
        _("État : %(etat)s, avancement %(taux)d %%, fin prévue le %(date)s") % {
            "etat": dossier.get_statut_display(), "taux": dossier.calculer_avancement(),
            "date": _date(dossier.date_fin_prevue)},
    ]
    for livrable in dossier.livrables.all():
        echeance = f", {_date(livrable.date_limite)}" if livrable.date_limite else ""
        retard = f" ({_('dépassée')})" if livrable.est_en_retard else ""
        lignes.append(f"{_(livrable.titre)} : {livrable.get_statut_display()}{echeance}{retard}")
    rencontre = dossier.rencontres.filter(statut=StatutRencontre.PLANIFIEE, date__gte=timezone.now()).order_by("date").first()
    if rencontre:
        lignes.insert(2, _("Prochaine rencontre : %(date)s") % {
            "date": timezone.localtime(rencontre.date).strftime("%d/%m/%Y %H:%M")})
    return ResultatOutil(titre, lignes, "", lien, libelle)


def soutenance(user):
    from apps.soutenances.models import Soutenance, StatutSoutenance
    from apps.suivi.models import DossierProjet

    titre, lien, libelle = _("Votre soutenance"), reverse("soutenances:ma_soutenance"), _("Ma soutenance")
    s = (Soutenance.objects.filter(dossier__in=DossierProjet.objects.de_etudiant(user.profil), session__planning_publie=True)
         .select_related("salle").first())
    if s is None:
        return ResultatOutil(titre, [], _("Votre soutenance n'est pas encore programmée. Vous serez notifié dès que le "
                                          "planning sera publié."), lien, libelle)
    lignes = [
        _("Le %(date)s de %(debut)s à %(fin)s, salle %(salle)s") % {
            "date": _date(s.date), "debut": f"{s.heure_debut:%H:%M}", "fin": f"{s.heure_fin:%H:%M}", "salle": s.salle},
        _("État : %(etat)s") % {"etat": s.get_statut_display()},
    ]
    if s.statut == StatutSoutenance.TENUE:
        publie = s.resultats.filter(etudiant=user.profil, publie=True).exists()
        lignes.append(_("Votre note est publiée : elle s'affiche sur votre page") if publie
                      else _("Votre note n'est pas encore publiée"))
    return ResultatOutil(titre, lignes, "", lien, libelle)


def stages(user):
    from apps.stages.services import etapes, stages_de

    lignes = []
    for demande in stages_de(user.profil)[:4]:
        courante = next((libelle for libelle, etat in etapes(demande) if etat == "courant"), "")
        ligne = _("%(sujet)s chez %(entreprise)s, du %(debut)s au %(fin)s : %(etat)s") % {
            "sujet": demande.sujet_stage, "entreprise": demande.entreprise, "debut": _date(demande.periode_debut),
            "fin": _date(demande.periode_fin), "etat": demande.get_statut_display()}
        if courante:
            ligne += " (%s : %s)" % (_("étape en cours"), _(courante))
        lignes.append(ligne)
    return ResultatOutil(_("Vos stages"), lignes, _("Vous n'avez pas encore de demande de stage."),
                         reverse("stages:mes_stages"), _("Mes stages"))


def offres_de_stage(user, recherche=""):
    from apps.stages.services import offres_ouvertes

    offres = _plus_proches(recherche, offres_ouvertes(),
                           lambda o: f"{o.titre} {o.titre} {o.competences} {o.description} {o.lieu} {o.entreprise}")
    lignes = [f"{o.titre} · {o.entreprise}{', ' + o.lieu if o.lieu else ''} · {_extrait(o.competences, 90)}" for o in offres]
    return ResultatOutil(_("Offres de stage ouvertes"), lignes, _("Aucune offre ouverte ne correspond à cette recherche."),
                         reverse("stages:offres"), _("Offres de stage"))


# --- teachers --------------------------------------------------------------------------


def projets_encadres(user):
    from apps.suivi.models import DossierProjet

    from .facade import FacadeIA

    facade = FacadeIA()
    lignes = []
    for dossier in DossierProjet.objects.de_encadrant(user.profil).actifs().avec_avancement().charges():
        risque = facade.predire_retard(dossier)
        lignes.append(_("%(sujet)s : %(etat)s, avancement %(taux)d %%, risque de retard %(risque)d %%") % {
            "sujet": dossier.titre, "etat": dossier.get_statut_display(), "taux": dossier.taux_avancement,
            "risque": risque.pourcentage})
    return ResultatOutil(_("Vos projets encadrés"), lignes, _("Vous n'encadrez aucun projet en cours."),
                         reverse("suivi:projets"), _("Projets encadrés"))


# --- Catalogue ------------------------------------------------------------------------------

OUTILS = [
    Outil("taches_et_echeances", gettext_noop("Vos échéances"),
          "Ce que l'utilisateur connecté doit faire maintenant : tâches en attente, livrables à déposer et dates limites.",
          taches_et_echeances,
          ("Quelles sont mes échéances ?", "Qu'est-ce que je dois faire maintenant ?", "Quel est mon prochain délai ?",
           "Mes tâches à faire", "quelle date limite pour déposer mon livrable", "ما هي مواعيدي القادمة", "ماذا يجب أن أفعل الآن",
           "ما هي المهام المطلوبة مني", "آخر أجل للإيداع")),
    Outil("campagnes_pfe", gettext_noop("Campagnes de PFE"),
          "Dates d'ouverture et de clôture des campagnes de PFE (classique et Startup) de l'année.", campagnes,
          ("Quand se termine la campagne PFE ?", "Dates des campagnes", "La campagne est-elle ouverte ?", "Quand ferme la campagne ?",
           "Jusqu'à quand peut-on classer ses vœux ?", "متى تنتهي حملة مشاريع التخرج", "تواريخ الحملات")),
    Outil("bibliotheque_pfe", gettext_noop("Bibliothèque des PFE"),
          "Cherche dans les mémoires de PFE archivés (titre, année, résumé).", bibliotheque,
          ("Chercher un ancien mémoire sur", "Anciens PFE sur", "Rapports archivés", "exemples de mémoires des années passées",
           "مذكرات تخرج سابقة", "البحث في المكتبة"),
          parametre="Thème ou mots-clés recherchés. Vide : tous les mémoires."),
    Outil("mon_parcours_pfe", gettext_noop("Votre parcours PFE"),
          "Situation de l'étudiant connecté : groupe, vœux classés ou candidatures et leur état, sujet affecté.",
          parcours_pfe,
          ("Où en sont mes vœux ?", "Quel sujet m'a été affecté ?", "État de ma candidature", "Mon groupe est-il complet ?", "Mon binôme est-il complet ?",
           "mon sujet est-il affecté", "ما هو الموضوع المسند إلي", "حالة ترشحي", "ما هي رغباتي"),
          disponible=_etudiant),
    Outil("sujets_disponibles", gettext_noop("Sujets disponibles"),
          "Cherche parmi les sujets de PFE encore disponibles dans la filière de l'étudiant connecté.", sujets_disponibles,
          ("Quels sujets sont disponibles ?", "Trouve-moi un sujet sur", "un sujet sur", "Liste des sujets de PFE",
           "Je cherche un sujet en intelligence artificielle", "ما هي المواضيع المتاحة", "أبحث عن موضوع"),
          parametre="Thème, technologie ou mots-clés recherchés. Vide : tous les sujets.", disponible=_etudiant),
    Outil("mon_projet", gettext_noop("Votre projet"),
          "Projet de l'étudiant connecté : avancement, état et échéance de chaque livrable, prochaine rencontre.", projet,
          ("Où en est mon projet ?", "Quel est mon avancement ?", "État de mes livrables", "Ma prochaine rencontre avec l'encadrant",
           "ما هو تقدم مشروعي", "حالة مشروعي", "موعد اللقاء القادم مع المشرف"),
          disponible=_etudiant),
    Outil("ma_soutenance", gettext_noop("Votre soutenance"),
          "Date, heure et salle de la soutenance de l'étudiant connecté, et si sa note est publiée (jamais la note).",
          soutenance,
          ("Quand est ma soutenance ?", "Dans quelle salle je soutiens ?", "Ma note est-elle publiée ?",
           "À quelle heure est ma soutenance", "متى مناقشتي", "أين تجري مناقشتي", "هل نشرت علامتي"),
          disponible=_etudiant),
    Outil("mes_stages", gettext_noop("Vos stages"),
          "Demandes de stage de l'étudiant connecté et étape en cours (convention, signatures, attestation).", stages,
          ("Où en est ma demande de stage ?", "Ma convention est-elle signée ?", "État de mon stage",
           "Mon attestation est-elle prête ?", "ما هي حالة طلب التربص", "هل وقعت اتفاقيتي"),
          disponible=_etudiant),
    Outil("offres_de_stage", gettext_noop("Offres de stage"),
          "Cherche parmi les offres de stage ouvertes publiées par les entreprises.", offres_de_stage,
          ("Quelles offres de stage sont ouvertes ?", "Trouve-moi un stage à", "un stage dans", "Je cherche un stage en développement",
           "offres des entreprises", "ما هي عروض التربص المتاحة", "أبحث عن تربص"),
          parametre="Métier, compétence, ville ou entreprise recherchés. Vide : toutes les offres.", disponible=_etudiant),
    Outil("projets_encadres", gettext_noop("Projets encadrés"),
          "Projets suivis par l'enseignant connecté : état, avancement et risque de retard estimé.", projets_encadres,
          ("Où en sont mes projets encadrés ?", "Quels groupes sont en retard ?", "Quels binômes sont en retard ?", "Quels projets sont en retard ?", "Avancement de mes étudiants",
           "ما هو تقدم المشاريع التي أشرف عليها", "ما هي المشاريع المتأخرة"),
          disponible=_enseignant),
]


def outils_pour(user):
    return [o for o in OUTILS if o.disponible(user)]


def pages_de(user):
    """[(libellé, adresse)] of pages of the barre latérale ouvertes à l'user."""
    from apps.core.navigation import menu_pour

    pages = {}
    for _titre, entrees in menu_pour(user):
        for entree in entrees:
            if entree.url and (not entree.permissions or a_un_droit(user, entree.permissions)):
                try:
                    pages.setdefault(reverse(entree.url), entree.libelle_traduit)
                except NoReverseMatch:
                    continue
    return [(libelle, adresse) for adresse, libelle in pages.items()]
