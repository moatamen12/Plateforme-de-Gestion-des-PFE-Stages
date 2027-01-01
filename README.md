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
python manage.py seed_demo        # facultatif : un compte par rôle et des données pour chaque cas d'utilisation

# 6. Lancer
python manage.py runserver        # http://127.0.0.1:8000
```

`seed_demo` est relançable : rien n'est supprimé, et un scénario déjà en place n'est pas rejoué. Aucun email n'est envoyé.
Les noms, entreprises et notes sont fictifs.

**Un exemple prêt pour chaque cas d'utilisation**

| Cas d'utilisation | Compte | Où regarder |
|---|---|---|
| Former un groupe, répondre à une invitation | etudiant28 (invité), etudiant29 (seul) | *Mon groupe* |
| Ajouter un étudiant à un projet déjà accepté | etudiant51 (invité par etudiant50), enseignant5 | *Mon groupe* ; *Projets encadrés* |
| Classer ses vœux | etudiant4 (forme d'abord son groupe), etudiant5 (déjà classés) | *Mon groupe* ; *Mes vœux* |
| Déposer un recours, le traiter | etudiant32, puis resp.rsd | *Mes vœux* ; *Recours* |
| Groupe resté sans sujet, affectation manuelle | etudiant34, resp.rsd | *Affectation* |
| Proposer un sujet, le corriger après refus | enseignant4 | *Mes sujets* |
| Valider ou refuser un sujet, sujets similaires | resp.isi, chef.pc | *Validation des sujets* |
| Proposer une idée Startup, suivre les décisions | etudiant25 | *Mes candidatures* |
| Candidature à modifier | etudiant24 | *Mes candidatures* |
| Accepter ou refuser une candidature | enseignant5, enseignant1 | *Candidatures reçues* |
| Donner un avis sur un BP/BMC, organiser une formation | incubateur | *Idées Startup* ; *Formations* |
| Suivre un projet : livrables, journal, rencontres, discussion | etudiant20, enseignant3 | *Mon projet* ; *Projets encadrés* |
| Projet en retard | etudiant22, enseignant4 | *Mon projet* ; *Projets encadrés* |
| Demander un stage | etudiant11, stagiaire1 à stagiaire3 | *Offres de stage* ; *Mes stages* |
| Accepter ou refuser un stage à deux | stagiaire1 (invité par stagiaire3) | *Mes stages* |
| Régler le nombre d'étudiants par projet | doyen, vicedoyen | *Taille des groupes* |
| Publier une offre, répondre, signer | dahra, numidia, entreprise | *Mes offres* ; *Demandes reçues* |
| Établir conventions et attestations | stages, puis vicedoyen et doyen | *Demandes de stage* ; *Documents à signer* ; *Attestations à signer* |
| Rapport de stage à déposer, à corriger | stagiaire7, stagiaire8 | *Mes stages* |
| Indemnisation : vérifier, valider, payer | stages, compta | *Indemnisations* |
| Planifier, constituer un jury, l'approuver | resp.isi, puis chef.mi | *Planning des soutenances* ; *Jurys à approuver* |
| Noter, délibérer | enseignant3, resp.rsd | *Soutenances* |
| Note BP/BMC d'un projet Startup | incubateur | *Soutenances Startup* |
| Publier les notes | chef.mi | *Publication des notes* |
| Archiver un mémoire, chercher dans la bibliothèque | biblio, puis tout compte | *Rapports à archiver* ; *Bibliothèque des PFE* |
| Consulter les statistiques | resp.isi (filière), chef.mi (département), vicedoyen et doyen (faculté), stages (stages seuls) | *Statistiques* |
| Comptes, rôles, import CSV, paramètres, journal d'audit | admin, scolarite | *Administration* |

Sans données de démo : `python manage.py createsuperuser` crée un compte technique avec tous les droits.

## Comptes et habilitations (RBAC)

- Connexion par **email**. Un compte créé dans la console reçoit un **lien d'activation** par email
  pour choisir son mot de passe (en dev, l'email s'affiche dans le terminal du `runserver`).
- Un utilisateur détient des **rôles** (`AttributionRole`), chacun sur une **portée** :
  Faculté, un Département (et ses filières) ou une Filière, pendant une période.
- **Qui peut avoir quel rôle** (`ROLES_PAR_TYPE` dans [apps/accounts/models.py](apps/accounts/models.py)) :

  | Compte | Rôles possibles |
  |---|---|
  | Étudiant | Étudiant seulement |
  | Contact entreprise | Entreprise d'accueil seulement |
  | Représentant incubateur | Responsable de l'incubateur seulement |
  | Agent administratif | **un seul** parmi Administrateur, Responsable de la bibliothèque, Agent de comptabilité |
  | Enseignant | un ou plusieurs parmi tous les autres : Enseignant, Doyen, Vice-doyen, Chef de département, Responsable de filière, Responsable des stages, Agent de scolarité, Responsable de l'incubateur |

  `python manage.py verifier_roles` liste les comptes qui ne respectent pas ce tableau ;
  `python manage.py verifier_roles --corriger` retire leurs rôles interdits (jamais le dernier administrateur).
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
- **Thème sombre** : bouton soleil / lune de la barre supérieure (menu du compte sur téléphone) ;
  clair, sombre ou système, gardé dans le navigateur. Les couleurs sombres sont dans `input.css`
  sous `:root[data-theme="dark"]` : les classes habituelles (`bg-white`, `text-slate-700`…) s'adaptent
  seules. N'utiliser que les palettes slate, brand, emerald, amber, red et violet.
- Les comptes de démonstration apparaissent sur la page de connexion **uniquement si `DEBUG=True`**.

## Langues (français / arabe)

Le bouton **العربية / Français** de la barre supérieure change la langue (cookie `django_language`)
et passe l'interface en **RTL** pour l'arabe. **Toutes les pages** sont traduites, administration comprise. Restent en français :
les PDF officiels, les e-mails de notification et ce que les utilisateurs saisissent. Les textes sont en français dans le code
(`{% trans "…" %}`) ; les traductions arabes sont dans [locale/ar/LC_MESSAGES/django.po](locale/ar/LC_MESSAGES/django.po).

Pour traduire un nouvel écran :
1. Dans le template : `{% load i18n %}` puis `{% trans "Texte" %}` (en Python : `gettext_lazy`).
2. `python manage.py makemessages -l ar --no-obsolete -i "node_modules/*" -i "static/*" -i "staticfiles/*" -i "media/*" -i "apps/*/tests/*"`
3. Renseigner les `msgstr` dans `django.po`.
4. `python manage.py compilemessages -l ar` (le fichier `django.mo` est versionné).

Les notifications et le journal d'audit sont enregistrés en français et traduits à l'affichage (`{{ texte|relire }}`) :
ajouter le modèle de tout nouveau texte dans `MODELES` ([apps/core/textes.py](apps/core/textes.py)).

Utiliser les classes Tailwind logiques pour que le RTL fonctionne : `ms-/me-`, `ps-/pe-`,
`text-start/text-end`, `border-s/border-e` (et non `ml-/mr-/pl-/pr-/text-left/text-right`).

## Nombre d'étudiants par projet

Le **doyen** ou le **vice-doyen** fixe un minimum et un maximum pour chaque type de travail, dans *Taille des groupes*
(permission `groupe.taille`) :

| Type | Au départ |
|---|---|
| PFE classique | 1 à 2 étudiants |
| PFE Startup | 1 à 2 étudiants |
| Stage | 1 étudiant |

- Les valeurs vont de 1 à 10 et s'appliquent aussitôt. Un groupe déjà formé garde ses membres, même au-dessus du maximum.
- Un groupe sous le minimum ne peut ni classer de nouveaux vœux, ni postuler, ni proposer une idée.
- **Inviter** : un étudiant peut inviter tout étudiant de sa filière qui n'a pas encore de projet, même s'il est déjà dans un
  groupe ou a déjà postulé, sans dépasser le maximum. L'invité accepte ou refuse. S'il accepte, il quitte son ancien groupe,
  dont les membres sont prévenus et gardent leurs candidatures. S'il y était seul, ses candidatures sont retirées.
- **Projet déjà accepté** : tant que le maximum n'est pas atteint, l'encadrant peut ajouter un étudiant depuis la page du
  projet (*Projets encadrés*). Un membre peut aussi inviter un camarade depuis *Mon groupe* : quand celui-ci a dit oui,
  l'encadrant l'accepte ou le refuse. Ce n'est plus possible une fois la soutenance planifiée.
- **Stage à plusieurs** : un étudiant choisit ses camarades dans sa demande. L'entreprise ne la reçoit qu'une fois tous
  d'accord, et répond pour tout le groupe. Chacun garde sa convention, son rapport et son attestation.
- Si deux personnes modifient ces valeurs en même temps, la seconde est prévenue et rien n'est écrasé.

## Circuit PFE classique (phase 2)

| Acteur | Ce qu'il fait |
|---|---|
| Vice-doyen | Établit le **plan d'action** : quota de sujets publiés par filière — *Plan d'action & quotas* |
| Chef de département | Crée la campagne classique (période des vœux), peut la **clôturer** plus tôt |
| Enseignant | Propose ses sujets ; voit combien de groupes les ont classés ; *Groupes encadrés* |
| Responsable de filière | Publie les sujets (dans la limite du quota), **lance l'affectation par mérite**, ajuste, **publie**, traite les **recours** |
| Étudiant | Choisit son parcours (un seul par an : classique **ou** Startup), classe jusqu'à 5 vœux, consulte le résultat, dépose un recours |

L'algorithme (patron Stratégie, [apps/pfe/strategies.py](apps/pfe/strategies.py)) : les groupes sont
classés par **moyenne** (départage : meilleur rang individuel, puis ancienneté du groupe) ; chacun,
du premier au dernier, reçoit **le premier de ses vœux encore disponible** (capacité du sujet et
charge de l'encadrant, patron Spécification). Tant que les vœux sont ouverts, l'écran *Affectation*
affiche une **simulation** (calcul exécuté puis annulé). Après la clôture, le calcul crée des
affectations **provisoires**, invisibles pour les étudiants : le responsable affecte à la main les
groupes restés sans sujet, peut recalculer (les affectations manuelles sont conservées), puis
**publie** — vœux statués, groupes et encadrants notifiés. Un recours est possible pendant
`delai_recours_jours` (7 par défaut) ; le nombre de vœux est réglé par `nb_max_voeux`
(*Administration → Paramètres*). Services : [apps/pfe/services_classique.py](apps/pfe/services_classique.py).

**Scénario de démonstration** : `etudiant5@pfe.local` (Yasmine) modifie ses vœux ;
`resp.isi@pfe.local` voit la simulation (*Affectation*) ; `chef.mi@pfe.local` clôture la campagne
classique (*Campagnes PFE*) ; `resp.isi` lance, affecte Bilal à la main, publie ;
`etudiant6@pfe.local` (Anis, 2ᵉ vœu) dépose un recours que `resp.isi` traite (*Recours*).

## Circuit PFE Startup (phase 3)

| Acteur | Ce qu'il fait |
|---|---|
| Chef de département | Crée la campagne (dates d'ouverture/clôture) — *Campagnes PFE* |
| Vice-doyen | Fixe la capacité maximale des sujets (groupes par sujet) |
| Enseignant | Propose des sujets Startup ; accepte, refuse (motif) ou demande des modifications |
| Responsable de filière | Valide, publie ou refuse (motif) les sujets de sa filière |
| Étudiant | Forme son groupe (taille fixée par le doyen ou le vice-doyen), postule à un sujet ou propose son idée à 1–3 encadrants classés |
| Incubateur | Donne son avis sur le BP/BMC (favorable / à corriger / défavorable), planifie les formations |

Règles appliquées dans [apps/pfe/services.py](apps/pfe/services.py) : une candidature acceptée crée
l'affectation, marque le sujet « affecté » quand il est complet, annule les autres candidatures du
groupe et notifie tout le monde ; une idée refusée passe automatiquement à l'encadrant suivant ;
capacité du sujet et charge maximale de l'encadrant vérifiées (patron Spécification). Les documents
(BP, BMC) ne sont téléchargeables que par les personnes concernées.

## Soutenances et évaluation (phase 6)

| Acteur | Ce qu'il fait |
|---|---|
| Responsable de filière | Crée la **session** (juin, septembre), les **salles** et les **jurys**, place les projets, **publie le planning** |
| Chef de département | **Approuve les jurys**, gère les **grilles** (avec le vice-doyen), **publie les notes** |
| Président du jury | Ouvre la séance ou **constate l'absence** du groupe, note, **délibère** et signe le procès-verbal |
| Membres du jury | Notent sur la grille (brouillon puis validation) ; les invités assistent sans noter |
| Incubateur | PFE Startup : désigne l'évaluateur du **BP/BMC**, puis transmet sa note et sa fiche au jury |
| Étudiant | *Ma soutenance* : date, salle et jury, puis note, mention et corrections à déposer |

Règles principales, dans [apps/soutenances/services.py](apps/soutenances/services.py) :
- conflits de salle, de membre du jury et d'étudiant contrôlés à chaque planification (patron Spécification) ;
- rien n'est visible des étudiants ni du jury avant la publication du planning, qui exige des jurys approuvés ;
- grille en arbre (patron Composite) : chaque niveau pèse 100 % ; note sur 20 calculée par `CalculPondere` (patron Stratégie) ;
- note finale = moyenne des membres votants ; en Startup, la note BP/BMC compte pour `poids_note_bp_bmc` (25 % par défaut,
  *Administration → Paramètres* ; 0 la retire) ;
- si le jury demande des corrections, le rapport final repasse « à corriger » avec une échéance ; une fois revalidé par
  l'encadrant, il part à la bibliothèque ;
- une soutenance annulée ou non tenue se replanifie depuis sa fiche, au besoin dans une autre session.

**Scénario de démonstration** (Startup, Nour et Rayan) : `enseignant1@pfe.local` (président) ouvre la séance et note ;
`enseignant2@pfe.local` note ; `incubateur@pfe.local` transmet la note BP/BMC ; `enseignant1` délibère et télécharge le PV ;
`chef.mi@pfe.local` publie ; `etudiant14@pfe.local` voit sa note. Planification : `chef.mi` approuve le jury 2, puis
`resp.isi@pfe.local` place le projet d'Imene et Sofia.

## Assistant et intelligence artificielle (phase 7)

| Fonction | Où | Gemini |
|---|---|---|
| **Assistant** : répond en français, en arabe ou en anglais sur le règlement et la situation de l'utilisateur | Bouton rond en bas de chaque page | oui, facultatif |
| Sujets similaires | Pendant la saisie d'un sujet, et sur *Validation des sujets* | non |
| Pertinence des candidatures Startup | *Candidatures reçues* ; l'enseignant décide | non |
| Risque de retard | *Projets encadrés* et fiche du projet ; alerte de l'encadrant par `suivi_quotidien` | non |
| Résumé et mots-clés d'un rapport PDF | Page d'un livrable, archivage à la bibliothèque | seulement si autorisé |

**Activer Gemini (palier gratuit).**
1. Créer une clé sur [aistudio.google.com/apikey](https://aistudio.google.com/apikey).
2. Ajouter `GEMINI_API_KEY=…` au fichier `.env` (jamais dans le code ni dans Git).
3. Redémarrer le serveur, puis `python manage.py tester_ia`, ou *Administration → Assistant IA → Tester la connexion*.

Sans clé, ou quand le quota gratuit est épuisé, l'assistant répond quand même : il choisit la réponse officielle ou
l'outil le plus proche de la question. L'utilisateur est prévenu quand Gemini est indisponible.

- **Outils** ([apps/ia/outils.py](apps/ia/outils.py)) : l'assistant consulte les échéances, le projet, la soutenance, les
  stages, les sujets ou les offres de la personne connectée. Il ne modifie rien.
- **Réponses officielles** : modifiables dans *Administration → Assistant IA*, en français et en arabe. `{nb_max_voeux}`
  et les autres paramètres y sont remplacés par leur valeur du moment.
- **Données personnelles** : sur le palier gratuit, Google peut réutiliser les textes envoyés. Le nom de l'utilisateur,
  les emails et les longs numéros sont masqués avant l'envoi, et les outils ne donnent ni nom ni note. Le reste de la question
  part tel quel. Les rapports sont résumés sur le serveur, sauf si `ia_documents_externes` vaut 1.
- **Réglages** (*Administration → Paramètres*) : `ia_quota_quotidien`, `ia_seuil_similarite`, `ia_seuil_retard`,
  `ia_documents_externes`. Modèles : `GEMINI_MODELES` dans `.env`, essayés dans l'ordre.

**À essayer** : `etudiant14@pfe.local` demande « Quand est ma soutenance ? » ; `enseignant1@pfe.local` propose un sujet
« Détection de la fraude bancaire » et voit l'alerte ; `admin@pfe.local` ouvre *Assistant IA*.

## Tests

```bash
pytest                    # SQLite en mémoire (rapide)
TEST_DB=mysql pytest      # contre MySQL
```

## Déploiement (mise en ligne)

Procédure pour un serveur **Ubuntu 24.04** neuf. Matériel conseillé : 2 vCPU, 4 Go de mémoire et 80 Go de disque
pour une faculté ; 1 Go de mémoire suffit pour une démonstration (voir l'étape 1).

```
Navigateur ──HTTPS──► nginx ──► Gunicorn (127.0.0.1:8000) ──► Django ──► MySQL 8
                        └── /static/ ──► staticfiles/
