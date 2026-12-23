"""
Statistiques of pilotage : chiffres d'a year universitaire, limités à the portée of l'user.

`TableauStatistiques` Account en database (requests groupées, a by topic) puis prépare of graphiques
prêts à display : the templates not calculent rien, and each graphique porte its array équivalent.

Portée : permission `statistiques.consulter`. the responsable of internships not voit that the internships ; the
others roles voient aussi the parcours PFE of leurs filières.

not of `Trunc…`, `__date` ni `__year` ici : sous MySQL without tables of fuseaux horaires, these filtres not
renvoient rien.
"""

from collections import Counter
from dataclasses import dataclass, field
from functools import cached_property

from django.db.models import Count, Q, Sum
from django.utils.formats import number_format
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.accounts.models import Enseignant, Filiere
from apps.accounts.rbac import filieres_couvertes
from apps.pfe.models import Affectation, CampagneAffectation, MembreBinome, StatutSujet, SujetPFE, TypeSujet
from apps.soutenances.models import STATUTS_SOUTENANCE_A_VENIR, ResultatFinal, Soutenance, StatutSoutenance
from apps.stages.models import (
    AttestationStage,
    ConventionStage,
    DemandeStage,
    DossierIndemnisation,
    EtatConvention,
    StatutAttestation,
    StatutDemande,
    StatutIndemnisation,
)
from apps.suivi.models import STATUTS_DOSSIER_ACTIFS, DossierProjet, StatutDossier

PERMISSION = "statistiques.consulter"
ROLES_STAGES_SEULS = ("RESPONSABLE_STAGES",)

LIGNES_MAX = 8  # encadrants and companies affichés ; the array of graphique donne the list complète

STAGES_ACCEPTES = (StatutDemande.VALIDEE, StatutDemande.CONVENTION_GENEREE, StatutDemande.TERMINEE)

# (borne basse incluse, borne haute exclue, tranche, mention)
TRANCHES_NOTES = [
    (0, 10, "0 – 9,99", gettext_lazy("Sous la moyenne")),
    (10, 12, "10 – 11,99", gettext_lazy("Passable")),
    (12, 14, "12 – 13,99", gettext_lazy("Assez bien")),
    (14, 16, "14 – 15,99", gettext_lazy("Bien")),
    (16, 21, "16 – 20", gettext_lazy("Très bien")),
]
# (borne basse, borne haute, tranche), bornes incluses
TRANCHES_AVANCEMENT = [
    (0, 0, "0 %"), (1, 25, "1 – 25 %"), (26, 50, "26 – 50 %"),
    (51, 75, "51 – 75 %"), (76, 99, "76 – 99 %"), (100, 100, "100 %"),
]


# --- items d'display ------------------------------------------------------


@dataclass
class Marque:
    """a barre, a segment, a colonne or a jauge."""

    libelle: str
    valeur: int
    longueur: str  # en % of the place disponible, point décimal which that soit the langue
    affichage: str = ""  # text at bout of the barre (à default, the value)
    detail: str = ""  # complément of l'infobulle
    etat: str = ""  # status à signaler, always écrit (« Complet », « En delay »)
    pas: int = 1  # not of the rampe of couleur (barres empilées)


@dataclass
class Rangee:
    """a barre empilée : a program and its segments."""

    libelle: str
    total: int
    segments: list


@dataclass
class Graphique:
    genre: str  # barres | colonnes | jauges | empilees
    titre: str
    sous_titre: str
    donnees: list
    entetes: list
    lignes: list  # array équivalent : the first cellule is l'en-tête of line
    vide: bool = False
    legende: list = field(default_factory=list)
    note: str = ""

    @property
    def template(self):
        return f"dashboard/graphiques/{self.genre}.html"


@dataclass
class Tuile:
    libelle: str
    valeur: str
    detail: str
    icone: str


@dataclass
class Section:
    ancre: str
    titre: str
    graphiques: list


def pourcentage(partie, total):
    return round(100 * partie / total) if total else 0


def _pct(partie, total):
    return f"{pourcentage(partie, total)} %"


def _longueur(valeur, maximum):
    return f"{min(100, 100 * valeur / maximum):.1f}" if maximum else "0"


def _montant(valeur):
    return f"{number_format(valeur or 0, 0, force_grouping=True)} {_('DA')}"


def _par_valeur(comptes, valeur):
    """Total d'a status, all filières confondues, in a compteur {(program, status): n}."""
    return sum(n for (_filiere, v), n in comptes.items() if v == valeur)


