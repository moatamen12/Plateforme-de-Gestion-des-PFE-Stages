# Handoff: PFE-Connect, Phases 4 to 8

You are picking up this repository with Phases 0 to 7 and the statistics of Phase 8 built, on 2026-12-23. Next: deployment. This file records what has been built, the project's conventions, what is half-done, and what is left. Read it before touching code.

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
| 4 | **Internships** | **Done.** Missing: README section |
| 5 | **Project follow-up**: project file, deliverables, logbook, meetings, messaging, library | **Done.** Same item missing |
| 6 | **Defenses and grading** | **Done** (see §6): screens, migration, tests, demo data, README, Arabic student page |
| 7 | **AI module**: Gemini assistant with local fallback, similar subjects, relevance, summaries, late risk | **Done** (see §7). Not yet tried with a real Gemini key |
| 8 | Statistics dashboards, deployment, final tests | **Statistics done** (see §8). Deployment not started |

**Git state.** Branch `moatamen`. Last commit: `fa8cfdd` (private messages fix for MySQL). The new top bar and the one-line footer are in the working tree, **not committed**: the user commits.

**Tests: 301 passed** on SQLite. The 299 written before the top bar also pass on MySQL 8 (`TEST_DB=mysql`).

---

## 2. Ground rules from the user

1. **Secrets.** The MySQL password lives only in `.env`, which git ignores. **Never read, print or echo `.env`.** If the user pastes a password in chat, tell them not to.
2. **No commits or pushes unless the user asks.** The user commits on `moatamen` themselves. If asked to commit, end the message with
   `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
3. **Demo password** for every seeded account: `demo1234`. Emails look like `<name>@pfe.local`.
4. **Reporting style.** The user wants two things: a short "what I'll do" before starting, and a final report covering what was built, how to try it, test results and caveats. They write casually in English; answer in English.
5. **Translation rule.** **Every page** exists in French and Arabic (RTL), staff and administration included. The user asked for it on 2026-12-22; it replaces the earlier rule that kept staff pages in French. See "Translations" in §4.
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
- **Demo data.** `python manage.py seed_demo` (`--force` if `DEBUG=False`) is idempotent and additive: it deletes nothing, sends no email, and skips a scenario whose data already exists. It takes 10 to 20 seconds. See "Demo data" in §5.
  - `apps/core/tests/test_seed.py` runs it twice on SQLite and fails if a table or a status has no example, if a role has nothing to do, or if a visible link leads to an error. Add a scenario when you add a status.
- **Daily job.** `python manage.py suivi_quotidien` handles delay detection and deadline reminders. It then calls `apps.ia.services.alerter_risques`.
- **i18n tools.** GNU `msgfmt` and `xgettext` are on PATH; `polib` is installed in the venv. `makemessages` needs these ignore patterns:
  `--ignore "node_modules/*" --ignore "static/*" --ignore "staticfiles/*" --ignore "media/*" --ignore "apps/*/tests/*"`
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
- **Who may hold which role** (user's decision, 2027-01-01): `ROLES_PAR_TYPE` in `models.py`. Only a teacher can hold several roles. Administrator, student and company accounts hold only their own role; library and accounting are for office staff only. It is enforced in `AttributionRole.clean`; `manage.py verifier_roles [--corriger]` finds and fixes older accounts. Roles are read-only in `/admin/`.
- **Number of students per project** (user's request, 2027-01-01): the dean or the vice-dean sets a minimum and a maximum for classic PFE, startup PFE and internships at `/pfe/tailles-groupes/` (permission `groupe.taille`, not given to the administrator). Details in §5, "Group sizes".

### UI
- **Templates.** All pages extend `templates/base.html`. Design-system classes live in `static/src/input.css`: `page-header`, `page-title`, `page-subtitle`, `card`, `card-header`, `card-title`, `card-body`, `card-footer`, `btn btn-primary|secondary|ghost|danger|danger-soft|success btn-sm`, `badge badge-neutral|brand|success|warning|danger|violet`, `table`, `input`, `label`, `help`, `error-text`, `avatar`, `breadcrumb`, `link`.
- **Dark mode.** `static/js/theme.js` (loaded in `<head>` without `defer`, to avoid a white flash) sets `data-theme="dark"` on `<html>`; the choice (light, dark, system) is in `localStorage` under `pfe-theme`. The picker is `partials/choix_theme.html`, in the top bar, and in the account menu on phones.
  - Colours are remapped in `input.css` under `:root[data-theme="dark"]`, so templates keep the usual classes: `bg-white` becomes the card surface, `text-white` stays white, `bg-brand-600` stays dark enough for white text. Use `dark:` only for an exception.
  - Only slate, brand, emerald, amber, red and violet have dark values; `apps/core/tests/test_theme.py` fails on any other palette. Areas that are dark in both themes (sidebar, login panel) carry the class `zone-sombre`.
  - **The dark theme is neutral gray, by the user's choice** (2026-12-23; it was bluish before). Backgrounds, cards, borders, text and the sidebar have zero chroma; blue is kept for buttons, links, icons and charts. Don't tint the slate values again. Chart colours were re-validated on the card gray `#242424`.
  - Print and PDFs always stay light.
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
  - on-demand document summary (`data-resumer="url" data-cible="id"`, which expects JSON `{resume, mots_cles}`);
  - similar subjects while typing (`data-sujets-similaires="url" data-ignorer="pk"`).
  - The assistant has its own file, `static/js/assistant.js`.
