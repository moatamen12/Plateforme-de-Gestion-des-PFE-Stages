"""
Couche service of suivi of project (unité of travail = transaction.atomic).

roles : the members of binôme déposent, écrivent the log and demandent of
rencontres ; l'encadrant (and the co-encadrant) organise the deliverables, valid
or demande of corrections, planifie the rencontres ; the bibliothèque archive
the reports finaux.
"""

import datetime

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_noop

from apps.accounts.models import AgentAdministratif
from apps.accounts.rbac import utilisateurs_avec_role
from apps.core.audit import journaliser
from apps.core.models import ParametrePlateforme
from apps.core.textes import en_francais
from apps.notifications.services import notifier

from .models import (
    ArchiveRapport,
    Commentaire,
    DossierProjet,
    EntreeJournal,
    JournalDeBord,
    Livrable,
    Message,
    MessageDestinataire,
    Rencontre,
    StatutDossier,
    StatutLivrable,
    StatutRencontre,
    TypeLivrable,
    VersionLivrable,
)

# deliverables prévus à l'ouverture d'a folder : (titre, type, échéance, report final)
# Échéance : "debut+N" = N days after l'ouverture ; "fin-N" = N days before the end prévue.
LIVRABLES_PAR_DEFAUT = [
    (gettext_noop("Cahier des charges"), TypeLivrable.AUTRE, "debut+30", False),
    (gettext_noop("Rapport d'avancement"), TypeLivrable.RAPPORT, "milieu", False),
    (gettext_noop("Code source"), TypeLivrable.CODE, "fin-15", False),
    (gettext_noop("Rapport final (mémoire)"), TypeLivrable.RAPPORT, "fin-15", True),
    (gettext_noop("Présentation de soutenance"), TypeLivrable.PRESENTATION, "fin-5", False),
]
LIVRABLES_STARTUP = [
    (gettext_noop("Business plan"), TypeLivrable.BP, "debut+60", False),
    (gettext_noop("Business model canvas"), TypeLivrable.BMC, "debut+45", False),
]


def lien_dossier(dossier, onglet=""):
    return reverse("suivi:dossier", args=[dossier.pk]) + (f"?onglet={onglet}" if onglet else "")


def _date_fin_prevue(affectation):
    annee_fin = int(affectation.campagne.annee_universitaire[-4:])
    defaut = datetime.date(annee_fin, 6, 15)
    date = ParametrePlateforme.lire_date("date_fin_pfe", defaut)
    return date if date > timezone.localdate() else max(defaut, timezone.localdate() + datetime.timedelta(days=60))


def _echeance(regle, debut, fin):
    """« debut+30 », « fin-15 » or « milieu » → date, always comprise entre `debut` and `end`."""
    if regle == "milieu":
        return debut + (fin - debut) / 2
    if regle.startswith("debut+"):
        return min(debut + datetime.timedelta(days=int(regle[6:])), fin)
    return max(fin - datetime.timedelta(days=int(regle[4:])), debut)


# ============================================================================
# Ouverture of folder (abonné à l'event « affectation confirmée »)
# ============================================================================


@transaction.atomic
def ouvrir_dossier(affectation):
    """Crée the folder of project, its log of bord and the deliverables prévus (idempotent)."""
    existant = DossierProjet.objects.filter(affectation=affectation).first()
    if existant is not None:
        return existant
    sujet = affectation.sujet
    dossier = DossierProjet.objects.create(affectation=affectation, encadrant=sujet.enseignant,
                                           date_fin_prevue=_date_fin_prevue(affectation))
    JournalDeBord.objects.create(dossier=dossier)
    debut, fin = timezone.localdate(), dossier.date_fin_prevue
    modeles = LIVRABLES_PAR_DEFAUT + (LIVRABLES_STARTUP if affectation.campagne.type == "STARTUP" else [])
    Livrable.objects.bulk_create(
        Livrable(dossier=dossier, titre=titre, type=type_, date_limite=_echeance(regle, debut, fin),
                 est_rapport_final=final, ordre=i)
        for i, (titre, type_, regle, final) in enumerate(modeles, 1)
    )
    journaliser(None, "DOSSIER_OUVERT", dossier.cible_audit, f"{affectation.binome.nom} — {sujet.titre}")
    notifier(affectation.binome.etudiants, "Votre espace projet est ouvert",
             f"Déposez vos livrables, tenez votre journal de bord et échangez avec {sujet.enseignant.nom_complet}.",
             lien_dossier(dossier), icone="folder-open")
    return dossier


