"""
Génère apps/core/icones.py à partir des icônes Heroicons (MIT, https://heroicons.com).

    npm install            # installe heroicons (devDependency)
    python scripts/generer_icones.py

Pour ajouter une icône : ajoutez son nom Heroicons (24/outline) à ICONES puis relancez.
Le fichier généré est versionné : aucune dépendance npm à l'exécution.
"""

import re
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
SOURCE = RACINE / "node_modules" / "heroicons" / "24" / "outline"
CIBLE = RACINE / "apps" / "core" / "icones.py"

ICONES = """
home user-circle bell chat-bubble-left-right academic-cap user-group queue-list light-bulb
briefcase folder-open document-text check-badge arrows-right-left calendar-days chart-bar
megaphone clipboard-document-check adjustments-horizontal pencil-square building-office-2
document-duplicate document-check rocket-launch presentation-chart-line archive-box banknotes
folder clipboard-document-list inbox-arrow-down identification users arrow-up-tray
building-library shield-check cog-6-tooth document-magnifying-glass arrow-left language
arrow-right-start-on-rectangle bars-3 x-mark chevron-down chevron-right magnifying-glass plus
funnel check-circle exclamation-triangle x-circle information-circle eye eye-slash envelope
lock-closed key arrow-down-tray pencil no-symbol clock user-plus sparkles inbox arrow-path
calendar paper-airplane trash arrow-uturn-left map squares-2x2 cloud-arrow-up check
chevron-up arrow-up arrow-down trophy scale play flag numbered-list hand-raised lock-open chart-pie minus
sun moon computer-desktop
""".split()


def main():
    if not SOURCE.exists():
        sys.exit("heroicons introuvable : lancez d'abord `npm install`.")
    lignes = [
        '"""Généré par scripts/generer_icones.py — ne pas modifier à la main.',
        "",
        "Icônes Heroicons 24/outline (MIT). Contenu intérieur de chaque <svg>.",
        '"""',
        "",
        "ICONES = {",
    ]
    manquantes = []
    for nom in ICONES:
        fichier = SOURCE / f"{nom}.svg"
        if not fichier.exists():
            manquantes.append(nom)
            continue
        svg = fichier.read_text(encoding="utf-8")
        interieur = re.search(r"<svg[^>]*>(.*)</svg>", svg, re.S).group(1).strip()
        interieur = re.sub(r"\s+", " ", interieur)
        lignes.append(f"    {nom!r}: {interieur!r},")
    lignes.append("}")
    CIBLE.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    print(f"{len(ICONES) - len(manquantes)} icônes écrites dans {CIBLE.relative_to(RACINE)}")
    if manquantes:
        sys.exit(f"Icônes introuvables : {', '.join(manquantes)}")


if __name__ == "__main__":
    main()
