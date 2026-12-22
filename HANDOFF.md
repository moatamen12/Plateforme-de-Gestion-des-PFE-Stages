# Handoff: PFE-Connect, Phases 4 to 8

You are picking up this repository with Phases 0 to 6 built, on 2026-12-22. Next: Phase 7. This file records what has been built, the project's conventions, what is half-done, and what is left. Read it before touching code.

---

## 1. Project and current status

PFE-Connect is a Django platform for managing PFE (final-year projects) and internships at FSEI, Université Abdelhamid Ibn Badis, Mostaganem. It is an M2 ISI student project.

- **Language:** code identifiers, comments, UI text and commit messages are **in French**.
- **Design sources:** the spec, class diagram, sequence diagrams and BPMN files are in `DNU/`. The MySQL reference schema is `database/pfe_stages_schema.sql`.
- **Master plan:** `C:\Users\motx9\.claude\plans\acte-as-as-a-bright-music-of-7e074bb8-f145-459d-9c5e-7bca97581e74.md` (French).

| Phase | Content | Status |
|---|---|---|
| 0 | Base setup: venv, split settings, Tailwind, base layout | Done |
| 1 | Accounts, RBAC with scope, admin console, CSV import, audit log | Done |
| 2 | Classic PFE: ranked wishes, merit assignment, quotas, appeals | Done |
| 3 | Startup PFE: idea forms, 3 ranked supervisors, incubator opinion, trainings | Done |
| 4 | **Internships** | **Done.** Missing: Arabic translations, README section, visual check |
| 5 | **Project follow-up**: project file, deliverables, logbook, meetings, messaging, library | **Done.** Same three items missing |
| 6 | **Defenses and grading** | **Done** (see §6): screens, migration, tests, demo data, README, Arabic student page |
| 7 | AI module | Not started (design fixed below; other code already calls it) |
| 8 | Statistics dashboards, deployment, final tests | Not started |

**Git state.** Branch `moatamen`. Last commit: `313d4ae "safe"`, one ahead of `origin/moatamen`. The rest of Phase 6 is in the working tree, **not committed**: the user commits.

**Tests: 171 passed** on SQLite. The Phase 6 tests also pass on MySQL 8 (`TEST_DB=mysql`).

---

## 2. Ground rules from the user