- **Translations.** Code and source texts are in French; `locale/ar/LC_MESSAGES/django.po` holds the Arabic.
  - Templates: `{% trans %}` and `{% blocktrans %}`. With a plural and other variables: `{% blocktrans count n=… with x=… %}` (without `with`, the page fails with a TemplateSyntaxError).
  - Python: `_()` for a text shown at once, `gettext_lazy` for forms and models, `gettext_noop` for labels kept in a constant. `makemessages` does not extract an alias such as `N_`. No `_()` inside a nested f-string.
  - **Stored texts** (notifications, audit details, reasons, automatic comments) stay **in French in the database** and are translated on display with `{{ texte|relire }}` (`apps/core/textes.py`). A new notification or audit text needs its template in `MODELES`: a test fails otherwise. When a role, status or type label goes into a stored text, wrap it: `en_francais(obj.get_x_display)`.
  - `{{ libelle|traduire }}` translates a label that comes from a constant or the database.
  - Still in French on purpose: official PDFs, notification and activation emails, technical codes, and whatever people typed (subjects, companies, programs, juries).
- **RTL.** Ratios and date ranges go in `<bdi dir="ltr">a / b</bdi>`, otherwise they read backwards in Arabic. Latin names and titles inside translated pages go in `<span dir="auto">…</span>` on an inner span, not on the whole block. Mirror directional icons with `rtl:rotate-180` or `rtl:-scale-x-100`.
- **Sidebar.** Entries are defined in `apps/core/navigation.py` as `Entree(libellé, icône, "app:url", ("perm", ...))`. An entry without a URL renders greyed out with "bientôt" (coming soon).
- **Top bar and footer.** `partials/topbar.html` is `h-14`, like the header of `partials/sidebar.html`: change both together. Start side: menu button, back, breadcrumb (home › role › menu page). End side: language and theme, then messages and notifications, then the account. On phones the language and the theme move into the account menu. The breadcrumb comes from `PAGE_ACTIVE` (`page_active` in `apps/core/navigation.py`): the menu entry whose address is the longest prefix of the current one, so a new page needs nothing. The language form is `partials/choix_langue.html`. The footer in `base.html` is one line (33 px); the assistant button must stay clear of the last content at the bottom of a page.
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
  - `ia_seuil_similarite` (0.35), `ia_seuil_retard` (0.6), `ia_quota_quotidien` (50), `ia_documents_externes` (0).
  - `apps/accounts/tests/test_console.py` now posts every default key, so new keys don't break it.