```

| Fichier | Rôle |
|---|---|
| [config/settings/prod.py](config/settings/prod.py) | Réglages en ligne : `DEBUG=False`, HTTPS, cookies sécurisés, erreurs dans le journal du serveur |
| [config/middleware.py](config/middleware.py) | Retrouve la vraie adresse du visiteur derrière nginx (journal d'audit) |
| [requirements-prod.txt](requirements-prod.txt) | `requirements.txt` + Gunicorn |

> **Aucun secret dans ce dépôt.** Les mots de passe et les clés sont uniquement dans le fichier `.env` du serveur, ignoré
> par Git. Dans les commandes, remplacer `VOTRE_DOMAINE` et `ADRESSE_DU_DEPOT` par vos valeurs, sans les enregistrer ici.

### Variables du fichier `.env`

| Variable | Rôle |
|---|---|
| `SECRET_KEY` | Clé de Django, longue et aléatoire, différente de celle du développement |
| `ALLOWED_HOSTS` | Nom de domaine du site, sans `https://` |
| `SITE_URL` | Adresse complète, avec `https://` : utilisée dans les liens des emails |
| `HTTPS` | `False` pendant l'installation, `True` dès que le certificat est en place |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | Base MySQL, avec un utilisateur réservé au site (jamais `root`) |
| `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` | Envoi des emails. Avec Gmail : un *mot de passe d'application*, pas celui du compte |
| `GEMINI_API_KEY` | Facultatif : assistant IA |