@transaction.atomic
def changer_encadrant(affectation):
    """Recours accepté : the folder suit the new topic and its encadrant."""
    dossier = DossierProjet.objects.select_for_update().filter(affectation=affectation).first()
    if dossier is None:
        return ouvrir_dossier(affectation)
    ancien = dossier.encadrant
    dossier.encadrant = affectation.sujet.enseignant
    if dossier.co_encadrant_id == dossier.encadrant_id:
        dossier.co_encadrant = None
    dossier.save(update_fields=["encadrant", "co_encadrant"])
    journaliser(None, "DOSSIER_MODIFIE", dossier.cible_audit,
                f"Encadrant : {ancien.nom_complet} → {dossier.encadrant.nom_complet}")
    return dossier


# ============================================================================
# Contrôles d'accès
# ============================================================================


def _verifier_membre(dossier, user):
    if not dossier.est_membre(user):
        raise PermissionDenied


def _verifier_encadrant(dossier, user):
    if not dossier.est_encadrant(user):
        raise PermissionDenied


def _verifier_participant(dossier, user):
    if not (dossier.est_membre(user) or dossier.est_encadrant(user)):
        raise PermissionDenied


def _verifier_actif(dossier):
    if dossier.statut == StatutDossier.SOUTENU:
        raise ValidationError(_("Le projet est soutenu : le dossier est clos."))


def _autres(dossier, user):
    return [u for u in dossier.participants() if u.pk != user.pk]


# ============================================================================
# deliverables
# ============================================================================


@transaction.atomic
def enregistrer_livrable(livrable, acteur):
    """creation or change d'a deliverable by l'encadrant."""
    _verifier_encadrant(livrable.dossier, acteur)
    creation = livrable.pk is None
    if creation:
        livrable.ordre = (livrable.dossier.livrables.order_by("-ordre").values_list("ordre", flat=True).first() or 0) + 1
    livrable.save()
    if livrable.est_rapport_final:
        livrable.dossier.livrables.exclude(pk=livrable.pk).update(est_rapport_final=False)
    journaliser(acteur, "LIVRABLE_CREE" if creation else "LIVRABLE_MODIFIE", livrable.dossier.cible_audit,
                livrable.titre)
    if creation:
        echeance = f" (échéance : {livrable.date_limite:%d/%m/%Y})" if livrable.date_limite else ""
        notifier(livrable.dossier.etudiants, f"Nouveau livrable attendu : {livrable.titre}{echeance}",
                 livrable.description, lien_dossier(livrable.dossier), icone="document-text")
    return livrable


@transaction.atomic
def supprimer_livrable(livrable, acteur):
    _verifier_encadrant(livrable.dossier, acteur)
    if livrable.versions.exists():
        raise ValidationError(_("Ce livrable a déjà des versions déposées : il ne peut plus être supprimé."))
    journaliser(acteur, "LIVRABLE_SUPPRIME", livrable.dossier.cible_audit, livrable.titre)
    livrable.delete()


