"""Tâches en attente du suivi de projet, affichées en tête du tableau de bord."""

from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import ngettext

from apps.accounts.models import Enseignant, Etudiant

from .models import DossierProjet, Livrable, Rencontre, StatutLivrable, StatutRencontre


def _tache(icone, texte, url, ton="brand"):
    return {"icone": icone, "texte": texte, "url": url, "ton": ton}


def taches_suivi(user):
    taches = []
    profil = user.profil
    if isinstance(profil, Etudiant):
        dossiers = DossierProjet.objects.de_etudiant(profil).actifs()
        for d in dossiers:
            en_retard = d.livrables_en_retard().count()
            if en_retard:
                taches.append(_tache("exclamation-triangle", ngettext("%(n)d livrable en retard", "%(n)d livrables en retard",
                                                                      en_retard) % {"n": en_retard},
                                     reverse("suivi:dossier", args=[d.pk]), "warning"))
            n = d.livrables.filter(statut=StatutLivrable.A_CORRIGER).count()
            if n:
                taches.append(_tache("pencil-square", ngettext("%(n)d livrable à corriger", "%(n)d livrables à corriger", n)
                                     % {"n": n}, reverse("suivi:dossier", args=[d.pk]), "warning"))
            prochaine = d.rencontres.filter(statut=StatutRencontre.PLANIFIEE, date__gte=timezone.now()).order_by("date").first()
            if prochaine:
                taches.append(_tache("calendar-days", _("Prochaine rencontre : %(date)s") % {
                    "date": timezone.localtime(prochaine.date).strftime("%d/%m/%Y %H:%M")},
                    reverse("suivi:dossier", args=[d.pk]) + "?onglet=rencontres"))
    if isinstance(profil, Enseignant):
        n = Livrable.objects.filter(dossier__in=DossierProjet.objects.de_encadrant(profil),
                                    statut=StatutLivrable.DEPOSE).count()
        if n:
            taches.append(_tache("document-text", ngettext("%(n)d livrable à relire", "%(n)d livrables à relire", n)
                                 % {"n": n}, reverse("suivi:projets")))
        n = Rencontre.objects.filter(dossier__in=DossierProjet.objects.de_encadrant(profil),
                                     statut=StatutRencontre.DEMANDEE).count()
        if n:
            taches.append(_tache("calendar-days", ngettext("%(n)d demande de rencontre", "%(n)d demandes de rencontre", n)
                                 % {"n": n}, reverse("suivi:projets")))
    if user.a_droit("archive.gerer"):
        from .services import rapports_a_archiver

        n = rapports_a_archiver().count()
        if n:
            taches.append(_tache("archive-box", ngettext("%(n)d rapport final à archiver", "%(n)d rapports finaux à archiver",
                                                          n) % {"n": n}, reverse("suivi:a_archiver")))
    return taches