### Installation sur le serveur

**1. Programmes et utilisateur du site.** N'ouvrir que les ports 22, 80 et 443 dans le pare-feu.

```bash
sudo apt update && sudo apt upgrade -y
sudo apt install -y git nginx mysql-server python3-venv python3-dev build-essential pkg-config default-libmysqlclient-dev certbot python3-certbot-nginx
sudo timedatectl set-timezone Africa/Algiers
sudo adduser --system --group --home /srv/pfe --shell /bin/bash pfe
sudo chmod 711 /srv/pfe
```

<details>
<summary>Serveur de 1 Go de mémoire : ajouter 2 Go de swap et réduire MySQL</summary>

```bash
sudo fallocate -l 2G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
sudo tee /etc/mysql/mysql.conf.d/pfe.cnf > /dev/null <<'EOF'
[mysqld]
performance_schema = OFF
mysqlx = OFF
innodb_buffer_pool_size = 64M
max_connections = 30
EOF
sudo chmod 644 /etc/mysql/mysql.conf.d/pfe.cnf
sudo systemctl restart mysql
```

</details>

**2. Code.** Si le dépôt est privé, créer une clé avec `ssh-keygen` sous l'utilisateur `pfe` et l'ajouter dans les
*Deploy keys* du dépôt, en lecture seule.

