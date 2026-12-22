"""Traduction arabe : textes enregistrés relus dans la langue de l'utilisateur, catalogue complet, pages du personnel."""

import ast
import itertools
import re
from pathlib import Path

import pytest
from django.conf import settings
from django.core.management import call_command
from django.urls import reverse
from django.utils.translation import gettext, override

from apps.core.textes import MODELES, en_francais, relire

RACINE = Path(settings.BASE_DIR)
CATALOGUE = RACINE / "locale" / "ar" / "LC_MESSAGES" / "django.po"


# --- Relecture des textes enregistrés -------------------------------------------------------------------------------

def test_relire_en_francais_ne_change_rien():
    with override("fr"):
        assert relire("Convention signée : Yanis Belkacem") == "Convention signée : Yanis Belkacem"


@pytest.mark.parametrize("texte, attendu", [
    ("Convention signée : Yanis Belkacem", "وُقّعت الاتفاقية: Yanis Belkacem"),
    ("Livrable validé : Cahier des charges", "تمت المصادقة على: دفتر الشروط"),  # le titre type est traduit aussi
    ("Session ISI — M2-ISI — 3 membres.", "Session ISI — M2-ISI — عدد الأعضاء: 3."),  # la session contient un tiret
    ("Jury A : Amina Cherifi (Président), Yacine Larbi (Rapporteur)", "Jury A: Amina Cherifi (رئيس), Yacine Larbi (مقرر)"),
    ("Enseignant — Département MI", "أستاذ — قسم MI"),
    ("Campagne PFE classique 2026-2027 : du 01/02/2027 au 28/02/2027",
     "الحملة مشروع تخرج كلاسيكي 2026-2027: من 01/02/2027 إلى 28/02/2027"),
    ("Échéance dans 3 jours : Mon titre", "الأجل بعد 3 أيام: Mon titre"),
    ("Texte tapé par une personne", "Texte tapé par une personne"),
    ("", ""),
])
def test_relire_en_arabe(texte, attendu):
    with override("ar"):
        assert relire(texte) == attendu


def test_en_francais_quelle_que_soit_la_langue():
    from apps.pfe.models import DecisionAvis

    with override("ar"):
        assert str(DecisionAvis.FAVORABLE.label) != en_francais(lambda: DecisionAvis.FAVORABLE.label) == "Favorable"


# --- Tout texte enregistré par le code doit avoir son modèle ---------------------------------------------------------

def _nom(appel):
    return appel.func.id if isinstance(appel.func, ast.Name) else getattr(appel.func, "attr", "")


def _alternatives(expr):
    """Toutes les formes d'une expression : listes de morceaux, où une valeur calculée est (None, son code)."""
    if isinstance(expr, ast.Constant):
        return [[str(expr.value)]]
    if isinstance(expr, ast.JoinedStr):
        return [sum(t, []) for t in itertools.product(*map(_alternatives, expr.values))]
    if isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
        return [g + d for g in _alternatives(expr.left) for d in _alternatives(expr.right)]
    if isinstance(expr, ast.IfExp):
        return _alternatives(expr.body) + _alternatives(expr.orelse)
    if isinstance(expr, ast.FormattedValue) and isinstance(expr.value, (ast.IfExp, ast.Constant)):
        return _alternatives(expr.value)
    return [[(None, ast.unparse(expr))]]


def _textes_enregistres():
    """(fichier:ligne, morceaux) de chaque titre, message ou détail écrit par `notifier` et `journaliser`."""
    positions = {"notifier": (1, 2), "journaliser": (3,)}
    for chemin in sorted((RACINE / "apps").glob("*/*.py")):
        for n in ast.walk(ast.parse(chemin.read_text(encoding="utf-8"))):
            for i in positions.get(_nom(n), ()) if isinstance(n, ast.Call) else ():
                if i < len(n.args):
                    for morceaux in _alternatives(n.args[i]):
                        yield f"{chemin.relative_to(RACINE)}:{n.lineno}", morceaux