def _par_filiere(comptes, filiere, valeurs=None):
    return sum(n for (f, v), n in comptes.items() if f == filiere.pk and (valeurs is None or v in valeurs))


def _barres(titre, sous_titre, entete, comptes, *, total=None, genre="barres", etats=None, **options):
    """Graphique d'a seule série : `accounts` = [(libellé, value)] in l'ordre d'display."""
    maximum = max((n for _l, n in comptes), default=0)
    total = sum(n for _l, n in comptes) if total is None else total
    return Graphique(
        genre, titre, sous_titre,
        [Marque(str(libelle), n, _longueur(n, maximum), detail=_("%(part)s du total") % {"part": _pct(n, total)},
                etat=(etats or {}).get(str(libelle), "")) for libelle, n in comptes],
        [entete, _("Nombre"), _("Part")],
        [[str(libelle), n, _pct(n, total)] for libelle, n in comptes],
        vide=not maximum, **options,
    )


# --- array -------------------------------------------------------------------


def annees_connues():
    """Années which have of data, the more récente d'abord."""
    annees = set(CampagneAffectation.objects.order_by().values_list("annee_universitaire", flat=True).distinct())
    annees |= set(DemandeStage.objects.order_by().values_list("annee_universitaire", flat=True).distinct())
    return sorted(annees, reverse=True)