### Design patterns from the class diagram, and where they live
| Pattern | Where |
|---|---|
| Strategy | `pfe/strategies.py` (assignment); `soutenances/calcul.py` (`CalculPondere`, grades); `apps/ia/strategies.py` (`StrategieIA`, five strategies) |
| Factory | `pfe/strategies.FabriqueStrategieAffectation` |
| Builder | `stages/constructeur.ConstructeurConvention` |
| State | `stages/etats.py` (`ConventionEnAttente → ConventionValidee → ConventionSignee`, plus `ConventionResiliee`) |
| Template Method | `core/generateurs.py`, subclassed by `stages/generateurs.py`, `soutenances/generateurs.py` and `suivi/views.GenerateurJournal` |
| Composite | `soutenances/models.ElementGrille`, with proxy models `Critere` and `GroupeCriteres` |
| Specification | `pfe/specifications.py`, `soutenances/specifications.py` |
| Observer | `notifications/services.notifier` (`evenement_metier` signal); `pfe/evenements.py` signals consumed by `suivi/receivers.py` |
| Unit of work | `@transaction.atomic` services |
| Facade, Proxy, Adapter | `apps/ia`: `facade.FacadeIA`, `fournisseurs.ProxyModeleIA`, `fournisseurs.AdaptateurLLM`, `vectorielle.AdaptateurBaseVectorielle` |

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
- Migrations `0002_cycle_stage.py` and `0003_stage_en_groupe.py` (group internships, see "Group sizes").
- `etats.py` (State pattern), `constructeur.py` (Builder, plus `prochaine_reference(prefix, model)` → `FSEI/ST/2026/0001`), `generateurs.py` (agreement and certificate PDFs). PDF templates: `templates/stages/pdf/*.html` with `_signature.html`.
- `services.py`: every rule; see the internship flow below.
- `forms.py`, `views.py`, `urls.py` (namespace `stages`, prefix `/stages/`), `admin.py`, `taches.py`.
- **Templates:**
  - students: `templates/stages/etudiant/{offres,demande_form,mes_stages,mon_stage,_carte_demande}.html`, plus `stages/partials/etapes.html`;
  - staff: `stages/{demande,liste_demandes,indemnisations,signatures}.html`, `stages/gestion/{documents,entreprises,entreprise_form}.html`, `stages/entreprise/{offres,offre_form}.html`, badges in `stages/partials/`.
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

### Group sizes (`apps/pfe` and `apps/stages`)