@transaction.atomic
def deposer_version(livrable, document, acteur, note=""):
    livrable = Livrable.objects.select_for_update().select_related("dossier").get(pk=livrable.pk)
    dossier = livrable.dossier
    _verifier_membre(dossier, acteur)
    if not livrable.est_rapport_final:  # after the defense, seul the mémoire corrigé can again be déposé
        _verifier_actif(dossier)
    if not livrable.deposable:
        raise ValidationError(_("Ce livrable est validé : il ne peut plus être modifié."))
    numero = (livrable.versions.order_by("-numero").values_list("numero", flat=True).first() or 0) + 1
    version = VersionLivrable.objects.create(livrable=livrable, numero=numero, document=document, depose_par=acteur,
                                             note=(note or "").strip()[:500])
    livrable.statut = StatutLivrable.DEPOSE
    livrable.save(update_fields=["statut"])
    dossier.toucher()
    journaliser(acteur, "VERSION_DEPOSEE", dossier.cible_audit, f"{livrable.titre} — v{numero}")
    notifier(_autres(dossier, acteur), f"{livrable.titre} : version {numero} déposée",
             f"{acteur.nom_complet} — {version.note}" if version.note else acteur.nom_complet,
             reverse("suivi:livrable", args=[livrable.pk]), icone="arrow-up-tray")
    return version


@transaction.atomic
def valider_livrable(livrable, acteur):
    livrable = Livrable.objects.select_for_update().select_related("dossier").get(pk=livrable.pk)
    _verifier_encadrant(livrable.dossier, acteur)
    if livrable.statut != StatutLivrable.DEPOSE:
        raise ValidationError(_("Seul un livrable déposé peut être validé."))
    livrable.statut = StatutLivrable.VALIDE
    livrable.save(update_fields=["statut"])
    livrable.dossier.toucher()
    journaliser(acteur, "LIVRABLE_VALIDE", livrable.dossier.cible_audit, livrable.titre)
    notifier(livrable.dossier.etudiants, f"Livrable validé : {livrable.titre}", "",
             reverse("suivi:livrable", args=[livrable.pk]), icone="check-circle")
    return livrable


@transaction.atomic
def demander_correction(livrable, acteur, motif):
    livrable = Livrable.objects.select_for_update().select_related("dossier").get(pk=livrable.pk)
    _verifier_encadrant(livrable.dossier, acteur)
    motif = (motif or "").strip()
    if not motif:
        raise ValidationError(_("Précisez les corrections attendues."))
    if livrable.statut != StatutLivrable.DEPOSE:
        raise ValidationError(_("Seul un livrable déposé peut être renvoyé en correction."))
    livrable.statut = StatutLivrable.A_CORRIGER
    livrable.save(update_fields=["statut"])
    Commentaire.objects.create(livrable=livrable, version=livrable.derniere_version(), auteur=acteur, texte=motif)
    livrable.dossier.toucher()
    journaliser(acteur, "LIVRABLE_A_CORRIGER", livrable.dossier.cible_audit, f"{livrable.titre} — {motif}")
    notifier(livrable.dossier.etudiants, f"Corrections demandées : {livrable.titre}", motif,
             reverse("suivi:livrable", args=[livrable.pk]), icone="pencil-square")
    return livrable


@transaction.atomic
def commenter(livrable, acteur, texte):
    dossier = livrable.dossier
    _verifier_participant(dossier, acteur)
    texte = (texte or "").strip()
    if not texte:
        raise ValidationError(_("Le commentaire est vide."))
    commentaire = Commentaire.objects.create(livrable=livrable, version=livrable.derniere_version(), auteur=acteur,
                                             texte=texte)
    dossier.toucher()
    notifier(_autres(dossier, acteur), f"Commentaire sur « {livrable.titre} »", f"{acteur.nom_complet} : {texte[:180]}",
             reverse("suivi:livrable", args=[livrable.pk]), icone="chat-bubble-left-right")
    return commentaire


# ============================================================================
# log of bord
# ============================================================================


