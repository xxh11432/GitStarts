-- Standalone for existing installations. Keep the body in sync with deploy/init.sql.
DROP PROCEDURE IF EXISTS gs_add_column;
DELIMITER $$
CREATE PROCEDURE gs_add_column(IN tbl VARCHAR(64), IN col VARCHAR(64), IN ddl TEXT)
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = tbl AND COLUMN_NAME = col
    ) THEN
        SET @ddl = ddl;
        PREPARE stmt FROM @ddl;
        EXECUTE stmt;
        DEALLOCATE PREPARE stmt;
    END IF;
END$$
DELIMITER ;
DROP PROCEDURE IF EXISTS gs_add_index;
DELIMITER $$
CREATE PROCEDURE gs_add_index(IN tbl VARCHAR(64), IN idx VARCHAR(64), IN ddl TEXT)
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = tbl AND INDEX_NAME = idx
    ) THEN
        SET @ddl = ddl;
        PREPARE stmt FROM @ddl;
        EXECUTE stmt;
        DEALLOCATE PREPARE stmt;
    END IF;
END$$
DELIMITER ;

-- Catalog V2 / Phase 1. Fail fast instead of queuing behind a long metadata lock.
SET @gs_previous_lock_wait = @@SESSION.lock_wait_timeout;
SET SESSION lock_wait_timeout = 5;

CALL gs_add_column('repositories', 'description_zh',
    'ALTER TABLE repositories ADD COLUMN description_zh VARCHAR(1000) NULL COMMENT ''仓库简介中文版（原文保留在 description）'', ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'description_zh_hash',
    'ALTER TABLE repositories ADD COLUMN description_zh_hash CHAR(64) NULL COMMENT ''SHA-256(trim(description))，防重复翻译'', ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'description_zh_at',
    'ALTER TABLE repositories ADD COLUMN description_zh_at DATETIME NULL COMMENT ''中文简介生成或同步时间'', ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'pool_type',
    'ALTER TABLE repositories ADD COLUMN pool_type VARCHAR(16) NOT NULL DEFAULT ''learnable'', ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'track',
    'ALTER TABLE repositories ADD COLUMN track VARCHAR(24) NULL, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'tracks',
    'ALTER TABLE repositories ADD COLUMN tracks JSON NULL, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'skill_kind',
    'ALTER TABLE repositories ADD COLUMN skill_kind VARCHAR(24) NULL, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'difficulty',
    'ALTER TABLE repositories ADD COLUMN difficulty VARCHAR(16) NULL, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'deploy_mode',
    'ALTER TABLE repositories ADD COLUMN deploy_mode VARCHAR(24) NULL, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'learn_score',
    'ALTER TABLE repositories ADD COLUMN learn_score INT NOT NULL DEFAULT 0, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'is_hot_featured',
    'ALTER TABLE repositories ADD COLUMN is_hot_featured TINYINT(1) NOT NULL DEFAULT 0, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'size_kb',
    'ALTER TABLE repositories ADD COLUMN size_kb INT NULL, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'is_fork',
    'ALTER TABLE repositories ADD COLUMN is_fork TINYINT(1) NOT NULL DEFAULT 0, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'is_template',
    'ALTER TABLE repositories ADD COLUMN is_template TINYINT(1) NOT NULL DEFAULT 0, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'has_docker_compose',
    'ALTER TABLE repositories ADD COLUMN has_docker_compose TINYINT(1) NOT NULL DEFAULT 0, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'has_dockerfile',
    'ALTER TABLE repositories ADD COLUMN has_dockerfile TINYINT(1) NOT NULL DEFAULT 0, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'has_env_example',
    'ALTER TABLE repositories ADD COLUMN has_env_example TINYINT(1) NOT NULL DEFAULT 0, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'has_manifest',
    'ALTER TABLE repositories ADD COLUMN has_manifest TINYINT(1) NOT NULL DEFAULT 0, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'has_tests',
    'ALTER TABLE repositories ADD COLUMN has_tests TINYINT(1) NOT NULL DEFAULT 0, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'has_readme_setup',
    'ALTER TABLE repositories ADD COLUMN has_readme_setup TINYINT(1) NOT NULL DEFAULT 0, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'local_signals',
    'ALTER TABLE repositories ADD COLUMN local_signals JSON NULL, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'star_delta_7d',
    'ALTER TABLE repositories ADD COLUMN star_delta_7d INT NULL, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'star_delta_30d',
    'ALTER TABLE repositories ADD COLUMN star_delta_30d INT NULL, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'delta_source',
    'ALTER TABLE repositories ADD COLUMN delta_source VARCHAR(16) NOT NULL DEFAULT ''pending'', ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'velocity_score',
    'ALTER TABLE repositories ADD COLUMN velocity_score INT NOT NULL DEFAULT 0, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'last_snapshot_date',
    'ALTER TABLE repositories ADD COLUMN last_snapshot_date DATE NULL, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'in_catalog',
    'ALTER TABLE repositories ADD COLUMN in_catalog TINYINT(1) NOT NULL DEFAULT 1, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'catalog_version',
    'ALTER TABLE repositories ADD COLUMN catalog_version INT NOT NULL DEFAULT 1, ALGORITHM=INSTANT');