# Valeurs plausibles d'une expression : mot, nombre, date, moment, et les fragments que le code compose lui-même.
VALEURS = ["Exemple", "12", "22/12/2026", "le 22/12/2026 à 10:30, salle A1",
           "validé", "classez vos vœux", "plus de plafond", "au plus 4 sujet(s) publié(s)"]


def _exemples(morceaux):
    def valeurs(m):
        if isinstance(m, str):
            return [m]
        return ["22/12/2026 à 10:30", "22/12/2026"] if "%d/%m" in m[1] else ["10:30"] if "%H" in m[1] else VALEURS
    return ("".join(t) for t in itertools.product(*map(valeurs, morceaux)))


def test_chaque_texte_enregistre_est_traduisible():
    """Un nouveau texte de notification ou d'audit doit être ajouté à MODELES, sinon il resterait en français."""
    inconnus, nombre = [], 0
    with override("ar"):
        for lieu, morceaux in _textes_enregistres():
            fixe = "".join(m for m in morceaux if isinstance(m, str))
            if not re.search(r"[A-Za-zÀ-ÿ]{3}", re.sub(r"\b[a-z]+=", "", fixe)):
                continue  # noms, références et détails techniques (« type=… ») : rien à traduire
            nombre += 1
            if not any(relire(t) != t for t in _exemples(morceaux)):
                inconnus.append(f"{lieu} {''.join(m if isinstance(m, str) else '{…}' for m in morceaux)}")
    assert nombre > 100
    assert not inconnus, "Ajoutez ces textes à MODELES (apps/core/textes.py) :\n" + "\n".join(inconnus)


def test_modeles_tous_traduits():
    with override("ar"):
        assert [m for m in MODELES if gettext(m) == m and re.search(r"[A-Za-zÀ-ÿ]{3}", re.sub(r"%\(\w+\)s", "", m))] == []


# --- Catalogue --------------------------------------------------------------------------------------------------------

def test_catalogue_arabe_complet():
    """Aucune entrée vide ou « fuzzy » : une chaîne ajoutée sans traduction s'afficherait en français."""
    entrees = [e for e in re.split(r"\r?\n\r?\n", CATALOGUE.read_text(encoding="utf-8")) if "msgid " in e and "#~" not in e]
    manquantes = [e for e in entrees[1:]
                  if re.search(r'^#,.*fuzzy|^msgstr(\[\d\])? ""\s*(?!\s*")(?=\Z|^msg)', e, re.MULTILINE)]
    assert len(entrees) > 2000 and manquantes == []


# --- Pages du personnel -----------------------------------------------------------------------------------------------

@pytest.mark.django_db
def test_pages_du_personnel_en_arabe(client):
    from apps.accounts.models import Utilisateur

    call_command("seed_demo", "--force", verbosity=0)
    client.cookies[settings.LANGUAGE_COOKIE_NAME] = "ar"
    pages = {
        "admin@pfe.local": ["accounts:utilisateurs", "accounts:import_csv", "accounts:matrice_roles", "accounts:journal_audit",
                            "accounts:parametres", "accounts:referentiels", "ia:administration"],
        "chef.mi@pfe.local": ["pfe:campagnes", "soutenances:publication_notes"],
        "resp.isi@pfe.local": ["pfe:validation_sujets", "soutenances:sessions"],
        "stages@pfe.local": ["stages:demandes", "stages:entreprises", "stages:indemnisations"],
    }
    francais = re.compile(r">\s*(Enregistrer|Rechercher|Filtrer|Modifier|Aucune? [a-zé]+|Tous les [a-zé]+|Statut|État|Titre)\b")
    for email, vues in pages.items():
        client.force_login(Utilisateur.objects.get(email=email))
        for vue in vues:
            reponse = client.get(reverse(vue))
            page = reponse.content.decode()
            assert reponse.status_code == 200, vue
            assert 'lang="ar"' in page and 'dir="rtl"' in page, vue
            assert not francais.search(page), (vue, francais.search(page))