- **Model.** `pfe.TailleGroupe`: one row per `TypeGroupe` (CLASSIQUE, STARTUP, STAGE), created by migration `pfe 0004` with the old limits (1–2, 1–2, 1–1). `TailleGroupe.pour(type)` reads it; `TAILLE_GROUPE_PLAFOND` (10) is the highest value allowed.
- **Saving.** `pfe.services.fixer_tailles(nouvelles, acteur, empreinte)` locks the three rows and refuses if they changed since the page was opened. The rows must exist before (hence the migration): creating them on the fly caused a deadlock on MySQL.
- **PFE groups.** The model is still called `Binome`; the interface says "groupe" (فريق). Use `binome.taille`, `est_complet`, `places_libres` (a pending invitation takes a place) and `nb_manquants`, never a fixed 2. Existing groups keep their members. A group under the minimum can't add wishes, apply or propose an idea; applications already filed stay valid.
- **Who can be invited** (user's request, 2027-01-01). Every student of the filière who has no project yet (`etudiants_invitables`), even if they are in a group or have applied somewhere. `membres_avec_projet(annee)` lists the others: their group has a subject, or its wishes are waiting for the assignment (campaign closed). The page shows how many are left out. A pending invitation takes a place, so nobody is invited past the maximum. A group can invite while an application is being examined, and apply while an invitation is pending.
- **Changing groups.** Accepting an invitation takes the student out of the old group (`_changer_de_groupe`). The members who stay keep their wishes and applications and are notified, and so are the teachers examining those applications. If the student was alone, the applications are withdrawn and the group is deleted. When a group gets its project, the invitations its members had received are cancelled (`clore_invitations_recues`). The "Quitter le groupe" button is stricter: applications must be withdrawn first.
- **Adding a student to an accepted project** (user's request, 2027-01-01). Once the subject is assigned and published (`services.projet_de(binome)`), the group can still grow up to the maximum, even after the campaign closes, and the supervisor or co-supervisor decides. `ajouter_etudiant`: the teacher picks a student on the project page, effective at once; since nobody asks the student, only those with no classmate, wish or application are listed (`etudiants_libres`). Or a member invites, the classmate says yes (`InvitationBinome` becomes `A_VALIDER`), and `decider_ajout` accepts or refuses. `motif_projet_ferme` closes the door when the project is finished, belongs to another year, or has a defense that is not cancelled. An assignment that is not published yet stays locked and is never revealed.
- **Lock order** for anything that changes a group or decides an application: campaigns (`_verrouiller_campagnes`), groups in id order, the student, then invitations and applications. Another order gave a deadlock on MySQL 8 (a teacher accepts while another applicant moves). Checked there with simultaneous actions.
- **Group internships.** One `DemandeStage` per student with the same `groupe` UUID, so each has an agreement, a report and a certificate. Status `A_CONFIRMER` until every classmate agrees (`repondre_groupe`); only then does the company see the requests and get one notification. `decider_demande` answers for the whole group. `_charger_groupe` locks the requests in a fixed order: use it for any new action on a group.
- **Wording.** Texts stored before the change may say "binôme": `core/textes.py` translates them on display, and `ia 0004` rewrites only the official answers that nobody edited.
- **Tests:** `apps/pfe/tests/test_tailles_groupes.py` (18), `apps/stages/tests/test_groupes.py` (14), `apps/suivi/tests/test_ajout_etudiant.py` (14), `apps/pfe/tests/test_binome.py` (18). 395 tests in total.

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
  - `archiver_rapport()`: conforming → shelf mark `BIB-PFE-2027-0001`, summary and keywords; not conforming → the thesis goes back to A_CORRIGER with a comment from the library, and the group is notified.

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
- Shared or student pages: `suivi/{dossier,_journal,_rencontres,livrable,livrable_form,messagerie,discussion,_fils,archives,mon_projet_vide}.html` and `suivi/partials/*`.
- Staff: `suivi/projets.html`, `suivi/bibliotheque/*`.

**Tests:** `apps/suivi/tests/test_suivi.py` (11). Its `conftest.py` re-imports fixtures from `apps/pfe/tests/conftest.py`; the `doc` fixture comes from `apps/stages/tests/conftest.py`.

### Demo data (`seed_demo` and `apps/core/demo`)

The command creates the base accounts and the first scenarios of each phase (below), then calls `apps.core.demo.remplir()`, which adds one example for every use case. README has the table "use case, account, page".

| Module | Content |
|---|---|
| `outils.py` | `horloge(date)` replays real services at a past date (rules, notifications and audit log see that date); `parametres()` changes platform settings for one scenario, then restores them; `sans_emails()`; small PDFs |
| `comptes.py` | teachers `enseignant3` to `5`, `resp.rsd`, `chef.pc`, `resp.phy`, students `etudiant20` to `49`, `stagiaire1` to `13` through the CSV import, an ended interim role, a disabled account |
| `annee_passee.py` | the whole 2025-2026 year with students `ancien1` to `14`: campaigns, appeals, follow-up, defenses, make-up session, library |
| `pfe.py` | M2-RSD assignment published with a pending appeal, subjects in every state, Startup applications in every state, a student waiting for the supervisor's yes (`etudiant50` invited `etudiant51`, `enseignant5` decides) |
| `suivi.py`, `soutenances.py`, `stages.py`, `echanges.py` | an active project and a late one; defenses in every state; one internship per step; messages and read notifications |

- Each scenario runs in its own savepoint. A business rule that refuses it (for example a campaign the user closed) is reported as "ignoré : …" and does not stop the others.
- The base scenarios stay as they were: Lina and Omar's application is pending, the classic campaign is open. Put new current-year projects on `enseignant3` to `5`: `enseignant1` and `enseignant2` are close to their maximum load.
- Not seeded on purpose: AI calls (`AppelIA`), and audit entries for things that did not happen.

### Base scenarios (`apps/accounts/management/commands/seed_demo.py`)
- **Accounts:** `numidia@pfe.local` (contact for Numidia Soft); company without an account "Atelier Web Bensalem"; students `etudiant11` (Amine, L3-INFO), `etudiant12` (Kenza, M2-RSD) and `etudiant13` (Yanis, L3-INFO).
- **`_stages()`:** four offers (three published, one draft) and one internship waiting at each step:

  | Student | Company | Waiting on |
  |---|---|---|
  | Walid (`etudiant4`) | SONATRACH | the company's decision (`entreprise@pfe.local`) |
  | Amine | Numidia | the vice-dean's signature on the agreement |
  | Yanis | SONATRACH | report approval by `enseignant1` |
  | Kenza | Atelier Web Bensalem | dean signature on the certificate; payment file with accounting |

- `Command._document(nom, titre, paragraphes)` builds small real PDFs for seeded uploads.

---

## 6. Phase 6: defenses (`apps/soutenances`), done

- **Models.** `Salle`, `SessionSoutenance`, `Jury`, `ParticipationJury`, `Soutenance` (OneToOne `dossier`, related name `soutenance`; `motif` holds the reason of a cancellation or absence), `GrilleEvaluation`, `ElementGrille` (Composite: `grille` set **only on root elements**, `grille_racine` at every level), `Evaluation`, `NoteCritere`, `EvaluationBpBmc` (incubator's BP/BMC evaluator, grade and sheet), `ProcesVerbal` (with `corrections` and `date_limite_corrections`), `ResultatFinal`. Migration `0001_initial`.
- **Flow in `services.py`.** `enregistrer_session` → `constituer_jury` → `approuver_jury` → `planifier` → `publier_planning` → `marquer_tenue` or `constater_absence` → `evaluer` (each voting member) and `enregistrer_bp_bmc` (Startup) → `deliberer` → `publier_resultats` → `cloturer_session`.
- **Final grade.** `note_finale()`: mean of the voting members (`CalculPondere`), then for Startup projects combined with the BP/BMC grade, weighted by the parameter `poids_note_bp_bmc` (25 % by default, 0 removes it). With a weight above 0, deliberation waits for that grade.
- **Corrections.** `deliberer(..., corrections, date_limite)` puts the final thesis back to `A_CORRIGER` with that deadline and a comment. The group uploads again, the supervisor approves, and the library can archive.
- **Replanning.** A cancelled or missed defense keeps its row and is replanned from its page, possibly in another session of the same program (the chosen jury decides the session).
- **Access (`views.roles_sur`).** Jury, supervisor and incubator see nothing before the schedule is published. Before deliberation only the president sees the other members' grades; the planner's history hides `EVALUATION_*` audit entries because their details contain grades. The minutes are never served to students or the incubator.
- **MySQL trap.** Delete grid elements only with `supprimer_element` or `supprimer_grille` (children first). Django's cascade sets `parent` to NULL before deleting, which breaks `ck_eg_xor` on MySQL but not on SQLite.
- **Screens.** Templates in `templates/soutenances/`; `planning/`, `grilles/`, `partials/`, `pdf/pv.html`. The live provisional grade on `evaluer.html` is the `data-grille` block of `static/js/app.js`; keep it in step with `calcul.py`.

---

## 7. Phase 7: AI (`apps/ia`), done

The user asked for an AI agent on Gemini's free API. Gemini is optional: without a key, or when it fails, every feature still answers locally.

- **Layers.** `facade.FacadeIA` is the only entry point for other apps. `strategies.py` holds the five `StrategieIA` classes; `domaine.py` holds `EntreeIA` and `ResultatIA`; `texte.py` and `vectorielle.py` do French and Arabic normalisation and local TF-IDF.
- **Gemini (`fournisseurs.py`).** `AdaptateurLLM` calls the REST `generateContent` endpoint with `urllib` (no extra dependency), always with `store: false`. Models in `GEMINI_MODELES` are tried in order, since each has its own free quota. A failing model is paused in the cache (`PAUSES`). Every failure raises `FournisseurIndisponible(code)`; `CODES_ERREUR` has the text for administrators.
- **`ProxyModeleIA`** adds lazy loading, a response cache, the daily quota per user (`ia_quota_quotidien`) and one `AppelIA` row per call (never the content).
- **Assistant (`StrategieChatbot`).** Function-calling loop, at most 4 calls. The tools are in `outils.py`: read-only, limited to what the user already sees, and **their output must never contain a person's name, an email or a grade**, because it goes to Google. A test checks this for every tool. To add a tool, append an `Outil` with a description (for Gemini) and typical questions in French and Arabic (for local mode).
- **Local mode.** The question is compared with each official answer's wording and keywords, and with the tools' typical questions. The threshold is `SEUIL_LOCAL`; below it, the assistant suggests close questions.
- **Official answers.** Model `EntreeBaseConnaissances`, seeded once by migration `0002` from `base_connaissances.py`, then edited under *Assistant IA* (`ia.configurer`).
- **Conversation.** Stored in the session (last 20 messages); the last 6 go to Gemini with the user's own name, emails and long numbers masked. Another person's name typed in a question is not masked.
- **Widget.** `{% assistant %}` (tag library `assistant`) in `base.html`; `static/js/assistant.js` builds the answer with `textContent` only and makes only internal links clickable. A page whose bottom is already used on phones passes `masquer_sur_telephone=True` (see `suivi/discussion.html`).
- **Late risk.** `alerter_risques()` alerts supervisors at `ia_seuil_retard`, at most once a week per project.
- **Tests** (`apps/ia/tests`, 54). The autouse fixture `reseau` replaces `urlopen`, so no test reaches the Internet; `gemini` adds a fake key and scripted answers. `config/settings/test.py` empties `GEMINI_API_KEY`.
- **Not verified:** a real call with a valid key. The request format was accepted by Google's endpoint (only the key was rejected). First thing to do once the user has a key: `python manage.py tester_ia`.
- **Before calling another LLM API** (for example Claude), load the `claude-api` skill. Never hard-code a key; read it from `.env` with `environ`.

---

## 8. Phase 8, and remaining cross-cutting work

- **Statistics: done.** `/statistiques/` (`dashboard:statistiques`, permission `statistiques.consulter`), read-only, one page for every role.
  - `apps/dashboard/statistiques.py`: `TableauStatistiques(user, annee, filiere)` counts in the database with grouped queries, then builds `tuiles`, `sections` (lists of `Graphique`) and `comparaison`. The templates compute nothing. To add a chart, return a `Graphique`, usually through `_barres(...)`.
  - **Scope:** `filieres_couvertes(user, code)`. The internship office holds the permission faculty-wide but must only see internships, so PFE figures use `filieres_couvertes(..., sauf_roles=("RESPONSABLE_STAGES",))`.
  - **Counting rules:** students are counted once even in two campaigns; unpublished assignments (`confirmee=False`) don't count, except in a supervisor's load, which follows `SpecChargeEncadrant` (all filières); averages use published grades only; "accepted internships" are VALIDEE, CONVENTION_GENEREE and TERMINEE.
  - **Charts** are HTML bars in `templates/dashboard/graphiques/` (`barres`, `jauges`, `empilees`, `colonnes`, wrapped by `carte.html`, each with its table), styled by the `viz-*` classes in `input.css`. `static/js/statistiques.js` adds the tooltip (hover and arrow keys). Widths are strings with a decimal point: a French comma in a `style` breaks the bar.
  - **Colours:** `--viz-*` variables, one blue ramp with separate dark steps, plus red only for late projects, always with a label. They pass the `dataviz` skill's `validate_palette.js` in both themes; run it again before changing one.
  - Tests: `apps/dashboard/tests/test_statistiques.py` (17), with figures worked out by hand.
- **Deployment:** `config/settings/prod.py` (security headers, HSTS, secure cookies, `ALLOWED_HOSTS` from env, `manage.py check --deploy` clean), a `Dockerfile` (gunicorn), `docker-compose.yml` (web + MySQL 8 + nginx for static and media), `collectstatic`, and the daily `suivi_quotidien` via cron.
- **Arabic translations.** Done for every page (2752 messages). The wording was written by Claude: have a native speaker check the official terms. The user chose **أستاذ مشرف** for "encadrant" (and الإشراف for "encadrement"): do not use مؤطر. After adding a text, run `makemessages -l ar` with the ignore list from §3, translate the new `msgid`, compile, and check that `msgfmt --check` passes. `apps/core/tests/test_textes.py` fails on an empty or fuzzy entry.
- **Phone width (390 px).** Pages with a wide table scroll sideways as a whole, in French and Arabic, because the `sr-only` labels inside `.overflow-x-auto` are positioned against the page (`position: relative` on the container fixes it). `/pfe/candidatures/` and the assistant administration page also overflow.
- **Visual check** of every new screen, French and Arabic, desktop and 390 px wide.
- **README:** add sections for Phases 4 to 8 (the demo accounts and the use-case table are up to date). The login page's demo-account list is `COMPTES_DEMO` in `core/context_processors.py`.
- **MySQL.** I have not applied the new migrations to the user's MySQL database (`core 0003`, `stages 0002`, `suivi 0001`, `soutenances 0001`, `ia 0001` and `0002`). Tell the user to run `migrate`, `seed_demo` and `npm run build:css`.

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
12. **Reports and Gemini:** report text stays on the server unless an administrator sets `ia_documents_externes` to 1, because Google may reuse text sent on the free tier.
13. **Official answers:** the 25 seeded answers describe the rules as the code applies them; the faculty has not reviewed them.

---

## 10. Things that are easy to get wrong

- Don't call `.update(confirmee=True)` on assignments without also calling `publier_confirmation(...)`. Querysets don't send the event, and no project file would open.
- `ElementGrille` needs `grille` set on root elements only, but `grille_racine` set on **all** elements. `GroupeCriteres.ajouter()` handles this.
- Every template must use `{% trans %}` and `{% blocktrans %}`, staff pages too. A plain French string stays in French on the Arabic page.
- Mind the habit that produced bugs here: stray, empty `{% for … %}{% endfor %}` lines in templates. Search for them after writing a template.
- New Tailwind classes only exist after `npm run build:css`.
- Don't `update()` a table through a subquery that reads the same table: MySQL refuses it (error 1093) while SQLite accepts it. Read the ids into a list first, as `marquer_lus` does in `apps/suivi/services.py`.
- Don't filter with `date__date` (or `__year`, `Trunc…`): MySQL without its time zone tables, the default on Windows, returns no row. Compare with aware datetimes, as `journal_audit` does.
- New icons must be added to `scripts/generer_icones.py`, then the script re-run. `{% icone %}` renders nothing for an unknown name.
