# PFE-Connect — Plateforme de Gestion des PFE et Stages

Plateforme web de gestion des projets de fin d'études (classiques et Startup) et des stages
de la FSEI (Université Abdelhamid Ibn Badis, Mostaganem). Projet de Master 2 ISI, 2026-2027.

**Stack** : Django 5.2 LTS · MySQL 8 · templates Django + Tailwind CSS v4 + JavaScript vanilla.

## Installation

Prérequis : Python 3.12, Node.js 20+, MySQL 8.

```bash
# 1. Environnement Python
python -m venv .venv
.venv\Scripts\activate            # Windows  (Linux/macOS : source .venv/bin/activate)
pip install -r requirements-dev.txt
# Si mysqlclient refuse de s'installer : pip install pymysql (repli automatique)

# 2. Configuration
copy .env.example .env            # puis renseigner SECRET_KEY et DB_PASSWORD

# 3. Base de données (une fois)
mysql -u root -p -e "CREATE DATABASE pfe_stages CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"

# 4. CSS (Tailwind)
npm install
npm run build:css                 # ou : npm run watch:css pendant le développement

# 5. Tables + rôles/permissions + données de démo
python manage.py migrate
python manage.py seed_demo        # facultatif : un compte par rôle

# 6. Lancer
python manage.py runserver        # http://127.0.0.1:8000
```

### Comptes de démonstration (`seed_demo`, mot de passe `demo1234`)

| Email | Rôle |
|---|---|
| admin@pfe.local | Administrateur (+ accès /admin/) |
| doyen@pfe.local · vicedoyen@pfe.local | Doyen · Vice-doyen |
| chef.mi@pfe.local | Chef du département MI |
| resp.isi@pfe.local | Responsable de la filière M2-ISI |
| enseignant1@pfe.local · enseignant2@pfe.local | Enseignants |
| etudiant1@pfe.local … etudiant4@pfe.local | Étudiants M2-ISI (moyennes et rangs remplis) |
| stages@ · biblio@ · compta@ · scolarite@ · incubateur@ · entreprise@pfe.local | Services, incubateur, SONATRACH |

Sans données de démo : `python manage.py createsuperuser` crée un compte technique avec tous les droits.

## Comptes et habilitations (RBAC)

- Connexion par **email**. Un compte créé dans la console reçoit un **lien d'activation** par email
  pour choisir son mot de passe (en dev, l'email s'affiche dans le terminal du `runserver`).
- Un utilisateur détient des **rôles** (`AttributionRole`), chacun sur une **portée** :
  Faculté, un Département (et ses filières) ou une Filière, pendant une période.
- Chaque rôle accorde des **permissions** (`profils.gerer`, `audit.consulter`…), modifiables dans
  *Administration → Rôles & permissions*. Le catalogue est dans
  [apps/accounts/catalogue.py](apps/accounts/catalogue.py) : chaque phase y ajoute les siennes.
- Dans le code d'une vue :

```python
from apps.accounts.permissions import permission_requise

@permission_requise("sujet.publier")              # sinon 403 (ou connexion si anonyme)
def publier(request, pk):
    sujet = ...
    if not request.user.a_droit("sujet.publier", sujet.filiere):   # contrôle de portée
        raise PermissionDenied
```

- Les actions sensibles sont tracées dans le **journal d'audit** (ajout seul) :
  `from apps.core.audit import journaliser`.

## Interface (système de design)

L'apparence est centralisée dans [static/src/input.css](static/src/input.css) : couleurs de marque
(`brand-50` … `brand-950`), polices auto-hébergées (Inter, Noto Sans Arabic) et **composants** à
réutiliser plutôt que d'empiler des utilitaires Tailwind :