```bash
sudo -iu pfe
git clone ADRESSE_DU_DEPOT app
cd app
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-prod.txt
mkdir -p media && chmod 700 media
cat >> ~/.profile <<'EOF'
export DJANGO_SETTINGS_MODULE=config.settings.prod
cd ~/app && source .venv/bin/activate
EOF
exit
```

**3. Base de données et `.env`.** Ce bloc génère le mot de passe de la base et la clé de Django, et les écrit seulement
sur le serveur. À exécuter une seule fois : il remplace le fichier `.env`.

```bash
DBPASS=$(openssl rand -hex 16)
KEY=$(openssl rand -hex 32)

sudo mysql <<EOF
CREATE DATABASE IF NOT EXISTS pfe CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER IF NOT EXISTS 'pfe'@'localhost' IDENTIFIED BY '$DBPASS';
ALTER USER 'pfe'@'localhost' IDENTIFIED BY '$DBPASS';
GRANT ALL PRIVILEGES ON pfe.* TO 'pfe'@'localhost';
EOF

sudo tee /srv/pfe/app/.env > /dev/null <<EOF
SECRET_KEY=$KEY
ALLOWED_HOSTS=VOTRE_DOMAINE
SITE_URL=https://VOTRE_DOMAINE
HTTPS=False

DB_NAME=pfe
DB_USER=pfe
DB_PASSWORD=$DBPASS
DB_HOST=localhost
DB_PORT=3306
EOF
sudo chown pfe:pfe /srv/pfe/app/.env
sudo chmod 600 /srv/pfe/app/.env
mysql_tzinfo_to_sql /usr/share/zoneinfo 2>/dev/null | sudo mysql mysql
```