@transaction.atomic
def ajouter_entree(dossier, acteur, date, taches, difficultes=""):
    _verifier_membre(dossier, acteur)
    _verifier_actif(dossier)
    if date > timezone.localdate():
        raise ValidationError(_("Le journal de bord décrit le travail déjà réalisé : choisissez une date passée."))
    journal, _cree = JournalDeBord.objects.get_or_create(dossier=dossier)
    entree = EntreeJournal.objects.create(journal=journal, date=date, taches=taches.strip(),
                                          difficultes=(difficultes or "").strip(), auteur=acteur)
    dossier.toucher()
    return entree


# ============================================================================
# Rencontres
# ============================================================================


@transaction.atomic
def planifier_rencontre(dossier, acteur, donnees):
    """L'encadrant planifie ; a student demande (the rencontre is then à confirmer by l'encadrant)."""
    _verifier_participant(dossier, acteur)
    _verifier_actif(dossier)
    if donnees["date"] < timezone.now():
        raise ValidationError(_("Choisissez une date à venir."))
    encadrant = dossier.est_encadrant(acteur)
    rencontre = Rencontre.objects.create(
        dossier=dossier, date=donnees["date"], duree=donnees.get("duree") or 60, mode=donnees["mode"],
        lieu_ou_lien=donnees.get("lieu_ou_lien", ""), ordre_du_jour=donnees.get("ordre_du_jour", ""),
        statut=StatutRencontre.PLANIFIEE if encadrant else StatutRencontre.DEMANDEE, demandee_par=acteur,
    )
    rencontre.participants.set(dossier.participants())
    dossier.toucher()
    quand = timezone.localtime(rencontre.date)
    journaliser(acteur, "RENCONTRE_PLANIFIEE" if encadrant else "RENCONTRE_DEMANDEE", dossier.cible_audit,
                f"{quand:%d/%m/%Y %H:%M}")
    if encadrant:
        notifier(_autres(dossier, acteur), f"Rencontre planifiée le {quand:%d/%m/%Y à %H:%M}",
                 f"{en_francais(rencontre.get_mode_display)} — {rencontre.lieu_ou_lien}", lien_dossier(dossier, "rencontres"),
                 icone="calendar-days")
    else:
        notifier(dossier.encadrants(), f"Demande de rencontre : {dossier.binome.nom}",
                 f"Proposée le {quand:%d/%m/%Y à %H:%M}. {rencontre.ordre_du_jour}"[:300],
                 lien_dossier(dossier, "rencontres"), icone="calendar-days")
    return rencontre


@transaction.atomic
def confirmer_rencontre(rencontre, acteur):
    _verifier_encadrant(rencontre.dossier, acteur)
    if rencontre.statut != StatutRencontre.DEMANDEE:
        raise ValidationError(_("Cette rencontre n'attend pas de confirmation."))
    rencontre.statut = StatutRencontre.PLANIFIEE
    rencontre.save(update_fields=["statut"])
    quand = timezone.localtime(rencontre.date)
    journaliser(acteur, "RENCONTRE_CONFIRMEE", rencontre.dossier.cible_audit, f"{quand:%d/%m/%Y %H:%M}")
    notifier(rencontre.dossier.etudiants, f"Rencontre confirmée le {quand:%d/%m/%Y à %H:%M}", rencontre.lieu_ou_lien,
             lien_dossier(rencontre.dossier, "rencontres"), icone="calendar-days")
    return rencontre


@transaction.atomic
def annuler_rencontre(rencontre, acteur):
    _verifier_participant(rencontre.dossier, acteur)
    if rencontre.statut not in (StatutRencontre.DEMANDEE, StatutRencontre.PLANIFIEE):
        raise ValidationError(_("Cette rencontre ne peut plus être annulée."))
    rencontre.statut = StatutRencontre.ANNULEE
    rencontre.save(update_fields=["statut"])
    quand = timezone.localtime(rencontre.date)
    journaliser(acteur, "RENCONTRE_ANNULEE", rencontre.dossier.cible_audit, f"{quand:%d/%m/%Y %H:%M}")
    notifier(_autres(rencontre.dossier, acteur), f"Rencontre du {quand:%d/%m/%Y} annulée",
             f"Annulée par {acteur.nom_complet}.", lien_dossier(rencontre.dossier, "rencontres"), icone="x-circle")
    return rencontre


