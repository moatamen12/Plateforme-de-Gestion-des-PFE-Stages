-- =====================================================================
--  Plateforme de Gestion des PFE et Stages — Schéma MySQL 8.0+
--  Généré à partir du « Diagramme de classes - PFE et Stages (R2) »
--
--  Règles de passage objet → relationnel :
--   • Héritage Utilisateur, Candidature : une table par classe (jointure,
--     PK = FK vers la table mère).
--   • Héritage ElementGrille (Composite) : table unique + discriminant.
--   • Patron État (EtatConvention) : colonne `etat`.
--   • Énumérations : type ENUM.
--   • Attributs dérivés (/moyenneBinome, /rang, /noteFinale,
--     /tauxAvancement) : vues, non stockés.
--   • Classes non persistantes ignorées : stratégies, fabriques,
--     spécifications, générateurs, entrepôts, façade/adaptateurs IA,
--     GestionnaireEvenements, canaux, EntreeIA, ResultatIA.
-- =====================================================================

DROP DATABASE IF EXISTS pfe_stages;
CREATE DATABASE pfe_stages CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE pfe_stages;

-- =====================================================================
-- ⑧ Noyau commun
-- =====================================================================

CREATE TABLE document (
  id             BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  nom            VARCHAR(255)  NOT NULL,
  chemin         VARCHAR(500)  NOT NULL,
  type_mime      VARCHAR(100)  NOT NULL,
  empreinte      CHAR(64)      NOT NULL COMMENT 'SHA-256',
  date_creation  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uk_document_empreinte (empreinte)
) ENGINE=InnoDB;

-- =====================================================================
-- ① Identité, organisation et RBAC
-- =====================================================================

CREATE TABLE departement (
  id    BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  code  VARCHAR(20)  NOT NULL UNIQUE,
  nom   VARCHAR(150) NOT NULL
) ENGINE=InnoDB;

CREATE TABLE filiere (
  id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  code            VARCHAR(20)  NOT NULL UNIQUE,
  nom             VARCHAR(150) NOT NULL,
  niveau          VARCHAR(20)  NOT NULL COMMENT 'L3, M2, …',
  departement_id  BIGINT UNSIGNED NOT NULL,
  CONSTRAINT fk_filiere_departement FOREIGN KEY (departement_id) REFERENCES departement(id)
) ENGINE=InnoDB;

CREATE TABLE entreprise (
  id                 BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  raison_sociale     VARCHAR(200) NOT NULL,
  secteur            VARCHAR(100),
  adresse            VARCHAR(300),
  convention_propre  BOOLEAN NOT NULL DEFAULT FALSE COMMENT 'ex. SONATRACH : convention spécifique'
) ENGINE=InnoDB;

-- Classe abstraite
CREATE TABLE utilisateur (
  id                BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  matricule         VARCHAR(30)  NULL UNIQUE,
  nom_complet       VARCHAR(150) NOT NULL,
  email             VARCHAR(190) NOT NULL UNIQUE,
  mot_de_passe_hash VARCHAR(255) NOT NULL,
  actif             BOOLEAN      NOT NULL DEFAULT TRUE,
  type_utilisateur  ENUM('ETUDIANT','ENSEIGNANT','AGENT','CONTACT_ENTREPRISE','REPRESENTANT_INCUBATEUR') NOT NULL
) ENGINE=InnoDB;

CREATE TABLE etudiant (
  id          BIGINT UNSIGNED PRIMARY KEY,
  moyenne     DECIMAL(4,2) CHECK (moyenne BETWEEN 0 AND 20),
  rang        INT UNSIGNED,
  filiere_id  BIGINT UNSIGNED NOT NULL,
  CONSTRAINT fk_etudiant_utilisateur FOREIGN KEY (id) REFERENCES utilisateur(id) ON DELETE CASCADE,
  CONSTRAINT fk_etudiant_filiere     FOREIGN KEY (filiere_id) REFERENCES filiere(id)
) ENGINE=InnoDB;

CREATE TABLE enseignant (
  id              BIGINT UNSIGNED PRIMARY KEY,
  grade           VARCHAR(50),
  charge_max      INT UNSIGNED NOT NULL DEFAULT 4,
  departement_id  BIGINT UNSIGNED NOT NULL,
  CONSTRAINT fk_enseignant_utilisateur FOREIGN KEY (id) REFERENCES utilisateur(id) ON DELETE CASCADE,
  CONSTRAINT fk_enseignant_departement FOREIGN KEY (departement_id) REFERENCES departement(id)
) ENGINE=InnoDB;

