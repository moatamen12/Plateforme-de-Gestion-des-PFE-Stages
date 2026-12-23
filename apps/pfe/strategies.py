"""
Patron strategy of diagramme of classes : comment a campagne attribue its topics.

    strategie = FabriqueStrategieAffectation.creer(campagne.type)
    resultat = strategie.affecter(campagne, filiere)

- AffectationParMerite (PFE classique) : affectation en lot, by ordre of mérite.
- AffectationStartup : rien à lancer en lot, l'affectation themselves makes at fil of
  acceptations of encadrants (voir services.accepter).

the strategies écrivent of affectations PROVISOIRES ; the publication (and the
notifications) relève of services_classique.publier_affectation.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.db.models import Prefetch
from django.utils.translation import gettext as _

from .models import STATUTS_ACTIFS, Affectation, Binome, MembreBinome, StatutSujet, TypeSujet, VoeuClassique
from .specifications import SpecCapaciteDisponible, SpecChargeEncadrant

MOTIF_SANS_VOEU = "Aucun vœu enregistré"
MOTIF_VOEUX_PRIS = "Aucun vœu encore disponible à son rang"


@dataclass
class LigneClassement:
    rang: int
    binome: Binome
    moyenne: object  # Decimal or None
    nb_voeux: int
    affectation: Affectation | None = None
    motif: str = ""  # pourquoi the binôme n'is not affecté

    @property
    def est_affecte(self):
        return self.affectation is not None

    @property
    def membres(self):
        return [m.etudiant for m in self.binome.membres.all()]  # préchargés by binomes_par_merite


@dataclass
class ResultatAffectation:
    lignes: list = field(default_factory=list)

    @property
    def affectes(self):
        return [ligne for ligne in self.lignes if ligne.est_affecte]

    @property
    def non_affectes(self):
        return [ligne for ligne in self.lignes if not ligne.est_affecte]

    def par_rang_obtenu(self):
        """{rang of vœu obtenu: number of binômes} — indicateur of satisfaction."""
        compte = {}
        for ligne in self.affectes:
            cle = ligne.affectation.rang_voeu_obtenu
            compte[cle] = compte.get(cle, 0) + 1
        return dict(sorted(compte.items(), key=lambda kv: (kv[0] is None, kv[0] or 0)))


class StrategieAffectation(ABC):
    @abstractmethod
    def affecter(self, campagne, filiere):
        """Crée the affectations of the program and renvoie a ResultatAffectation."""


def binomes_par_merite(campagne, filiere):
    membres = Prefetch("membres", queryset=MembreBinome.objects.select_related("etudiant").order_by("date_ajout"))
    return Binome.objects.filter(campagne=campagne).de_filiere(filiere).par_merite().prefetch_related(membres)


def voeux_actifs(binome):
    return (VoeuClassique.objects.filter(binome=binome, statut__in=STATUTS_ACTIFS)
            .select_related("sujet__enseignant").order_by("rang"))


class AffectationParMerite(StrategieAffectation):
    """
    each binôme, of mieux classé at less bien classé, receives the first topic
    of its vœux which has again a place and whose l'encadrant n'has not atteint its loads.
    the binômes already affectés (affectation manuelle conservée) are only reportés.
    """

    def affecter(self, campagne, filiere):
        spec_capacite = SpecCapaciteDisponible()
        spec_charge = SpecChargeEncadrant(campagne.annee_universitaire)
        resultat = ResultatAffectation()
        for rang, binome in enumerate(self.trier_par_merite(campagne, filiere), start=1):
            voeux = list(voeux_actifs(binome))
            ligne = LigneClassement(rang, binome, binome.moyenne_binome, len(voeux))
            existante = binome.affectations.select_related("sujet__enseignant").first()
            if existante is not None:
                ligne.affectation = existante
            else:
                voeu = self.premier_voeu_disponible(voeux, spec_capacite, spec_charge)
                if voeu is None:
                    ligne.motif = MOTIF_VOEUX_PRIS if voeux else MOTIF_SANS_VOEU
                else:
                    ligne.affectation = Affectation.objects.create(
                        campagne=campagne, binome=binome, sujet=voeu.sujet, candidature=voeu,
                        rang_voeu_obtenu=voeu.rang, manuelle=False, confirmee=False,
                    )
                    marquer_si_complet(voeu.sujet)
            resultat.lignes.append(ligne)
        return resultat

    def trier_par_merite(self, campagne, filiere):
        return binomes_par_merite(campagne, filiere)

    @staticmethod
    def premier_voeu_disponible(voeux, spec_capacite, spec_charge):
        for voeu in voeux:
            if spec_capacite.est_satisfaite_par(voeu.sujet) and spec_charge.est_satisfaite_par(voeu.sujet.enseignant):
                return voeu
        return None


class AffectationStartup(StrategieAffectation):
    def affecter(self, campagne, filiere):
        raise ValidationError(_("En PFE Startup, l'affectation se fait au fil des acceptations des encadrants."))


class FabriqueStrategieAffectation:
    @staticmethod
    def creer(type_sujet):
        if type_sujet == TypeSujet.CLASSIQUE:
            return AffectationParMerite()
        if type_sujet == TypeSujet.STARTUP:
            return AffectationStartup()
        raise ValueError(f"Type de campagne inconnu : {type_sujet}")


def marquer_si_complet(sujet):
    """PUBLIE → AFFECTE quand the capacité is atteinte, and inversement quand a place themselves libère."""
    nb = sujet.affectations.count()
    if sujet.statut == StatutSujet.PUBLIE and nb >= sujet.capacite_max:
        sujet.statut = StatutSujet.AFFECTE
        sujet.save(update_fields=["statut"])
    elif sujet.statut == StatutSujet.AFFECTE and nb < sujet.capacite_max:
        sujet.statut = StatutSujet.PUBLIE
        sujet.save(update_fields=["statut"])