1. **Secrets.** The MySQL password lives only in `.env`, which git ignores. **Never read, print or echo `.env`.** If the user pastes a password in chat, tell them not to.
2. **No commits or pushes unless the user asks.** The user commits on `moatamen` themselves. If asked to commit, end the message with
   `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
3. **Demo password** for every seeded account: `demo1234`. Emails look like `<name>@pfe.local`.
4. **Reporting style.** The user wants two things: a short "what I'll do" before starting, and a final report covering what was built, how to try it, test results and caveats. They write casually in English; answer in English.
5. **Translation rule.** Student-facing and shared pages are translated into French and Arabic, with RTL for Arabic. Staff-only pages stay **French only**: they don't `{% load i18n %}` and use plain strings.
6. **Never** test against a real MySQL with destructive commands. The test suite runs on in-memory SQLite.

---

## 3. Environment and commands

The machine runs Windows 11. Use Git Bash (POSIX syntax) or PowerShell, and always call the venv's Python.

```bash
.venv/Scripts/python.exe -m pytest -q                       # whole suite (SQLite in memory, config.settings.test)
.venv/Scripts/python.exe -m pytest apps/stages -q          # a single app
DJANGO_SETTINGS_MODULE=config.settings.test .venv/Scripts/python.exe manage.py check
DJANGO_SETTINGS_MODULE=config.settings.test .venv/Scripts/python.exe manage.py makemigrations --check --dry-run
DJANGO_SETTINGS_MODULE=config.settings.test .venv/Scripts/python.exe manage.py makemigrations <app>
npm run build:css                                           # Tailwind v4 → static/css/app.css (rerun after adding classes)
.venv/Scripts/python.exe scripts/generer_icones.py          # after adding a Heroicon name to the list in that script
```

- **Settings.** `manage.py` defaults to `config.settings.dev`, which uses MySQL credentials from `.env`. Use `config.settings.test` for `check` and `makemigrations` so no database is needed.
- **Demo data.** `python manage.py seed_demo` (`--force` if `DEBUG=False`) is idempotent. Each scenario is guarded: it returns early if its data already exists.
  - `apps/core/tests/test_seed.py` runs the whole seed on SQLite and expects exactly 4 internship requests. Update that test when you extend the seed.
- **Daily job.** `python manage.py suivi_quotidien` handles delay detection and deadline reminders. It also tries to import `apps.ia.services.alerter_risques`.
- **i18n tools.** GNU `msgfmt` and `xgettext` are on PATH; `polib` is installed in the venv. `makemessages` needs these ignore patterns:
  `--ignore "templates/accounts/admin/*" --ignore "templates/pfe/enseignant/*" --ignore "templates/pfe/filiere/*" --ignore "templates/pfe/campagnes/*" --ignore "templates/pfe/incubateur/*" --ignore "templates/pfe/plan/*" --ignore "node_modules/*" --ignore "static/*" --ignore "staticfiles/*"`
- **Earlier helper scripts** may still exist in the previous session's scratchpad. It is temporary, so they may be gone:
  - `C:\Users\motx9\AppData\Local\Temp\claude\s\948902258914\scratchpad\p2\traduire.py` fills Arabic `msgstr` entries from a Python dict using polib.
  - `C:\Users\motx9\AppData\Local\Temp\claude\s\948902258914\scratchpad\p2\capture.py` renders pages to HTML with the Django test client and `force_login`, for screenshots.
  - For screenshots, headless Edge is at `C:/Program Files (x86)/Microsoft/EdgeCore/159.0.4402.72/msedge.exe`.
- **PDF.** `xhtml2pdf` and `pypdf` are installed. CSS support is limited: use tables, never flex or grid. French accents render fine.

---

## 4. Architecture and conventions

Follow these patterns; every module uses them.

### Layers
- **`apps/<app>/models.py`:** state and simple checks.
  - Enumerations are `TextChoices` with `gettext_lazy` labels.
  - Derived values are properties or annotations, never stored.
  - Custom QuerySets play the role of the diagram's "Entrepôt" classes.
- **`apps/<app>/services.py`:** one function per business rule, decorated with `@transaction.atomic` (the unit of work). Each function:
  - locks rows with `select_for_update()`;
  - checks the rule and raises `ValidationError("message for the user, in French")` or `PermissionDenied`;
  - changes state;
  - writes the audit log with `journaliser(acteur, "CODE", cible, details)` from `apps/core/audit.py`. **Every new audit code needs a label** in `LIBELLES_ACTIONS` in the same file;
  - notifies with `notifier(users, titre, message, lien, icone)` from `apps/notifications/services.py`. This is the Observer pattern: it creates an internal notification plus an email.
- **`apps/<app>/views.py`:** access checks, then a service call.
  - Decorators: `@permission_requise("code", ...)` from `apps/accounts/permissions.py` (holding any one code is enough), and `@profil_requis(Etudiant|Enseignant|...)` from `apps/core/vues.py`, which also sets `request.profil`.
  - Run actions with `executer(request, lambda: service(...), "success message")` from `apps/core/vues.py`. It turns `ValidationError` into flash messages and returns a bool.
  - Fine-grained scope checks happen inside the view or service: `user.a_droit("code", filiere_or_departement)`.

### RBAC (`apps/accounts/rbac.py`, `catalogue.py`)
- **Catalogue.** `PERMISSIONS` and `ROLES_PAR_DEFAUT` in `catalogue.py` are the source of truth. `synchroniser_rbac()` runs after every `migrate`. A **new** permission receives its default roles; an existing permission is never changed.
- **Helpers:**
  - `a_droit(user, code, cible)` and `user.a_droit(...)`;
  - `filieres_couvertes(user, code)` and `departements_couverts(user, code)`;
  - `utilisateurs_avec_droit(code, cible)` gives notification recipients by permission. It includes administrators;
  - `utilisateurs_avec_role("RESPONSABLE_STAGES", ...)` gives recipients by role, without administrator noise. It was added in Phase 4.
- **The 13 roles** are listed in `TypeRole` in `apps/accounts/models.py`. User subtypes use multi-table inheritance: Etudiant, Enseignant, AgentAdministratif, ContactEntreprise, RepresentantIncubateur. `user.profil` returns the subclass instance.

### UI
- **Templates.** All pages extend `templates/base.html`. Design-system classes live in `static/src/input.css`: `page-header`, `page-title`, `page-subtitle`, `card`, `card-header`, `card-title`, `card-body`, `card-footer`, `btn btn-primary|secondary|ghost|danger|danger-soft|success btn-sm`, `badge badge-neutral|brand|success|warning|danger|violet`, `table`, `input`, `label`, `help`, `error-text`, `avatar`, `breadcrumb`, `link`.
- **Template tags** (`{% load ui %}`):
  - `{% icone "name" "classes" %}`: only icons listed in `apps/core/icones.py`;
  - `{{ field|tw }}`: styled widget with ARIA attributes;
  - `{{ user|initiales }}`;
  - `{{ code|libelle_action }}`: audit-log label;
  - `{{ dict|get_item:key }}`: added in Phase 4.
- **Partials:**
  - `partials/form_fields.html` (`with form=… colonnes=2`);
  - `partials/etat_vide.html` (empty state);
  - `partials/pagination.html` (uses `page` and `filtres_url`);
  - `partials/zone_depot.html` (file drop zone, `with field=… compact=True`, added in Phase 4);
  - `pfe/partials/historique.html` (timeline built from the audit log, uses `historique`).
- **Confirmations.** A destructive form gets `data-confirmer="…" data-confirmer-bouton="…"`, which opens a dialog.
- **JavaScript** (`static/js/app.js`) is vanilla, wired through `data-*` attributes:
  - drop zones;
  - polling of top-bar counters (`data-compteurs-url`, `data-compteur="notifications|messages"`);
  - contact search (`data-recherche-contacts`, `data-resultats-contacts`);
  - on-demand document summary (`data-resumer="url" data-cible="id"`, which expects JSON `{resume, mots_cles}`).
- **RTL.** Latin names and titles inside translated pages go in `<span dir="auto">…</span>` on an inner span, not on the whole block. Mirror directional icons with `rtl:rotate-180` or `rtl:-scale-x-100`.
- **Sidebar.** Entries are defined in `apps/core/navigation.py` as `Entree(libellé, icône, "app:url", ("perm", ...))`. An entry without a URL renders greyed out with "bientôt" (coming soon).
- **Dashboard to-do items.** Each app has a `taches.py`. They are concatenated in `apps/dashboard/views.py` as `taches_pour(user) + taches_stages(user) + taches_suivi(user)`.

### Shared building blocks in `apps/core` (some moved there in Phase 4)
- `generateurs.py`: `GenerateurDocument`, the Template Method pattern: `charger_modele → remplir(source) → produire (xhtml2pdf) → finaliser (Document)`.
  - `generer(source, user)` saves a `Document`; `rendre_pdf(source)` returns bytes.
  - Subclasses set `modele = "path/to/template.html"` and implement `remplir()`.
  - Base PDF layout: `templates/pdf/base.html`.
- `models.Signature(document, signataire, qualite, date_signature)`: electronic signature, unique on (document, signataire, qualite).
- `models.Document`: uploaded files are **never served directly**. Download through a view that checks rights, then `reponse_document(doc)` from `core/documents.py`. Uploads go through `enregistrer_document(fichier, user)`.
- `specifications.py`: `Specification` base class with `&` combination. `apps/pfe/specifications.py` re-exports it.
- `forms.py`: `DateInput`, `DateHeureInput`, `ChampDocument` (checks extension and size). `apps/pfe/forms.py` re-exports them.
- `vues.py`: `profil_requis`, `executer`. `apps/pfe/views.py` re-exports them as `profil_requis` and `_executer`.
- `ParametrePlateforme` has `lire`, `lire_entier`, `lire_decimal` and `lire_date`. New keys go in `PARAMETRES_PAR_DEFAUT`; they are created after `migrate` and are editable in the admin console. Keys added in Phases 4 to 7:
  - `indemnite_stage_jour_da` (300), `duree_max_stage_semaines` (26);
  - `date_fin_pfe` (2027-06-15), `jours_inactivite_retard` (21);
  - `taille_min_jury` (2);
  - `ia_seuil_similarite` (0.35), `ia_seuil_retard` (0.6), `ia_quota_quotidien` (50).
  - `apps/accounts/tests/test_console.py` now posts every default key, so new keys don't break it.

### Design patterns from the class diagram, and where they live
| Pattern | Where |
|---|---|
| Strategy | `pfe/strategies.py` (assignment); `soutenances/calcul.py` (`CalculPondere`, grades); `apps/ia` (planned) |
| Factory | `pfe/strategies.FabriqueStrategieAffectation` |
| Builder | `stages/constructeur.ConstructeurConvention` |
| State | `stages/etats.py` (`ConventionEnAttente → ConventionValidee → ConventionSignee`, plus `ConventionResiliee`) |
| Template Method | `core/generateurs.py`, subclassed by `stages/generateurs.py`, `soutenances/generateurs.py` and `suivi/views.GenerateurJournal` |
| Composite | `soutenances/models.ElementGrille`, with proxy models `Critere` and `GroupeCriteres` |
| Specification | `pfe/specifications.py`, `soutenances/specifications.py` |
| Observer | `notifications/services.notifier` (`evenement_metier` signal); `pfe/evenements.py` signals consumed by `suivi/receivers.py` |
| Unit of work | `@transaction.atomic` services |
| Facade, Proxy, Adapter | `apps/ia` (planned, §7) |

---

## 5. What was built

### Phase 4: Internships (`apps/stages`)

**Files**
- `models.py`:
  - `Entreprise` (added `email`, `telephone`; `convention_propre` = the company imposes its own documents, the SONATRACH case);
  - `OffreStage` (`ouvertes()`);
  - `DemandeStage`, the aggregate root, with statuses DEPOSEE, VALIDEE, REFUSEE, CONVENTION_GENEREE, TERMINEE, ANNULEE;
  - `ConventionStage`: field `etat` (EN_ATTENTE, VALIDEE, SIGNEE, RESILIEE), `modele` (STANDARD or ENTREPRISE), `document`, optional `document_signe`;
  - `RapportStage`, `EvaluationStagiaire`;
  - `AttestationStage` (EN_ATTENTE_ENTREPRISE → EN_ATTENTE_VICE_DOYEN → EN_ATTENTE_DOYEN → SIGNEE);
  - `DossierIndemnisation` (DEPOSE → PIECES_VERIFIEES → VALIDE → PAYE, or REJETE);
  - `PieceJustificative`;
  - helpers `PIECES_REQUISES = (RIB, ATTESTATION_ENTREPRISE)`, `NIVEAUX_INDEMNISES = ("L3", "M2")`, `mention_pour(note)`.
- Migration `0002_cycle_stage.py`.
- `etats.py` (State pattern), `constructeur.py` (Builder, plus `prochaine_reference(prefix, model)` → `FSEI/ST/2026/0001`), `generateurs.py` (agreement and certificate PDFs). PDF templates: `templates/stages/pdf/*.html` with `_signature.html`.
- `services.py`: every rule; see the internship flow below.
- `forms.py`, `views.py`, `urls.py` (namespace `stages`, prefix `/stages/`), `admin.py`, `taches.py`.
- **Templates:**
  - students (translated): `templates/stages/etudiant/{offres,demande_form,mes_stages,mon_stage,_carte_demande}.html`, plus `stages/partials/etapes.html`;
  - staff (French): `stages/{demande,liste_demandes,indemnisations,signatures}.html`, `stages/gestion/{documents,entreprises,entreprise_form}.html`, `stages/entreprise/{offres,offre_form}.html`, badges in `stages/partials/`.
- **Permissions:**

  | Permission | Default roles |
  |---|---|
  | `stage.demander` | ETUDIANT |
  | `stage.gerer` | RESPONSABLE_STAGES, ADMINISTRATEUR |
  | `offre.gerer` | ENTREPRISE |
  | `convention.signer` | VICE_DOYEN |
  | `attestation.signer` | DOYEN |
  | `indemnisation.traiter` | AGENT_COMPTABILITE |

**Internship flow** (from the BPMN files and sequence diagrams 4, 8, 9 and 10)
1. **Request.** The student files a request, spontaneous or answering an offer.
   - The start date can't be in the past. Maximum length is `duree_max_stage_semaines`. One active request per company.
   - The company contact is notified. If the company has no account, the internship office is notified instead.
2. **Company decision.** The contact decides (a refusal needs a reason). For a company without an account, the internship office records the decision (`peut_agir_pour_entreprise`). An offer closes automatically once all its places are filled.
3. **Agreement drawn up.** The internship office drafts the agreement and names the academic supervisor.
   - Standard model: a PDF is generated.
   - `convention_propre` company: the company's agreement document must be attached.
   - The student's other requests that overlap the same period are cancelled automatically.
4. **Faculty signature.** The vice-dean signs → VALIDEE (signed by the faculty). Bulk signing is on `/stages/signatures/`.
5. **Company signature.** The company signs → SIGNEE. When the internship office records a paper signature, a scan is required.
6. **Report.** The student uploads the report; only the named supervisor can approve it or request corrections.
7. **Evaluation.** The company (or the internship office) grades the intern out of 20; the mention is derived from the grade.
8. **Certificate.** The internship office issues it; this requires a signed agreement and an approved report.
   - Own-document company: the company's certificate is uploaded, the status goes straight to SIGNEE, and the internship is closed.
   - Otherwise: company signs → vice-dean countersigns → dean signs → request TERMINEE.
9. **Payment (L3/M2 only).**
   - The student uploads supporting documents and files the payment request.
   - The internship office checks each document, then forwards the file. The proposed amount is `days × indemnite_stage_jour_da`.
   - Accounting confirms the amount, then records the payment with a transfer reference. A file can be sent back (REJETE) with a reason and resubmitted.
- **Document access.** `views.roles_sur(user, demande)` returns a set among `{etudiant, entreprise, encadrant, gestion, signataire, comptabilite}`; downloads check it. A standard-model PDF is re-rendered on every download so it always shows the current signatures.

**Tests:** `apps/stages/tests/test_stages.py` (18) and `apps/core/tests/test_seed.py`.

### Phase 5: Project follow-up (`apps/suivi`)

**Models** (migration `0001_initial`)
- `DossierProjet`: OneToOne with `pfe.Affectation`; fields encadrant, co_encadrant, date_fin_prevue, statut (EN_COURS, EN_RETARD, TERMINE, SOUTENU), derniere_activite.
- `Livrable`: types RAPPORT, CODE, PRESENTATION, BP, BMC, AUTRE; statuses BROUILLON, DEPOSE, VALIDE, A_CORRIGER; flag `est_rapport_final`.
- `VersionLivrable`, `Commentaire`, `JournalDeBord`, `EntreeJournal`.
- `Rencontre`: statuses DEMANDEE, PLANIFIEE, TENUE, ANNULEE.
- `Message` and `MessageDestinataire` (through model carrying `lu`).
- `ArchiveRapport`: several checks per project are allowed; at most one *conforming* archive, enforced in the service because MySQL ignores conditional unique constraints.

**Opening a project file automatically (Observer pattern)**
- `apps/pfe/evenements.py` defines the signals `affectation_confirmee` and `affectation_modifiee`, published through `publier_confirmation()` and `publier_modification()`. They are sent from four places:
  - `pfe/services.accepter` (Startup);
  - `services_classique.publier_affectation` (classic publication);
  - `affecter_manuellement` (when results are already published);
  - `traiter_recours` (appeal accepted → `affectation_modifiee`).
- `apps/suivi/receivers.py` (connected in `SuiviConfig.ready`) calls `services.ouvrir_dossier` (idempotent) or `changer_encadrant`.
- `ouvrir_dossier` creates the logbook and the default deliverables (`LIVRABLES_PAR_DEFAUT`, plus `LIVRABLES_STARTUP` for Startup projects). Deadlines are computed relative to opening and `date_fin_pfe`.
- Default deliverable titles are marked with `gettext_noop`, so templates can show `{% trans l.titre %}`.

**Services and rules** (`apps/suivi/services.py`)
- Pair members upload versions; only supervisors approve or request corrections (a correction requires a reason and creates a comment).
- An approved deliverable is frozen. After the defense (SOUTENU) only the final thesis can still be uploaded, for library-requested corrections.
- Logbook: members only, dates not in the future.
- Meetings: the supervisor schedules (PLANIFIEE); a student requests (DEMANDEE), then the supervisor confirms. Cancel, and write minutes (→ TENUE).
- Messaging: `envoyer_message` sends to a project thread (all participants) or a direct thread. Also `conversations(user)`, `messages_directs`, `marquer_lus`, `nb_messages_non_lus`. **Any active user can message any other**; the user hasn't confirmed this.
- `suivi_quotidien()`: EN_RETARD when a deliverable is overdue or there has been no activity for more than `jours_inactivite_retard` days, and back to EN_COURS when that clears; reminders 3 days and 1 day before a deadline.
- Library:
  - `rapports_a_archiver()` returns projects SOUTENU or TERMINE with an approved final thesis that isn't archived yet;
  - `verifier_format()` checks with pypdf that the file is a PDF, readable, and contains text;
  - `archiver_rapport()`: conforming → shelf mark `BIB-PFE-2027-0001`, summary and keywords; not conforming → the thesis goes back to A_CORRIGER with a comment from the library, and the pair is notified.

**Views and URLs** (namespace `suivi`, prefix `/suivi/`)
- Pages: `mon_projet` (student), `projets` (supervisor), `projets_filiere` (`suivi.consulter`, scoped).
- `dossier` with tabs `?onglet=livrables|journal|rencontres`.
- Deliverable CRUD and the deliverable page; journal PDF export (`GenerateurJournal`, template `suivi/pdf/journal.html`).
- Messaging: `messagerie`, `messagerie/projet/<pk>`, `messagerie/avec/<user_pk>`, `messagerie/contacts/?q=` (JSON).
- Library: `bibliotheque/` (archive search, open to every logged-in user), `bibliotheque/a-archiver/`, `bibliotheque/a-archiver/<pk>/` (`archive.gerer`).
- `views.role_sur(user, dossier)` returns one of `encadrant`, `membre`, `consultation` (`suivi.consulter` on the program, or `archive.gerer`), `jury` (needs `dossier.soutenance` from Phase 6), or `None`.
- Endpoint `notifications:compteurs` returns JSON `{notifications, messages, derniere}`. The context variable `NB_MESSAGES` is set in `core/context_processors.py`, and the top bar has a messaging icon.

**Permissions:** `suivi.consulter` (ADMINISTRATEUR, RESPONSABLE_FILIERE, CHEF_DEPARTEMENT, VICE_DOYEN) and `archive.gerer` (RESPONSABLE_BIBLIOTHEQUE).

**Templates**
- Translated (shared or student pages): `suivi/{dossier,_journal,_rencontres,livrable,livrable_form,messagerie,discussion,_fils,archives,mon_projet_vide}.html` and `suivi/partials/*`.
- French (staff): `suivi/projets.html`, `suivi/bibliotheque/*`.

**Tests:** `apps/suivi/tests/test_suivi.py` (11). Its `conftest.py` re-imports fixtures from `apps/pfe/tests/conftest.py`; the `doc` fixture comes from `apps/stages/tests/conftest.py`.

### Demo data added (`apps/accounts/management/commands/seed_demo.py`)
- **Accounts:** `numidia@pfe.local` (contact for Numidia Soft); company without an account "Atelier Web Bensalem"; students `etudiant11` (Amine, L3-INFO), `etudiant12` (Kenza, M2-RSD) and `etudiant13` (Yanis, L3-INFO).
- **`_stages()`:** four offers (three published, one draft) and one internship waiting at each step:

  | Student | Company | Waiting on |
  |---|---|---|
  | Walid (`etudiant4`) | SONATRACH | the company's decision (`entreprise@pfe.local`) |
  | Amine | Numidia | the vice-dean's signature on the agreement |
  | Yanis | SONATRACH | report approval by `enseignant1` |
  | Kenza | Atelier Web Bensalem | dean signature on the certificate; payment file with accounting |

- `Command._document(nom, titre, paragraphes)` builds small real PDFs for seeded uploads.
- **Partly seeded:** the Phase 6 demo creates three project files (`_projet`), without logbook, meetings or messages. See §8.

---

## 6. Phase 6: defenses (`apps/soutenances`), done

- **Models.** `Salle`, `SessionSoutenance`, `Jury`, `ParticipationJury`, `Soutenance` (OneToOne `dossier`, related name `soutenance`; `motif` holds the reason of a cancellation or absence), `GrilleEvaluation`, `ElementGrille` (Composite: `grille` set **only on root elements**, `grille_racine` at every level), `Evaluation`, `NoteCritere`, `EvaluationBpBmc` (incubator's BP/BMC evaluator, grade and sheet), `ProcesVerbal` (with `corrections` and `date_limite_corrections`), `ResultatFinal`. Migration `0001_initial`.
- **Flow in `services.py`.** `enregistrer_session` → `constituer_jury` → `approuver_jury` → `planifier` → `publier_planning` → `marquer_tenue` or `constater_absence` → `evaluer` (each voting member) and `enregistrer_bp_bmc` (Startup) → `deliberer` → `publier_resultats` → `cloturer_session`.
- **Final grade.** `note_finale()`: mean of the voting members (`CalculPondere`), then for Startup projects combined with the BP/BMC grade, weighted by the parameter `poids_note_bp_bmc` (25 % by default, 0 removes it). With a weight above 0, deliberation waits for that grade.
- **Corrections.** `deliberer(..., corrections, date_limite)` puts the final thesis back to `A_CORRIGER` with that deadline and a comment. The pair uploads again, the supervisor approves, and the library can archive.
- **Replanning.** A cancelled or missed defense keeps its row and is replanned from its page, possibly in another session of the same program (the chosen jury decides the session).
- **Access (`views.roles_sur`).** Jury, supervisor and incubator see nothing before the schedule is published. Before deliberation only the president sees the other members' grades; the planner's history hides `EVALUATION_*` audit entries because their details contain grades. The minutes are never served to students or the incubator.
- **MySQL trap.** Delete grid elements only with `supprimer_element` or `supprimer_grille` (children first). Django's cascade sets `parent` to NULL before deleting, which breaks `ck_eg_xor` on MySQL but not on SQLite.
- **Screens.** Templates in `templates/soutenances/`; `planning/`, `grilles/`, `partials/`, `pdf/pv.html`. The live provisional grade on `evaluer.html` is the `data-grille` block of `static/js/app.js`; keep it in step with `calcul.py`.

---

## 7. Phase 7: AI (`apps/ia`), the agreed design

The plan decided "provider to be chosen at Phase 7". The recommended default is **local and offline**: no API key, no cost, no student data leaving the faculty. It sits behind the diagram's interfaces, with an **optional** LLM adapter enabled by an environment variable.

> **Before writing any code that calls an LLM API (for example the optional Claude adapter), load the `claude-api` skill.** It has the current model IDs and SDK usage. Never hard-code a key; read it from `.env` with `environ`.

### Code already calls this module; implement exactly these names
- `apps/ia/facade.py` → `class FacadeIA` with:
  - `predire_retard(dossier)` returns a `ResultatIA`. Used by `suivi/views._risques` (it catches only `ImportError`).
  - `resumer_document(document, utilisateur=None)` returns a `ResultatIA` with `.explication` (summary text), `.sources` (list of keywords) and `.est_fiable()`. Used by `suivi/views.resumer_version` (JSON for `data-resumer`) and `suivi/views.archiver` (pre-fills the summary and keywords).
- `apps/ia/services.py` → `alerter_risques()` returns the number of alerts sent. Called by `suivi_quotidien`; notify the supervisor when the score is at least `ia_seuil_retard`.
- Templates: `templates/ia/partials/jauge_risque.html` (receives `r`) and `templates/ia/partials/badge_risque.html` (receives `r`). They are included from `suivi/dossier.html` and `suivi/projets.html`.

### Classes to build (from the class diagram, frame ⑦)
- `EntreeIA(type, contenu, contexte)` and `ResultatIA(score, explication, sources, est_fiable())`.
- `StrategieIA.executer(entree)` with five strategies:
  - `StrategieDetectionDoublons` (`seuilSimilarite` = `ia_seuil_similarite`): TF-IDF cosine against current subjects, old subjects and archived theses (`ArchiveRapport.resume` and `mots_cles`). Use it on the teacher's subject form (live JSON endpoint, debounced, warns without blocking) and on `pfe:validation_sujets`.
  - `StrategieChatbot`: retrieval over a FAQ and rules model (create something like `EntreeBaseConnaissances` with question, answer, keywords and category, managed under `ia.configurer`), plus live facts (open campaigns and their dates, the user's own deadlines, assignment, defense). Extractive answer by default, with the `ia_quota_quotidien` limit. Floating chat widget for students, using fetch and JSON.
  - `StrategieResumeDocument` (`longueurMax`): pypdf text extraction, extractive summary, top-N keywords, French stop words.
  - `StrategiePredictionRetard` (`seuilAlerte`): weighted score from overdue ratio, days since the last upload or meeting, logbook entries in the last 14 days, and progress versus time elapsed. Include an explanation.
  - `StrategieClassementPertinence`: rank the candidatures a teacher receives by relevance (match between idea and teacher's past subjects, presence of BP/BMC, incubator opinion, averages). Show a score and an explanation on `pfe:candidatures_recues`; **the decision stays human**.
- `FournisseurLLM.generer(prompt)`: `FournisseurLocal` (default), `AdaptateurLLM` (optional), and `ProxyModeleIA` (lazy loading, cache, per-user quota, logging, e.g. an `AppelIA` log model).
- `BaseVectorielle` and `AdaptateurBaseVectorielle`: a local TF-IDF index.
- Permission `ia.configurer` (ADMINISTRATEUR) is already in the catalogue.

---

## 8. Phase 8, and remaining cross-cutting work

- **Statistics** (permission `statistiques.consulter` already exists): replace the greyed-out sidebar entries "Statistiques de filière" (RESPONSABLE_FILIERE), "Statistiques" (VICE_DOYEN) and "Statistiques de la faculté" (DOYEN). Cover subjects by status, assignment rate, rank of wish obtained, supervisor workload, project progress, internships and agreements by state, companies, and defenses and grades.
  - **Load the `dataviz` skill before writing any chart.**
  - No CDN: render charts as server-side SVG or HTML with vanilla-JS tooltips, or vendor a library into `static/`.
  - Include a table view, legends, and the palette validator the skill provides.
- **Deployment:** `config/settings/prod.py` (security headers, HSTS, secure cookies, `ALLOWED_HOSTS` from env, `manage.py check --deploy` clean), a `Dockerfile` (gunicorn), `docker-compose.yml` (web + MySQL 8 + nginx for static and media), `collectstatic`, and the daily `suivi_quotidien` via cron.
- **Seed for Phase 5** (Phase 6 is seeded: `_soutenances`, students `etudiant14` to `etudiant19`):
  - a confirmed Startup project with a project file: for example new students in M2-ISI, an idea accepted by `enseignant2`, a favourable incubator opinion. Then uploaded versions, comments, logbook entries, meetings, messages;
  - a 2025-2026 history: defended projects with archived theses (feeds library search and AI duplicate detection), plus one defended project whose thesis is still to archive, for the `biblio@pfe.local` demo.

  Keep existing Phase 2 and 3 scenarios unchanged: Lina and Omar's application must stay pending, and the classic campaign must stay open.
- **Arabic translations.** Run `makemessages -l ar` with the ignore list from §3, translate every new `msgid`, then `compilemessages` (or `msgfmt`) and check that `msgfmt --check` passes. Sources of new strings:
  - `templates/stages/etudiant/*`, `stages/partials/etapes.html`;
  - every translated `templates/suivi/*` file;
  - `templates/partials/zone_depot.html`, `templates/partials/topbar.html` (messaging labels);
  - `gettext_lazy` labels in `stages/forms.py` (student forms) and `suivi/forms.py`;
  - `N_()` labels in `stages/services.etapes()` and `suivi/services.LIVRABLES_*`;
  - model choice labels and `core/audit.py` labels;
  - `stages/taches.py` and `suivi/taches.py`.

  The Phase 6 student page, its tasks, audit labels and the whole sidebar are already translated.
- **Visual check** of every new screen, French and Arabic, desktop and 390 px wide.
- **README:** add sections for Phases 4 to 8 with demo scenarios, and update the demo accounts table (add `numidia@pfe.local`, `etudiant11` to `etudiant13`). The login page's demo-account list is `COMPTES_DEMO` in `core/context_processors.py`.
- **MySQL.** I have not applied the new migrations to the user's MySQL database (`core 0003`, `stages 0002`, `suivi 0001`, `soutenances 0001`). Tell the user to run `migrate`, `seed_demo` and `npm run build:css`.

---

## 9. Choices the user has not confirmed yet

Mention these in the final report:
1. **Certificate signatures:** company, then vice-dean countersigns, then dean. Own-document companies (SONATRACH) issue their certificate directly, without faculty signatures.
2. **Companies without an account:** the internship office records their decisions and signatures; a scan is required.
3. **Payment:** only L3 and M2. Required documents are a bank statement (RIB) and an attendance certificate. The amount is days × `indemnite_stage_jour_da`; **300 DA is a placeholder**, not a real rate.
4. **Overlapping requests:** drawing up an agreement cancels the student's other requests for an overlapping period.
5. **Cancelled agreement:** cancelling an agreement cancels the internship (request ANNULEE).
6. **Direct messages:** any active user can message any other directly.
7. **Library timing:** archiving happens after the defense, once the final thesis is approved. Re-uploading the thesis stays possible after the defense.
8. **Juries:** at least 2 voting members and exactly one president; approval by the department head or vice-dean; any change removes approval. The supervisor missing from the jury is a warning, not a block.
9. **Delays:** a project is "late" when a deadline is missed or after 21 days without activity.
10. **BP/BMC weight:** the BPMN says the incubator sends a grade to the jury but gives no weight; 25 % is an assumption.
11. **Failing grade:** a project defended with less than 10 is SOUTENU like the others; no second defense is planned for it.

---

## 10. Things that are easy to get wrong

- Don't call `.update(confirmee=True)` on assignments without also calling `publier_confirmation(...)`. Querysets don't send the event, and no project file would open.
- `ElementGrille` needs `grille` set on root elements only, but `grille_racine` set on **all** elements. `GroupeCriteres.ajouter()` handles this.
- Staff templates use plain French strings, with no `{% load i18n %}`, so they produce no `msgid` entries. Student and shared templates must use `{% trans %}` and `{% blocktrans %}` everywhere.
- Mind the habit that produced bugs here: stray, empty `{% for … %}{% endfor %}` lines in templates. Search for them after writing a template.
- New Tailwind classes only exist after `npm run build:css`.
- New icons must be added to `scripts/generer_icones.py`, then the script re-run. `{% icone %}` renders nothing for an unknown name.