CREATE TABLE agent_administratif (
  id        BIGINT UNSIGNED PRIMARY KEY,
  service   ENUM('SCOLARITE','COMPTABILITE','BIBLIOTHEQUE','STAGES','SYSTEME') NOT NULL,
  fonction  VARCHAR(100),
  CONSTRAINT fk_agent_utilisateur FOREIGN KEY (id) REFERENCES utilisateur(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE contact_entreprise (
  id             BIGINT UNSIGNED PRIMARY KEY,
  poste          VARCHAR(100),
  entreprise_id  BIGINT UNSIGNED NOT NULL,
  CONSTRAINT fk_contact_utilisateur FOREIGN KEY (id) REFERENCES utilisateur(id) ON DELETE CASCADE,
  CONSTRAINT fk_contact_entreprise  FOREIGN KEY (entreprise_id) REFERENCES entreprise(id)
) ENGINE=InnoDB;

CREATE TABLE representant_incubateur (
  id         BIGINT UNSIGNED PRIMARY KEY,
  organisme  VARCHAR(150),
  CONSTRAINT fk_representant_utilisateur FOREIGN KEY (id) REFERENCES utilisateur(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE role (
  id       BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  code     ENUM('ENSEIGNANT','ETUDIANT','CHEF_DEPARTEMENT','RESPONSABLE_FILIERE','VICE_DOYEN','DOYEN',
                'RESPONSABLE_STAGES','RESPONSABLE_BIBLIOTHEQUE','RESPONSABLE_INCUBATEUR',
                'AGENT_SCOLARITE','AGENT_COMPTABILITE','ADMINISTRATEUR','ENTREPRISE') NOT NULL UNIQUE,
  libelle  VARCHAR(100) NOT NULL
) ENGINE=InnoDB;

CREATE TABLE permission (
  id           BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  code         VARCHAR(80) NOT NULL UNIQUE,
  description  VARCHAR(255)
) ENGINE=InnoDB;

-- Role [0..*] — accorde — [0..*] Permission
CREATE TABLE role_permission (
  role_id        BIGINT UNSIGNED NOT NULL,
  permission_id  BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (role_id, permission_id),
  CONSTRAINT fk_rp_role       FOREIGN KEY (role_id)       REFERENCES role(id)       ON DELETE CASCADE,
  CONSTRAINT fk_rp_permission FOREIGN KEY (permission_id) REFERENCES permission(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- {xor} sur la portée : FACULTE → aucune ; DEPARTEMENT → departement_id ; FILIERE → filiere_id
CREATE TABLE attribution_role (
  id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  utilisateur_id  BIGINT UNSIGNED NOT NULL,
  role_id         BIGINT UNSIGNED NOT NULL,
  portee          ENUM('FACULTE','DEPARTEMENT','FILIERE') NOT NULL,
  departement_id  BIGINT UNSIGNED NULL,
  filiere_id      BIGINT UNSIGNED NULL,
  date_debut      DATE NOT NULL,
  date_fin        DATE NULL,
  CONSTRAINT fk_ar_utilisateur FOREIGN KEY (utilisateur_id) REFERENCES utilisateur(id) ON DELETE CASCADE,
  CONSTRAINT fk_ar_role        FOREIGN KEY (role_id)        REFERENCES role(id),
  CONSTRAINT fk_ar_departement FOREIGN KEY (departement_id) REFERENCES departement(id),
  CONSTRAINT fk_ar_filiere     FOREIGN KEY (filiere_id)     REFERENCES filiere(id),
  CONSTRAINT ck_ar_portee CHECK (
       (portee = 'FACULTE'     AND departement_id IS NULL     AND filiere_id IS NULL)
    OR (portee = 'DEPARTEMENT' AND departement_id IS NOT NULL AND filiere_id IS NULL)
    OR (portee = 'FILIERE'     AND departement_id IS NULL     AND filiere_id IS NOT NULL)),
  CONSTRAINT ck_ar_dates CHECK (date_fin IS NULL OR date_fin >= date_debut)
) ENGINE=InnoDB;

CREATE TABLE parametre_plateforme (
  cle     VARCHAR(100) PRIMARY KEY,
  valeur  VARCHAR(1000) NOT NULL
) ENGINE=InnoDB;

-- Append-only : acteur conservé à NULL si l'utilisateur est supprimé
CREATE TABLE journal_audit (
  id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  date            DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  action          VARCHAR(100) NOT NULL,
  cible           VARCHAR(150),
  details         TEXT,
  utilisateur_id  BIGINT UNSIGNED NULL,
  KEY idx_audit_date (date),
  CONSTRAINT fk_audit_utilisateur FOREIGN KEY (utilisateur_id) REFERENCES utilisateur(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- Signature (composée par Document)
CREATE TABLE signature (
  id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  document_id     BIGINT UNSIGNED NOT NULL,
  signataire_id   BIGINT UNSIGNED NOT NULL,
  date_signature  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  qualite         VARCHAR(100) COMMENT 'Vice-doyen, Doyen, Entreprise…',
  UNIQUE KEY uk_signature (document_id, signataire_id),
  CONSTRAINT fk_signature_document   FOREIGN KEY (document_id)   REFERENCES document(id) ON DELETE CASCADE,
  CONSTRAINT fk_signature_signataire FOREIGN KEY (signataire_id) REFERENCES utilisateur(id)
) ENGINE=InnoDB;

-- =====================================================================
-- ② Sujets, candidatures et affectation
-- =====================================================================

CREATE TABLE campagne_affectation (
  id                   BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  annee_universitaire  CHAR(9) NOT NULL COMMENT '2026-2027',
  type                 ENUM('CLASSIQUE','STARTUP') NOT NULL,
  date_ouverture       DATE NOT NULL,
  date_cloture         DATE NOT NULL,
  UNIQUE KEY uk_campagne (annee_universitaire, type),
  CONSTRAINT ck_campagne_dates CHECK (date_cloture >= date_ouverture)
) ENGINE=InnoDB;

CREATE TABLE quota_filiere (
  id           BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  campagne_id  BIGINT UNSIGNED NOT NULL,
  filiere_id   BIGINT UNSIGNED NOT NULL,
  nb_sujets    INT UNSIGNED NOT NULL,
  UNIQUE KEY uk_quota (campagne_id, filiere_id),
  CONSTRAINT fk_quota_campagne FOREIGN KEY (campagne_id) REFERENCES campagne_affectation(id) ON DELETE CASCADE,
  CONSTRAINT fk_quota_filiere  FOREIGN KEY (filiere_id)  REFERENCES filiere(id)
) ENGINE=InnoDB;

CREATE TABLE sujet_pfe (
  id                   BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  titre                VARCHAR(255) NOT NULL,
  description          TEXT,
  type                 ENUM('CLASSIQUE','STARTUP') NOT NULL,
  capacite_max         INT UNSIGNED NOT NULL DEFAULT 1 CHECK (capacite_max >= 1),
  statut               ENUM('PROPOSE','VALIDE','PUBLIE','AFFECTE','ARCHIVE') NOT NULL DEFAULT 'PROPOSE',
  annee_universitaire  CHAR(9) NOT NULL,
  enseignant_id        BIGINT UNSIGNED NOT NULL COMMENT 'proposé par',
  filiere_id           BIGINT UNSIGNED NOT NULL COMMENT 'destiné à',
  campagne_id          BIGINT UNSIGNED NOT NULL COMMENT 'ouvert par',
  KEY idx_sujet_statut (statut),
  FULLTEXT KEY ft_sujet (titre, description) COMMENT 'recherche / pré-filtre doublons',
  CONSTRAINT fk_sujet_enseignant FOREIGN KEY (enseignant_id) REFERENCES enseignant(id),
  CONSTRAINT fk_sujet_filiere    FOREIGN KEY (filiere_id)    REFERENCES filiere(id),
  CONSTRAINT fk_sujet_campagne   FOREIGN KEY (campagne_id)   REFERENCES campagne_affectation(id)
) ENGINE=InnoDB;

CREATE TABLE binome (
  id           BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  campagne_id  BIGINT UNSIGNED NOT NULL,
  CONSTRAINT fk_binome_campagne FOREIGN KEY (campagne_id) REFERENCES campagne_affectation(id)
) ENGINE=InnoDB;

-- Binome [0..1] — membres — [1..2] Etudiant
-- UNIQUE(etudiant_id) reproduit le [0..1] du diagramme (cf. remarque en fin de fichier).
CREATE TABLE binome_membre (
  binome_id    BIGINT UNSIGNED NOT NULL,
  etudiant_id  BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (binome_id, etudiant_id),
  UNIQUE KEY uk_membre_etudiant (etudiant_id),
  CONSTRAINT fk_membre_binome   FOREIGN KEY (binome_id)   REFERENCES binome(id)   ON DELETE CASCADE,
  CONSTRAINT fk_membre_etudiant FOREIGN KEY (etudiant_id) REFERENCES etudiant(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- Classe abstraite
CREATE TABLE candidature (
  id                BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  type_candidature  ENUM('VOEU_CLASSIQUE','STARTUP') NOT NULL,
  date_depot        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  statut            ENUM('DEPOSEE','ACCEPTEE','REFUSEE','A_MODIFIER','ANNULEE') NOT NULL DEFAULT 'DEPOSEE',
  motif_decision    VARCHAR(500),
  binome_id         BIGINT UNSIGNED NOT NULL,
  sujet_id          BIGINT UNSIGNED NULL COMMENT 'obligatoire pour VoeuClassique (trigger)',
  KEY idx_cand_binome_statut (binome_id, statut),
  CONSTRAINT fk_cand_binome FOREIGN KEY (binome_id) REFERENCES binome(id) ON DELETE CASCADE,
  CONSTRAINT fk_cand_sujet  FOREIGN KEY (sujet_id)  REFERENCES sujet_pfe(id),
  CONSTRAINT ck_cand_motif CHECK (statut <> 'REFUSEE' OR motif_decision IS NOT NULL)
) ENGINE=InnoDB;

CREATE TABLE voeu_classique (
  id    BIGINT UNSIGNED PRIMARY KEY,
  rang  INT UNSIGNED NOT NULL CHECK (rang >= 1),
  CONSTRAINT fk_voeu_candidature FOREIGN KEY (id) REFERENCES candidature(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE candidature_startup (
  id                     BIGINT UNSIGNED PRIMARY KEY,
  titre_idee             VARCHAR(255) NOT NULL,
  objectifs              TEXT,
  technologies           VARCHAR(500),
  encadrant_pressenti_id BIGINT UNSIGNED NOT NULL,
  business_plan_id       BIGINT UNSIGNED NULL,
  bmc_id                 BIGINT UNSIGNED NULL,
  CONSTRAINT fk_cs_candidature FOREIGN KEY (id) REFERENCES candidature(id) ON DELETE CASCADE,
  CONSTRAINT fk_cs_encadrant   FOREIGN KEY (encadrant_pressenti_id) REFERENCES enseignant(id),
  CONSTRAINT fk_cs_bp          FOREIGN KEY (business_plan_id) REFERENCES document(id) ON DELETE SET NULL,
  CONSTRAINT fk_cs_bmc         FOREIGN KEY (bmc_id)           REFERENCES document(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE avis_incubateur (
  id                BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  candidature_id    BIGINT UNSIGNED NOT NULL,
  representant_id   BIGINT UNSIGNED NOT NULL COMMENT 'rendu par',
  decision          ENUM('FAVORABLE','A_CORRIGER','DEFAVORABLE') NOT NULL,
  remarques         TEXT,
  date              DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_avis_candidature  FOREIGN KEY (candidature_id)  REFERENCES candidature_startup(id) ON DELETE CASCADE,
  CONSTRAINT fk_avis_representant FOREIGN KEY (representant_id) REFERENCES representant_incubateur(id)
) ENGINE=InnoDB;

CREATE TABLE formation_startup (
  id               BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  intitule         VARCHAR(200) NOT NULL,
  date_debut       DATE NOT NULL,
  date_fin         DATE NOT NULL,
  lieu             VARCHAR(150),
  representant_id  BIGINT UNSIGNED NOT NULL COMMENT 'organise',
  CONSTRAINT fk_formation_representant FOREIGN KEY (representant_id) REFERENCES representant_incubateur(id),
  CONSTRAINT ck_formation_dates CHECK (date_fin >= date_debut)
) ENGINE=InnoDB;

CREATE TABLE formation_participant (
  formation_id  BIGINT UNSIGNED NOT NULL,
  binome_id     BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (formation_id, binome_id),
  CONSTRAINT fk_fp_formation FOREIGN KEY (formation_id) REFERENCES formation_startup(id) ON DELETE CASCADE,
  CONSTRAINT fk_fp_binome    FOREIGN KEY (binome_id)    REFERENCES binome(id)            ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE affectation (
  id                 BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  campagne_id        BIGINT UNSIGNED NOT NULL,
  binome_id          BIGINT UNSIGNED NOT NULL,
  sujet_id           BIGINT UNSIGNED NOT NULL,
  date_affectation   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  rang_voeu_obtenu   INT UNSIGNED NULL,
  manuelle           BOOLEAN NOT NULL DEFAULT FALSE,
  confirmee          BOOLEAN NOT NULL DEFAULT FALSE,
  UNIQUE KEY uk_affectation_binome (campagne_id, binome_id),
  CONSTRAINT fk_aff_campagne FOREIGN KEY (campagne_id) REFERENCES campagne_affectation(id) ON DELETE CASCADE,
  CONSTRAINT fk_aff_binome   FOREIGN KEY (binome_id)   REFERENCES binome(id),
  CONSTRAINT fk_aff_sujet    FOREIGN KEY (sujet_id)    REFERENCES sujet_pfe(id)
) ENGINE=InnoDB;

CREATE TABLE recours (
  id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  affectation_id  BIGINT UNSIGNED NOT NULL COMMENT 'conteste',
  binome_id       BIGINT UNSIGNED NOT NULL COMMENT 'déposé par',
  motif           TEXT NOT NULL,
  date_depot      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  decision        VARCHAR(500),
  traite          BOOLEAN NOT NULL DEFAULT FALSE,
  CONSTRAINT fk_recours_affectation FOREIGN KEY (affectation_id) REFERENCES affectation(id) ON DELETE CASCADE,
  CONSTRAINT fk_recours_binome      FOREIGN KEY (binome_id)      REFERENCES binome(id)
) ENGINE=InnoDB;

-- =====================================================================
-- ③ Stages
-- =====================================================================

CREATE TABLE offre_stage (
  id             BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  titre          VARCHAR(255) NOT NULL,
  duree          INT UNSIGNED NOT NULL COMMENT 'en semaines',
  competences    TEXT,
  publiee        BOOLEAN NOT NULL DEFAULT FALSE,
  entreprise_id  BIGINT UNSIGNED NOT NULL COMMENT 'publiée par',
  CONSTRAINT fk_offre_entreprise FOREIGN KEY (entreprise_id) REFERENCES entreprise(id)
) ENGINE=InnoDB;

CREATE TABLE demande_stage (
  id             BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  periode_debut  DATE NOT NULL,
  periode_fin    DATE NOT NULL,
  sujet_stage    VARCHAR(255),
  statut         ENUM('DEPOSEE','VALIDEE','REFUSEE','CONVENTION_GENEREE','TERMINEE') NOT NULL DEFAULT 'DEPOSEE',
  etudiant_id    BIGINT UNSIGNED NOT NULL,
  entreprise_id  BIGINT UNSIGNED NOT NULL COMMENT 'organisme d''accueil',
  offre_id       BIGINT UNSIGNED NULL     COMMENT 'répond à',
  encadrant_id   BIGINT UNSIGNED NULL     COMMENT 'encadrant académique',
  KEY idx_demande_statut (statut),
  CONSTRAINT fk_demande_etudiant   FOREIGN KEY (etudiant_id)   REFERENCES etudiant(id),
  CONSTRAINT fk_demande_entreprise FOREIGN KEY (entreprise_id) REFERENCES entreprise(id),
  CONSTRAINT fk_demande_offre      FOREIGN KEY (offre_id)      REFERENCES offre_stage(id) ON DELETE SET NULL,
  CONSTRAINT fk_demande_encadrant  FOREIGN KEY (encadrant_id)  REFERENCES enseignant(id)  ON DELETE SET NULL,
  CONSTRAINT ck_demande_periode CHECK (periode_fin >= periode_debut)
) ENGINE=InnoDB;

-- Patron État persisté dans `etat`
CREATE TABLE convention_stage (
  id               BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  demande_id       BIGINT UNSIGNED NOT NULL UNIQUE,
  reference        VARCHAR(50) NOT NULL UNIQUE,
  etat             ENUM('EN_ATTENTE','VALIDEE','SIGNEE') NOT NULL DEFAULT 'EN_ATTENTE',
  date_generation  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  date_validation  DATETIME NULL,
  date_signature   DATETIME NULL,
  valide_par_id    BIGINT UNSIGNED NULL,
  document_id      BIGINT UNSIGNED NOT NULL UNIQUE,
  CONSTRAINT fk_conv_demande  FOREIGN KEY (demande_id)    REFERENCES demande_stage(id) ON DELETE CASCADE,
  CONSTRAINT fk_conv_valideur FOREIGN KEY (valide_par_id) REFERENCES utilisateur(id),
  CONSTRAINT fk_conv_document FOREIGN KEY (document_id)   REFERENCES document(id),
  CONSTRAINT ck_conv_etat CHECK (
       (etat = 'EN_ATTENTE')
    OR (etat = 'VALIDEE' AND date_validation IS NOT NULL)
    OR (etat = 'SIGNEE'  AND date_validation IS NOT NULL AND date_signature IS NOT NULL))
) ENGINE=InnoDB;

CREATE TABLE attestation_stage (
  id           BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  demande_id   BIGINT UNSIGNED NOT NULL UNIQUE,
  date_fin     DATE NOT NULL,
  mention      VARCHAR(50),
  document_id  BIGINT UNSIGNED NOT NULL UNIQUE,
  CONSTRAINT fk_att_demande  FOREIGN KEY (demande_id)  REFERENCES demande_stage(id) ON DELETE CASCADE,
  CONSTRAINT fk_att_document FOREIGN KEY (document_id) REFERENCES document(id)
) ENGINE=InnoDB;

CREATE TABLE dossier_indemnisation (
  id          BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  demande_id  BIGINT UNSIGNED NOT NULL UNIQUE,
  montant     DECIMAL(12,2) CHECK (montant >= 0),
  statut      ENUM('DEPOSE','PIECES_VERIFIEES','VALIDE','PAYE','REJETE') NOT NULL DEFAULT 'DEPOSE',
  date_depot  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  agent_id    BIGINT UNSIGNED NOT NULL COMMENT 'traité par',
  CONSTRAINT fk_indem_demande FOREIGN KEY (demande_id) REFERENCES demande_stage(id) ON DELETE CASCADE,
  CONSTRAINT fk_indem_agent   FOREIGN KEY (agent_id)   REFERENCES agent_administratif(id)
) ENGINE=InnoDB;

CREATE TABLE piece_justificative (
  id           BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  demande_id   BIGINT UNSIGNED NOT NULL,
  type         ENUM('CONVENTION','ASSURANCE','RIB','ATTESTATION_ENTREPRISE','AUTRE') NOT NULL,
  valide       BOOLEAN NOT NULL DEFAULT FALSE,
  document_id  BIGINT UNSIGNED NOT NULL UNIQUE,
  CONSTRAINT fk_piece_demande  FOREIGN KEY (demande_id)  REFERENCES demande_stage(id) ON DELETE CASCADE,
  CONSTRAINT fk_piece_document FOREIGN KEY (document_id) REFERENCES document(id)
) ENGINE=InnoDB;

CREATE TABLE rapport_stage (
  id           BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  demande_id   BIGINT UNSIGNED NOT NULL UNIQUE,
  date_depot   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  valide       BOOLEAN NOT NULL DEFAULT FALSE,
  document_id  BIGINT UNSIGNED NOT NULL UNIQUE,
  CONSTRAINT fk_rs_demande  FOREIGN KEY (demande_id) REFERENCES demande_stage(id) ON DELETE CASCADE,
  CONSTRAINT fk_rs_document FOREIGN KEY (document_id) REFERENCES document(id)
) ENGINE=InnoDB;

CREATE TABLE evaluation_stagiaire (
  id            BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  demande_id    BIGINT UNSIGNED NOT NULL UNIQUE,
  note          DECIMAL(4,2) CHECK (note BETWEEN 0 AND 20),
  appreciation  TEXT,
  date          DATE NOT NULL,
  contact_id    BIGINT UNSIGNED NOT NULL COMMENT 'rédigée par',
  CONSTRAINT fk_es_demande FOREIGN KEY (demande_id) REFERENCES demande_stage(id) ON DELETE CASCADE,
  CONSTRAINT fk_es_contact FOREIGN KEY (contact_id) REFERENCES contact_entreprise(id)
) ENGINE=InnoDB;

-- =====================================================================
-- ④ Suivi de projet
-- =====================================================================

CREATE TABLE dossier_projet (
  id               BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  affectation_id   BIGINT UNSIGNED NOT NULL UNIQUE COMMENT 'issu de (1—1)',
  encadrant_id     BIGINT UNSIGNED NOT NULL,
  co_encadrant_id  BIGINT UNSIGNED NULL,
  date_fin_prevue  DATE NOT NULL,
  statut           ENUM('EN_COURS','EN_RETARD','TERMINE','SOUTENU') NOT NULL DEFAULT 'EN_COURS',
  CONSTRAINT fk_dp_affectation  FOREIGN KEY (affectation_id)  REFERENCES affectation(id),
  CONSTRAINT fk_dp_encadrant    FOREIGN KEY (encadrant_id)    REFERENCES enseignant(id),
  CONSTRAINT fk_dp_coencadrant  FOREIGN KEY (co_encadrant_id) REFERENCES enseignant(id),
  CONSTRAINT ck_dp_encadrants CHECK (co_encadrant_id IS NULL OR co_encadrant_id <> encadrant_id)
) ENGINE=InnoDB;

CREATE TABLE livrable (
  id          BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  dossier_id  BIGINT UNSIGNED NOT NULL,
  titre       VARCHAR(255) NOT NULL,
  type        ENUM('RAPPORT','CODE','PRESENTATION','BP','BMC','AUTRE') NOT NULL,
  statut      ENUM('BROUILLON','DEPOSE','VALIDE','A_CORRIGER') NOT NULL DEFAULT 'BROUILLON',
  CONSTRAINT fk_livrable_dossier FOREIGN KEY (dossier_id) REFERENCES dossier_projet(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE version_livrable (
  id             BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  livrable_id    BIGINT UNSIGNED NOT NULL,
  numero         INT UNSIGNED NOT NULL,
  date_depot     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  document_id    BIGINT UNSIGNED NOT NULL UNIQUE,
  depose_par_id  BIGINT UNSIGNED NOT NULL,
  UNIQUE KEY uk_version (livrable_id, numero),
  CONSTRAINT fk_vl_livrable FOREIGN KEY (livrable_id)   REFERENCES livrable(id) ON DELETE CASCADE,
  CONSTRAINT fk_vl_document FOREIGN KEY (document_id)   REFERENCES document(id),
  CONSTRAINT fk_vl_auteur   FOREIGN KEY (depose_par_id) REFERENCES utilisateur(id)
) ENGINE=InnoDB;

CREATE TABLE commentaire (
  id           BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  livrable_id  BIGINT UNSIGNED NOT NULL,
  auteur_id    BIGINT UNSIGNED NOT NULL,
  texte        TEXT NOT NULL,
  date         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_comm_livrable FOREIGN KEY (livrable_id) REFERENCES livrable(id) ON DELETE CASCADE,
  CONSTRAINT fk_comm_auteur   FOREIGN KEY (auteur_id)   REFERENCES utilisateur(id)
) ENGINE=InnoDB;

CREATE TABLE journal_de_bord (
  id             BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  dossier_id     BIGINT UNSIGNED NOT NULL UNIQUE,
  date_creation  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_jdb_dossier FOREIGN KEY (dossier_id) REFERENCES dossier_projet(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE entree_journal (
  id           BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  journal_id   BIGINT UNSIGNED NOT NULL,
  date         DATE NOT NULL,
  taches       TEXT NOT NULL,
  difficultes  TEXT,
  CONSTRAINT fk_ej_journal FOREIGN KEY (journal_id) REFERENCES journal_de_bord(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE rencontre (
  id            BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  dossier_id    BIGINT UNSIGNED NOT NULL,
  date          DATETIME NOT NULL,
  mode          ENUM('PRESENTIEL','EN_LIGNE') NOT NULL,
  lieu_ou_lien  VARCHAR(500),
  compte_rendu  TEXT,
  CONSTRAINT fk_rencontre_dossier FOREIGN KEY (dossier_id) REFERENCES dossier_projet(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- Rencontre [0..*] — participants — [1..*] Utilisateur
CREATE TABLE rencontre_participant (
  rencontre_id    BIGINT UNSIGNED NOT NULL,
  utilisateur_id  BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (rencontre_id, utilisateur_id),
  CONSTRAINT fk_rp2_rencontre   FOREIGN KEY (rencontre_id)   REFERENCES rencontre(id)   ON DELETE CASCADE,
  CONSTRAINT fk_rp2_utilisateur FOREIGN KEY (utilisateur_id) REFERENCES utilisateur(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE message (
  id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  contenu         TEXT NOT NULL,
  date_envoi      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  expediteur_id   BIGINT UNSIGNED NOT NULL,
  dossier_id      BIGINT UNSIGNED NULL COMMENT 'concerne',
  CONSTRAINT fk_msg_expediteur FOREIGN KEY (expediteur_id) REFERENCES utilisateur(id),
  CONSTRAINT fk_msg_dossier    FOREIGN KEY (dossier_id)    REFERENCES dossier_projet(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- Message [0..*] — destinataires — [1..*] Utilisateur ; `lu` porté par destinataire
CREATE TABLE message_destinataire (
  message_id      BIGINT UNSIGNED NOT NULL,
  destinataire_id BIGINT UNSIGNED NOT NULL,
  lu              BOOLEAN NOT NULL DEFAULT FALSE,
  PRIMARY KEY (message_id, destinataire_id),
  KEY idx_md_boite (destinataire_id, lu),
  CONSTRAINT fk_md_message      FOREIGN KEY (message_id)      REFERENCES message(id)     ON DELETE CASCADE,
  CONSTRAINT fk_md_destinataire FOREIGN KEY (destinataire_id) REFERENCES utilisateur(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE archive_rapport (
  id                    BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  dossier_id            BIGINT UNSIGNED NOT NULL UNIQUE,
  document_id           BIGINT UNSIGNED NOT NULL UNIQUE,
  agent_id              BIGINT UNSIGNED NOT NULL COMMENT 'archivé par',
  reference             VARCHAR(50) NOT NULL UNIQUE,
  date_archivage        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  conforme              BOOLEAN NOT NULL,
  motif_non_conformite  VARCHAR(500),
  CONSTRAINT fk_arch_dossier  FOREIGN KEY (dossier_id)  REFERENCES dossier_projet(id),
  CONSTRAINT fk_arch_document FOREIGN KEY (document_id) REFERENCES document(id),
  CONSTRAINT fk_arch_agent    FOREIGN KEY (agent_id)    REFERENCES agent_administratif(id),
  CONSTRAINT ck_arch_motif CHECK (conforme OR motif_non_conformite IS NOT NULL)
) ENGINE=InnoDB;

-- =====================================================================
-- ⑤ Soutenances et évaluation
-- =====================================================================

CREATE TABLE salle (
  id        BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  code      VARCHAR(30) NOT NULL UNIQUE,
  capacite  INT UNSIGNED NOT NULL
) ENGINE=InnoDB;

CREATE TABLE jury (
  id           BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  designation  VARCHAR(150) NOT NULL,
  approuve     BOOLEAN NOT NULL DEFAULT FALSE
) ENGINE=InnoDB;

-- Jury [1] ◆— [2..*] ParticipationJury (le minimum 2 est contrôlé par v_jury_incomplet)
CREATE TABLE participation_jury (
  id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  jury_id         BIGINT UNSIGNED NOT NULL,
  utilisateur_id  BIGINT UNSIGNED NOT NULL COMMENT 'membre',
  role_jury       ENUM('PRESIDENT','RAPPORTEUR','EXAMINATEUR','INVITE') NOT NULL,
  UNIQUE KEY uk_participation (jury_id, utilisateur_id),
  CONSTRAINT fk_pj_jury        FOREIGN KEY (jury_id)        REFERENCES jury(id) ON DELETE CASCADE,
  CONSTRAINT fk_pj_utilisateur FOREIGN KEY (utilisateur_id) REFERENCES utilisateur(id)
) ENGINE=InnoDB;

CREATE TABLE session_soutenance (
  id          BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  filiere_id  BIGINT UNSIGNED NOT NULL COMMENT 'organisée pour',
  date_debut  DATE NOT NULL,
  date_fin    DATE NOT NULL,
  CONSTRAINT fk_ss_filiere FOREIGN KEY (filiere_id) REFERENCES filiere(id),
  CONSTRAINT ck_ss_dates CHECK (date_fin >= date_debut)
) ENGINE=InnoDB;

CREATE TABLE soutenance (
  id           BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  session_id   BIGINT UNSIGNED NOT NULL,
  dossier_id   BIGINT UNSIGNED NOT NULL UNIQUE COMMENT 'porte sur',
  salle_id     BIGINT UNSIGNED NOT NULL,
  jury_id      BIGINT UNSIGNED NOT NULL,
  date         DATE NOT NULL,
  heure_debut  TIME NOT NULL,
  duree        INT UNSIGNED NOT NULL DEFAULT 45 COMMENT 'minutes',
  statut       ENUM('PLANIFIEE','REPORTEE','TENUE','ANNULEE') NOT NULL DEFAULT 'PLANIFIEE',
  KEY idx_sout_salle_creneau (salle_id, date, heure_debut),
  KEY idx_sout_jury_creneau  (jury_id, date, heure_debut),
  CONSTRAINT fk_sout_session FOREIGN KEY (session_id) REFERENCES session_soutenance(id) ON DELETE CASCADE,
  CONSTRAINT fk_sout_dossier FOREIGN KEY (dossier_id) REFERENCES dossier_projet(id),
  CONSTRAINT fk_sout_salle   FOREIGN KEY (salle_id)   REFERENCES salle(id),
  CONSTRAINT fk_sout_jury    FOREIGN KEY (jury_id)    REFERENCES jury(id)
) ENGINE=InnoDB;

CREATE TABLE grille_evaluation (
  id       BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  libelle  VARCHAR(150) NOT NULL,
  annee    CHAR(9) NOT NULL,
  type     ENUM('CLASSIQUE','STARTUP') NOT NULL
) ENGINE=InnoDB;

-- Composite : ElementGrille {abstract} ← Critere | GroupeCriteres
-- {xor} : un élément appartient soit à une grille (racine), soit à un groupe parent.
CREATE TABLE element_grille (
  id           BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  type_element ENUM('CRITERE','GROUPE') NOT NULL,
  libelle      VARCHAR(200) NOT NULL,
  ponderation  DECIMAL(5,2) NOT NULL DEFAULT 1 CHECK (ponderation > 0),
  note_max     DECIMAL(5,2) NULL COMMENT 'Critere uniquement',
  grille_id    BIGINT UNSIGNED NULL,
  parent_id    BIGINT UNSIGNED NULL COMMENT 'GroupeCriteres parent',
  CONSTRAINT fk_eg_grille FOREIGN KEY (grille_id) REFERENCES grille_evaluation(id),
  CONSTRAINT fk_eg_parent FOREIGN KEY (parent_id) REFERENCES element_grille(id),
  CONSTRAINT ck_eg_xor CHECK ((grille_id IS NULL) <> (parent_id IS NULL)),
  CONSTRAINT ck_eg_type CHECK (
       (type_element = 'CRITERE' AND note_max IS NOT NULL AND note_max > 0)
    OR (type_element = 'GROUPE'  AND note_max IS NULL))
) ENGINE=InnoDB;

CREATE TABLE evaluation (
  id                BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  soutenance_id     BIGINT UNSIGNED NOT NULL,
  grille_id         BIGINT UNSIGNED NOT NULL,
  evaluateur_id     BIGINT UNSIGNED NOT NULL COMMENT 'ParticipationJury',
  appreciation      TEXT,
  date_evaluation   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  validee           BOOLEAN NOT NULL DEFAULT FALSE,
  UNIQUE KEY uk_eval (soutenance_id, evaluateur_id),
  CONSTRAINT fk_eval_soutenance FOREIGN KEY (soutenance_id) REFERENCES soutenance(id) ON DELETE CASCADE,
  CONSTRAINT fk_eval_grille     FOREIGN KEY (grille_id)     REFERENCES grille_evaluation(id),
  CONSTRAINT fk_eval_evaluateur FOREIGN KEY (evaluateur_id) REFERENCES participation_jury(id)
) ENGINE=InnoDB;

CREATE TABLE note_critere (
  id             BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  evaluation_id  BIGINT UNSIGNED NOT NULL,
  critere_id     BIGINT UNSIGNED NOT NULL,
  valeur         DECIMAL(5,2) NOT NULL CHECK (valeur >= 0),
  commentaire    VARCHAR(500),
  UNIQUE KEY uk_note (evaluation_id, critere_id),
  CONSTRAINT fk_nc_evaluation FOREIGN KEY (evaluation_id) REFERENCES evaluation(id) ON DELETE CASCADE,
  CONSTRAINT fk_nc_critere    FOREIGN KEY (critere_id) REFERENCES element_grille(id)
) ENGINE=InnoDB;

CREATE TABLE proces_verbal (
  id             BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  soutenance_id  BIGINT UNSIGNED NOT NULL UNIQUE,
  reference      VARCHAR(50) NOT NULL UNIQUE,
  date           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  decisions      TEXT,
  document_id    BIGINT UNSIGNED NULL UNIQUE,
  redige_par_id  BIGINT UNSIGNED NOT NULL,
  CONSTRAINT fk_pv_soutenance FOREIGN KEY (soutenance_id) REFERENCES soutenance(id),
  CONSTRAINT fk_pv_document   FOREIGN KEY (document_id) REFERENCES document(id) ON DELETE SET NULL,
  CONSTRAINT fk_pv_redacteur  FOREIGN KEY (redige_par_id) REFERENCES utilisateur(id)
) ENGINE=InnoDB;

CREATE TABLE resultat_final (
  id                BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  soutenance_id     BIGINT UNSIGNED NOT NULL,
  etudiant_id       BIGINT UNSIGNED NOT NULL,
  note_finale       DECIMAL(4,2) NOT NULL CHECK (note_finale BETWEEN 0 AND 20),
  mention           VARCHAR(30),
  publie            BOOLEAN NOT NULL DEFAULT FALSE,
  date_publication  DATETIME NULL,
  UNIQUE KEY uk_resultat (soutenance_id, etudiant_id),
  CONSTRAINT fk_rf_soutenance FOREIGN KEY (soutenance_id) REFERENCES soutenance(id) ON DELETE CASCADE,
  CONSTRAINT fk_rf_etudiant   FOREIGN KEY (etudiant_id) REFERENCES etudiant(id),
  CONSTRAINT ck_rf_publication CHECK (publie = FALSE OR date_publication IS NOT NULL)
) ENGINE=InnoDB;

-- =====================================================================
-- ⑥ Événements et notifications
-- =====================================================================

-- Journal des événements métier (outbox) ; destinataires en table d'association
CREATE TABLE evenement_metier (
  id      BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  type    VARCHAR(100) NOT NULL COMMENT 'AFFECTATION_CREEE, CONVENTION_SIGNEE…',
  date    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  source  VARCHAR(150) NOT NULL COMMENT 'agrégat émetteur, ex. Affectation#42',
  KEY idx_evt_type_date (type, date)
) ENGINE=InnoDB;

CREATE TABLE evenement_destinataire (
  evenement_id    BIGINT UNSIGNED NOT NULL,
  utilisateur_id  BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (evenement_id, utilisateur_id),
  CONSTRAINT fk_ed_evenement   FOREIGN KEY (evenement_id)   REFERENCES evenement_metier(id) ON DELETE CASCADE,
  CONSTRAINT fk_ed_utilisateur FOREIGN KEY (utilisateur_id) REFERENCES utilisateur(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE notification (
  id               BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  destinataire_id  BIGINT UNSIGNED NOT NULL,
  contenu          TEXT NOT NULL,
  canal            ENUM('INTERNE','EMAIL') NOT NULL DEFAULT 'INTERNE',
  date_envoi       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  lu               BOOLEAN NOT NULL DEFAULT FALSE,
  KEY idx_notif_boite (destinataire_id, lu, date_envoi),
  CONSTRAINT fk_notif_destinataire FOREIGN KEY (destinataire_id) REFERENCES utilisateur(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- =====================================================================
-- Vues : attributs dérivés et contrôles de multiplicité
-- =====================================================================

-- /moyenneBinome et /rang (rang par campagne, ordre de mérite)
CREATE VIEW v_binome_merite AS
SELECT b.id AS binome_id,
       b.campagne_id,
       ROUND(AVG(e.moyenne), 2) AS moyenne_binome,
       RANK() OVER (PARTITION BY b.campagne_id ORDER BY AVG(e.moyenne) DESC) AS rang
FROM binome b
JOIN binome_membre bm ON bm.binome_id = b.id
JOIN etudiant e       ON e.id = bm.etudiant_id
GROUP BY b.id, b.campagne_id;

-- /noteFinale d'une évaluation (Critere pondéré, ramené sur 20)
CREATE VIEW v_evaluation_note AS
SELECT ev.id AS evaluation_id,
       ev.soutenance_id,
       ROUND(SUM(nc.valeur / eg.note_max * eg.ponderation) / SUM(eg.ponderation) * 20, 2) AS note_finale
FROM evaluation ev
JOIN note_critere nc   ON nc.evaluation_id = ev.id
JOIN element_grille eg ON eg.id = nc.critere_id
GROUP BY ev.id, ev.soutenance_id;

-- /tauxAvancement d'un dossier (livrables validés / total)
CREATE VIEW v_dossier_avancement AS
SELECT dp.id AS dossier_id,
       COALESCE(ROUND(100 * SUM(l.statut = 'VALIDE') / NULLIF(COUNT(l.id), 0), 1), 0) AS taux_avancement
FROM dossier_projet dp
LEFT JOIN livrable l ON l.dossier_id = dp.id
GROUP BY dp.id;

-- Places restantes par sujet
CREATE VIEW v_sujet_disponibilite AS
SELECT s.id AS sujet_id, s.titre, s.capacite_max,
       COUNT(a.id) AS nb_affectes,
       s.capacite_max - COUNT(a.id) AS places_restantes
FROM sujet_pfe s
LEFT JOIN affectation a ON a.sujet_id = s.id
GROUP BY s.id, s.titre, s.capacite_max;

-- Jurys ne respectant pas la multiplicité [2..*]
CREATE VIEW v_jury_incomplet AS
SELECT j.id AS jury_id, j.designation, COUNT(pj.id) AS nb_membres
FROM jury j
LEFT JOIN participation_jury pj ON pj.jury_id = j.id
GROUP BY j.id, j.designation
HAVING COUNT(pj.id) < 2;

-- =====================================================================
-- Triggers et procédures : règles métier non exprimables en CHECK
-- =====================================================================

DELIMITER $$

-- Binome : au plus 2 membres
CREATE TRIGGER trg_binome_max2 BEFORE INSERT ON binome_membre
FOR EACH ROW
BEGIN
  IF (SELECT COUNT(*) FROM binome_membre WHERE binome_id = NEW.binome_id) >= 2 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Un binome compte au plus 2 etudiants';
  END IF;
END$$

-- VoeuClassique exige un SujetPFE
CREATE TRIGGER trg_voeu_sujet BEFORE INSERT ON voeu_classique
FOR EACH ROW
BEGIN
  IF (SELECT sujet_id FROM candidature WHERE id = NEW.id) IS NULL THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Un voeu classique doit porter sur un sujet';
  END IF;
END$$

-- Capacité du sujet (SpecCapaciteDisponible)
CREATE TRIGGER trg_affectation_capacite BEFORE INSERT ON affectation
FOR EACH ROW
BEGIN
  IF (SELECT COUNT(*) FROM affectation WHERE sujet_id = NEW.sujet_id)
     >= (SELECT capacite_max FROM sujet_pfe WHERE id = NEW.sujet_id) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Capacite du sujet atteinte';
  END IF;
END$$

-- Charge de l'encadrant (SpecChargeEncadrant)
CREATE TRIGGER trg_dossier_charge BEFORE INSERT ON dossier_projet
FOR EACH ROW
BEGIN
  IF (SELECT COUNT(*) FROM dossier_projet
       WHERE encadrant_id = NEW.encadrant_id AND statut IN ('EN_COURS','EN_RETARD'))
     >= (SELECT charge_max FROM enseignant WHERE id = NEW.encadrant_id) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Charge maximale de l''encadrant atteinte';
  END IF;
END$$

-- Transitions du patron État : EN_ATTENTE → VALIDEE → SIGNEE
CREATE TRIGGER trg_convention_etat BEFORE UPDATE ON convention_stage
FOR EACH ROW
BEGIN
  IF NEW.etat <> OLD.etat AND NOT (
       (OLD.etat = 'EN_ATTENTE' AND NEW.etat = 'VALIDEE')
    OR (OLD.etat = 'VALIDEE'    AND NEW.etat = 'SIGNEE')) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Transition d''etat de convention interdite';
  END IF;
END$$

-- Journal d'audit en ajout seul
CREATE TRIGGER trg_audit_no_update BEFORE UPDATE ON journal_audit
FOR EACH ROW
BEGIN
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Le journal d''audit est en ajout seul';
END$$

-- Candidature.accepter() : une candidature acceptée annule les autres du binôme.
-- (Procédure : MySQL interdit à un trigger de modifier sa propre table.)
CREATE PROCEDURE sp_accepter_candidature(IN p_candidature_id BIGINT UNSIGNED)
BEGIN
  DECLARE v_binome BIGINT UNSIGNED;
  DECLARE v_statut VARCHAR(20);

  START TRANSACTION;
  SELECT binome_id, statut INTO v_binome, v_statut
    FROM candidature WHERE id = p_candidature_id FOR UPDATE;

  IF v_binome IS NULL THEN
    ROLLBACK;
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Candidature introuvable';
  END IF;
  IF v_statut NOT IN ('DEPOSEE','A_MODIFIER') THEN
    ROLLBACK;
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Candidature deja traitee';
  END IF;

  UPDATE candidature SET statut = 'ACCEPTEE' WHERE id = p_candidature_id;
  UPDATE candidature SET statut = 'ANNULEE'
   WHERE binome_id = v_binome AND id <> p_candidature_id
     AND statut IN ('DEPOSEE','A_MODIFIER');

  INSERT INTO evenement_metier (type, source)
  VALUES ('CANDIDATURE_ACCEPTEE', CONCAT('Candidature#', p_candidature_id));
  INSERT INTO evenement_destinataire (evenement_id, utilisateur_id)
  SELECT LAST_INSERT_ID(), bm.etudiant_id FROM binome_membre bm WHERE bm.binome_id = v_binome;
  COMMIT;
END$$

DELIMITER ;

-- =====================================================================
-- Données de référence
-- =====================================================================

INSERT INTO role (code, libelle) VALUES
 ('ENSEIGNANT','Enseignant'),
 ('ETUDIANT','Étudiant'),
 ('CHEF_DEPARTEMENT','Chef de département'),
 ('RESPONSABLE_FILIERE','Responsable de filière'),
 ('VICE_DOYEN','Vice-doyen chargé de la pédagogie'),
 ('DOYEN','Doyen'),
 ('RESPONSABLE_STAGES','Responsable des stages'),
 ('RESPONSABLE_BIBLIOTHEQUE','Responsable de la bibliothèque'),
 ('RESPONSABLE_INCUBATEUR','Responsable de l''incubateur'),
 ('AGENT_SCOLARITE','Agent de scolarité'),
 ('AGENT_COMPTABILITE','Agent de comptabilité'),
 ('ADMINISTRATEUR','Administrateur'),
 ('ENTREPRISE','Entreprise d''accueil');

-- =====================================================================
-- Écarts du diagramme reproduits tels quels (à corriger dans le diagramme
-- puis ici) :
--  • binome_membre.uk_membre_etudiant : un étudiant n'a qu'un binôme à vie
--    (e19 [0..1]). Remplacer par une unicité (etudiant, campagne).
--  • campagne_affectation.type : une campagne = un seul circuit.
--  • candidature_startup.encadrant_pressenti_id : un seul encadrant au lieu
--    des 3 choix classés du BPMN.
--  • document_id NOT NULL sur convention/attestation/pièce/rapport (e68–e71)
--    et agent_id NOT NULL sur indemnisation/archive (e72, e91).
-- =====================================================================