@transaction.atomic
def rediger_compte_rendu(rencontre, acteur, compte_rendu):
    _verifier_encadrant(rencontre.dossier, acteur)
    compte_rendu = (compte_rendu or "").strip()
    if not compte_rendu:
        raise ValidationError(_("Le compte rendu est vide."))
    if rencontre.statut == StatutRencontre.ANNULEE:
        raise ValidationError(_("Cette rencontre a été annulée."))
    rencontre.statut, rencontre.compte_rendu = StatutRencontre.TENUE, compte_rendu
    rencontre.save(update_fields=["statut", "compte_rendu"])
    rencontre.dossier.toucher()
    journaliser(acteur, "RENCONTRE_TENUE", rencontre.dossier.cible_audit, compte_rendu[:200])
    notifier(rencontre.dossier.etudiants, "Compte rendu de rencontre disponible", compte_rendu[:200],
             lien_dossier(rencontre.dossier, "rencontres"), icone="clipboard-document-check")
    return rencontre


# ============================================================================
# Messagerie
# ============================================================================


def interlocuteurs_possibles(user):
    """accounts qu'a user can contacter directement : all Account active sauf lui-même."""
    from apps.accounts.models import Utilisateur

    return Utilisateur.objects.filter(is_active=True).exclude(pk=user.pk)


@transaction.atomic
def envoyer_message(expediteur, contenu, dossier=None, destinataire=None):
    """Discussion of project (folder) or conversation directe (destinataire)."""
    contenu = (contenu or "").strip()
    if not contenu:
        raise ValidationError(_("Le message est vide."))
    if len(contenu) > 5000:
        raise ValidationError(_("Message trop long (5 000 caractères au maximum)."))
    if dossier is not None:
        _verifier_participant(dossier, expediteur)
        destinataires = _autres(dossier, expediteur)
    else:
        if destinataire is None or destinataire.pk == expediteur.pk or not destinataire.is_active:
            raise ValidationError(_("Choisissez un destinataire."))
        destinataires = [destinataire]
    message = Message.objects.create(contenu=contenu, expediteur=expediteur, dossier=dossier)
    MessageDestinataire.objects.bulk_create(MessageDestinataire(message=message, destinataire=d) for d in destinataires)
    if dossier is not None:
        dossier.toucher()
    return message


def marquer_lus(user, messages):
    # Identifiants lus d'abord : MySQL refuse (erreur 1093) un UPDATE dont la sous-requête relit la même table.
    lus = list(messages.values_list("pk", flat=True))
    MessageDestinataire.objects.filter(destinataire=user, message__in=lus, lu=False).update(lu=True)


def nb_messages_non_lus(user):
    return MessageDestinataire.objects.filter(destinataire=user, lu=False).count()