Ajouter ensuite les variables `EMAIL_…` et `GEMINI_API_KEY` avec `sudo nano /srv/pfe/app/.env`.

**4. Tables, fichiers statiques et compte administrateur.**

```bash
sudo -iu pfe
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py createsuperuser
exit
```

**5. Gunicorn et nginx.**

<details>
<summary>Service <code>/etc/systemd/system/pfe.service</code></summary>

```bash
sudo tee /etc/systemd/system/pfe.service > /dev/null <<'EOF'
[Unit]
Description=PFE-Connect
After=network.target mysql.service

[Service]
User=pfe
WorkingDirectory=/srv/pfe/app
Environment=DJANGO_SETTINGS_MODULE=config.settings.prod
ExecStart=/srv/pfe/app/.venv/bin/gunicorn config.wsgi:application --bind 127.0.0.1:8000 --workers 2 --timeout 60
Restart=always

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now pfe
```

</details>

<details>
<summary>Site <code>/etc/nginx/sites-available/pfe</code></summary>

```bash
sudo tee /etc/nginx/sites-available/pfe > /dev/null <<'EOF'
server {
    listen 80;
    server_name VOTRE_DOMAINE;
    client_max_body_size 25M;

    location /static/ {
        alias /srv/pfe/app/staticfiles/;
        add_header Cache-Control "no-cache";
    }

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
EOF
sudo ln -sf /etc/nginx/sites-available/pfe /etc/nginx/sites-enabled/pfe
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl restart nginx
```