CALL gs_add_column('repositories', 'exclude_reason',
    'ALTER TABLE repositories ADD COLUMN exclude_reason VARCHAR(64) NULL, ALGORITHM=INSTANT');

CALL gs_add_index('repositories', 'idx_catalog_pool_learn',
    'ALTER TABLE repositories ADD INDEX idx_catalog_pool_learn (in_catalog, pool_type, learn_score, id), ALGORITHM=INPLACE, LOCK=NONE');
CALL gs_add_index('repositories', 'idx_catalog_track_learn',
    'ALTER TABLE repositories ADD INDEX idx_catalog_track_learn (in_catalog, track, learn_score, id), ALGORITHM=INPLACE, LOCK=NONE');
CALL gs_add_index('repositories', 'idx_catalog_hot_delta7',
    'ALTER TABLE repositories ADD INDEX idx_catalog_hot_delta7 (in_catalog, is_hot_featured, star_delta_7d, id), ALGORITHM=INPLACE, LOCK=NONE');
CALL gs_add_index('repositories', 'idx_catalog_velocity',
    'ALTER TABLE repositories ADD INDEX idx_catalog_velocity (in_catalog, velocity_score, id), ALGORITHM=INPLACE, LOCK=NONE');
CALL gs_add_index('tags', 'uk_type_slug',
    'ALTER TABLE tags ADD UNIQUE KEY uk_type_slug (type, slug), ALGORITHM=INPLACE, LOCK=NONE');

CREATE TABLE IF NOT EXISTS repo_star_snapshots (
    repo_id BIGINT NOT NULL,
    snapshot_date DATE NOT NULL,
    stars INT NOT NULL,
    forks INT NOT NULL DEFAULT 0,
    open_issues INT NOT NULL DEFAULT 0,
    PRIMARY KEY (repo_id, snapshot_date),
    KEY idx_date (snapshot_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS catalog_batches (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    catalog_version INT NOT NULL UNIQUE,
    status VARCHAR(24) NOT NULL,
    qdrant_coll VARCHAR(64) NULL,
    total_repos INT DEFAULT 0,
    learnable_count INT DEFAULT 0,
    skill_count INT DEFAULT 0,
    trending_count INT DEFAULT 0,
    report_json MEDIUMTEXT NULL,
    started_at DATETIME NOT NULL,
    cutover_at DATETIME NULL,
    rolled_back_at DATETIME NULL,
    notes VARCHAR(500) NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS repo_catalog_stage (
    full_name VARCHAR(255) PRIMARY KEY,
    catalog_version INT NOT NULL,
    pool_type VARCHAR(16) NOT NULL,
    track VARCHAR(24) NULL,
    tracks JSON NULL,
    skill_kind VARCHAR(24) NULL,
    difficulty VARCHAR(16) NULL,
    deploy_mode VARCHAR(24) NULL,
    learn_score INT NOT NULL DEFAULT 0,
    is_hot_featured TINYINT(1) NOT NULL DEFAULT 0,
    raw_json MEDIUMTEXT NOT NULL,
    audit_status VARCHAR(16) NOT NULL DEFAULT 'pending',
    reject_reason VARCHAR(128) NULL,
    collected_at DATETIME NOT NULL,
    KEY idx_ver_pool (catalog_version, pool_type, audit_status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CALL gs_add_column('repo_catalog_stage', 'description_zh',
    'ALTER TABLE repo_catalog_stage ADD COLUMN description_zh VARCHAR(1000) NULL COMMENT ''仓库简介中文版（原文保留在 description）'', ALGORITHM=INSTANT');
CALL gs_add_column('repo_catalog_stage', 'description_zh_hash',
    'ALTER TABLE repo_catalog_stage ADD COLUMN description_zh_hash CHAR(64) NULL COMMENT ''SHA-256(trim(description))，防重复翻译'', ALGORITHM=INSTANT');

SET SESSION lock_wait_timeout = @gs_previous_lock_wait;

DROP PROCEDURE IF EXISTS gs_add_column;
DROP PROCEDURE IF EXISTS gs_add_index;