def conversations(user):
    """
    Fils of discussion of l'user, of more récent at more old :
    [{"type": "folder"|"direct", "folder"|"interlocuteur", "last", "non_lus"}].
    """
    from apps.accounts.models import Utilisateur

    fils = {}
    dossiers = DossierProjet.objects.filter(
        Q(affectation__binome__membres__etudiant_id=user.pk) | Q(encadrant_id=user.pk) | Q(co_encadrant_id=user.pk)
    ).distinct().select_related("affectation__sujet", "affectation__binome")
    for d in dossiers:
        fils[("dossier", d.pk)] = {"type": "dossier", "dossier": d, "dernier": None, "non_lus": 0}
    recus = MessageDestinataire.objects.filter(destinataire=user).values_list("message_id", flat=True)
    messages = (Message.objects.filter(Q(expediteur=user) | Q(pk__in=recus))
                .select_related("expediteur").prefetch_related("remises").order_by("date_envoi"))
    for m in messages:
        if m.dossier_id:
            cle = ("dossier", m.dossier_id)
            if cle not in fils:
                continue
        else:
            autre = m.expediteur_id if m.expediteur_id != user.pk else next(
                (r.destinataire_id for r in m.remises.all()), None)
            if autre is None:
                continue
            cle = ("direct", autre)
            fils.setdefault(cle, {"type": "direct", "interlocuteur_id": autre, "dernier": None, "non_lus": 0})
        fils[cle]["dernier"] = m
        fils[cle]["non_lus"] += sum(1 for r in m.remises.all() if r.destinataire_id == user.pk and not r.lu)
    ids = [f["interlocuteur_id"] for f in fils.values() if f["type"] == "direct"]
    personnes = Utilisateur.objects.in_bulk(ids)
    for f in fils.values():
        if f["type"] == "direct":
            f["interlocuteur"] = personnes.get(f["interlocuteur_id"])
    resultat = [f for f in fils.values() if f["type"] == "dossier" or f.get("interlocuteur")]
    epoch = timezone.make_aware(datetime.datetime(2000, 1, 1))
    resultat.sort(key=lambda f: f["dernier"].date_envoi if f["dernier"] else epoch, reverse=True)
    return resultat


def messages_directs(user, autre):
    recus = Q(expediteur=autre, remises__destinataire=user)
    envoyes = Q(expediteur=user, remises__destinataire=autre)
    return Message.objects.filter(dossier__isnull=True).filter(recus | envoyes).distinct().select_related("expediteur")


# ============================================================================
# Suivi of retards (commande quotidienne)
# ============================================================================


def suivi_quotidien(date=None):
    """status EN_RETARD / EN_COURS of folders actifs, rappels d'échéance à J-3 and J-1. Renvoie a summary."""
    date = date or timezone.localdate()
    seuil = ParametrePlateforme.lire_entier("jours_inactivite_retard", 21)
    resume = {"en_retard": 0, "retablis": 0, "rappels": 0}
    for dossier in DossierProjet.objects.actifs().select_related("affectation__binome", "affectation__sujet",
                                                                 "encadrant"):
        en_retard = dossier.detecter_retard(seuil)
        if en_retard and dossier.statut == StatutDossier.EN_COURS:
            dossier.statut = StatutDossier.EN_RETARD
            dossier.save(update_fields=["statut"])
            resume["en_retard"] += 1
            notifier([*dossier.encadrants(), *dossier.etudiants], f"Projet en retard : {dossier.titre}",
                     "Un livrable a dépassé son échéance ou le projet est sans activité depuis plusieurs semaines.",
                     lien_dossier(dossier), icone="exclamation-triangle")
        elif not en_retard and dossier.statut == StatutDossier.EN_RETARD:
            dossier.statut = StatutDossier.EN_COURS
            dossier.save(update_fields=["statut"])
            resume["retablis"] += 1
        for livrable in dossier.livrables.filter(statut__in=[StatutLivrable.BROUILLON, StatutLivrable.A_CORRIGER],
                                                 date_limite__in=[date + datetime.timedelta(days=3),
                                                                  date + datetime.timedelta(days=1)]):
            jours = (livrable.date_limite - date).days
            notifier(dossier.etudiants, f"Échéance dans {jours} jour{'s' if jours > 1 else ''} : {livrable.titre}",
                     f"À déposer avant le {livrable.date_limite:%d/%m/%Y}.",
                     reverse("suivi:livrable", args=[livrable.pk]), icone="clock")
            resume["rappels"] += 1
    return resume


# ============================================================================
# Archivage of reports finaux (bibliothèque)
# ============================================================================