class TableauStatistiques:
    def __init__(self, user, annee="", filiere=""):
        from apps.pfe.views import annee_courante

        portee_stages = list(filieres_couvertes(user, PERMISSION).select_related("departement"))
        portee_pfe = list(filieres_couvertes(user, PERMISSION, sauf_roles=ROLES_STAGES_SEULS))
        self.filieres = portee_stages  # choix of filtre : all the portée
        courante = annee_courante()
        self.annees = annees_connues() or [courante]
        self.annee = annee if annee in self.annees else (courante if courante in self.annees else self.annees[0])
        self.filiere = next((f for f in self.filieres if f.code == filiere), None)
        self.filieres_stages = [f for f in portee_stages if self.filiere in (None, f)]
        self.filieres_pfe = [f for f in portee_pfe if self.filiere in (None, f)]
        self._ids_stages = [f.pk for f in self.filieres_stages]
        self._ids_pfe = [f.pk for f in self.filieres_pfe]

    @property
    def montre_pfe(self):
        return bool(self.filieres_pfe)

    # --- Comptages ---

    @staticmethod
    def _compter(requete, champ_filiere, champ):
        """{(program, value): number} en a Request."""
        lignes = requete.order_by().values_list(champ_filiere, champ).annotate(n=Count("pk"))
        return {(filiere, valeur): n for filiere, valeur, n in lignes}

    @cached_property
    def _sujets(self):
        return self._compter(SujetPFE.objects.filter(annee_universitaire=self.annee, filiere__in=self._ids_pfe),
                             "filiere_id", "statut")

    @cached_property
    def _etudiants(self):
        """{program: (students with a topic, students en binôme)}. a student not Account qu'a fois."""
        servis = set(Affectation.objects.confirmees().filter(campagne__annee_universitaire=self.annee)
                     .values_list("binome_id", flat=True))
        inscrits, places = {}, {}
        for etudiant, filiere, binome in MembreBinome.objects.filter(
            campagne__annee_universitaire=self.annee, etudiant__filiere__in=self._ids_pfe,
        ).values_list("etudiant_id", "etudiant__filiere_id", "binome_id"):
            inscrits.setdefault(filiere, set()).add(etudiant)
            if binome in servis:
                places.setdefault(filiere, set()).add(etudiant)
        return {f: (len(places.get(f, ())), len(etudiants)) for f, etudiants in inscrits.items()}

    @cached_property
    def _dossiers(self):
        """[(program, status, avancement en %)] of each project."""
        lignes = (DossierProjet.objects.filter(affectation__campagne__annee_universitaire=self.annee,
                                               affectation__sujet__filiere__in=self._ids_pfe)
                  .avec_avancement().order_by()
                  .values_list("affectation__sujet__filiere_id", "statut", "nb_valides", "nb_livrables"))
        return [(filiere, statut, pourcentage(valides, prevus)) for filiere, statut, valides, prevus in lignes]

    @cached_property
    def _projets(self):
        return Counter((filiere, statut) for filiere, statut, _taux in self._dossiers)

    @cached_property
    def _soutenances(self):
        return self._compter(
            Soutenance.objects.filter(dossier__affectation__campagne__annee_universitaire=self.annee,
                                      dossier__affectation__sujet__filiere__in=self._ids_pfe),
            "dossier__affectation__sujet__filiere_id", "statut")

    @cached_property
    def _resultats(self):
        """[(program, grade, publiée)] ; seules the grades publiées servent to the moyennes."""
        return list(ResultatFinal.objects.filter(
            soutenance__dossier__affectation__campagne__annee_universitaire=self.annee,
            soutenance__dossier__affectation__sujet__filiere__in=self._ids_pfe,
        ).order_by().values_list("soutenance__dossier__affectation__sujet__filiere_id", "note_finale", "publie"))

    def _notes(self, filiere=None):
        return [note for f, note, publiee in self._resultats if publiee and filiere in (None, f)]

    @cached_property
    def _demandes(self):
        return self._compter(DemandeStage.objects.filter(annee_universitaire=self.annee,
                                                         etudiant__filiere__in=self._ids_stages),
                             "etudiant__filiere_id", "statut")

    def _suite_du_stage(self, modele, champ):
        """{(program, status): n} of conventions, attestations or indemnités of internships of the portée."""
        return self._compter(modele.objects.filter(demande__annee_universitaire=self.annee,
                                                   demande__etudiant__filiere__in=self._ids_stages),
                             "demande__etudiant__filiere_id", champ)

    @cached_property
    def _indemnites_payees(self):
        return DossierIndemnisation.objects.filter(
            demande__annee_universitaire=self.annee, demande__etudiant__filiere__in=self._ids_stages,
            statut=StatutIndemnisation.PAYE,
        ).aggregate(nombre=Count("pk"), montant=Sum("montant"))

    # --- Page ---

    @cached_property
    def portee(self):
        """this that couvrent the chiffres, en clair."""
        if self.filiere:
            return f"{self.filiere.code} — {self.filiere.nom}"
        departements = {f.departement.code: f.departement.nom for f in self.filieres}
        if len(self.filieres) == 1:
            return f"{self.filieres[0].code} — {self.filieres[0].nom}"
        if len(self.filieres) == Filiere.objects.count():
            return _("Toute la faculté")
        if len(departements) == 1:
            return next(iter(departements.values()))
        return _("Toutes les filières de votre portée")

    @cached_property
    def tuiles(self):
        acceptes = sum(_par_valeur(self._demandes, s) for s in STAGES_ACCEPTES)
        clos = _par_valeur(self._demandes, StatutDemande.TERMINEE)
        stages = Tuile(_("Stages acceptés"), str(acceptes), _("dont clôturés : %(nombre)s") % {"nombre": clos},
                       "briefcase")
        if not self.montre_pfe:
            en_attente = _par_valeur(self._demandes, StatutDemande.DEPOSEE)
            conventions = self._suite_du_stage(ConventionStage, "etat")
            return [
                Tuile(_("Demandes de stage"), str(sum(self._demandes.values())),
                      _("en attente de l'entreprise : %(nombre)s") % {"nombre": en_attente}, "inbox-arrow-down"),
                stages,
                Tuile(_("Conventions signées"), str(_par_valeur(conventions, EtatConvention.SIGNEE)),
                      _("sur %(total)s établies") % {"total": sum(conventions.values())}, "document-check"),
                Tuile(_("Indemnités payées"), _montant(self._indemnites_payees["montant"]),
                      _("dossiers payés : %(nombre)s") % {"nombre": self._indemnites_payees["nombre"]}, "banknotes"),
            ]
        servis = sum(s for s, _t in self._etudiants.values())
        etudiants = sum(t for _s, t in self._etudiants.values())
        libres = SujetPFE.objects.filter(annee_universitaire=self.annee, filiere__in=self._ids_pfe).disponibles()
        actifs = sum(_par_valeur(self._projets, s) for s in STATUTS_DOSSIER_ACTIFS)
        a_venir = sum(_par_valeur(self._soutenances, s) for s in STATUTS_SOUTENANCE_A_VENIR)
        notes = self._notes()
        return [
            Tuile(_("Étudiants avec un sujet"), _pct(servis, etudiants),
                  _("%(nombre)s sur %(total)s en binôme") % {"nombre": servis, "total": etudiants}, "user-group"),
            Tuile(_("Sujets encore libres"), str(libres.count()),
                  _("sur %(total)s sujets de l'année") % {"total": sum(self._sujets.values())}, "document-text"),
            Tuile(_("Projets actifs"), str(actifs),
                  _("dont en retard : %(nombre)s") % {"nombre": _par_valeur(self._projets, StatutDossier.EN_RETARD)},
                  "folder-open"),
            stages,
            Tuile(_("Soutenances tenues"), str(_par_valeur(self._soutenances, StatutSoutenance.TENUE)),
                  _("à venir : %(nombre)s") % {"nombre": a_venir}, "presentation-chart-line"),
            Tuile(_("Moyenne des PFE"), number_format(sum(notes) / len(notes), 2) if notes else "—",
                  _("notes publiées : %(nombre)s") % {"nombre": len(notes)}, "trophy"),
        ]

    @cached_property
    def sections(self):
        stages = Section("stages", _("Stages"), self._graphiques_stages())
        if not self.montre_pfe:
            return [stages]
        return [
            Section("sujets", _("Sujets et affectation"), self._graphiques_sujets()),
            Section("encadrants", _("Encadrants"), self._graphiques_encadrants()),
            Section("projets", _("Suivi des projets"), self._graphiques_projets()),
            stages,
            Section("soutenances", _("Soutenances et résultats"), self._graphiques_soutenances()),
        ]

    # --- topics and affectation ---

    def _graphiques_sujets(self):
        graphiques = [self._sujets_par_statut(), self._voeux_obtenus()]
        if len(self._etudiants) > 1:
            graphiques.append(self._taux_affectation())
        return graphiques

    def _sujets_par_statut(self):
        rangees = [(f, _par_filiere(self._sujets, f)) for f in self.filieres_pfe]
        rangees = [(f, total) for f, total in rangees if total]
        maximum = max((total for _f, total in rangees), default=0)
        donnees = []
        for filiere, total in rangees:
            # \u2066…\u2069 : the pourcentage garde its sens à côté d'a code latin in a phrase arabe
            segments = [Marque(str(statut.label), n, _longueur(n, maximum),
                               detail=f"{filiere.code} · \u2066{_pct(n, total)}\u2069", pas=pas)
                        for pas, statut in enumerate(StatutSujet, 1)
                        if (n := self._sujets.get((filiere.pk, statut.value), 0))]
            donnees.append(Rangee(filiere.code, total, segments))
        return Graphique(
            "empilees", _("Sujets par statut"), _("Du sujet proposé au sujet archivé, par filière"), donnees,
            [_("Filière"), *(s.label for s in StatutSujet), _("Total")],
            [[f.code, *(self._sujets.get((f.pk, s.value), 0) for s in StatutSujet), total] for f, total in rangees],
            vide=not rangees,
            legende=[(pas, s.label, _par_valeur(self._sujets, s)) for pas, s in enumerate(StatutSujet, 1)],
        )

    def _voeux_obtenus(self):
        rangs = Counter(Affectation.objects.confirmees().filter(
            campagne__annee_universitaire=self.annee, campagne__type=TypeSujet.CLASSIQUE,
            sujet__filiere__in=self._ids_pfe,
        ).order_by().values_list("rang_voeu_obtenu", flat=True))
        hors_voeux = rangs.pop(None, 0)
        comptes = [(_("Vœu n° %(rang)s") % {"rang": rang}, rangs[rang]) for rang in range(1, max([3, *rangs]) + 1)]
        comptes.append((_("Hors vœux"), hors_voeux))
        graphique = _barres(_("Vœu obtenu par les binômes"), _("PFE classiques, affectations publiées"),
                            _("Vœu obtenu"), comptes)
        if not graphique.vide:
            graphique.note = _("Premier vœu obtenu : %(part)s des binômes.") % {
                "part": _pct(rangs[1], sum(rangs.values()) + hors_voeux)}
        return graphique

    def _taux_affectation(self):
        lignes = [(f, *self._etudiants[f.pk]) for f in self.filieres_pfe if f.pk in self._etudiants]
        return Graphique(
            "jauges", _("Étudiants avec un sujet, par filière"), _("Parmi les étudiants inscrits dans un binôme"),
            [Marque(f.code, servis, _longueur(servis, total), affichage=_pct(servis, total),
                    detail=f"{servis} / {total}") for f, servis, total in lignes],
            [_("Filière"), _("Avec un sujet"), _("En binôme"), _("Part")],
            [[f.code, servis, total, _pct(servis, total)] for f, servis, total in lignes],
            vide=not lignes,
        )

    # --- Encadrants ---

    def _charges(self):
        """
        [(teacher, projects of l'year)], the more chargé d'abord. same décompte that SpecChargeEncadrant :
        all the affectations comptent, y compris celles d'a program hors of the portée.
        """
        charges = Counter(Affectation.objects.filter(campagne__annee_universitaire=self.annee)
                          .order_by().values_list("sujet__enseignant_id", flat=True))
        proposants = SujetPFE.objects.filter(annee_universitaire=self.annee, filiere__in=self._ids_pfe)
        enseignants = Enseignant.objects.filter(
            Q(departement__in={f.departement_id for f in self.filieres_pfe})
            | Q(pk__in=proposants.order_by().values("enseignant_id")),
        ).select_related("departement")
        lignes = [(e, charges[e.pk]) for e in enseignants if e.is_active or charges[e.pk]]
        return sorted(lignes, key=lambda ligne: (-ligne[1] / max(ligne[0].charge_max, 1), -ligne[1],
                                                 ligne[0].nom_complet))

    def _graphiques_encadrants(self):
        lignes = [(e, n, max(e.charge_max - n, 0)) for e, n in self._charges()]
        charge = Graphique(
            "jauges", _("Charge des encadrants"),
            _("Projets encadrés dans l'année, toutes filières, sur la charge maximale"),
            [Marque(e.nom_complet, n, _longueur(n, e.charge_max), affichage=f"{n} / {e.charge_max}",
                    detail=_("places restantes : %(nombre)s") % {"nombre": places},
                    etat="" if places else _("Complet")) for e, n, places in lignes[:LIGNES_MAX]],
            [_("Enseignant"), _("Département"), _("Projets"), _("Maximum"), _("Places restantes")],
            [[e.nom_complet, e.departement.code, n, e.charge_max, places] for e, n, places in lignes],
            vide=not lignes,
        )
        if len(lignes) > LIGNES_MAX:
            charge.note = _("Les %(affiches)s plus chargés ; le tableau donne les %(total)s encadrants.") % {
                "affiches": LIGNES_MAX, "total": len(lignes)}
        disponibilite = _barres(
            _("Disponibilité des encadrants"), _("Qui peut encore prendre un projet"), _("Situation"),
            [(_("Sans projet"), sum(1 for _e, n, places in lignes if places and not n)),
             (_("Avec des places"), sum(1 for _e, n, places in lignes if places and n)),
             (_("Complets"), sum(1 for _e, _n, places in lignes if not places))])
        if lignes:
            disponibilite.note = _("Projets encore possibles : %(nombre)s") % {
                "nombre": sum(places for _e, _n, places in lignes)}
        return [charge, disponibilite]

    # --- projects ---

    def _graphiques_projets(self):
        statuts = [(s.label, _par_valeur(self._projets, s)) for s in StatutDossier]
        taux = [t for _f, _s, t in self._dossiers]
        tranches = [(libelle, sum(1 for t in taux if bas <= t <= haut)) for bas, haut, libelle in TRANCHES_AVANCEMENT]
        avancement = _barres(_("Avancement des projets"), _("Livrables validés sur livrables prévus"),
                             _("Avancement"), tranches, genre="colonnes")
        if taux:
            avancement.note = _("Avancement moyen : %(taux)s %%") % {"taux": round(sum(taux) / len(taux))}
        return [
            _barres(_("Projets par statut"), _("Dossiers ouverts après l'affectation"), _("Statut"), statuts,
                    etats={str(StatutDossier.EN_RETARD.label): _("À surveiller")}
                    if _par_valeur(self._projets, StatutDossier.EN_RETARD) else None),
            avancement,
        ]

    # --- internships ---

    def _graphiques_stages(self):
        acceptes = Q(annee_universitaire=self.annee, etudiant__filiere__in=self._ids_stages, statut__in=STAGES_ACCEPTES)
        entreprises = [(nom, n) for _pk, nom, n in DemandeStage.objects.filter(acceptes).order_by()
                       .values_list("entreprise_id", "entreprise__raison_sociale").annotate(n=Count("pk"))
                       .order_by("-n", "entreprise__raison_sociale")]
        accueil = _barres(_("Entreprises d'accueil"), _("Par nombre de stages acceptés"), _("Entreprise"), entreprises)
        accueil.donnees = accueil.donnees[:LIGNES_MAX]
        if entreprises:
            accueil.note = _("Entreprises différentes : %(nombre)s") % {"nombre": len(entreprises)}
        indemnites = self._etats(_("Indemnités de stage"), _("Dossiers d'indemnisation par étape"),
                                 DossierIndemnisation, "statut", StatutIndemnisation)
        indemnites.note = _("Montant payé : %(montant)s") % {
            "montant": _montant(self._indemnites_payees["montant"])} if not indemnites.vide else ""
        graphiques = [
            _barres(_("Demandes de stage"), _("Où en sont les demandes de l'année"), _("Statut"),
                    [(s.label, _par_valeur(self._demandes, s)) for s in StatutDemande]),
            accueil,
            self._etats(_("Conventions"), _("De l'établissement aux deux signatures"),
                        ConventionStage, "etat", EtatConvention),
            self._etats(_("Attestations"), _("De l'entreprise à la signature du doyen"),
                        AttestationStage, "statut", StatutAttestation),
            indemnites,
        ]
        par_filiere = [(f.code, _par_filiere(self._demandes, f, STAGES_ACCEPTES)) for f in self.filieres_stages
                       if _par_filiere(self._demandes, f)]
        if len(par_filiere) > 1:
            graphiques.append(_barres(_("Stages acceptés par filière"), _("Filières qui ont déposé des demandes"),
                                      _("Filière"), par_filiere))
        return graphiques

    def _etats(self, titre, sous_titre, modele, champ, choix):
        comptes = self._suite_du_stage(modele, champ)
        return _barres(titre, sous_titre, _("Étape"), [(s.label, _par_valeur(comptes, s)) for s in choix])

    # --- defenses ---

    def _graphiques_soutenances(self):
        sans_creneau = max(len(self._dossiers) - sum(self._soutenances.values()), 0)
        statuts = [(_("Pas encore planifiée"), sans_creneau)]
        statuts += [(s.label, _par_valeur(self._soutenances, s)) for s in StatutSoutenance]
        notes = self._notes()
        en_attente = len(self._resultats) - len(notes)
        repartition = [(tranche, sum(1 for n in notes if bas <= n < haut)) for bas, haut, tranche, _m in TRANCHES_NOTES]
        graphique = _barres(_("Répartition des notes"), _("Notes finales publiées, sur 20"), _("Note"), repartition,
                            genre="colonnes")
        for marque, ligne, (*_bornes, mention) in zip(graphique.donnees, graphique.lignes, TRANCHES_NOTES, strict=True):
            marque.detail = f"{mention} · {marque.detail}"
            ligne.insert(1, str(mention))
        graphique.entetes.insert(1, _("Mention"))
        if notes:
            graphique.note = _("Moyenne : %(moyenne)s · Plus basse : %(min)s · Plus haute : %(max)s") % {
                "moyenne": number_format(sum(notes) / len(notes), 2),
                "min": number_format(min(notes), 2), "max": number_format(max(notes), 2)}
        if en_attente:
            attente = _("Notes en attente de publication, non comptées : %(nombre)s") % {"nombre": en_attente}
            graphique.note = f"{graphique.note} · {attente}" if graphique.note else attente
        return [
            _barres(_("État des soutenances"), _("Un projet compte une fois"), _("Statut"), statuts),
            graphique,
        ]

    # --- Comparaison ---

    @cached_property
    def comparaison(self):
        """a line by program active ; None s'il n'y has rien à comparer."""
        if not self.montre_pfe:
            return None
        lignes = []
        for f in self.filieres_pfe:
            servis, etudiants = self._etudiants.get(f.pk, (0, 0))
            sujets, projets = _par_filiere(self._sujets, f), _par_filiere(self._projets, f)
            stages = _par_filiere(self._demandes, f, STAGES_ACCEPTES)
            if not (etudiants or sujets or projets or stages):
                continue
            notes = self._notes(f.pk)
            lignes.append([
                f.code, sujets, f"{servis} / {etudiants}", projets,
                _par_filiere(self._projets, f, (StatutDossier.EN_RETARD,)), stages,
                _par_filiere(self._soutenances, f, (StatutSoutenance.TENUE,)),
                number_format(sum(notes) / len(notes), 2) if notes else "—",
            ])
        if len(lignes) < 2:
            return None
        return {
            "entetes": [_("Filière"), _("Sujets"), _("Étudiants avec un sujet"), _("Projets"), _("En retard"),
                        _("Stages acceptés"), _("Soutenances tenues"), _("Moyenne")],
            "lignes": lignes,
        }
