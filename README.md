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

# 5. Lancer
python manage.py runserver
```

> ⚠️ **Ne pas lancer `migrate` avant la phase 1.** Le modèle utilisateur personnalisé
> (`AUTH_USER_MODEL = "accounts.Utilisateur"`) doit exister avant la toute première migration.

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
| 1 | Comptes et RBAC | ⏳ |
| 2 | Circuit PFE classique (sujets, binômes, vœux, affectation par mérite) | |
| 3 | Circuit Startup (idée, encadrant, incubateur) | |
| 4 | Stages (demande, convention, indemnisation, attestation) | |
| 5 | Suivi, messagerie, archivage, notifications | |
| 6 | Soutenances et évaluation | |
| 7 | Intelligence artificielle | |
| 8 | Tableaux de bord, tests, déploiement | |

Le schéma [database/pfe_stages_schema.sql](database/pfe_stages_schema.sql) est la référence de
conception (types, contraintes, règles des triggers) ; la base réelle est créée par les migrations Django.
