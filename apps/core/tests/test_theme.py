"""Thème clair / sombre : le sélecteur est partout et les templates restent lisibles."""

import re
from pathlib import Path

import pytest
from django.conf import settings
from django.urls import reverse

from apps.accounts.tests.factories import MOT_DE_PASSE

TEMPLATES = Path(settings.BASE_DIR) / "templates"

# Palettes redéfinies pour le thème sombre dans static/src/input.css
PALETTES = {"slate", "brand", "emerald", "amber", "red", "violet"}
COULEUR = re.compile(
    r"(?:bg|text|border|ring|from|via|to|divide|outline|fill|stroke|accent)-([a-z]+)-(?:50|[1-9]00|950)\b"
)


@pytest.mark.django_db
def test_theme_pose_avant_la_feuille_de_style(client):
    page = client.get(reverse("login")).content.decode()
    script = re.search(r'<script src="[^"]*js/theme\.js"></script>', page)
    assert script, "theme.js doit être chargé sans defer ni async"
    assert script.start() < page.index("css/app.css")


@pytest.mark.django_db
def test_choix_du_theme_visiteur_et_connecte(client, admin_plateforme):
    for connecte in (False, True):
        if connecte:
            client.login(username=admin_plateforme.email, password=MOT_DE_PASSE)
        page = client.get(reverse("dashboard:accueil" if connecte else "login")).content.decode()
        for choix in ("clair", "sombre", "systeme"):
            assert f'data-theme-choix="{choix}"' in page


@pytest.mark.django_db
def test_choix_du_theme_traduit_en_arabe(client):
    client.post(reverse("set_language"), {"language": "ar", "next": reverse("login")})
    page = client.get(reverse("login")).content.decode()
    assert "داكن" in page and "Sombre" not in page


def test_templates_limites_aux_palettes_du_theme_sombre():
    """Une palette absente du thème sombre (sky, gray…) resterait claire sur fond foncé."""
    inconnues = {
        f"{fichier.relative_to(TEMPLATES)} : {palette}"
        for fichier in TEMPLATES.rglob("*.html")
        if "pdf" not in fichier.parts
        for palette in COULEUR.findall(fichier.read_text(encoding="utf-8"))
        if palette not in PALETTES
    }
    assert not inconnues, f"À ajouter dans static/src/input.css : {sorted(inconnues)}"
