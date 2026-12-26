-- GitHub Stars 聚合站数据库初始化脚本
-- 由 MySQL 容器首次启动时自动执行；库名由 MYSQL_DATABASE 决定，脚本内不再硬编码
-- 手工执行时请带上库名，例如：mysql -u... "$MYSQL_DATABASE" < deploy/init.sql

-- 仓库主表
CREATE TABLE IF NOT EXISTS repositories (
    id            BIGINT PRIMARY KEY AUTO_INCREMENT,
    full_name     VARCHAR(255) NOT NULL UNIQUE COMMENT 'owner/repo',
    name          VARCHAR(255) NOT NULL,
    owner         VARCHAR(255) NOT NULL,
    description   TEXT,
    homepage      VARCHAR(512),
    language      VARCHAR(64),
    license       VARCHAR(64),
    stars         INT DEFAULT 0,
    forks         INT DEFAULT 0,
    watchers      INT DEFAULT 0,
    open_issues   INT DEFAULT 0,
    heat_score    INT DEFAULT 0 COMMENT '活跃度评分（Star 体量 × 近期推送衰减）',
    topics        JSON COMMENT '标签数组',
    category      VARCHAR(64) COMMENT '分类（由规则推导）',
    platform      VARCHAR(32) COMMENT '主平台（windows/mac/linux/android/ios/harmony/extension/other）',
    platforms     VARCHAR(255) COMMENT '多平台，逗号分隔',
    latest_release_tag VARCHAR(64) COMMENT '最新 Release tag',
    latest_release_at DATETIME,
    release_checked_at DATETIME COMMENT '最近一次检查 Release 的时间',
    default_branch VARCHAR(64),
    pushed_at     DATETIME,
    created_at    DATETIME,
    archived      TINYINT DEFAULT 0,
    disabled      TINYINT DEFAULT 0,
    synced_at     DATETIME,
    readme_sha    VARCHAR(64) COMMENT 'README blob sha（M4 增量索引）',
    docs_indexed_at DATETIME COMMENT '最近一次完成索引的时间（M4）',
    repo_summary  VARCHAR(1000) COMMENT '仓库档案摘要：功能/体量/活跃度/部署/许可，≤500 字符',
    summary_generated_at DATETIME COMMENT '最近一次生成仓库摘要的时间',
    INDEX idx_stars(stars),
    INDEX idx_language(language),
    INDEX idx_category(category),
    INDEX idx_platform(platform),
    INDEX idx_pushed_at(pushed_at),
    INDEX idx_heat_score(heat_score)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 标签表
CREATE TABLE IF NOT EXISTS tags (
    id   BIGINT PRIMARY KEY AUTO_INCREMENT,
    name VARCHAR(128) NOT NULL,
    slug VARCHAR(128) NOT NULL UNIQUE,
    type VARCHAR(16) NOT NULL COMMENT 'category|language|topic',
    INDEX idx_type(type)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 仓库-标签关联表
CREATE TABLE IF NOT EXISTS repo_tags (
    repo_id BIGINT NOT NULL,
    tag_id  BIGINT NOT NULL,
    PRIMARY KEY (repo_id, tag_id),
    INDEX idx_tag_id(tag_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 采集日志表
CREATE TABLE IF NOT EXISTS sync_logs (
    id           BIGINT PRIMARY KEY AUTO_INCREMENT,
    job_type     VARCHAR(32) COMMENT 'full_sync|incremental|language',
    started_at   DATETIME,
    finished_at  DATETIME,
    status       VARCHAR(16) COMMENT 'running|success|failed',
    total        INT DEFAULT 0,
    succeeded    INT DEFAULT 0,
    failed       INT DEFAULT 0,
    error_detail TEXT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 账号（M1）：一期仅 GitHub OAuth
CREATE TABLE IF NOT EXISTS users (
    id             BIGINT PRIMARY KEY AUTO_INCREMENT,
    provider       VARCHAR(16) NOT NULL COMMENT 'github',
    provider_uid   VARCHAR(64) NOT NULL COMMENT 'GitHub user id',
    email          VARCHAR(255),
    nickname       VARCHAR(128),
    avatar_url     VARCHAR(512),
    created_at     DATETIME,
    last_login_at  DATETIME,
    UNIQUE KEY uk_provider (provider, provider_uid)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Android 02: retain users.id and all legacy ownership. Fail on a mismatched mapping.
CREATE TABLE IF NOT EXISTS user_identities (
    id             BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id        BIGINT NOT NULL,
    provider       VARCHAR(16) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    issuer         VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    provider_uid   VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    encrypted_uid  VARCHAR(512) CHARACTER SET ascii COLLATE ascii_bin NULL,
    verified_at    DATETIME NOT NULL,
    created_at     DATETIME NOT NULL,
    UNIQUE KEY uk_identity (provider, issuer, provider_uid),
    UNIQUE KEY uk_user_provider (user_id, provider),
    CONSTRAINT fk_identity_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO user_identities (user_id, provider, issuer, provider_uid, verified_at, created_at)
SELECT u.id, 'github', 'github.com', u.provider_uid,
       COALESCE(u.last_login_at, u.created_at, NOW()), COALESCE(u.created_at, NOW())
FROM users u
LEFT JOIN user_identities i ON i.user_id = u.id AND i.provider = 'github'
    AND i.issuer = 'github.com' AND i.provider_uid = u.provider_uid
WHERE u.provider = 'github' AND i.id IS NULL;

-- 用户画像（M6 使用，M1 建表）
CREATE TABLE IF NOT EXISTS user_profiles (
    user_id     BIGINT PRIMARY KEY,
    skills      JSON,
    interests   JSON,
    preferences JSON,
    updated_at  DATETIME
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 会话（M3）：AI 对话落库
CREATE TABLE IF NOT EXISTS conversations (
    id         BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id    BIGINT NOT NULL,
    idea_id    BIGINT NULL,
    title      VARCHAR(200),
    mode       VARCHAR(16) NOT NULL COMMENT 'chat|match|compare',
    created_at DATETIME,
    updated_at DATETIME,
    INDEX idx_user (user_id, updated_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 会话消息（M3）：role=user|assistant|tool
CREATE TABLE IF NOT EXISTS messages (
    id              BIGINT PRIMARY KEY AUTO_INCREMENT,
    conversation_id BIGINT NOT NULL,
    role            VARCHAR(16) NOT NULL,
    content         MEDIUMTEXT,
    tool_trace      JSON,
    refs            JSON,
    tokens_in       INT,
    tokens_out      INT,
    dedup_key       VARCHAR(96) NULL COMMENT '落库去重键（turnId:index）',
    created_at      DATETIME,
    INDEX idx_conv (conversation_id, id),
    UNIQUE KEY uk_conv_dedup (conversation_id, dedup_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 用户想法（M4）：AI 只抽取用户明说的条件
CREATE TABLE IF NOT EXISTS ideas (
    id         BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id    BIGINT NOT NULL,
    title      VARCHAR(200),
    raw_text   TEXT NOT NULL,
    structured JSON NOT NULL,
    revision   INT DEFAULT 1,
    created_at DATETIME,
    updated_at DATETIME,
    KEY idx_user (user_id, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 仓库文档（M4）：一期只存 README
CREATE TABLE IF NOT EXISTS repo_documents (
    id          BIGINT PRIMARY KEY AUTO_INCREMENT,
    repo_id     BIGINT NOT NULL,
    kind        VARCHAR(24) NOT NULL COMMENT 'readme / manifest / tree / docs',
    source_url  VARCHAR(512),
    sha         VARCHAR(64),
    etag        VARCHAR(128) COMMENT '条件请求用',
    content     MEDIUMTEXT,
    token_count INT,
    -- README 语言状态：0=英文原文（无需翻译），1=已翻译，2=翻译失败
    lang        TINYINT NOT NULL DEFAULT 0,
    -- 最近一次语言检测时间；NULL 表示存量数据尚未检测（由 worker 回填）
    lang_checked_at DATETIME,
    fetched_at  DATETIME,
    UNIQUE KEY uk_repo_kind (repo_id, kind)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 升级既有库：为 repo_documents 补齐 lang / lang_checked_at（MySQL 8.0 不支持 ADD COLUMN IF NOT EXISTS）
SET @ddl := (
    SELECT IF(COUNT(*) = 0,
        'ALTER TABLE repo_documents ADD COLUMN lang TINYINT NOT NULL DEFAULT 0 COMMENT ''0=英文原文 1=已翻译 2=翻译失败'' AFTER token_count',
        'SELECT 1')
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'repo_documents' AND COLUMN_NAME = 'lang'
);
PREPARE stmt FROM @ddl;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

SET @ddl := (
    SELECT IF(COUNT(*) = 0,
        'ALTER TABLE repo_documents ADD COLUMN lang_checked_at DATETIME COMMENT ''最近一次语言检测时间'' AFTER lang',
        'SELECT 1')
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'repo_documents' AND COLUMN_NAME = 'lang_checked_at'
);
PREPARE stmt FROM @ddl;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

-- 深度对比（M5）：结果由 llm-service 生成，backend 只负责落库与分享
CREATE TABLE IF NOT EXISTS comparisons (
    id             BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id        BIGINT NOT NULL,
    idea_id        BIGINT NULL,
    repo_keys      VARCHAR(512) NOT NULL COMMENT '排序后的 fullName 列表',
    schema_version VARCHAR(16) NOT NULL,
    result         MEDIUMTEXT NOT NULL COMMENT 'CompareResult JSON',
    cache_key      CHAR(64) NOT NULL,
    share_token    CHAR(32) NULL COMMENT '只读分享 token',
    created_at     DATETIME,
    KEY idx_user (user_id, created_at),
    KEY idx_cache (cache_key),
    UNIQUE KEY uk_share (share_token)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 收藏（M6）：用户收藏仓库与备注，按 user_id 隔离
CREATE TABLE IF NOT EXISTS favorites (
    id         BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id    BIGINT NOT NULL,
    repo_id    BIGINT NOT NULL,
    full_name  VARCHAR(255) NOT NULL,
    note       VARCHAR(500),
    created_at DATETIME,
    updated_at DATETIME,
    UNIQUE KEY uk_user_repo (user_id, repo_id),
    KEY idx_user (user_id, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 每日用量（配额权威计数：count < limit 才允许 +1，同时累计 token 成本）
CREATE TABLE IF NOT EXISTS usage_daily (
    user_id       BIGINT NOT NULL,
    day           DATE NOT NULL,
    chat_count    INT DEFAULT 0,
    compare_count INT DEFAULT 0,
    tokens_in     BIGINT DEFAULT 0,
    tokens_out    BIGINT DEFAULT 0,
    PRIMARY KEY (user_id, day)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 配额账本（M1+）：唯一幂等键 + 两阶段状态，保证每笔扣费可回溯、可补退
CREATE TABLE IF NOT EXISTS quota_ledger (
    idem_key     CHAR(64) NOT NULL COMMENT 'SHA256(userId|kind|clientKey|fingerprint)',
    user_id      BIGINT NOT NULL,
    kind         VARCHAR(16) NOT NULL COMMENT 'chat / compare',
    client_key   VARCHAR(128) NOT NULL DEFAULT '' COMMENT 'chat=turnId；match/compare=请求指纹',
    fingerprint  VARCHAR(128) NOT NULL DEFAULT '' COMMENT '请求内容指纹',
    day          DATE NOT NULL,
    state        VARCHAR(16) NOT NULL COMMENT 'reserved / committed / released / refunded',
    reason       VARCHAR(64) NULL COMMENT 'released/refunded 原因',
    charged      TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否已计入 usage_daily',
    used_after   INT NULL COMMENT '该笔操作后的当日用量',
    tokens_in    BIGINT DEFAULT 0,
    tokens_out   BIGINT DEFAULT 0,
    request_id   VARCHAR(64) NULL COMMENT '用于按 requestId 查询与告警关联',
    created_at   DATETIME NOT NULL,
    updated_at   DATETIME NOT NULL,
    PRIMARY KEY (idem_key),
    KEY idx_user_day (user_id, day, kind),
    KEY idx_state_updated (state, updated_at),
    KEY idx_request (request_id),
    KEY idx_day (day),
    KEY idx_created (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- AI 请求指标（M7）：按请求记录 token、延迟与结果，用于成本看板与 P95
CREATE TABLE IF NOT EXISTS ai_metrics (
    id         BIGINT PRIMARY KEY AUTO_INCREMENT,
    kind       VARCHAR(16) NOT NULL COMMENT 'chat / match / compare',
    status     VARCHAR(16) NOT NULL COMMENT 'ok / error / timeout / cancelled',
    tokens_in  BIGINT DEFAULT 0,
    tokens_out BIGINT DEFAULT 0,
    latency_ms INT NOT NULL,
    cached     TINYINT(1) DEFAULT 0,
    created_at DATETIME NOT NULL,
    KEY idx_created (created_at),
    KEY idx_kind_created (kind, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ===== 升级兼容：给已存在的 repositories 表补列（可重复执行） =====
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

CALL gs_add_column('repositories', 'platforms',
    'ALTER TABLE repositories ADD COLUMN platforms VARCHAR(255) NULL COMMENT ''多平台，逗号分隔''');
CALL gs_add_column('repositories', 'latest_release_tag',
    'ALTER TABLE repositories ADD COLUMN latest_release_tag VARCHAR(64) NULL COMMENT ''最新 Release tag''');
CALL gs_add_column('repositories', 'latest_release_at',
    'ALTER TABLE repositories ADD COLUMN latest_release_at DATETIME NULL COMMENT ''最新 Release 时间''');
CALL gs_add_column('repositories', 'release_checked_at',
    'ALTER TABLE repositories ADD COLUMN release_checked_at DATETIME NULL COMMENT ''最近一次检查 Release 的时间''');
CALL gs_add_column('repositories', 'heat_score',
    'ALTER TABLE repositories ADD COLUMN heat_score INT DEFAULT 0 COMMENT ''活跃度评分（Star 体量 × 近期推送衰减）''');
CALL gs_add_column('repositories', 'repo_summary',
    'ALTER TABLE repositories ADD COLUMN repo_summary VARCHAR(1000) NULL COMMENT ''仓库档案摘要：功能/体量/活跃度/部署/许可，≤500 字符''');
CALL gs_add_column('repositories', 'summary_generated_at',
    'ALTER TABLE repositories ADD COLUMN summary_generated_at DATETIME NULL COMMENT ''最近一次生成仓库摘要的时间''');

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
CALL gs_add_column('messages', 'dedup_key',
    'ALTER TABLE messages ADD COLUMN dedup_key VARCHAR(96) NULL COMMENT ''落库去重键（turnId:index）''');
CALL gs_add_index('repositories', 'idx_heat_score',
    'ALTER TABLE repositories ADD INDEX idx_heat_score(heat_score)');
CALL gs_add_index('messages', 'uk_conv_dedup',
    'ALTER TABLE messages ADD UNIQUE KEY uk_conv_dedup(conversation_id, dedup_key)');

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

-- V3 生态。已有库先执行本脚本，再执行 02_seed_interview_bank.sql。
CREATE TABLE IF NOT EXISTS interview_banks (
    id VARCHAR(64) PRIMARY KEY,
    name VARCHAR(128) NOT NULL,
    category VARCHAR(64) NOT NULL,
    tags JSON NOT NULL,
    tab_group VARCHAR(16) NOT NULL,
    icon_key VARCHAR(32) NOT NULL,
    color_key VARCHAR(24) NOT NULL,
    description VARCHAR(500) NOT NULL,
    sort_order INT NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_ib_sort (sort_order, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS interview_questions (
    id VARCHAR(64) PRIMARY KEY,
    bank_id VARCHAR(64) NOT NULL,
    seq INT NOT NULL,
    title VARCHAR(255) NOT NULL,
    difficulty VARCHAR(16) NOT NULL,
    is_featured TINYINT(1) NOT NULL DEFAULT 0,
    source_kind VARCHAR(16) NOT NULL COMMENT 'bagu 面试八股 / scenario 场景练习',
    tags JSON NOT NULL,
    quick_answer VARCHAR(1000) NOT NULL,
    bullets JSON NOT NULL,
    code_snippet TEXT NOT NULL,
    follow_up VARCHAR(1000) NOT NULL,
    oral_checklist JSON NOT NULL,
    repo_full_name VARCHAR(255) NOT NULL DEFAULT '',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_iq_bank_seq (bank_id, seq),
    CONSTRAINT fk_iq_bank FOREIGN KEY (bank_id) REFERENCES interview_banks(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS user_question_progress (
    user_id BIGINT NOT NULL,
    question_id VARCHAR(64) NOT NULL,
    bank_id VARCHAR(64) NOT NULL,
    favorite TINYINT(1) NOT NULL DEFAULT 0,
    flagged TINYINT(1) NOT NULL DEFAULT 0,
    mastery VARCHAR(16) NOT NULL DEFAULT 'NONE',
    checked_points JSON NOT NULL,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, question_id),
    KEY idx_uqp_user_bank (user_id, bank_id),
    KEY idx_uqp_question (question_id),
    CONSTRAINT fk_uqp_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_uqp_question FOREIGN KEY (question_id) REFERENCES interview_questions(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS user_interview_state (
    user_id BIGINT PRIMARY KEY,
    last_bank_id VARCHAR(64),
    last_question_id VARCHAR(64),
    resume_dismissed TINYINT(1) NOT NULL DEFAULT 0,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_uis_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_uis_bank FOREIGN KEY (last_bank_id) REFERENCES interview_banks(id) ON DELETE SET NULL,
    CONSTRAINT fk_uis_question FOREIGN KEY (last_question_id) REFERENCES interview_questions(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS user_skill_bookmarks (
    user_id BIGINT NOT NULL,
    full_name VARCHAR(255) NOT NULL,
    repo_id BIGINT NULL,
    saved_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, full_name),
    KEY idx_usb_user_saved (user_id, saved_at),
    KEY idx_usb_repo (repo_id),
    CONSTRAINT fk_usb_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_usb_repo FOREIGN KEY (repo_id) REFERENCES repositories(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