</details>

nginx ne sert jamais le dossier `media/` : les documents passent par Django, qui vérifie les droits.

**6. HTTPS.** Le nom de domaine doit déjà pointer vers le serveur.

```bash
sudo certbot --nginx -d VOTRE_DOMAINE
sudo sed -i 's/^HTTPS=.*/HTTPS=True/' /srv/pfe/app/.env
sudo systemctl restart pfe
sudo certbot renew --dry-run
```

### Mettre à jour le site

```bash
sudo pfe-backup                   # voir « Sauvegardes »
sudo -iu pfe
git pull
pip install -r requirements-prod.txt
python manage.py migrate
python manage.py collectstatic --noinput
exit
sudo systemctl restart pfe
```

`static/css/app.css` est versionné : lancer `npm run build:css` avant le commit quand un style change. Node.js n'est pas
nécessaire sur le serveur.

### Sauvegardes et tâche quotidienne

Chaque nuit, la base (14 jours gardés) et les fichiers déposés sont copiés dans `/var/backups/pfe`. Chaque matin,
`suivi_quotidien` signale les retards et envoie les rappels d'échéance.

```bash
sudo tee /usr/local/bin/pfe-backup > /dev/null <<'EOF'
#!/bin/bash
set -e
umask 077
mkdir -p /var/backups/pfe
cd /var/backups/pfe
mysqldump --single-transaction pfe | gzip > base-$(date +%F).sql.gz
cp -au /srv/pfe/app/media .
find . -maxdepth 1 -name 'base-*' -mtime +14 -delete
EOF
sudo chmod +x /usr/local/bin/pfe-backup
sudo tee /etc/cron.d/pfe > /dev/null <<'EOF'
30 2 * * * root /usr/local/bin/pfe-backup
0 6 * * * pfe cd /srv/pfe/app && DJANGO_SETTINGS_MODULE=config.settings.prod .venv/bin/python manage.py suivi_quotidien
EOF
sudo pfe-backup                   # première sauvegarde
```

