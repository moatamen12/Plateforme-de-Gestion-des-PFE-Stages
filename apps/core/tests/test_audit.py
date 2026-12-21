import pytest

from apps.core.audit import journaliser
from apps.core.models import JournalAudit, ParametrePlateforme

pytestmark = pytest.mark.django_db


def test_journal_en_ajout_seul(etudiant):
    entree = journaliser(etudiant, "TEST", cible="x")
    entree.details = "modifié"
    with pytest.raises(PermissionError):
        entree.save()
    with pytest.raises(PermissionError):
        entree.delete()
    with pytest.raises(PermissionError):
        JournalAudit.objects.all().delete()
    with pytest.raises(PermissionError):
        JournalAudit.objects.update(action="X")


def test_suppression_utilisateur_conserve_le_journal(etudiant):
    journaliser(etudiant, "TEST")
    etudiant.delete()
    assert JournalAudit.objects.get(action="TEST").utilisateur is None


def test_parametres_par_defaut_crees(db):
    assert ParametrePlateforme.lire("annee_universitaire") == "2026-2027"