| Besoin | Classes |
|---|---|
| Boutons | `btn btn-primary` (1 par zone), `btn btn-secondary`, `btn btn-ghost`, `btn btn-danger`, `btn-sm` |
| Cartes | `card` + `card-header` / `card-title` / `card-body` / `card-footer` |
| En-tête de page | `page-header`, `page-title`, `page-subtitle`, `breadcrumb` |
| Formulaires | `{% include "partials/form_fields.html" with colonnes=2 %}` (styles + ARIA automatiques) |
| États | `badge badge-success / -warning / -danger / -neutral / -brand` (toujours avec un texte) |
| Tableaux | `table` ; liste vide : `partials/etat_vide.html` ; pagination : `partials/pagination.html` |

- **Icônes** : `{% load ui %}{% icone "users" "h-4 w-4" %}` (Heroicons). Pour en ajouter une :
  l'inscrire dans [scripts/generer_icones.py](scripts/generer_icones.py) puis `python scripts/generer_icones.py`.
- **Action sensible** : `<form data-confirmer="Message" data-confirmer-bouton="Supprimer">` ouvre une
  boîte de confirmation.
- **Messages** : `messages.success(request, "…")` s'affiche en notification (toast).
- Les comptes de démonstration apparaissent sur la page de connexion **uniquement si `DEBUG=True`**.

## Langues (français / arabe)

Le bouton **العربية / Français** de la barre supérieure change la langue (cookie `django_language`)
et passe l'interface en **RTL** pour l'arabe. Les textes sont en français dans le code
(`{% trans "…" %}`) ; les traductions arabes sont dans [locale/ar/LC_MESSAGES/django.po](locale/ar/LC_MESSAGES/django.po).

Pour traduire un nouvel écran :
1. Dans le template : `{% load i18n %}` puis `{% trans "Texte" %}` (en Python : `gettext_lazy`).
2. `python manage.py makemessages -l ar --no-obsolete -i .venv -i node_modules`
3. Renseigner les `msgstr` dans `django.po`.
4. `python manage.py compilemessages -l ar` (le fichier `django.mo` est versionné).

Utiliser les classes Tailwind logiques pour que le RTL fonctionne : `ms-/me-`, `ps-/pe-`,
`text-start/text-end`, `border-s/border-e` (et non `ml-/mr-/pl-/pr-/text-left/text-right`).

## Tests

```bash
pytest                    # SQLite en mémoire (rapide)
TEST_DB=mysql pytest      # contre MySQL
```

## Structure

```
config/settings/   base.py (commun) · dev.py · test.py — valeurs sensibles dans .env
apps/
  core/            socle : documents, signatures, audit, paramètres, générateurs PDF
  accounts/        utilisateurs, départements, filières, rôles & permissions (RBAC)
  pfe/             campagnes, sujets, binômes, candidatures, affectation (classique & Startup)
  stages/          offres, demandes, conventions, indemnisations, attestations
  suivi/           dossiers projet, livrables, journal de bord, rencontres, messagerie, archivage
  soutenances/     sessions, jurys, grilles, évaluations, PV, résultats
  notifications/   événements métier, notifications interne/email
  ia/              façade IA (doublons, chatbot, résumé, prédiction de retard)
  dashboard/       tableaux de bord par rôle
templates/  static/  database/ (schéma SQL de référence)
```

## Feuille de route

| Phase | Contenu | État |
|---|---|---|
| 0 | Socle : settings, apps, Tailwind, layout, tests | ✅ |
| 1 | Comptes et RBAC | ✅ |
| 2 | Circuit PFE classique (sujets, binômes, vœux, affectation par mérite) | ⏳ |
| 3 | Circuit Startup (idée, encadrant, incubateur) | |
| 4 | Stages (demande, convention, indemnisation, attestation) | |
| 5 | Suivi, messagerie, archivage, notifications | |
| 6 | Soutenances et évaluation | |
| 7 | Intelligence artificielle | |
| 8 | Tableaux de bord, tests, déploiement | |

Le schéma [database/pfe_stages_schema.sql](database/pfe_stages_schema.sql) est la référence de
conception (types, contraintes, règles des triggers) ; la base réelle est créée par les migrations Django.