Ces copies contiennent des données personnelles : les garder aussi hors du serveur, dans un endroit privé, jamais dans ce dépôt.

### Données de démonstration en ligne

`seed_demo` est refusé en ligne sans `--force`. Le mot de passe `demo1234` est public, puisqu'il est écrit dans ce fichier :
**le remplacer aussitôt** sur tous les comptes de démonstration.

```bash
sudo -iu pfe
python manage.py seed_demo --force
python manage.py shell -c "from apps.accounts.models import Utilisateur as U; from django.contrib.auth.hashers import make_password as m; print(U.objects.filter(email__endswith='@pfe.local').update(password=m('NOUVEAU-MOT-DE-PASSE')))"
exit
```

### Avant d'ouvrir le site

- [ ] `.env` appartient à `pfe`, avec les droits `600`, et n'a jamais été ajouté à Git.
- [ ] `SECRET_KEY` et le mot de passe de la base sont différents de ceux du développement.
- [ ] `HTTPS=True`, et `http://` renvoie vers `https://`.
- [ ] Aucun compte n'a encore le mot de passe `demo1234`.
- [ ] `python manage.py sendtestemail VOTRE_ADRESSE` arrive bien.
- [ ] Une sauvegarde existe dans `/var/backups/pfe`.

### En cas de problème

| Symptôme | À vérifier |
|---|---|
| 502 Bad Gateway | Gunicorn est arrêté : `sudo journalctl -u pfe -n 50 --no-pager` |
| 400 Bad Request | Le domaine manque dans `ALLOWED_HOSTS` ; corriger puis `sudo systemctl restart pfe` |
| Page sans mise en forme | Relancer `collectstatic`, puis `sudo chmod -R a+rX /srv/pfe/app/staticfiles` |
| Certbot échoue | Le domaine ne pointe pas vers le serveur, ou le port 80 est fermé |
| Aucun email | Lignes `EMAIL_…` du `.env`, puis `sudo systemctl restart pfe` |

## Structure

```
config/settings/   base.py (commun) · dev.py · test.py · prod.py (en ligne) — valeurs sensibles dans .env
apps/
  core/            socle : documents, signatures, audit, paramètres, générateurs PDF
  accounts/        utilisateurs, départements, filières, rôles & permissions (RBAC)
  pfe/             campagnes, sujets, groupes, candidatures, affectation (classique & Startup)
  stages/          offres, demandes, conventions, indemnisations, attestations
  suivi/           dossiers projet, livrables, journal de bord, rencontres, messagerie, archivage
  soutenances/     sessions, jurys, grilles, évaluations, PV, résultats
  notifications/   événements métier, notifications interne/email
  ia/              façade IA : assistant (Gemini ou local), doublons, pertinence, résumé, risque de retard
  dashboard/       tableaux de bord par rôle
templates/  static/  database/ (schéma SQL de référence)
```

## Feuille de route

| Phase | Contenu | État |
|---|---|---|
| 0 | Socle : settings, apps, Tailwind, layout, tests | ✅ |
| 1 | Comptes et RBAC | ✅ |
| 2 | Circuit classique (plan d'action, vœux, affectation par mérite, publication, recours) | ✅ |
| 3 | Circuit Startup (groupes, sujets, idées, décisions, incubateur, formations, notifications) | ✅ |
| 4 | Stages (demande, convention, indemnisation, attestation) | ✅ |
| 5 | Suivi, messagerie, archivage, notifications | ✅ |
| 6 | Soutenances et évaluation | ✅ |
| 7 | Intelligence artificielle (assistant Gemini, doublons, pertinence, résumé, risque de retard) | ✅ |
| 8 | Tableaux de bord, tests, déploiement | |

Le schéma [database/pfe_stages_schema.sql](database/pfe_stages_schema.sql) est la référence de
conception (types, contraintes, règles des triggers) ; la base réelle est créée par les migrations Django.