def verifier_format(document):
    """Contrôles automatiques before archivage : list of problèmes détectés (empty = conforme)."""
    from io import BytesIO

    problemes = []
    if not document.est_pdf:
        return [_("Le rapport final doit être déposé au format PDF.")]
    try:
        from pypdf import PdfReader

        with document.fichier.open("rb") as f:
            lecteur = PdfReader(BytesIO(f.read()))
        nb_pages = len(lecteur.pages)
        texte = "".join((p.extract_text() or "") for p in lecteur.pages[:3])
    except Exception:  # file corrompu or chiffré
        return [_("Le PDF est illisible ou protégé.")]
    if not texte.strip():
        problemes.append(_("Le PDF ne contient pas de texte (document scanné ?) : il ne pourra pas être indexé."))
    if nb_pages < 1:
        problemes.append(_("Le PDF ne contient aucune page."))
    return problemes


def rapports_a_archiver():
    """folders soutenus or terminés whose the report final validated n'is not again archivé."""
    archives = ArchiveRapport.objects.filter(conforme=True).values("dossier_id")
    return (DossierProjet.objects.filter(statut__in=[StatutDossier.SOUTENU, StatutDossier.TERMINE],
                                         livrables__est_rapport_final=True,
                                         livrables__statut=StatutLivrable.VALIDE)
            .exclude(pk__in=archives).charges().distinct())


def _prochaine_cote(dossier):
    annee = dossier.affectation.campagne.annee_universitaire[-4:]
    debut = f"BIB-PFE-{annee}-"
    n = ArchiveRapport.objects.filter(reference__startswith=debut).count() + 1
    while ArchiveRapport.objects.filter(reference=f"{debut}{n:04d}").exists():
        n += 1
    return f"{debut}{n:04d}"


@transaction.atomic
def archiver_rapport(dossier, acteur, conforme, motif="", resume="", mots_cles=""):
    if not acteur.a_droit("archive.gerer"):
        raise PermissionDenied
    agent = acteur.profil
    if not isinstance(agent, AgentAdministratif):
        raise ValidationError(_("L'archivage est réalisé par un agent de la bibliothèque."))
    dossier = DossierProjet.objects.select_for_update().get(pk=dossier.pk)
    if dossier.archives.filter(conforme=True).exists():
        raise ValidationError(_("Le rapport de ce projet est déjà archivé."))
    rapport = dossier.rapport_final()
    version = rapport.derniere_version() if rapport else None
    if version is None or rapport.statut != StatutLivrable.VALIDE:
        raise ValidationError(_("Le rapport final doit être déposé et validé par l'encadrant."))
    motif = (motif or "").strip()
    if not conforme and not motif:
        raise ValidationError(_("Indiquez le motif de non-conformité : il est transmis au binôme."))

    archive = ArchiveRapport.objects.create(
        dossier=dossier, document=version.document, agent=agent, conforme=conforme,
        reference=_prochaine_cote(dossier) if conforme else None, motif_non_conformite="" if conforme else motif[:500],
        resume=resume.strip() if conforme else "", mots_cles=mots_cles.strip()[:500] if conforme else "",
    )
    if conforme:
        journaliser(acteur, "RAPPORT_ARCHIVE", dossier.cible_audit, archive.reference)
        notifier([*dossier.etudiants, *dossier.encadrants()], f"Rapport final archivé : {archive.reference}",
                 "Votre mémoire est consultable dans la bibliothèque des PFE.", reverse("suivi:archives"),
                 icone="archive-box")
    else:
        rapport.statut = StatutLivrable.A_CORRIGER
        rapport.save(update_fields=["statut"])
        Commentaire.objects.create(livrable=rapport, version=version, auteur=acteur,
                                   texte=f"Bibliothèque — nouvelle soumission demandée : {motif}")
        journaliser(acteur, "RESOUMISSION_DEMANDEE", dossier.cible_audit, motif)
        notifier([*dossier.etudiants, *dossier.encadrants()], "Rapport final non conforme : nouvelle soumission",
                 motif, reverse("suivi:livrable", args=[rapport.pk]), icone="arrow-uturn-left")
    return archive


def bibliothecaires():
    return utilisateurs_avec_role("RESPONSABLE_BIBLIOTHEQUE")
